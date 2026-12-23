"""Create a month of made-up leads, bookings and video views, and push them through the REAL Lambda code.

AWS is replaced by moto (in memory) and the Wistia / lead-owner / spend web calls by small fakes, so this
runs anywhere. The resulting data lake is copied to local/lake/. All people here are invented.

    python local/simulate.py                 made-up ad spend
    python local/simulate.py --live-spend    real spend files from the public course bucket
"""
import argparse
import hashlib
import hmac
import io
import json
import os
import random
import shutil
import sys
import time
import urllib.error
import urllib.parse
import uuid
from datetime import date, datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src", "lambdas"))
os.environ.update(BUCKET="sim-lake", SECRET_ID="sim-secret", NOTIFY_TABLE="sim-notify", AWS_DEFAULT_REGION="us-east-1",
                  AWS_ACCESS_KEY_ID="x", AWS_SECRET_ACCESS_KEY="x", ALLOW_UNSIGNED="false")

import boto3  # noqa: E402
from moto import mock_aws  # noqa: E402

import common  # noqa: E402
import lead_enricher  # noqa: E402
import spend_ingest  # noqa: E402
import webhook_receiver  # noqa: E402
import wistia_ingest  # noqa: E402

FIRST = "Ada Ben Cleo Dev Elif Finn Gia Hugo Ines Jude Kira Liam Maya Noor Omar Pia Quinn Remy Sana Theo Uma Vik Wren Yara Zane".split()
LAST = "Abara Brandt Costa Dhar Eriksen Farouk Greco Holt Ivanov Jansen Kim Lopez Moreau Ngata Okafor Patel Rossi Silva Tanaka Weiss".split()
OWNERS = ["Dana Holt", "Marcus Lee", "Priya Nair", "Sam Ortiz"]
CHANNELS = {  # share of traffic, chance a viewer becomes a lead, chance a lead books, campaign names, funnel, spend per day
    "facebook_paid_ads": (.45, .40, .42, ["fb_vsl_jan", "fb_retarget"], "FB DE ACADEMY Direct VSL", 600),
    "youtube_paid_ads": (.35, .50, .55, ["yt_vsl_long", "yt_shorts"], "YT DE ACADEMY Direct VSL", 520),
    "tiktok_paid_ads": (.20, .30, .25, ["tt_creator_a"], "TT DE ACADEMY Direct VSL", 380)}
SECRETS = {"wistia_token": "sim", "close_signature_key": "ab" * 32, "calendly_signing_key": "sim-key",
           "slack_webhook_url": "https://hooks.slack.test/sim"}


class World:
    """Everything the outside systems know."""

    def __init__(self, end: date, days: int, viewers: int, seed=7):
        self.r = random.Random(seed)
        self.end, self.days = end, days
        self.start = end - timedelta(days=days - 1)
        self.cfg = common.config()
        self.event_type = {v: k for k, v in self.cfg["calendly_event_type_channels"].items()}
        self.video_events, self.crm, self.calendly, self.owners, self.slack = [], [], [], {}, []
        self.hosts = [(self.uid(), o) for o in OWNERS]
        for i in range(viewers):
            self.person(i)
        for i in range(viewers // 12):      # bookings that did not come from a paid campaign
            t = self.moment()
            self.book(f"{self.r.choice(FIRST)} {self.r.choice(LAST)}", f"other{i}@example.org", t, None, None)

    def uid(self):
        return str(uuid.UUID(int=self.r.getrandbits(128), version=4))

    def moment(self):
        d = self.start + timedelta(days=self.r.randrange(self.days))
        hour = self.r.choices(range(24), [1, 1, 1, 1, 1, 2, 3, 5, 7, 9, 10, 10, 11, 11, 10, 9, 9, 10, 12, 13, 12, 8, 4, 2])[0]
        return datetime(d.year, d.month, d.day, hour, self.r.randrange(60), self.r.randrange(60), tzinfo=timezone.utc) + timedelta(hours=5)

    def person(self, i):
        ch = self.r.choices(list(CHANNELS), [c[0] for c in CHANNELS.values()])[0]
        _, p_lead, p_book, campaigns, funnel, _ = CHANNELS[ch]
        first, last, camp = self.r.choice(FIRST), self.r.choice(LAST), self.r.choice(campaigns)
        email, t, visitor = f"{first}.{last}{i}@example.com".lower(), self.moment(), self.uid()[:12]
        known = self.r.random() < .6                    # Wistia only knows some viewers' emails
        best = 0
        for k in range(self.r.choice([1, 1, 1, 2, 3])):
            pct = round(min(1, self.r.betavariate(1.3, 1.6)), 3)
            best = max(best, pct)
            self.video_events.append({
                "event_key": self.uid(), "visitor_key": visitor, "received_at": iso(t - timedelta(minutes=30 + 400 * k)),
                "media_id": self.cfg["wistia"]["media_ids"][ch == "youtube_paid_ads"], "media_name": "VSL", "percent_viewed": pct,
                "embed_url": f"https://example.com/vsl?utm_source={ch.split('_')[0]}&utm_campaign={camp}",
                "email": email if known else None, "ip": f"203.0.113.{self.r.randrange(255)}", "org": "",
                "country": self.r.choice(["US", "US", "US", "CA", "GB", "IN"]), "region": "", "city": ""})
        if self.r.random() < p_lead * (0.4 + 1.2 * best):
            lead_id = "lead_" + self.uid().replace("-", "")
            owner = self.r.choice(OWNERS)
            self.crm.append(self.close_event(lead_id, f"{first} {last}", t, funnel, "created"))
            if self.r.random() < .97:
                self.owners[lead_id] = {"lead_id": lead_id, "display_name": f"{first} {last}", "lead_email": email,
                                        "lead_owner": owner, "funnel": funnel, "status_label": "Potential", "date_created": iso(t)}
            if self.r.random() < p_book * (0.4 + 1.2 * best):
                self.book(f"{first} {last}", email.upper() if i % 9 == 0 else email,
                          t + timedelta(minutes=self.r.expovariate(1 / 300)), ch, camp)

    def close_event(self, lead_id, name, t, funnel, action):
        return {"subscription_id": "whsub_sim", "event": {
            "id": "ev_" + self.uid().replace("-", ""), "date_created": iso(t)[:-6], "organization_id": self.cfg["close_organization_id"],
            "object_type": "lead", "lead_id": lead_id, "action": action, "changed_fields": [],
            "data": {"id": lead_id, "display_name": name, "status_label": "Potential", "date_created": iso(t),
                     "created_by_name": "Web form", self.cfg["close_funnel_field"]: funnel}, "previous_data": {}}}

    def book(self, name, email, t, channel, campaign):
        if t.date() > self.end:
            return
        ev, inv, api = self.uid(), self.uid(), "https://api.calendly.com"
        host = self.r.choices(self.hosts, [4, 3, 2, 1])[0]
        start = (t + timedelta(days=self.r.randrange(1, 5))).replace(minute=0, second=0)
        payload = {
            "uri": f"{api}/scheduled_events/{ev}/invitees/{inv}", "email": email, "name": name, "created_at": iso(t),
            "status": "active", "rescheduled": False, "old_invitee": None, "timezone": "America/New_York",
            "tracking": {"utm_source": channel and channel.split("_")[0], "utm_medium": channel and "paid", "utm_campaign": campaign,
                         "utm_content": None, "utm_term": None},
            "scheduled_event": {
                "uri": f"{api}/scheduled_events/{ev}", "name": "Strategy Call" if channel else "Info Session", "status": "active",
                "event_type": f"{api}/event_types/{self.event_type.get(channel) or '00000000-0000-4000-8000-000000000000'}",
                "start_time": iso(start), "end_time": iso(start + timedelta(minutes=45)),
                "event_memberships": [{"user": f"{api}/users/{host[0]}", "user_email": "host@example.com", "user_name": host[1]}]}}
        self.calendly.append({"created_at": iso(t), "event": "invitee.created", "payload": payload})
        if self.r.random() < .12:
            later = t + timedelta(hours=3)
            self.calendly.append({"created_at": iso(later), "event": "invitee.canceled", "payload": {
                **payload, "status": "canceled", "cancellation": {"canceled_by": name, "reason": "", "canceler_type": "invitee"}}})

    # ------------------------------------------------ fake web
    def http(self, url, headers=None, data=None, **_):
        u = urllib.parse.urlparse(url)
        q = dict(urllib.parse.parse_qsl(u.query))
        if u.netloc == "hooks.slack.test":
            self.slack.append(json.loads(data)["text"])
            return b"ok"
        if u.netloc.startswith("dea-lead-owner"):
            owner = self.owners.get(u.path[1:-5])
            if not owner:
                raise urllib.error.HTTPError(url, 403, "AccessDenied", {}, io.BytesIO())
            return json.dumps(owner).encode()
        if u.netloc.startswith("dea-data-bucket"):
            return json.dumps(self.spend(u.path)).encode()
        return json.dumps(self.wistia(u.path.replace("/modern", ""), q)).encode()

    def spend(self, path):
        days = [self.start + timedelta(days=i) for i in range(self.days - 1)]
        if path.endswith("file_index.json"):
            return {"files": [f"spend_data_{d}.json" for d in days]}
        upto = date.fromisoformat(path[-15:-5])
        return [{"date": str(d), "channel": c, "spend": round(random.Random(f"{d}{c}").uniform(.7, 1.3) * v[5], 2)}
                for d in days if upto - timedelta(days=29) <= d <= upto for c, v in CHANNELS.items()]

    def wistia(self, path, q):
        media_id = path.split("/")[-1] if "by_date" not in path else path.split("/")[-2]
        mine = [e for e in self.video_events if e["media_id"] == (q.get("media_id") or media_id)]
        if path.startswith("/medias/"):
            return {"hashed_id": media_id, "name": f"VSL {'YT' if media_id == self.cfg['wistia']['media_ids'][1] else 'FB'}",
                    "duration": 1260.0, "created": "2025-01-10T00:00:00Z", "updated": iso(datetime(2025, 6, 1, tzinfo=timezone.utc))}
        if path.endswith("by_date"):
            by = {}
            for e in mine:
                by.setdefault(e["received_at"][:10], []).append(e["percent_viewed"])
            return [{"date": d, "load_count": len(v) * 3, "play_count": len(v), "hours_watched": round(sum(v) * .35, 2)} for d, v in sorted(by.items())]
        if path.startswith("/stats/medias/"):
            n = len(mine)
            return {"load_count": n * 3, "play_count": n, "play_rate": .33, "hours_watched": round(sum(e["percent_viewed"] for e in mine) * .35, 1),
                    "engagement": round(sum(e["percent_viewed"] for e in mine) / max(n, 1), 3), "visitors": len({e["visitor_key"] for e in mine})}
        rows = [e for e in mine if q["start_date"] <= e["received_at"][:10] <= q["end_date"]]
        n, page = int(q["per_page"]), int(q["page"])
        return rows[(page - 1) * n: page * n]


def iso(t):
    return t.isoformat()


# ---------------------------------------------------------------- signed deliveries, as the real services send them
def close_request(body):
    raw, t = json.dumps(body), str(int(time.time()))
    sig = hmac.new(bytes.fromhex(SECRETS["close_signature_key"]), (t + raw).encode(), hashlib.sha256).hexdigest()
    return {"path": "/crm", "headers": {"Close-Sig-Hash": sig, "Close-Sig-Timestamp": t}, "body": raw, "isBase64Encoded": False}


def calendly_request(body):
    raw, t = json.dumps(body), str(int(time.time()))
    sig = hmac.new(SECRETS["calendly_signing_key"].encode(), f"{t}.{raw}".encode(), hashlib.sha256).hexdigest()
    return {"path": "/calendly", "headers": {"Calendly-Webhook-Signature": f"t={t},v1={sig}"}, "body": raw, "isBase64Encoded": False}


def sqs_event(key, tries=1):
    return {"Records": [{"messageId": key, "attributes": {"ApproximateReceiveCount": str(tries)},
                         "body": json.dumps({"Records": [{"s3": {"object": {"key": urllib.parse.quote_plus(key)}}}]})}]}


def make_aws():
    boto3.client("s3").create_bucket(Bucket=os.environ["BUCKET"])
    boto3.client("secretsmanager").create_secret(Name=os.environ["SECRET_ID"], SecretString=json.dumps(SECRETS))
    boto3.client("dynamodb").create_table(
        TableName=os.environ["NOTIFY_TABLE"], BillingMode="PAY_PER_REQUEST",
        AttributeDefinitions=[{"AttributeName": "pk", "AttributeType": "S"}], KeySchema=[{"AttributeName": "pk", "KeyType": "HASH"}])


def reset_common():
    common._clients.clear()
    common._secret.update(at=0.0, value={})
    common.BUCKET, common.SECRET_ID = os.environ["BUCKET"], os.environ["SECRET_ID"]


def run(world, out, live_spend=False):
    real_http = common.http
    with mock_aws():
        reset_common()
        make_aws()
        s3 = boto3.client("s3")
        common.http = world.http
        try:
            for body in world.crm:
                assert webhook_receiver.handler(close_request(body), None)["statusCode"] == 200
            for body in world.calendly:
                assert webhook_receiver.handler(calendly_request(body), None)["statusCode"] == 200
            for page in s3.get_paginator("list_objects_v2").paginate(Bucket=common.BUCKET, Prefix="source/crm/"):
                for o in page.get("Contents", []):
                    tries = 1
                    while lead_enricher.handler(sqs_event(o["Key"], tries), None)["batchItemFailures"]:
                        tries += 1
            wistia_ingest.handler({"process_date": str(world.end)}, None)
            common.http = real_http if live_spend else world.http
            spend_ingest.handler({}, None)
        finally:
            common.http = real_http
        shutil.rmtree(out, ignore_errors=True)
        for page in s3.get_paginator("list_objects_v2").paginate(Bucket=common.BUCKET):
            for o in page["Contents"]:
                path = os.path.join(out, o["Key"])
                os.makedirs(os.path.dirname(path), exist_ok=True)
                s3.download_file(common.BUCKET, o["Key"], path)
        reset_common()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(ROOT, "local", "lake"))
    ap.add_argument("--viewers", type=int, default=1500)
    ap.add_argument("--days", type=int, default=30)
    ap.add_argument("--end", default=str(date.today()))
    ap.add_argument("--live-spend", action="store_true")
    a = ap.parse_args()
    common.log = lambda *_, **__: None
    w = World(date.fromisoformat(a.end), a.days, a.viewers)
    run(w, a.out, a.live_spend)
    print(f"{len(w.video_events)} video sessions, {len(w.crm)} leads, {len(w.calendly)} Calendly events, {len(w.slack)} alerts -> {a.out}")
