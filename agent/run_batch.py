"""Run every sample email through every reader and write the attempt log.

  python3 agent/run_batch.py            # writes data/features.csv and data/attempts.csv
  python3 agent/run_batch.py --live     # real models for the default policy -> data/runs_live.csv

data/features.csv   what the router knows about each email: the difficulty signals,
                    the score, any guard reason, and whether the rules can read it.
data/attempts.csv   one row per email and reader (rules, small, small_next, mid, large):
                    the answer, whether it passes the checks, whether its dates are
                    found in the email, the stated confidence, whether it is right,
                    what it would do to the at-risk list if applied, tokens and latency.

Every model row in the shipped file is simulated (see agent/llm.py). The rules
rows, the checks, the grounding test, the scoring and the at-risk effect are real code.
The router (agent/switchboard.py and sql/switchboard.sql) then decides, per policy,
which of these attempts an email actually uses.
"""
import collections
import csv
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, ".."))
DATA = os.path.join(ROOT, "data")
sys.path.insert(0, HERE)
import llm  # noqa: E402
import reader  # noqa: E402
import switchboard as sb  # noqa: E402

FEATURE_COLS = ["email_id", "supplier_id", "received", "template", "prose", "relative", "multi_po", "partial", "thread",
                "non_english", "ambiguous_date", "long", "difficulty", "guard", "rules_read", "chase", "chase_question"]
ATTEMPT_COLS = ["email_id", "tier", "status", "answer", "valid", "check_reasons", "grounded", "confidence", "correct",
                "effect", "input_tokens", "output_tokens", "latency_ms", "source"]


def load():
    rd = lambda f: list(csv.DictReader(open(os.path.join(DATA, f), encoding="utf-8")))
    emails = [json.loads(l) for l in open(os.path.join(DATA, "emails.jsonl"), encoding="utf-8") if l.strip()]
    golden = {g["email_id"]: g for g in rd("golden.csv")}
    gl = collections.defaultdict(list)
    for g in rd("golden_lines.csv"):
        gl[g["email_id"]].append(g)
    pol_lines = rd("open_po_lines.csv")
    book = {(l["po"], int(l["line"])): l for l in pol_lines}
    suppliers = {s["supplier_id"]: s for s in rd("suppliers.csv")}
    assumptions = {a["tier"]: a for a in rd("assumptions.csv")}
    prices = {p["tier"]: p for p in rd("model_prices.csv")}
    policies = rd("policies.csv")
    return emails, golden, gl, pol_lines, book, suppliers, assumptions, prices, policies


def answer_text(a):
    if a["status"] != "update":
        return a["status"].replace("_", " ")
    return "; ".join(f"PO {l['po']}/{l['line']} -> {l['new_ship_date']}" + (f" x{l['qty_affected']}" if l.get("qty_affected") else "")
                     for l in a["lines"]) or "update, no lines"


def score(email, a, golden, gls, book):
    ok, reasons = reader.validate(email, a, book)
    gr = reader.grounded(email, a, book)
    right = reader.is_correct(a, golden, gls)
    if a["status"] not in ("update", "no_change"):
        eff = "not_applied"
    elif right and golden["expected"] != "must_review":
        eff = "right"
    else:
        # a PO that isn't this supplier's: nothing in our book really changes
        truth = [] if golden["kind"] in ("wrong_po", "template_unknown_po") else gls
        eff = reader.effect(a, truth, book)
    return ok, reasons, gr, right, eff


def features_row(email, book, suppliers):
    f = reader.features(email)
    row = {k: (int(v) if isinstance(v, bool) else v) for k, v in f.items()}
    guard = reader.guard(email)
    # v2: an email with instructions to an automated reader gets no drafted reply; it stays a guard case.
    chase = "" if "automated reader" in guard else reader.precheck(email, book)
    row.update(email_id=email["email_id"], supplier_id=email["supplier_id"], received=email["received"],
               guard=guard, rules_read=int(f["template"]), chase=chase,
               # stored on one line ("\\n" for a line break) so every CSV reader, the browser's included, reads it the same
               chase_question=reader.supplier_question(email, chase, book, suppliers[email["supplier_id"]]).replace("\n", "\\n"))
    return row


def build():
    emails, golden, gl, pol_lines, book, suppliers, assumptions, prices, _ = load()
    sims = {t: llm.SimulatedModel(t, assumptions, prices) for t in sb.MODEL_TIERS}
    feats, attempts = [], []
    for e in emails:
        g, gls = golden[e["email_id"]], gl[e["email_id"]]
        feats.append(features_row(e, book, suppliers))
        lines = [l for l in pol_lines if l["supplier_id"] == e["supplier_id"]]
        tries = []
        t = reader.read_template(e)
        if t is not None:
            t.update(input_tokens=0, output_tokens=0, latency_ms=40, source="rules (real)")
            tries.append(("rules", t))
        for tier in sb.MODEL_TIERS:
            tries.append((tier, sims[tier].read(e, suppliers[e["supplier_id"]], lines, g, gls, book)))
        for tier, a in tries:
            ok, reasons, gr, right, eff = score(e, a, g, gls, book)
            attempts.append({"email_id": e["email_id"], "tier": tier, "status": a["status"], "answer": answer_text(a),
                             "valid": int(ok), "check_reasons": "; ".join(reasons), "grounded": int(gr),
                             "confidence": a["confidence"], "correct": int(right), "effect": eff,
                             "input_tokens": a["input_tokens"], "output_tokens": a["output_tokens"],
                             "latency_ms": a["latency_ms"], "source": a["source"]})
    for name, cols, rows in (("features.csv", FEATURE_COLS, feats), ("attempts.csv", ATTEMPT_COLS, attempts)):
        with open(os.path.join(DATA, name), "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=cols)
            w.writeheader()
            w.writerows(rows)
    print(f"{len(feats)} emails, {len(attempts)} attempts -> data/features.csv, data/attempts.csv")


def live():
    """Run the default policy with real models: only the tiers the router asks for are called."""
    emails, golden, gl, pol_lines, book, suppliers, _, _, policies = load()
    pol = next(p for p in policies if p["policy_id"] == "switchboard_v2")
    models, out = {}, []
    for e in emails:
        g, gls = golden[e["email_id"]], gl[e["email_id"]]
        lines = [l for l in pol_lines if l["supplier_id"] == e["supplier_id"]]
        cache = {}

        def get(tier):
            if tier not in cache:
                if tier == "rules":
                    a = reader.read_template(e)
                else:
                    models.setdefault(tier, llm.AnthropicModel(tier))
                    a = models[tier].read(e, suppliers[e["supplier_id"]], lines)
                ok, _, gr, right, eff = score(e, a, g, gls, book)
                cache[tier] = dict(a, valid=ok, grounded=gr, correct=right, effect=eff)
            return cache[tier]
        r = sb.route(features_row(e, book, suppliers), get, pol)
        eff = r["attempt"]["effect"] if r["attempt"] else "review"
        out.append({"email_id": e["email_id"], "decision": r["decision"], "path": " > ".join(r["path"]),
                    "reason": r["reason"], "outcome": sb.outcome(r, eff),
                    "tokens": sum(cache[t].get("input_tokens", 0) + cache[t].get("output_tokens", 0) for t in cache)})
        print(out[-1])
    with open(os.path.join(DATA, "runs_live.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(out[0].keys()))
        w.writeheader()
        w.writerows(out)


if __name__ == "__main__":
    live() if "--live" in sys.argv else build()
