"""Run sql/switchboard.sql in Python with DuckDB, with any settings changed.

  python3 sql/lab.py                          # print the main results with the default settings
  python3 sql/lab.py medium_tier=small        # try a what-if: any column of data/settings.csv

Other scripts import lab.run(**settings) to get every SELECT result as a list of dicts.
"""
import os
import re
import sys

import duckdb

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
SQL = os.path.join(ROOT, "sql", "switchboard.sql")
TABLES = {"features": "features.csv", "attempts": "attempts.csv", "golden": "golden.csv",
          "model_prices": "model_prices.csv", "policies": "policies.csv", "p": "settings.csv", "targets": "targets.csv"}
TEXT_SETTINGS = {"easy_tier", "medium_tier", "hard_tier", "candidate_tier"}
TIERS = {"small", "small_next", "mid", "large", "person"}


def statements():
    with open(SQL, encoding="utf-8") as f:
        parts = re.split(r"^-- name:\s*(\w+)\s*$", f.read(), flags=re.M)
    return [(parts[i], parts[i + 1].strip().rstrip(";")) for i in range(1, len(parts), 2)]


def is_select(sql):
    return "\n".join(l for l in sql.splitlines() if not l.strip().startswith("--")).strip().upper().startswith("SELECT")


def connect():
    con = duckdb.connect()
    for t, f in TABLES.items():
        path = os.path.join(ROOT, "data", f).replace("'", "''")
        con.execute(f"CREATE OR REPLACE TABLE {t} AS SELECT * FROM read_csv_auto('{path}', header=true)")
    for name, typ in con.execute("SELECT column_name, data_type FROM information_schema.columns WHERE table_name = 'p'").fetchall():
        if name not in TEXT_SETTINGS and typ != "DOUBLE":
            con.execute(f"ALTER TABLE p ALTER {name} TYPE DOUBLE")
    return con


def apply(con, settings):
    for k, v in settings.items():
        if k in TEXT_SETTINGS:
            if v not in TIERS:
                raise ValueError(f"{k} must be one of {sorted(TIERS)}")
            con.execute(f"UPDATE p SET {k} = ?", [v])
        else:
            con.execute(f"UPDATE p SET {k} = ?", [float(v)])


def run(con=None, **settings):
    con = con or connect()
    apply(con, settings)
    out = {}
    for name, sql in statements():
        cur = con.execute(sql)
        if is_select(sql):
            cols = [d[0] for d in cur.description]
            out[name] = [dict(zip(cols, r)) for r in cur.fetchall()]
    out["_con"] = con
    return out


def main(argv):
    over = dict(a.split("=", 1) for a in argv)
    r = run(**over)
    n = r["policy_compare"][0]["n"]
    print(f"Policies ({n} sample emails; costs per 1,000 emails):")
    for x in r["policy_compare"]:
        print(f"  {x['label']:46} right {x['auto_right']:3}  wrong {x['auto_wrong']:2} (missed delays {x['missed_risk']})  "
              f"to a person {x['reviews']:3}  our cost ${x['our_cost_per_1k']:7.2f}  total ${x['total_per_1k']:9.2f}  "
              f"gate {'pass' if x['passes_gate'] else 'FAIL'}")
    print("Success metrics (targets in data/targets.csv):")
    fmt = lambda v, u: "-" if v is None else f"{v:.2f}" if u in ("min", "seconds", "per 1000") else f"${v:.4f}" if u == "usd" else f"{v:.0%}"
    mark = lambda m: "" if m is None else " ok" if m else " MISS"
    for x in r["scorecard"]:
        print(f"  {x['role']:9} {x['label']:46} target {fmt(x['target'], x['unit']):>7}  today {fmt(x['today'], x['unit']):>7}  "
              f"v1 {fmt(x['v1'], x['unit']):>7}{mark(x['v1_met']):5}  v2 {fmt(x['v2'], x['unit']):>7}{mark(x['v2_met'])}")
    print("Your lanes:")
    for x in r["lanes"]:
        print(f"  {x['lane']:24} {x['first_reader']:10} {x['emails']:3} emails  auto {x['auto_rate']:.0%}  escalated {x['escalated']:.0%}  wrong {x['wrong']}")
    print("Model swap gate:")
    for x in r["swap_view"]:
        print(f"  {x['lane']:7} {x['incumbent']:10} -> {x['candidate']}: {x['verdict']} "
              f"(accuracy {x['inc_accuracy']:.0%} -> {x['cand_accuracy']:.0%}, worst slice {x['worst_slice']} {x['worst_drop']:+.0%})")


if __name__ == "__main__":
    main(sys.argv[1:])
