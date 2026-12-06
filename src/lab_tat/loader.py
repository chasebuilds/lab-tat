"""Read the orders CSV into rows and run every data-quality check."""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass
from pathlib import Path

from lab_tat.model import TIME_FIELDS, Issue, Row
from lab_tat.policy import Policy
from lab_tat.rules import NON_BLOCKING
from lab_tat.timeparse import ParseError, parse_timestamp

REQUIRED_COLUMNS = ("accession", "test", "priority", "location", "ordered", "collected",
                    "received", "verified")
# (earlier, later, rule) for the three out-of-order checks.
ORDER_CHECKS = (("ordered", "collected", "LT002"), ("collected", "received", "LT003"),
                ("received", "verified", "LT004"))
REQUIRED_TIMES = ("ordered", "collected", "received", "verified")


class InputError(ValueError):
    """The orders file cannot be read as a table of specimens."""


@dataclass
class Dataset:
    rows: list[Row]
    issues: list[Issue]

    @property
    def blocked(self) -> set[int]:
        """Lines whose row stays out of the interval statistics."""
        return {i.line for i in self.issues if i.rule not in NON_BLOCKING}


def _parse_row(raw: dict[str, str], line: int, issues: list[Issue]) -> Row:
    acc = raw.get("accession", "").strip()

    def flag(rule: str, fld: str, text: str) -> None:
        issues.append(Issue(rule, line, acc, fld, text))

    if not acc:
        flag("LT010", "accession", "accession is blank")
    status_raw = raw.get("status", "").strip().lower()
    status = "cancelled" if status_raw == "cancelled" else "final"
    if status_raw not in ("", "final", "cancelled"):
        flag("LT010", "status", f"status {raw.get('status', '').strip()!r} is not final or "
             "cancelled")
    crit_raw = raw.get("critical", "").strip().upper()
    if crit_raw not in ("", "Y", "N"):
        flag("LT010", "critical", f"critical flag {raw.get('critical', '').strip()!r} is not "
             "Y or N")
    row = Row(line, acc, raw.get("test", "").strip().upper(),
              raw.get("priority", "").strip().upper(), raw.get("location", "").strip().upper(),
              status, crit_raw == "Y", raw)
    for name in TIME_FIELDS:
        text = raw.get(name, "").strip()
        if not text:
            row.times[name] = None
            continue
        try:
            row.times[name] = parse_timestamp(text)
        except ParseError as e:
            row.times[name] = None
            row.unreadable.add(name)
            flag("LT010", name, str(e))
    return row


def _check_row(row: Row, policy: Policy, issues: list[Issue]) -> None:
    def flag(rule: str, fld: str, text: str) -> None:
        issues.append(Issue(rule, row.line, row.accession, fld, text))

    test = policy.tests.get(row.test)
    if test is None:
        flag("LT007", "test", f"test code {row.test or '(blank)'} is not in the policy")
    if row.location not in policy.locations:
        flag("LT008", "location", f"location {row.location or '(blank)'} is not in the policy")
    allowed = test.priorities if test else policy.priorities
    if row.priority not in allowed:
        what = f"for {row.test}" if test else "in the policy"
        flag("LT009", "priority", f"priority {row.priority or '(blank)'} is not allowed {what}")
    required = ("ordered",) if row.status == "cancelled" else REQUIRED_TIMES
    for name in required:
        if row.blank(name):
            flag("LT005", name, f"{name} time is missing")
    for early, late, rule in ORDER_CHECKS:
        a, b = row.time(early), row.time(late)
        if a and b and b < a:
            flag(rule, late, f"{late} is before {early}")
    if policy.as_of:
        for name in TIME_FIELDS:
            t = row.time(name)
            if t and t > policy.as_of:
                flag("LT006", name, f"{name} is after the as-of time")
    limit = policy.max_interval_days * 1440
    for early, late, _ in ORDER_CHECKS:
        a, b = row.time(early), row.time(late)
        if a and b and (b - a).total_seconds() / 60 > limit:
            flag("LT012", late, f"{early} to {late} is more than {policy.max_interval_days:g} "
                 "days")
    if row.status == "final" and row.critical and row.blank("called"):
        flag("LT011", "called", "critical result has no call time")
    if row.status == "cancelled" and not row.blank("verified"):
        flag("LT013", "verified", "cancelled specimen has a verified time")


def parse_rows(raw_rows: list[dict[str, str]], policy: Policy) -> Dataset:
    rows: list[Row] = []
    issues: list[Issue] = []
    seen: set[str] = set()
    for n, raw in enumerate(raw_rows, start=2):
        clean = {k: (v or "") for k, v in raw.items() if k is not None}
        row = _parse_row(clean, n, issues)
        rows.append(row)
        if row.accession:
            if row.accession in seen:
                issues.append(Issue("LT001", n, row.accession, "accession",
                                    f"accession {row.accession} appears earlier in the file"))
            seen.add(row.accession)
        _check_row(row, policy, issues)
    issues.sort(key=lambda i: (i.line, i.rule, i.field))
    return Dataset(rows, issues)


def load_text(text: str, policy: Policy) -> Dataset:
    reader = csv.DictReader(io.StringIO(text.lstrip("﻿"), newline=""))
    names = [n.strip().lower() for n in reader.fieldnames or []]
    missing = [c for c in REQUIRED_COLUMNS if c not in names]
    if missing:
        raise InputError("missing column(s): " + ", ".join(missing))
    reader.fieldnames = names
    return parse_rows(list(reader), policy)


def load(path: str | Path, policy: Policy) -> Dataset:
    try:
        text = Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as e:
        raise InputError(f"cannot read {path}: {e}") from e
    return load_text(text, policy)
