"""Daily Wistia pull: media details, lifetime stats, stats by day, and viewer-level events.

Events are fetched one day at a time. The watermark moves after each finished day, so a run that hits the
Lambda time limit returns done=false and Step Functions calls again from where it stopped. The last
few days are always fetched again to catch late events; every file is overwritten, never appended.
"""
import json
import urllib.parse
from datetime import date, datetime, timedelta, timezone

import common

WATERMARK_KEY = "ops/watermarks/wistia_events.json"
STOP_WITH_MS_LEFT = 90_000


def handler(event, context):
    today = date.fromisoformat((event or {}).get("process_date") or datetime.now(timezone.utc).date().isoformat())
    cfg = common.config()["wistia"]
    marks = common.get_json(WATERMARK_KEY) or {}
    snapshot = (event or {}).get("round", 0) == 0
    pages = 0
    for media_id in cfg["media_ids"]:
        if snapshot:
            fetch_snapshot(media_id, today, cfg)
        start = date.fromisoformat(cfg["start_date"])
        if media_id in marks:
            back = cfg["lookback_days"] if snapshot else 0      # a continued run must always move forward
            start = max(start, date.fromisoformat(marks[media_id]) - timedelta(days=back))
        day = start
        while day <= today:
            if context and context.get_remaining_time_in_millis() < STOP_WITH_MS_LEFT:
                common.log("out of time, continuing in the next call", media_id=media_id, next_day=day)
                return {"done": False, "pages": pages}
            pages += fetch_events(media_id, day, cfg)
            marks[media_id] = max(day.isoformat(), marks.get(media_id, ""))
            common.put_json(WATERMARK_KEY, marks)
            day += timedelta(days=1)
    return {"done": True, "pages": pages}


def api(path, params=None):
    cfg = common.config()["wistia"]
    url = f"{cfg['base_url']}{path}" + (f"?{urllib.parse.urlencode(params)}" if params else "")
    return json.loads(common.http(url, timeout=30, headers={
        "Authorization": f"Bearer {common.secrets()['wistia_token']}",
        "X-Wistia-API-Version": cfg["api_version"], "Accept": "application/json"}))


def fetch_snapshot(media_id, today, cfg):
    dt = today.isoformat()
    media = api(f"/medias/{media_id}")
    stats = api(f"/stats/medias/{media_id}")
    common.put_json(f"raw/wistia_media/dt={dt}/{media_id}.json", {
        "media_id": media_id, "snapshot_date": dt,
        "name": media.get("name"), "duration": media.get("duration"),
        "created_at": media.get("created_at") or media.get("created"),
        "updated_at": media.get("updated_at") or media.get("updated"),
        **{k: stats.get(k) for k in ("load_count", "play_count", "play_rate", "hours_watched", "engagement", "visitors")}})
    by_date = api(f"/stats/medias/{media_id}/by_date", {"start_date": cfg["start_date"], "end_date": dt})
    common.put_jsonl(f"raw/wistia_by_date/dt={dt}/{media_id}.json",
                     [{"media_id": media_id, "snapshot_date": dt, **r} for r in by_date])


def fetch_events(media_id, day, cfg):
    """One day of viewing sessions, all pages, saved as one file. Returns the number of pages read."""
    rows, page = [], 1
    while True:
        batch = api("/stats/events", {"media_id": media_id, "start_date": day.isoformat(),
                                      "end_date": (day + timedelta(days=1)).isoformat(),
                                      "per_page": cfg["per_page"], "page": page})
        rows += batch
        if len(batch) < cfg["per_page"]:
            break
        page += 1
    # The end date may or may not be inclusive, so days can overlap by one. Silver removes repeats by event_key.
    common.put_jsonl(f"raw/wistia_events/dt={day.isoformat()}/{media_id}.json", rows)
    return page
