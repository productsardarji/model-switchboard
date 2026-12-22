# Routing decision: which reader handles which supplier email

*One page. Made by `python3 decision/make_memo.py` from the sample data; every number is in the demo too. Model answers are simulated, so read the numbers as a worked example of the method, not a benchmark.*

## The decision

Ship **switchboard v2**. Portal notices are read by plain code. Emails only the supplier can fix (a vague date, "it will be late" with no new date, a PO that isn't theirs) go to the planner before any model, with a drafted question for the supplier. Every other email goes to a model sized to how hard it is, and an answer that fails a check goes one size up.

## Why

| Per 1,000 emails | Small for everything | Cascade | Mid for everything | Large for everything | Switchboard v1 | **Switchboard v2** |
|---|---|---|---|---|---|---|
| Updated with no person, right | 407 | 787 | 537 | 815 | 806 | **806** |
| Updated with no person, wrong | 9 | 9 | 0 | 0 | 0 | **0** |
| Of those, a real delay hidden | 9 | 9 | 0 | 0 | 0 | **0** |
| Planner minutes per email | 3.50 | 2.03 | 2.90 | 1.94 | 1.99 | **0.74** |
| Our cost to serve | $1.32 | $3.35 | $3.00 | $13.08 | $5.53 | **$4.93** |
| Total cost (ours + planner time + hidden delays) | $10,621 | $9,275 | $2,658 | $1,794 | $1,828 | **$681** |
| Passes the release gate | no | no | yes | yes | yes | **yes** |
| Gross margin at the Volume price | 96% | 89% | 90% | 56% | 82% | **84%** |

1. **Cheap readers are not cheap.** The small model alone and the small-first cascade each let a real delay through as "on time". At $800 a time, that one email costs more than every model call in the test.
2. **Large-model quality for 38% of the large model's cost to serve.** v2 gets 87 of 108 emails right with no person; the large model alone gets 88.
3. **v2 is what brings the planner's time down.** v1 and the large model leave 1.99 and 1.94 planner minutes per email, mostly supplier chases done by hand. v2 leaves 0.74, against 5.94 today. Priced at $55 an hour, that is the gap between $1,828 and $681 per 1,000 emails.
4. **It keeps the Volume price profitable.** At $0.03 per email the large model leaves 56% gross margin; v2 leaves 84%, above the 75% target.

## The cheaper model that just came out

A newer small model costs about 40% less per call. The swap gate tests it lane by lane, on the emails each lane gets:

- **Easy lane: swap it in.** Accuracy 93% → 100%, no kind of email gets more than 5 points worse, no more wrong answers get through.
- **Medium lane: keep the mid model.** Accuracy 81% → 45%; on relative dates ("two weeks later than planned") it falls 90 points, and 3 wrong answers would pass every check.
- **Hard lane: keep the large model.**

Across all emails the new model looks a little better than the old one. The per-lane, per-kind gate is what stops it from quietly breaking the emails it is bad at.

## What would change this call

- Real model answers that differ from the simulated ones. Run `python3 agent/run_batch.py --live` on real, consented emails before launch, then re-run this memo.
- Chase time. If the pilot's time study shows a supplier chase takes under 8.5 minutes without help, v1 already meets the planner-time target (see METRICS.md).
- Model prices. If the large model's price halved, "large for everything" would leave about 77% at the Volume price, and its simplicity might be worth more than the routing.
- The cost of a missed delay. It drives the gate. A business where a late part costs little could accept the cascade.

