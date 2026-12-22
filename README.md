# Model Switchboard

An AI tool that reads supplier delay emails and keeps a planner's ship dates current. Each email goes to the cheapest reader that can handle it: plain code, a small, mid or large model, or the planner. Success is measured in planner time saved, with no delay hidden along the way.

Built by Gursahib (Guru) Suri.

| | |
|---|---|
| **Live demo** | https://productsardarji.github.io/model-switchboard (runs the same SQL in your browser) |
| **Success metrics** | [METRICS.md](METRICS.md): the main metric, targets, how each is measured, decision rules, the 30/60/90-day pilot |
| **What v1 taught and what's next** | [ROADMAP.md](ROADMAP.md) |
| **The routing decision, one page** | [decision/ROUTING_MEMO.md](decision/ROUTING_MEMO.md) |
| **Status** | Working prototype on sample data. The rules reader, the checks, the router, the metrics and the evals are real code. Model answers in the shipped data are simulated (a live mode is included). Anything marked **(proposed)** is a design or an assumption, not a measurement. |

---

## What changed in v2

v1 met every target it set for itself: 81% of emails updated with no person, none wrong, no hidden delays, under its cost target. Measured against what the buyer pays for, planner time, it missed. The planner still spent 1.99 minutes per supplier email against a target of 1.5.

The review queue showed why. 15 of the 21 emails v1 handed to the planner were ones only the supplier could fix: a vague date, "it will be late" with no new date, or a PO that isn't theirs. v1 spent model calls on them (20% of all model spend, sometimes three calls up to the large model), then handed them over with a reason like "not accepted after 3 model calls". The planner then did the slowest job in the queue from scratch.

v2 adds a **supplier-chase lane**: code checks every email against the open PO book before any model reads it. Emails only the supplier can fix go straight to the planner with a drafted question to send back. Planner time drops from 1.99 to **0.74 minutes per email** on the sample, with the same quality and 11% less model spend. The reasoning, and the next three bets, are in [ROADMAP.md](ROADMAP.md). [CHANGELOG.md](CHANGELOG.md) lists what changed in the code.

---

## The problem

A mid-size manufacturer (the invented **Fernhill Pump Co.**) buys castings, motors, seals and electronics from dozens of suppliers. When a supplier ship date moves, an email lands in a shared inbox. A planner finds the PO line, works out the new date ("two weeks later", 03/04/2027 from a supplier that writes the day first, sometimes in Spanish or German), types it into the planning system and checks whether a customer order is now at risk.

- **Who:** Rosa, a materials planner who owns 30 suppliers. Martin, her head of planning, signs the contract.
- **The job:** *when a supplier says a shipment moves, update the date and flag any customer order at risk the same day, without reading every email.*
- **Today:** about 6 minutes an email by hand. At 4,000 supplier emails a month that is close to 400 planner hours.
- **What goes wrong:** a missed delay. The part arrives late, the line waits or the company pays to expedite. That is the one mistake the tool must never make.
- **Why now:** models read these emails well, but not equally. A large model reads almost all of them right; a small one costs a tenth as much and trips on the hard ones. Paying large-model prices for a portal notice is waste; paying small-model prices for a forwarded German thread is risk.

## Vision and strategy

**Vision:** planners stop reading supplier email. Dates update themselves when it is safe, and the planner's queue holds only what needs a person, each item with the next step ready.

- **Position:** an ETA desk for planners, not a chatbot. The output is an updated date and a short at-risk list.
- **Wedge:** supplier delay emails. The data is narrow (PO, line, date, quantity), the checks are strong (the PO book is the truth) and the cost of a miss is easy to explain.
- **What compounds:** each customer's golden set of real emails and planner corrections, which the routing and the swap gate are tuned on.
- **Pricing:** per email (Basic $0.10, Standard $0.06, Volume $0.03, example prices). Routing is what keeps the Volume price above a 75% margin.
- **Not in scope:** writing to suppliers without a planner, reading attachments, changing quantities or cancelling lines.

## Success metrics

The main metric is **planner minutes per supplier email**: the buyer's real result, and one the planner feels. Touchless rate is a driver, not the goal; v1 showed it can look good while the queue fills with the slowest work. Two guardrails keep the main metric honest: **zero hidden delays** and **at most 2% of automatic updates wrong**.

<!-- scorecard:start (made by decision/make_scorecard.py) -->
| Metric | Role | Target (proposed) | v1 | v2 |
|---|---|---|---|---|
| Planner minutes per supplier email | outcome | at most 1.50 min | 1.99 min (missed) | 0.74 min (met) |
| Supplier chases sent with a drafted question | driver | at least 90% | 0% (missed) | 100% (met) |
| Easy-lane emails that step up a model size | driver | at most 50% | 45% (met) | 40% (met) |
| Emails updated right with no person | driver | at least 75% | 81% (met) | 81% (met) |
| Model spend on emails a person handles anyway | driver | at most 15% | 20% (missed) | 10% (met) |
| Hidden delays per 1000 emails | guardrail | at most 0 | 0 (met) | 0 (met) |
| Automatic updates that were wrong | guardrail | at most 2% | 0% (met) | 0% (met) |
| Cost to serve per email | counter | at most $0.0060 | $0.0055 (met) | $0.0049 (met) |
| Time to a routing decision (slowest 5%) | counter | at most 10.0 s | 8.6 s (met) | 8.6 s (met) |

At 4,000 emails a month that is **396 planner hours today, 133 with v1 and 49 with v2**. Sample data, 108 emails.
<!-- scorecard:end -->

Targets are **(proposed)**, set after v1 and before v2. v1 is measured against them after the fact; its own four targets were the touchless, wrong-update, hidden-delay and cost rows, and it met all four. [METRICS.md](METRICS.md) has the baseline for each, how it is measured in a live pilot, whether it is leading or lagging, the decision rule when it moves, the time model behind the planner minutes, and the point at which the conclusion would flip.

## Product bets

The requirements, written as bets. Each one says what has to be true and how we'd know.

| Bet | We believe | Metric and target | On the sample | Status |
|---|---|---|---|---|
| B1 Rules first | Enough suppliers send portal notices that plain code can read | 20% of emails read with no model | 19% (21 of 108) | Just under. Depends on the supplier base; ask the biggest suppliers to use the portal format |
| B2 Lanes | A simple text score sorts emails well enough to size the model | Easy-lane step-ups at most 50% | 40% | Holds |
| B3 Grounding | Checking that every PO, part and date is in the email stops confident mistakes | Zero automatic updates with a fact not in the email | 0; caught 45 bad model answers | Holds |
| B4 Swap gate | New models can be adopted lane by lane, safely | A cheaper model ships to one lane within a month of release, with no rise in corrections | Ships to the easy lane, blocked from medium | Needs live answers |
| B5 Volume price | Routing keeps the Volume price profitable | Gross margin at least 75% at $0.03 | 84% | Holds |
| B6 Supplier-chase lane (v2) | Planner time goes to chasing suppliers, and a drafted question cuts it | Planner minutes at most 1.5 per email | 0.74 | Holds on the sample; the pilot's time study decides |

**Must-haves, unchanged from v1:** never auto-apply a date that fails the checks; send vague dates and instructions aimed at an automated reader to a person before any model; at most 3 model calls per email; log every step with tokens, cost and time; explain every automatic change from the log.

## How it works

```
instructions to an automated reader?  -> planner (no model sees it)
v2: only the supplier can fix it?     -> planner, with a drafted question for the supplier (no model call)
portal notice?                        -> rules (code) -> passes the checks? update : planner
otherwise: difficulty score -> lane   -> easy: small model, medium: mid model, hard: large model
    answer passes checks + grounding + confidence?  -> update the date, no person
    "no exact date"?                                -> planner
    otherwise                                       -> next size up, at most 3 calls, then planner
```

- **The checks** (`agent/reader.py`, real code): the PO is open and belongs to the sender, the date is after the email and within 180 days, the quantity fits, and every PO, part and date in the answer is written in the newest message. Quoted text doesn't count; "two weeks later" counts as the PO date plus 14 days.
- **The difficulty score** adds points for what trips models up: a relative date, several POs, part of a line, a forwarded thread, another language, a date that could be day-first. Score 1 is easy, 2 to 3 medium, 4 and up hard. Both cut-offs and each lane's model are controls in the demo.
- **The supplier-chase lane** (v2, `reader.precheck`): a PO the sender doesn't have open, a vague date, or "it won't ship on the PO date" with no new date. The drafted question is built from templates and the PO book, not by a model, so nothing in the email can steer it. It lists the supplier's own open POs and never names another supplier's order. The planner reads and sends it; the tool never writes to a supplier on its own.
- **The chase lane doesn't depend on routing.** It would cut planner time under any policy. It sits in the switchboard because the router is where an email's path is decided.

## Results

<!-- results:start (made by decision/make_scorecard.py) -->
| Policy | Right, no person | Wrong | Hidden delays | To the planner | Planner min per email | Our cost | Total cost | Gate |
|---|---|---|---|---|---|---|---|---|
| Today: planners read every email | 0 | 0 | 0 | 1000 | 5.94 | $0.00 | $5,441 | n/a |
| Rules + people (no model) | 194 | 0 | 0 | 806 | 4.98 | $0.20 | $4,567 | pass |
| Small model for everything | 407 | 9 | 9 | 583 | 3.50 | $1.32 | $10,621 | fail |
| Mid model for everything | 537 | 0 | 0 | 463 | 2.90 | $3.00 | $2,658 | pass |
| Large model for everything | 815 | 0 | 0 | 185 | 1.94 | $13.08 | $1,794 | pass |
| Cascade: small first then bigger | 787 | 9 | 9 | 204 | 2.03 | $3.35 | $9,275 | fail |
| Switchboard v1: lanes by difficulty | 806 | 0 | 0 | 194 | 1.99 | $5.53 | $1,828 | pass |
| **Switchboard v2: adds the supplier-chase lane** | 806 | 0 | 0 | 194 | 0.74 | $4.93 | $681 | pass |

Per 1,000 emails, default settings. Total cost = our cost to serve + planner time at $55 an hour + $800 for each hidden delay.
<!-- results:end -->

1. **Cheap readers are not cheap.** The small model alone and the small-first cascade each let one real delay through as "on time". At $800 each, that outweighs every model call in the test.
2. **v1 and the large model are a tie for the customer.** Close on quality and on total cost. The switchboard costs us 42% as much to serve, which is what makes the Volume price work.
3. **v2 is what gets the planner's time under the target.** Same updates as v1, no new risk; the queue items that were slowest are now quick.
4. **The sample is small.** One email is 9 per 1,000. Read the method and the direction, not the exact numbers.

## The model swap gate

A newer small model comes out at about 40% less per call. On average it looks better than the old one. The gate tests it per lane, on the emails that lane gets: it ships only if overall accuracy is no more than 5 points worse, no kind of email with 3 or more examples gets more than 5 points worse, and no more wrong answers slip past the checks.

<!-- swap:start (made by decision/make_scorecard.py) -->
| Lane | Today | Accuracy today | New small model | Kind of email that gets most worse | Wrong answers past the checks | Verdict |
|---|---|---|---|---|---|---|
| easy | small | 93% | 100% | none | 0 → 0 | ships to this lane |
| medium | mid | 81% | 45% | relative date (-90 pts) | 0 → 3 | does not ship: less accurate overall |
| hard | large | 89% | 56% | relative date (-67 pts) | 0 → 0 | does not ship: less accurate overall |
<!-- swap:end -->

It is better on plain emails and far worse on relative dates. A swap based on the average would have put it everywhere. In the demo, **Swap it in** on the easy lane cuts cost to serve with no change in quality; putting it in the medium lane lets wrong dates through and total cost jumps.

## Build or buy

| Part | Choice | Why |
|---|---|---|
| The models | Buy (API) | Reading emails is a commodity. The value is in deciding which model reads what. Prices and versions change every few months, which is why the swap gate exists. |
| Router, checks, grounding, pre-check, swap gate | Build | This is the product. The checks need the customer's PO book, and the gate needs their golden set. |
| Email intake and the planning-system write | Integrate (proposed) | A mail connector and the planning system's API. Start read-only with drafts, then turn on automatic updates supplier by supplier. |
| Evals and metrics | Build on DuckDB | One SQL file serves the demo, the evals and the reports, so the numbers can't disagree. |

Options not taken: a general AI assistant on the shared inbox (no checks against the PO book, no way to know when it is wrong); making every supplier use a portal (only the big ones will); waiting for the planning-system vendor to add it (no date, and no control over cost or quality).

## Limits

- **Model answers are simulated.** `data/attempts.csv` model rows come from `agent/llm.py`'s simulator, driven by `data/assumptions.csv`, and each is labelled "simulated". `python3 agent/run_batch.py --live` runs real models through the Anthropic API; it is unit-tested with a fake client but **was not run** for the numbers here.
- **Planner minutes come from a time model, not a stopwatch.** The minutes per task in `data/settings.csv` are **(proposed)**. The pilot's first 30 days replace them with measured ones. METRICS.md shows where the conclusion would flip.
- **The v2 pre-check was written against this sample.** It catches all 15 supplier-side emails and no email with a usable date here. On real mail it will miss some phrasings and catch some good emails. A wrong catch costs planner time, never a wrong date, and the pilot tracks it (the chase metric, and how often planners send the question unedited).
- **Small, invented sample:** 108 emails. Tokens are estimated from text length; latency comes from stated per-tier rates.
- **Not built (proposed):** inbox intake, the planning-system connector, the review-queue UI and its timer, metering, the MCP server ([mcp/DESIGN.md](mcp/DESIGN.md)).
- **Attachments** (PDF acknowledgements, spreadsheets) are not read.
- The demo page was tested offline (jsdom, with Python DuckDB standing in for the browser engine), not in a real browser.

## Run it

The demo is a static site: no build step, no server code, no accounts.

```bash
git clone https://github.com/productsardarji/model-switchboard.git
cd model-switchboard
python3 -m http.server 8000      # open http://localhost:8000
```

The Python parts need Python 3.10+ and DuckDB:

```bash
pip install -r requirements.txt
python3 agent/make_sample_data.py          # rebuild the sample data (same every time)
python3 agent/run_batch.py                 # rebuild features.csv and attempts.csv
python3 sql/lab.py                         # policies, success metrics, lanes, swap gate
python3 sql/lab.py chase_minutes=8         # any what-if: a column of data/settings.csv
python3 decision/make_scorecard.py         # rewrite METRICS.md and the tables in this README
python3 decision/make_memo.py              # rewrite the routing memo
python3 evals/run_evals.py                 # run the evals
python3 -m unittest discover -s tests      # run the unit tests
cd tests/page && npm install jsdom@24 && node test_page.js ../..   # check the demo page offline
```

To try real models on the sample emails (costs money on your own API key):

```bash
pip install anthropic
export ANTHROPIC_API_KEY=...
export SWB_MODEL_SMALL=... SWB_MODEL_MID=... SWB_MODEL_LARGE=...   # model ids per tier
python3 agent/run_batch.py --live          # writes data/runs_live.csv
```

```
README.md, METRICS.md, ROADMAP.md, CHANGELOG.md
index.html                      the demo; runs sql/switchboard.sql in the browser
agent/reader.py                 rules reader, score, guards, v2 pre-check and supplier question, checks, grounding
agent/llm.py                    the model step: live adapter, simulated model, fake model
agent/switchboard.py            the router in Python
agent/run_batch.py              runs every reader on every email -> data/features.csv, data/attempts.csv
agent/make_sample_data.py       makes the invented sample data
sql/switchboard.sql             router, costs, planner time, success metrics, scorecard, swap gate (one file)
sql/lab.py                      runs that SQL in Python with any setting changed
decision/make_scorecard.py      writes METRICS.md and the generated tables in this README
decision/make_memo.py           writes decision/ROUTING_MEMO.md
evals/                          checks.sql (also run by the demo), run_evals.py, RESULTS.md
tests/                          unit tests, and tests/page for the offline page test
data/                           sample data, settings, targets.csv (the success metrics)
mcp/                            MCP server design (proposed)
duckdb/                         DuckDB-WASM, bundled (the engine is split in two files)
```

## How it was built

Built with Claude, from Guru's brief: route supplier delay emails to a cheap, mid or top model by difficulty, show quality from evals, cost per email and margin per price, with a public demo. Claude wrote the code, the SQL, the demo and the first drafts of these documents. The choices that matter, and why:

- **Store every reader's answer to every email,** so any routing policy can be scored without new model calls, live in the browser.
- **Grounding as a code check,** because confident mistakes are what a confidence bar can't catch.
- **Planner time as the main metric,** because the buyer pays for time back, and touchless rate alone hid where the time was going.
- **A per-lane swap gate,** because a new model's average hides the one kind of email it breaks.

*Sample data only. Fernhill Pump Co. and all suppliers, people, parts and emails are invented. Model prices are example rates, not any vendor's price list.*
