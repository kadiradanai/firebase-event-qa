"""Parse Firebase Analytics events out of Android logcat output.

With verbose logging enabled on the device::

    adb shell setprop log.tag.FA VERBOSE
    adb shell setprop log.tag.FA-SVC VERBOSE

the Firebase SDK prints every logged event. Two line shapes matter:

    ... I FA      : Logging event (FE): add_to_cart(_add), Bundle[{currency=USD, value=19.99}]
    ... V FA-SVC  : Logging event: origin=app,name=add_to_cart(_add),params=Bundle[{currency=USD, value=19.99}]

"(FE)" lines come from the app process (front end), FA-SVC lines from the
measurement service. The same event usually shows up in both, so we read one
source at a time (see ``choose_source``) to avoid counting it twice.
"""

import re
import shutil
import subprocess
import threading
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional

# "11-28 14:02:11.532  4211  4290 I FA      : message"   (-v threadtime, the default)
# "11-28 14:02:11.532 I/FA      ( 4211): message"         (-v time)
_TS = r"(?P<ts>\d{2}-\d{2}\s+\d{2}:\d{2}:\d{2}\.\d{3})"
_THREADTIME = re.compile(_TS + r"\s+\d+\s+\d+\s+(?P<lvl>[VDIWEF])\s+(?P<tag>FA(?:-SVC)?)\s*:\s?(?P<msg>.*)$")
_TIME = re.compile(_TS + r"\s+(?P<lvl>[VDIWEF])/(?P<tag>FA(?:-SVC)?)\s*\(\s*\d+\):\s?(?P<msg>.*)$")
# "I/FA ( 4211): message" or "V/FA-SVC: message" (-v brief / tag)
_BRIEF = re.compile(r"^(?P<lvl>[VDIWEF])/(?P<tag>FA(?:-SVC)?)\s*(?:\(\s*\d+\))?:\s?(?P<msg>.*)$")

_FE = re.compile(r"^Logging event \(FE\):\s*(?P<name>[^,\s]+),\s*(?P<bundle>Bundle\[.*\])\s*$")
_SVC = re.compile(r"^Logging event:\s*origin=(?P<origin>[^,]*),name=(?P<name>[^,]+),params=(?P<bundle>Bundle\[.*\])\s*$")

# Firebase prints known names with their short alias: "screen_view(_vs)", "ga_screen(_sn)".
_ALIAS = re.compile(r"\(_[A-Za-z0-9_]+\)$")


@dataclass
class CapturedEvent:
    name: str
    params: Dict[str, Any]
    source: str          # "FE" or "SVC"
    timestamp: str       # as printed by logcat, device local time
    line_no: int
    raw: str = field(repr=False, default="")


def strip_alias(key: str) -> str:
    return _ALIAS.sub("", key.strip())


def _split_top_level(s: str) -> List[str]:
    """Split on commas that are not inside [], {} or ()."""
    parts, depth, buf = [], 0, []
    for ch in s:
        if ch in "[{(":
            depth += 1
        elif ch in "]})":
            depth -= 1
        if ch == "," and depth == 0:
            parts.append("".join(buf))
            buf = []
        else:
            buf.append(ch)
    if buf:
        parts.append("".join(buf))
    return [p.strip() for p in parts if p.strip()]


def _parse_value(v: str) -> Any:
    v = v.strip()
    if v.startswith("Bundle["):
        return parse_bundle(v)
    if v.startswith("[") and v.endswith("]"):
        return [_parse_value(x) for x in _split_top_level(v[1:-1])]
    if v == "null":
        return None
    if re.fullmatch(r"-?\d+", v):
        return int(v)
    if re.fullmatch(r"-?\d+\.\d+(?:[eE]-?\d+)?", v):
        return float(v)
    return v


def parse_bundle(text: str) -> Dict[str, Any]:
    """Parse ``Bundle[{a=1, b=x, items=[Bundle[{...}]]}]`` into a dict."""
    text = text.strip()
    m = re.fullmatch(r"Bundle\[\{(.*)\}\]", text, re.S)
    if not m:
        return {}
    out: Dict[str, Any] = {}
    for part in _split_top_level(m.group(1)):
        if "=" not in part:
            continue
        k, v = part.split("=", 1)
        out[strip_alias(k)] = _parse_value(v)
    return out


def parse_line(line: str, line_no: int = 0) -> Optional[CapturedEvent]:
    line = line.rstrip("\r\n")
    m = _THREADTIME.search(line) or _TIME.search(line) or _BRIEF.search(line)
    if not m:
        return None
    msg = m.group("msg")
    ts = m.groupdict().get("ts") or ""
    fe = _FE.match(msg)
    if fe:
        return CapturedEvent(strip_alias(fe.group("name")), parse_bundle(fe.group("bundle")),
                             "FE", ts, line_no, line)
    svc = _SVC.match(msg)
    if svc:
        return CapturedEvent(strip_alias(svc.group("name")), parse_bundle(svc.group("bundle")),
                             "SVC", ts, line_no, line)
    return None


def parse_lines(lines: Iterable[str]) -> List[CapturedEvent]:
    events = []
    for i, line in enumerate(lines, 1):
        ev = parse_line(line, i)
        if ev:
            events.append(ev)
    return events


def choose_source(events: List[CapturedEvent], source: str = "auto") -> List[CapturedEvent]:
    """Keep events from one source so duplicates are not double counted.

    auto: FE lines if there are any (they are logged synchronously, in call
    order), otherwise SVC lines.
    """
    if source == "all":
        return events
    if source == "auto":
        source = "FE" if any(e.source == "FE" for e in events) else "SVC"
    return [e for e in events if e.source == source.upper()]


def parse_file(path: str, source: str = "auto") -> List[CapturedEvent]:
    with open(path, encoding="utf-8", errors="replace") as f:
        return choose_source(parse_lines(f), source)


# --------------------------------------------------------------------------- live


class AdbError(RuntimeError):
    pass


def _adb(args: List[str], serial: Optional[str]) -> List[str]:
    cmd = ["adb"]
    if serial:
        cmd += ["-s", serial]
    return cmd + args


def capture_live(save_path: str, duration: Optional[int] = None, serial: Optional[str] = None,
                 package: Optional[str] = None, on_event=None) -> None:
    """Stream ``adb logcat`` FA/FA-SVC lines into ``save_path`` until Ctrl-C or ``duration`` seconds."""
    if not shutil.which("adb"):
        raise AdbError("adb not found on PATH. Install Android platform-tools and connect a device "
                       "(or use `demo` / `check --log` with a saved logcat file).")
    devices = subprocess.run(_adb(["get-state"], serial), capture_output=True, text=True)
    if devices.returncode != 0 or "device" not in devices.stdout:
        raise AdbError("No device in 'device' state. Check `adb devices` and USB debugging. "
                       + devices.stderr.strip())

    for prop in ("log.tag.FA", "log.tag.FA-SVC"):
        subprocess.run(_adb(["shell", "setprop", prop, "VERBOSE"], serial), check=False)
    if package:
        # Also enables DebugView in the Firebase console for this app.
        subprocess.run(_adb(["shell", "setprop", "debug.firebase.analytics.app", package], serial), check=False)
    subprocess.run(_adb(["logcat", "-c"], serial), check=False)

    proc = subprocess.Popen(_adb(["logcat", "-v", "threadtime", "-s", "FA", "FA-SVC"], serial),
                            stdout=subprocess.PIPE, text=True, errors="replace")
    # Stop after `duration` even if the device goes quiet (reading would otherwise block).
    timer = threading.Timer(duration, proc.terminate) if duration else None
    if timer:
        timer.start()
    n = 0
    try:
        with open(save_path, "w", encoding="utf-8") as out:
            assert proc.stdout is not None
            for line in proc.stdout:
                out.write(line)
                out.flush()
                n += 1
                ev = parse_line(line, n)
                if ev and on_event:
                    on_event(ev)
    except KeyboardInterrupt:
        pass
    finally:
        if timer:
            timer.cancel()
        proc.terminate()
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            proc.kill()
