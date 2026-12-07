# lab-tat

[![ci](https://github.com/chasebuilds/lab-tat/actions/workflows/ci.yml/badge.svg)](https://github.com/chasebuilds/lab-tat/actions) ![python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue) ![license MIT](https://img.shields.io/badge/license-MIT-green)

Turnaround-time (TAT) analytics for a clinical lab, run on a CSV of specimens with four
timestamps each: ordered, collected, received in the lab, and verified (resulted), plus an
optional call time for critical values. It splits every specimen into order-to-collect,
transport and in-lab time, reports the median, p90 and p95 by test, priority (STAT or routine),
ordering location, hour of day and shift, and counts the share within a target you set in an
editable TOML policy. It finds outlier specimens, says which interval drives the misses for each
test and location, checks critical-value call times, draws a daily control chart of STAT percent
within target, and pinpoints a sustained drop on one date. Thirteen data-quality rules `LT001`
to `LT013` say what is wrong with a row and where. The output is text, JSON, CSV, and a
single-file HTML report with inline SVG charts, tabs, and light and dark themes.

**Who it's for:** lab managers, quality analysts and health data teams who have an order export
and want to see where the time goes, and which rows cannot be trusted, before building a
dashboard.

**All data in this repository is synthetic.** The demo orders come from a seeded generator in the
repo. They describe no real patient, specimen, facility or lab, and no protected health
information (PHI) is used, stored or needed. The files have no patient columns at all, the
accession numbers are invented, and every result is made up. Do not put real orders into the demo
folders, an issue or a pull request.

**Targets are local policy examples, not accreditation requirements.** The minute targets,
shift hours, call limit and outlier multiple in `policy.toml` are numbers a made-up lab might
choose. They are not taken from any accrediting body or standard. Edit the file to match your
own lab.

![Overview of the lab-tat report, light theme](docs/overview-light.png)

![Daily STAT control chart, dark theme](docs/trend-dark.png)

[Live example report](https://chasebuilds.github.io/lab-tat/example-report.html) (the committed demo, rendered from synthetic data).

## What it answers

Numbers below are from the committed synthetic demo (`examples/demo/orders.csv`, 35 days, five locations, six tests).

- How clean is the feed? 3,616 rows hold 3,569 usable specimens; 16 are cancelled and 37 findings (33 error, 4 warning) sit on 37 rows. Every rule fires exactly the number of times the generator planted it, and nothing else fires.
- Are we meeting targets? 3,354 of 3,569 specimens (94.0%) are within target. STAT medians are 41 minutes total (p90 61, p95 72) against 122 minutes (p90 176, p95 198) for routine.
- Which STAT tests and places miss? Lactate (73.2%) and INR (75.5%) are lowest by test; surgical floors (55.4%) and the medical floors (72.9%) are lowest by location. Night STAT is 79.8% against 88.0% on days.
- What drives the misses? Basic metabolic panels from SURG miss 21 times, and 17 of those (81.0%) are order-to-collect time, not transport or the lab.
- What changed, and when? ED STAT troponin ordered on night shift fell from 94.4% within target (36 specimens) to 8.7% (23 specimens) from 2026-01-26, and the transport interval rose from a median of 6 to 45 minutes.
- Are critical values called in time? 123 critical results have a call time; 74.8% were called within the 15-minute example policy, with a median of 10 minutes and a p90 of 24.8. OPD is slowest (30.0% of 10), and 4 critical results have no call time at all.
- Which specimens are extreme? 40 specimens run past their test and priority p99 or three times target.
- Is the process in control? The daily STAT centre line is 86.0% and no single day falls outside the 3 sigma limits, so the story shows up in the drill-down rather than the daily chart.

- Stdlib only at runtime (Python 3.11+). No dependencies.
- 700+ tests (the suite collects at least 700), ruff clean.
- Everything is deterministic: the generator is seeded with `random.Random(int)` and every check is plain code.
- Related: [ed-flow](https://github.com/chasebuilds/ed-flow), ED throughput analytics, and
  [hl7-lint](https://github.com/chasebuilds/hl7-lint), an HL7 v2 validator, built the same way.

## Quickstart

```text
pip install -e ".[dev]"
lab-tat demo examples/demo
lab-tat check examples/demo/orders.csv
lab-tat check examples/demo/orders.csv --rule LT005
lab-tat report examples/demo/orders.csv
lab-tat report examples/demo/orders.csv --format html -o report.html
lab-tat report examples/demo/orders.csv --format json
lab-tat policy -o my-policy.toml
lab-tat report orders.csv --policy my-policy.toml --as-of 2026-02-10T00:00
lab-tat rules
```

`check` exits 1 when any error-level finding exists. `--as-of` sets the moment after which a
timestamp counts as in the future (`LT006`); without it, the policy value is used, and with
neither the check is skipped.

## Input

One CSV row per specimen. Required columns: `accession, test, priority, location, ordered,
collected, received, verified`. Optional: `critical` (Y or N), `called` (the call time for a
critical result) and `status` (`final` or `cancelled`). Timestamps are `YYYY-MM-DDTHH:MM`
(a space works too, seconds are optional, no time zones). Test, priority and location are
matched case-insensitively against the policy.

## Definitions

| Term | Meaning |
| --- | --- |
| order_to_collect | collected minus ordered |
| transport | received minus collected |
| in_lab | verified minus received |
| total | verified minus ordered |
| within target | the policy basis (total by default, or `collect_to_verify`, or `in_lab`) is less than or equal to the target minutes |
| hour of day, shift, date | taken from the order time; shifts are set in the policy and must cover the day exactly once. The daily chart and the story use the order's calendar date, so a night shift that crosses midnight is split across two dates |
| clock | timestamps are local wall-clock times with no time zone. An interval that crosses a daylight saving change is off by an hour; convert to one zone or UTC before loading |
| specimen | one row is one specimen. A repeated accession is flagged (`LT001`) and only the first row is used. Add-on tests and redraws are not linked to their original order: each is its own row with its own times |
| percentile | linear interpolation between the closest ranks (R type 7, NumPy default, Excel PERCENTILE.INC): position `h = (n - 1) * p / 100`, value `x[floor(h)] + (h - floor(h)) * (x[floor(h) + 1] - x[floor(h)])` |
| outlier | a specimen whose target-basis time is above its test and priority p99 (needs 20 or more specimens in the group) or above the target times the policy multiple |
| bottleneck | each missed specimen is blamed on the interval with the largest excess over that interval's median for the same test and priority; the table shows the most blamed interval per test and location (5 or more misses) |
| control chart | a p-chart of daily STAT percent within target: centre line is the overall share, limits are 3 binomial sigmas for each day's count |
| story | the STAT test, location and shift with the biggest drop in percent within target across one date, with at least 15 specimens on each side and a drop of at least 20 points |
| critical call time | called minus verified, compared with the policy limit, over analyzed specimens only. A call logged before verification is left out and counted separately |

A row with any finding other than `LT011` is left out of the statistics, because its timestamps
or labels cannot be trusted. It still appears in `issues.csv` and on the Issues tab.

## Rules

| Rule | Severity | What it flags |
| --- | --- | --- |
| LT001 | error | Duplicate accession (the later row) |
| LT002 | error | Collected before ordered |
| LT003 | error | Received before collected |
| LT004 | error | Verified before received |
| LT005 | error | Missing required timestamp (cancelled specimens need only ordered) |
| LT006 | error | Timestamp after the as-of time |
| LT007 | error | Test code not in the policy |
| LT008 | error | Location not in the policy |
| LT009 | error | Priority not allowed for the test |
| LT010 | error | Unreadable value (timestamp, critical flag, status, blank accession) |
| LT011 | warning | Critical result without a call time |
| LT012 | error | An interval longer than the policy limit (7 days) |
| LT013 | error | Cancelled specimen with a verified time |

## Scope

This is an analytics sketch built from general knowledge of how labs track turnaround time. It
is not a laboratory information system, not a quality-management system, and not a substitute
for your lab's own definitions of TAT or its accreditation checklists.

## Development

```text
python -m venv .venv
.venv/bin/pip install -e ".[dev]"     # on Windows: .venv\Scripts\pip
ruff check .
python -m pytest
```

The demo is regenerated byte for byte by `lab-tat demo examples/demo`; a test compares it with the
committed files, and `docs/example-report.html` is the same file as `examples/demo/out/report.html`.
