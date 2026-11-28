"""Terminal summary."""

import os
import sys
import textwrap

from .checker import Report


def _use_color(stream) -> bool:
    return stream.isatty() and "NO_COLOR" not in os.environ


def render(report: Report, stream=None) -> None:
    stream = stream or sys.stdout
    c = _use_color(stream)
    g = (lambda s: f"\033[32m{s}\033[0m") if c else str
    r = (lambda s: f"\033[31m{s}\033[0m") if c else str
    dim = (lambda s: f"\033[2m{s}\033[0m") if c else str
    bold = (lambda s: f"\033[1m{s}\033[0m") if c else str

    w = stream.write
    w(f"\n{bold('Firebase event QA')}  {report.spec.name}\n")
    w(dim(f"log: {report.log_path or '-'}   captured events: {len(report.events)}\n\n"))

    width = max([len(x.spec.name) for x in report.results] + [10])
    for res in report.results:
        mark = g("PASS") if res.status == "PASS" else r("FAIL")
        label = "absent" if res.spec.absent else f"{res.count}x"
        w(f"  {mark}  {res.spec.name.ljust(width)}  {dim(label)}\n")
        for reason in res.reasons:
            w(f"        {r('-')} {reason}\n")

    if report.unspecified:
        text = "Not in spec: " + ", ".join(f"{k} ({v}x)" for k, v in sorted(report.unspecified.items()))
        wrapped = textwrap.fill(text, width=78, initial_indent="  ", subsequent_indent="               ")
        w("\n" + dim(wrapped) + "\n")

    total = len(report.results)
    summary = f"{report.passed}/{total} passed, {report.failed} failed"
    w("\n  " + (g(bold("RESULT: PASS")) if report.ok else r(bold("RESULT: FAIL"))) + f"  {summary}\n\n")
