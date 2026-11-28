"""Command line interface.

    python -m firebase_event_qa demo
    python -m firebase_event_qa check --log capture.txt --spec spec.json --html report.html
    python -m firebase_event_qa live  --spec spec.json --package com.example.app --duration 120
"""

import argparse
import os
import sys
import webbrowser
from datetime import datetime

from . import __version__, logcat, report_html, report_term
from .checker import run_check
from .spec import SpecError, load_spec

HERE = os.path.dirname(os.path.abspath(__file__))
EXAMPLES = os.path.join(os.path.dirname(HERE), "examples")


def _finish(args, spec, events, log_path) -> int:
    report = run_check(spec, events, log_path)
    report_term.render(report)
    if args.html:
        report_html.write(report, args.html)
        print(f"  HTML report: {args.html}\n")
        if getattr(args, "open", False):
            webbrowser.open("file://" + os.path.abspath(args.html))
    return 0 if report.ok else 1


def cmd_check(args) -> int:
    spec = load_spec(args.spec)
    events = logcat.parse_file(args.log, args.source)
    return _finish(args, spec, events, args.log)


def cmd_demo(args) -> int:
    log = os.path.join(EXAMPLES, "demo_logcat.txt")
    spec_path = os.path.join(EXAMPLES, "demo_spec.json")
    if not os.path.exists(log):
        print("Demo files not found (run from a clone of the repository).", file=sys.stderr)
        return 2
    args.html = args.html or "demo_report.html"
    return _finish(args, load_spec(spec_path), logcat.parse_file(log), os.path.relpath(log))


def cmd_live(args) -> int:
    spec = load_spec(args.spec)
    save = args.save or f"logcat_{datetime.now():%Y%m%d_%H%M%S}.txt"
    stop = f"for {args.duration}s" if args.duration else "until Ctrl-C"
    print(f"Capturing FA / FA-SVC logcat {stop}. Use the app now. Raw log -> {save}")

    def show(ev):
        print(f"  {ev.timestamp}  [{ev.source}] {ev.name}")

    logcat.capture_live(save, args.duration, args.serial, args.package, on_event=show)
    return _finish(args, spec, logcat.parse_file(save, args.source), save)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="firebase-event-qa",
                                description="Check Firebase Analytics events in Android logcat against a spec.")
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)

    def common(sp):
        sp.add_argument("--html", metavar="FILE", help="write a single-file HTML report")
        sp.add_argument("--open", action="store_true", help="open the HTML report in a browser")

    d = sub.add_parser("demo", help="run against the bundled sample logcat (no device needed)")
    common(d)
    d.set_defaults(func=cmd_demo)

    c = sub.add_parser("check", help="check a saved logcat file")
    c.add_argument("--log", required=True, help="logcat text file")
    c.add_argument("--spec", required=True, help="spec file (.json, or .yaml with PyYAML)")
    c.add_argument("--source", choices=["auto", "fe", "svc", "all"], default="auto",
                   help="which Firebase log lines to read (default: auto, avoids duplicates)")
    common(c)
    c.set_defaults(func=cmd_check)

    lv = sub.add_parser("live", help="capture from a connected device with adb, then check")
    lv.add_argument("--spec", required=True)
    lv.add_argument("--package", help="app package; also enables Firebase DebugView for it")
    lv.add_argument("--duration", type=int, help="stop after N seconds (default: Ctrl-C)")
    lv.add_argument("--serial", help="adb device serial when several are connected")
    lv.add_argument("--save", help="where to save the raw logcat (default: logcat_<time>.txt)")
    lv.add_argument("--source", choices=["auto", "fe", "svc", "all"], default="auto")
    common(lv)
    lv.set_defaults(func=cmd_live)
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except (SpecError, logcat.AdbError, FileNotFoundError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
