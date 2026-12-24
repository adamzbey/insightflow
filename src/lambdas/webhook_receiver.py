"""Save webhook events to S3. API Gateway puts each POST straight on an SQS queue, so an event is safe before any code runs.

Close and Calendly each have their own endpoint, queue, function and dead-letter queue. When S3 cannot be reached the
message goes back to its queue; after 5 tries it waits in that source's dead-letter queue until someone replays it.
Every key is built from the event's own id, so a repeated or replayed delivery overwrites the same object.

The project gives no signing keys, so senders are not verified by signature. Events that are not valid are kept apart
in raw/rejected/ with the reason: retrying them would never help.
"""
import json
import re
from datetime import datetime, timezone

import common

SAFE_ID = re.compile(r"^[A-Za-z0-9_-]{1,200}$")


class Rejected(Exception):
    pass


def close_handler(event, _context):
    return consume(event, "close", receive_close)


def calendly_handler(event, _context):
    return consume(event, "calendly", receive_calendly)


def consume(event, source, receive):
    """Partial batch response: only the messages that failed go back to the queue."""
    failed = []
    for msg in event["Records"]:
        try:
            sent = int(msg["attributes"]["SentTimestamp"]) / 1000
            received_at = datetime.fromtimestamp(sent, timezone.utc).isoformat()
            try:
                common.log("stored", key=receive(parse(msg["body"]), received_at))
            except Rejected as e:
                common.log("rejected", source=source, reason=str(e))
                common.put_json(f"raw/rejected/{source}/{msg['messageId']}.json",
                                {"received_at": received_at, "reason": str(e), "body": msg["body"]})
        except Exception as e:   # noqa: BLE001 - every failure means "retry this message"
            common.log("will retry", source=source, message_id=msg["messageId"], error=f"{type(e).__name__}: {e}")
            failed.append({"itemIdentifier": msg["messageId"]})
    return {"batchItemFailures": failed}


def parse(raw):
    try:
        body = json.loads(raw)
    except ValueError:
        raise Rejected("body is not JSON") from None
    if not isinstance(body, dict):
        raise Rejected("body is not a JSON object")
    return body


def part(parent, name):
    """A nested object, or an empty one when it is missing."""
    value = parent.get(name)
    return value if isinstance(value, dict) else {}


def safe(value):
    """Ids become part of an S3 key, so only plain ids are accepted."""
    if not isinstance(value, str) or not SAFE_ID.match(value):
        raise Rejected("missing or malformed id")
    return value


def day(iso):
    if not re.match(r"^\d{4}-\d{2}-\d{2}T", str(iso)):
        raise Rejected("missing or malformed timestamp")
    return iso[:10]


# ---------------------------------------------------------------- Close CRM
def receive_close(body, received_at):
    ev = part(body, "event")
    if ev.get("organization_id") != common.config()["close_organization_id"]:
        raise Rejected("unknown Close organization")
    event_id = safe(ev.get("id"))
    raw_key = f"raw/crm_events/dt={day(ev.get('date_created'))}/{event_id}.json"
    is_lead = ev.get("object_type") == "lead" and ev.get("action") in ("created", "updated")
    lead_id = safe(ev.get("lead_id")) if is_lead else None
    common.put_json(raw_key, {"received_at": received_at, "body": body})
    if not is_lead:
        return raw_key

    # The working file the brief asks for. Writing it is what starts the 10-minute delay (S3 -> SQS).
    data = part(ev, "data")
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
def receive_calendly(body, received_at):
    payload = part(body, "payload")
    name = safe(str(body.get("event", "")).replace(".", "_"))
    invitee_id = safe(str(payload.get("uri", "")).rsplit("/", 1)[-1])
    key = f"raw/calendly_events/dt={day(body.get('created_at'))}/{name}_{invitee_id}.json"
    common.put_json(key, {"received_at": received_at, "body": body})
    return key
