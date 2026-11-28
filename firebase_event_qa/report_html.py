"""Single-file HTML report (no external assets, light/dark aware)."""

import html
import json
from datetime import datetime
from typing import Any

from . import __version__
from .checker import Report

CSS = """
:root{--bg:#f7f8fa;--card:#fff;--fg:#1b1f24;--mut:#5f6b7a;--line:#e3e7ec;--zebra:#f9fafb;
--pass:#13795b;--pass-bg:#e6f4ee;--fail:#c62828;--fail-bg:#fdecec;--accent:#3157d5;--code:#f1f3f6}
@media (prefers-color-scheme:dark){:root{--bg:#0f1216;--card:#171b21;--fg:#e6e9ee;--mut:#97a1ae;
--line:#2a3039;--zebra:#1b2027;--pass:#4cc38a;--pass-bg:#15291f;--fail:#ff6b6b;--fail-bg:#311a1c;
--accent:#7b9bff;--code:#1f252d}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);font:14px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif}
main{max-width:1080px;margin:0 auto;padding:28px 16px 48px}
h1{font-size:22px;margin:0 0 4px}h2{font-size:16px;margin:32px 0 10px}
.meta{color:var(--mut);font-size:13px}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px;margin:20px 0}
.tile{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px 16px}
.tile b{display:block;font-size:26px;line-height:1.2}.tile span{color:var(--mut);font-size:12px;text-transform:uppercase;letter-spacing:.04em}
.verdict{display:inline-block;padding:4px 12px;border-radius:999px;font-weight:700;font-size:13px}
.PASS{color:var(--pass);background:var(--pass-bg)}.FAIL{color:var(--fail);background:var(--fail-bg)}
.wrap{background:var(--card);border:1px solid var(--line);border-radius:10px;overflow:auto;max-height:70vh}
table{width:100%;border-collapse:collapse}
th,td{text-align:left;padding:9px 12px;border-bottom:1px solid var(--line);vertical-align:top}
th{position:sticky;top:0;background:var(--card);font-size:12px;color:var(--mut);text-transform:uppercase;letter-spacing:.04em;z-index:1}
tbody tr:nth-child(even){background:var(--zebra)}
td.n{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
.badge{display:inline-block;min-width:44px;text-align:center;padding:2px 8px;border-radius:6px;font-weight:700;font-size:12px}
code,.mono{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:12.5px}
code{background:var(--code);padding:1px 5px;border-radius:4px}
ul.r{margin:0;padding-left:18px;color:var(--fail)}
details summary{cursor:pointer;color:var(--accent);font-size:12.5px}
pre{margin:6px 0 0;padding:8px 10px;background:var(--code);border-radius:6px;white-space:pre-wrap;word-break:break-word;font-size:12px}
.desc{color:var(--mut);font-size:12.5px}
footer{margin-top:32px;color:var(--mut);font-size:12px}
"""


def _e(x: Any) -> str:
    return html.escape(str(x), quote=True)


def _params_pre(params: dict) -> str:
    return "<pre>" + _e(json.dumps(params, indent=2, ensure_ascii=False, default=str)) + "</pre>"


def render(report: Report) -> str:
    verdict = "PASS" if report.ok else "FAIL"
    total = len(report.results)
    rows = []
    for res in report.results:
        s = res.spec
        rule_txt = "must not fire" if s.absent else ", ".join(
            p.name + ("?" if p.optional else "") for p in s.params) or "—"
        reasons = "".join(f"<li>{_e(x)}</li>" for x in res.reasons)
        detail = ""
        if res.matched is not None:
            detail = (f"<details><summary>{'matched' if res.status == 'PASS' else 'closest'} instance "
                      f"· line {res.matched.line_no} · {_e(res.matched.timestamp)}</summary>"
                      f"{_params_pre(res.matched.params)}</details>")
        rows.append(
            f"<tr><td><span class='badge {res.status}'>{res.status}</span></td>"
            f"<td><code>{_e(s.name)}</code>"
            + (f"<div class='desc'>{_e(s.description)}</div>" if s.description else "")
            + f"</td><td class='n'>{res.count}</td><td class='mono'>{_e(rule_txt)}</td>"
            f"<td>{'<ul class=r>' + reasons + '</ul>' if reasons else ''}{detail}</td></tr>"
        )

    unspec = "".join(
        f"<tr><td><code>{_e(k)}</code></td><td class='n'>{v}</td></tr>"
        for k, v in sorted(report.unspecified.items(), key=lambda kv: (-kv[1], kv[0])))

    timeline = "".join(
        f"<tr><td class='n mono'>{e.line_no}</td><td class='mono'>{_e(e.timestamp)}</td>"
        f"<td><code>{_e(e.name)}</code></td><td class='mono'>{_e(e.source)}</td>"
        f"<td class='mono'>{_e(', '.join(f'{k}={v}' for k, v in e.params.items()))}</td></tr>"
        for e in report.events)

    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Firebase Event QA – {_e(report.spec.name)}</title>
<style>{CSS}</style></head>
<body><main>
<h1>Firebase Event QA <span class="verdict {verdict}">{verdict}</span></h1>
<div class="meta">Spec: <b>{_e(report.spec.name)}</b> · Log: <code>{_e(report.log_path or '-')}</code>
· Generated {datetime.now().strftime('%Y-%m-%d %H:%M')}</div>

<div class="tiles">
<div class="tile"><span>Spec events</span><b>{total}</b></div>
<div class="tile"><span>Passed</span><b style="color:var(--pass)">{report.passed}</b></div>
<div class="tile"><span>Failed</span><b style="color:var(--fail)">{report.failed}</b></div>
<div class="tile"><span>Captured events</span><b>{len(report.events)}</b></div>
<div class="tile"><span>Not in spec</span><b>{len(report.unspecified)}</b></div>
</div>

<h2>Spec results</h2>
<div class="wrap"><table>
<thead><tr><th>Status</th><th>Event</th><th>Fired</th><th>Params checked</th><th>Details</th></tr></thead>
<tbody>{''.join(rows)}</tbody></table></div>

<h2>Captured but not in spec</h2>
<div class="wrap"><table><thead><tr><th>Event</th><th>Count</th></tr></thead>
<tbody>{unspec or "<tr><td colspan=2 class='desc'>None</td></tr>"}</tbody></table></div>

<h2>Event timeline</h2>
<div class="wrap"><table><thead><tr><th>Line</th><th>Time (device)</th><th>Event</th><th>Src</th><th>Params</th></tr></thead>
<tbody>{timeline or "<tr><td colspan=5 class='desc'>No events captured</td></tr>"}</tbody></table></div>

<footer>firebase-event-qa v{__version__} · "?" marks optional params · SDK params (ga_*, _*) are ignored in strict mode</footer>
</main></body></html>
"""


def write(report: Report, path: str) -> None:
    with open(path, "w", encoding="utf-8") as f:
        f.write(render(report))
