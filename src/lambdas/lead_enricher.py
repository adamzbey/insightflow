"""Runs 10 minutes after a CRM event lands (S3 -> SQS delay queue -> here).

Look up the lead owner, merge it with the lead on lead_id, save the result, and alert the sales team once.
SQS and S3 can both deliver twice, so each alert is claimed in DynamoDB before it is sent.
"""
import json
import os
import time
import urllib.error
import urllib.parse
from datetime import datetime, timezone

import common

TOPIC_ARN = os.environ.get("LEAD_TOPIC_ARN", "")
TABLE = os.environ.get("NOTIFY_TABLE", "")
# After this many tries the lead goes out marked "Not assigned yet" instead of being lost.
MAX_OWNER_TRIES = int(os.environ.get("MAX_OWNER_TRIES", "4"))
LEASE_SECONDS = 120


class OwnerNotReady(Exception):
    pass


def handler(event, _context):
    """Partial batch response: only the messages that failed go back to the queue."""
    failed = []
    for msg in event["Records"]:
        try:
            tries = int(msg.get("attributes", {}).get("ApproximateReceiveCount", 1))
            for rec in json.loads(msg["body"]).get("Records", []):      # s3:TestEvent has no Records
                process(urllib.parse.unquote_plus(rec["s3"]["object"]["key"]), tries)
        except Exception as e:   # noqa: BLE001 - every failure means "retry this message"
            common.log("will retry", message_id=msg["messageId"], error=f"{type(e).__name__}: {e}")
            failed.append({"itemIdentifier": msg["messageId"]})
    return {"batchItemFailures": failed}


def process(key, tries=1):
    lead = common.get_json(key)
    if lead is None:
        common.log("source file is gone, nothing to do", key=key)
        return
    owner = lookup_owner(lead["lead_id"])
    if owner is None and tries < MAX_OWNER_TRIES:
        raise OwnerNotReady(lead["lead_id"])

    merged = {**lead,
              "lead_email": (owner or {}).get("lead_email"),
              "lead_owner": (owner or {}).get("lead_owner"),
              "funnel": (owner or {}).get("funnel") or lead.get("funnel"),
              "owner_status": "assigned" if (owner or {}).get("lead_owner") else "not_assigned",
              "enriched_at": datetime.now(timezone.utc).isoformat()}
    common.put_json(f"target/crm_history/{lead['lead_id']}_{lead['event_id']}.json", merged)
    current_key = f"target/crm/{lead['lead_id']}.json"
    current = common.get_json(current_key)
    if current is None or current["event_at"] <= lead["event_at"]:      # events can arrive out of order
        common.put_json(current_key, merged)

    if lead["action"] == "created":
        notify(merged)


def lookup_owner(lead_id):
    url = f"{common.config()['lead_owner_base_url']}/{lead_id}.json"
    try:
        owner = json.loads(common.http(url))
    except urllib.error.HTTPError as e:
        if e.code in (403, 404):        # this public bucket answers 403 for a file that does not exist
            return None
        raise
    if owner.get("lead_id") != lead_id:
        raise ValueError(f"owner file for {lead_id} holds {owner.get('lead_id')}")
    return owner


# ---------------------------------------------------------------- alerts
def alert_text(m):
    return "\n".join(["New Lead Alert",
                      f"Name: {m['display_name'] or 'Unknown'}",
                      f"Lead ID: {m['lead_id']}",
                      f"Created Date: {m['date_created']}",
                      f"Label: {m['status_label']}",
                      f"Email: {m['lead_email'] or 'Not available'}",
                      f"Lead Owner: {m['lead_owner'] or 'Not assigned yet'}",
                      f"Funnel: {m['funnel'] or 'Unknown'}"])


def notify(merged):
    text = alert_text(merged)
    slack_url = common.secrets().get("slack_webhook_url")
    if slack_url:
        # &, < and > are control characters in Slack messages
        safe = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        once(merged["lead_id"], "slack", lambda: common.http(
            slack_url, {"Content-Type": "application/json"}, json.dumps({"text": safe}).encode()))
    if TOPIC_ARN:
        once(merged["lead_id"], "email", lambda: common.client("sns").publish(
            TopicArn=TOPIC_ARN, Subject="New Lead Alert", Message=text))


def once(lead_id, channel, send):
    """Claim, send, mark as sent. A claim left by a crashed run expires, so the alert is still retried."""
    ddb = common.client("dynamodb")
    item = {"pk": {"S": f"{lead_id}#{channel}"}}
    now = int(time.time())
    try:
        ddb.put_item(
            TableName=TABLE,
            Item={**item, "state": {"S": "sending"}, "lease": {"N": str(now + LEASE_SECONDS)}},
            ConditionExpression="attribute_not_exists(pk) OR (#s = :sending AND lease < :now)",
            ExpressionAttributeNames={"#s": "state"},
            ExpressionAttributeValues={":sending": {"S": "sending"}, ":now": {"N": str(now)}})
    except ddb.exceptions.ConditionalCheckFailedException:
        state = ddb.get_item(TableName=TABLE, Key=item, ConsistentRead=True).get("Item", {})
        if state.get("state", {}).get("S") == "sent":
            common.log("alert already sent", lead_id=lead_id, channel=channel)
            return
        raise RuntimeError("another worker is sending this alert") from None
    try:
        send()
    except Exception:
        ddb.delete_item(TableName=TABLE, Key=item)      # release the claim so the retry can send
        raise
    ddb.put_item(TableName=TABLE, Item={**item, "state": {"S": "sent"}, "sent_at": {"N": str(int(time.time()))}})
    common.log("alert sent", lead_id=lead_id, channel=channel)
