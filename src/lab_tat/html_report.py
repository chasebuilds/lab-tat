"""Self-contained HTML report: inline SVG charts, tabs, light and dark, no external assets."""

from __future__ import annotations

from html import escape
from typing import Any

from lab_tat import __version__
from lab_tat._style import CSS as BASE_CSS
from lab_tat.analysis import DIMENSIONS, INTERVALS, Analysis, breakdown
from lab_tat.policy import BASES
from lab_tat.reports import NOTE, rule_counts
from lab_tat.rules import RULES

TABS = (("overview", "Overview"), ("intervals", "Intervals"), ("targets", "Targets"),
        ("bottlenecks", "Bottlenecks"), ("critical", "Critical calls"), ("trend", "Trend"),
        ("issues", "Issues"))
PART_CLASS = {"order_to_collect": "f1", "transport": "f0", "in_lab": "f2"}
LABELS = {"order_to_collect": "Order to collect", "transport": "Transport",
          "in_lab": "In lab", "total": "Total"}

EXTRA_CSS = """
.track{fill:var(--track)}
.ctl{stroke:var(--muted);stroke-width:1.2;stroke-dasharray:2 3}
.lim{fill:none;stroke:var(--bad);stroke-width:1.2;stroke-dasharray:5 3}
.dot{fill:var(--accent)}.dot.sig{fill:var(--bad)}
.vtabs{display:flex;flex-wrap:wrap;gap:6px;margin-bottom:12px}
.vtabs button{border:1px solid var(--edge);background:var(--pill);color:var(--ink);
border-radius:999px;padding:4px 12px;font:inherit;font-size:12px;cursor:pointer}
.vtabs button.on{background:var(--pill-on);color:var(--pill-on-ink)}
.callout{border-left:4px solid var(--accent);padding:8px 14px;margin:0 0 14px;font-size:14px}
.chart{overflow-x:auto}.chart svg{display:block;min-width:640px}
"""

JS = """
(function(){
var p=new URLSearchParams(location.search),t=p.get('theme');
if(t==='dark'||t==='light'){document.documentElement.setAttribute('data-theme',t);}
var tabs=%TABS%;
function show(id){if(tabs.indexOf(id)<0)id='overview';
tabs.forEach(function(x){var s=document.getElementById(x);if(s)s.hidden=(x!==id);
var a=document.querySelector('nav a[href="#'+x+'"]');if(a)a.classList.toggle('on',x===id);});}
window.addEventListener('hashchange',function(){show(location.hash.slice(1));});
show(location.hash.slice(1));window.scrollTo(0,0);
setTimeout(function(){window.scrollTo(0,0);},0);
document.getElementById('theme').addEventListener('click',function(){
var r=document.documentElement,d=r.getAttribute('data-theme');
var dark=d?d==='dark':matchMedia('(prefers-color-scheme: dark)').matches;
r.setAttribute('data-theme',dark?'light':'dark');});
function group(sel,attr,panel){document.querySelectorAll(sel+' button').forEach(function(b){
b.addEventListener('click',function(){var k=b.getAttribute(attr);
document.querySelectorAll(sel+' button').forEach(function(x){x.classList.toggle('on',x===b);});
document.querySelectorAll(panel).forEach(function(pn){pn.hidden=pn.getAttribute(attr)!==k;});});});}
group('#dfilter','data-d','.dpanel');
document.querySelectorAll('#rfilter button').forEach(function(b){
b.addEventListener('click',function(){var r=b.getAttribute('data-k');
document.querySelectorAll('#rfilter button').forEach(function(x){x.classList.toggle('on',x===b);});
document.querySelectorAll('#issuetable tbody tr').forEach(function(tr){
tr.hidden=!(r==='all'||tr.getAttribute('data-rule')===r);});});});
})();
""".replace("%TABS%", "[" + ",".join(f"'{k}'" for k, _ in TABS) + "]")


def _e(v: object) -> str:
    return escape(str(v), quote=True)


def _g(v: float) -> str:
    return f"{v:g}"


def _tile(k: str, v: str, hi: bool = False) -> str:
    return (f'<div class="tile{" hi" if hi else ""}"><div class="k">{_e(k)}</div>'
            f'<div class="v">{_e(v)}</div></div>')


def _table(headers: list[str], rows: list[list[Any]], left: int = 1,
           ids: list[str] | None = None, table_id: str = "") -> str:
    head = "".join(f'<th scope="col" class="{"" if i < left else "n"}">{_e(h)}</th>'
                   for i, h in enumerate(headers))
    body = []
    for k, r in enumerate(rows):
        cells = "".join(f'<td class="{"" if i < left else "n"}">{_e(c)}</td>'
                        for i, c in enumerate(r))
        attr = f' data-rule="{_e(ids[k])}"' if ids else ""
        body.append(f"<tr{attr}>{cells}</tr>")
    tid = f' id="{table_id}"' if table_id else ""
    return (f'<div class="scroll"><table{tid}><thead><tr>{head}</tr></thead>'
            f'<tbody>{"".join(body)}</tbody></table></div>')


def _svg(w: int, h: int, aria: str, body: str) -> str:
    return (f'<div class="chart"><svg viewBox="0 0 {w} {h}" width="100%" role="img" '
            f'aria-label="{_e(aria)}" xmlns="http://www.w3.org/2000/svg">{body}</svg></div>')


def hbar(items: list[tuple[str, float, int]], aria: str, left: int = 112, unit: str = "",
         top: float | None = None) -> str:
    """Horizontal bars from zero. Each item is (label, value, color index)."""
    if not items or max(v for _, v, _ in items) == 0:
        return '<p class="note">Nothing to show.</p>'
    w, right, row = 560, 56, 24
    top = top or max(v for _, v, _ in items)
    p = []
    for i, (label, v, c) in enumerate(items):
        y = 4 + row * i
        bw = (w - left - right) * v / top
        p.append(f'<text class="muted" x="{left - 8}" y="{y + 15}" text-anchor="end">'
                 f'{_e(label)}</text><rect class="bar b{c}" x="{left}" y="{y + 3}" '
                 f'width="{max(bw, 1.5):.1f}" height="{row - 8}" rx="4"><title>{_e(label)}: '
                 f'{_g(v)}{unit}</title></rect><text x="{left + bw + 6:.1f}" y="{y + 15}">'
                 f'{_g(v)}{unit}</text>')
    return _svg(w, 8 + row * len(items), aria, "".join(p))


def stack(items: list[tuple[str, list[float], float | None]], parts: tuple[str, ...],
          aria: str) -> str:
    """Stacked horizontal bars of interval medians; the marker is a target line."""
    if not items:
        return '<p class="note">Nothing to show.</p>'
    w, left, right, row = 560, 112, 40, 26
    top = max(max(sum(v), t or 0) for _, v, t in items) * 1.08 or 1
    scale = (w - left - right) / top
    p = []
    for i, (label, vals, target) in enumerate(items):
        y = 4 + row * i
        x = float(left)
        p.append(f'<text class="muted" x="{left - 8}" y="{y + 16}" text-anchor="end">'
                 f'{_e(label)}</text>')
        for part, v in zip(parts, vals, strict=True):
            bw = v * scale
            p.append(f'<rect class="{PART_CLASS[part]}" x="{x:.1f}" y="{y + 3}" '
                     f'width="{max(bw, 0.5):.1f}" height="{row - 8}"><title>{_e(label)} '
                     f'{_e(LABELS[part])}: {_g(round(v, 1))} min</title></rect>')
            x += bw
        p.append(f'<text x="{x + 6:.1f}" y="{y + 16}">{_g(round(sum(vals), 1))}</text>')
        if target:
            tx = left + target * scale
            p.append(f'<line class="tgt" x1="{tx:.1f}" x2="{tx:.1f}" y1="{y + 1}" '
                     f'y2="{y + row - 3}"><title>target {_g(target)} min</title></line>')
    return _svg(w, 8 + row * len(items), aria, "".join(p))


def legend(parts: tuple[str, ...]) -> str:
    return '<div class="legend">' + "".join(
        f'<span><span class="sw {PART_CLASS[p]}"></span>{_e(LABELS[p])}</span>'
        for p in parts) + '<span><span class="sw" style="background:var(--bad)"></span>'\
        "target</span></div>"


def columns(values: list[tuple[str, float, int]], aria: str, target: float | None) -> str:
    """Vertical bars (hour of day) with an optional dashed target line; items carry their n."""
    if not values:
        return '<p class="note">Nothing to show.</p>'
    w, h, left, bottom, top_pad = 560, 190, 36, 24, 10
    peak = max(max(v for _, v, _ in values), target or 0) * 1.1 or 1
    plot = h - bottom - top_pad
    step = (w - left - 8) / len(values)
    p = [f'<line class="axis" x1="{left}" x2="{w - 8}" y1="{top_pad + plot}" '
         f'y2="{top_pad + plot}"/>']
    for i, (label, v, n) in enumerate(values):
        bh = plot * v / peak
        x = left + i * step
        p.append(f'<rect class="bar b1" x="{x + 2:.1f}" y="{top_pad + plot - bh:.1f}" '
                 f'width="{max(step - 4, 1):.1f}" height="{bh:.1f}" rx="2"><title>{_e(label)}:00 '
                 f'median {_g(v)} min, n {n}</title></rect>')
        if i % 3 == 0:
            p.append(f'<text class="muted" x="{x + step / 2:.1f}" y="{h - 8}" '
                     f'text-anchor="middle">{_e(label)}</text>')
    for frac in (0.5, 1.0):
        v = peak * frac / 1.1
        y = top_pad + plot - plot * v / peak
        p.append(f'<text class="muted" x="{left - 4}" y="{y + 4:.1f}" text-anchor="end">'
                 f'{v:.0f}</text>')
    if target:
        y = top_pad + plot - plot * target / peak
        p.append(f'<line class="tgt" x1="{left}" x2="{w - 8}" y1="{y:.1f}" y2="{y:.1f}">'
                 f'<title>target {_g(target)} min</title></line>')
    return _svg(w, h, aria, "".join(p))


def control_chart(points: list[dict], center: float, aria: str) -> str:
    """Daily percent within target as a p-chart: centre line and 3 sigma limits."""
    if len(points) < 2:
        return '<p class="note">Not enough days to chart.</p>'
    w, h, left, bottom, top_pad = 700, 260, 40, 26, 10
    lo = max(0.0, min(min(p["lcl"] for p in points), min(p["pct"] for p in points)) - 5)
    plot = h - bottom - top_pad
    span = 100 - lo
    step = (w - left - 12) / (len(points) - 1)

    def xy(i: int, v: float) -> tuple[float, float]:
        return left + i * step, top_pad + plot * (100 - v) / span

    def path(key: str) -> str:
        return " ".join(f'{"M" if i == 0 else "L"}{xy(i, p[key])[0]:.1f},{xy(i, p[key])[1]:.1f}'
                        for i, p in enumerate(points))

    p = []
    for tick in range(int(lo // 10 * 10) + 10, 101, 10):
        y = xy(0, tick)[1]
        p.append(f'<line class="axis" x1="{left}" x2="{w - 12}" y1="{y:.1f}" y2="{y:.1f}"/>'
                 f'<text class="muted" x="{left - 6}" y="{y + 4:.1f}" text-anchor="end">'
                 f'{tick}</text>')
    cy = xy(0, center)[1]
    p.append(f'<line class="ctl" x1="{left}" x2="{w - 12}" y1="{cy:.1f}" y2="{cy:.1f}"><title>'
             f'centre {center}%</title></line>')
    p.append(f'<path class="lim" d="{path("ucl")}"/><path class="lim" d="{path("lcl")}"/>')
    p.append(f'<path class="ln l0" d="{path("pct")}"/>')
    for i, pt in enumerate(points):
        x, y = xy(i, pt["pct"])
        p.append(f'<circle class="dot{" sig" if pt["flag"] else ""}" cx="{x:.1f}" cy="{y:.1f}" '
                 f'r="{4 if pt["flag"] else 2.6}"><title>{_e(pt["date"])}: {pt["pct"]}% of '
                 f'{pt["n"]}</title></circle>')
        if i % 7 == 0:
            p.append(f'<text class="muted" x="{x:.1f}" y="{h - 8}" text-anchor="middle">'
                     f'{_e(pt["date"][5:])}</text>')
    return _svg(w, h, aria, "".join(p))


def _bm(row: dict, parts: tuple[str, ...]) -> list[float]:
    return [row[p]["median"] for p in parts]


def _interval_table(rows: list[dict], dim: str) -> str:
    heads = [dim, "n"] + [f"{LABELS[i]} {s}" for i in INTERVALS for s in ("median", "p90", "p95")]
    data = [[r["key"], r["n"], *(r[i][s] for i in INTERVALS for s in ("median", "p90", "p95"))]
            for r in rows]
    return _table(heads, data, 1)


def to_html(an: Analysis) -> str:
    t, pol = an.totals, an.policy
    parts = BASES[pol.basis]
    stat = pol.stat_priority
    # One median tile per priority: a pooled STAT plus routine median describes no specimen.
    tiles = "".join([
        _tile("Rows in file", f"{t['rows']:,}"), _tile("Analyzed", f"{t['usable']:,}"),
        _tile("Within target, all", f"{t['pct_within']}%", True),
        *(_tile(f"{b['key']} median / p90", f"{_g(b['total']['median'])} / "
                f"{_g(b['total']['p90'])} min") for b in an.breakdowns["priority"]),
        _tile("Outliers", str(t["outliers"])), _tile("Cancelled", str(t["cancelled"])),
        _tile("Findings", str(t["issues"]), True),
        _tile("Rows with a finding", str(t["flagged_rows"]))])
    split = (f'<p class="note">{t["rows"]:,} rows: {t["usable"]:,} analyzed and '
             f'{t["left_out"]:,} left out (cancelled, or with an error finding). '
             f'{t["error_rows"]:,} rows have an error and {t["cancelled"]:,} are cancelled; '
             "a row can be both. Warnings do not leave a row out. Within target: "
             f'{t["within_target"]:,} of {t["with_target"]:,} analyzed specimens, '
             "all priorities. Median and p90 tiles are total minutes, order to verify.</p>")
    story = (f'<p class="callout"><b>Story found.</b> {_e(an.story["text"])}</p>'
             if an.story else '<p class="note">No sustained drop found by the story finder.</p>')
    tgt_items = [(f'{x["test"]} {x["priority"]}', x["pct"], 2 if x["pct"] >= 90 else
                  3 if x["pct"] >= 80 else 4) for x in an.targets]
    # About 8 px per 12 px capital, so the longest label (e.g. "LACT ROUTINE") fits whole.
    tgt_left = max([100] + [16 + 8 * len(lab) for lab, _, _ in tgt_items])
    stat_recs = [r for r in an.recs if r.priority == stat]
    stat_rows = [(b["key"], _bm(b, parts), pol.target(b["key"], stat))
                 for b in breakdown(stat_recs, "test", list(pol.tests))]
    hour_rows = [(b["key"], b["total"]["median"], b["n"])
                 for b in breakdown(stat_recs, "hour", [f"{h:02d}" for h in range(24)])]
    dbuttons = "".join(f'<button class="{"on" if i == 0 else ""}" data-d="{d}">{d}</button>'
                       for i, d in enumerate(DIMENSIONS))
    dpanels = "".join(
        f'<div class="dpanel" data-d="{d}"{"" if i == 0 else " hidden"}>'
        f'{_interval_table(an.breakdowns[d], d)}</div>' for i, d in enumerate(DIMENSIONS))
    tgt_rows = [[x["test"], x["priority"], _g(x["target"]), x["n"], x["within"], f'{x["pct"]}%']
                for x in an.targets]
    loc_rows = [[x["location"], x["priority"], x["n"], x["within"], f'{x["pct"]}%']
                for x in an.target_locations]
    shift_rows = [[x["shift"], x["priority"], x["n"], x["within"], f'{x["pct"]}%']
                  for x in an.target_shifts]
    bn_rows = [[b["test"], b["location"], b["n"], b["misses"], f'{b["miss_pct"]}%',
                LABELS[b["driver"]], f'{b["driver_pct"]}%'] for b in an.bottlenecks]
    bn_chart = hbar([(f'{b["test"]} {b["location"]}', b["misses"], 4)
                     for b in an.bottlenecks[:10]], "Missed specimens by test and location", 100)
    out_rows = [[o["accession"], o["test"], o["priority"], o["location"], o["ordered"],
                 o["total"], LABELS[o["longest"]], o["reason"]] for o in an.outliers[:25]]
    c = an.critical
    ct_tiles = "".join([
        _tile("Called", str(c["overall"]["n"])), _tile("Within policy", f'{c["overall"]["pct"]}%',
                                                      True),
        _tile("Median call", f'{_g(c["overall"]["median"])} min'),
        _tile("p90 call", f'{_g(c["overall"]["p90"])} min'),
        _tile("No call time", str(c["missing_call"]), True)])
    ct_head = ["Called", "Within", "Pct", "Median", "p90", "p95"]
    neg = (f' {c["negative"]} call time(s) before verification are left out.'
           if c["negative"] else "")
    ct_loc = [[x["key"], x["n"], x["within"], f'{x["pct"]}%', x["median"], x["p90"], x["p95"]]
              for x in c["by_location"]]
    ct_test = [[x["key"], x["n"], x["within"], f'{x["pct"]}%', x["median"], x["p90"], x["p95"]]
               for x in c["by_test"]]
    tr = an.trend
    sig = ", ".join(tr["signals"]) or "none"
    tr_rows = [[p["date"], p["n"], p["within"], f'{p["pct"]}%', f'{p["lcl"]}%', f'{p["ucl"]}%',
                p["flag"] or "-"] for p in tr["points"]]
    counts = rule_counts(an)
    rule_rows = [[r.id, r.severity, r.title, counts[r.id]] for r in RULES.values()]
    filt = '<button class="on" data-k="all">all</button>' + "".join(
        f'<button data-k="{r}">{r}</button>' for r in RULES if counts[r])
    issue_rows = [[i.line, i.accession or "-", i.rule, i.severity, i.field, i.text]
                  for i in an.dataset.issues]
    nav = "".join(f'<a href="#{k}">{v}</a>' for k, v in TABS)
    head = ('<header><div><h1>lab-tat report</h1><div class="sub">Synthetic lab orders, '
            f'{_e(pol.name)}, lab-tat {__version__}</div></div><nav>{nav}'
            '<button id="theme" type="button">Theme</button></nav></header>')
    sections = f"""
<section id="overview"><div class="panel"><h2>Overview</h2>{split}<div class="tiles">{tiles}</div>
</div>
<div class="panel"><h2>Story</h2>{story}</div>
<div class="panel"><h2>Percent within target</h2><p class="note">Target basis: {_e(pol.basis)}.
Targets are local policy examples, not accreditation requirements.</p>
{hbar(tgt_items, "Percent within target by test and priority", tgt_left, "%", 100)}</div>
<div class="panel"><h2>{_e(stat)} median minutes by test</h2>
{stack(stat_rows, parts, f"{stat} median interval minutes by test")}{legend(parts)}</div>
</section>
<section id="intervals" hidden><div class="panel"><h2>Intervals</h2>
<p class="note">Minutes. Median, p90 and p95 use linear interpolation between ranks. Hour and
shift come from the order time.</p><div class="vtabs" id="dfilter">{dbuttons}</div>
{dpanels}</div>
<div class="panel"><h2>{_e(stat)} median total by order hour</h2>
{columns(hour_rows, f"{stat} median total minutes by hour of day", None)}</div></section>
<section id="targets" hidden><div class="panel"><h2>Within target by test</h2>
{_table(["Test", "Priority", "Target min", "n", "Within", "Pct"], tgt_rows, 2)}</div>
<div class="panel"><h2>By ordering location</h2>
{_table(["Location", "Priority", "n", "Within", "Pct"], loc_rows, 2)}</div>
<div class="panel"><h2>By shift</h2>
{_table(["Shift", "Priority", "n", "Within", "Pct"], shift_rows, 2)}</div></section>
<section id="bottlenecks" hidden><div class="panel"><h2>Bottlenecks</h2>
<p class="note">For each test and location, the interval with the largest excess over its median
in most missed specimens.</p>{bn_chart}
{_table(["Test", "Location", "n", "Misses", "Miss rate", "Driver", "Share of misses"], bn_rows, 2)}
</div><div class="panel"><h2>Outliers</h2><p class="note">Beyond the test and priority
p{_g(pol.outlier_percentile)} or {_g(pol.outlier_multiple)} x target. Longest 25 of
{t["outliers"]}.</p>
{_table(["Accession", "Test", "Priority", "Location", "Ordered", "Total", "Longest", "Reason"],
        out_rows, 5)}</div></section>
<section id="critical" hidden><div class="panel"><h2>Critical value calls</h2>
<p class="note">Verify to call, policy example {_g(c["limit"])} minutes. Analyzed specimens
only.{_e(neg)}</p>
<div class="tiles">{ct_tiles}</div></div>
<div class="panel"><h2>By location</h2>{_table(["Location", *ct_head], ct_loc, 1)}</div>
<div class="panel"><h2>By test</h2>{_table(["Test", *ct_head], ct_test, 1)}</div></section>
<section id="trend" hidden><div class="panel"><h2>{_e(stat)} within target, daily</h2>
<p class="note">p-chart: centre {tr["center"]}% over {tr["n"]} specimens, limits at 3 sigma for
each day's count. Days outside the limits: {_e(sig)}.</p>
{control_chart(tr["points"], tr["center"], f"Daily percent of {stat} within target")}</div>
<div class="panel"><h2>Daily values</h2>
{_table(["Date", "n", "Within", "Pct", "LCL", "UCL", "Signal"], tr_rows, 1)}</div></section>
<section id="issues" hidden><div class="panel"><h2>Rules</h2>
{_table(["Rule", "Severity", "Title", "Count"], rule_rows, 3)}</div>
<div class="panel"><h2>Every finding</h2><div class="filters" id="rfilter">{filt}</div>
{_table(["Line", "Accession", "Rule", "Severity", "Field", "Text"], issue_rows, 6,
        [i.rule for i in an.dataset.issues], "issuetable")}</div></section>"""
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1">'
            f"<title>lab-tat report</title><style>{BASE_CSS}{EXTRA_CSS}</style></head><body>"
            f'<div class="wrap">{head}{sections}<footer>{_e(NOTE)}</footer></div>'
            f"<script>{JS}</script></body></html>\n")
