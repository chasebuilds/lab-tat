"""The local policy: tests, targets, shifts, locations and thresholds, read from TOML.

Every number in the policy is an example of a local rule a lab might set. None of it is an
accreditation requirement or a published standard; edit the file to match your own.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from lab_tat.timeparse import ParseError, parse_timestamp

BASES = {
    "total": ("order_to_collect", "transport", "in_lab"),
    "collect_to_verify": ("transport", "in_lab"),
    "in_lab": ("in_lab",),
}

POLICY_TOML = """\
# lab-tat policy. These are LOCAL POLICY EXAMPLES for a made-up lab, not accreditation
# requirements and not published standards. Edit them to match your own lab.

[policy]
name = "Example local TAT policy"
# Timestamps after this moment count as "in the future" (LT006). Leave it out to skip the check.
as_of = "2026-02-10T00:00"
# Which stretch a target applies to: total (order to verify), collect_to_verify, or in_lab.
basis = "total"
stat_priority = "STAT"
# An interval longer than this many days is implausible (LT012).
max_interval_days = 7
# A specimen is an outlier beyond its test and priority p99, or beyond target times this.
outlier_multiple = 3
outlier_percentile = 99
# Critical value policy: minutes from verification to the phone call.
critical_call_minutes = 15
# Story finder: smallest drop (percentage points) and smallest group on each side of the date.
story_min_drop = 20
story_min_side = 15

[shifts]
day = "07:00-15:00"
evening = "15:00-23:00"
night = "23:00-07:00"

[locations]
names = ["ED", "ICU", "MED", "SURG", "OPD"]

[priorities]
names = ["STAT", "ROUTINE"]

[tests.TROP]
name = "Troponin I"
priorities = ["STAT", "ROUTINE"]
target_minutes = { STAT = 60, ROUTINE = 240 }
critical_values = true

[tests.BMP]
name = "Basic metabolic panel"
priorities = ["STAT", "ROUTINE"]
target_minutes = { STAT = 60, ROUTINE = 240 }
critical_values = true

[tests.CBC]
name = "Complete blood count"
priorities = ["STAT", "ROUTINE"]
target_minutes = { STAT = 60, ROUTINE = 240 }
critical_values = false

[tests.LACT]
name = "Lactate"
priorities = ["STAT", "ROUTINE"]
target_minutes = { STAT = 45, ROUTINE = 180 }
critical_values = true

[tests.INR]
name = "Prothrombin time / INR"
priorities = ["STAT", "ROUTINE"]
target_minutes = { STAT = 60, ROUTINE = 240 }
critical_values = true

[tests.UA]
name = "Urinalysis"
priorities = ["ROUTINE"]
target_minutes = { ROUTINE = 240 }
critical_values = false
"""


class PolicyError(ValueError):
    """The policy file is unreadable or inconsistent."""


@dataclass(frozen=True)
class TestPolicy:
    __test__ = False
    code: str
    name: str
    priorities: tuple[str, ...]
    targets: dict[str, float]
    critical_values: bool = False


@dataclass(frozen=True)
class Shift:
    name: str
    start: int  # minute of day, inclusive
    end: int  # minute of day, exclusive; may be less than start (wraps midnight)

    def contains(self, minute: int) -> bool:
        if self.start < self.end:
            return self.start <= minute < self.end
        return minute >= self.start or minute < self.end


@dataclass(frozen=True)
class Policy:
    name: str
    as_of: datetime | None
    basis: str
    stat_priority: str
    max_interval_days: float
    outlier_multiple: float
    outlier_percentile: float
    critical_call_minutes: float
    story_min_drop: float
    story_min_side: int
    shifts: tuple[Shift, ...]
    locations: tuple[str, ...]
    priorities: tuple[str, ...]
    tests: dict[str, TestPolicy] = field(default_factory=dict)

    def shift_of(self, when: datetime) -> str:
        minute = when.hour * 60 + when.minute
        return next(s.name for s in self.shifts if s.contains(minute))

    def target(self, test: str, priority: str) -> float | None:
        t = self.tests.get(test)
        return t.targets.get(priority) if t else None


def _num(table: dict[str, Any], key: str, default: float, lo: float = 0.0) -> float:
    v = table.get(key, default)
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v <= lo:
        raise PolicyError(f"policy.{key} must be a number greater than {lo:g}")
    return float(v)


def _hm(text: str) -> int:
    try:
        h, m = text.split(":")
        hh, mm = int(h), int(m)
    except ValueError as e:
        raise PolicyError(f"bad clock time {text!r}, want HH:MM") from e
    if not (0 <= hh <= 24 and 0 <= mm < 60) or (hh == 24 and mm):
        raise PolicyError(f"bad clock time {text!r}")
    return (hh * 60 + mm) % 1440


def _names(table: dict[str, Any], what: str) -> tuple[str, ...]:
    v = table.get("names")
    if not isinstance(v, list) or not v or not all(isinstance(x, str) and x.strip() for x in v):
        raise PolicyError(f"{what}.names must be a non-empty list of strings")
    out = tuple(x.strip().upper() for x in v)
    if len(set(out)) != len(out):
        raise PolicyError(f"{what}.names has a duplicate")
    return out


def _shifts(table: dict[str, Any]) -> tuple[Shift, ...]:
    if not table:
        raise PolicyError("shifts must name at least one shift")
    out = []
    for name, span in table.items():
        if not isinstance(span, str) or span.count("-") != 1:
            raise PolicyError(f"shift {name} must look like 07:00-15:00")
        a, b = span.split("-")
        out.append(Shift(name, _hm(a.strip()), _hm(b.strip())))
    for minute in range(1440):
        hits = [s.name for s in out if s.contains(minute)]
        if len(hits) != 1:
            raise PolicyError("shifts must cover every minute of the day exactly once")
    return tuple(out)


def _test(code: str, raw: Any, priorities: tuple[str, ...]) -> TestPolicy:
    if not isinstance(raw, dict):
        raise PolicyError(f"tests.{code} must be a table")
    pr = raw.get("priorities", list(priorities))
    if not isinstance(pr, list) or not pr:
        raise PolicyError(f"tests.{code}.priorities must be a non-empty list")
    pr_t = tuple(str(x).strip().upper() for x in pr)
    for p in pr_t:
        if p not in priorities:
            raise PolicyError(f"tests.{code} allows {p}, which is not in priorities.names")
    targets: dict[str, float] = {}
    tm = raw.get("target_minutes", {})
    if not isinstance(tm, dict):
        raise PolicyError(f"tests.{code}.target_minutes must be a table")
    for k, v in tm.items():
        key = str(k).strip().upper()
        if key not in pr_t:
            raise PolicyError(f"tests.{code} has a target for {key}, which it does not allow")
        if isinstance(v, bool) or not isinstance(v, (int, float)) or v <= 0:
            raise PolicyError(f"tests.{code}.target_minutes.{k} must be greater than zero")
        targets[key] = float(v)
    cv = raw.get("critical_values", False)
    if not isinstance(cv, bool):
        raise PolicyError(f"tests.{code}.critical_values must be true or false")
    return TestPolicy(code, str(raw.get("name", code)), pr_t, targets, cv)


def parse_policy(data: dict[str, Any]) -> Policy:
    pol = data.get("policy", {})
    if not isinstance(pol, dict):
        raise PolicyError("[policy] must be a table")
    as_of = None
    if "as_of" in pol:
        try:
            as_of = parse_timestamp(str(pol["as_of"]))
        except ParseError as e:
            raise PolicyError(f"policy.as_of: {e}") from e
    basis = pol.get("basis", "total")
    if basis not in BASES:
        raise PolicyError(f"policy.basis must be one of {', '.join(BASES)}")
    pct = _num(pol, "outlier_percentile", 99)
    if pct > 100:
        raise PolicyError("policy.outlier_percentile must be at most 100")
    priorities = _names(data.get("priorities", {}), "priorities")
    stat = str(pol.get("stat_priority", "STAT")).strip().upper()
    if stat not in priorities:
        raise PolicyError("policy.stat_priority must be one of priorities.names")
    raw_tests = data.get("tests", {})
    if not isinstance(raw_tests, dict) or not raw_tests:
        raise PolicyError("the policy needs at least one [tests.CODE] table")
    tests = {c.strip().upper(): _test(c.strip().upper(), r, priorities)
             for c, r in raw_tests.items()}
    return Policy(
        name=str(pol.get("name", "local policy")), as_of=as_of, basis=basis, stat_priority=stat,
        max_interval_days=_num(pol, "max_interval_days", 7), outlier_multiple=_num(
            pol, "outlier_multiple", 3), outlier_percentile=pct,
        critical_call_minutes=_num(pol, "critical_call_minutes", 15),
        story_min_drop=_num(pol, "story_min_drop", 20),
        story_min_side=int(_num(pol, "story_min_side", 15)),
        shifts=_shifts(data.get("shifts", {})),
        locations=_names(data.get("locations", {}), "locations"), priorities=priorities,
        tests=tests)


def load_policy_text(text: str) -> Policy:
    try:
        return parse_policy(tomllib.loads(text))
    except tomllib.TOMLDecodeError as e:
        raise PolicyError(f"policy is not valid TOML: {e}") from e


def load_policy(path: str | Path | None) -> Policy:
    if path is None:
        return default_policy()
    try:
        text = Path(path).read_text(encoding="utf-8")
    except OSError as e:
        raise PolicyError(f"cannot read policy {path}: {e}") from e
    return load_policy_text(text)


def default_policy() -> Policy:
    return load_policy_text(POLICY_TOML)
