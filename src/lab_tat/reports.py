"""Text, JSON and CSV outputs."""

from __future__ import annotations

import csv
import io
import json

from lab_tat import __version__
from lab_tat.analysis import INTERVALS, Analysis
from lab_tat.rules import RULES

NOTE = ("All data is synthetic. Targets are local policy examples, not accreditation "
        "requirements.")


def issues_csv(an: Analysis) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["line", "accession", "rule", "severity", "field", "text"])
    for i in an.dataset.issues:
        w.writerow([i.line, i.accession, i.rule, i.severity, i.field, i.text])
    return buf.getvalue()


def rule_counts(an: Analysis) -> dict[str, int]:
    counts = dict.fromkeys(RULES, 0)
    for i in an.dataset.issues:
        counts[i.rule] += 1
    return counts


def to_json(an: Analysis) -> str:
    counts = rule_counts(an)
    data = {
        "tool": "lab-tat", "version": __version__, "note": NOTE, "policy": an.policy.name,
        "basis": an.policy.basis, "totals": an.totals,
        "rules": {r: {"severity": RULES[r].severity, "title": RULES[r].title,
                      "count": counts[r]} for r in RULES},
        "overall": an.overall, "breakdowns": an.breakdowns, "targets": an.targets,
        "target_locations": an.target_locations, "target_shifts": an.target_shifts,
        "bottlenecks": an.bottlenecks, "outliers": an.outliers, "critical": an.critical,
        "trend": an.trend, "story": an.story,
    }
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


def _table(headers: list[str], rows: list[list[object]]) -> list[str]:
    cells = [[str(c) for c in r] for r in rows]
    widths = [max(len(h), *(len(r[i]) for r in cells)) if cells else len(h)
              for i, h in enumerate(headers)]
    line = "  ".join(h.ljust(w) for h, w in zip(headers, widths, strict=True)).rstrip()
    out = [line]
    for r in cells:
        out.append("  ".join(c.ljust(w) for c, w in zip(r, widths, strict=True)).rstrip())
    return out


def to_text(an: Analysis) -> str:
    t = an.totals
    out = [f"lab-tat {__version__}", NOTE, "",
           f"Policy: {an.policy.name} (basis: {an.policy.basis})",
           f"Rows {t['rows']}, usable {t['usable']}, cancelled {t['cancelled']}, flagged rows "
           f"{t['flagged_rows']}, findings {t['issues']} ({t['errors']} error, "
           f"{t['warnings']} warning)",
           f"Within target {t['within_target']} of {t['with_target']} ({t['pct_within']}%), "
           f"outliers {t['outliers']}", ""]
    if an.story:
        out += ["Story: " + an.story["text"], ""]
    out.append("Intervals in minutes (median / p90 / p95)")
    rows = [[k, *(an.overall[i][s] for i in INTERVALS for s in ("median", "p90", "p95"))]
            for k in ("all",)]
    heads = ["group"] + [f"{i[:6]} {s}" for i in INTERVALS for s in ("med", "p90", "p95")]
    out += _table(heads, rows) + [""]
    for dim in ("test", "priority", "location", "shift"):
        out.append(f"By {dim}")
        rows = [[b["key"], b["n"], *(f"{b[i]['median']:g}/{b[i]['p90']:g}/{b[i]['p95']:g}"
                                      for i in INTERVALS)] for b in an.breakdowns[dim]]
        out += _table([dim, "n", *INTERVALS], rows) + [""]
    out.append("Percent within target")
    out += _table(["test", "priority", "target", "n", "within", "pct"],
                  [[x["test"], x["priority"], f"{x['target']:g}", x["n"], x["within"],
                    x["pct"]] for x in an.targets]) + [""]
    out.append("Bottlenecks (interval that drives the misses)")
    out += _table(["test", "location", "n", "misses", "miss%", "driver", "driver%"],
                  [[b["test"], b["location"], b["n"], b["misses"], b["miss_pct"], b["driver"],
                    b["driver_pct"]] for b in an.bottlenecks[:15]]) + [""]
    c = an.critical
    out.append(f"Critical calls (verify to call, policy {c['limit']:g} min): "
               f"{c['overall']['n']} called, {c['overall']['pct']}% within, median "
               f"{c['overall']['median']:g}, p90 {c['overall']['p90']:g}; "
               f"{c['missing_call']} critical without a call time"
               + (f", {c['negative']} called before verification (left out)"
                  if c["negative"] else ""))
    tr = an.trend
    out.append(f"STAT within target: centre {tr['center']}%, {len(tr['signals'])} control "
               "signal(s)" + (": " + ", ".join(tr["signals"]) if tr["signals"] else ""))
    out += ["", "Findings by rule"]
    counts = rule_counts(an)
    out += _table(["rule", "severity", "count", "title"],
                  [[r, RULES[r].severity, counts[r], RULES[r].title] for r in RULES])
    return "\n".join(out) + "\n"
