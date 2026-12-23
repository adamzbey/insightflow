#!/bin/bash
# Zip the Lambdas and upload code, config and the workflow. Prints the Lambda key. Used by 03 and by GitHub Actions.
set -euo pipefail
cd "$(dirname "$0")/.."
python3 - <<'P'
import hashlib, os, zipfile
os.makedirs("build", exist_ok=True)
files = sorted(f"src/lambdas/{f}" for f in os.listdir("src/lambdas") if f.endswith(".py")) + ["config/pipeline_config.json"]
with zipfile.ZipFile("build/lambdas.zip", "w", zipfile.ZIP_DEFLATED) as z:
    for f in files:
        info = zipfile.ZipInfo(os.path.basename(f), (2020, 1, 1, 0, 0, 0))     # fixed date: same code, same hash
        info.external_attr = 0o644 << 16                                       # Lambda must be able to read it
        z.writestr(info, open(f, "rb").read())
h = hashlib.sha256(open("build/lambdas.zip", "rb").read() + open("orchestration/state_machine.asl.json", "rb").read()).hexdigest()[:12]
open("build/key", "w").write(f"lambda/{h}.zip")
P
KEY=$(cat build/key)
{ aws s3 cp build/lambdas.zip "s3://$ART/$KEY"
  aws s3 cp orchestration/state_machine.asl.json "s3://$ART/orchestration/$KEY.asl.json"
  aws s3 cp src/glue/ "s3://$ART/glue/" --recursive --exclude "*" --include "*.py"
  aws s3 cp config/pipeline_config.json "s3://$ART/config/pipeline_config.json"; } >&2
echo "$KEY"
