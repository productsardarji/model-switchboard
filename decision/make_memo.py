"""Write decision/ROUTING_MEMO.md: the one-page routing decision, from the same SQL as the demo.

  python3 decision/make_memo.py
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "sql"))
import lab  # noqa: E402


def pick(rows, pid):
    return next(r for r in rows if r["policy_id"] == pid)


def money(x, d=0):
    return f"${x:,.{d}f}"


def main():
    r = lab.run()
    pc, s = r["policy_compare"], None
    s, lg, sm, cas = (pick(pc, k) for k in ("switchboard", "all_large", "all_small", "cascade"))
    mid = pick(pc, "all_mid")
    p = r["_con"].execute("SELECT * FROM p").fetchone()
    pcols = [d[0] for d in r["_con"].description]
    p = dict(zip(pcols, p))
    our = lambda x: x["model_per_1k"] + x["infra_per_1k"]
    k = lambda x, f: round(x[f] * 1000 / x["n"])
    gm = {(m["policy_id"], m["plan"]): m["gross_margin"] for m in r["margins"]}
    swap = {x["lane"]: x for x in r["swap_view"]}
    lanes = r["lanes"]

    L = []
    L += ["# Routing decision: which model reads which supplier email", "",
          "*One page. Made by `python3 decision/make_memo.py` from the sample data; every number below is in the demo too. "
          "Model answers are simulated, so treat the numbers as a worked example of the method, not as a benchmark.*", "",
          "## The decision", "",
          "Ship the **switchboard**: portal notices are read by plain code, every other email goes to a model sized to how hard it is "
          "(small, mid or large), an answer that fails a check goes one size up, and anything vague or suspicious goes straight to the planner.", "",
          "## Why", "",
          "| Per 1,000 emails | Small for everything | Cascade (small first) | Mid for everything | Large for everything | **Switchboard** |",
          "|---|---|---|---|---|---|"]
    row = lambda name, f: L.append(f"| {name} | " + " | ".join(f(x) for x in (sm, cas, mid, lg)) + f" | **{f(s)}** |")
    row("Dates updated with no person, right", lambda x: str(k(x, "auto_right")))
    row("Dates updated with no person, wrong", lambda x: str(k(x, "auto_wrong")))
    row("Of those, a real delay hidden", lambda x: str(k(x, "missed_risk")))
    row("Sent to the planner", lambda x: str(k(x, "reviews")))
    row("Our cost to serve", lambda x: money(our(x), 2))
    row("Total cost (ours + planner time + wrong dates)", lambda x: money(x["total_per_1k"]))
    row("Passes the release gate", lambda x: "yes" if x["passes_gate"] else "no")
    row("Gross margin at the Volume price", lambda x: f"{100 * (1 - our(x) / 1000 / p['price_volume']):.0f}%")
    L += ["",
          f"1. **Same quality as the large model, for {our(s) / our(lg):.0%} of its cost.** The switchboard gets {s['auto_right']} of {s['n']} emails right with no person; "
          f"the large model alone gets {lg['auto_right']}. It costs {money(our(s), 2)} per 1,000 emails to serve against {money(our(lg), 2)}.",
          f"2. **The cheap options are not cheap.** The small model alone and the small-first cascade each let a real delay through as \"on time\". "
          f"At {money(p['missed_risk_cost'])} per missed delay (expediting, a line stop), that one email costs more than every model call in the test.",
          f"3. **It is what makes the Volume price work.** At {money(p['price_volume'], 2)} per email the large model leaves "
          f"{gm[('all_large', 'Volume')]:.0%} gross margin; the switchboard leaves {gm[('switchboard', 'Volume')]:.0%}, above the {p['gm_target']:.0%} target.",
          f"4. **For the customer the two are the same.** Total cost per 1,000 emails is {money(s['total_per_1k'])} with the switchboard and "
          f"{money(lg['total_per_1k'])} with the large model, against {money(s['today_per_1k'])} for a planner reading every email by hand today. "
          f"The saving is ours to keep or to price into a lower plan.",
          f"5. **Mid for everything is cheaper to serve but costs the customer more.** It passes the gate, but with no rules reader and no step up "
          f"it sends {k(mid, 'reviews') / 10:.0f}% of emails to the planner, so its total is {money(mid['total_per_1k'])} per 1,000.", "",
          "## How the lanes work today", "",
          "| Lane | First reader | Emails | Updated with no person | Went up a size | Wrong |", "|---|---|---|---|---|---|"]
    for x in lanes:
        L.append(f"| {x['lane']} | {x['first_reader']} | {x['emails']} | {x['auto_rate']:.0%} | {x['escalated']:.0%} | {x['wrong']} |")
    e, m = swap["easy"], swap["medium"]
    L += ["", "## The cheaper model that just came out", "",
          f"A newer small model (`small_next`) costs about {1 - e['cand_cost'] / e['inc_cost']:.0%} less per call. The swap gate tests it lane by lane on the emails that lane gets:", "",
          f"- **Easy lane: swap it in.** Accuracy {e['inc_accuracy']:.0%} → {e['cand_accuracy']:.0%}, no slice gets worse, no more wrong answers get through.",
          f"- **Medium lane: keep the mid model.** Accuracy {m['inc_accuracy']:.0%} → {m['cand_accuracy']:.0%}; on relative dates (\"two weeks later than planned\") "
          f"its accuracy falls {100 * m['worst_drop']:.0f} points, and {int(m['cand_silent'])} wrong answers would pass every check.",
          "- **Hard lane: keep the large model.**", "",
          "Averages hide this: across all emails the new model looks a little better than the old small one. The per-lane, per-slice gate is what stops a cheaper model "
          "from quietly breaking the emails it is bad at.", "",
          "## What would change this call", "",
          "- Real model answers that differ from the simulated ones. Run `python3 agent/run_batch.py --live` on real (consented) emails before launch, then re-run this memo.",
          f"- Model prices. If the large model's price fell by half, \"large for everything\" would leave about {100 * (1 - (lg['model_per_1k'] / 2 + lg['infra_per_1k']) / 1000 / p['price_volume']):.0f}% "
          f"at the Volume price, above the target, and its simplicity might be worth more than the switchboard's extra margin.",
          "- A customer whose emails are mostly one kind. Lanes are set by the mix; a supplier base that is mostly portals needs almost no model at all.",
          "- The cost of a missed delay. It drives the gate. A business where a late part costs little could accept the cascade.", "",
          "## What we watch after launch", "",
          "- Share of auto-updates a planner later corrects, by lane, each week (target under 2%).",
          "- Missed delays found when a part arrives late with no warning (target zero; each one is reviewed).",
          "- Share of emails that go up a size, and cost per email, by lane. A rise means the supplier mix changed and the cut-offs need a look.",
          "- Before any model change: the same golden set and swap gate, lane by lane. No swap ships on averages."]
    out = os.path.join(HERE, "ROUTING_MEMO.md")
    open(out, "w", encoding="utf-8").write("\n".join(L) + "\n")
    print("wrote", out)


if __name__ == "__main__":
    main()
