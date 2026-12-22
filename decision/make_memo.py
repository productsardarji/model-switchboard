"""Write decision/ROUTING_MEMO.md: the one-page routing decision, from the same SQL as the demo.

  python3 decision/make_memo.py
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "sql"))
import lab  # noqa: E402
import make_scorecard  # noqa: E402


def pick(rows, pid):
    return next(r for r in rows if r["policy_id"] == pid)


def money(x, d=0):
    return f"${x:,.{d}f}"


def main():
    r = lab.run()
    con = r["_con"]
    pc = r["policy_compare"]
    v1, v2, lg, sm, cas, mid = (pick(pc, k) for k in ("switchboard", "switchboard_v2", "all_large", "all_small", "cascade", "all_mid"))
    p = dict(zip([d[0] for d in con.execute("SELECT * FROM p").description], con.execute("SELECT * FROM p").fetchone()))
    mins = {row[0]: row[1] for row in con.execute("SELECT policy_id, planner_minutes FROM metrics").fetchall()}
    our = lambda x: x["model_per_1k"] + x["infra_per_1k"]
    k = lambda x, f: round(x[f] * 1000 / x["n"])
    volume_margin = lambda x: 1 - our(x) / 1000 / p["price_volume"]
    swap = {x["lane"]: x for x in r["swap_view"]}
    e, m = swap["easy"], swap["medium"]
    v1_break = make_scorecard.numbers()["v1_break"]

    L = ["# Routing decision: which reader handles which supplier email", "",
         "*One page. Made by `python3 decision/make_memo.py` from the sample data; every number is in the demo too. "
         "Model answers are simulated, so read the numbers as a worked example of the method, not a benchmark.*", "",
         "## The decision", "",
         "Ship **switchboard v2**. Portal notices are read by plain code. Emails only the supplier can fix (a vague date, \"it will be late\" "
         "with no new date, a PO that isn't theirs) go to the planner before any model, with a drafted question for the supplier. Every other "
         "email goes to a model sized to how hard it is, and an answer that fails a check goes one size up.", "",
         "## Why", "",
         "| Per 1,000 emails | Small for everything | Cascade | Mid for everything | Large for everything | Switchboard v1 | **Switchboard v2** |",
         "|---|---|---|---|---|---|---|"]
    row = lambda name, f: L.append(f"| {name} | " + " | ".join(f(x) for x in (sm, cas, mid, lg, v1)) + f" | **{f(v2)}** |")
    row("Updated with no person, right", lambda x: str(k(x, "auto_right")))
    row("Updated with no person, wrong", lambda x: str(k(x, "auto_wrong")))
    row("Of those, a real delay hidden", lambda x: str(k(x, "missed_risk")))
    row("Planner minutes per email", lambda x: f"{mins[x['policy_id']]:.2f}")
    row("Our cost to serve", lambda x: money(our(x), 2))
    row("Total cost (ours + planner time + hidden delays)", lambda x: money(x["total_per_1k"]))
    row("Passes the release gate", lambda x: "yes" if x["passes_gate"] else "no")
    row("Gross margin at the Volume price", lambda x: f"{100 * volume_margin(x):.0f}%")
    L += ["",
          f"1. **Cheap readers are not cheap.** The small model alone and the small-first cascade each let a real delay through as \"on time\". "
          f"At {money(p['missed_risk_cost'])} a time, that one email costs more than every model call in the test.",
          f"2. **Large-model quality for {our(v2) / our(lg):.0%} of the large model's cost to serve.** v2 gets {v2['auto_right']} of {v2['n']} emails right "
          f"with no person; the large model alone gets {lg['auto_right']}.",
          f"3. **v2 is what brings the planner's time down.** v1 and the large model leave {mins['switchboard']:.2f} and {mins['all_large']:.2f} planner minutes "
          f"per email, mostly supplier chases done by hand. v2 leaves {mins['switchboard_v2']:.2f}, against {mins['today']:.2f} today. "
          f"Priced at {money(p['planner_hourly'])} an hour, that is the gap between {money(v1['total_per_1k'])} and {money(v2['total_per_1k'])} per 1,000 emails.",
          f"4. **It keeps the Volume price profitable.** At {money(p['price_volume'], 2)} per email the large model leaves {volume_margin(lg):.0%} "
          f"gross margin; v2 leaves {volume_margin(v2):.0%}, above the {p['gm_target']:.0%} target.", "",
          "## The cheaper model that just came out", "",
          f"A newer small model costs about {1 - e['cand_cost'] / e['inc_cost']:.0%} less per call. The swap gate tests it lane by lane, on the emails each lane gets:", "",
          f"- **Easy lane: swap it in.** Accuracy {e['inc_accuracy']:.0%} → {e['cand_accuracy']:.0%}, no kind of email gets more than "
          f"{100 * p['gate_slice_drop']:.0f} points worse, no more wrong answers get through.",
          f"- **Medium lane: keep the mid model.** Accuracy {m['inc_accuracy']:.0%} → {m['cand_accuracy']:.0%}; on relative dates (\"two weeks later than planned\") "
          f"it falls {100 * m['worst_drop']:.0f} points, and {int(m['cand_silent'])} wrong answers would pass every check.",
          "- **Hard lane: keep the large model.**", "",
          "Across all emails the new model looks a little better than the old one. The per-lane, per-kind gate is what stops it from quietly "
          "breaking the emails it is bad at.", "",
          "## What would change this call", "",
          "- Real model answers that differ from the simulated ones. Run `python3 agent/run_batch.py --live` on real, consented emails before launch, then re-run this memo.",
          f"- Chase time. If the pilot's time study shows a supplier chase takes under {v1_break:.1f} minutes without help, v1 already meets the planner-time target (see METRICS.md).",
          f"- Model prices. If the large model's price halved, \"large for everything\" would leave about "
          f"{100 * (1 - (lg['model_per_1k'] / 2 + lg['infra_per_1k']) / 1000 / p['price_volume']):.0f}% at the Volume price, and its simplicity might be worth more than the routing.",
          "- The cost of a missed delay. It drives the gate. A business where a late part costs little could accept the cascade.", ""]
    out = os.path.join(HERE, "ROUTING_MEMO.md")
    open(out, "w", encoding="utf-8").write("\n".join(L) + "\n")
    print("wrote", out)


if __name__ == "__main__":
    main()
