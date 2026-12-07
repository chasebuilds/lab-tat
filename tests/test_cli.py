import json

import pytest
from helpers import mk

from lab_tat import __version__
from lab_tat.cli import build_parser, main
from lab_tat.policy import POLICY_TOML

COLS = "accession,test,priority,location,ordered,collected,received,verified,critical,called,status"


def write_orders(tmp_path, rows):
    f = tmp_path / "o.csv"
    f.write_text(COLS + "\n" + "\n".join(",".join(r[c] for c in COLS.split(",")) for r in rows)
                 + "\n", encoding="utf-8", newline="\n")
    return f


def test_version(capsys):
    with pytest.raises(SystemExit) as e:
        main(["--version"])
    assert e.value.code == 0 and f"lab-tat {__version__}" in capsys.readouterr().out


def test_no_command_is_an_error():
    with pytest.raises(SystemExit) as e:
        main([])
    assert e.value.code == 2


@pytest.mark.parametrize("cmd", ["demo", "check", "report", "policy", "rules"])
def test_commands_exist(cmd):
    assert cmd in build_parser().format_help()


def test_rules_lists_all_thirteen(capsys):
    assert main(["rules"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert len(out) == 13 and out[0].startswith("LT001") and out[-1].startswith("LT013")


def test_policy_prints_default(capsys):
    assert main(["policy"]) == 0
    assert capsys.readouterr().out == POLICY_TOML


def test_policy_to_file(tmp_path):
    f = tmp_path / "p.toml"
    assert main(["policy", "-o", str(f)]) == 0
    assert f.read_text(encoding="utf-8") == POLICY_TOML


def test_demo_inputs_only(tmp_path, capsys):
    assert main(["demo", str(tmp_path / "d"), "--inputs-only"]) == 0
    assert "wrote 2 files" in capsys.readouterr().out
    assert (tmp_path / "d" / "orders.csv").exists()


def test_check_clean_exits_zero(tmp_path, capsys):
    f = write_orders(tmp_path, [mk()])
    assert main(["check", str(f)]) == 0
    assert capsys.readouterr().out.count("\n") == 1


def test_check_with_error_exits_one(tmp_path, capsys):
    f = write_orders(tmp_path, [mk(test="TSH")])
    assert main(["check", str(f)]) == 1
    assert "LT007" in capsys.readouterr().out


def test_check_warning_only_exits_zero(tmp_path):
    f = write_orders(tmp_path, [mk(critical="Y")])
    assert main(["check", str(f)]) == 0


def test_check_rule_filter(tmp_path, capsys):
    f = write_orders(tmp_path, [mk(test="TSH"), mk(acc="B", location="XRAY")])
    main(["check", str(f), "--rule", "lt008"])
    out = capsys.readouterr().out
    assert "LT008" in out and "LT007" not in out


def test_check_unknown_rule(tmp_path, capsys):
    f = write_orders(tmp_path, [mk()])
    assert main(["check", str(f), "--rule", "LT999"]) == 2
    assert "unknown rule" in capsys.readouterr().err


def test_check_output_file(tmp_path):
    f = write_orders(tmp_path, [mk(test="TSH")])
    out = tmp_path / "i.csv"
    main(["check", str(f), "-o", str(out)])
    assert out.read_text(encoding="utf-8").startswith("line,accession,rule")


def test_report_text(tmp_path, capsys):
    f = write_orders(tmp_path, [mk()])
    assert main(["report", str(f)]) == 0
    assert "Percent within target" in capsys.readouterr().out


def test_report_json(tmp_path, capsys):
    f = write_orders(tmp_path, [mk()])
    main(["report", str(f), "--format", "json"])
    assert json.loads(capsys.readouterr().out)["totals"]["usable"] == 1


def test_report_html(tmp_path):
    f = write_orders(tmp_path, [mk()])
    out = tmp_path / "r.html"
    main(["report", str(f), "--format", "html", "-o", str(out)])
    assert out.read_text(encoding="utf-8").startswith("<!doctype html>")


def test_missing_file_exit_two(tmp_path, capsys):
    assert main(["report", str(tmp_path / "no.csv")]) == 2
    assert "error: cannot read" in capsys.readouterr().err


def test_bad_columns_exit_two(tmp_path, capsys):
    f = tmp_path / "o.csv"
    f.write_text("a,b\n1,2\n", encoding="utf-8")
    assert main(["check", str(f)]) == 2
    assert "missing column" in capsys.readouterr().err


def test_bad_policy_exit_two(tmp_path, capsys):
    f = write_orders(tmp_path, [mk()])
    p = tmp_path / "p.toml"
    p.write_text("nope = [", encoding="utf-8")
    assert main(["report", str(f), "--policy", str(p)]) == 2
    assert "TOML" in capsys.readouterr().err


def test_custom_policy_changes_targets(tmp_path, capsys):
    f = write_orders(tmp_path, [mk(c=0, r=0, v=50)])
    p = tmp_path / "p.toml"
    p.write_text(POLICY_TOML.replace("STAT = 60", "STAT = 40", 1), encoding="utf-8")
    main(["report", str(f), "--policy", str(p), "--format", "json"])
    assert json.loads(capsys.readouterr().out)["targets"][0]["within"] == 0


def test_as_of_flag_flags_future(tmp_path, capsys):
    f = write_orders(tmp_path, [mk()])
    main(["check", str(f), "--as-of", "2026-01-06T08:30"])
    assert "LT006" in capsys.readouterr().out


def test_as_of_flag_bad_value(tmp_path, capsys):
    f = write_orders(tmp_path, [mk()])
    assert main(["check", str(f), "--as-of", "tomorrow"]) == 2
    assert "--as-of" in capsys.readouterr().err


def test_python_dash_m_entry_point():
    import os
    import subprocess
    import sys
    from pathlib import Path

    src = str(Path(__file__).resolve().parents[1] / "src")
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(
        p for p in (src, os.environ.get("PYTHONPATH")) if p)}
    r = subprocess.run([sys.executable, "-m", "lab_tat", "rules"], capture_output=True, text=True,
                       check=False, env=env)
    assert r.returncode == 0 and "LT013" in r.stdout
