"""Turnaround-time analysis over the rows that passed the data-quality rules.

Definitions (all minutes):
  order_to_collect = collected - ordered      transport = received - collected
  in_lab           = verified - received      total     = verified - ordered
A target applies to the policy basis (total by default) and a specimen is within target when
its basis time is less than or equal to the target. Hour of day and shift come from the order
time. Percentiles use the method in lab_tat.stats.
"""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime

from lab_tat.loader import Dataset
from lab_tat.model import Row
from lab_tat.policy import BASES, Policy
from lab_tat.stats import median, pct, percentile, summary

INTERVALS = ("order_to_collect", "transport", "in_lab", "total")
DIMENSIONS = ("test", "priority", "location", "shift", "hour")
MIN_P99_GROUP = 20
MIN_BOTTLENECK_MISSES = 5
OUTLIER_LIMIT = 25
CONTROL_SIGMA = 3


@dataclass(frozen=True)
class Rec:
    """One usable specimen with its intervals."""

    line: int
    accession: str
    test: str
    priority: str
    location: str
    shift: str
    hour: int
    day: date
    ordered: datetime
    order_to_collect: float
    transport: float
    in_lab: float
    total: float
    critical: bool
    call: float | None

    def value(self, name: str) -> float:
        return float(getattr(self, name))

    def basis(self, basis: str) -> float:
        return sum(self.value(p) for p in BASES[basis])

    def label(self, dim: str) -> str:
        return f"{self.hour:02d}" if dim == "hour" else str(getattr(self, dim))


def _mins(a: datetime, b: datetime) -> float:
    return (b - a).total_seconds() / 60


def make_rec(row: Row, policy: Policy) -> Rec:
    o, c, r, v = (row.time(n) for n in ("ordered", "collected", "received", "verified"))
    assert o and c and r and v
    called = row.time("called")
    return Rec(row.line, row.accession, row.test, row.priority, row.location, policy.shift_of(o),
               o.hour, o.date(), o, _mins(o, c), _mins(c, r), _mins(r, v), _mins(o, v),
               row.critical, _mins(v, called) if called else None)


def usable_recs(ds: Dataset, policy: Policy) -> list[Rec]:
    blocked = ds.blocked
    return [make_rec(r, policy) for r in ds.rows
            if r.status == "final" and r.line not in blocked]


def interval_summary(recs: list[Rec]) -> dict[str, dict[str, float]]:
    return {k: summary([r.value(k) for r in recs]) for k in INTERVALS}


def breakdown(recs: list[Rec], dim: str, order: list[str] | None = None) -> list[dict]:
    groups: dict[str, list[Rec]] = defaultdict(list)
    for r in recs:
        groups[r.label(dim)].append(r)
    keys = [k for k in (order or sorted(groups)) if k in groups]
    keys += sorted(k for k in groups if k not in keys)
    return [{"key": k, "n": len(groups[k]), **interval_summary(groups[k])} for k in keys]


def _within(rec: Rec, policy: Policy) -> bool | None:
    t = policy.target(rec.test, rec.priority)
    return None if t is None else rec.basis(policy.basis) <= t


def target_rows(recs: list[Rec], policy: Policy) -> list[dict]:
    out = []
    for code, tp in policy.tests.items():
        for pr in tp.priorities:
            target = tp.targets.get(pr)
            sub = [r for r in recs if r.test == code and r.priority == pr]
            if target is None or not sub:
                continue
            ok = sum(r.basis(policy.basis) <= target for r in sub)
            out.append({"test": code, "priority": pr, "target": target, "n": len(sub),
                        "within": ok, "pct": pct(ok, len(sub))})
    return out


def target_totals(recs: list[Rec], policy: Policy, dim: str) -> list[dict]:
    """Percent within target by priority and one more dimension (location or shift)."""
    cells: dict[tuple[str, str], list[bool]] = defaultdict(list)
    for r in recs:
        w = _within(r, policy)
        if w is not None:
            cells[(r.label(dim), r.priority)].append(w)
    rank = {"location": policy.locations, "shift": tuple(s.name for s in policy.shifts)}[dim]
    keys = sorted(cells, key=lambda k: (rank.index(k[0]) if k[0] in rank else 99,
                                        policy.priorities.index(k[1])
                                        if k[1] in policy.priorities else 99))
    return [{dim: k[0], "priority": k[1], "n": len(cells[k]), "within": sum(cells[k]),
             "pct": pct(sum(cells[k]), len(cells[k]))} for k in keys]


def outliers(recs: list[Rec], policy: Policy) -> list[dict]:
    groups: dict[tuple[str, str], list[float]] = defaultdict(list)
    for r in recs:
        groups[(r.test, r.priority)].append(r.basis(policy.basis))
    p99 = {k: percentile(v, policy.outlier_percentile) for k, v in groups.items()
           if len(v) >= MIN_P99_GROUP}
    out = []
    for r in recs:
        why = []
        cut = p99.get((r.test, r.priority))
        if cut is not None and r.basis(policy.basis) > cut:
            why.append(f"above p{policy.outlier_percentile:g}")
        t = policy.target(r.test, r.priority)
        if t is not None and r.basis(policy.basis) > t * policy.outlier_multiple:
            why.append(f"above {policy.outlier_multiple:g} x target")
        if why:
            part = max(BASES[policy.basis], key=r.value)
            out.append({"accession": r.accession, "test": r.test, "priority": r.priority,
                        "location": r.location, "ordered": r.ordered.strftime("%Y-%m-%dT%H:%M"),
                        "total": round(r.total, 1), "reason": " and ".join(why),
                        "longest": part})
    out.sort(key=lambda o: (-o["total"], o["accession"]))
    return out


def bottlenecks(recs: list[Rec], policy: Policy) -> list[dict]:
    """For each test and location, which interval drives the missed specimens.

    A missed specimen is attributed to the interval with the largest excess over the median of
    that interval for the same test and priority. Ties go to the earlier interval.
    """
    parts = BASES[policy.basis]
    med: dict[tuple[str, str, str], float] = {}
    base: dict[tuple[str, str], list[Rec]] = defaultdict(list)
    for r in recs:
        base[(r.test, r.priority)].append(r)
    for (t, p), rs in base.items():
        for part in parts:
            med[(t, p, part)] = median([x.value(part) for x in rs])
    groups: dict[tuple[str, str], dict] = {}
    for r in recs:
        tgt = policy.target(r.test, r.priority)
        if tgt is None:
            continue
        g = groups.setdefault((r.test, r.location),
                              {"n": 0, "misses": 0, "by": dict.fromkeys(parts, 0)})
        g["n"] += 1
        if r.basis(policy.basis) > tgt:
            g["misses"] += 1
            drv = max(parts, key=lambda p, r=r: r.value(p) - med[(r.test, r.priority, p)])
            g["by"][drv] += 1
    out = []
    for (t, loc), g in groups.items():
        if g["misses"] < MIN_BOTTLENECK_MISSES:
            continue
        drv = max(parts, key=lambda p: g["by"][p])
        out.append({"test": t, "location": loc, "n": g["n"], "misses": g["misses"],
                    "miss_pct": pct(g["misses"], g["n"]), "driver": drv,
                    "driver_pct": pct(g["by"][drv], g["misses"]), "by": g["by"]})
    out.sort(key=lambda b: (-b["misses"], b["test"], b["location"]))
    return out


def critical_calls(recs: list[Rec], policy: Policy) -> dict:
    """Verify-to-call minutes for usable critical results.

    Every count here comes from the same usable specimens, so "called" and "no call time" are
    parts of one total; a critical row left out for another finding is in neither.
    """
    crit = [r for r in recs if r.critical and r.call is not None]
    missing = sum(r.critical and r.call is None for r in recs)
    good = [r for r in crit if (r.call or 0) >= 0]
    limit = policy.critical_call_minutes

    def row(key: str, rs: list[Rec]) -> dict:
        calls = [r.call for r in rs if r.call is not None]
        ok = sum(c <= limit for c in calls)
        return {"key": key, "n": len(calls), "within": ok, "pct": pct(ok, len(calls)),
                **summary(calls)}

    by_loc = [row(loc, [r for r in good if r.location == loc]) for loc in policy.locations]
    by_test = [row(t, [r for r in good if r.test == t]) for t in policy.tests]
    return {"limit": limit, "overall": row("all", good), "negative": len(crit) - len(good),
            "missing_call": missing,
            "by_location": [x for x in by_loc if x["n"]], "by_test": [x for x in by_test if x["n"]]}


def trend(recs: list[Rec], policy: Policy) -> dict:
    """Daily percent of STAT specimens within target, with a p-chart (3 sigma binomial limits)."""
    days: dict[date, list[bool]] = defaultdict(list)
    for r in recs:
        if r.priority == policy.stat_priority:
            w = _within(r, policy)
            if w is not None:
                days[r.day].append(w)
    n_all = sum(len(v) for v in days.values())
    ok_all = sum(sum(v) for v in days.values())
    center = ok_all / n_all if n_all else 0.0
    points = []
    for d in sorted(days):
        n, ok = len(days[d]), sum(days[d])
        sd = math.sqrt(center * (1 - center) / n)
        ucl, lcl = min(1.0, center + CONTROL_SIGMA * sd), max(0.0, center - CONTROL_SIGMA * sd)
        p = ok / n
        flag = "below" if p < lcl else "above" if p > ucl else ""
        points.append({"date": d.isoformat(), "n": n, "within": ok, "pct": round(100 * p, 1),
                       "lcl": round(100 * lcl, 1), "ucl": round(100 * ucl, 1), "flag": flag})
    return {"center": round(100 * center, 1), "n": n_all, "points": points,
            "signals": [p["date"] for p in points if p["flag"]]}


def find_story(recs: list[Rec], policy: Policy) -> dict | None:
    """The STAT test, location and shift whose percent within target falls hardest on one date.

    For every group the split date with the biggest drop (before minus after, in percentage
    points) is found with at least story_min_side specimens on each side. The largest drop
    over story_min_drop wins; the interval whose median rose most names the driver.
    """
    groups: dict[tuple[str, str, str], list[Rec]] = defaultdict(list)
    for r in recs:
        if r.priority == policy.stat_priority and policy.target(r.test, r.priority) is not None:
            groups[(r.test, r.location, r.shift)].append(r)
    best: tuple[float, tuple[str, str, str], int, list[Rec]] | None = None
    side = policy.story_min_side
    for key in sorted(groups):
        rs = sorted(groups[key], key=lambda r: (r.ordered, r.accession))
        hits = [r.basis(policy.basis) <= (policy.target(r.test, r.priority) or 0) for r in rs]
        total_ok = sum(hits)
        run = 0
        for i in range(1, len(rs)):
            run += hits[i - 1]
            if rs[i].day == rs[i - 1].day:
                continue
            nb, na = i, len(rs) - i
            if nb < side or na < side:
                continue
            drop = 100 * (run / nb - (total_ok - run) / na)
            if best is None or drop > best[0]:
                best = (drop, key, i, rs)
    if best is None or best[0] < policy.story_min_drop:
        return None
    drop, (test, loc, shift), i, rs = best
    before, after = rs[:i], rs[i:]
    t = policy.target(test, policy.stat_priority) or 0

    def ok(xs: list[Rec]) -> int:
        return sum(r.basis(policy.basis) <= t for r in xs)

    parts = BASES[policy.basis]
    deltas = {p: median([r.value(p) for r in after]) - median([r.value(p) for r in before])
              for p in parts}
    driver = max(parts, key=lambda p: deltas[p])
    story = {"test": test, "location": loc, "shift": shift, "priority": policy.stat_priority,
             "date": after[0].day.isoformat(), "n_before": len(before), "n_after": len(after),
             "pct_before": pct(ok(before), len(before)), "pct_after": pct(ok(after), len(after)),
             "drop": round(drop, 1), "driver": driver,
             "driver_before": round(median([r.value(driver) for r in before]), 1),
             "driver_after": round(median([r.value(driver) for r in after]), 1)}
    story["text"] = (
        f"{loc} {story['priority']} {test} ordered on {shift} shift: {story['pct_before']}% "
        f"within target before {story['date']}, {story['pct_after']}% from then on "
        f"({story['n_before']} and {story['n_after']} specimens). The {driver.replace('_', '-')} "
        f"interval rose from a median of {story['driver_before']} to {story['driver_after']} "
        "minutes.")
    return story


@dataclass
class Analysis:
    policy: Policy
    dataset: Dataset
    recs: list[Rec]
    totals: dict
    breakdowns: dict[str, list[dict]]
    overall: dict[str, dict[str, float]]
    targets: list[dict]
    target_locations: list[dict]
    target_shifts: list[dict]
    outliers: list[dict]
    bottlenecks: list[dict]
    critical: dict
    trend: dict
    story: dict | None


def analyze(ds: Dataset, policy: Policy) -> Analysis:
    recs = usable_recs(ds, policy)
    shifts = [s.name for s in policy.shifts]
    order = {"test": list(policy.tests), "priority": list(policy.priorities),
             "location": list(policy.locations), "shift": shifts,
             "hour": [f"{h:02d}" for h in range(24)]}
    tgt = target_rows(recs, policy)
    outs = outliers(recs, policy)
    cancelled = sum(r.status == "cancelled" for r in ds.rows)
    flagged = len({i.line for i in ds.issues})
    error_rows = len(ds.blocked)
    within = sum(t["within"] for t in tgt)
    n_t = sum(t["n"] for t in tgt)
    totals = {"rows": len(ds.rows), "usable": len(recs), "cancelled": cancelled,
              "flagged_rows": flagged, "error_rows": error_rows,
              "left_out": len(ds.rows) - len(recs), "issues": len(ds.issues),
              "errors": sum(i.severity == "error" for i in ds.issues),
              "warnings": sum(i.severity == "warning" for i in ds.issues),
              "within_target": within, "with_target": n_t, "pct_within": pct(within, n_t),
              "outliers": len(outs),
              "first_day": min((r.day.isoformat() for r in recs), default=""),
              "last_day": max((r.day.isoformat() for r in recs), default="")}
    return Analysis(
        policy, ds, recs, totals, {d: breakdown(recs, d, order[d]) for d in DIMENSIONS},
        interval_summary(recs), tgt, target_totals(recs, policy, "location"),
        target_totals(recs, policy, "shift"), outs, bottlenecks(recs, policy),
        critical_calls(recs, policy), trend(recs, policy),
        find_story(recs, policy))
