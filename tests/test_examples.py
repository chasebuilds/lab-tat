"""The committed examples are exactly what the generator writes, byte for byte."""

import csv
import json
from pathlib import Path

import pytest

from lab_tat.cli import main

ROOT = Path(__file__).resolve().parents[1]
EX = ROOT / "examples" / "demo"
COMMITTED = sorted(p.relative_to(EX).as_posix() for p in EX.rglob("*") if p.is_file())


def test_expected_files_are_committed():
    assert COMMITTED == ["orders.csv", "out/issues.csv", "out/report.html", "out/report.json",
                         "out/report.txt", "policy.toml"]


@pytest.fixture(scope="module")
def fresh(tmp_path_factory):
    d = tmp_path_factory.mktemp("fresh") / "demo"
    assert main(["demo", str(d)]) == 0
    return d


@pytest.mark.parametrize("name", COMMITTED)
def test_committed_file_matches_regenerated_bytes(fresh, name):
    assert (EX / name).read_bytes() == (fresh / name).read_bytes()


@pytest.mark.parametrize("name", COMMITTED)
def test_no_carriage_returns_in_committed_files(name):
    assert b"\r" not in (EX / name).read_bytes()


@pytest.mark.parametrize("name", COMMITTED)
def test_committed_files_end_with_newline(name):
    assert (EX / name).read_bytes().endswith(b"\n")


def test_docs_report_is_the_demo_report():
    assert (ROOT / "docs" / "example-report.html").read_bytes() == \
        (EX / "out" / "report.html").read_bytes()


def test_report_json_parses_and_matches_planted():
    data = json.loads((EX / "out" / "report.json").read_text(encoding="utf-8"))
    assert data["totals"]["rows"] == 3616 and data["totals"]["issues"] == 37
    assert data["rules"]["LT005"]["count"] == 4 and data["story"]["date"] == "2026-01-26"
    assert data["tool"] == "lab-tat" and "synthetic" in data["note"]


def test_issues_csv_lists_every_finding():
    with (EX / "out" / "issues.csv").open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) == 37 and {r["rule"] for r in rows} == {f"LT{n:03d}" for n in range(1, 14)}


def test_gitattributes_forces_lf_for_everything_text():
    attrs = (ROOT / ".gitattributes").read_text(encoding="utf-8")
    assert "* text=auto eol=lf" in attrs and "*.png binary" in attrs
    assert "*.csv text eol=lf" in attrs


def test_policy_example_is_the_built_in_policy():
    from lab_tat.policy import POLICY_TOML

    assert (EX / "policy.toml").read_text(encoding="utf-8") == POLICY_TOML


def test_check_on_committed_orders_reports_every_planted_finding(capsys):
    assert main(["check", str(EX / "orders.csv"), "--policy", str(EX / "policy.toml")]) == 1
    assert capsys.readouterr().out == (EX / "out" / "issues.csv").read_text(encoding="utf-8")


def test_text_report_on_committed_orders_matches(capsys):
    assert main(["report", str(EX / "orders.csv")]) == 0
    assert capsys.readouterr().out == (EX / "out" / "report.txt").read_text(encoding="utf-8")
