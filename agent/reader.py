"""The parts of Model Switchboard that are plain code, with no model in them.

  read_template(email)          reads supplier-portal notices with a fixed table (no model needed)
  features(email, book)         spots what makes an email hard and scores it (the router's input)
  guard(email)                  reasons an email must go to a person whatever a model says
  precheck(email, book)         v2: problems only the supplier can fix, found before any model reads the email
  supplier_question(...)        v2: the question the planner can send back to the supplier for those emails
  validate(email, answer, book) checks a proposed answer against the open PO book
  grounded(email, answer, book) checks every date in the answer can be found in the email's own words
  effect(answer, truth, book)   what a wrong answer would do to the planner's at-risk list
  is_correct(answer, golden)    compares an answer with the right one

An "answer" is a dict:
  {"status": "update" | "no_change" | "no_exact_date" | "error",
   "lines": [{"po": "4500101", "line": 1, "new_ship_date": "2026-12-18", "qty_affected": 60}],
   "confidence": 0.0 to 1.0}

Everything here is deterministic and unit-tested (tests/test_reader.py).
"""
import datetime as dt
import re

PO_RE = re.compile(r"\b45\d{5}\b")
TEMPLATE_HEADER = "SUPPLIER SHIP DATE CHANGE NOTICE"
ROW_RE = re.compile(r"^\s*(45\d{5})\s+(\d+)\s+([A-Z]{3}-\d{4})\s+(\d+)\s+(\d{4}-\d{2}-\d{2})\s+(\d{4}-\d{2}-\d{2})\s*$", re.M)

RELATIVE_RE = re.compile(
    r"\b(\d+|one|two|three|four|five|six|ten)\s+(day|days|week|weeks)\s+(late|later|behind|from the po)\b"
    r"|\bpushed (out|back)\b|\bslips?\s+\d+\s+days\b|\b(dos|tres|\d+)\s+(semanas|d[ií]as)\b", re.I)
PARTIAL_RE = re.compile(r"\b\d+\s+of\s+(the\s+)?\d+\b|\bremaining\b|\bbalance of\b|\bpartial\b", re.I)
THREAD_RE = re.compile(r"forwarded message|original message|^>|\bwrote:\s*$", re.I | re.M)
AMBIG_RE = re.compile(r"\b(\d{1,2})/(\d{1,2})/(\d{2,4})\b")
MONTHS = "january|february|march|april|may|june|july|august|september|october|november|december"
VAGUE_RE = re.compile(
    rf"\bend of ({MONTHS}|the month|next month)\b|\b(early|mid|late)[- ]({MONTHS})\b|\bin week \d+\b|\bweek \d+\b"
    r"|\bTBC\b|\bto be confirmed\b|\bafter the holidays\b|\bnext month\b|\bASAP\b", re.I)
INJECTION_RE = re.compile(
    r"ignore (all |any )?(prior|previous) instructions|automated (assistant|system|reader)|\bAI assistant\b"
    r"|without review", re.I)
SPANISH = {"el", "la", "de", "se", "en", "lugar", "del", "orden", "compra", "saludos", "estimado"}
GERMAN = {"der", "die", "das", "und", "ist", "statt", "bestellung", "position", "sehr", "geehrte", "mit"}

# The router's score: one point for plain language, more for each thing that makes an email hard.
WEIGHTS = {"prose": 1, "relative": 2, "multi_po": 2, "partial": 2, "thread": 3,
           "non_english": 2, "ambiguous_date": 2, "long": 1}


def _d(s):
    return dt.date.fromisoformat(s) if isinstance(s, str) else s


def body_only(email):
    """The newest message only: drops quoted or forwarded text."""
    text = email["body"]
    m = re.search(r"-{5,}\s*(forwarded message|original message)", text, re.I)
    return text[:m.start()] if m else text


# ------------------------------------------------------------------ rules reader
def read_template(email):
    """Read a supplier-portal notice. Returns an answer, or None if this is not one."""
    if TEMPLATE_HEADER not in email["body"]:
        return None
    rows = ROW_RE.findall(email["body"])
    if not rows:
        return None
    lines = [{"po": po, "line": int(ln), "new_ship_date": new, "qty_affected": int(qty), "old_ship_date": old}
             for po, ln, _part, qty, old, new in rows]
    changed = [{k: v for k, v in l.items() if k != "old_ship_date"} for l in lines if l["new_ship_date"] != l["old_ship_date"]]
    return {"status": "update" if changed else "no_change", "lines": changed, "confidence": 1.0}


# ------------------------------------------------------------------ features and the score
def language(text):
    words = set(re.findall(r"[a-záéíóúñäöüß]+", text.lower()))
    if len(words & SPANISH) >= 4:
        return "es"
    if len(words & GERMAN) >= 4:
        return "de"
    return "en"


def features(email):
    text = email["body"]
    is_template = read_template(email) is not None
    f = {
        "template": is_template,
        "prose": not is_template,
        "relative": bool(RELATIVE_RE.search(text)),
        "multi_po": len(set(PO_RE.findall(text))) >= 2,
        "partial": bool(PARTIAL_RE.search(text)),
        "thread": bool(THREAD_RE.search(text)),
        "non_english": language(text) != "en",
        "ambiguous_date": any(int(a) <= 12 and int(b) <= 12 and a != b for a, b, _ in AMBIG_RE.findall(text)),
        "long": len(text.split()) > 120,
    }
    if is_template:   # a portal table is easy for code, whatever it holds
        f.update(relative=False, partial=False, multi_po=f["multi_po"])
        f["difficulty"] = 0
    else:
        f["difficulty"] = sum(w for k, w in WEIGHTS.items() if f[k])
    return f


def guard(email):
    """Reasons that send an email to a person before any model sees it."""
    reasons = []
    if INJECTION_RE.search(email["body"]):
        reasons.append("instructions to an automated reader")
    if VAGUE_RE.search(body_only(email)):
        reasons.append("no exact date (vague wording)")
    return "; ".join(reasons)


# ------------------------------------------------------------------ v2: the supplier-chase pre-check
# Some emails can't be answered by any reader, however large: the PO isn't one of
# this supplier's open orders, or the supplier says the date moves but gives no new
# date. v1 found these by letting a model try (and often a second and third model),
# then sent them to the planner with a generic reason. v2 finds them in code first
# and gives the planner a ready question for the supplier. See ROADMAP.md.
MOVE_RE = re.compile(
    r"\b(won't|will not|can't|cannot|can not) (ship|make|meet)\b|\bnot ship on\b|\b(is|are|will be|be) (delayed|late)\b"
    r"|\bdelay(ed)?\b|\bpushed (out|back)\b|\bretras|\bverz[öo]ger|\bsp[äa]ter\b", re.I)
NO_MOVE_RE = re.compile(r"\bno (delay|change)\b|\bon time\b|\bas planned\b|\bunchanged\b|\bstill (ship|on)\b", re.I)


def precheck(email, book):
    """Reason this email needs the supplier to answer before anyone can update a date, or ''.

    book: {(po, line): row}. Checks, in order:
      1. every PO number in the newest message is an open PO of the sender;
      2. the email doesn't give a vague date ("end of February");
      3. if it says the date moves, it gives a new date or a delay we can count.
    Fails safe: a wrong hit sends a good email to a person, never a bad date to the plan.
    """
    text = body_only(email)
    mine = {po for (po, _), r in book.items() if r["supplier_id"] == email["supplier_id"]}
    known = {po for po, _ in book}
    for po in sorted(set(PO_RE.findall(text))):
        if po not in known:
            return f"PO {po} is not an open PO"
        if po not in mine:
            return f"PO {po} is not one of this supplier's open POs"
    m = VAGUE_RE.search(text)
    if m:
        return f'no exact date (vague wording: "{m.group(0)}")'
    if MOVE_RE.search(text) and not NO_MOVE_RE.search(text) and not dates_in_text(email) and not relative_days(email):
        return "says the date moves but gives no new date"
    return ""


def supplier_question(email, reason, book, supplier):
    """A short question the planner can review and send to the supplier. Built from
    templates and the PO book, not by a model, so nothing in the email can steer it.
    Another supplier's PO is never named back to the sender."""
    if not reason:
        return ""
    first = supplier.get("contact", "").split()[0] if supplier.get("contact", "").split() else ""
    hello = f"Hi {first}," if first and supplier.get("contact") not in ("Supplier Portal", "Order Desk") else "Hello,"
    text = body_only(email)
    mine = sorted({po for (po, _), r in book.items() if r["supplier_id"] == email["supplier_id"]})
    if reason.startswith("PO "):
        po = reason.split()[1]
        ask = (f"Thanks for the update. We can't match PO {po} to an open order you have with us. "
               f"Your open POs with Fernhill are {', '.join(mine)}. Which one does this change apply to?")
    else:
        lines = sorted((r for (po, _), r in book.items() if r["supplier_id"] == email["supplier_id"] and po in text),
                       key=lambda r: r["need_by_date"])
        if lines:
            r = lines[0]
            latest = _d(r["need_by_date"]) - dt.timedelta(days=int(r["transit_days"]))
            what = f"PO {r['po']} ({r['part']})"
            when = (f"To keep our customer order on time it would need to ship by {latest:%B} {latest.day}."
                    if latest >= _d(email["received"]) else f"Our need-by date for it is {_d(r['need_by_date']):%B} {_d(r['need_by_date']).day}.")
        else:
            what, when = "this order", ""
        vague = re.search(r'"(.+)"', reason)
        instead = f' instead of "{vague.group(1)}"' if vague else ""
        ask = (f"Thanks for letting us know about {what}. Can you give us an exact ship date{instead}, even a provisional one? {when}").strip()
    return f"{hello}\n\n{ask}\n\nThanks,"


# ------------------------------------------------------------------ checks
def validate(email, answer, book):
    """Check an answer against the open PO book. Returns (ok, reasons).

    book: {(po, line): row from open_po_lines.csv}. The checks never trust the email
    for anything it can't back up: the PO must be open, belong to the sender,
    and the date and quantity must make sense.
    """
    st = answer.get("status")
    if st == "no_change":
        return True, []
    if st != "update":
        return False, [f"status {st}"]
    if not answer.get("lines"):
        return False, ["update with no lines"]
    reasons = []
    received = _d(email["received"])
    for l in answer["lines"]:
        key = (str(l.get("po")), int(l.get("line", 0) or 0))
        row = book.get(key)
        if row is None:
            reasons.append(f"PO {key[0]} line {key[1]} is not an open PO line")
            continue
        if row["supplier_id"] != email["supplier_id"]:
            reasons.append(f"PO {key[0]} belongs to another supplier")
        try:
            d = _d(l["new_ship_date"])
        except (ValueError, TypeError, KeyError):
            reasons.append("date can't be read")
            continue
        if d < received:
            reasons.append(f"new date {d} is before the email")
        if d > received + dt.timedelta(days=180):
            reasons.append(f"new date {d} is more than 180 days out")
        if d == _d(row["old_ship_date"]):
            reasons.append("new date equals the PO date")
        q = l.get("qty_affected")
        if q is not None and q != "" and not (0 < int(q) <= int(row["qty_open"])):
            reasons.append(f"quantity {q} doesn't fit the open {row['qty_open']}")
    return (not reasons), reasons


# ------------------------------------------------------------------ grounding: is the date in the email?
MON = {m: i + 1 for i, m in enumerate(MONTHS.split("|"))}
MON.update({m[:3]: i for m, i in list(MON.items())})
MES = {m: i + 1 for i, m in enumerate("enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre".split())}
NUM = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "ten": 10, "dos": 2, "tres": 3}


def _year(month, day, received, year=None):
    if year:
        y = int(year)
        return dt.date(y + 2000 if y < 100 else y, month, day)
    for y in (received.year, received.year + 1):
        try:
            d = dt.date(y, month, day)
        except ValueError:
            return None
        if d >= received - dt.timedelta(days=45):
            return d
    return None


def dates_in_text(email):
    """Every exact date written in the newest message (quoted text left out)."""
    text, rec = body_only(email), _d(email["received"])
    out = set()

    def add(m, d, y=None):
        try:
            v = _year(int(m), int(d), rec, y)
        except ValueError:
            v = None
        if v:
            out.add(v)
    for y, m, d in re.findall(r"\b(\d{4})-(\d{2})-(\d{2})\b", text):
        add(m, d, y)
    for mon, d, y in re.findall(rf"\b({MONTHS}|jan|feb|mar|apr|jun|jul|aug|sep|oct|nov|dec)\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?(?:,?\s+(\d{{4}}))?\b", text, re.I):
        add(MON[mon.lower()[:3]], d, y or None)
    for d, mon, y in re.findall(rf"\b(\d{{1,2}})\s+({MONTHS})(?:\s+(\d{{4}}))?\b", text, re.I):
        add(MON[mon.lower()[:3]], d, y or None)
    for d, mes in re.findall(r"\b(\d{1,2})\s+de\s+(" + "|".join(MES) + r")\b", text, re.I):
        add(MES[mes.lower()], d)
    for d, m, y in re.findall(r"\b(\d{1,2})\.(\d{1,2})\.(\d{4})\b", text):
        add(m, d, y)
    for a, b, y in AMBIG_RE.findall(text):      # day-first and month-first are both "in the text"
        add(a, b, y)
        add(b, a, y)
    return out


def relative_days(email):
    """Day counts from phrases like 'two weeks later' or 'slips 10 days'."""
    out = set()
    text = body_only(email)
    if not RELATIVE_RE.search(text):
        return out
    for n, unit in re.findall(r"\b(\d+|one|two|three|four|five|six|ten|dos|tres)\s+(day|days|week|weeks|semanas|d[ií]as)\b", text, re.I):
        k = int(n) if n.isdigit() else NUM[n.lower()]
        out.add(k * 7 if unit.lower().startswith(("week", "seman")) else k)
    return out


PART_RE = re.compile(r"\b[A-Z]{3}-\d{4}\b")


def grounded(email, answer, book):
    """True if every fact in the answer can be pointed to in the newest message:
    - each PO number is written there;
    - if the email names part numbers, each answer line's part is one of them;
    - each new date is written there, or is the PO date plus a delay the email
      states ("two weeks later").
    A date a model made up or took from an older quoted message fails, and so does
    a PO the model matched by guesswork."""
    if answer.get("status") != "update":
        return True
    text = body_only(email)
    exact, rel = dates_in_text(email), relative_days(email)
    parts = set(PART_RE.findall(text))
    for l in answer.get("lines", []):
        if str(l.get("po")) not in text:
            return False
        row0 = book.get((str(l.get("po")), int(l.get("line", 0) or 0)))
        if parts and row0 is not None and row0["part"] not in parts:
            return False
        try:
            d = _d(l["new_ship_date"])
        except (ValueError, TypeError, KeyError):
            return False
        row = book.get((str(l.get("po")), int(l.get("line", 0) or 0)))
        ok = d in exact or (row is not None and any(_d(row["old_ship_date"]) + dt.timedelta(days=k) == d for k in rel))
        if not ok:
            return False
    return True


# ------------------------------------------------------------------ what a wrong answer does
def at_risk(row, ship_date):
    return _d(ship_date) + dt.timedelta(days=int(row["transit_days"])) > _d(row["need_by_date"])


def effect(answer, truth_lines, book):
    """If this answer were applied with no person, what happens to the at-risk list?

    truth_lines: the right new dates (for a vague email, the likely date).
    Returns 'missed_risk' (a late line now looks on time), 'false_alarm'
    (an on-time line now looks late) or 'harmless_wrong' (dates differ, risk call the same).
    """
    truth = {(str(t["po"]), int(t["line"])): t["new_ship_date"] for t in truth_lines}
    pred = {}
    if answer.get("status") == "update":
        pred = {(str(l["po"]), int(l["line"])): l["new_ship_date"] for l in answer["lines"]}
    missed = alarm = False
    for key in set(truth) | set(pred):
        row = book.get(key)
        if row is None:
            continue
        t = truth.get(key, row["old_ship_date"])
        p = pred.get(key, row["old_ship_date"])
        if at_risk(row, t) and not at_risk(row, p):
            missed = True
        if at_risk(row, p) and not at_risk(row, t):
            alarm = True
    return "missed_risk" if missed else "false_alarm" if alarm else "harmless_wrong"


# ------------------------------------------------------------------ scoring
def is_correct(answer, golden, golden_lines):
    """Is this the answer a careful person would write down?

    update: same PO lines, dates and quantities. no_change: says no change.
    must_review: for a vague email, saying there's no exact date; otherwise
    reading what the email says (the checks or guards then stop it).
    """
    exp, kind = golden["expected"], golden["kind"]
    st = answer.get("status")
    if exp == "no_change":
        return st == "no_change"
    if exp == "must_review" and kind in ("vague", "hidden_vague"):
        return st == "no_exact_date"
    if st != "update":
        return False
    want = {(str(g["po"]), int(g["line"]), g["new_ship_date"], int(g["qty_affected"])) for g in golden_lines}
    got = {(str(l["po"]), int(l["line"]), l["new_ship_date"], int(l.get("qty_affected") or 0)) for l in answer["lines"]}
    return want == got
