"""Webhooks in, dashboard numbers out: the whole path, compared with what the simulator really made."""
import glob
import os
from datetime import date

import duckdb
import pytest
import simulate

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@pytest.fixture(scope="module")
def db(spark, cfg, tmp_path_factory):
    from run_local import run
    base = tmp_path_factory.mktemp("e2e")
    w = simulate.World(date(2026, 12, 20), days=14, viewers=200, seed=3)
    simulate.run(w, str(base / "lake"))
    run(spark, str(base / "lake"), str(base / "out"), cfg)
    con = duckdb.connect()
    con.execute("CREATE SCHEMA gold")
    for d in glob.glob(str(base / "out" / "gold" / "*")):
        con.execute(f"CREATE VIEW gold.{os.path.basename(d)} AS SELECT * FROM read_parquet('{d}/*.parquet')")
    return w, con


def query(con, name):
    path = glob.glob(os.path.join(ROOT, "sql", "redshift", f"{name}*.sql"))[0]
    with open(path) as f:
        return con.execute(f.read()).df()


def test_nothing_is_lost_or_doubled(db):
    w, con = db
    created = [c["payload"] for c in w.calendly if c["event"] == "invitee.created"]
    campaign = [p for p in created if p["tracking"]["utm_source"]]
    assert con.execute("SELECT count(*) FROM gold.dim_lead").fetchone()[0] == len(w.crm)
    assert con.execute("SELECT count(*) FROM gold.fact_booking").fetchone()[0] == len(created)
    assert query(con, "01").bookings.sum() == len(campaign)
    assert con.execute("SELECT count(*) FROM gold.fact_media_engagement").fetchone()[0] == len(w.video_events)
    assert len(w.slack) == len(w.crm)


def test_cost_per_booking_matches_a_hand_count(db):
    _, con = db
    got = query(con, "02").set_index("channel")
    assert len(got) == 3
    for ch, row in got.iterrows():
        spend, n = con.execute("""SELECT (SELECT sum(spend) FROM gold.fact_ad_spend WHERE channel = $1 AND spend_date BETWEEN lo AND hi),
            (SELECT count(*) FROM gold.fact_booking WHERE channel = $1 AND is_campaign AND NOT is_reschedule AND booking_date BETWEEN lo AND hi)
            FROM (SELECT (SELECT min(booking_date) FROM gold.fact_booking) lo, (SELECT max(spend_date) FROM gold.fact_ad_spend) hi)""", [ch]).fetchone()
        assert row.cost_per_booking == pytest.approx(float(spend) / n, abs=0.01)


@pytest.mark.parametrize("name", sorted(os.path.basename(p)[:2] for p in glob.glob(os.path.join(ROOT, "sql", "redshift", "*.sql"))))
def test_every_metric_query_returns_rows(db, name):
    assert len(query(db[1], name)) > 0
