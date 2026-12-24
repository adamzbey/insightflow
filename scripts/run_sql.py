"""Used by the shell scripts.   create = make the gold tables   metrics = run sql/redshift/*.sql into results/*.csv"""
import csv
import glob
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "dashboard"))
import warehouse  # noqa: E402  (dashboard/warehouse.py)


def statements(path):
    with open(path) as f:
        text = re.sub(r"--[^\n]*", "", f.read())
    return [s.strip() for s in text.split(";") if s.strip()]


def run(sql):
    return warehouse.query(sql, os.environ["PROJECT"], "insightflow", secret=os.environ["WAREHOUSE_SECRET"])


if __name__ == "__main__":
    if sys.argv[1:] == ["create"]:
        for s in statements(os.path.join(ROOT, "sql", "schema", "gold_tables.sql")):
            run(s)
            print("ok  ", " ".join(s.split())[:70])
    elif sys.argv[1:] == ["metrics"]:
        os.makedirs(os.path.join(ROOT, "results"), exist_ok=True)
        for path in sorted(glob.glob(os.path.join(ROOT, "sql", "redshift", "*.sql"))):
            name = os.path.basename(path)[:-4]
            columns, rows = run(statements(path)[0])
            with open(os.path.join(ROOT, "results", name + ".csv"), "w", newline="") as f:
                csv.writer(f).writerows([[c for c, _ in columns], *rows])
            print(f"ok   {name} ({len(rows)} rows)")
    else:
        sys.exit(__doc__)
