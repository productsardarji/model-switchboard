# Eval results

Made by `python3 evals/run_evals.py` from the sample data. Model answers are simulated (see README, section Limits).

**39 of 39 checks pass.**

## Policies (per 1,000 emails)

| Policy | Right, no person | Wrong, no person | Missed delays | To a person | Our cost | Total cost | Gate |
|---|---|---|---|---|---|---|---|
| Today: planners read every email | 0 | 0 | 0 | 1000 | $0.00 | $5,441 | n/a |
| Rules + people (no model) | 194 | 0 | 0 | 806 | $0.20 | $4,567 | pass |
| Small model for everything | 407 | 9 | 9 | 583 | $1.32 | $10,621 | fail |
| Mid model for everything | 537 | 0 | 0 | 463 | $3.00 | $2,658 | pass |
| Large model for everything | 815 | 0 | 0 | 185 | $13.08 | $1,794 | pass |
| Cascade: small first then bigger | 787 | 9 | 9 | 204 | $3.35 | $9,275 | fail |
| Switchboard v1: lanes by difficulty | 806 | 0 | 0 | 194 | $5.53 | $1,828 | pass |
| Switchboard v2: adds the supplier-chase lane | 806 | 0 | 0 | 194 | $4.93 | $681 | pass |

## Success metrics (targets in data/targets.csv)

| Metric | Role | Target | v1 | v2 |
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

## Lanes in the default setup (v2)

| Lane | First reader | Emails | Auto | Escalated | Wrong |
|---|---|---|---|---|---|
| portal notices (rules) | rules | 21 | 100% | 0% | 0 |
| easy | small | 30 | 100% | 40% | 0 |
| medium | mid | 31 | 90% | 42% | 0 |
| hard | large | 9 | 89% | 0% | 0 |
| supplier chase (planner, with a question) | person | 15 | 0% | 0% | 0 |
| to a person first | person | 2 | 0% | 0% | 0 |

## Model swap gate (candidate: small_next)

| Lane | Today | Accuracy today | Candidate accuracy | Verdict |
|---|---|---|---|---|
| easy | small | 93% | 100% | ships to this lane |
| medium | mid | 81% | 45% | does not ship: less accurate overall |
| hard | large | 89% | 56% | does not ship: less accurate overall |

## Checks

| Kind | Check | Result | Detail |
|---|---|---|---|
| sql | Each policy decides each of the emails exactly once | pass | all_mid=108, yours=108, people=108, all_small=108, all_large=108, cascade=108, switchboard=108, today=108, switchboard_v2=108 |
| sql | Emails with instructions to a bot, or a vague date, always go to a person, in every policy | pass | 0 guarded emails were auto-applied |
| sql | Emails the planner must see (vague, hidden vague, unknown or other supplier's PO, bot instructions) are never auto-applied by switchboard v1 or v2 | pass | none |
| sql | No email uses more model calls than its policy allows | pass | 0 emails over the cap |
| sql | Portal notices read by plain code are never auto-applied wrong | pass | 0 wrong |
| sql | The rules + people policy makes no model calls | pass | 0 calls |
| sql | Right + wrong + to a person adds up to all emails, for every policy | pass | all_mid 58+0+50, yours 87+0+21, people 21+0+87, cascade 85+1+22, switchboard 87+0+21, today 0+0+108, all_small 44+1+63, all_large 88+0+20, switchboard_v2 87+0+21 |
| sql | Model cost of "large for everything" equals the large model's price on every email it reads | pass | routed $1.361415 vs attempts $1.361415 |
| sql | Switchboard v1 and v2 both miss no delay and keep wrong auto-updates within the gate | pass | switchboard: missed 0, wrong share 0.0%; switchboard_v2: missed 0, wrong share 0.0% |
| sql | The small model alone does not pass the gate (why routing is needed) | pass | missed 1, wrong 1 |
| sql | The switchboard gets within 2 emails of the large model's right answers | pass | 87 vs 88 |
| sql | The switchboard costs under half of the large model for everything | pass | $4.93 vs $13.08 per 1,000 emails |
| sql | Counting planner time and hidden delays, switchboard v2 has the lowest total cost of any preset | pass | $681 vs next best $1794 per 1,000 emails |
| sql | The supplier-chase lane never takes an email that had a usable date (it only adds planner work if wrong, but it should be precise) | pass | none |
| sql | Every email that needs the supplier to answer reaches the planner with a drafted question in v2 | pass | 15 of 15 with a question |
| sql | Emails in the supplier-chase lane use no model calls | pass | 0 calls |
| sql | v2 updates exactly as many emails right, and as few wrong, as v1 (the chase lane takes nothing a model would have got right) | pass | 87 right, 0 wrong in both |
| sql | The scorecard says what the write-up says: v1 misses the planner-time target, v2 meets every target | pass | planner_minutes v1 false v2 true; touchless v1 true v2 true; chase_drafted v1 false v2 true; stepup_easy v1 true v2 true; wasted_spend v1 false v2 true; hidden_delays v1 true v2 true; wrong_share v1 true v2 true; cost_per_email v1 true v2 true; p95_seconds v1 true v2 true |
| sql | The cheaper candidate model passes the swap gate for the easy lane | pass | ships to this lane |
| sql | The candidate model is blocked from the medium lane (worse on relative dates) | pass | does not ship: less accurate overall |
| sql | Switchboard v2 leaves at least the target gross margin at every price | pass | Basic 95%, Volume 84%, Standard 92% |
| python | agent/switchboard.py and sql/switchboard.sql make the same decision on every email, for every policy | pass | 972 decisions compared, 0 differ |
| python | The rules reader gets every PO line and date right on portal notices | pass | 19 notices, 0 wrong |
| python | The guard flags every vague-date and bot-instruction email, and nothing else | pass | 8 flagged, 8 expected |
| python | Every right update passes the grounding check (it never blocks a good answer) | pass | 0 right answers failed grounding |
| python | The grounding check catches made-up or copied facts in model answers | pass | 45 model answers have a date, PO or part not found in the email |
| python | The v2 pre-check fires on every email only the supplier can fix, and on no email that has a usable date | pass | 15 flagged, 15 expected, 0 with a usable date |
| python | Drafted supplier questions only name the sender's own POs (or the PO they wrote), never another supplier's order | pass | 15 questions checked, 0 problems |
| python | Planner minutes per email, recomputed in plain Python from the Python router, match the SQL for every policy | pass | 9 policies; v1 1.99, v2 0.74 min per email |
| python | METRICS.md and the README scorecard match a fresh run of the SQL (the write-up can't drift from the code) | pass | python3 decision/make_scorecard.py --check |
| python | Every model answer in the shipped data is labelled simulated; rules rows are labelled real | pass | rules (real), simulated |
| what-if | Doubling model prices doubles model cost and changes no decision | pass | $4.46 -> $8.91 per 1,000 |
| what-if | Dropping the confidence bar lets more wrong answers through | pass | wrong 0 -> 3 |
| what-if | Turning escalation off sends more emails to a person and costs less in models | pass | to a person 21 -> 44, model $4.46 -> $2.20 |
| what-if | Putting the candidate model in the medium lane raises total cost (more escalations and reviews or errors) | pass | total $681 -> $15412 per 1,000 |
| what-if | Putting the candidate model in the easy lane (where the gate says it ships) keeps the policy inside the gate | pass | wrong 0, model $4.46 -> $3.71 per 1,000 |
| what-if | Turning the supplier-chase lane off in your setup gives back v1's numbers exactly | pass | planner minutes 1.99 with it off, v1 1.99 |
| what-if | If a drafted question saved no time (12 min either way), v2 would miss the planner-time target too | pass | v2 planner minutes 1.99 against a target of 1.50 |
| what-if | With the small model alone, turning the grounding check off lets more wrong dates through | pass | wrong 1 with grounding, 7 without |
