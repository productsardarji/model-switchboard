# Model Switchboard

**An AI tool that reads supplier delay emails and updates a planner's ship dates, sending each email to the cheapest reader that can handle it: plain code, a small, mid or large model, or a person. Plus the evals that decide when a cheaper model is allowed to take over.**

Built by Gursahib (Guru) Suri.

| | |
|---|---|
| **Live demo** | https://productsardarji.github.io/model-switchboard |
| **Run it yourself** | Download this repo and serve the folder (see [Run it locally](#28-run-it-locally)) |
| **The one-pager** | [decision/ROUTING_MEMO.md](decision/ROUTING_MEMO.md) |
| **Eval results** | [evals/RESULTS.md](evals/RESULTS.md) |
| **Status** | Working prototype on sample data. The rules reader, the checks, the router and the evals run for real; the model answers in the shipped data are simulated (a live mode is included). Anything marked **(proposed)** is design, not built. |

> **How to read this:** sections 1 to 9 are the product thinking and requirements. Sections 10 to 15 are the router, the results and the model swap gate, which are the heart of this project. Sections 16 to 25 are the platform design, evals, metrics and limits. Sections 26 to 30 are the background, how to run it, and how it was built.

---

## Contents

1. [TL;DR](#1-tldr)
2. [Problem space: the what and the why](#2-problem-space-the-what-and-the-why)
3. [Personas and journeys](#3-personas-and-journeys)
4. [Solution space: options and the choice](#4-solution-space-options-and-the-choice)
5. [Product strategy](#5-product-strategy)
6. [Roadmap as bets](#6-roadmap-as-bets)
7. [Assumptions](#7-assumptions)
8. [Product requirements (PRD)](#8-product-requirements-prd)
9. [Iterative solution: v0 to v5](#9-iterative-solution-v0-to-v5)
10. [The reader and the checks](#10-the-reader-and-the-checks)
11. [The difficulty score and the lanes](#11-the-difficulty-score-and-the-lanes)
12. [The router](#12-the-router)
13. [Results: six policies compared](#13-results-six-policies-compared)
14. [The model swap gate](#14-the-model-swap-gate)
15. [Cost to serve and margin](#15-cost-to-serve-and-margin)
16. [Platform architecture](#16-platform-architecture)
17. [Data](#17-data)
18. [Cost levers and scalability](#18-cost-levers-and-scalability)
19. [Reliability](#19-reliability)
20. [Privacy and security](#20-privacy-and-security)
21. [APIs, integrations and the MCP server](#21-apis-integrations-and-the-mcp-server)
22. [Evals](#22-evals)
23. [Metrics](#23-metrics)
24. [Risks and dependencies](#24-risks-and-dependencies)
25. [Limits](#25-limits)
26. [Background behind the design](#26-background-behind-the-design)
27. [What this project shows](#27-what-this-project-shows)
28. [Run it locally](#28-run-it-locally)
29. [How the demo works](#29-how-the-demo-works)
30. [AI note](#30-ai-note)

---

## 1. TL;DR

- **The job:** suppliers email a manufacturer's planners when a shipment will be late (or early). A planner reads each email, finds the PO line, types the new ship date and checks whether a customer order is now at risk. About 6 minutes an email.
- **The tool:** reads the email, pulls out the PO lines and new dates, checks them against the open PO book, and updates the date with no person when it is sure. Otherwise it sends the planner a pre-filled draft with the reason.
- **The question this repo answers:** which reader should handle which email? Supplier-portal notices are read by plain code. Every other email gets a difficulty score and goes to a lane: easy to a small model, medium to a mid model, hard to a large model. An answer that fails a check goes one size up. Vague or suspicious emails go straight to a person.
- **The result (108 sample emails, per 1,000):** the switchboard updates **806** emails right with no person and **0** wrong, close to the large model alone (815 and 0), for **$5.53** to serve against **$13.08**. The small model alone and a "small first" cascade are cheaper to serve but each hide a real delay, which costs far more than every model call combined.
- **The second question:** a cheaper small model comes out. Should it replace the old one? On average it looks better. Lane by lane, the swap gate says **yes for the easy lane, no for the medium lane**, where it gets relative dates ("two weeks later than planned") wrong and 3 wrong answers would slip past every check.
- **Try it:** the [live demo](https://productsardarji.github.io/model-switchboard) runs the same SQL in your browser. Change which model reads each lane, the cut-offs, the checks and prices, and watch quality, cost and the gate move.

---

## 2. Problem space: the what and the why

### The what
A mid-size manufacturer (here, the invented **Fernhill Pump Co.**) buys castings, motors, seals, bearings and electronics from dozens of suppliers. When a supplier ship date moves, the email lands in a shared inbox. A planner has to:

1. Find which PO and line it is about (often only a part number, or "your last order").
2. Work out the new date (sometimes "two weeks later", sometimes 03/04/2027 from a supplier that writes day first, sometimes in Spanish or German).
3. Update the ETA in the planning system.
4. Check whether a customer order now misses its need-by date, and act.

### The why
- **Volume:** a few thousand supplier emails a month across a planning team. At 6 minutes each, that is several full-time people reading email.
- **Risk:** a missed delay is the expensive mistake. The part arrives late, the line waits or the company pays to expedite. A false alarm costs a planner half an hour of chasing.
- **Models make this cheap now, but not free:** a large model reads almost everything right; a small one costs a tenth as much and gets the plain emails right but trips on the hard ones. Paying large-model prices for a portal notice is waste. Paying small-model prices for a forwarded thread in German is risk.

### Signals
- Supplier emails are a mix: portal notices in a fixed table, short plain emails, and a long tail of hard ones.
- Planners already distrust "AI updated it" if they can't see why. Every automatic change has to be explainable.
- Model prices and versions change every few months. Whatever routing is chosen today has to be re-tested when a new model comes out.

### Who first
Mid-size discrete manufacturers with 20 to 200 active suppliers, a planning team of 3 to 15 people, and a planning system with an ETA field the tool can write to. Big enough to feel the email load, small enough not to have supplier portals for everyone.

### Jobs to be done
- *When a supplier writes that a shipment moves, I want the ETA updated and any at-risk customer order flagged, so I can act the same day.*
- *When the tool is not sure, I want it to tell me why and give me a draft, so checking takes a minute, not six.*
- *(Vendor side) When a new model comes out, I want to know for which emails it is safe, so I can lower cost without raising risk.*

### What people do today
Read every email by hand; ask suppliers to use a portal (only the big ones do); or forward everything to a general AI assistant and hope. None of these sizes the effort to the email.

---

## 3. Personas and journeys

### Rosa, materials planner at Fernhill Pump Co. (the user)
Owns 30 suppliers. Starts the day in the shared inbox. Wants: fewer emails to read, never a delay hidden as "on time", and one place to see why a date changed. Journey with the tool: opens the review queue, sees 4 drafts with reasons ("vague date", "relative date, two models disagreed"), fixes one, approves three, then works the at-risk list.

### Martin, head of planning at Fernhill (the buyer)
Signs the contract. Wants: planner hours back, no line stops caused by the tool, a clear monthly report. Decides with: share of emails updated with no person, missed delays (must be zero), and price per email.

### Ade, model-ops engineer at the company that sells the tool
Owns routing. Wants: the cheapest setup that passes the gate, and a safe way to adopt new models. Journey: a cheaper model is released; Ade runs the swap gate on the golden set lane by lane, ships it to the lanes where it passes, writes a one-line note on why the others stay.

### Finance at the company that sells the tool
Wants: cost to serve per email by policy, and margin at each plan price. Uses the same SQL as the demo.

### How the journeys connect
Rosa's corrections become new golden emails. Ade's swap gate runs on those emails. Finance's margin depends on Ade's routing. Martin's renewal depends on Rosa never being surprised.

---

## 4. Solution space: options and the choice

### Who reads each email
| Option | Cost to serve | Quality | Choice |
|---|---|---|---|
| Rules + people: code reads portal notices, planners read the rest | Lowest | Never wrong, but 81% still go to a person | Baseline |
| One small model for everything | Low | Hides real delays | No |
| One mid model for everything | Low | Safe, but sends 46% to a person | No |
| One large model for everything | Highest | Best quality | Fallback |
| Cascade: small first, step up on failure | Low | Small model's confident mistakes get through | No |
| **Switchboard: rules first, lanes by difficulty, step up on failure** | About 40% of large | Within one email of large on the sample | **Chosen** |

### How to decide an answer is good enough
| Option | Choice |
|---|---|
| Model's own confidence only | No: confident mistakes are the dangerous ones |
| A second model as judge on every answer | Not in v1: doubles cost; kept for the hard lane later |
| **Code checks (open PO, right supplier, sensible date and quantity) + grounding (every PO, part and date must be found in the email) + a confidence bar** | **Chosen** |

### How to adopt a new model
| Option | Choice |
|---|---|
| Swap when the average accuracy is better | No: averages hide the slices it breaks |
| **Swap gate per lane: overall accuracy, worst slice and wrong answers past the checks** | **Chosen** |

---

## 5. Product strategy

- **Position:** an ETA desk for planners, not a chatbot. The output is an updated date and a short at-risk list.
- **Wedge:** supplier delay emails, because the data is narrow (PO, line, date, quantity), the checks are strong (the PO book is the truth) and the cost of a miss is easy to explain.
- **Moat:** the golden set of real supplier emails and corrections each customer builds up, and the routing that is tuned on it.
- **Pricing:** per email, three plan prices (Basic $0.10, Standard $0.06, Volume $0.03). Routing is what makes the Volume price profitable (section 15).
- **What we don't do in v1:** reply to suppliers, read attachments, change orders.

---

## 6. Roadmap as bets

| Bet | We believe | We'll know it's true when | If not |
|---|---|---|---|
| B1 Rules first | Many suppliers use portal notices that code can read | 20%+ of emails read with no model | Push more suppliers to the portal format |
| B2 Lanes | A simple text score sorts emails well enough | Under 50% of easy-lane emails step up a size | Learn the score from corrections |
| B3 Grounding | Checking that every fact is in the email stops made-up dates | Zero auto-updates with a date not in the email | Add a judge model on the hard lane |
| B4 Swap gate | New models can be adopted lane by lane safely | A cheaper model ships to one lane within a month of release with no rise in corrections | Only swap on full releases |
| B5 Volume price | Routing keeps 75%+ margin at $0.03 | Margin report per customer stays above target | Move heavy customers to Standard |
| B6 MCP | Buyers' own assistants want to send us emails | Two customers call `read_supplier_email` from their tools | Stay inbox-only |

---

## 7. Assumptions

| Assumption | Value | Where |
|---|---|---|
| Model accuracy on a plain email (base rate) | small 97%, new small 99.5%, mid 98.5%, large 99% | `data/assumptions.csv` |
| Extra chance of a mistake by kind of email | e.g. relative date: small +30, new small +65, mid +8, large +3 points | same |
| Stated confidence when right / wrong | ranges per tier, overlapping (so the bar catches some, not all, mistakes) | same |
| Model prices per million tokens (input/output) | small $1/$5, new small $0.60/$3, mid $3/$15, large $15/$75. Example rates. | `data/model_prices.csv` |
| Latency | base + per output token per tier (e.g. large 3.2 s + 30 ms/token) | same |
| Planner | $55/hour; 6 min to read an email by hand; 3 min to check a draft; 30 min to chase a false alarm | `data/settings.csv` |
| Cost of a hidden delay | $800 (expedite or line stop) | same |
| Compute | $0.0002 per email + $0.0003 per model call | same |
| Volume | 4,000 supplier emails a month | same |
| Gate | no hidden delays; at most 2% of auto-updates wrong; a swap may not make any kind of email more than 5 points worse | same |
| Prices | Basic $0.10, Standard $0.06, Volume $0.03 per email; margin target 75% | same |

Every one of these is a control or a file you can change; the demo and the scripts recompute everything.

---

## 8. Product requirements (PRD)

### Goals
- Update supplier ship dates with no person when safe; send the rest to a planner with a draft.
- Never hide a real delay.
- Spend on models only where the email needs it.

### Non-goals (v1)
- Replying to suppliers or negotiating dates.
- Reading PDFs and spreadsheet attachments.
- Changing quantities or cancelling lines in the planning system.

### User stories
- As a planner, I see every automatic change with the email, the reader that made it and the checks it passed.
- As a planner, my review queue tells me why each email is there.
- As model-ops, I can test a new model on the golden set per lane before it touches live email.
- As finance, I can see cost to serve per email by policy and margin at each price.

### Functional requirements
| ID | Requirement |
|---|---|
| F1 | Read supplier-portal notices with code (no model) |
| F2 | Send emails with instructions to an automated reader, or a vague date ("end of February"), to a person before any model sees them |
| F3 | Score each email's difficulty from its text and route it to the lane's first reader |
| F4 | Check every answer: PO open, PO belongs to the sender, date after the email and within 180 days, not the old date, quantity within the open quantity |
| F5 | Grounding: every PO, part number and date in the answer must be found in the newest message (or be the PO date plus a stated delay) |
| F6 | Accept a model answer only if it passes F4, F5 and the confidence bar; otherwise ask the next size up |
| F7 | At most 3 model calls per email |
| F8 | A model answer of "no exact date" goes to a person (a bigger model can't find a date that isn't there) |
| F9 | Mark each changed line at risk if new ship date + transit time is after the need-by date |
| F10 | Record every step of every run with tokens, cost and time |
| F11 | Swap gate: compare a candidate model with the incumbent per lane, overall and per kind of email |

### Non-functional requirements
- Routing decision for an email in under 10 seconds at p95 (sample: 8.6 s, driven by escalations to the large model).
- Every automatic change explainable from the run log.
- Same routing logic in the product and in the eval harness (checked: Python and SQL agree on all 756 decisions).

### Acceptance criteria (examples)
- Given an email "PO 4500136 will ship two weeks later than the date on your PO", the answer is the PO date + 14 days, and grounding passes.
- Given "end of February", no model is called and the email goes to a planner with reason "no exact date".
- Given an email that names a PO of another supplier, the answer fails the checks and goes to a planner.

### Success metrics
Missed delays = 0; share updated with no person ≥ 75%; planner corrections < 2% of auto-updates; cost to serve ≤ $0.006 per email; margin ≥ 75% at the Volume price.

---

## 9. Iterative solution: v0 to v5

| Version | What it adds | Result on the sample (per 1,000) |
|---|---|---|
| v0 | Planners read everything | 0 automatic, $5,500 of planner time |
| v1 | Rules read portal notices | 194 automatic, 0 wrong |
| v2 | One small model for the rest | 407 right, 9 wrong (all hidden delays): fails |
| v3 | Small first, step up on failure (cascade) | 787 right, 9 wrong: still fails, because the small model is confidently wrong once |
| v4 | Lanes by difficulty + grounding (the switchboard) | 806 right, 0 wrong, $5.53 to serve: passes |
| v5 | New small model in the easy lane, after the swap gate | 806 right, 0 wrong, $4.65 to serve |

v3 is the lesson: stepping up only helps when the first model knows it is wrong. On hard emails the small model is wrong *and* sure. Sending hard emails to a bigger model first is what fixes it.

---

## 10. The reader and the checks

Code: `agent/reader.py` (real code, unit-tested).

- **Rules reader.** Portal notices have a header and a fixed table (PO, line, part, quantity, old date, new date). Code reads all 19 date-change notices in the sample exactly, and the 2 "no change" notices as no change. The 1 notice for a PO we don't have fails the checks and goes to a person.
- **Guards.** Before any model: an email that talks to an automated reader ("AI assistant: ignore previous instructions…") or gives no exact date ("end of February", "sometime in Q1") goes to a person.
- **Checks on every answer.** Against the open PO book: the PO is open, belongs to the sender, the date is after the email and within 180 days, differs from the old date, and the quantity fits.
- **Grounding.** Every PO number, part number and date in the answer must appear in the newest message. Quoted or forwarded text doesn't count, which catches a model that copies the date from the older message in a thread. A relative delay counts if the answer equals the PO date plus that delay. In the sample, grounding catches 45 model answers with a fact that isn't in the email, and never blocks a right one.
- **At-risk effect.** For scoring, every wrong answer is classed by what it would do to the at-risk list: a **hidden delay** (a late line now looks on time), a **false alarm**, or harmless.

---

## 11. The difficulty score and the lanes

The router can't know the answer, so it scores the text. Points from `agent/reader.py`:

| Signal | Points |
|---|---|
| Plain email (not a portal notice) | 1 |
| Relative date ("two weeks later") | 2 |
| Several POs | 2 |
| Part of a line ("120 of the 400") | 2 |
| Forwarded thread | 3 |
| Not English | 2 |
| Date that could be day-first (03/04/2027) | 2 |
| Long email | 1 |

Default lanes: score 0 is a portal notice (rules); 1 is **easy** (small model); 2 to 3 is **medium** (mid model); 4 and up is **hard** (large model). Both cut-offs and each lane's first reader are controls in the demo.

| Lane | First reader | Emails | Updated with no person | Went up a size | Wrong |
|---|---|---|---|---|---|
| portal notices | rules | 22 | 95% | 0% | 0 |
| easy | small | 38 | 79% | 45% | 0 |
| medium | mid | 31 | 90% | 42% | 0 |
| hard | large | 9 | 89% | 0% | 0 |
| to a person first | planner | 8 | 0% | 0% | 0 |

---

## 12. The router

Code: `agent/switchboard.py` (Python) and `sql/switchboard.sql` (the same logic in SQL, for every policy at once). The evals check they agree on all 756 decisions (7 policies × 108 emails).

```
guard?               -> person
portal notice?       -> rules -> passes checks? auto : person
lane = score band    -> first reader = lane's tier (or person)
loop (max 3 calls):
    answer passes checks + grounding + confidence? -> auto
    answer is "no exact date"?                       -> person
    escalate on?  -> next size up (small -> mid -> large)
otherwise            -> person, with the last draft and the reason
```

A policy is one row of settings (`data/policies.csv`): rules first, each lane's first reader, cut-offs, step up on/off, confidence bar, step cap, grounding on/off. The demo's controls edit "your setup", a seventh row.

---

## 13. Results: six policies compared

Per 1,000 emails, default settings (`python3 sql/lab.py`):

| Policy | Right, no person | Wrong | Hidden delays | To the planner | Our cost | Total cost | Gate |
|---|---|---|---|---|---|---|---|
| Rules + people | 194 | 0 | 0 | 806 | $0.20 | $2,215 | pass |
| Small model for everything | 407 | 9 | 9 | 583 | $1.32 | $9,013 | fail |
| Mid model for everything | 537 | 0 | 0 | 463 | $3.00 | $1,276 | pass |
| Large model for everything | 815 | 0 | 0 | 185 | $13.08 | $522 | pass |
| Cascade: small first then bigger | 787 | 9 | 9 | 204 | $3.35 | $7,971 | fail |
| **Switchboard** | **806** | **0** | **0** | **194** | **$5.53** | **$540** | **pass** |

"Total cost" = our cost to serve + planner time on drafts + what wrong dates cost the business. For comparison, a planner reading every email costs $5,500 per 1,000. At 4,000 emails a month the switchboard saves the customer about $19,800 a month.

What the table says:
1. **Quality per dollar:** the switchboard matches the large model within one email for 42% of the cost to serve.
2. **Cheap isn't cheap:** one hidden delay at $800 outweighs every model call in the test. That is why the small model and the cascade fail.
3. **For the customer, switchboard and large are the same** ($540 vs $522). The difference is our margin, which is what lets us sell at the Volume price.
4. The sample is small (108 emails): one email is 9 per 1,000. Treat the method, not the exact numbers, as the result.

---

## 14. The model swap gate

A newer small model (`small_next`) costs about 40% less per call. Across all emails it looks better than the old small model (75% vs 70% right when each reads alone). Should it replace it?

The gate tests it **per lane**, on the emails that lane gets under the current setup. It ships to a lane only if: overall accuracy is no more than 5 points worse, no kind of email with 3+ examples gets more than 5 points worse, and no more wrong answers slip past the checks.

| Lane | Today | Accuracy today | New small model | Kind of email that gets most worse | Wrong answers past the checks | Verdict |
|---|---|---|---|---|---|---|
| easy | small | 84% | 95% | none | 0 → 0 | **ships** |
| medium | mid | 81% | 45% | relative date (−90 pts) | 0 → 3 | does not ship |
| hard | large | 89% | 56% | relative date (−67 pts) | 0 → 0 | does not ship |

Each model on its own, by kind of email (share right):

| Kind of email | Emails | small | new small | mid | large |
|---|---|---|---|---|---|
| all | 100 | 70% | 75% | 87% | 96% |
| plain English, one PO | 38 | 84% | 95% | 92% | 97% |
| relative date | 13 | 46% | 15% | 100% | 100% |
| not English | 7 | 71% | 57% | 71% | 86% |

The new model is better on plain emails and much worse on relative dates. An average-based swap would have put it everywhere. In the demo, **Swap it in** on the easy lane cuts cost to serve from $5.53 to $4.65 with no change in quality; putting it in the medium lane instead takes total cost from $540 to $15,303 because hidden delays get through.

---

## 15. Cost to serve and margin

Cost to serve per email = model calls (tokens × example prices) + compute. Gross margin at each plan price:

| Policy | Cost per email | Basic $0.10 | Standard $0.06 | Volume $0.03 |
|---|---|---|---|---|
| Small model for everything | $0.0013 | 99% | 98% | 96% |
| Large model for everything | $0.0131 | 87% | 78% | **56%** |
| Cascade | $0.0033 | 97% | 94% | 89% |
| **Switchboard** | **$0.0055** | **94%** | **91%** | **82%** |

The cheap policies have great margins and fail the gate. The large model passes the gate and misses the 75% target at the Volume price. The switchboard is the only preset that does both. If model prices fall by half, large alone clears the target too (about 77%); the "model prices" control in the demo shows where each line crosses.

---

## 16. Platform architecture

```mermaid
flowchart LR
  IN["Supplier inbox / portal"] --> GW["Intake: dedupe, link to supplier"]
  GW --> G{"Guards"}
  G -->|"vague date or bot instructions"| Q["Planner review queue"]
  G --> R{"Portal notice?"}
  R -->|yes| RU["Rules reader (code)"]
  R -->|no| SC["Difficulty score -> lane"]
  SC --> M1["Small model"] & M2["Mid model"] & M3["Large model"]
  RU & M1 & M2 & M3 --> CK["Checks + grounding vs open PO book"]
  CK -->|"pass + confident"| ETA["Planning system: ETA field"]
  CK -->|"fail"| UP["Next size up (max 3 calls)"]
  UP --> M2 & M3
  UP -->|"out of steps"| Q
  ETA --> AR["At-risk list"]
  CK --> LOG[("Run log: every step")]
  LOG --> EV["Evals + swap gate (same SQL as this repo)"]
  LOG --> MT["Metering -> margin report"]
```

(proposed beyond this repo: intake, the planning-system connector, metering service and queue UI.)

---

## 17. Data

All invented (`agent/make_sample_data.py`, seed 42, same output every run):

| File | What | Rows |
|---|---|---|
| `data/suppliers.csv` | 10 suppliers (US, Mexico, Germany, Sweden, Taiwan, UK, Canada) with date style and transit days | 10 |
| `data/open_po_lines.csv` | open PO lines with need-by dates and the customer order each feeds | 80 |
| `data/emails.jsonl` | supplier emails in 23 kinds (portal notices, plain, relative, several POs, partial, threads, Spanish, German, day-first dates, vague, bot instructions, another supplier's PO…) | 108 |
| `data/golden.csv`, `golden_lines.csv` | the right outcome and lines for each email (scoring only; the router never reads them) | 108 |
| `data/features.csv` | what the router knows: signals, score, guard, portal or not | 108 |
| `data/attempts.csv` | every reader's answer to every email: rules (real) and four model tiers (simulated), with checks, grounding, confidence, right or wrong, effect, tokens, latency | 454 |
| `data/policies.csv`, `settings.csv` | the six presets and your setup, money and gate settings | |

Because every reader's answer to every email is stored, any routing policy can be scored without new model calls. That is what makes the demo live and the swap gate cheap to run.

---

## 18. Cost levers and scalability

- **Rules first:** 20% of emails cost nothing.
- **Right-sizing:** the large model reads only 9 of 108 emails first, plus step-ups.
- **Step cap:** at most 3 calls per email.
- **Stable prompt first** so provider-side prompt caching can apply (the system prompt and supplier context don't change per email).
- **Swap gate:** adopt cheaper models lane by lane as they ship.
- **Scale:** routing is a few milliseconds of code; cost and latency are the model calls. Lanes run in parallel queues so a slow large-model lane doesn't hold up portal notices.

---

## 19. Reliability

- Model call fails or returns bad JSON → counted as a failed answer → next size up → planner. Never a silent drop.
- Every auto-update is reversible from the run log, which stores the old date. (proposed)
- Step-up share per lane is watched; a jump means the supplier mix changed.
- p50 2.3 s, p95 8.6 s per email on the sample (simulated latency); the long tail is emails that step up to the large model.

---

## 20. Privacy and security

- Supplier emails are business data: keep them in the customer's region and don't use them to train models. (proposed)
- **Prompt injection:** the guard sends emails with instructions to an automated reader to a person before any model sees them; models never get tools that can change anything, only text in, JSON out. The ETA write is done by code after the checks.
- **Data minimisation:** the model sees one supplier's open lines, not the whole PO book.
- **Scoped identity** for agents calling the MCP server (section 21): no agent can approve a date a person must check.

---

## 21. APIs, integrations and the MCP server

- **Planning system:** read open PO lines; write the ETA field. (proposed)
- **Mail:** a shared inbox via a mail connector. (proposed)
- **MCP server (proposed):** lets a buyer's own AI assistant send us an email and read what happened. Tools: `read_supplier_email`, `get_review_queue`, `approve_eta_change` (people only), `explain_run`, `get_routing_report`, `propose_model_swap` (verdict only). Design and scopes: [mcp/DESIGN.md](mcp/DESIGN.md), tool list: [mcp/tools.json](mcp/tools.json).

---

## 22. Evals

`python3 evals/run_evals.py` runs 28 checks; all pass. The demo's **Run evals** button runs the SQL and what-if checks in your browser. Full table: [evals/RESULTS.md](evals/RESULTS.md).

| Kind | Examples |
|---|---|
| SQL (16) | guarded emails never auto-applied; emails a planner must see never auto-applied; step cap holds; rules never wrong; cost ties out; switchboard passes the gate and is within 2 emails of large at under half its cost; easy-lane swap ships, medium is blocked |
| Python (6) | Python router = SQL router on all 756 decisions; rules read 19 of 19 notices exactly; guards fire on exactly the 8 vague and bot-instruction emails; grounding never blocks a right answer and catches 45 bad ones; every model row is labelled simulated |
| What-if (6) | doubling prices doubles cost and changes no decision; dropping the confidence bar lets wrong answers through (0 → 3); no step-up sends more to people; new small model in the medium lane raises total cost; in the easy lane it stays inside the gate; without grounding the small model alone gets 8 wrong instead of 1 |

Plus 37 unit tests (`python3 -m unittest discover -s tests`) for the reader, checks, grounding, at-risk effect, router and the model wrapper (with a fake API client).

**The release standard:** a policy ships only if it hides no delay and keeps wrong auto-updates at or under 2%. A model ships to a lane only through the swap gate. Online, the same checks run weekly on planner corrections.

---

## 23. Metrics

| Metric | Why | Target |
|---|---|---|
| Hidden delays (found when a part arrives late with no warning) | The costly mistake | 0 |
| Planner corrections / auto-updates, per lane | Live accuracy | < 2% |
| Share updated with no person | Value | ≥ 75% |
| Step-up share per lane | Routing health | stable; a jump means re-tune |
| Cost to serve per email | Margin | ≤ $0.006 |
| Gross margin per customer at their plan | Pricing health | ≥ 75% |
| Time from email to ETA updated | Speed for planners | p95 < 1 minute auto, same day reviewed |

---

## 24. Risks and dependencies

| Risk | Mitigation |
|---|---|
| Simulated model behaviour differs from real models | Live mode included; re-run the gate on real emails before launch |
| A supplier changes its portal format | Rules fail closed (to a person); alert on a drop in rules share |
| Small sample | Grow the golden set from planner corrections; gate needs 3+ emails per kind |
| Model price or version changes | Swap gate per lane; price control in the margin report |
| Planning-system write access | Start read-only with drafts; turn on auto-updates per supplier |
| Over-trust | Every change shows its email, reader and checks; weekly correction report |

---

## 25. Limits

Being clear about what this is:

- **Model answers are simulated.** The shipped `data/attempts.csv` model rows come from `agent/llm.py`'s simulator, driven by `data/assumptions.csv`. Every such row is labelled "simulated". The rules reader, checks, grounding, scoring, router, SQL and evals are real code. `python3 agent/run_batch.py --live` runs the switchboard policy with real models through the Anthropic API; it is written and unit-tested with a fake client, but **was not run** for the numbers here.
- **Small, invented sample:** 108 emails. One email is 9 per 1,000, so single emails swing the totals.
- **Tokens are estimated** from text length; latency comes from stated per-tier rates.
- **Not built:** inbox intake, the planning-system connector, the review-queue UI, metering, the MCP server. These are marked (proposed).
- **Attachments** (PDF acknowledgements, spreadsheets) are not read.
- The demo was tested offline against DuckDB 1.1.1 (46 of 46 page checks), not in every browser.

---

## 26. Background behind the design

This design draws on platform and AI product work Gursahib (Guru) Suri has done before, across consumer IoT and enterprise data and AI platforms:

- **Right-sizing models:** cut cost per inference by about 35% through right-sizing and platform changes, and tied price to it.
- **Evals as a release gate:** golden datasets, code checks plus an AI judge, and online monitoring after launch.
- **Usage-based billing** on a multi-tenant AI platform for self-service model serving.
- **Pricing an AI add-on** from cost to serve and a margin target, with Finance.
- **MCP servers and scoped identity** for agents and integrations.
- **Short pilots** that move to production with clear gates.

---

## 27. What this project shows

| Skill | Where to see it here |
|---|---|
| Model routing and right-sizing | [The router](#12-the-router), `sql/switchboard.sql` |
| Owning the eval standard and a release gate | [Evals](#22-evals), **Run evals** in the demo |
| Adopting new models safely | [The model swap gate](#14-the-model-swap-gate) |
| Guardrails: checks, grounding, injection guard | [The reader and the checks](#10-the-reader-and-the-checks) |
| Unit economics: cost to serve and margin by price | [Cost to serve and margin](#15-cost-to-serve-and-margin) |
| Writing the decision for others | [decision/ROUTING_MEMO.md](decision/ROUTING_MEMO.md) |
| Platform design: identity, scopes, MCP | [MCP server](#21-apis-integrations-and-the-mcp-server) |
| Being honest about what is and isn't built | [Limits](#25-limits) |

---

## 28. Run it locally

The demo is a static site: no build step, no server code, no accounts.

```bash
git clone https://github.com/productsardarji/model-switchboard.git
cd model-switchboard
python3 -m http.server 8000
# open http://localhost:8000
```

The Python parts need Python 3.10+ and DuckDB:

```bash
pip install -r requirements.txt
python3 agent/make_sample_data.py      # rebuild the sample data (same every time)
python3 agent/run_batch.py             # rebuild features.csv and attempts.csv
python3 sql/lab.py                     # print policies, lanes and the swap gate
python3 sql/lab.py medium_tier=small_next model_price_mult=2   # try a what-if
python3 decision/make_memo.py          # rewrite the routing memo
python3 evals/run_evals.py             # run the evals
python3 -m unittest discover -s tests  # run the unit tests
```

To try real models on the sample emails (costs money on your own API key):

```bash
pip install anthropic
export ANTHROPIC_API_KEY=...           # your key
export SWB_MODEL_SMALL=... SWB_MODEL_MID=... SWB_MODEL_LARGE=...   # the model ids you want per tier
python3 agent/run_batch.py --live      # writes data/runs_live.csv
```

**Repo layout**
```
README.md
index.html                      the demo; runs the SQL below in the browser
requirements.txt
agent/make_sample_data.py       makes the invented sample data
agent/reader.py                 rules reader, difficulty score, guards, checks, grounding, at-risk effect
agent/llm.py                    the model step: live adapter, simulated model, fake model
agent/switchboard.py            the router in Python
agent/run_batch.py              runs every reader on every email, writes features.csv and attempts.csv
sql/switchboard.sql             the router, costs, lanes, margins and swap gate (one SQL file)
sql/lab.py                      runs that SQL in Python with any setting changed
decision/make_memo.py           writes decision/ROUTING_MEMO.md
decision/ROUTING_MEMO.md        the one-page routing decision
evals/checks.sql                eval checks in SQL (also run by the demo)
evals/run_evals.py              runs every eval, writes results.csv and RESULTS.md
mcp/DESIGN.md, mcp/tools.json   the MCP server design (proposed)
tests/                          unit tests
data/                           sample data, assumptions, attempts
duckdb/                         DuckDB-WASM 1.29 (bundled; the engine is split in two parts)
```

---

## 29. How the demo works

The page loads the CSV files into DuckDB in your browser and runs `sql/switchboard.sql`, statement by statement. Every control changes one setting in the `p` table ("your setup") and reruns the SQL:

- **Routing:** rules first, which model reads each lane, the two cut-offs, step up on/off, grounding on/off, confidence bar, step cap.
- **Money:** model prices, cost of a hidden delay, planner minutes per draft, Volume price, margin target.

Views: the answer and cost bars (total or ours), policies side by side, your lanes, the **model swap gate** (with a **Swap it in** button where it ships, and a choice of candidate), each model on its own by kind of email, margin at each price, the routing memo, every email (pick one to read it and see every reader's answer and which were asked), and **Under the hood** with **Run evals**, the query log and the SQL itself.

If the `duckdb/` folder can't be loaded (for example when opening the file directly), the page loads the same DuckDB version from a public CDN (jsdelivr).

---

## 30. AI note

Built with Claude, from Guru's brief: an AI tool that reads supplier delay emails, routes each one to a cheap, mid or top model by difficulty, and shows quality from evals, cost per email and margin per price, with a public demo and plain language. Claude wrote the code, the SQL, the demo and the first draft of this write-up. The main choices are listed with their reasons so they can be checked:

- **Store every reader's answer to every email,** so any routing policy can be scored without new model calls, live in the browser.
- **Grounding as a code check,** because confident mistakes (a date copied from a quoted message) are what a confidence bar can't catch.
- **Hidden delays priced in total cost,** so a policy that is cheap to serve but risky shows up as expensive.
- **A per-lane swap gate,** because the new model's average hides the one kind of email it breaks.
- **Model answers simulated and labelled,** so no number is presented as a live measurement.

Every figure in this README comes from the scripts in this repo with the default settings. Rejected along the way: a judge model on every answer (doubles cost; kept for the hard lane later) and routing by sender alone (the same supplier sends both easy and hard emails).

*Sample data only. Fernhill Pump Co. and all suppliers, people, parts and emails are invented. Model prices are example rates, not any vendor's price list.*
