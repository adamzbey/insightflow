#!/bin/bash
# Make the gold tables in Redshift. 03_deploy.sh runs this; safe to repeat.
set -euo pipefail
cd "$(dirname "$0")"; source config.sh
export WAREHOUSE_SECRET=$(out WarehouseSecretArn)
python3 run_sql.py create
