"""Compare captured events with a spec and produce PASS/FAIL results."""

import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from .logcat import CapturedEvent
from .spec import EventSpec, ParamRule, Spec

# Parameters the SDK adds by itself. Never reported as "unexpected".
AUTO_PARAM_PREFIXES = ("ga_", "_", "firebase_")


@dataclass
class EventResult:
    spec: EventSpec
    status: str                       # PASS / FAIL
    count: int
    reasons: List[str] = field(default_factory=list)
    matched: Optional[CapturedEvent] = None
    instances: List[CapturedEvent] = field(default_factory=list)


@dataclass
class Report:
    spec: Spec
    results: List[EventResult]
    unspecified: Dict[str, int]
    events: List[CapturedEvent]
    log_path: str = ""

    @property
    def passed(self) -> int:
        return sum(r.status == "PASS" for r in self.results)

    @property
    def failed(self) -> int:
        return sum(r.status == "FAIL" for r in self.results)

    @property
    def ok(self) -> bool:
        return self.failed == 0


def _type_ok(rule: ParamRule, v: Any) -> bool:
    t = rule.type
    if t == "any":
        return True
    if t == "string":
        return isinstance(v, str)
    if t == "number":
        return isinstance(v, (int, float)) and not isinstance(v, bool)
    if t == "integer":
        return isinstance(v, int) and not isinstance(v, bool)
    if t == "boolean":
        # logcat has no real booleans; Firebase apps usually send true/false, 1/0
        return v in (True, False, "true", "false", 0, 1)
    if t == "array":
        return isinstance(v, list)
    return True


def check_params(spec: EventSpec, params: Dict[str, Any]) -> List[str]:
    problems = []
    for rule in spec.params:
        if rule.name not in params:
            if not rule.optional:
                problems.append(f"missing param '{rule.name}'")
            continue
        v = params[rule.name]
        if not _type_ok(rule, v):
            problems.append(f"'{rule.name}' should be {rule.type}, got {v!r}")
            continue
        if rule.has_equals and v != rule.equals and str(v) != str(rule.equals):
            problems.append(f"'{rule.name}' expected {rule.equals!r}, got {v!r}")
        if rule.one_of is not None and v not in rule.one_of and str(v) not in map(str, rule.one_of):
            problems.append(f"'{rule.name}' must be one of {rule.one_of}, got {v!r}")
        if rule.pattern and not re.search(rule.pattern, str(v)):
            problems.append(f"'{rule.name}'={v!r} does not match /{rule.pattern}/")
        if rule.min is not None and isinstance(v, (int, float)) and v < rule.min:
            problems.append(f"'{rule.name}'={v} is below min {rule.min}")
        if rule.max is not None and isinstance(v, (int, float)) and v > rule.max:
            problems.append(f"'{rule.name}'={v} is above max {rule.max}")
    if spec.strict_params:
        known = {r.name for r in spec.params}
        extra = sorted(k for k in params if k not in known and not k.startswith(AUTO_PARAM_PREFIXES))
        if extra:
            problems.append(f"unexpected param(s): {', '.join(extra)}")
    return problems


def check_event(spec: EventSpec, events: List[CapturedEvent]) -> EventResult:
    instances = [e for e in events if e.name == spec.name]
    n = len(instances)

    if spec.absent:
        if n:
            return EventResult(spec, "FAIL", n, [f"must not fire, but fired {n}x"], instances[0], instances)
        return EventResult(spec, "PASS", 0, [], None, [])

    if n == 0:
        return EventResult(spec, "FAIL", 0, ["event not fired"], None, [])

    # An instance with all params correct wins; otherwise show the closest one.
    scored = [(check_params(spec, e.params), e) for e in instances]
    good = [e for probs, e in scored if not probs]
    reasons: List[str] = []
    if good:
        matched = good[0]
        valid = len(good)
    else:
        probs, matched = min(scored, key=lambda pe: len(pe[0]))
        reasons.extend(probs)
        valid = 0

    if valid and valid < spec.min_count:
        reasons.append(f"expected at least {spec.min_count} valid, got {valid}")
    if spec.max_count is not None and n > spec.max_count:
        reasons.append(f"expected at most {spec.max_count}, fired {n}x")

    return EventResult(spec, "FAIL" if reasons else "PASS", n, reasons, matched, instances)


def run_check(spec: Spec, events: List[CapturedEvent], log_path: str = "") -> Report:
    results = [check_event(s, events) for s in spec.events]
    names = {s.name for s in spec.events}
    unspecified = dict(Counter(e.name for e in events if e.name not in names))
    return Report(spec, results, unspecified, events, log_path)
