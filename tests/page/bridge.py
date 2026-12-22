"""DuckDB for the page test: reads one JSON request per line, answers one per line.
Stands in for DuckDB-WASM, which needs a real browser."""
import datetime
import decimal
import json
import os
import sys
import tempfile

import duckdb

TMP = tempfile.mkdtemp(prefix="msb_page_")
con = duckdb.connect()


def conv(v):
    if isinstance(v, (datetime.date, datetime.datetime)):
        return str(v)
    if isinstance(v, decimal.Decimal):
        return float(v)
    return v


for line in sys.stdin:
    m = json.loads(line)
    try:
        if m["op"] == "register":
            with open(os.path.join(TMP, m["name"]), "w", encoding="utf-8") as f:
                f.write(m["text"])
            out = None
        else:
            sql = m["sql"].replace("read_csv_auto('", "read_csv_auto('" + TMP + "/")
            cur = con.execute(sql)
            if cur.description:
                cols = [c[0] for c in cur.description]
                out = [{c: conv(v) for c, v in zip(cols, r)} for r in cur.fetchall()]
            else:
                out = []
        print(json.dumps({"id": m["id"], "ok": out}), flush=True)
    except Exception as e:  # noqa: BLE001
        print(json.dumps({"id": m["id"], "err": str(e)}), flush=True)
