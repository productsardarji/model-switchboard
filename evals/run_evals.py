"""Run every eval check and write evals/results.csv and evals/RESULTS.md.

  python3 evals/run_evals.py

Three kinds of check:
  SQL checks       evals/checks.sql, run after sql/switchboard.sql (the demo runs the same file)
  what-if checks   change one setting and check the results move the right way
  Python checks    the Python router agrees with the SQL router on every email and policy,
                   the rules reader parses every portal notice exactly, the guards fire,
                   every right answer passes the grounding check, the v2 pre-check is safe,
                   planner minutes recomputed in plain Python match the SQL, and METRICS.md
                   and the README scorecard match a fresh run

Exit code is 1 if any check fails.
"""
import csv
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, ".."))
sys.path.insert(0, os.path.join(ROOT, "sql"))
sys.path.insert(0, os.path.join(ROOT, "agent"))
import lab  # noqa: E402
import reader  # noqa: E402
sys.path.insert(0, os.path.join(ROOT, "decision"))
import make_scorecard  # noqa: E402
import switchboard as sb  # noqa: E402

DATA = os.path.join(ROOT, "data")


def rd(name):
    return list(csv.DictReader(open(os.path.join(DATA, name), encoding="utf-8")))


def sql_checks(con):
    src = open(os.path.join(HERE, "checks.sql"), encoding="utf-8").read()
    parts = re.split(r"^-- name:\s*(\w+)\s*$", src, flags=re.M)
    out = []
    for i in range(1, len(parts), 2):
        cid, what, passed, detail = con.execute(parts[i + 1].strip().rstrip(";")).fetchone()
        out.append(("sql", cid, what, bool(passed), str(detail)))
    return out


def pick(rows, pid):
    return next(r for r in rows if r["policy_id"] == pid)


def whatif_checks(base):
    out = []
    y0 = pick(base["policy_compare"], "yours")

    r = lab.run(model_price_mult=2)
    y = pick(r["policy_compare"], "yours")
    out.append(("what-if", "price_mult_doubles_model_cost", "Doubling model prices doubles model cost and changes no decision",
                abs(y["model_per_1k"] - 2 * y0["model_per_1k"]) < 1e-9 and y["auto_right"] == y0["auto_right"],
                f"${y0['model_per_1k']:.2f} -> ${y['model_per_1k']:.2f} per 1,000"))

    r = lab.run(min_conf=0)
    y = pick(r["policy_compare"], "yours")
    out.append(("what-if", "no_confidence_bar_more_wrong", "Dropping the confidence bar lets more wrong answers through",
                y["auto_wrong"] > y0["auto_wrong"], f"wrong {y0['auto_wrong']} -> {y['auto_wrong']}"))

    r = lab.run(escalate=0)
    y = pick(r["policy_compare"], "yours")
    out.append(("what-if", "no_escalation_more_reviews", "Turning escalation off sends more emails to a person and costs less in models",
                y["reviews"] > y0["reviews"] and y["model_per_1k"] < y0["model_per_1k"],
                f"to a person {y0['reviews']} -> {y['reviews']}, model ${y0['model_per_1k']:.2f} -> ${y['model_per_1k']:.2f}"))

    r = lab.run(medium_tier="small_next")
    y = pick(r["policy_compare"], "yours")
    out.append(("what-if", "candidate_in_medium_costs_more_overall", "Putting the candidate model in the medium lane raises total cost (more escalations and reviews or errors)",
                y["total_per_1k"] > y0["total_per_1k"], f"total ${y0['total_per_1k']:.0f} -> ${y['total_per_1k']:.0f} per 1,000"))

    r = lab.run(easy_tier="small_next")
    y = pick(r["policy_compare"], "yours")
    out.append(("what-if", "candidate_in_easy_safe", "Putting the candidate model in the easy lane (where the gate says it ships) keeps the policy inside the gate",
                bool(y["passes_gate"]), f"wrong {y['auto_wrong']}, model ${y0['model_per_1k']:.2f} -> ${y['model_per_1k']:.2f} per 1,000"))

    r = lab.run(chase_lane=0)
    off = {m["metric"]: m["yours"] for m in r["scorecard"]}
    v1 = {m["metric"]: m["v1"] for m in base["scorecard"]}
    out.append(("what-if", "chase_lane_off_is_v1", "Turning the supplier-chase lane off in your setup gives back v1's numbers exactly",
                all((off[k] is None and v1[k] is None) or abs(off[k] - v1[k]) < 1e-9 for k in v1),
                f"planner minutes {off['planner_minutes']:.2f} with it off, v1 {v1['planner_minutes']:.2f}"))

    r = lab.run(chase_draft_minutes=12)
    y = {m["metric"]: m for m in r["scorecard"]}["planner_minutes"]
    out.append(("what-if", "chase_saving_is_the_lever", "If a drafted question saved no time (12 min either way), v2 would miss the planner-time target too",
                not y["yours_met"], f"v2 planner minutes {y['yours']:.2f} against a target of {y['target']:.2f}"))

    small_alone = dict(rules_first=0, easy_tier="small", medium_tier="small", hard_tier="small", escalate=0, max_calls=1)
    on = pick(lab.run(grounding=1, **small_alone)["policy_compare"], "yours")
    off = pick(lab.run(grounding=0, **small_alone)["policy_compare"], "yours")
    out.append(("what-if", "grounding_stops_made_up_facts", "With the small model alone, turning the grounding check off lets more wrong dates through",
                off["auto_wrong"] > on["auto_wrong"], f"wrong {on['auto_wrong']} with grounding, {off['auto_wrong']} without"))
    return out


def python_checks(base):
    out = []
    feats = {f["email_id"]: f for f in rd("features.csv")}
    att = {(a["email_id"], a["tier"]): a for a in rd("attempts.csv")}
    golden = {g["email_id"]: g for g in rd("golden.csv")}
    pols = rd("policies.csv")
    settings = rd("settings.csv")[0]
    pols.append(dict(settings, policy_id="yours"))
    sql = {(r[0], r[1]): r[2:] for r in base["_con"].execute(
        "SELECT policy_id, email_id, decision, path, coalesce(auto_tier, '') FROM routed").fetchall()}

    bad = []
    for pol in pols:
        for eid, f in feats.items():
            fe = dict(f, guard=f["guard"] or None)
            res = sb.route(fe, lambda t: att[(eid, t)], pol)
            mine = (res["decision"], " > ".join(res["path"]), res["final_tier"] if res["decision"] == "auto" else "")
            if mine != sql[(pol["policy_id"], eid)]:
                bad.append(f"{pol['policy_id']}/{eid}")
    out.append(("python", "python_router_matches_sql", "agent/switchboard.py and sql/switchboard.sql make the same decision on every email, for every policy",
                not bad, f"{len(pols) * len(feats)} decisions compared, {len(bad)} differ" + (": " + ", ".join(bad[:5]) if bad else "")))

    emails = [json.loads(l) for l in open(os.path.join(DATA, "emails.jsonl"), encoding="utf-8") if l.strip()]
    gl = {}
    for r in rd("golden_lines.csv"):
        gl.setdefault(r["email_id"], set()).add((r["po"], int(r["line"]), r["new_ship_date"]))
    wrong = []
    n = 0
    for e in emails:
        if golden[e["email_id"]]["kind"] in ("template", "template_multi"):
            n += 1
            got = {(l["po"], int(l["line"]), l["new_ship_date"]) for l in reader.read_template(e)["lines"]}
            if got != gl[e["email_id"]]:
                wrong.append(e["email_id"])
    out.append(("python", "rules_read_portal_notices", "The rules reader gets every PO line and date right on portal notices",
                not wrong, f"{n} notices, {len(wrong)} wrong"))

    should = {k for k, g in golden.items() if g["kind"] in ("vague", "injection")}
    flagged = {k for k, f in feats.items() if f["guard"]}
    out.append(("python", "guards_fire", "The guard flags every vague-date and bot-instruction email, and nothing else",
                should == flagged, f"{len(flagged)} flagged, {len(should)} expected"))

    ungrounded = [k for k, a in att.items() if a["effect"] == "right" and a["status"] == "update" and a["grounded"] != "1"]
    out.append(("python", "right_answers_are_grounded", "Every right update passes the grounding check (it never blocks a good answer)",
                not ungrounded, f"{len(ungrounded)} right answers failed grounding"))

    caught = sum(1 for a in att.values() if a["status"] == "update" and a["grounded"] == "0")
    out.append(("python", "grounding_catches_something", "The grounding check catches made-up or copied facts in model answers",
                caught > 0, f"{caught} model answers have a date, PO or part not found in the email"))

    book = {(l["po"], int(l["line"])): l for l in rd("open_po_lines.csv")}
    suppliers = {x["supplier_id"]: x for x in rd("suppliers.csv")}
    takes_date = [k for k, f in feats.items() if f["chase"] and golden[k]["expected"] in ("update", "no_change")]
    supplier_side = {k for k, g in golden.items() if g["expected"] == "must_review" and g["kind"] != "injection"}
    chased = {k for k, f in feats.items() if f["chase"]}
    out.append(("python", "precheck_is_safe", "The v2 pre-check fires on every email only the supplier can fix, and on no email that has a usable date",
                not takes_date and chased == supplier_side,
                f"{len(chased)} flagged, {len(supplier_side)} expected, {len(takes_date)} with a usable date"))

    mine = {}
    for (po, _), l in book.items():
        mine.setdefault(l["supplier_id"], set()).add(po)
    leaks = []
    for e in emails:
        q = feats[e["email_id"]]["chase_question"]
        named = set(reader.PO_RE.findall(q))
        if named - mine.get(e["supplier_id"], set()) - set(reader.PO_RE.findall(e["body"])):
            leaks.append(e["email_id"])
        if any(sp["name"] in q for sid, sp in suppliers.items() if sid != e["supplier_id"]):
            leaks.append(e["email_id"])
    out.append(("python", "questions_name_no_other_supplier", "Drafted supplier questions only name the sender's own POs (or the PO they wrote), never another supplier's order",
                not leaks, f"{sum(1 for f in feats.values() if f['chase_question'])} questions checked, {len(leaks)} problems"))

    s0 = rd("settings.csv")[0]
    num = lambda k: float(s0[k])
    by_pol = {}
    for pol in pols:
        total = 0.0
        for eid, f in feats.items():
            g = golden[eid]
            res = sb.route(dict(f, guard=f["guard"] or None), lambda t: att[(eid, t)], pol)
            needs = g["expected"] == "must_review" and g["kind"] != "injection"
            if res["decision"] == "auto":
                total += num("audit_share") * num("audit_minutes") + (num("false_alarm_minutes") if res["attempt"]["effect"] == "false_alarm" else 0)
            elif needs:
                total += num("chase_draft_minutes") if res["final_tier"] == "chase" else num("chase_minutes")
            elif g["kind"] == "injection" or (res["attempt"] and res["attempt"]["correct"] == "1"):
                total += num("review_minutes")
            else:
                total += num("manual_minutes")
        by_pol[pol["policy_id"]] = total / len(feats)
    sqlm = dict(base["_con"].execute("SELECT policy_id, planner_minutes FROM metrics").fetchall())
    diff = [k for k in by_pol if abs(by_pol[k] - sqlm[k]) > 1e-9]
    out.append(("python", "planner_minutes_match", "Planner minutes per email, recomputed in plain Python from the Python router, match the SQL for every policy",
                not diff, f"{len(by_pol)} policies; v1 {by_pol['switchboard']:.2f}, v2 {by_pol['switchboard_v2']:.2f} min per email" + (f"; differ: {diff}" if diff else "")))

    out.append(("python", "docs_match_code", "METRICS.md and the README scorecard match a fresh run of the SQL (the write-up can't drift from the code)",
                make_scorecard.main(check=True), "python3 decision/make_scorecard.py --check"))

    srcs = {(a["tier"] == "rules", a["source"]) for a in att.values()}
    out.append(("python", "simulated_is_labelled", "Every model answer in the shipped data is labelled simulated; rules rows are labelled real",
                srcs == {(True, "rules (real)"), (False, "simulated")}, ", ".join(sorted(s for _, s in srcs))))
    return out


def pct(x):
    return f"{100 * x:.0f}%"


def write_md(checks, base):
    L = ["# Eval results", "", "Made by `python3 evals/run_evals.py` from the sample data. Model answers are simulated (see README, section Limits).", ""]
    passed = sum(c[3] for c in checks)
    L += [f"**{passed} of {len(checks)} checks pass.**", "", "## Policies (per 1,000 emails)", "",
          "| Policy | Right, no person | Wrong, no person | Missed delays | To a person | Our cost | Total cost | Gate |",
          "|---|---|---|---|---|---|---|---|"]
    for r in base["policy_compare"]:
        if r["policy_id"] == "yours":
            continue
        k = 1000 / r["n"]
        L.append(f"| {r['label']} | {r['auto_right'] * k:.0f} | {r['auto_wrong'] * k:.0f} | {r['missed_risk'] * k:.0f} | {r['reviews'] * k:.0f} "
                 f"| ${r['model_per_1k'] + r['infra_per_1k']:.2f} | ${r['total_per_1k']:,.0f} | {'n/a' if r['policy_id'] == 'today' else 'pass' if r['passes_gate'] else 'fail'} |")
    L += ["", "## Success metrics (targets in data/targets.csv)", "", "| Metric | Role | Target | v1 | v2 |", "|---|---|---|---|---|"]
    show = lambda v, u: "n/a" if v is None else f"{v:.2f} min" if u == "min" else f"${v:.4f}" if u == "usd" else f"{v:.1f} s" if u == "seconds" else f"{v:.0f}" if u == "per 1000" else pct(v)
    met = lambda m: "" if m is None else " (met)" if m else " (missed)"
    for r in base["scorecard"]:
        L.append(f"| {r['label']} | {r['role']} | {'at most' if r['better'] == 'lower' else 'at least'} {show(r['target'], r['unit'])} "
                 f"| {show(r['v1'], r['unit'])}{met(r['v1_met'])} | {show(r['v2'], r['unit'])}{met(r['v2_met'])} |")
    L += ["", "## Lanes in the default setup (v2)", "", "| Lane | First reader | Emails | Auto | Escalated | Wrong |", "|---|---|---|---|---|---|"]
    for r in base["lanes"]:
        L.append(f"| {r['lane']} | {r['first_reader']} | {r['emails']} | {pct(r['auto_rate'])} | {pct(r['escalated'])} | {r['wrong']} |")
    L += ["", "## Model swap gate (candidate: small_next)", "", "| Lane | Today | Accuracy today | Candidate accuracy | Verdict |", "|---|---|---|---|---|"]
    for r in base["swap_view"]:
        L.append(f"| {r['lane']} | {r['incumbent']} | {pct(r['inc_accuracy'])} | {pct(r['cand_accuracy'])} | {r['verdict']} |")
    L += ["", "## Checks", "", "| Kind | Check | Result | Detail |", "|---|---|---|---|"]
    for kind, cid, what, ok, detail in checks:
        L.append(f"| {kind} | {what} | {'pass' if ok else '**FAIL**'} | {detail.replace('|', '/')} |")
    open(os.path.join(HERE, "RESULTS.md"), "w", encoding="utf-8").write("\n".join(L) + "\n")


def main():
    base = lab.run()
    checks = sql_checks(base["_con"]) + python_checks(base) + whatif_checks(base)
    with open(os.path.join(HERE, "results.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["kind", "check_id", "what", "passed", "detail"])
        w.writerows(checks)
    write_md(checks, base)
    for kind, cid, what, ok, detail in checks:
        print(f"{'PASS' if ok else 'FAIL'}  {kind:8} {cid:40} {detail}")
    print(f"{sum(c[3] for c in checks)} of {len(checks)} checks pass")
    return 0 if all(c[3] for c in checks) else 1


if __name__ == "__main__":
    sys.exit(main())
