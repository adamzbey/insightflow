"""Glue job 2: silver -> gold star schema and dashboard tables, loaded into Redshift, plus one line in the run log."""
import json
import sys
from datetime import datetime, timezone

import boto3
from awsglue.utils import getResolvedOptions
from pyspark.sql import SparkSession
from pyspark.sql import functions as F

import if_lake
import if_transforms as t

a = getResolvedOptions(sys.argv, ["bucket", "config_key", "artifact_bucket", "run_id", "process_date",
                                  "workgroup", "warehouse_db", "warehouse_secret", "load_role"])
a["run_id"] = a["run_id"].replace(":", "-")      # Spark cannot write to a path with a colon in it
s3 = boto3.client("s3")
cfg = json.loads(s3.get_object(Bucket=a["artifact_bucket"], Key=a["config_key"])["Body"].read())
spark = SparkSession.builder.config("spark.sql.session.timeZone", "UTC").getOrCreate()
spark.conf.set("spark.sql.session.timeZone", "UTC")

lake = f"s3://{a['bucket']}"
SILVER = ["crm_lead_version", "calendly_booking", "calendly_meeting_host", "wistia_media", "wistia_media_daily",
          "wistia_engagement", "wistia_visitor", "marketing_spend", "dq_quarantine"]
silver = {n: spark.read.parquet(f"{lake}/silver/{n}/run={a['run_id']}") for n in SILVER}
gold = t.build_gold(spark, silver, cfg)
written = if_lake.write_tables(gold, f"{lake}/gold", a["run_id"])

# Run log, the evidence for the 3 consecutive days. The file is saved only after the load worked, so it never claims
# a run that failed; the table gets the earlier files plus this run.
log = {"run_id": a["run_id"], "process_date": a["process_date"], "finished_at": datetime.now(timezone.utc).isoformat(),
       "leads": written["dim_lead"][1], "bookings": written["fact_booking"][1],
       "video_events": written["fact_media_engagement"][1], "spend_rows": written["fact_ad_spend"][1],
       "quarantined": silver["dq_quarantine"].count(),
       "newest_spend_date": str(silver["marketing_spend"].agg({"spend_date": "max"}).first()[0] or "")}
earlier = t.read_json(spark, f"{lake}/ops/runs/", t.RUNS).filter(F.col("run_id") != a["run_id"])
runs = earlier.unionByName(spark.createDataFrame([log], t.RUNS))
written.update(if_lake.write_tables({"ops_pipeline_run": runs}, f"{lake}/gold", a["run_id"]))

if_lake.load_warehouse(boto3.client("redshift-data"), written, a["load_role"], a["workgroup"], a["warehouse_db"], a["warehouse_secret"])
s3.put_object(Bucket=a["bucket"], Key=f"ops/runs/{a['run_id']}.json", Body=(json.dumps(log) + "\n").encode())
if_lake.drop_old_runs(s3, a["bucket"], "gold", written)
