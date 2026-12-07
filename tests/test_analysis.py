"""Hand-worked analysis checks on tiny inputs."""

from dataclasses import replace
from datetime import datetime, timedelta

import pytest
from helpers import POLICY, T0, many, mk, run

from lab_tat.analysis import breakdown, find_story, make_rec, outliers, usable_recs
from lab_tat.stats import percentile


def totals(an):
    return [r.total for r in an.recs]


def test_intervals_are_differences_of_timestamps():
    an = run([mk(c=10, r=15, v=35)])
    r = an.recs[0]
    assert (r.order_to_collect, r.transport, r.in_lab, r.total) == (10, 15, 35, 60)


def test_total_is_sum_of_parts():
    for r in run([mk(c=3, r=7, v=11), mk(acc="B", c=1, r=2, v=3)]).recs:
        assert r.total == r.order_to_collect + r.transport + r.in_lab


def test_seconds_give_fractional_minutes():
    row = mk(collected="2026-01-06T08:00:30", received="2026-01-06T08:10",
             verified="2026-01-06T08:30")
    assert run([row]).recs[0].order_to_collect == 0.5


def test_flagged_rows_are_left_out():
    an = run([mk(), mk(acc="B", test="TSH"), mk(acc="C", c=-4), mk(acc="D", status="cancelled",
                                                                    verified="")])
    assert [r.accession for r in an.recs] == ["A1"]
    assert an.totals["rows"] == 4 and an.totals["usable"] == 1 and an.totals["cancelled"] == 1


def test_lt011_row_is_kept_for_intervals():
    assert len(run([mk(critical="Y")]).recs) == 1


@pytest.mark.parametrize(("hour", "shift"), [(0, "night"), (6, "night"), (7, "day"),
                                             (14, "day"), (15, "evening"), (23, "night")])
def test_shift_from_order_time(hour, shift):
    an = run([mk(ordered=datetime(2026, 1, 6, hour, 5))])
    assert an.recs[0].shift == shift and an.recs[0].hour == hour


def test_breakdown_by_test_counts_and_percentiles():
    rows = [mk(acc=f"A{i}", v=v) for i, v in enumerate([10, 20, 30, 40, 50])]
    b = run(rows).breakdowns["test"]
    assert b[0]["key"] == "TROP" and b[0]["n"] == 5
    assert b[0]["in_lab"] == {"median": 30.0, "p90": 46.0, "p95": 48.0}


def test_breakdown_follows_policy_order():
    rows = [mk(acc="A", test="UA", priority="ROUTINE"), mk(acc="B", test="TROP")]
    assert [b["key"] for b in run(rows).breakdowns["test"]] == ["TROP", "UA"]


def test_breakdown_location_order():
    rows = [mk(acc="A", location="OPD"), mk(acc="B", location="ED"), mk(acc="C", location="ICU")]
    assert [b["key"] for b in run(rows).breakdowns["location"]] == ["ED", "ICU", "OPD"]


def test_breakdown_hour_is_zero_padded_and_sorted():
    rows = [mk(acc="A", ordered=T0.replace(hour=9)), mk(acc="B", ordered=T0.replace(hour=2))]
    assert [b["key"] for b in run(rows).breakdowns["hour"]] == ["02", "09"]


def test_breakdown_shift_and_priority():
    rows = [mk(acc="A", priority="ROUTINE"), mk(acc="B")]
    an = run(rows)
    assert [b["key"] for b in an.breakdowns["priority"]] == ["STAT", "ROUTINE"]
    assert [b["key"] for b in an.breakdowns["shift"]] == ["day"]


def test_breakdown_unknown_order_keys_sorted_last():
    recs = run(many(2)).recs
    assert [b["key"] for b in breakdown(recs, "test", [])] == ["TROP"]


def test_percentiles_are_over_total_too():
    totals_ = [30, 45, 50, 55, 200]
    rows = [mk(acc=f"A{i}", c=0, r=0, v=t) for i, t in enumerate(totals_)]
    s = run(rows).overall["total"]
    assert s["median"] == 50 and s["p90"] == round(percentile(totals_, 90), 1)


def test_percent_within_target_is_inclusive():
    rows = [mk(acc="A", c=0, r=0, v=60), mk(acc="B", c=0, r=0, v=61), mk(acc="C", v=10)]
    t = run(rows).targets[0]
    assert (t["n"], t["within"], t["pct"], t["target"]) == (3, 2, 66.7, 60)


def test_target_rows_by_test_and_priority():
    rows = [mk(acc="A"), mk(acc="B", priority="ROUTINE"), mk(acc="C", test="UA",
                                                           priority="ROUTINE")]
    got = [(t["test"], t["priority"]) for t in run(rows).targets]
    assert got == [("TROP", "STAT"), ("TROP", "ROUTINE"), ("UA", "ROUTINE")]


def test_target_overall_totals():
    an = run([mk(acc="A"), mk(acc="B", c=100)])
    assert (an.totals["within_target"], an.totals["with_target"], an.totals["pct_within"]) == (
        1, 2, 50.0)


def test_basis_in_lab_changes_the_verdict():
    p = replace(POLICY, basis="in_lab")
    an = run([mk(c=100, r=100, v=30)], p)
    assert an.targets[0]["within"] == 1


def test_basis_collect_to_verify():
    p = replace(POLICY, basis="collect_to_verify")
    assert run([mk(c=500, r=30, v=29)], p).targets[0]["within"] == 1
    assert run([mk(c=500, r=30, v=31)], p).targets[0]["within"] == 0


def test_target_by_location_and_shift():
    rows = [mk(acc="A"), mk(acc="B", c=100), mk(acc="C", location="ICU")]
    an = run(rows)
    ed = next(x for x in an.target_locations if x["location"] == "ED")
    assert (ed["n"], ed["within"]) == (2, 1)
    assert an.target_shifts[0]["shift"] == "day" and an.target_shifts[0]["n"] == 3


def test_outlier_by_target_multiple():
    rows = [mk(acc="A"), mk(acc="B", c=0, r=0, v=181)]
    o = run(rows).outliers
    assert [x["accession"] for x in o] == ["B"] and "x target" in o[0]["reason"]


def test_outlier_exactly_three_times_target_is_not_flagged():
    assert run([mk(c=0, r=0, v=180)]).outliers == []


def test_outlier_p99_needs_twenty_specimens():
    rows = [mk(acc=f"A{i}", c=0, r=0, v=10) for i in range(18)] + [mk(acc="Z", c=0, r=0, v=50)]
    assert run(rows).outliers == []
    rows += [mk(acc="Y", c=0, r=0, v=10)]
    out = run(rows).outliers
    assert [o["accession"] for o in out] == ["Z"] and "above p99" in out[0]["reason"]


def test_outlier_names_longest_interval():
    rows = [mk(acc="A", c=0, r=0, v=200)]
    assert run(rows).outliers[0]["longest"] == "in_lab"


def test_outliers_sorted_longest_first():
    rows = [mk(acc="A", v=200), mk(acc="B", v=500), mk(acc="C", v=300)]
    assert [o["accession"] for o in run(rows).outliers] == ["B", "C", "A"]


def test_outliers_use_own_group_percentile():
    an = run(many(25, test="UA", priority="ROUTINE", location="MED"))
    assert outliers(an.recs, POLICY) == []


def test_bottleneck_driver_is_largest_excess():
    rows = many(20) + [mk(acc=f"M{i}", c=5, r=5, v=120) for i in range(6)]
    b = run(rows).bottlenecks[0]
    assert (b["test"], b["location"], b["misses"], b["driver"]) == ("TROP", "ED", 6, "in_lab")
    assert b["driver_pct"] == 100.0 and b["by"]["in_lab"] == 6


def test_bottleneck_transport_driver():
    rows = many(20) + [mk(acc=f"M{i}", c=10, r=90, v=35) for i in range(6)]
    assert run(rows).bottlenecks[0]["driver"] == "transport"


def test_bottleneck_needs_five_misses():
    rows = many(20) + [mk(acc=f"M{i}", v=120) for i in range(4)]
    assert run(rows).bottlenecks == []


def test_bottleneck_separate_locations():
    rows = many(10) + [mk(acc=f"M{i}", location="ICU", c=100) for i in range(6)] + \
        [mk(acc=f"N{i}", location="ICU") for i in range(6)]
    b = run(rows).bottlenecks
    assert [(x["test"], x["location"]) for x in b] == [("TROP", "ICU")]
    assert b[0]["miss_pct"] == 50.0 and b[0]["driver"] == "order_to_collect"


def test_critical_call_stats():
    rows = [mk(acc="A", critical="Y", call=5), mk(acc="B", critical="Y", call=15),
            mk(acc="C", critical="Y", call=16), mk(acc="D", critical="Y", call=40),
            mk(acc="E", critical="Y"), mk(acc="F")]
    c = run(rows).critical
    assert c["overall"]["n"] == 4 and c["overall"]["within"] == 2 and c["overall"]["pct"] == 50.0
    assert c["overall"]["median"] == 15.5 and c["missing_call"] == 1 and c["limit"] == 15


def test_critical_by_location_and_test():
    rows = [mk(acc="A", critical="Y", call=5), mk(acc="B", critical="Y", call=30, location="ICU",
                                                  test="BMP")]
    c = run(rows).critical
    assert [x["key"] for x in c["by_location"]] == ["ED", "ICU"]
    assert [x["key"] for x in c["by_test"]] == ["TROP", "BMP"] or \
        {x["key"] for x in c["by_test"]} == {"TROP", "BMP"}


def test_critical_call_before_verify_is_counted_separately():
    rows = [mk(critical="Y", call=-3)]
    c = run(rows).critical
    assert c["negative"] == 1 and c["overall"]["n"] == 0


def test_critical_empty():
    c = run([mk()]).critical
    assert c["overall"]["n"] == 0 and c["overall"]["pct"] == 0.0


def test_trend_daily_points():
    d1, d2 = T0, T0 + timedelta(days=1)
    rows = [mk(acc="A", ordered=d1), mk(acc="B", ordered=d1, c=100), mk(acc="C", ordered=d2)]
    tr = run(rows).trend
    assert [p["date"] for p in tr["points"]] == ["2026-01-06", "2026-01-07"]
    assert [p["pct"] for p in tr["points"]] == [50.0, 100.0]
    assert tr["center"] == pytest.approx(66.7) and tr["n"] == 3


def test_trend_limits_formula():
    rows = [mk(acc=f"A{i}", c=100 if i < 10 else 0) for i in range(40)]
    p = run(rows).trend["points"][0]
    center = 0.75
    sd = (center * 0.25 / 40) ** 0.5
    assert p["ucl"] == round(100 * min(1, center + 3 * sd), 1)
    assert p["lcl"] == round(100 * (center - 3 * sd), 1)


def test_trend_ignores_routine():
    assert run([mk(priority="ROUTINE")]).trend["points"] == []


def test_trend_flags_a_point_below_the_lower_limit():
    rows = []
    for d in range(10):
        day = T0 + timedelta(days=d)
        bad = 30 if d == 9 else 0
        rows += [mk(acc=f"D{d}-{i}", ordered=day, c=100 if i < bad else 0) for i in range(40)]
    tr = run(rows).trend
    assert tr["signals"] == ["2026-01-15"] and tr["points"][-1]["flag"] == "below"


def test_trend_single_group_has_zero_width_limits():
    p = run([mk(c=0)]).trend["points"][0]
    assert p["lcl"] == p["ucl"] == 100.0


def story_rows(drop=True):
    rows = []
    for d in range(20):
        day = T0 + timedelta(days=d)
        for i in range(3):
            late = drop and d >= 10
            rows.append(mk(acc=f"S{d}-{i}", ordered=day.replace(hour=2), r=60 if late else 10))
            rows.append(mk(acc=f"T{d}-{i}", ordered=day.replace(hour=9), location="ICU"))
    return rows


def test_story_found_with_date_and_driver():
    s = run(story_rows()).story
    assert s["test"] == "TROP" and s["location"] == "ED" and s["shift"] == "night"
    assert s["date"] == "2026-01-16" and s["driver"] == "transport"
    assert (s["pct_before"], s["pct_after"]) == (100.0, 0.0)
    assert (s["n_before"], s["n_after"]) == (30, 30) and s["drop"] == 100.0
    assert (s["driver_before"], s["driver_after"]) == (10.0, 60.0)


def test_story_text_mentions_the_facts():
    t = run(story_rows()).story["text"]
    assert "ED STAT TROP" in t and "night" in t and "2026-01-16" in t and "transport" in t


def test_no_story_when_nothing_changes():
    assert run(story_rows(False)).story is None


def test_story_needs_enough_specimens_each_side():
    p = replace(POLICY, story_min_side=40)
    assert run(story_rows(), p).story is None


def test_story_threshold_is_policy():
    p = replace(POLICY, story_min_drop=101)
    assert run(story_rows(), p).story is None


def test_find_story_on_empty():
    assert find_story([], POLICY) is None


def test_totals_for_empty_input():
    an = run([])
    assert an.totals["usable"] == 0 and an.totals["first_day"] == "" and an.story is None
    assert an.trend["points"] == [] and an.targets == []


def test_first_and_last_day():
    an = run([mk(), mk(acc="B", ordered=T0 + timedelta(days=3))])
    assert (an.totals["first_day"], an.totals["last_day"]) == ("2026-01-06", "2026-01-09")


def test_make_rec_round_trip():
    from helpers import ds

    d = ds([mk(critical="Y", call=7)])
    r = make_rec(d.rows[0], POLICY)
    assert r.call == 7 and r.critical and r.day.isoformat() == "2026-01-06"
    assert usable_recs(d, POLICY)[0].accession == "A1"


def test_cancelled_are_counted_not_analysed():
    an = run([mk(status="cancelled", verified=""), mk(acc="B")])
    assert an.totals["cancelled"] == 1 and an.totals["usable"] == 1


def test_missing_call_counts_only_analyzed_specimens():
    # A critical row with no call time that is also out of order (LT002) is left out of the
    # analysis, so it must not appear in "no call time" next to the analyzed "called" count.
    rows = [mk(acc="A", critical="Y", call=5), mk(acc="B", critical="Y", c=-4),
            mk(acc="C", critical="Y")]
    c = run(rows).critical
    assert c["overall"]["n"] == 1 and c["missing_call"] == 1


def test_outlier_percentile_uses_the_target_basis():
    pol = replace(POLICY, basis="in_lab")
    rows = many(25, v=30) + [mk(acc="X", c=100, v=30)]
    assert run(rows, pol).outliers == []
    rows = many(25, v=30) + [mk(acc="X", v=90)]
    assert [o["accession"] for o in run(rows, pol).outliers] == ["X"]


def test_totals_split_rows_into_analyzed_and_left_out():
    rows = [mk(), mk(acc="B", test="TSH"), mk(acc="C", status="cancelled", verified=""),
            mk(acc="D", status="cancelled"), mk(acc="E", critical="Y")]
    t = run(rows).totals
    assert t["usable"] == 2 and t["left_out"] == 3 and t["error_rows"] == 2
    assert t["cancelled"] == 2 and t["flagged_rows"] == 3
