# Routing decision: which model reads which supplier email

*One page. Made by `python3 decision/make_memo.py` from the sample data; every number below is in the demo too. Model answers are simulated, so treat the numbers as a worked example of the method, not as a benchmark.*

## The decision

Ship the **switchboard**: portal notices are read by plain code, every other email goes to a model sized to how hard it is (small, mid or large), an answer that fails a check goes one size up, and anything vague or suspicious goes straight to the planner.

## Why

| Per 1,000 emails | Small for everything | Cascade (small first) | Mid for everything | Large for everything | **Switchboard** |
|---|---|---|---|---|---|
| Dates updated with no person, right | 407 | 787 | 537 | 815 | **806** |
| Dates updated with no person, wrong | 9 | 9 | 0 | 0 | **0** |
| Of those, a real delay hidden | 9 | 9 | 0 | 0 | **0** |
| Sent to the planner | 583 | 204 | 463 | 185 | **194** |
| Our cost to serve | $1.32 | $3.35 | $3.00 | $13.08 | **$5.53** |
| Total cost (ours + planner time + wrong dates) | $9,013 | $7,971 | $1,276 | $522 | **$540** |
| Passes the release gate | no | no | yes | yes | **yes** |
| Gross margin at the Volume price | 96% | 89% | 90% | 56% | **82%** |

1. **Same quality as the large model, for 42% of its cost.** The switchboard gets 87 of 108 emails right with no person; the large model alone gets 88. It costs $5.53 per 1,000 emails to serve against $13.08.
2. **The cheap options are not cheap.** The small model alone and the small-first cascade each let a real delay through as "on time". At $800 per missed delay (expediting, a line stop), that one email costs more than every model call in the test.
3. **It is what makes the Volume price work.** At $0.03 per email the large model leaves 56% gross margin; the switchboard leaves 82%, above the 75% target.
4. **For the customer the two are the same.** Total cost per 1,000 emails is $540 with the switchboard and $522 with the large model, against $5,500 for a planner reading every email by hand today. The saving is ours to keep or to price into a lower plan.
5. **Mid for everything is cheaper to serve but costs the customer more.** It passes the gate, but with no rules reader and no step up it sends 46% of emails to the planner, so its total is $1,276 per 1,000.

## How the lanes work today

| Lane | First reader | Emails | Updated with no person | Went up a size | Wrong |
|---|---|---|---|---|---|
| portal notices (rules) | rules | 22 | 95% | 0% | 0 |
| easy | small | 38 | 79% | 45% | 0 |
| medium | mid | 31 | 90% | 42% | 0 |
| hard | large | 9 | 89% | 0% | 0 |
| to a person first | person | 8 | 0% | 0% | 0 |

## The cheaper model that just came out

A newer small model (`small_next`) costs about 40% less per call. The swap gate tests it lane by lane on the emails that lane gets:

- **Easy lane: swap it in.** Accuracy 84% → 95%, no slice gets worse, no more wrong answers get through.
- **Medium lane: keep the mid model.** Accuracy 81% → 45%; on relative dates ("two weeks later than planned") its accuracy falls 90 points, and 3 wrong answers would pass every check.
- **Hard lane: keep the large model.**

Averages hide this: across all emails the new model looks a little better than the old small one. The per-lane, per-slice gate is what stops a cheaper model from quietly breaking the emails it is bad at.

## What would change this call

- Real model answers that differ from the simulated ones. Run `python3 agent/run_batch.py --live` on real (consented) emails before launch, then re-run this memo.
- Model prices. If the large model's price fell by half, "large for everything" would leave about 77% at the Volume price, above the target, and its simplicity might be worth more than the switchboard's extra margin.
- A customer whose emails are mostly one kind. Lanes are set by the mix; a supplier base that is mostly portals needs almost no model at all.
- The cost of a missed delay. It drives the gate. A business where a late part costs little could accept the cascade.

## What we watch after launch

- Share of auto-updates a planner later corrects, by lane, each week (target under 2%).
- Missed delays found when a part arrives late with no warning (target zero; each one is reviewed).
- Share of emails that go up a size, and cost per email, by lane. A rise means the supplier mix changed and the cut-offs need a look.
- Before any model change: the same golden set and swap gate, lane by lane. No swap ships on averages.
