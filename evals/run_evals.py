"""Run every eval check and write evals/results.csv and evals/RESULTS.md.

  python3 evals/run_evals.py

Three kinds of check:
  SQL checks       evals/checks.sql, run after sql/switchboard.sql (the demo runs the same file)
  what-if checks   change one setting and check the results move the right way
  Python checks    the Python router agrees with the SQL router on every email and policy,
                   the rules reader parses every portal notice exactly, the guards fire,
                   and every right answer passes the grounding check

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
                 f"| ${r['model_per_1k'] + r['infra_per_1k']:.2f} | ${r['total_per_1k']:,.0f} | {'pass' if r['passes_gate'] else 'fail'} |")
    L += ["", "## Switchboard lanes", "", "| Lane | First reader | Emails | Auto | Escalated | Wrong |", "|---|---|---|---|---|---|"]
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
