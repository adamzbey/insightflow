"""Run SQL in Redshift Serverless through the Data API: no database password and no network path needed, only an AWS role."""
import time


def query(sql, workgroup, database, secret=None, client=None, wait_seconds=0.5):
    """Returns (columns, rows). columns = [(name, type)]. Without a secret it connects as the caller's own AWS identity."""
    if client is None:
        import boto3
        client = boto3.client("redshift-data")
    who = {"SecretArn": secret} if secret else {}
    run = client.execute_statement(WorkgroupName=workgroup, Database=database, Sql=sql, **who)["Id"]
    while (state := client.describe_statement(Id=run))["Status"] not in ("FINISHED", "FAILED", "ABORTED"):
        time.sleep(wait_seconds)
    if state["Status"] != "FINISHED":
        raise RuntimeError(state.get("Error") or state["Status"])
    if not state.get("HasResultSet"):
        return [], []
    columns, rows, more = [], [], {}
    while True:
        page = client.get_statement_result(Id=run, **more)
        columns = [(c["name"], c["typeName"]) for c in page["ColumnMetadata"]]
        rows += [[None if "isNull" in f else next(iter(f.values())) for f in r] for r in page["Records"]]
        if not page.get("NextToken"):
            return columns, rows
        more = {"NextToken": page["NextToken"]}
