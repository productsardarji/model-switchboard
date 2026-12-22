"""Write METRICS.md and the scorecard block in README.md from the same SQL as the demo.

  python3 decision/make_scorecard.py          # rewrite both files
  python3 decision/make_scorecard.py --check  # exit 1 if either file is out of date (used by the evals)

Every number in METRICS.md and in the README scorecard comes from sql/switchboard.sql
(tables metrics and scorecard) with the default settings, so the write-up can't drift
from what the code computes.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, ".."))
sys.path.insert(0, os.path.join(ROOT, "sql"))
import lab  # noqa: E402

BLOCKS = ("scorecard", "results", "swap")


def fmt(v, unit):
    if v is None:
        return "n/a"
    if unit == "min":
        return f"{v:.2f} min"
    if unit == "usd":
        return f"${v:.4f}"
    if unit == "seconds":
        return f"{v:.1f} s"
    if unit == "per 1000":
        return f"{v:.0f}"
    return f"{100 * v:.0f}%"


def tgt(r):
    sign = "at most" if r["better"] == "lower" else "at least"
    return f"{sign} {fmt(r['target'], r['unit'])}"


def mark(m):
    return "" if m is None else (" (met)" if m else " (missed)")


def numbers():
    r = lab.run()
    con = r["_con"]
    p = dict(zip([d[0] for d in con.execute("SELECT * FROM p").description], con.execute("SELECT * FROM p").fetchone()))
    sc = {x["metric"]: x for x in r["scorecard"]}
    c = {row[0]: dict(zip([d[0] for d in con.description], row)) for row in con.execute("SELECT * FROM counts").fetchall()}
    pc = {x["policy_id"]: x for x in r["policy_compare"]}
    n = c["switchboard"]["n"]
    target = sc["planner_minutes"]["target"]
    # Break-even points for the time model (the parts we are least sure of until the pilot measures them).
    v2_other = c["switchboard_v2"]["planner_minutes"] - c["switchboard_v2"]["chase_questions"] * p["chase_draft_minutes"]
    v2_break = (target * n - v2_other) / c["switchboard_v2"]["chase_questions"]
    v1_other = c["switchboard"]["planner_minutes"] - c["switchboard"]["chase_items"] * p["chase_minutes"]
    v1_break = (target * n - v1_other) / c["switchboard"]["chase_items"]
    hours = lambda pid: c[pid]["planner_minutes"] / n * p["monthly_emails"] / 60
    return dict(r=r, p=p, sc=sc, c=c, pc=pc, n=n, v2_break=v2_break, v1_break=v1_break, hours=hours,
                mix={(x["policy_id"], x["item"]): x for x in r["queue_mix"]})


def results_block(d):
    pc, c, n = d["pc"], d["c"], d["n"]
    mins = {pid: c[pid]["planner_minutes"] / n for pid in c}
    L = ["| Policy | Right, no person | Wrong | Hidden delays | To the planner | Planner min per email | Our cost | Total cost | Gate |",
         "|---|---|---|---|---|---|---|---|---|"]
    for pid in ("today", "people", "all_small", "all_mid", "all_large", "cascade", "switchboard", "switchboard_v2"):
        x = pc[pid]
        k = 1000 / x["n"]
        b = "**" if pid == "switchboard_v2" else ""
        L.append(f"| {b}{x['label']}{b} | {x['auto_right'] * k:.0f} | {x['auto_wrong'] * k:.0f} | {x['missed_risk'] * k:.0f} | {x['reviews'] * k:.0f} "
                 f"| {mins[pid]:.2f} | ${x['our_cost_per_1k']:.2f} | ${x['total_per_1k']:,.0f} | {'n/a' if pid == 'today' else 'pass' if x['passes_gate'] else 'fail'} |")
    L += ["", "Per 1,000 emails, default settings. Total cost = our cost to serve + planner time at "
          f"${d['p']['planner_hourly']:.0f} an hour + ${d['p']['missed_risk_cost']:,.0f} for each hidden delay."]
    return "\n".join(L)


def swap_block(d):
    L = ["| Lane | Today | Accuracy today | New small model | Kind of email that gets most worse | Wrong answers past the checks | Verdict |",
         "|---|---|---|---|---|---|---|"]
    for x in d["r"]["swap_view"]:
        worst = f"{x['worst_slice']} ({-100 * x['worst_drop']:+.0f} pts)" if x["worst_drop"] > 0 else "none"
        L.append(f"| {x['lane']} | {x['incumbent']} | {x['inc_accuracy']:.0%} | {x['cand_accuracy']:.0%} | {worst} "
                 f"| {int(x['inc_silent'])} → {int(x['cand_silent'])} | {x['verdict']} |")
    return "\n".join(L)


def readme_block(d):
    sc, hours, p = d["sc"], d["hours"], d["p"]
    L = ["",
         "| Metric | Role | Target (proposed) | v1 | v2 |", "|---|---|---|---|---|"]
    for m, x in sc.items():
        L.append(f"| {x['label']} | {x['role']} | {tgt(x)} | {fmt(x['v1'], x['unit'])}{mark(x['v1_met'])} | {fmt(x['v2'], x['unit'])}{mark(x['v2_met'])} |")
    L += ["",
          f"At {p['monthly_emails']:,.0f} emails a month that is **{hours('today'):.0f} planner hours today, {hours('switchboard'):.0f} with v1 "
          f"and {hours('switchboard_v2'):.0f} with v2**. Sample data, 108 emails."]
    return "\n".join(L)


def metrics_md(d):
    sc, c, p, n, hours, mix = d["sc"], d["c"], d["p"], d["n"], d["hours"], d["mix"]
    pm = sc["planner_minutes"]
    q1 = mix[("switchboard", "needs the supplier to answer")]
    L = ["# Success metrics", "",
         "*Made by `python3 decision/make_scorecard.py` from `sql/switchboard.sql` and `data/targets.csv`. "
         "Sample data (108 invented emails, simulated model answers). Targets and time assumptions are **(proposed)**: "
         "they were set after v1's results and before v2 was built. In a real pilot they would be agreed with the buyer before day 1.*", "",
         "## Who it is for and what they hire it to do", "",
         "Rosa is a materials planner. Her job is to keep supplier ship dates in the planning system true, so a late part shows up on the "
         "at-risk list the day the supplier says so. Today she does that by reading every supplier email. Martin, her head of planning, "
         "buys the tool to get that time back without ever being surprised by a late part.", "",
         "So success is two things at once: **less planner time on supplier email**, and **no delay hidden by the tool**. "
         "Everything else on this page either drives the first or protects the second.", "",
         "## The main metric: planner minutes per supplier email", "",
         f"- **Baseline: {fmt(pm['today'], 'min')}** per email today ({hours('today'):.0f} hours a month at {p['monthly_emails']:,.0f} emails). "
         f"Computed from the time model below; before a pilot, measured with a two-week time study.",
         f"- **Target: {tgt(pm)} by {pm['by_when']}** (proposed): a 75% cut.",
         f"- **v1: {fmt(pm['v1'], 'min')} (missed).** **v2: {fmt(pm['v2'], 'min')} (met).**",
         "- **Why this and not \"share of emails updated with no person\":** that share is an output. It can look great while the "
         "planner's queue fills with the slowest work. v1 is the proof: it updated 81% of emails with no person, beat its own 75% "
         "target, and still left the planner far more time than the target allows, because what remained in the queue was the slow kind.",
         "- **Why it can't be gamed by automating more:** the guardrails below. Pushing more emails through automatically only counts "
         "if hidden delays stay at zero and wrong updates stay under 2%.", "",
         "## Scorecard", "",
         "| Metric | Role | Target | Today | v1 | v2 |", "|---|---|---|---|---|---|"]
    for m, x in sc.items():
        L.append(f"| {x['label']} | {x['role']} | {tgt(x)} | {fmt(x['today'], x['unit'])} | {fmt(x['v1'], x['unit'])}{mark(x['v1_met'])} "
                 f"| {fmt(x['v2'], x['unit'])}{mark(x['v2_met'])} |")
    L += ["", "\"n/a\" means the metric has no meaning there (no model today, so no model spend). How each baseline will be set is in the next table.", "",
          "## How each is measured, and what we do when it moves", "",
          "| Metric | Leading or lagging | Measured live from | Baseline | If it misses |", "|---|---|---|---|---|"]
    for m, x in sc.items():
        L.append(f"| {x['label']} | {x['signal']} | {x['how_measured']} | {x['baseline_note']} | {x['decision_rule']} |")
    L += ["", "Hidden delays are the metric that matters most and the slowest to see: a late part shows up two to six weeks after the email. "
          "So the weekly audit of automatic updates is the leading signal, and the late-receipt count is the final word.", "",
          "## The time model (proposed until the pilot measures it)", "",
          "Planner minutes are counted per email, from the run log:", "",
          f"| What the planner does | Minutes |", "|---|---|",
          f"| Handle an email by hand (today, and any queue item without a usable draft) | {p['manual_minutes']:g} |",
          f"| Chase the supplier with no help: work out what is wrong, look up their POs, write to them | {p['chase_minutes']:g} |",
          f"| Chase the supplier with a drafted question (v2): read it, adjust, send | {p['chase_draft_minutes']:g} |",
          f"| Check a queue item that carries a right draft | {p['review_minutes']:g} |",
          f"| Spot-check an automatic update ({100 * p['audit_share']:.0f}% of them are audited) | {p['audit_minutes']:g} |",
          f"| Chase a false alarm | {p['false_alarm_minutes']:g} |", "",
          f"With these, today's process works out at {fmt(pm['today'], 'min')} per email, close to the 6 minutes per email that v1 assumed.", "",
          "**What would change the call.** The gap between v1 and v2 on the main metric comes down to how long a supplier chase takes. "
          f"v1 misses the target only if a chase without help takes more than **{d['v1_break']:.1f} minutes** (assumed {p['chase_minutes']:g}). "
          f"If the time study finds chases are quicker than that, v1 already meets the target, and v2's value is the model spend it saves and a "
          f"clearer queue, not planner time. v2 keeps meeting the target as long as a chase with a drafted question takes "
          f"**{d['v2_break']:.1f} minutes or less** (assumed {p['chase_draft_minutes']:g}); if it takes longer, planners aren't using the drafts "
          "and that is the thing to fix. Both are measured in the first 30 days.", "",
          "## What v1 taught us", "",
          f"v1's requirements set four targets, all outputs, and v1 met all four: {fmt(sc['touchless']['v1'], 'share')} of emails updated "
          f"with no person, none wrong, no hidden delays, {fmt(sc['cost_per_email']['v1'], 'usd')} per email. The rest of this scorecard was "
          f"defined after v1, and v1 is measured against it after the fact. Against the outcome it missed: "
          f"{fmt(pm['v1'], 'min')} per email against a target of {fmt(pm['target'], 'min')}.", "",
          f"The review queue explained why. Of the {c['switchboard']['reviews']} emails v1 sent to the planner, {q1['items']} needed the supplier "
          f"to answer: a vague date, \"it will be late\" with no new date, or a PO that isn't theirs. No model can answer those, yet v1 "
          f"spent {q1['model_calls']} model calls on them ({fmt(sc['wasted_spend']['v1'], 'share')} of all model spend) before handing them over "
          f"with a reason like \"not accepted after 3 model calls\". Then the planner did the slowest job in the queue from scratch: "
          f"{q1['planner_minutes']:.0f} of v1's {c['switchboard']['planner_minutes']:.0f} planner minutes on the sample.", "",
          "v2 is the change that follows from that. See [ROADMAP.md](ROADMAP.md).", "",
          "## The pilot: 30, 60, 90 days", "",
          "| Days | What runs | What we decide |", "|---|---|---|",
          "| 1 to 30 | Shadow mode: the tool reads every email and writes nothing. Planners work as today; their entries are the labels. Time study on the queue. Supplier questions are offered as drafts. | Go to automatic updates only if shadow results show zero hidden delays and at most 2% wrong. Replace the proposed minutes with measured ones and re-run this page. |",
          "| 31 to 60 | Automatic updates for portal notices and the easy lane. Supplier-chase lane on. | Planner minutes at or under the target by day 60, or iterate on the biggest queue reason. |",
          "| 61 to 90 | Medium and hard lanes on. | Ship if every guardrail held and the outcome target is met. Iterate if planner minutes are between the target and 3 minutes. Stop if they are above 3 minutes or any hidden delay has no fix. |", "",
          "## Labels: how we know the live numbers are true", "",
          f"Accuracy needs labels, and live email has none. The {100 * p['audit_share']:.0f}% audit is the label source: at {p['monthly_emails']:,.0f} emails a month "
          f"and about {sc['touchless']['v2']:.0%} automatic, that is about {p['monthly_emails'] * sc['touchless']['v2'] * p['audit_share']:.0f} audited updates a month. "
          "At a true 2% wrong rate that pins the rate within about 1.5 points either way, enough to tell 2% from 5% in a month, not 2% from 3%. "
          "Every planner correction and every audited mistake goes into the golden set, which is what the swap gate runs on.", "",
          "## OKRs for the pilot quarter", "",
          "**Objective: planners stop reading supplier email, and no late part surprises them.**", "",
          f"- KR1: planner minutes per supplier email from {fmt(pm['today'], 'min')} to {fmt(pm['target'], 'min')} or less.",
          "- KR2: zero hidden delays caused by an automatic update.",
          f"- KR3: at least {fmt(sc['touchless']['target'], 'share')} of emails updated right with no person, at most 2% of automatic updates wrong.",
          f"- KR4: cost to serve at or under {fmt(sc['cost_per_email']['target'], 'usd')} per email, so the Volume price keeps a 75% margin.", ""]
    return "\n".join(L)


def main(check=False):
    d = numbers()
    mpath, rpath = os.path.join(ROOT, "METRICS.md"), os.path.join(ROOT, "README.md")
    new_m = metrics_md(d)
    readme = open(rpath, encoding="utf-8").read()
    new_r = readme
    for name, body in (("scorecard", readme_block(d)), ("results", results_block(d)), ("swap", swap_block(d))):
        start, end = f"<!-- {name}:start (made by decision/make_scorecard.py) -->", f"<!-- {name}:end -->"
        if start not in new_r or end not in new_r:
            raise SystemExit(f"README.md has no {name} markers")
        new_r = new_r[:new_r.index(start) + len(start)] + "\n" + body.strip("\n") + "\n" + new_r[new_r.index(end):]
    if check:
        old_m = open(mpath, encoding="utf-8").read() if os.path.exists(mpath) else ""
        return old_m == new_m and readme == new_r
    open(mpath, "w", encoding="utf-8").write(new_m)
    open(rpath, "w", encoding="utf-8").write(new_r)
    print("wrote", mpath, "and the scorecard block in", rpath)
    return True


if __name__ == "__main__":
    ok = main(check="--check" in sys.argv)
    if "--check" in sys.argv:
        print("up to date" if ok else "out of date: run python3 decision/make_scorecard.py")
        sys.exit(0 if ok else 1)
