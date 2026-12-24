"""POST /crm and POST /calendly: check the sender, save the event to S3, answer 200 fast.

No business logic here. Close and Calendly both retry anything that is not a 2xx, so if S3 is
unavailable the function fails, the caller retries, and no event is lost. Every key is built from the
event's own id, so a retried delivery overwrites the same object instead of creating a duplicate.
"""
import base64
import hashlib
import hmac
import json
import os
import re
import time
from datetime import datetime, timezone

import common

ALLOW_UNSIGNED = os.environ.get("ALLOW_UNSIGNED", "false").lower() == "true"
# Close retries a failed delivery for up to 72 hours, and its documentation does not say whether a retry is signed
# again. A short window could throw away real events after an outage. Accepting an old signature is safe here: the
# body cannot be changed, and a repeated event overwrites the same objects and never sends a second alert.
MAX_AGE_SECONDS = 4 * 86400
MAX_AHEAD_SECONDS = 300
SAFE_ID = re.compile(r"^[A-Za-z0-9_-]{1,200}$")


class Rejected(Exception):
    def __init__(self, status, reason):
        super().__init__(reason)
        self.status = status


def handler(event, _context):
    try:
        path = (event.get("path") or event.get("rawPath") or "").rstrip("/")
        headers = {k.lower(): v for k, v in (event.get("headers") or {}).items()}
        raw = event.get("body") or ""
        raw = base64.b64decode(raw) if event.get("isBase64Encoded") else raw.encode()
        if path.endswith("/crm"):
            key = receive_close(raw, headers)
        elif path.endswith("/calendly"):
            key = receive_calendly(raw, headers)
        else:
            raise Rejected(404, "unknown path")
    except Rejected as e:
        common.log("rejected", status=e.status, reason=str(e))
        return {"statusCode": e.status, "body": json.dumps({"error": str(e)})}
    common.log("stored", key=key)
    return {"statusCode": 200, "body": json.dumps({"ok": True})}


# ---------------------------------------------------------------- sender checks
def _check_signature(name, key_bytes, timestamp, signed, received):
    """True when verified, False when unsigned events are allowed and no key is set. Raises otherwise."""
    if not key_bytes:
        if ALLOW_UNSIGNED:
            return False
        raise Rejected(401, f"{name} signing key is not configured")
    try:
        age = time.time() - int(timestamp)
    except (TypeError, ValueError):
        raise Rejected(401, "missing or malformed signature") from None
    expected = hmac.new(key_bytes, signed, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, received or ""):
        raise Rejected(401, "bad signature")
    if age > MAX_AGE_SECONDS or age < -MAX_AHEAD_SECONDS:
        raise Rejected(401, "signature time is out of range")
    return True


def _parse(raw):
    try:
        body = json.loads(raw)
    except ValueError:
        raise Rejected(400, "body is not JSON") from None
    if not isinstance(body, dict):
        raise Rejected(400, "body is not a JSON object")
    return body


def _safe(value):
    """Ids become part of an S3 key, so only plain ids are accepted."""
    if not isinstance(value, str) or not SAFE_ID.match(value):
        raise Rejected(400, "missing or malformed id")
    return value


def _envelope(body, verified):
    return {"received_at": datetime.now(timezone.utc).isoformat(), "signature_verified": verified, "body": body}


# ---------------------------------------------------------------- Close CRM
def receive_close(raw, headers):
    ts = headers.get("close-sig-timestamp")
    key = common.secrets().get("close_signature_key")
    verified = _check_signature("Close", bytes.fromhex(key) if key else None, ts,
                                (ts or "").encode() + raw, headers.get("close-sig-hash"))
    body = _parse(raw)
    ev = body.get("event") or {}
    if ev.get("organization_id") != common.config()["close_organization_id"]:
        raise Rejected(403, "unknown Close organization")
    event_id = _safe(ev.get("id"))
    raw_key = f"raw/crm_events/dt={_day(ev.get('date_created'))}/{event_id}.json"
    common.put_json(raw_key, _envelope(body, verified))

    if ev.get("object_type") != "lead" or ev.get("action") not in ("created", "updated"):
        return raw_key
    # The working file the brief asks for. Writing it is what starts the 10-minute delay (S3 -> SQS).
    lead_id = _safe(ev.get("lead_id"))
    data = ev.get("data") or {}
    record = {
        "event_id": event_id,
        "action": ev["action"],
        "event_at": ev.get("date_created"),
        "lead_id": lead_id,
        "display_name": data.get("display_name"),
        "status_label": data.get("status_label"),
        "date_created": data.get("date_created"),
        "created_by_name": data.get("created_by_name"),
        "funnel": data.get(common.config()["close_funnel_field"]),
    }
    if ev["action"] == "created":
        source_key = f"source/crm/crm_event_{lead_id}.json"
    else:   # kept apart so an update never overwrites the "created" file
        source_key = f"source/crm/updates/crm_event_{lead_id}_{event_id}.json"
    common.put_json(source_key, record)
    return source_key


# ---------------------------------------------------------------- Calendly
def receive_calendly(raw, headers):
    parts = dict(p.split("=", 1) for p in headers.get("calendly-webhook-signature", "").split(",") if "=" in p)
    key = common.secrets().get("calendly_signing_key")
    ts = parts.get("t")
    verified = _check_signature("Calendly", key.encode() if key else None, ts,
                                (ts or "").encode() + b"." + raw, parts.get("v1"))
    body = _parse(raw)
    payload = body.get("payload") or {}
    name = _safe(str(body.get("event", "")).replace(".", "_"))
    invitee_id = _safe(str(payload.get("uri", "")).rsplit("/", 1)[-1])
    key = f"raw/calendly_events/dt={_day(body.get('created_at'))}/{name}_{invitee_id}.json"
    common.put_json(key, _envelope(body, verified))
    return key


def _day(iso):
    if not re.match(r"^\d{4}-\d{2}-\d{2}T", str(iso)):
        raise Rejected(400, "missing or malformed timestamp")
    return iso[:10]
