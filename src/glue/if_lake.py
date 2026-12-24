"""Write tables to S3 and load the gold ones into Redshift.

Each run writes to its own folder (.../<table>/run=<run_id>/). Redshift is loaded in one transaction, after every
file is written, so the dashboard sees yesterday's tables until all of today's are in.
"""
import time

KEEP_RUNS = 7


def write_tables(tables: dict, root: str, run_id: str) -> dict:
    """Returns {table: (location, row count)}."""
    done = {}
    for name, df in tables.items():
        location = f"{root}/{name}/run={run_id}"
        df.coalesce(1).write.mode("overwrite").parquet(location)
        rows = df.sparkSession.read.parquet(location).count()
        done[name] = (location, rows)
        print(f"wrote {name}: {rows} rows")
    return done


def load_statements(written: dict, role: str) -> list:
    """Replace the rows of every table. DELETE, not TRUNCATE: TRUNCATE commits at once and would break the transaction."""
    sql = []
    for name, (location, _) in written.items():
        sql += [f"DELETE FROM gold.{name}", f"COPY gold.{name} FROM '{location}/' IAM_ROLE '{role}' FORMAT AS PARQUET"]
    return sql


def load_warehouse(client, written: dict, role: str, workgroup: str, database: str, secret: str, wait_seconds=5, limit_seconds=1200):
    """The Data API runs a batch (40 statements at most) as one transaction: all tables change, or none."""
    sql = load_statements(written, role)
    run = client.batch_execute_statement(WorkgroupName=workgroup, Database=database, SecretArn=secret, Sqls=sql, StatementName="insightflow-load")
    deadline = time.time() + limit_seconds
    while True:
        state = client.describe_statement(Id=run["Id"])
        if state["Status"] == "FINISHED":
            print(f"loaded {len(written)} tables into Redshift")
            return
        if state["Status"] in ("FAILED", "ABORTED"):
            why = [f"{s.get('QueryString', '')[:80]}: {s['Error']}" for s in state.get("SubStatements", []) if s.get("Error")]
            raise RuntimeError(f"Redshift load {state['Status']}, nothing was changed. {state.get('Error', '')} {' | '.join(why)}")
        if time.time() > deadline:
            raise RuntimeError(f"Redshift load {run['Id']} is still {state['Status']} after {limit_seconds} seconds")
        time.sleep(wait_seconds)


def drop_old_runs(s3, bucket: str, prefix: str, tables):
    """Keep the newest KEEP_RUNS runs of each table (run ids sort by time)."""
    for name in tables:
        base = f"{prefix}/{name}/"
        runs = sorted(p["Prefix"] for page in s3.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=base, Delimiter="/")
                      for p in page.get("CommonPrefixes", []))
        for old in runs[:-KEEP_RUNS]:
            for page in s3.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=old):
                s3.delete_objects(Bucket=bucket, Delete={"Objects": [{"Key": o["Key"]} for o in page["Contents"]]})
