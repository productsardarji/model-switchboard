# Success metrics

*Made by `python3 decision/make_scorecard.py` from `sql/switchboard.sql` and `data/targets.csv`. Sample data (108 invented emails, simulated model answers). Targets and time assumptions are **(proposed)**: they were set after v1's results and before v2 was built. In a real pilot they would be agreed with the buyer before day 1.*

## Who it is for and what they hire it to do

Rosa is a materials planner. Her job is to keep supplier ship dates in the planning system true, so a late part shows up on the at-risk list the day the supplier says so. Today she does that by reading every supplier email. Martin, her head of planning, buys the tool to get that time back without ever being surprised by a late part.

So success is two things at once: **less planner time on supplier email**, and **no delay hidden by the tool**. Everything else on this page either drives the first or protects the second.

## The main metric: planner minutes per supplier email

- **Baseline: 5.94 min** per email today (396 hours a month at 4,000 emails). Computed from the time model below; before a pilot, measured with a two-week time study.
- **Target: at most 1.50 min by day 60 of the pilot** (proposed): a 75% cut.
- **v1: 1.99 min (missed).** **v2: 0.74 min (met).**
- **Why this and not "share of emails updated with no person":** that share is an output. It can look great while the planner's queue fills with the slowest work. v1 is the proof: it updated 81% of emails with no person, beat its own 75% target, and still left the planner far more time than the target allows, because what remained in the queue was the slow kind.
- **Why it can't be gamed by automating more:** the guardrails below. Pushing more emails through automatically only counts if hidden delays stay at zero and wrong updates stay under 2%.

## Scorecard

| Metric | Role | Target | Today | v1 | v2 |
|---|---|---|---|---|---|
| Planner minutes per supplier email | outcome | at most 1.50 min | 5.94 min | 1.99 min (missed) | 0.74 min (met) |
| Supplier chases sent with a drafted question | driver | at least 90% | 0% | 0% (missed) | 100% (met) |
| Easy-lane emails that step up a model size | driver | at most 50% | n/a | 45% (met) | 40% (met) |
| Emails updated right with no person | driver | at least 75% | 0% | 81% (met) | 81% (met) |
| Model spend on emails a person handles anyway | driver | at most 15% | n/a | 20% (missed) | 10% (met) |
| Hidden delays per 1000 emails | guardrail | at most 0 | n/a | 0 (met) | 0 (met) |
| Automatic updates that were wrong | guardrail | at most 2% | n/a | 0% (met) | 0% (met) |
| Cost to serve per email | counter | at most $0.0060 | n/a | $0.0055 (met) | $0.0049 (met) |
| Time to a routing decision (slowest 5%) | counter | at most 10.0 s | n/a | 8.6 s (met) | 8.6 s (met) |

"n/a" means the metric has no meaning there (no model today, so no model spend). How each baseline will be set is in the next table.

## How each is measured, and what we do when it moves

| Metric | Leading or lagging | Measured live from | Baseline | If it misses |
|---|---|---|---|---|
| Planner minutes per supplier email | lagging (weekly) | Live: a timer on each review-queue item plus the time spent on the 10% audit of automatic updates, divided by all supplier emails that week. Baseline: a two-week time study of the planners before the pilot. | Today: every email read by hand. Computed from the same time model; in the pilot, a two-week time study. | Above 1.5 minutes at day 60: keep the pilot going and work on the biggest queue reason. Above 3 minutes at day 90: stop and rescope. |
| Supplier chases sent with a drafted question | leading (daily) | Review items that need the supplier to answer, and that arrive with a question the planner can send. Also track how often planners send it unedited. | Today and v1: 0. Neither drafts anything for the supplier. | Below 90%: read the chases that came without a question and add the missing pattern to the pre-check. |
| Easy-lane emails that step up a model size | leading (daily) | Run log: easy-lane emails with more than one model call. | No baseline: there is no model today. v1 bet B2 set 50%. | Above 50% for a week: the supplier mix changed; re-score or move the easy cut-off. |
| Emails updated right with no person | leading (daily) | Automatic updates that the weekly audit and later supplier emails don't overturn, divided by all supplier emails. | Today: 0. Nothing is updated without a planner. | Below 65% for two weeks in a row: find the lane that dropped and re-tune its cut-off or reader. |
| Model spend on emails a person handles anyway | leading (daily) | Run log: model cost of emails that end in the review queue, divided by all model cost. | No baseline: there is no model today. | Above 15%: look for a pattern code can catch before any model is called. |
| Hidden delays per 1000 emails | lagging (weeks: found when a part arrives late with no warning) | Receipts that arrive after the need-by date where our last automatic update said on time. Leading proxy: the 10% audit. | Not tracked today. Before the pilot, count last quarter's late receipts that had no warning. | Any one: turn off automatic updates for that lane the same day, back to drafts, until the cause is fixed and the email is in the golden set. |
| Automatic updates that were wrong | leading (weekly) | The 10% audit of automatic updates, rolling two weeks. | Not tracked today. Planners re-key dates by hand; typos are not counted. | Above 2%: raise that lane's confidence bar or move the lane up a model size, then re-run the gate. |
| Cost to serve per email | leading (daily) | Metering: model calls at contract prices plus compute, per email. | No tool today. Target leaves room under the Volume price ($0.03) at a 75% margin ($0.0075). | Above $0.006 for two weeks: run the model swap gate and check step-up rates before touching price. |
| Time to a routing decision (slowest 5%) | leading (daily) | Run log: time from email received to update applied or queued, 95th percentile. | No baseline: a planner takes hours, not seconds. 10 s keeps updates inside the email triage loop. | Above 10 s: look at step-ups to the large model first. |

Hidden delays are the metric that matters most and the slowest to see: a late part shows up two to six weeks after the email. So the weekly audit of automatic updates is the leading signal, and the late-receipt count is the final word.

## The time model (proposed until the pilot measures it)

Planner minutes are counted per email, from the run log:

| What the planner does | Minutes |
|---|---|
| Handle an email by hand (today, and any queue item without a usable draft) | 5 |
| Chase the supplier with no help: work out what is wrong, look up their POs, write to them | 12 |
| Chase the supplier with a drafted question (v2): read it, adjust, send | 3 |
| Check a queue item that carries a right draft | 3 |
| Spot-check an automatic update (10% of them are audited) | 1 |
| Chase a false alarm | 30 |

With these, today's process works out at 5.94 min per email, close to the 6 minutes per email that v1 assumed.

**What would change the call.** The gap between v1 and v2 on the main metric comes down to how long a supplier chase takes. v1 misses the target only if a chase without help takes more than **8.5 minutes** (assumed 12). If the time study finds chases are quicker than that, v1 already meets the target, and v2's value is the model spend it saves and a clearer queue, not planner time. v2 keeps meeting the target as long as a chase with a drafted question takes **8.5 minutes or less** (assumed 3); if it takes longer, planners aren't using the drafts and that is the thing to fix. Both are measured in the first 30 days.

## What v1 taught us

v1's requirements set four targets, all outputs, and v1 met all four: 81% of emails updated with no person, none wrong, no hidden delays, $0.0055 per email. The rest of this scorecard was defined after v1, and v1 is measured against it after the fact. Against the outcome it missed: 1.99 min per email against a target of 1.50 min.

The review queue explained why. Of the 21 emails v1 sent to the planner, 15 needed the supplier to answer: a vague date, "it will be late" with no new date, or a PO that isn't theirs. No model can answer those, yet v1 spent 16 model calls on them (20% of all model spend) before handing them over with a reason like "not accepted after 3 model calls". Then the planner did the slowest job in the queue from scratch: 180 of v1's 215 planner minutes on the sample.

v2 is the change that follows from that. See [ROADMAP.md](ROADMAP.md).

## The pilot: 30, 60, 90 days

| Days | What runs | What we decide |
|---|---|---|
| 1 to 30 | Shadow mode: the tool reads every email and writes nothing. Planners work as today; their entries are the labels. Time study on the queue. Supplier questions are offered as drafts. | Go to automatic updates only if shadow results show zero hidden delays and at most 2% wrong. Replace the proposed minutes with measured ones and re-run this page. |
| 31 to 60 | Automatic updates for portal notices and the easy lane. Supplier-chase lane on. | Planner minutes at or under the target by day 60, or iterate on the biggest queue reason. |
| 61 to 90 | Medium and hard lanes on. | Ship if every guardrail held and the outcome target is met. Iterate if planner minutes are between the target and 3 minutes. Stop if they are above 3 minutes or any hidden delay has no fix. |

## Labels: how we know the live numbers are true

Accuracy needs labels, and live email has none. The 10% audit is the label source: at 4,000 emails a month and about 81% automatic, that is about 322 audited updates a month. At a true 2% wrong rate that pins the rate within about 1.5 points either way, enough to tell 2% from 5% in a month, not 2% from 3%. Every planner correction and every audited mistake goes into the golden set, which is what the swap gate runs on.

## OKRs for the pilot quarter

**Objective: planners stop reading supplier email, and no late part surprises them.**

- KR1: planner minutes per supplier email from 5.94 min to 1.50 min or less.
- KR2: zero hidden delays caused by an automatic update.
- KR3: at least 75% of emails updated right with no person, at most 2% of automatic updates wrong.
- KR4: cost to serve at or under $0.0060 per email, so the Volume price keeps a 75% margin.
