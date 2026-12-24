import json

import common
import lead_enricher
import pytest
import simulate
import spend_ingest
import webhook_receiver
import wistia_ingest


def keys(s3, prefix=""):
    return [o["Key"] for p in s3.get_paginator("list_objects_v2").paginate(Bucket=common.BUCKET, Prefix=prefix) for o in p.get("Contents", [])]


def close_body(world, action="created", lead="lead_ABC", ev="ev_1"):
    body = world.close_event(lead, "Ada Holt", world.moment(), "YT DE ACADEMY Direct VSL", action)
    body["event"]["id"] = ev
    return body


def send(*bodies):
    """Returns the ids of the messages that go back to the queue."""
    return [f["itemIdentifier"] for f in webhook_receiver.close_handler(simulate.intake_event(*bodies), None)["batchItemFailures"]]


# ---------------------------------------------------------------- receiver
def test_lead_is_saved_under_the_name_the_brief_asks_for(aws, world):
    body = close_body(world)
    assert send(body) == []
    assert "source/crm/crm_event_lead_ABC.json" in keys(aws)
    assert send(body) == []                                    # Close retries: same objects, no copies
    assert len(keys(aws)) == 2


def test_update_does_not_overwrite_the_created_file(aws, world):
    send(close_body(world))
    send(close_body(world, "updated", ev="ev_2"))
    assert common.get_json("source/crm/crm_event_lead_ABC.json")["action"] == "created"
    assert "source/crm/updates/crm_event_lead_ABC_ev_2.json" in keys(aws)


def test_events_that_can_never_work_are_kept_apart_and_not_retried(aws, world):
    other_org = close_body(world)
    other_org["event"]["organization_id"] = "orga_other"
    assert send(other_org, close_body(world, lead="../../gold/x"), "not json", "[1]", {"event": None}) == []
    assert not [k for k in keys(aws) if not k.startswith("raw/rejected/close/")]
    reasons = [common.get_json(k)["reason"] for k in keys(aws)]
    assert reasons == ["unknown Close organization", "missing or malformed id", "body is not JSON", "body is not a JSON object", "unknown Close organization"]


def test_when_s3_fails_only_that_message_returns_to_its_queue(aws, world, monkeypatch):
    working = common.put_json

    def broken(key, obj):
        if "ev_bad" in key:
            raise OSError("S3 is down")
        working(key, obj)
    monkeypatch.setattr(common, "put_json", broken)
    good, bad = close_body(world, lead="lead_1", ev="ev_good"), close_body(world, lead="lead_2", ev="ev_bad")
    assert send(good, bad) == ["m1"]
    monkeypatch.setattr(common, "put_json", working)
    assert send(bad) == []                                      # the replay from the dead-letter queue
    assert "source/crm/crm_event_lead_2.json" in keys(aws)


def test_booking_is_saved_once_even_when_replayed(aws, world):
    for _ in range(2):
        assert webhook_receiver.calendly_handler(simulate.intake_event(world.calendly[0]), None) == {"batchItemFailures": []}
    (key,) = keys(aws)
    assert key.startswith("raw/calendly_events/dt=") and common.get_json(key)["body"] == world.calendly[0]


# ---------------------------------------------------------------- enricher
def enrich(key, tries=1):
    return lead_enricher.handler(simulate.sqs_event(key, tries), None)["batchItemFailures"]


KEY = "source/crm/crm_event_lead_ABC.json"
OWNER = {"lead_id": "lead_ABC", "lead_email": "ada@example.com", "lead_owner": "Dana Holt", "funnel": "YT"}


def test_alert_has_every_field_and_goes_out_once(aws, world):
    send(close_body(world))
    world.owners["lead_ABC"] = OWNER
    assert enrich(KEY) == [] and enrich(KEY) == []              # delivered twice
    assert len(world.slack) == 1
    for part in ("Name: Ada Holt", "Lead ID: lead_ABC", "Created Date: ", "Label: Potential", "Email: ada@example.com", "Lead Owner: Dana Holt", "Funnel: YT"):
        assert part in world.slack[0]
    assert common.get_json("target/crm/lead_ABC.json")["lead_owner"] == "Dana Holt"


def test_missing_owner_is_retried_then_sent_as_unassigned(aws, world):
    send(close_body(world))
    assert len(enrich(KEY, tries=1)) == 1 and world.slack == []
    assert enrich(KEY, tries=4) == []
    assert "Lead Owner: Not assigned yet" in world.slack[0]


def test_failed_alert_is_retried(aws, world, monkeypatch):
    send(close_body(world))
    world.owners["lead_ABC"] = OWNER
    working = common.http

    def slack_down(url, *a, **k):
        if "slack" in url:
            raise OSError("down")
        return working(url, *a, **k)
    monkeypatch.setattr(common, "http", slack_down)
    assert len(enrich(KEY)) == 1
    monkeypatch.setattr(common, "http", working)
    assert enrich(KEY) == [] and len(world.slack) == 1


def test_owner_file_for_another_lead_is_never_used(aws, world):
    send(close_body(world))
    world.owners["lead_ABC"] = {**OWNER, "lead_id": "lead_XYZ"}
    assert len(enrich(KEY, tries=9)) == 1 and world.slack == []


def test_update_changes_owner_without_a_second_alert(aws, world):
    send(close_body(world))
    world.owners["lead_ABC"] = OWNER
    enrich(KEY)
    later = close_body(world, "updated", ev="ev_2")
    later["event"]["date_created"] = "2027-01-01T00:00:00"
    send(later)
    world.owners["lead_ABC"] = {**OWNER, "lead_owner": "Sam Ortiz"}
    assert enrich("source/crm/updates/crm_event_lead_ABC_ev_2.json") == []
    assert common.get_json("target/crm/lead_ABC.json")["lead_owner"] == "Sam Ortiz"
    enrich(KEY)                                                  # the older event arrives again, late
    assert common.get_json("target/crm/lead_ABC.json")["event_id"] == "ev_2"
    assert len(world.slack) == 1


# ---------------------------------------------------------------- batch ingestion
def test_wistia_reads_every_page_and_is_incremental(aws, world, monkeypatch, cfg):
    small = {**cfg, "wistia": {**cfg["wistia"], "per_page": 3, "start_date": "2026-12-10"}}
    monkeypatch.setattr(common, "_config", small)
    assert wistia_ingest.handler({"process_date": "2026-12-20"}, None)["done"]
    got = {json.loads(line)["event_key"] for k in keys(aws, "raw/wistia_events/")
           for line in aws.get_object(Bucket=common.BUCKET, Key=k)["Body"].read().decode().splitlines()}
    assert got == {e["event_key"] for e in world.video_events if e["received_at"][:10] >= "2026-12-10" and e["received_at"][:10] <= "2026-12-21"}
    before = len(keys(aws, "raw/wistia_events/"))
    days = []
    real = wistia_ingest.fetch_events
    monkeypatch.setattr(wistia_ingest, "fetch_events", lambda m, d, c: days.append(str(d)) or real(m, d, c))
    wistia_ingest.handler({"process_date": "2026-12-20"}, None)
    assert set(days) == {"2026-12-18", "2026-12-19", "2026-12-20"}
    assert len(keys(aws, "raw/wistia_events/")) == before


def test_wistia_stops_before_the_time_limit_and_continues(aws, world):
    class Ctx:
        calls = 0

        def get_remaining_time_in_millis(self):
            self.calls += 1
            return 900_000 if self.calls % 9 else 0
    rounds, out = 0, {"done": False}
    while not out["done"]:
        out = wistia_ingest.handler({"process_date": "2026-12-20", "round": rounds}, Ctx())
        rounds += 1
        assert rounds < 30
    assert rounds > 1
    assert len(keys(aws, "raw/wistia_events/")) == 2 * 50        # 1 Nov to 20 Dec, two videos


def test_spend_copies_only_new_files(aws, world):
    assert spend_ingest.handler({}, None)["copied"] == 6
    assert spend_ingest.handler({}, None)["copied"] == 1         # only the newest is read again


def test_http_retries_server_errors_but_not_client_errors(monkeypatch):
    import io
    import urllib.error
    calls = []

    def fake(code):
        def opener(*_a, **_k):
            calls.append(code)
            raise urllib.error.HTTPError("u", code, "x", {}, io.BytesIO())
        return opener
    monkeypatch.setattr(common.time, "sleep", lambda _s: None)
    for code, tries in ((503, 4), (429, 4), (404, 1)):
        calls.clear()
        monkeypatch.setattr(common.urllib.request, "urlopen", fake(code))
        with pytest.raises(urllib.error.HTTPError):
            common.http("https://x.test")
        assert len(calls) == tries
