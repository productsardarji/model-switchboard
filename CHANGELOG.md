# Changelog

## v2 (December 2026): success metrics in code, and the supplier-chase lane

**Why:** v1 met its own targets (touchless rate, wrong updates, hidden delays, cost) but those were outputs. Measured by planner time per email, it missed, and the review queue showed that supplier chases were most of the remaining time. See [ROADMAP.md](ROADMAP.md).

**Metrics**
- `data/targets.csv`: nine success metrics (one outcome, four drivers, two guardrails, two counter-metrics), each with a target, timeframe, leading or lagging, how it is measured live, how its baseline is set and a decision rule.
- `sql/switchboard.sql`: planner minutes per email for every policy (new `routed.planner_minutes`), and new `metrics`, `scorecard` and `queue_mix` results. The demo, the evals and the docs all read these.
- New `today` policy (planners read every email), so the baseline comes from the same code as everything else.
- Total cost now counts planner time from the time model (chases, checks, audits, false alarms) instead of a flat 3 minutes per review. This raised v1's total cost; the old figure undercounted the slow items.
- `decision/make_scorecard.py` writes `METRICS.md` and the tables in the README from the SQL. An eval fails if they drift.

**The v2 change**
- `agent/reader.py`: `precheck()` catches emails only the supplier can fix, before any model; `supplier_question()` drafts the question for the planner to send.
- `agent/switchboard.py`, `sql/switchboard.sql`: `chase_lane` setting and the new lane. `data/policies.csv` adds `switchboard_v2`. "Your setup" in the demo starts on v2.
- `data/features.csv` adds `chase` and `chase_question`. `data/attempts.csv` is unchanged.
- `data/settings.csv` adds chase, check and audit minutes. Manual handling is now 5 minutes for a plain email and 12 for a chase, which averages to the 5.9 minutes per email the old flat 6 stood in for.

**Demo:** a scorecard panel (today, v1, v2 and your setup against each target), a queue-mix table, a switch for the supplier-chase lane, sliders for chase minutes, and the drafted question shown on each chase email.

**Evals and tests:** 39 eval checks (was 28) and 66 unit tests (was 37), including: the pre-check never takes an email with a usable date, every supplier-side email gets a question, questions never name another supplier's order, planner minutes recomputed in plain Python match the SQL, and turning the lane off gives back v1 exactly. New unit tests cover the pre-check, the question, the router and the metrics. `tests/page/test_page.js` checks the demo offline (29 checks).

**Write-up:** README cut from 30 sections to the ones a reader needs; METRICS.md, ROADMAP.md and this changelog added.

## v1 (December 2026)

Router by difficulty (rules, small, mid, large, planner), code checks and grounding, the per-lane model swap gate, cost to serve and margin by price, a browser demo on DuckDB-WASM, 28 eval checks and 37 unit tests.
