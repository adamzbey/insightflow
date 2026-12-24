"""Glue job 1: raw JSON -> clean silver tables, bad rows to quarantine, stop if too many rows are bad."""
import json
import sys

import boto3
from awsglue.utils import getResolvedOptions
from pyspark.sql import SparkSession

import if_lake
import if_transforms as t

a = getResolvedOptions(sys.argv, ["bucket", "config_key", "artifact_bucket", "database", "run_id"])
a["run_id"] = a["run_id"].replace(":", "-")      # Spark cannot write to a path with a colon in it
s3, glue = boto3.client("s3"), boto3.client("glue")
cfg = json.loads(s3.get_object(Bucket=a["artifact_bucket"], Key=a["config_key"])["Body"].read())
spark = SparkSession.builder.config("spark.sql.session.timeZone", "UTC").getOrCreate()
spark.conf.set("spark.sql.session.timeZone", "UTC")

lake = f"s3://{a['bucket']}"
tables, quarantine = t.build_silver(spark, lake, cfg)
written = if_lake.write_tables({**tables, "dq_quarantine": quarantine}, f"{lake}/silver", a["run_id"])

bad = written["dq_quarantine"][2]
good = sum(v[2] for k, v in written.items() if k != "dq_quarantine")
pct = 100 * bad / max(1, good + bad)
print(f"quarantined {bad} of {good + bad} rows ({pct:.2f}%)")
if pct > cfg["max_quarantine_pct"]:
    raise RuntimeError(f"DQ gate: {pct:.1f}% of rows are bad, the limit is {cfg['max_quarantine_pct']}%. Nothing was published.")
if_lake.publish(glue, a["database"], written)
if_lake.drop_old_runs(s3, a["bucket"], "silver", written)
