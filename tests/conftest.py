import json
import os
import sys
from datetime import date

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(ROOT, "local"), os.path.join(ROOT, "src", "lambdas"), os.path.join(ROOT, "src", "glue")]

import simulate  # noqa: E402  (sets the environment the Lambdas read)


@pytest.fixture(scope="session")
def cfg():
    with open(os.path.join(ROOT, "config", "pipeline_config.json")) as f:
        return json.load(f)


@pytest.fixture(scope="session")
def spark():
    from run_local import spark_session
    return spark_session()


@pytest.fixture
def world():
    return simulate.World(date(2026, 12, 20), days=7, viewers=30)


@pytest.fixture
def aws(world, monkeypatch):
    """In-memory AWS with the lake bucket, secret and alert table, and every web call answered by the fake world."""
    import common
    with simulate.mock_aws():
        simulate.reset_common()
        simulate.make_aws()
        monkeypatch.setattr(common, "http", world.http)
        yield simulate.boto3.client("s3")
        simulate.reset_common()
