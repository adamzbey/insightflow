"""The Redshift side: table definitions, the load transaction, and reading results back. Redshift itself is faked here."""
import os
import re
import sys

import if_lake
import if_transforms as t
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(ROOT, "scripts"), os.path.join(ROOT, "dashboard")]
import run_sql  # noqa: E402
import warehouse  # noqa: E402

TYPES = {"string": "varchar(max)", "int": "integer", "double": "double precision"}


def defined():
    out = {}
    for s in run_sql.statements(os.path.join(ROOT, "sql", "schema", "gold_tables.sql")):
        m = re.match(r"CREATE TABLE IF NOT EXISTS gold\.(\w+) \((.*),\s*PRIMARY KEY \(([^)]*)\)\s*\)$", s, re.S)
        if m:
            out[m[1]] = [tuple(c.strip().split(" ", 1)) for c in m[2].split(",\n")]
            assert set(m[3].split(", ")) <= {c for c, _ in out[m[1]]}
    return out


def test_table_definitions_match_what_spark_writes(spark, cfg, tmp_path):
    silver, _ = t.build_silver(spark, str(tmp_path / "none"), cfg)
    gold = {**t.build_gold(spark, silver, cfg), "ops_pipeline_run": spark.createDataFrame([], t.RUNS)}
    assert defined() == {name: [(c, TYPES.get(k, k)) for c, k in df.dtypes] for name, df in gold.items()}
    assert 2 * len(gold) <= 40          # the Data API takes 40 statements per transaction


class FakeRedshift:
    def __init__(self, *states, pages=()):
        self.states, self.pages, self.sent = list(states), list(pages), None

    def batch_execute_statement(self, **kw):
        self.sent = kw
        return {"Id": "1"}

    execute_statement = batch_execute_statement

    def describe_statement(self, Id):
        return self.states.pop(0)

    def get_statement_result(self, Id, NextToken=None):
        return self.pages[int(NextToken or 0)]


def load(client):
    if_lake.load_warehouse(client, {"dim_lead": ("s3://b/gold/dim_lead/run=1", 5)}, "arn:role", "wg", "db", "sec", wait_seconds=0)


def test_load_replaces_rows_in_one_batch():
    client = FakeRedshift({"Status": "STARTED"}, {"Status": "FINISHED"})
    load(client)
    assert client.sent["Sqls"] == ["DELETE FROM gold.dim_lead",
                                   "COPY gold.dim_lead FROM 's3://b/gold/dim_lead/run=1/' IAM_ROLE 'arn:role' FORMAT AS PARQUET"]


def test_failed_load_stops_the_run_and_says_why():
    with pytest.raises(RuntimeError, match="nothing was changed.*COPY gold.dim_lead: bad column"):
        load(FakeRedshift({"Status": "FAILED", "Error": "x", "SubStatements": [{"QueryString": "COPY gold.dim_lead", "Error": "bad column"}]}))


def test_query_reads_every_page_and_nulls():
    meta = [{"name": "channel", "typeName": "varchar"}, {"name": "n", "typeName": "int8"}]
    client = FakeRedshift({"Status": "FINISHED", "HasResultSet": True}, pages=[
        {"ColumnMetadata": meta, "Records": [[{"stringValue": "a"}, {"longValue": 1}]], "NextToken": "1"},
        {"ColumnMetadata": meta, "Records": [[{"isNull": True}, {"longValue": 0}]]}])
    assert warehouse.query("SELECT 1", "wg", "db", client=client) == ([("channel", "varchar"), ("n", "int8")], [["a", 1], [None, 0]])
