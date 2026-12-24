"""Glue job 2: silver -> gold star schema and dashboard tables, plus one line in the run log."""
import json
import sys
from datetime import datetime, timezone

import boto3
from awsglue.utils import getResolvedOptions
from pyspark.sql import SparkSession

import if_lake
import if_transforms as t

a = getResolvedOptions(sys.argv, ["bucket", "config_key", "artifact_bucket", "database", "run_id", "process_date"])
a["run_id"] = a["run_id"].replace(":", "-")      # Spark cannot write to a path with a colon in it
s3, glue = boto3.client("s3"), boto3.client("glue")
cfg = json.loads(s3.get_object(Bucket=a["artifact_bucket"], Key=a["config_key"])["Body"].read())
spark = SparkSession.builder.config("spark.sql.session.timeZone", "UTC").getOrCreate()
spark.conf.set("spark.sql.session.timeZone", "UTC")

lake = f"s3://{a['bucket']}"
SILVER = ["crm_lead_version", "calendly_booking", "calendly_meeting_host", "wistia_media", "wistia_media_daily",
          "wistia_engagement", "wistia_visitor", "marketing_spend", "dq_quarantine"]
silver = {n: spark.read.parquet(f"{lake}/silver/{n}/run={a['run_id']}") for n in SILVER}
written = if_lake.write_tables(t.build_gold(spark, silver, cfg), f"{lake}/gold", a["run_id"])

# Run log: one file per run. This is the evidence for the 7 consecutive days.
log = {"run_id": a["run_id"], "process_date": a["process_date"], "finished_at": datetime.now(timezone.utc).isoformat(),
       "leads": written["dim_lead"][2], "bookings": written["fact_booking"][2],
       "video_events": written["fact_media_engagement"][2], "spend_rows": written["fact_ad_spend"][2],
       "quarantined": silver["dq_quarantine"].count(),
       "newest_spend_date": str(silver["marketing_spend"].agg({"spend_date": "max"}).first()[0] or "")}
s3.put_object(Bucket=a["bucket"], Key=f"ops/runs/{a['run_id']}.json", Body=(json.dumps(log) + "\n").encode())
runs = t.read_json(spark, f"{lake}/ops/runs/", t.RUNS)
written.update(if_lake.write_tables({"ops_pipeline_run": runs}, f"{lake}/gold", a["run_id"]))

if_lake.publish(glue, a["database"], written)
if_lake.drop_old_runs(s3, a["bucket"], "gold", written)
