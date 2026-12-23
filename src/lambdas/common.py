"""Helpers shared by all Lambdas. Standard library + boto3 only, so there is nothing to package."""
import json
import os
import time
import urllib.error
import urllib.request

import boto3

BUCKET = os.environ.get("BUCKET", "")
SECRET_ID = os.environ.get("SECRET_ID", "")
SECRET_TTL_SECONDS = 300            # a rotated or newly added key is picked up within 5 minutes

_clients = {}
_secret = {"at": 0.0, "value": {}}
_config = None


def client(name):
    if name not in _clients:
        _clients[name] = boto3.client(name)
    return _clients[name]


def config():
    """pipeline_config.json is shipped inside the Lambda zip."""
    global _config
    if _config is None:
        here = os.path.dirname(os.path.abspath(__file__))
        for p in (os.path.join(here, "pipeline_config.json"),
                  os.path.join(here, "..", "..", "config", "pipeline_config.json")):
            if os.path.exists(p):
                with open(p) as f:
                    _config = json.load(f)
                break
        else:
            raise FileNotFoundError("pipeline_config.json")
    return _config


def secrets():
    """Keys: wistia_token, close_signature_key, calendly_signing_key, slack_webhook_url (blank = not set)."""
    if time.time() - _secret["at"] > SECRET_TTL_SECONDS:
        raw = client("secretsmanager").get_secret_value(SecretId=SECRET_ID)["SecretString"]
        _secret.update(at=time.time(), value=json.loads(raw))
    return _secret["value"]


def put_json(key, obj):
    """One compact JSON object per line, so Spark and Athena read it without multi-line mode."""
    put_text(key, json.dumps(obj, separators=(",", ":"), ensure_ascii=False) + "\n")


def put_jsonl(key, rows):
    put_text(key, "".join(json.dumps(r, separators=(",", ":"), ensure_ascii=False) + "\n" for r in rows))


def put_text(key, text):
    client("s3").put_object(Bucket=BUCKET, Key=key, Body=text.encode(), ContentType="application/json")


def get_json(key):
    """The object at key, or None when it does not exist."""
    s3 = client("s3")
    try:
        return json.loads(s3.get_object(Bucket=BUCKET, Key=key)["Body"].read())
    except s3.exceptions.NoSuchKey:
        return None


def http(url, headers=None, data=None, timeout=10, attempts=4):
    """GET (or POST when data is given). Retries 429, 5xx and network errors; other 4xx raise at once."""
    for attempt in range(1, attempts + 1):
        try:
            req = urllib.request.Request(url, data=data, headers=headers or {})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if attempt == attempts or (e.code != 429 and e.code < 500):
                raise
            wait = float(e.headers.get("Retry-After") or 2 ** attempt)
        except (urllib.error.URLError, TimeoutError):
            if attempt == attempts:
                raise
            wait = 2 ** attempt
        time.sleep(min(wait, 60))


def log(message, **fields):
    print(json.dumps({"message": message, **fields}, default=str))
