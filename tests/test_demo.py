"""The generator is seeded, plants each rule a known number of times and nothing else."""

import csv
import io
import random
from collections import Counter
from datetime import datetime

import pytest

from lab_tat import demo
from lab_tat.analysis import analyze
from lab_tat.loader import load_text
from lab_tat.policy import default_policy
from lab_tat.rules import RULES

POLICY = default_policy()
TEXT = demo.orders_csv()
DS = load_text(TEXT, POLICY)
AN = analyze(DS, POLICY)
FOUND = Counter(i.rule for i in DS.issues)
ROWS = list(csv.DictReader(io.StringIO(TEXT)))


def test_planted_covers_every_rule_once():
    assert set(demo.PLANTED) == set(RULES)


@pytest.mark.parametrize("rule", list(RULES))
def test_rule_fires_exactly_its_planted_count(rule):
    assert FOUND[rule] == demo.PLANTED[rule]


def test_nothing_else_fires():
    assert set(FOUND) <= set(demo.PLANTED) and sum(FOUND.values()) == sum(demo.PLANTED.values())


@pytest.mark.parametrize("rule", list(RULES))
def test_each_planted_fault_is_on_its_own_row(rule):
    lines = [i.line for i in DS.issues if i.rule == rule]
    others = {i.line for i in DS.issues if i.rule != rule}
    assert not set(lines) & others


def test_every_planted_count_is_positive():
    assert all(n > 0 for n in demo.PLANTED.values())


def test_same_seed_same_bytes():
    assert demo.orders_csv(demo.SEED) == TEXT


def test_other_seed_differs():
    assert demo.orders_csv(7) != TEXT


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_other_seeds_still_plant_exactly(seed):
    c = Counter(i.rule for i in load_text(demo.orders_csv(seed), POLICY).issues)
    assert dict(c) == demo.PLANTED


def test_header_is_the_documented_columns():
    assert TEXT.splitlines()[0] == ("accession,test,priority,location,ordered,collected,"
                                    "received,verified,critical,called,status")


def test_rows_are_sorted_by_order_time_when_readable():
    stamps = [r["ordered"] for r in ROWS]
    assert stamps == sorted(stamps)


def test_row_count_and_span():
    assert len(ROWS) == 3616
    assert AN.totals["first_day"] == "2026-01-05" and AN.totals["last_day"] == "2026-02-08"


def test_accessions_are_synthetic_shaped():
    import re

    assert all(re.fullmatch(r"AC\d{6}", r["accession"]) for r in ROWS)


def test_duplicate_accessions_are_exactly_the_planted_ones():
    c = Counter(r["accession"] for r in ROWS)
    assert sorted(v for v in c.values() if v > 1) == [2] * demo.PLANTED["LT001"]


def test_cancelled_rows_match_plan():
    n = sum(r["status"] == "cancelled" for r in ROWS)
    assert n == demo.CANCELLED_CLEAN + demo.PLANTED["LT013"]


def test_weekend_volume_is_lower():
    wk, we = Counter(), Counter()
    for r in ROWS:
        d = datetime.fromisoformat(r["ordered"][:10]) if r["ordered"][:4] == "2026" else None
        if d:
            (we if d.weekday() >= 5 else wk)[d] += 1
    assert sum(we.values()) / len(we) < sum(wk.values()) / len(wk)


def test_story_is_pinpointed():
    s = AN.story
    assert (s["test"], s["location"], s["shift"], s["priority"]) == ("TROP", "ED", "night", "STAT")
    assert s["date"] == demo.STORY_DATE.date().isoformat()
    assert s["driver"] == "transport"


def test_story_numbers():
    s = AN.story
    assert (s["pct_before"], s["pct_after"], s["n_before"], s["n_after"]) == (94.4, 8.7, 36, 23)
    assert (s["driver_before"], s["driver_after"], s["drop"]) == (6.0, 45.0, 85.7)


def test_no_story_before_the_date_in_other_cells():
    from lab_tat.analysis import breakdown

    day = [r for r in AN.recs if r.test == "TROP" and r.location == "ED" and r.shift == "day"
           and r.priority == "STAT" and r.day >= demo.STORY_DATE.date()]
    assert breakdown(day, "test")[0]["transport"]["median"] < 15


def test_usable_rows_are_final_unflagged_or_lt011_only():
    blocked = {i.line for i in DS.issues if i.rule != "LT011"}
    want = [r for r in DS.rows if r.status == "final" and r.line not in blocked]
    assert len(AN.recs) == len(want) == 3569


def test_lt011_rows_are_usable():
    lt11 = {i.line for i in DS.issues if i.rule == "LT011"}
    assert all(r.line in {x.line for x in AN.recs} for r in DS.rows if r.line in lt11)


def test_demo_has_critical_calls():
    assert AN.critical["overall"]["n"] == 123 and AN.critical["missing_call"] == 4


def test_demo_priority_mix():
    c = Counter(r["priority"] for r in ROWS)
    assert c["STAT"] > 1000 and c["ROUTINE"] > c["STAT"]


def test_lognormal_floor():
    rng = random.Random(1)
    assert all(demo._lognormal(rng, 1, 2) >= 1 for _ in range(200))


def test_as_of_constant_matches_policy():
    assert demo.AS_OF == POLICY.as_of


def test_write_demo_writes_expected_files(tmp_path):
    files = demo.write_demo(tmp_path / "d")
    names = sorted(p.relative_to(tmp_path / "d").as_posix() for p in files)
    assert names == ["orders.csv", "out/issues.csv", "out/report.html", "out/report.json",
                     "out/report.txt", "policy.toml"]


def test_write_demo_inputs_only(tmp_path):
    files = demo.write_demo(tmp_path / "d", inputs_only=True)
    assert sorted(p.name for p in files) == ["orders.csv", "policy.toml"]
    assert not (tmp_path / "d" / "out" / "report.html").exists()


def test_write_demo_uses_lf(tmp_path):
    for p in demo.write_demo(tmp_path / "d"):
        assert b"\r" not in p.read_bytes()
