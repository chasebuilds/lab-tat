"""README claims are backed by real output: demo numbers, links, counts, rule table."""

import re
import subprocess
import sys
from pathlib import Path

import pytest

from lab_tat.analysis import analyze
from lab_tat.demo import PLANTED, orders_csv
from lab_tat.loader import load_text
from lab_tat.policy import default_policy
from lab_tat.rules import RULES

ROOT = Path(__file__).resolve().parents[1]
README = (ROOT / "README.md").read_text(encoding="utf-8")
FLAT = " ".join(README.split())
POLICY = default_policy()
DS = load_text(orders_csv(), POLICY)
AN = analyze(DS, POLICY)
STATED_TESTS = 700


def stat(key):
    return next(b for b in AN.breakdowns["priority"] if b["key"] == "STAT")[key]


def routine(key):
    return next(b for b in AN.breakdowns["priority"] if b["key"] == "ROUTINE")[key]


def test_first_line():
    assert README.splitlines()[0] == "# lab-tat"


def test_badge_line_is_second_block():
    badge = README.split("\n\n")[1]
    assert badge.startswith("[![ci](https://github.com/chasebuilds/lab-tat/actions/workflows/"
                            "ci.yml/badge.svg)](https://github.com/chasebuilds/lab-tat/actions)")
    assert "python-3.11%2B-blue" in badge and "license-MIT-green" in badge


def test_top_section_order():
    order = ["**Who it's for:**", "**All data in this repository is synthetic.**",
             "**Targets are local policy examples",
             "![Overview of the lab-tat report, light theme](docs/overview-light.png)",
             "![Daily STAT control chart, dark theme](docs/trend-dark.png)",
             "[Live example report](https://chasebuilds.github.io/lab-tat/example-report.html)",
             "## What it answers"]
    at_ = [README.index(s) for s in order]
    assert at_ == sorted(at_)


def test_who_its_for_names_the_audience():
    who = README.split("**Who it's for:**")[1].split("\n\n")[0].lower()
    assert "lab managers" in who and "quality analysts" in who and "health data teams" in who


def test_screenshots_exist_and_are_png():
    for name in ("overview-light.png", "trend-dark.png"):
        data = (ROOT / "docs" / name).read_bytes()
        assert data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) > 20_000


def test_related_repos_line():
    assert "https://github.com/chasebuilds/ed-flow" in README
    assert "https://github.com/chasebuilds/hl7-lint" in README


def test_urls_use_the_allowed_prefixes():
    for url in re.findall(r"https?://[^\s)\]>\"'`]+", README):
        assert url.startswith(("https://github.com/chasebuilds/", "https://img.shields.io/",
                               "https://chasebuilds.github.io/")), url


def test_totals_claims():
    t = AN.totals
    assert f"{t['rows']:,} rows hold {t['usable']:,} usable specimens" in FLAT
    assert f"{t['cancelled']} are cancelled and {t['issues']} findings ({t['errors']} error, " \
        f"{t['warnings']} warning) sit on {t['flagged_rows']} rows" in FLAT


def test_every_rule_fires_exactly_planted():
    from collections import Counter

    assert dict(Counter(i.rule for i in DS.issues)) == PLANTED


def test_within_target_claims():
    t = AN.totals
    assert f"{t['within_target']:,} of {t['usable']:,} specimens ({t['pct_within']}%)" in FLAT


def test_stat_and_routine_medians():
    s, r = stat("total"), routine("total")
    want = (f"STAT medians are {s['median']:g} minutes total (p90 {s['p90']:g}, p95 "
            f"{s['p95']:g}) against {r['median']:g} minutes (p90 {r['p90']:g}, p95 {r['p95']:g})")
    assert want in FLAT


def _pct(test, pr):
    return next(x["pct"] for x in AN.targets if x["test"] == test and x["priority"] == pr)


def test_lowest_stat_tests():
    assert f"Lactate ({_pct('LACT', 'STAT')}%) and INR ({_pct('INR', 'STAT')}%)" in FLAT
    stat_pcts = sorted((x["pct"], x["test"]) for x in AN.targets if x["priority"] == "STAT")
    assert [t for _, t in stat_pcts[:2]] == ["LACT", "INR"]


def _loc(name):
    return next(x["pct"] for x in AN.target_locations if x["location"] == name
                and x["priority"] == "STAT")


def test_lowest_locations_and_night():
    assert f"surgical floors ({_loc('SURG')}%) and the medical floors ({_loc('MED')}%)" in FLAT
    night = next(x["pct"] for x in AN.target_shifts if x["shift"] == "night"
                 and x["priority"] == "STAT")
    day = next(x["pct"] for x in AN.target_shifts if x["shift"] == "day"
               and x["priority"] == "STAT")
    assert f"Night STAT is {night}% against {day}% on days" in FLAT


def test_bottleneck_claim():
    b = next(x for x in AN.bottlenecks if x["test"] == "BMP" and x["location"] == "SURG")
    assert b["driver"] == "order_to_collect"
    assert f"miss {b['misses']} times, and {b['by']['order_to_collect']} of those " \
        f"({b['driver_pct']}%)" in FLAT


def test_story_claim():
    s = AN.story
    assert f"fell from {s['pct_before']}% within target ({s['n_before']} specimens) to " \
        f"{s['pct_after']}% ({s['n_after']} specimens) from {s['date']}" in FLAT
    assert f"median of {s['driver_before']:g} to {s['driver_after']:g} minutes" in FLAT


def test_critical_claim():
    o = AN.critical["overall"]
    assert f"{o['n']} critical results have a call time; {o['pct']}% were called within the " \
        f"{AN.critical['limit']:g}-minute" in FLAT
    assert f"median of {o['median']:g} minutes and a p90 of {o['p90']:g}" in FLAT
    opd = next(x for x in AN.critical["by_location"] if x["key"] == "OPD")
    assert f"OPD is slowest ({opd['pct']}% of {opd['n']})" in FLAT
    assert min(AN.critical["by_location"], key=lambda x: x["pct"])["key"] == "OPD"
    assert f"{AN.critical['missing_call']} critical results have no call time" in FLAT


def test_outlier_claim():
    assert f"{AN.totals['outliers']} specimens run past" in FLAT


def test_control_chart_claim():
    assert f"centre line is {AN.trend['center']}%" in FLAT and AN.trend["signals"] == []


def test_test_count_is_stated_and_true():
    assert f"{STATED_TESTS}+ tests" in README
    r = subprocess.run([sys.executable, "-m", "pytest", "--collect-only", "-q", "-p",
                        "no:cacheprovider", str(ROOT / "tests")], capture_output=True, text=True,
                       cwd=ROOT, check=False)
    m = re.search(r"(\d+) tests? collected", r.stdout)
    assert m and int(m.group(1)) >= STATED_TESTS


@pytest.mark.parametrize("rid", list(RULES))
def test_rule_table_matches_rules(rid):
    m = re.search(rf"\| {rid} \| (\w+) \| (.+?) \|", README)
    assert m and m.group(1) == RULES[rid].severity


def test_rule_range_stated():
    assert "`LT001`\nto `LT013`" in README or "`LT001` to `LT013`" in FLAT


def test_quickstart_commands_exist():
    for cmd in ("demo", "check", "report", "policy", "rules"):
        assert f"lab-tat {cmd}" in README


def test_scope_and_policy_notice():
    assert "not accreditation requirements" in FLAT
    assert "not a laboratory information system" in FLAT
    assert "All data in this repository is synthetic" in README


def test_definitions_name_the_percentile_method():
    assert "R type 7" in README and "PERCENTILE.INC" in README


@pytest.mark.parametrize("name", ["orders.csv", "policy.toml", "out/report.html"])
def test_readme_mentions_committed_example_paths(name):
    assert (ROOT / "examples" / "demo" / name).exists()


def test_readme_input_columns_match_the_loader():
    from lab_tat.loader import REQUIRED_COLUMNS

    for col in REQUIRED_COLUMNS:
        assert col in README.split("## Input")[1].split("## Definitions")[0]


@pytest.mark.parametrize("term", ["order_to_collect", "transport", "in_lab", "total",
                                  "within target", "outlier", "bottleneck", "control chart",
                                  "story", "critical call time"])
def test_definitions_table_has_term(term):
    assert f"| {term}" in README
