"""Write tables to the lake and publish them in the Glue Data Catalog.

Each run writes to its own folder (.../<table>/run=<run_id>/). The catalog is pointed at the new folder
only after every table of the layer is written, so readers never see a half-finished run.
"""
KEEP_RUNS = 7


def write_tables(tables: dict, root: str, run_id: str) -> dict:
    """Returns {table: (location, [(column, type)], row count)}."""
    done = {}
    for name, df in tables.items():
        location = f"{root}/{name}/run={run_id}"
        df.coalesce(1).write.mode("overwrite").parquet(location)
        rows = df.sparkSession.read.parquet(location).count()
        done[name] = (location, df.dtypes, rows)
        print(f"wrote {name}: {rows} rows")
    return done


def publish(glue, database: str, written: dict):
    for name, (location, columns, rows) in written.items():
        table = {
            "Name": name, "TableType": "EXTERNAL_TABLE",
            "Parameters": {"classification": "parquet", "EXTERNAL": "TRUE", "recordCount": str(rows)},
            "StorageDescriptor": {
                "Columns": [{"Name": c, "Type": t} for c, t in columns], "Location": location.replace("s3a://", "s3://") + "/",
                "InputFormat": "org.apache.hadoop.hive.ql.io.parquet.MapredParquetInputFormat",
                "OutputFormat": "org.apache.hadoop.hive.ql.io.parquet.MapredParquetOutputFormat",
                "SerdeInfo": {"SerializationLibrary": "org.apache.hadoop.hive.ql.io.parquet.serde.ParquetHiveSerDe"}}}
        try:
            glue.update_table(DatabaseName=database, TableInput=table)
        except glue.exceptions.EntityNotFoundException:
            glue.create_table(DatabaseName=database, TableInput=table)


def drop_old_runs(s3, bucket: str, prefix: str, tables):
    """Keep the newest KEEP_RUNS runs of each table (run ids sort by time)."""
    for name in tables:
        base = f"{prefix}/{name}/"
        runs = sorted(p["Prefix"] for page in s3.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=base, Delimiter="/")
                      for p in page.get("CommonPrefixes", []))
        for old in runs[:-KEEP_RUNS]:
            for page in s3.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=old):
                s3.delete_objects(Bucket=bucket, Delete={"Objects": [{"Key": o["Key"]} for o in page["Contents"]]})
