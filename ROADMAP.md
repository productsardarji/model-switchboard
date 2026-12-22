# Roadmap: what v1 taught, what v2 changed, what comes next

All numbers are from the sample data (108 invented emails, simulated model answers) and the scripts in this repo. Planner minutes use the time model in [METRICS.md](METRICS.md), which is **(proposed)** until a pilot measures it.

## What v1 taught

v1's requirements set four targets: at least 75% of emails updated with no person, at most 2% of those wrong, zero hidden delays, at most $0.006 per email to serve. It met all four (81%, 0%, 0, $0.0055).

Then we asked the question the buyer asks: how much planner time does it give back? Measured that way, v1 left **1.99 planner minutes per email** against a target of 1.5. Touchless rate had been standing in for the outcome, and it hid where the time went.

The review queue showed it:

| What v1 sent to the planner | Emails | Model calls spent first | Planner minutes |
|---|---|---|---|
| Needs the supplier to answer: vague date, "it will be late" with no date, a PO that isn't theirs | 15 | 16 (3 of them to the large model) | 180 |
| A real date that no model read right (the tool was right to stop) | 4 | 6 | 20 |
| Instructions aimed at an automated reader | 2 | 0 | 6 |

Three things stood out:

1. **The queue was already the right queue.** Every item needed a person; none was a good answer thrown away. Raising touchless rate further wasn't the lever.
2. **Most of the planner's time was one kind of item.** 180 of 206 queue minutes went to supplier chases, the slowest job: work out what is wrong, look up the supplier's open POs, write to them.
3. **The tool knew less than it could have.** A PO that isn't the sender's, or "won't ship on the PO date" with no new date, can be spotted by code before any model is asked. v1 asked one to three models anyway, then handed the email over with "not accepted after 3 model calls".

## Options for v2

| Option | What it would move | Why it was or wasn't picked |
|---|---|---|
| Swap the cheaper small model into the easy lane (the gate already says it ships) | Cost to serve, about 16% | Real, but planner time stays at 1.99. Kept as the next bet. |
| Tune each lane's confidence bar to cut step-ups | Cost and latency | The shipped confidences are simulated, so tuning them now would fit noise. Needs live answers first. |
| **Supplier-chase lane: catch supplier-side emails in code, draft the question** | **Planner time, the main metric**, plus wasted model spend | **Picked.** It goes after the largest share of the remaining planner time, and it can only fail safe. |

## v2: the supplier-chase lane (built)

**The bet.** If code catches emails only the supplier can fix before any model reads them, and hands the planner a ready question for the supplier, planner minutes per email fall below 1.5 with no change in quality.

**What was built.**

- `agent/reader.py` `precheck()`: three checks against the open PO book and the email text. Every PO in the newest message must be an open PO of the sender; a vague date ("end of February") is caught as before; and "won't ship on the PO date" with no new date and no stated delay is caught.
- `agent/reader.py` `supplier_question()`: a short question built from templates and the PO book, not by a model, so text in the email can't steer it. For a PO that isn't theirs, it lists the supplier's own open POs and asks which one they meant, without naming whose PO it really is. For a missing date, it asks for one and says the latest ship date that keeps the customer order on time.
- The router (`agent/switchboard.py` and `sql/switchboard.sql`) gets a `chase_lane` setting. With it on, those emails go to the planner with the question and no model call. Instructions aimed at an automated reader stay a guard case and get no drafted reply.
- The planner sends the question. The tool still never writes to a supplier on its own.

**Before and after** (switchboard v1 against v2, default settings):

| | v1 | v2 |
|---|---|---|
| **Planner minutes per supplier email** (main metric, target at most 1.5) | **1.99 (missed)** | **0.74 (met)** |
| Planner hours a month at 4,000 emails (today: 396) | 133 | 49 |
| Emails updated right with no person | 81% | 81% |
| Wrong automatic updates, hidden delays | 0, 0 | 0, 0 |
| Supplier chases that arrive with a drafted question | 0 of 15 | 15 of 15 |
| Model calls on emails a person handles anyway | 22 | 6 |
| Share of model spend on those emails | 20% | 10% |
| Model spend per 1,000 emails | $5.01 | $4.46 |
| Easy-lane step-ups | 45% | 40% |

**What could make this wrong.** The time saved rests on a chase taking about 12 minutes by hand and 3 with a draft. If chases are already quicker than about 8.5 minutes by hand, v1 met the target and v2's value is the spend it saves, not time. The pilot's first 30 days measure both numbers. And the pre-check's patterns were written against this sample: on real mail it will miss some phrasings and catch some good emails. A wrong catch costs planner time, never a wrong date.

**How we'll know it worked in a pilot.** Planner minutes at or under 1.5 by day 60, at least 90% of supplier chases arriving with a question, and planners sending most questions with light or no edits. If planners rewrite most questions, the drafts aren't saving the time we think, and the template is the thing to fix.

Turning `chase_lane` off in the demo, or running `python3 sql/lab.py chase_lane=0`, gives back v1's numbers exactly (an eval checks this).

## Next bets, ranked

Ranked by expected effect on the scorecard against the effort to get there.

### 1. Swap the cheaper small model into the easy lane

- **Hypothesis:** the new small model is at least as accurate as the old one on easy emails, at about 40% less per call.
- **Metric it should move:** cost to serve per email, from $0.0049 to about $0.0041 on the sample (16% less), with planner minutes and quality unchanged.
- **How we'll know:** the swap gate passes on the easy lane with real model answers on the pilot's golden set, then two weeks of the audit show wrong updates at or under 2% in that lane.
- **Effort:** low. The gate and the switch exist; it needs a live run.
- **Drop it if:** the gate fails on real answers, or the audit shows more corrections in the easy lane after the swap.

### 2. Read day-first dates using the supplier's own date style

- **Hypothesis:** each supplier writes dates one way, and the supplier record already says which (a UK supplier writes 01/02/2027 for 1 February). Resolving the date in code from that record removes the most dangerous kind of misread: the small model reads that date as 2 January and, alone, hides a real delay.
- **Metric it should move:** emails updated right with no person, on the day-first slice (4 of 5 today; the fifth goes to the planner), and step-ups to the large model on that slice (2 of 5). Guardrail: hidden delays stay at zero.
- **How we'll know:** in the pilot, day-first emails stop stepping up and stop reaching the queue, and no audited update on that slice is wrong.
- **Effort:** low to medium. Needs each supplier's date style kept in the supplier record and checked when a new supplier is added.
- **Drop it if:** suppliers turn out to mix styles (for example, a portal in one style and a person in another), so the record can't be trusted.

### 3. Read PDF acknowledgements attached to supplier emails

- **Hypothesis:** a share of suppliers put the new date only in an attached order acknowledgement. Today those emails reach the planner with nothing to go on.
- **Metric it should move:** emails updated right with no person, and planner minutes, by the share of emails whose date is only in an attachment.
- **How we'll know:** first measure that share in the pilot's shadow month. Build only if it is above about 10% of supplier emails.
- **Effort:** high. PDF reading, a new set of checks, and a new slice for the swap gate.
- **Drop it if:** fewer than about 10% of emails carry the date only in an attachment. Then it isn't worth the new failure modes.

## Not on the list, and why

- **Sending supplier questions automatically.** It would save the last 3 minutes a chase, but a message that goes out in the planner's name, to an outside company, based on an email that could carry instructions, needs a person to send it.
- **A judge model on every answer.** It would double model spend to catch mistakes the code checks and grounding already catch on this sample. Worth trying only on the hard lane, and only if the audit shows wrong updates there.
