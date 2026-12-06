"""Every data-quality rule: fires on the fault, stays quiet on clean input."""

from datetime import timedelta

import pytest
from helpers import POLICY, T0, ds, many, mk, rules_of

from lab_tat.loader import InputError, load_text
from lab_tat.rules import NON_BLOCKING, RULES
from lab_tat.timeparse import fmt


def test_rule_ids_run_lt001_up_without_gaps():
    assert list(RULES) == [f"LT{n:03d}" for n in range(1, 14)]


@pytest.mark.parametrize("rid", list(RULES))
def test_every_rule_has_title_and_valid_severity(rid):
    r = RULES[rid]
    assert r.id == rid and r.title and r.severity in ("error", "warning")


def test_only_lt011_is_a_warning_and_non_blocking():
    assert [r for r, x in RULES.items() if x.severity == "warning"] == ["LT011"]
    assert NON_BLOCKING == {"LT011"}


def test_clean_row_has_no_findings():
    assert rules_of([mk()]) == []


@pytest.mark.parametrize(("test", "pr", "loc"), [
    ("TROP", "STAT", "ED"), ("BMP", "ROUTINE", "OPD"), ("UA", "ROUTINE", "MED"),
    ("LACT", "STAT", "ICU"), ("INR", "ROUTINE", "SURG"), ("CBC", "STAT", "ED")])
def test_clean_combinations(test, pr, loc):
    assert rules_of([mk(test=test, priority=pr, location=loc)]) == []


def test_lowercase_labels_are_accepted():
    assert rules_of([mk(test="trop", priority="stat", location="ed")]) == []


def test_padded_values_are_accepted():
    assert rules_of([mk(test=" TROP ", location=" ED ", acc=" A1 ")]) == []


# LT001
def test_lt001_flags_the_second_occurrence_only():
    d = ds([mk(), mk(), mk(acc="A2")])
    assert [(i.rule, i.line) for i in d.issues] == [("LT001", 3)]


def test_lt001_three_copies_flag_two():
    assert rules_of([mk(), mk(), mk()]) == ["LT001", "LT001"]


def test_lt001_is_case_sensitive():
    assert rules_of([mk(acc="a1"), mk(acc="A1")]) == []


def test_lt001_ignores_blank_accessions():
    assert rules_of([mk(acc=""), mk(acc="")]) == ["LT010", "LT010"]


# LT002 to LT004
@pytest.mark.parametrize(("kw", "rule"), [
    ({"c": -5}, "LT002"), ({"c": 10, "r": -3}, "LT003"), ({"c": 10, "r": 15, "v": -2}, "LT004")])
def test_out_of_order(kw, rule):
    assert rules_of([mk(**kw)]) == [rule]


@pytest.mark.parametrize(("kw"), [{"c": 0}, {"r": 0}, {"v": 0}, {"c": 0, "r": 0, "v": 0}])
def test_equal_timestamps_are_fine(kw):
    assert rules_of([mk(**kw)]) == []


def test_lt002_message_names_the_field():
    i = ds([mk(c=-5)]).issues[0]
    assert i.field == "collected" and "before ordered" in i.text


def test_lt003_not_raised_when_collected_missing():
    assert rules_of([mk(collected="")]) == ["LT005"]


def test_all_three_out_of_order_at_once():
    row = mk()
    row["collected"] = fmt(T0 - timedelta(hours=1))
    row["received"] = fmt(T0 - timedelta(hours=2))
    row["verified"] = fmt(T0 - timedelta(hours=3))
    assert rules_of([row]) == ["LT002", "LT003", "LT004"]


# LT005
@pytest.mark.parametrize("name", ["ordered", "collected", "received", "verified"])
def test_lt005_each_required_field(name):
    d = ds([mk(**{name: ""})])
    assert [(i.rule, i.field) for i in d.issues] == [("LT005", name)]


def test_lt005_whitespace_counts_as_missing():
    assert rules_of([mk(verified="   ")]) == ["LT005"]


def test_lt005_one_per_missing_field():
    assert rules_of([mk(collected="", received="")]) == ["LT005", "LT005"]


def test_lt005_cancelled_needs_only_ordered():
    assert rules_of([mk(status="cancelled", collected="", received="", verified="")]) == []


def test_lt005_cancelled_without_ordered():
    assert rules_of([mk(status="cancelled", ordered="", collected="", received="",
                        verified="")]) == ["LT005"]


def test_called_is_not_required():
    assert rules_of([mk(called="")]) == []


# LT006
@pytest.mark.parametrize("name", ["ordered", "collected", "received", "verified", "called"])
def test_lt006_any_timestamp_after_as_of(name):
    late = fmt(POLICY.as_of + timedelta(minutes=1))
    got = rules_of([mk(**{name: late})])
    assert "LT006" in got


def test_lt006_exactly_at_as_of_is_not_future():
    assert "LT006" not in rules_of([mk(verified=fmt(POLICY.as_of))])


def test_lt006_skipped_without_as_of():
    from dataclasses import replace

    p = replace(POLICY, as_of=None)
    assert rules_of([mk(verified="2030-01-01T00:00")], p) == ["LT012"]


# LT007 to LT009
@pytest.mark.parametrize("code", ["TSH", "", "TROPX", "123"])
def test_lt007(code):
    assert rules_of([mk(test=code)]) == ["LT007"]


@pytest.mark.parametrize("loc", ["XRAY", "", "ED2", "OR"])
def test_lt008(loc):
    assert rules_of([mk(location=loc)]) == ["LT008"]


def test_lt009_priority_not_allowed_for_test():
    assert rules_of([mk(test="UA", priority="STAT")]) == ["LT009"]


@pytest.mark.parametrize("pr", ["URGENT", "", "ASAP"])
def test_lt009_unknown_priority(pr):
    assert rules_of([mk(priority=pr)]) == ["LT009"]


def test_unknown_test_with_known_priority_is_only_lt007():
    assert rules_of([mk(test="TSH", priority="STAT")]) == ["LT007"]


def test_unknown_test_with_bad_priority_is_both():
    assert rules_of([mk(test="TSH", priority="URGENT")]) == ["LT007", "LT009"]


# LT010
@pytest.mark.parametrize(("name", "val"), [
    ("collected", "10:42"), ("verified", "2026-02-30T09:00"), ("ordered", "garbage"),
    ("received", "2026-01-06"), ("called", "soon")])
def test_lt010_unreadable_timestamps(name, val):
    got = ds([mk(**{name: val})]).issues
    assert [i.rule for i in got] == ["LT010"] and got[0].field == name


def test_lt010_unreadable_is_not_also_missing():
    assert "LT005" not in rules_of([mk(collected="nope")])


def test_lt010_bad_critical_flag():
    assert rules_of([mk(critical="maybe")]) == ["LT010"]


def test_lt010_bad_status():
    assert rules_of([mk(status="pending")]) == ["LT010"]


@pytest.mark.parametrize("flag", ["", "Y", "N", "y", "n"])
def test_critical_flag_values_accepted(flag):
    assert "LT010" not in rules_of([mk(critical=flag, call=5 if flag.upper() == "Y" else None)])


def test_lt010_blank_accession():
    assert rules_of([mk(acc="")]) == ["LT010"]


# LT011
def test_lt011_critical_without_call():
    assert rules_of([mk(critical="Y")]) == ["LT011"]


def test_lt011_with_call_is_clean():
    assert rules_of([mk(critical="Y", call=5)]) == []


def test_lt011_not_for_non_critical():
    assert rules_of([mk(critical="N")]) == []


def test_lt011_not_for_cancelled():
    assert rules_of([mk(critical="Y", status="cancelled", verified="")]) == []


def test_lt011_does_not_block_the_row():
    d = ds([mk(critical="Y")])
    assert d.blocked == set()


# LT012
@pytest.mark.parametrize(("kw", "n"), [({"c": 8 * 1440}, 1), ({"r": 9 * 1440}, 1),
                                       ({"v": 10 * 1440}, 1)])
def test_lt012_each_interval(kw, n):
    assert rules_of([mk(**kw)]) == ["LT012"] * n


def test_lt012_exactly_seven_days_is_ok():
    assert rules_of([mk(c=7 * 1440)]) == []


def test_lt012_just_over_seven_days():
    assert rules_of([mk(c=7 * 1440 + 1)]) == ["LT012"]


def test_lt012_uses_the_policy_limit():
    from dataclasses import replace

    p = replace(POLICY, max_interval_days=1)
    assert rules_of([mk(c=1441)], p) == ["LT012"]


# LT013
def test_lt013_cancelled_with_result():
    assert rules_of([mk(status="cancelled")]) == ["LT013"]


def test_lt013_cancelled_without_result_is_clean():
    assert rules_of([mk(status="cancelled", verified="")]) == []


def test_lt013_cancelled_case_insensitive():
    assert rules_of([mk(status="Cancelled")]) == ["LT013"]


def test_final_status_spellings():
    assert rules_of([mk(status="final"), mk(acc="A2", status="FINAL")]) == []


# plumbing
def test_issues_sorted_by_line_then_rule():
    d = ds([mk(c=-5, test="TSH"), mk(acc="A2", location="XRAY")])
    keys = [(i.line, i.rule) for i in d.issues]
    assert keys == sorted(keys)


def test_line_numbers_start_at_two():
    assert ds([mk(test="TSH")]).issues[0].line == 2


def test_blocked_lines():
    d = ds([mk(), mk(acc="A2", test="TSH"), mk(acc="A3", critical="Y")])
    assert d.blocked == {3}


def test_missing_columns_raise():
    with pytest.raises(InputError, match="missing column"):
        load_text("accession,test\nA1,TROP\n", POLICY)


def test_header_is_case_insensitive():
    text = "ACCESSION,Test,Priority,Location,Ordered,Collected,Received,Verified\n" \
        "A1,TROP,STAT,ED,2026-01-06T08:00,2026-01-06T08:10,2026-01-06T08:20,2026-01-06T08:50\n"
    d = load_text(text, POLICY)
    assert d.issues == [] and len(d.rows) == 1


def test_bom_is_ignored():
    text = "﻿accession,test,priority,location,ordered,collected,received,verified\n"
    assert load_text(text, POLICY).rows == []


def test_optional_columns_may_be_absent():
    text = "accession,test,priority,location,ordered,collected,received,verified\n" \
        "A1,TROP,STAT,ED,2026-01-06T08:00,2026-01-06T08:10,2026-01-06T08:20,2026-01-06T08:50\n"
    assert load_text(text, POLICY).issues == []


def test_extra_columns_are_ignored():
    d = ds([{**mk(), "note": "hello"}])
    assert d.issues == []


def test_short_rows_do_not_crash():
    text = "accession,test,priority,location,ordered,collected,received,verified\nA1,TROP\n"
    got = {i.rule for i in load_text(text, POLICY).issues}
    assert "LT008" in got and "LT005" in got


def test_unreadable_file(tmp_path):
    from lab_tat.loader import load

    with pytest.raises(InputError, match="cannot read"):
        load(tmp_path / "missing.csv", POLICY)


def test_non_utf8_file(tmp_path):
    from lab_tat.loader import load

    f = tmp_path / "x.csv"
    f.write_bytes(b"\xff\xfe\x00bad")
    with pytest.raises(InputError):
        load(f, POLICY)


def test_many_clean_rows_stay_clean():
    assert ds(many(50)).issues == []
