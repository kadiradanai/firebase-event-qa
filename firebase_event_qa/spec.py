"""Load and validate an event spec (JSON, or YAML if PyYAML is installed).

Spec shape::

    {
      "name": "Checkout flow",
      "strict_params": false,
      "events": [
        {"name": "screen_view", "params": {"screen_name": "Home"}},
        {"name": "purchase", "min_count": 1,
         "params": {
           "currency": {"one_of": ["USD", "EUR"]},
           "value":    {"type": "number", "min": 0},
           "transaction_id": {"pattern": "^T-\\\\d+$"},
           "coupon":   {"type": "string", "optional": true}
         }},
        {"name": "app_exception", "absent": true}
      ]
    }

A param rule may be a plain value (shorthand for ``{"equals": value}``) or an
object with any of: type, equals, one_of, pattern, min, max, optional.
"""

import json
import os
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

TYPES = {"string", "number", "integer", "boolean", "array", "any"}
RULE_KEYS = {"type", "equals", "one_of", "pattern", "min", "max", "optional", "description"}


class SpecError(ValueError):
    pass


@dataclass
class ParamRule:
    name: str
    type: str = "any"
    equals: Any = None
    has_equals: bool = False
    one_of: Optional[List[Any]] = None
    pattern: Optional[str] = None
    min: Optional[float] = None
    max: Optional[float] = None
    optional: bool = False


@dataclass
class EventSpec:
    name: str
    params: List[ParamRule] = field(default_factory=list)
    min_count: int = 1
    max_count: Optional[int] = None
    absent: bool = False
    strict_params: bool = False
    description: str = ""


@dataclass
class Spec:
    name: str
    events: List[EventSpec]
    path: str = ""


def _rule(event: str, pname: str, raw: Any) -> ParamRule:
    if not isinstance(raw, dict):
        return ParamRule(pname, equals=raw, has_equals=True)
    unknown = set(raw) - RULE_KEYS
    if unknown:
        raise SpecError(f"{event}.{pname}: unknown rule key(s) {sorted(unknown)}")
    t = raw.get("type", "any")
    if t not in TYPES:
        raise SpecError(f"{event}.{pname}: type must be one of {sorted(TYPES)}, got {t!r}")
    return ParamRule(
        pname, type=t, equals=raw.get("equals"), has_equals="equals" in raw,
        one_of=raw.get("one_of"), pattern=raw.get("pattern"),
        min=raw.get("min"), max=raw.get("max"), optional=bool(raw.get("optional", False)),
    )


def parse_spec(data: Dict[str, Any], path: str = "") -> Spec:
    if not isinstance(data, dict) or not isinstance(data.get("events"), list):
        raise SpecError("spec must be an object with an 'events' list")
    strict_default = bool(data.get("strict_params", False))
    events = []
    for i, e in enumerate(data["events"]):
        if not isinstance(e, dict) or not e.get("name"):
            raise SpecError(f"events[{i}]: each event needs a 'name'")
        params = e.get("params") or {}
        if not isinstance(params, dict):
            raise SpecError(f"{e['name']}: 'params' must be an object")
        events.append(EventSpec(
            name=e["name"],
            params=[_rule(e["name"], k, v) for k, v in params.items()],
            min_count=int(e.get("min_count", 1)),
            max_count=e.get("max_count"),
            absent=bool(e.get("absent", False)),
            strict_params=bool(e.get("strict_params", strict_default)),
            description=e.get("description", ""),
        ))
    return Spec(name=data.get("name") or os.path.basename(path) or "spec", events=events, path=path)


def load_spec(path: str) -> Spec:
    with open(path, encoding="utf-8") as f:
        text = f.read()
    if path.lower().endswith((".yaml", ".yml")):
        try:
            import yaml  # type: ignore
        except ImportError:
            raise SpecError("YAML specs need PyYAML: pip install pyyaml (or use a .json spec)")
        data = yaml.safe_load(text)
    else:
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise SpecError(f"{path}: invalid JSON ({exc})")
    return parse_spec(data, path)
