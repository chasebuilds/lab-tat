import re
from html.parser import HTMLParser
from pathlib import Path

import pytest

from lab_tat.html_report import columns, control_chart, hbar, stack, to_html
from lab_tat.rules import RULES

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "docs" / "example-report.html").read_text(encoding="utf-8")
TABS = ["overview", "intervals", "targets", "bottlenecks", "critical", "trend", "issues"]


class Collect(HTMLParser):
    def __init__(self):
        super().__init__()
        self.stack, self.ids, self.errors = [], [], []
        self.void = {"meta", "br", "hr", "img", "input", "link", "path", "line", "rect",
                     "circle"}

    def handle_starttag(self, tag, attrs):
        for k, v in attrs:
            if k == "id":
                self.ids.append(v)
        if tag not in self.void:
            self.stack.append(tag)

    def handle_startendtag(self, tag, attrs):
        for k, v in attrs:
            if k == "id":
                self.ids.append(v)

    def handle_endtag(self, tag):
        if tag in self.void:
            return
        if not self.stack or self.stack[-1] != tag:
            self.errors.append(tag)
        else:
            self.stack.pop()


def parsed():
    p = Collect()
    p.feed(HTML)
    return p


def test_tags_balance():
    p = parsed()
    assert not p.errors and not p.stack


def test_ids_are_unique():
    ids = parsed().ids
    assert len(ids) == len(set(ids))


@pytest.mark.parametrize("tab", TABS)
def test_tab_section_and_nav_link(tab):
    assert f'<section id="{tab}"' in HTML and f'href="#{tab}"' in HTML


def test_only_overview_visible_at_first():
    assert HTML.count("<section ") == 7 and HTML.count("<section id=") == 7
    assert HTML.count(" hidden>") >= 6 and '<section id="overview">' in HTML


def test_no_external_assets():
    assert not re.findall(r'(?:src|href)="https?://', HTML)
    assert "<link" not in HTML and "@import" not in HTML and "url(http" not in HTML


def test_no_scripts_from_elsewhere():
    assert HTML.count("<script") == 1 and "<script src" not in HTML


def test_inline_svg_charts_present():
    assert HTML.count("<svg") >= 5 and 'role="img"' in HTML


def test_light_and_dark_themes():
    assert "prefers-color-scheme:dark" in HTML and "data-theme=dark" in HTML
    assert 'id="theme"' in HTML and "backdrop-filter" in HTML


def test_viewport_and_title():
    assert 'name="viewport"' in HTML and "<title>lab-tat report</title>" in HTML


def test_synthetic_and_policy_notice_in_footer():
    assert "All data is synthetic" in HTML and "local policy examples" in HTML


def test_story_is_shown():
    assert "Story found" in HTML and "ED STAT TROP ordered on night shift" in HTML


@pytest.mark.parametrize("rid", list(RULES))
def test_every_rule_listed(rid):
    assert f">{rid}</td>" in HTML


def test_issue_table_rows_carry_rule_for_filtering():
    assert len(re.findall(r'<tr data-rule="LT\d{3}">', HTML)) == 37


def test_dimension_tabs():
    for d in ("test", "priority", "location", "shift", "hour"):
        assert f'data-d="{d}"' in HTML


def test_html_escapes_text():
    from helpers import ds, mk

    from lab_tat.analysis import analyze
    from lab_tat.policy import default_policy

    p = default_policy()
    an = analyze(ds([mk(acc="<b>x</b>", test="TSH")], p), p)
    out = to_html(an)
    assert "<b>x</b>" not in out and "&lt;b&gt;x&lt;/b&gt;" in out


def test_html_for_empty_input_renders():
    from helpers import ds

    from lab_tat.analysis import analyze
    from lab_tat.policy import default_policy

    p = default_policy()
    out = to_html(analyze(ds([], p), p))
    assert "Nothing to show" in out and "No sustained drop" in out


def test_hbar_empty_and_zero():
    assert "Nothing to show" in hbar([], "x") and "Nothing to show" in hbar([("a", 0, 1)], "x")


def test_hbar_one_bar_per_item():
    assert hbar([("a", 1, 1), ("b", 2, 2)], "t").count("<rect") == 2


def test_stack_segments_and_target():
    s = stack([("T", [10, 20, 30], 60)], ("order_to_collect", "transport", "in_lab"), "t")
    assert s.count("<rect") == 3 and 'class="tgt"' in s and ">60<" in s


def test_columns_bars():
    assert columns([("00", 5, 3), ("01", 7, 4)], "t", 6).count("<rect") == 2
    assert "Nothing to show" in columns([], "t", None)


def test_control_chart_marks_signals():
    pts = [{"date": f"2026-01-{d:02d}", "n": 10, "within": 5, "pct": 50.0, "lcl": 20.0,
            "ucl": 80.0, "flag": "below" if d == 3 else ""} for d in range(1, 6)]
    c = control_chart(pts, 50.0, "t")
    assert c.count("dot sig") == 1 and c.count("<circle") == 5
    assert "Not enough days" in control_chart(pts[:1], 50.0, "t")


def test_report_is_deterministic():
    from lab_tat.analysis import analyze
    from lab_tat.demo import orders_csv
    from lab_tat.loader import load_text
    from lab_tat.policy import default_policy

    p = default_policy()
    assert to_html(analyze(load_text(orders_csv(), p), p)) == HTML


def _small_report():
    from helpers import mk, run
    rows = [mk(acc=f"S{i}") for i in range(3)] + [mk(acc=f"R{i}", priority="ROUTINE", v=120)
                                                  for i in range(3)]
    rows.append(mk(acc="K", critical="Y", call=-2))
    return to_html(run(rows))


def test_every_table_header_has_scope():
    out = _small_report()
    for doc in (out, HTML):
        assert len(re.findall(r"<th[ >]", doc)) == doc.count('<th scope="col"') > 0


def test_no_empty_table_headers():
    assert not re.search(r"<th[^>]*></th>", _small_report())
    assert not re.search(r"<th[^>]*></th>", HTML)


def test_every_chart_sits_in_its_own_scroller():
    for doc in (_small_report(), HTML):
        assert doc.count("<svg") == doc.count('<div class="chart"><svg')
    assert ".chart{overflow-x:auto}.chart svg{display:block;min-width:640px}" in HTML


def test_overview_tiles_split_by_priority_not_pooled():
    out = _small_report()
    assert ">STAT median / p90<" in out and ">ROUTINE median / p90<" in out
    assert ">Median total<" not in out and ">Specimens<" not in out
    assert ">Rows in file<" in out and "left out" in out


def test_calls_before_verification_are_disclosed():
    assert "1 call time(s) before verification are left out." in _small_report()


def test_hour_bars_carry_n():
    assert "n 1</title>" in columns([("05", 40, 1)], "t", None)


def test_text_report_discloses_calls_before_verification():
    from helpers import mk, run

    from lab_tat.reports import to_text
    assert "1 called before verification (left out)" in to_text(run([mk(critical="Y", call=-2)]))


def test_target_chart_shows_full_priority_and_fits_it():
    labels = re.findall(r'<text class="muted" x="(\d+)" y="\d+" text-anchor="end">'
                        r'([A-Z]+ ROUTINE)</text>', HTML)
    assert labels and " ROUT<" not in HTML
    for x, lab in labels:
        assert int(x) >= 7.5 * len(lab), lab
