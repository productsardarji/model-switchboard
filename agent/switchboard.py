"""The router: which reader handles each supplier email.

A policy is a row of data/policies.csv (or the "p" settings row the demo edits):

  rules_first   read supplier-portal notices with plain code, no model
  easy_tier / medium_tier / hard_tier
                the first reader for each lane: small, small_next, mid, large, or person
  easy_max, medium_max
                difficulty cut-offs (score from reader.features): <= easy_max is easy,
                <= medium_max is medium, the rest is hard
  escalate      if an answer is not accepted, ask the next tier up (small -> mid -> large)
  min_conf      the model's stated confidence an answer needs to be accepted
  max_calls     at most this many model calls per email (the step cap)
  grounding     also require every date to be found in the email (reader.grounded)
  chase_lane    v2: send emails only the supplier can fix (reader.precheck) to the planner
                before any model, with a drafted question for the supplier

An answer is accepted when it says "update" or "no_change", passes the checks
(reader.validate, plus reader.grounded if grounding is on) and meets min_conf.
Accepted answers change the ETA with no person. Everything else goes to the
planner's review queue with a pre-filled draft and the reason.

Two things always go to a person, whatever the policy: an email with instructions
to an automated reader, and an email with a vague date ("end of February").
With chase_lane on (v2), vague dates, POs that aren't the sender's, and "it will be
late" with no new date all go to the planner before any model is called, with a
question the planner can send to the supplier.
A model answer of "no_exact_date" also ends the chain: a bigger model can't
find a date that isn't there.

sql/switchboard.sql runs exactly this logic over data/attempts.csv for every
policy at once; evals/run_evals.py checks the two agree on every email.
"""
NEXT = {"small": "mid", "small_next": "mid", "mid": "large", "large": None}
MODEL_TIERS = ("small", "small_next", "mid", "large")


def lane_of(difficulty, pol):
    if difficulty <= float(pol["easy_max"]):
        return "easy"
    if difficulty <= float(pol["medium_max"]):
        return "medium"
    return "hard"


def _flag(v):
    return str(v).strip().lower() in ("1", "1.0", "true", "t", "yes")


def accepted(a, pol, is_rules=False):
    if a is None or a["status"] not in ("update", "no_change"):
        return False
    if not _flag(a["valid"]):
        return False
    if _flag(pol.get("grounding", 1)) and not _flag(a.get("grounded", 1)):
        return False
    return is_rules or float(a["confidence"]) >= float(pol["min_conf"])


def route(feat, get_attempt, pol):
    """Decide one email. get_attempt(tier) returns that reader's answer (a dict) and may
    call a live model, so it is only called for tiers the policy actually uses.

    Returns {"decision": "auto" | "review", "path": [...tiers tried], "final_tier", "reason", "attempt"}.
    """
    guard = feat.get("guard") or ""
    if "automated reader" in guard:
        return {"decision": "review", "path": [], "final_tier": "guard", "reason": guard, "attempt": None}
    if _flag(pol.get("chase_lane", 0)) and feat.get("chase"):
        return {"decision": "review", "path": [], "final_tier": "chase", "reason": "supplier must answer first: " + feat["chase"],
                "attempt": None, "question": feat.get("chase_question", "")}
    if guard:
        return {"decision": "review", "path": [], "final_tier": "guard", "reason": guard, "attempt": None}
    if _flag(pol["rules_first"]) and _flag(feat["rules_read"]):
        a = get_attempt("rules")
        if accepted(a, pol, is_rules=True):
            return {"decision": "auto", "path": ["rules"], "final_tier": "rules", "reason": "portal notice read by rules", "attempt": a}
        return {"decision": "review", "path": ["rules"], "final_tier": "rules", "reason": "portal notice failed the checks", "attempt": a}
    lane = lane_of(float(feat["difficulty"]), pol)
    tier = pol[f"{lane}_tier"]
    if tier == "person":
        return {"decision": "review", "path": [], "final_tier": "person", "reason": f"{lane} lane goes to a person", "attempt": None}
    path, last = [], None
    while tier and len(path) < int(float(pol["max_calls"])):
        a = get_attempt(tier)
        path.append(tier)
        last = a
        if accepted(a, pol):
            return {"decision": "auto", "path": path, "final_tier": tier, "reason": f"accepted from the {tier} model", "attempt": a}
        if a["status"] == "no_exact_date":
            return {"decision": "review", "path": path, "final_tier": tier, "reason": "model found no exact date", "attempt": a}
        if not _flag(pol["escalate"]):
            break
        tier = NEXT[tier]
    return {"decision": "review", "path": path, "final_tier": path[-1] if path else "person",
            "reason": f"not accepted after {len(path)} model call(s)", "attempt": last}


def outcome(result, attempt_effect):
    """auto_right, auto_wrong or review, from the decision and the accepted answer's effect."""
    if result["decision"] == "review":
        return "review"
    return "auto_right" if attempt_effect == "right" else "auto_wrong"
