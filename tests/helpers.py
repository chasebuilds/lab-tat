"""Small builders shared by the tests."""

from datetime import datetime, timedelta

from lab_tat.analysis import analyze
from lab_tat.loader import parse_rows
from lab_tat.policy import default_policy
from lab_tat.timeparse import fmt

POLICY = default_policy()
T0 = datetime(2026, 1, 6, 8, 0)


def mk(acc="A1", test="TROP", priority="STAT", location="ED", ordered=T0, c=10, r=15, v=35,
       critical="", call=None, status="", **over):
    """A clean CSV row as a dict. c, r, v are the three interval lengths in minutes."""
    if isinstance(ordered, str):
        over = {"ordered": ordered, **over}
        ordered = T0
    o = ordered
    row = {"accession": acc, "test": test, "priority": priority, "location": location,
           "ordered": fmt(o), "collected": fmt(o + timedelta(minutes=c)),
           "received": fmt(o + timedelta(minutes=c + r)),
           "verified": fmt(o + timedelta(minutes=c + r + v)), "critical": critical,
           "called": "" if call is None else fmt(o + timedelta(minutes=c + r + v + call)),
           "status": status}
    row.update(over)
    return row


def ds(rows, policy=POLICY):
    return parse_rows(rows, policy)


def rules_of(rows, policy=POLICY):
    return [i.rule for i in ds(rows, policy).issues]


def run(rows, policy=POLICY):
    return analyze(ds(rows, policy), policy)


def many(n, **kw):
    """n clean rows with distinct accessions."""
    return [mk(acc=f"A{i}", **kw) for i in range(n)]
