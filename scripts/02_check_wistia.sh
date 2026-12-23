#!/bin/bash
# STEP 2 - Ask Wistia for one page of each kind of data and compare the field names with what the code expects.
set -euo pipefail
cd "$(dirname "$0")"; source config.sh
python3 - <<'P'
import json, os, sys, urllib.error
sys.path.insert(0, "../src/lambdas")
import common, wistia_ingest as w
common.SECRET_ID = os.environ["SECRET"]
cfg, bad = common.config()["wistia"], 0
def check(label, path, want, params=None):
    global bad
    try:
        got = w.api(path, params)
    except urllib.error.HTTPError as e:
        print(f"FAIL {label}: HTTP {e.code} {e.read()[:200].decode(errors='replace')}"); bad += 1; return
    row = got[0] if isinstance(got, list) and got else got
    if row == []:
        print(f"ok   {label}: reachable, no rows for this period"); return
    missing = [k for k in want if k not in row]
    print(("FAIL " if missing else "ok   ") + label + (f": missing {missing}, received {sorted(row)}" if missing else ""))
    bad += bool(missing)
for m in cfg["media_ids"]:
    span = {"start_date": cfg["start_date"], "end_date": __import__("datetime").date.today().isoformat()}
    check(f"{m} details", f"/medias/{m}", ["name", "duration"])
    check(f"{m} stats", f"/stats/medias/{m}", ["load_count", "play_count", "play_rate", "hours_watched", "engagement", "visitors"])
    check(f"{m} by date", f"/stats/medias/{m}/by_date", ["date", "load_count", "play_count", "hours_watched"], span)
    check(f"{m} events", "/stats/events", ["event_key", "visitor_key", "received_at", "media_id", "percent_viewed", "embed_url", "email", "ip"], {"media_id": m, **span, "per_page": 1, "page": 1})
sys.exit(1 if bad else 0)
P
echo "== Wistia looks right. Next: bash 03_deploy.sh"
