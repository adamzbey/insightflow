"""Business rules, checked on small hand-made lakes."""
import json
import os
from datetime import date

import if_transforms as t
import pytest

FB = "79652b8a-1688-4d0b-ba8f-733c70856de4"


def write(lake, key, *rows):
    path = os.path.join(lake, key)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.writelines(json.dumps(r) + "\n" for r in rows)


def calendly(inv, event="invitee.created", at="2026-12-10T03:30:00Z", email="Ada@Example.com ", event_type=FB, old=None, utm="facebook", meeting=None):
    return {"received_at": at, "body": {"created_at": at, "event": event, "payload": {
        "uri": f"https://x/scheduled_events/m/invitees/{inv}", "email": email, "name": "Ada", "created_at": "2026-12-10T03:30:00Z", "old_invitee": old,
        "tracking": {"utm_source": utm, "utm_campaign": "c1"},
        "scheduled_event": {"uri": f"https://x/scheduled_events/{meeting or 'm' + inv}", "name": "Call", "event_type": f"https://x/event_types/{event_type}",
                            "start_time": "2026-12-15T17:00:00Z", "end_time": "2026-12-15T18:00:00Z",
                            "event_memberships": [{"user": "https://x/users/u1", "user_name": "Dana"}]}}}}


def lead(ev, at, owner, email="ada@example.com", action="created"):
    return {"event_id": ev, "action": action, "event_at": at, "lead_id": "lead_1", "display_name": "Ada", "status_label": "Potential",
            "date_created": "2026-12-10T01:00:00+00:00", "funnel": "YT DE ACADEMY Direct VSL", "lead_email": email, "lead_owner": owner, "enriched_at": at}


@pytest.fixture(scope="module")
def built(spark, cfg, tmp_path_factory):
    lake = str(tmp_path_factory.mktemp("lake"))
    c = "raw/calendly_events/dt=2026-12-10/"
    write(lake, c + "a.json", calendly("a"))
    write(lake, c + "a2.json", calendly("a", "invitee.canceled", "2026-12-09T00:00:00Z"))        # cancel seen with an earlier time
    write(lake, c + "b.json", calendly("b", old="https://x/invitees/a"))                          # reschedule
    write(lake, c + "c.json", calendly("c", email="other@example.com", event_type="none", utm=None))
    write(lake, c + "d.json", calendly("d", email="g1@example.com", meeting="group"), calendly("e", email="g2@example.com", meeting="group"))
    write(lake, "target/crm_history/1.json", lead("ev1", "2026-12-10T01:00:00", "Dana"))
    write(lake, "target/crm_history/2.json", lead("ev2", "2026-12-11T01:00:00", "Sam", action="updated"))
    write(lake, "target/crm_history/3.json", lead("ev3", "2026-12-12T01:00:00", None, email=None, action="updated"))
    write(lake, "raw/spend/spend_data_2026-12-09.json", {"date": "2026-12-09", "channel": "facebook_paid_ads", "spend": 100.0, "file_date": "2026-12-09"})
    write(lake, "raw/spend/spend_data_2026-12-10.json",
          {"date": "2026-12-09", "channel": "facebook_paid_ads", "spend": 120.0, "file_date": "2026-12-10"},      # corrected
          {"date": "2026-11-01", "channel": "facebook_paid_ads", "spend": 999.0, "file_date": "2026-12-10"},      # before the webhook existed
          {"date": "2026-12-10", "channel": "facebook_paid_ads", "spend": -5.0, "file_date": "2026-12-10"},
          {"date": "2026-12-10", "channel": "myspace", "spend": 5.0, "file_date": "2026-12-10"})
    ev = {"event_key": "k1", "visitor_key": "v1", "received_at": "2026-12-10T00:10:00Z", "media_id": "m1", "percent_viewed": 0.8,
          "email": "ADA@example.com", "embed_url": "https://x/?a=1&utm_source=fb&utm_campaign=z"}
    write(lake, "raw/wistia_events/dt=2026-12-09/m1.json", ev, {**ev, "event_key": "k2", "percent_viewed": 7})
    write(lake, "raw/wistia_events/dt=2026-12-10/m1.json", ev)                                    # same event in two daily files
    silver, bad = t.build_silver(spark, lake, cfg)
    gold = t.build_gold(spark, silver, cfg)
    return {k: v.toPandas() for k, v in {**silver, **gold, "bad": bad}.items()}


def test_bad_rows_are_set_aside_with_a_reason(built):
    assert sorted(built["bad"].dq_reason) == ["missing or negative spend", "percent_viewed outside 0-1", "unknown channel"]


def test_booking_time_zone_channel_and_cancel(built):
    a = built["fact_booking"].set_index("booking_id").loc["a"]
    assert a.booking_date == date(2026, 12, 9) and a.booking_hour == 22 and a.booking_weekday == "Wednesday"       # 03:30 UTC
    assert a.channel == "facebook_paid_ads" and a.is_canceled
    c = built["fact_booking"].set_index("booking_id").loc["c"]
    assert c.channel == "other" and not c.is_campaign


def test_reschedule_is_not_a_second_booking(built):
    m = built["mart_channel_daily"].set_index(["date", "channel"]).loc[(date(2026, 12, 9), "facebook_paid_ads")]
    assert (m.bookings, m.canceled) == (3, 1)           # a, d, e
    assert float(m.spend) == 120.0 and m.in_cpb_window


def test_spend_before_the_webhook_is_left_out_of_cost_per_booking(built):
    m = built["mart_channel_daily"].set_index("date").loc[date(2026, 11, 1)]
    assert not m.in_cpb_window


def test_group_meeting_counts_once_for_the_host(built):
    assert built["mart_meeting_load_weekly"].meetings.tolist() == [3]     # b, c and the group call; a was canceled


def test_shared_dimensions_cover_every_fact(built):
    dates, channels = set(built["dim_date"].date), set(built["dim_channel"].channel)
    for table, col in (("fact_booking", "booking_date"), ("fact_ad_spend", "spend_date"), ("fact_media_engagement", "view_date"), ("fact_meeting", "meeting_date")):
        assert set(built[table][col]) <= dates
        if "channel" in built[table]:
            assert set(built[table].channel) <= channels
    assert set(built["fact_meeting"].employee_id) <= set(built["dim_employee"].employee_id)
    assert len(dates) == (max(dates) - min(dates)).days + 1


def test_repeated_video_events_count_once(built):
    assert built["fact_media_engagement"].event_key.tolist() == ["k1"]
    assert built["fact_media_engagement"].channel[0] == "facebook_paid_ads"


def test_owner_history_and_last_known_owner(built):
    h = built["fact_lead_owner_change"].sort_values("event_at")
    assert h.new_owner.tolist() == ["Dana", "Sam"]
    assert built["dim_lead"].lead_owner.tolist() == ["Sam"] and built["dim_lead"].email_masked[0] == "a***@example.com"


def test_one_person_across_three_systems(built):
    j = built["mart_lead_journey"].dropna(subset=["lead_id"])
    assert len(j) == 1
    r = j.iloc[0]
    assert r.best_percent_viewed == 0.8 and r.bookings == 1 and r.channel == "facebook_paid_ads" and r.hours_lead_to_booking == 2.5


def test_gold_never_holds_plain_emails(built):
    gold = [k for k in built if k.startswith(("fact_", "dim_", "mart_"))]
    assert len(gold) > 10
    for k in gold:
        text = built[k].to_csv()
        assert "ada@example.com" not in text.lower() and "other@example.com" not in text


def test_empty_lake_builds_empty_tables(spark, cfg, tmp_path):
    from run_local import run
    _, _, counts = run(spark, str(tmp_path / "none"), str(tmp_path / "out"), cfg)
    assert counts["mart_channel_daily"] == 0 and counts["dim_date"] == 0 and counts["fact_booking"] == 0


def test_match_rate_keeps_people_who_match_nobody(built):
    m = built["mart_match_rate"].set_index("source")
    assert m.loc["wistia"][["people", "with_email", "matched"]].tolist() == [1, 1, 1]
    assert m.loc["close"].pct_matched == 100
    assert m.loc["calendly"][["people", "matched"]].tolist() == [4, 1]       # Ada, and three people only Calendly knows


def test_paid_channel_without_bookings_keeps_its_spend(spark, cfg, tmp_path):
    lake = str(tmp_path)
    write(lake, "raw/calendly_events/dt=2026-12-10/x.json", calendly("x", event_type="none", utm=None))      # only an unpaid booking so far
    write(lake, "raw/spend/a.json", {"date": "2026-12-10", "channel": "tiktok_paid_ads", "spend": 50.0, "file_date": "2026-12-10"})
    silver, _ = t.build_silver(spark, lake, cfg)
    (row,) = t.build_gold(spark, silver, cfg)["mart_channel_daily"].collect()
    assert (float(row.spend), row.bookings, row.in_cpb_window) == (50.0, 0, True)


def test_canceling_an_old_booking_does_not_stretch_the_cost_window(spark, cfg, tmp_path):
    lake = str(tmp_path)
    write(lake, "raw/calendly_events/dt=2026-12-20/x.json", calendly("x", "invitee.canceled", "2026-12-20T17:00:00Z"))      # booked on the 9th
    write(lake, "raw/spend/a.json", *[{"date": f"2026-12-{d}", "channel": "facebook_paid_ads", "spend": 50.0, "file_date": "2026-12-20"} for d in ("09", "19", "20")])
    silver, _ = t.build_silver(spark, lake, cfg)
    rows = t.build_gold(spark, silver, cfg)["mart_channel_daily"].filter("spend is not null and in_cpb_window").collect()
    assert [r.date for r in rows] == [date(2026, 12, 20)]
