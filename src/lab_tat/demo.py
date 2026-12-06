"""Seeded generator for the synthetic demo: orders, one planted story and planted data faults.

Everything comes from one random.Random(seed) and fixed dates, so the output is the same on
every machine. No real specimen, patient or lab is described.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

from lab_tat.model import COLUMNS
from lab_tat.policy import POLICY_TOML
from lab_tat.timeparse import fmt

SEED = 20260105
START = datetime(2026, 1, 5)
DAYS = 35
STORY_DATE = datetime(2026, 1, 26)
AS_OF = datetime(2026, 2, 10)

# Planted data faults: rule id to how many times the demo plants it.
PLANTED = {"LT001": 3, "LT002": 3, "LT003": 3, "LT004": 2, "LT005": 4, "LT006": 3, "LT007": 3,
           "LT008": 2, "LT009": 3, "LT010": 3, "LT011": 4, "LT012": 2, "LT013": 2}
CANCELLED_CLEAN = 14

LOCATIONS = ("ED", "ICU", "MED", "SURG", "OPD")
# Weekday orders per day by test and location (ED, ICU, MED, SURG, OPD).
VOLUME = {"TROP": (12, 2, 3, 1, 0), "BMP": (6, 4, 8, 5, 6), "CBC": (6, 4, 8, 6, 8),
          "LACT": (4, 4, 1, 1, 0), "INR": (1, 2, 3, 3, 4), "UA": (3, 0, 2, 1, 5)}
STAT_SHARE = {"ED": 0.85, "ICU": 0.7, "MED": 0.15, "SURG": 0.15, "OPD": 0.03}
# Median minutes. order to collect and transport by location; in-lab by test.
COLLECT = {"STAT": {"ED": 8, "ICU": 10, "MED": 18, "SURG": 24, "OPD": 10},
           "ROUTINE": {"ED": 25, "ICU": 30, "MED": 45, "SURG": 45, "OPD": 15}}
TRANSPORT = {"STAT": {"ED": 6, "ICU": 8, "MED": 10, "SURG": 10, "OPD": 12},
             "ROUTINE": {"ED": 15, "ICU": 20, "MED": 25, "SURG": 25, "OPD": 30}}
IN_LAB = {"STAT": {"TROP": 22, "BMP": 25, "CBC": 18, "LACT": 20, "INR": 28, "UA": 30},
          "ROUTINE": {"TROP": 55, "BMP": 70, "CBC": 50, "LACT": 60, "INR": 70, "UA": 60}}
CALL_MEDIAN = {"ICU": 6, "ED": 8, "MED": 12, "SURG": 12, "OPD": 18}
CRITICAL_SHARE = {"TROP": 0.06, "BMP": 0.06, "LACT": 0.08, "INR": 0.05}
# Relative order volume by hour of day.
HOURS = {
    "ED": [3, 2, 2, 2, 2, 2, 3, 4, 5, 6, 6, 6, 6, 6, 6, 6, 6, 6, 6, 6, 5, 5, 4, 4],
    "ICU": [2, 2, 2, 2, 3, 8, 10, 6, 3, 3, 3, 3, 3, 3, 3, 3, 3, 3, 3, 3, 3, 2, 2, 2],
    "MED": [1, 1, 1, 1, 2, 8, 10, 6, 3, 3, 3, 3, 2, 2, 3, 3, 3, 3, 2, 2, 2, 1, 1, 1],
    "SURG": [1, 1, 1, 1, 2, 7, 9, 6, 3, 3, 3, 3, 2, 2, 3, 3, 3, 3, 2, 2, 2, 1, 1, 1],
    "OPD": [0, 0, 0, 0, 0, 0, 0, 6, 9, 9, 8, 7, 4, 6, 8, 7, 5, 2, 0, 0, 0, 0, 0, 0],
}


@dataclass
class Spec:
    idx: int
    test: str
    priority: str
    location: str
    ordered: datetime
    collected: datetime | None
    received: datetime | None
    verified: datetime | None
    critical: bool = False
    called: datetime | None = None
    status: str = "final"
    dup_of: int | None = None
    raw: dict[str, str] = field(default_factory=dict)  # overrides applied last


def _lognormal(rng: random.Random, med: float, sigma: float, floor: float = 1.0) -> int:
    return max(int(floor), round(med * math.exp(sigma * rng.gauss(0, 1))))


def _hour(rng: random.Random, loc: str) -> int:
    return rng.choices(range(24), weights=HOURS[loc])[0]


def _make(rng: random.Random, idx: int, day: datetime, test: str, loc: str) -> Spec:
    pr = "ROUTINE" if test == "UA" else (
        "STAT" if rng.random() < STAT_SHARE[loc] else "ROUTINE")
    ordered = day + timedelta(hours=_hour(rng, loc), minutes=rng.randrange(60))
    c = _lognormal(rng, COLLECT[pr][loc], 0.45)
    t = _lognormal(rng, TRANSPORT[pr][loc], 0.4)
    lab = _lognormal(rng, IN_LAB[pr][test], 0.35)
    night = ordered.hour >= 23 or ordered.hour < 7
    if test == "TROP" and loc == "ED" and pr == "STAT" and night and day >= STORY_DATE:
        t += rng.randrange(30, 51)
    collected = ordered + timedelta(minutes=c)
    received = collected + timedelta(minutes=t)
    verified = received + timedelta(minutes=lab)
    spec = Spec(idx, test, pr, loc, ordered, collected, received, verified)
    if rng.random() < CRITICAL_SHARE.get(test, 0):
        spec.critical = True
        spec.called = verified + timedelta(minutes=_lognormal(rng, CALL_MEDIAN[loc], 0.6, 0))
    return spec


def _cancel(rng: random.Random, spec: Spec) -> None:
    spec.status = "cancelled"
    spec.critical, spec.called = False, None
    spec.received = spec.verified = None
    if rng.random() < 0.5:
        spec.collected = None


def build_specs(seed: int = SEED) -> tuple[list[Spec], dict[str, int]]:
    rng = random.Random(seed)
    specs: list[Spec] = []
    for d in range(DAYS):
        day = START + timedelta(days=d)
        scale = 0.7 if day.weekday() >= 5 else 1.0
        for test, counts in VOLUME.items():
            for loc, n in zip(LOCATIONS, counts, strict=True):
                k = n * scale
                n_today = int(k) + (1 if rng.random() < k - int(k) else 0)
                for _ in range(n_today):
                    specs.append(_make(rng, len(specs), day, test, loc))
    last_day = START + timedelta(days=DAYS - 1)
    base = [s for s in specs if not s.critical and s.ordered.date() != last_day.date()]
    final_day = [s for s in specs if not s.critical and s.ordered.date() == last_day.date()
                 and s.ordered.hour < 12]
    used: set[int] = set()

    def pick(pool: list[Spec], n: int) -> list[Spec]:
        got = rng.sample([s for s in pool if s.idx not in used], n)
        used.update(s.idx for s in got)
        return got

    for s in pick(base, CANCELLED_CLEAN):
        _cancel(rng, s)
    free = [s for s in base if s.status == "final"]
    for s in pick(free, PLANTED["LT002"]):
        s.collected = s.ordered - timedelta(minutes=rng.randrange(5, 20))
    for s in pick(free, PLANTED["LT003"]):
        assert s.collected
        s.received = s.collected - timedelta(minutes=rng.randrange(3, 12))
    for s in pick(free, PLANTED["LT004"]):
        assert s.received
        s.verified = s.received - timedelta(minutes=rng.randrange(2, 9))
    missing = ("collected", "received", "verified", "verified")
    for s, name in zip(pick(free, PLANTED["LT005"]), missing, strict=True):
        setattr(s, name, None)
    for s in pick(final_day, PLANTED["LT006"]):
        s.verified = AS_OF + timedelta(hours=rng.randrange(2, 20))
    for s, code in zip(pick(free, PLANTED["LT007"]), ("TSH", "TSH", "HCG"), strict=True):
        s.test = code
    for s, loc in zip(pick(free, PLANTED["LT008"]), ("XRAY", "CLINIC"), strict=True):
        s.location = loc
    ua = pick([x for x in free if x.test == "UA"], 2)
    for s in ua:
        s.priority = "STAT"
    pick([x for x in free if x.test == "BMP"], 1)[0].priority = "URGENT"
    bad = pick(free, PLANTED["LT010"])
    bad[0].raw["collected"] = "10:42"
    bad[1].raw["verified"] = "2026-02-30T09:00"
    bad[2].raw["critical"] = "maybe"
    for s in pick([x for x in free if x.ordered < datetime(2026, 1, 30)], PLANTED["LT012"]):
        assert s.collected and s.received and s.verified
        for name in ("collected", "received", "verified"):
            setattr(s, name, getattr(s, name) + timedelta(days=9))
    for s in pick(free, PLANTED["LT013"]):
        s.status = "cancelled"
        s.verified = s.received + timedelta(minutes=30) if s.received else s.ordered
    crit = [x for x in specs if x.critical and x.status == "final" and x.idx not in used]
    for s in pick(crit, PLANTED["LT011"]):
        s.called = None
    for s in pick(free, PLANTED["LT001"]):
        specs.append(Spec(len(specs), s.test, s.priority, s.location, s.ordered, s.collected,
                          s.received, s.verified, dup_of=s.idx))
    return specs, dict(PLANTED)


def _cell(spec: Spec, name: str) -> str:
    if name in spec.raw:
        return spec.raw[name]
    v = getattr(spec, name)
    return fmt(v) if isinstance(v, datetime) else ""


def orders_csv(seed: int = SEED) -> str:
    specs, _ = build_specs(seed)
    specs.sort(key=lambda s: (s.ordered, s.idx))
    num: dict[int, int] = {}
    lines = [",".join(COLUMNS)]
    for s in specs:
        base = s.dup_of if s.dup_of is not None else s.idx
        if base not in num:
            num[base] = len(num) + 1
        crit = s.raw.get("critical", "Y" if s.critical else "")
        cells = {"accession": f"AC{num[base]:06d}", "test": s.test, "priority": s.priority,
                 "location": s.location, "critical": crit, "status": s.status if
                 s.status == "cancelled" else "final"}
        for name in ("ordered", "collected", "received", "verified", "called"):
            cells[name] = _cell(s, name)
        lines.append(",".join(cells[c] for c in COLUMNS))
    return "\n".join(lines) + "\n"


def write_demo(folder: str | Path, inputs_only: bool = False) -> list[Path]:
    """Write orders.csv and policy.toml, then every output unless inputs_only."""
    from lab_tat.analysis import analyze
    from lab_tat.html_report import to_html
    from lab_tat.loader import load_text
    from lab_tat.policy import load_policy_text
    from lab_tat.reports import issues_csv, to_json, to_text

    out = Path(folder)
    (out / "out").mkdir(parents=True, exist_ok=True)
    text = orders_csv()
    files = {out / "orders.csv": text, out / "policy.toml": POLICY_TOML}
    if not inputs_only:
        policy = load_policy_text(POLICY_TOML)
        an = analyze(load_text(text, policy), policy)
        files[out / "out" / "issues.csv"] = issues_csv(an)
        files[out / "out" / "report.txt"] = to_text(an)
        files[out / "out" / "report.json"] = to_json(an)
        files[out / "out" / "report.html"] = to_html(an)
    for p, t in files.items():
        p.write_text(t, encoding="utf-8", newline="\n")
    return list(files)
