from datetime import datetime

import pytest

from lab_tat.policy import (
    BASES,
    POLICY_TOML,
    PolicyError,
    default_policy,
    load_policy,
    load_policy_text,
    parse_policy,
)

P = default_policy()


def edit(old, new):
    assert old in POLICY_TOML
    return load_policy_text(POLICY_TOML.replace(old, new))


def test_default_loads():
    assert P.name == "Example local TAT policy" and P.basis == "total"
    assert P.as_of == datetime(2026, 2, 10)
    assert list(P.tests) == ["TROP", "BMP", "CBC", "LACT", "INR", "UA"]
    assert P.locations == ("ED", "ICU", "MED", "SURG", "OPD")
    assert P.priorities == ("STAT", "ROUTINE")


def test_policy_text_says_it_is_local_policy_not_accreditation():
    assert "LOCAL POLICY EXAMPLES" in POLICY_TOML and "not accreditation" in POLICY_TOML


@pytest.mark.parametrize(("test", "pr", "want"), [
    ("TROP", "STAT", 60), ("TROP", "ROUTINE", 240), ("LACT", "STAT", 45),
    ("LACT", "ROUTINE", 180), ("UA", "ROUTINE", 240), ("UA", "STAT", None),
    ("NOPE", "STAT", None), ("CBC", "ROUTINE", 240), ("BMP", "STAT", 60), ("INR", "STAT", 60)])
def test_targets(test, pr, want):
    assert P.target(test, pr) == want


@pytest.mark.parametrize(("test", "want"), [("TROP", True), ("BMP", True), ("CBC", False),
                                            ("LACT", True), ("INR", True), ("UA", False)])
def test_critical_values_flags(test, want):
    assert P.tests[test].critical_values is want


@pytest.mark.parametrize(("hh", "mm", "want"), [
    (0, 0, "night"), (6, 59, "night"), (7, 0, "day"), (14, 59, "day"), (15, 0, "evening"),
    (22, 59, "evening"), (23, 0, "night"), (23, 59, "night"), (12, 30, "day"),
    (3, 15, "night"), (18, 0, "evening")])
def test_shift_of(hh, mm, want):
    assert P.shift_of(datetime(2026, 1, 1, hh, mm)) == want


def test_every_minute_has_one_shift():
    for minute in range(1440):
        P.shift_of(datetime(2026, 1, 1, minute // 60, minute % 60))


def test_thresholds():
    assert (P.max_interval_days, P.outlier_multiple, P.outlier_percentile) == (7, 3, 99)
    assert P.critical_call_minutes == 15 and P.stat_priority == "STAT"


def test_as_of_optional():
    toml = POLICY_TOML.replace('as_of = "2026-02-10T00:00"\n', "")
    assert load_policy_text(toml).as_of is None


@pytest.mark.parametrize("basis", list(BASES))
def test_bases_accepted(basis):
    assert edit('basis = "total"', f'basis = "{basis}"').basis == basis


def test_basis_parts():
    assert BASES["total"] == ("order_to_collect", "transport", "in_lab")
    assert BASES["collect_to_verify"] == ("transport", "in_lab")
    assert BASES["in_lab"] == ("in_lab",)


BAD_EDITS = [
    ('basis = "total"', 'basis = "wall"', "basis"),
    ('max_interval_days = 7', 'max_interval_days = 0', "max_interval_days"),
    ('max_interval_days = 7', 'max_interval_days = "x"', "max_interval_days"),
    ('outlier_percentile = 99', 'outlier_percentile = 101', "at most 100"),
    ('critical_call_minutes = 15', 'critical_call_minutes = -1', "critical_call_minutes"),
    ('as_of = "2026-02-10T00:00"', 'as_of = "yesterday"', "as_of"),
    ('stat_priority = "STAT"', 'stat_priority = "NOPE"', "stat_priority"),
    ('day = "07:00-15:00"', 'day = "07:00-14:00"', "every minute"),
    ('day = "07:00-15:00"', 'day = "06:00-15:00"', "every minute"),
    ('day = "07:00-15:00"', 'day = "seven"', "shift day"),
    ('day = "07:00-15:00"', 'day = "07:00-25:00"', "bad clock"),
    ('day = "07:00-15:00"', 'day = "07:99-15:00"', "bad clock"),
    ('names = ["ED", "ICU", "MED", "SURG", "OPD"]', 'names = []', "locations"),
    ('names = ["ED", "ICU", "MED", "SURG", "OPD"]', 'names = ["ED", "ed"]', "duplicate"),
    ('names = ["STAT", "ROUTINE"]', 'names = ["STAT", "STAT"]', "duplicate"),
    ('priorities = ["ROUTINE"]', 'priorities = ["ROUTINE", "URGENT"]', "not in priorities"),
    ('target_minutes = { ROUTINE = 240 }', 'target_minutes = { STAT = 60 }', "does not allow"),
    ('target_minutes = { ROUTINE = 240 }', 'target_minutes = { ROUTINE = 0 }', "greater than"),
]


@pytest.mark.parametrize(("old", "new", "word"), BAD_EDITS)
def test_bad_policies_rejected(old, new, word):
    with pytest.raises(PolicyError, match=word):
        edit(old, new)


def test_not_toml():
    with pytest.raises(PolicyError, match="TOML"):
        load_policy_text("[policy\nname=")


def test_missing_tests_table():
    with pytest.raises(PolicyError, match="tests"):
        parse_policy({"priorities": {"names": ["STAT"]}, "locations": {"names": ["X"]},
                      "shifts": {"all": "00:00-24:00"}})


def test_missing_file_raises(tmp_path):
    with pytest.raises(PolicyError, match="cannot read"):
        load_policy(tmp_path / "nope.toml")


def test_load_policy_from_file(tmp_path):
    f = tmp_path / "p.toml"
    f.write_text(POLICY_TOML, encoding="utf-8")
    assert load_policy(f).name == P.name


def test_load_policy_none_is_default():
    assert load_policy(None).name == P.name


def test_names_are_uppercased():
    p = edit('names = ["ED", "ICU", "MED", "SURG", "OPD"]', 'names = ["ed", "icu"]')
    assert p.locations == ("ED", "ICU")


def test_single_all_day_shift_allowed():
    toml = POLICY_TOML.split("[shifts]")[0] + '[shifts]\nall = "00:00-24:00"\n\n[locations]' + \
        POLICY_TOML.split("[locations]")[1]
    assert load_policy_text(toml).shift_of(datetime(2026, 1, 1, 13, 0)) == "all"


def test_wrapping_shift_contains():
    night = next(s for s in P.shifts if s.name == "night")
    assert night.contains(23 * 60) and night.contains(0) and not night.contains(12 * 60)


def test_policy_is_frozen():
    with pytest.raises(AttributeError):
        P.basis = "in_lab"  # type: ignore[misc]
