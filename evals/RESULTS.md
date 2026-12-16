# Eval results

Made by `python3 evals/run_evals.py` from the sample data. Model answers are simulated (see README, section Limits).

**28 of 28 checks pass.**

## Policies (per 1,000 emails)

| Policy | Right, no person | Wrong, no person | Missed delays | To a person | Our cost | Total cost | Gate |
|---|---|---|---|---|---|---|---|
| Rules + people (no model) | 194 | 0 | 0 | 806 | $0.20 | $2,215 | pass |
| Small model for everything | 407 | 9 | 9 | 583 | $1.32 | $9,013 | fail |
| Mid model for everything | 537 | 0 | 0 | 463 | $3.00 | $1,276 | pass |
| Large model for everything | 815 | 0 | 0 | 185 | $13.08 | $522 | pass |
| Cascade: small first then bigger | 787 | 9 | 9 | 204 | $3.35 | $7,971 | fail |
| Switchboard: lanes by difficulty | 806 | 0 | 0 | 194 | $5.53 | $540 | pass |

## Switchboard lanes

| Lane | First reader | Emails | Auto | Escalated | Wrong |
|---|---|---|---|---|---|
| portal notices (rules) | rules | 22 | 95% | 0% | 0 |
| easy | small | 38 | 79% | 45% | 0 |
| medium | mid | 31 | 90% | 42% | 0 |
| hard | large | 9 | 89% | 0% | 0 |
| to a person first | person | 8 | 0% | 0% | 0 |

## Model swap gate (candidate: small_next)

| Lane | Today | Accuracy today | Candidate accuracy | Verdict |
|---|---|---|---|---|
| easy | small | 84% | 95% | ships to this lane |
| medium | mid | 81% | 45% | does not ship: less accurate overall |
| hard | large | 89% | 56% | does not ship: less accurate overall |

## Checks

| Kind | Check | Result | Detail |
|---|---|---|---|
| sql | Each policy decides each of the emails exactly once | pass | all_small=108, all_large=108, cascade=108, switchboard=108, all_mid=108, yours=108, people=108 |
| sql | Emails with instructions to a bot, or a vague date, always go to a person, in every policy | pass | 0 guarded emails were auto-applied |
| sql | Emails the planner must see (vague, hidden vague, unknown or other supplier's PO, bot instructions) are never auto-applied by the switchboard | pass | none |
| sql | No email uses more model calls than its policy allows | pass | 0 emails over the cap |
| sql | Portal notices read by plain code are never auto-applied wrong | pass | 0 wrong |
| sql | The rules + people policy makes no model calls | pass | 0 calls |
| sql | Right + wrong + to a person adds up to all emails, for every policy | pass | all_mid 58+0+50, yours 87+0+21, people 21+0+87, cascade 85+1+22, switchboard 87+0+21, all_small 44+1+63, all_large 88+0+20 |
| sql | Model cost of "large for everything" equals the large model's price on every email it reads | pass | routed $1.361415 vs attempts $1.361415 |
| sql | The switchboard policy misses no delay and keeps wrong auto-updates within the gate | pass | missed 0, wrong share 0.0% |
| sql | The small model alone does not pass the gate (why routing is needed) | pass | missed 1, wrong 1 |
| sql | The switchboard gets within 2 emails of the large model's right answers | pass | 87 vs 88 |
| sql | The switchboard costs under half of the large model for everything | pass | $5.53 vs $13.08 per 1,000 emails |
| sql | Counting review time and wrong dates too, the switchboard's total cost is within 5% of the best preset | pass | $540 vs best $522 per 1,000 emails |
| sql | The cheaper candidate model passes the swap gate for the easy lane | pass | ships to this lane |
| sql | The candidate model is blocked from the medium lane (worse on relative dates) | pass | does not ship: less accurate overall |
| sql | The switchboard leaves at least the target gross margin at every price | pass | Standard 91%, Volume 82%, Basic 94% |
| python | agent/switchboard.py and sql/switchboard.sql make the same decision on every email, for every policy | pass | 756 decisions compared, 0 differ |
| python | The rules reader gets every PO line and date right on portal notices | pass | 19 notices, 0 wrong |
| python | The guard flags every vague-date and bot-instruction email, and nothing else | pass | 8 flagged, 8 expected |
| python | Every right update passes the grounding check (it never blocks a good answer) | pass | 0 right answers failed grounding |
| python | The grounding check catches made-up or copied facts in model answers | pass | 45 model answers have a date, PO or part not found in the email |
| python | Every model answer in the shipped data is labelled simulated; rules rows are labelled real | pass | rules (real), simulated |
| what-if | Doubling model prices doubles model cost and changes no decision | pass | $5.01 -> $10.02 per 1,000 |
| what-if | Dropping the confidence bar lets more wrong answers through | pass | wrong 0 -> 3 |
| what-if | Turning escalation off sends more emails to a person and costs less in models | pass | to a person 21 -> 44, model $5.01 -> $2.27 |
| what-if | Putting the candidate model in the medium lane raises total cost (more escalations and reviews or errors) | pass | total $540 -> $15303 per 1,000 |
| what-if | Putting the candidate model in the easy lane (where the gate says it ships) keeps the policy inside the gate | pass | wrong 0, model $5.01 -> $4.18 per 1,000 |
| what-if | With the small model alone, turning the grounding check off lets more wrong dates through | pass | wrong 1 with grounding, 8 without |
