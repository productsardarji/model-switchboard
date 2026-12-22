"""Unit tests for the success metrics in sql/switchboard.sql, run through sql/lab.py on the sample data.

The planner-time formula is checked against a hand count, and the v2 change against v1.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "sql"))
import lab  # noqa: E402


class MetricTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r = lab.run()
        cls.con = cls.r["_con"]
        cls.m = {row[0]: dict(zip([d[0] for d in cls.con.description], row))
                 for row in cls.con.execute("SELECT * FROM metrics").fetchall()}
        cls.p = dict(zip([d[0] for d in cls.con.execute("SELECT * FROM p").description], cls.con.execute("SELECT * FROM p").fetchone()))

    def q(self, sql):
        return self.con.execute(sql).fetchone()

    def test_planner_minutes_by_hand_for_v2(self):
        # Count each kind of item and price it with the settings, independently of the SQL CASE.
        autos, false_alarms = self.q("SELECT count(*), sum((auto_effect = 'false_alarm')::INT) FROM routed WHERE policy_id = 'switchboard_v2' AND decision = 'auto'")
        chased, chased_by_hand = self.q("SELECT sum((entry = 'chase')::INT), sum((entry <> 'chase')::INT) FROM routed "
                                        "WHERE policy_id = 'switchboard_v2' AND decision = 'review' AND needs_supplier")
        checks_right, rest = self.q("SELECT sum((kind = 'injection' OR last_correct = 1)::INT), sum((kind <> 'injection' AND coalesce(last_correct, 0) = 0)::INT) "
                                    "FROM routed WHERE policy_id = 'switchboard_v2' AND decision = 'review' AND NOT needs_supplier")
        p = self.p
        total = (autos * p["audit_share"] * p["audit_minutes"] + false_alarms * p["false_alarm_minutes"] + chased * p["chase_draft_minutes"]
                 + chased_by_hand * p["chase_minutes"] + checks_right * p["review_minutes"] + rest * p["manual_minutes"])
        self.assertAlmostEqual(total / 108, self.m["switchboard_v2"]["planner_minutes"], places=9)

    def test_today_is_the_slowest(self):
        self.assertEqual(max(self.m, key=lambda k: self.m[k]["planner_minutes"]), "today")

    def test_v2_beats_v1_on_the_main_metric(self):
        self.assertLess(self.m["switchboard_v2"]["planner_minutes"], self.m["switchboard"]["planner_minutes"])

    def test_v2_keeps_quality_and_guardrails(self):
        for k in ("touchless", "hidden_delays", "wrong_share"):
            self.assertEqual(self.m["switchboard_v2"][k], self.m["switchboard"][k], k)

    def test_v2_spends_nothing_on_chases(self):
        self.assertEqual(self.q("SELECT sum(model_calls) FROM routed WHERE policy_id = 'switchboard_v2' AND entry = 'chase'")[0], 0)

    def test_chase_minutes_move_only_v1(self):
        r = lab.run(chase_minutes=20)
        y = {x["metric"]: x for x in r["scorecard"]}["planner_minutes"]
        self.assertAlmostEqual(y["v2"], self.m["switchboard_v2"]["planner_minutes"], places=9)   # v2 drafts every chase
        self.assertGreater(y["v1"], self.m["switchboard"]["planner_minutes"])

    def test_scorecard_has_every_target(self):
        self.assertEqual(len(self.r["scorecard"]), 9)
        roles = [x["role"] for x in self.r["scorecard"]]
        self.assertEqual(roles.count("outcome"), 1)

    def test_met_follows_direction(self):
        for x in self.r["scorecard"]:
            if x["v2"] is None:
                continue
            want = x["v2"] <= x["target"] + 1e-9 if x["better"] == "lower" else x["v2"] >= x["target"] - 1e-9
            self.assertEqual(bool(x["v2_met"]), want, x["metric"])


if __name__ == "__main__":
    unittest.main()
