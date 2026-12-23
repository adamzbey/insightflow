"""Daily ad-spend pull from the public course bucket.

file_index.json lists what is available. Only files not copied before are fetched, plus the newest one
again in case it was corrected. A late file is not an error: the next run picks it up from the index.
"""
import json
import re

import common

NAME = re.compile(r"^spend_data_(\d{4}-\d{2}-\d{2})\.json$")


def handler(_event, _context):
    base = common.config()["spend_base_url"]
    names = sorted(n for n in json.loads(common.http(f"{base}/file_index.json"))["files"] if NAME.match(n))
    have = existing()
    todo = [n for n in names if n not in have or n == names[-1]]
    for n in todo:
        file_date = NAME.match(n).group(1)
        rows = json.loads(common.http(f"{base}/{n}"))
        common.put_jsonl(f"raw/spend/{n}", [{**r, "file_date": file_date} for r in rows])
    common.log("spend files copied", copied=len(todo), newest=names[-1] if names else None)
    return {"copied": len(todo), "newest": names[-1] if names else None}


def existing():
    pages = common.client("s3").get_paginator("list_objects_v2").paginate(Bucket=common.BUCKET, Prefix="raw/spend/")
    return {o["Key"].rsplit("/", 1)[-1] for p in pages for o in p.get("Contents", [])}
