"""Run the silver and gold steps on a laptop: local/lake/ -> local/output/{silver,gold}/<table>/*.parquet"""
import argparse
import json
import os
import shutil
import sys
from datetime import datetime, timezone

from pyspark.sql import SparkSession

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src", "glue"))
import if_transforms as t  # noqa: E402


def spark_session():
    s = (SparkSession.builder.master("local[2]").appName("insightflow").config("spark.sql.session.timeZone", "UTC")
         .config("spark.sql.shuffle.partitions", "4").config("spark.ui.enabled", "false").getOrCreate())
    s.sparkContext.setLogLevel("ERROR")
    return s


def run(spark, lake, out, cfg):
    shutil.rmtree(out, ignore_errors=True)
    silver, quarantine = t.build_silver(spark, lake, cfg)
    counts = {}

    def save(layer, tables):
        for name, df in tables.items():
            path = os.path.join(out, layer, name)
            df.coalesce(1).write.mode("overwrite").parquet(path)
            tables[name] = spark.read.parquet(path)
            counts[name] = tables[name].count()
    save("silver", silver)
    q = {"dq_quarantine": quarantine}
    save("silver", q)
    gold = t.build_gold(spark, silver, cfg)
    save("gold", gold)
    now = datetime.now(timezone.utc).isoformat()
    log = spark.createDataFrame([("local", now[:10], now, counts["dim_lead"], counts["fact_booking"], counts["fact_media_engagement"],
                                  counts["fact_ad_spend"], counts["dq_quarantine"],
                                  str(silver["marketing_spend"].agg({"spend_date": "max"}).first()[0] or ""))], t.RUNS)
    save("gold", {"ops_pipeline_run": log})
    return silver, gold, counts


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--lake", default=os.path.join(ROOT, "local", "lake"))
    ap.add_argument("--out", default=os.path.join(ROOT, "local", "output"))
    a = ap.parse_args()
    with open(os.path.join(ROOT, "config", "pipeline_config.json")) as f:
        cfg = json.load(f)
    for name, n in run(spark_session(), a.lake, a.out, cfg)[2].items():
        print(f"{name:28}{n:>8}")
