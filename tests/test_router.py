"""Unit tests for the router (agent/switchboard.py) and the model wrapper (agent/llm.py)."""
import os
import sys
import types
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "agent"))
import llm  # noqa: E402
import switchboard as sb  # noqa: E402

POL = {"rules_first": 1, "easy_tier": "small", "medium_tier": "mid", "hard_tier": "large", "escalate": 1,
       "min_conf": 0.8, "max_calls": 3, "easy_max": 1, "medium_max": 3, "grounding": 1}


def att(status="update", valid=1, grounded=1, conf=0.9):
    return {"status": status, "valid": valid, "grounded": grounded, "confidence": conf}


def feat(difficulty=1, guard=None, rules_read=0):
    return {"difficulty": difficulty, "guard": guard, "rules_read": rules_read}


class Calls:
    """Answers by tier and records which tiers were asked."""
    def __init__(self, **answers):
        self.answers, self.asked = answers, []

    def __call__(self, tier):
        self.asked.append(tier)
        return self.answers[tier]


class RouteTests(unittest.TestCase):
    def test_guard_goes_to_person_without_calls(self):
        c = Calls()
        r = sb.route(feat(guard="no exact date"), c, POL)
        self.assertEqual((r["decision"], c.asked), ("review", []))

    def test_portal_notice_uses_rules_only(self):
        c = Calls(rules=att(conf=1.0))
        r = sb.route(feat(0, rules_read=1), c, POL)
        self.assertEqual((r["decision"], r["path"]), ("auto", ["rules"]))

    def test_lanes_pick_first_tier(self):
        for d, tier in ((1, "small"), (3, "mid"), (5, "large")):
            c = Calls(**{tier: att()})
            sb.route(feat(d), c, POL)
            self.assertEqual(c.asked, [tier])

    def test_low_confidence_escalates(self):
        c = Calls(small=att(conf=0.5), mid=att(conf=0.9))
        r = sb.route(feat(1), c, POL)
        self.assertEqual((r["decision"], r["path"]), ("auto", ["small", "mid"]))

    def test_ungrounded_answer_escalates(self):
        c = Calls(small=att(grounded=0), mid=att())
        self.assertEqual(sb.route(feat(1), c, POL)["path"], ["small", "mid"])

    def test_grounding_off_accepts_it(self):
        c = Calls(small=att(grounded=0))
        self.assertEqual(sb.route(feat(1), c, dict(POL, grounding=0))["path"], ["small"])

    def test_no_exact_date_stops_the_chain(self):
        c = Calls(small=att(status="no_exact_date"))
        r = sb.route(feat(1), c, POL)
        self.assertEqual((r["decision"], c.asked), ("review", ["small"]))

    def test_step_cap(self):
        c = Calls(small=att(valid=0), mid=att(valid=0), large=att(valid=0))
        r = sb.route(feat(1), c, dict(POL, max_calls=2))
        self.assertEqual((r["decision"], c.asked), ("review", ["small", "mid"]))

    def test_no_escalation(self):
        c = Calls(small=att(valid=0))
        self.assertEqual(sb.route(feat(1), c, dict(POL, escalate=0))["path"], ["small"])

    def test_person_lane(self):
        c = Calls()
        r = sb.route(feat(5), c, dict(POL, hard_tier="person"))
        self.assertEqual((r["decision"], c.asked), ("review", []))


class LlmTests(unittest.TestCase):
    def test_parse_reply(self):
        r = llm.parse_reply('Sure: {"status": "update", "lines": [{"po": 4500102, "line": 1, '
                            '"new_ship_date": "2026-12-18", "qty_affected": 400}], "confidence": 0.92}')
        self.assertEqual(r["status"], "update")
        self.assertEqual(r["lines"][0]["po"], "4500102")
        self.assertAlmostEqual(r["confidence"], 0.92)

    def test_bad_reply_is_error(self):
        self.assertEqual(llm.parse_reply("I think it moved to next month")["status"], "error")
        self.assertEqual(llm.parse_reply('{"status": "maybe"}')["status"], "error")

    def test_anthropic_model_with_fake_client(self):
        reply = types.SimpleNamespace(
            content=[types.SimpleNamespace(type="text", text='{"status": "no_change", "lines": [], "confidence": 0.95}')],
            usage=types.SimpleNamespace(input_tokens=812, output_tokens=40))
        seen = {}

        class Msgs:
            def create(self, **kw):
                seen.update(kw)
                return reply
        client = types.SimpleNamespace(messages=Msgs())
        m = llm.AnthropicModel("small", client=client, model="test-model")
        email = {"received": "2026-11-20", "from": "a@b.example", "subject": "PO", "body": "Confirming PO 4500102."}
        sup = {"name": "Test Co", "country": "US", "locale": "month-first"}
        out = m.read(email, sup, [])
        self.assertEqual((out["status"], out["input_tokens"], out["source"]), ("no_change", 812, "live"))
        self.assertEqual(seen["model"], "test-model")
        self.assertIn("Confirming PO 4500102", seen["messages"][0]["content"])

    def test_fake_model(self):
        m = llm.FakeModel([{"status": "update"}])
        self.assertEqual(m.read({}, {}, [])["status"], "update")
        self.assertEqual(m.read({}, {}, [])["status"], "error")


if __name__ == "__main__":
    unittest.main()


class ChaseLaneTests(unittest.TestCase):
    V2 = dict(POL, chase_lane=1)

    def test_chase_goes_to_planner_without_calls(self):
        c = Calls()
        r = sb.route(dict(feat(), chase="PO 4509999 is not an open PO", chase_question="Hi"), c, self.V2)
        self.assertEqual((r["decision"], r["final_tier"], c.asked, r["question"]), ("review", "chase", [], "Hi"))
        self.assertTrue(r["reason"].startswith("supplier must answer first"))

    def test_chase_lane_off_is_v1(self):
        c = Calls(small=att())
        r = sb.route(dict(feat(), chase="PO 4509999 is not an open PO"), c, dict(POL, chase_lane=0))
        self.assertEqual((r["decision"], c.asked), ("auto", ["small"]))

    def test_bot_instructions_stay_a_guard_case(self):
        c = Calls()
        r = sb.route(dict(feat(guard="instructions to an automated reader"), chase="no exact date"), c, self.V2)
        self.assertEqual(r["final_tier"], "guard")

    def test_chase_comes_before_rules(self):
        c = Calls(rules=att(conf=1.0))
        r = sb.route(dict(feat(difficulty=0, rules_read=1), chase="PO 4519931 is not an open PO"), c, self.V2)
        self.assertEqual((r["final_tier"], c.asked), ("chase", []))

    def test_no_chase_reason_routes_as_usual(self):
        c = Calls(small=att())
        r = sb.route(dict(feat(), chase=""), c, self.V2)
        self.assertEqual((r["decision"], c.asked), ("auto", ["small"]))
