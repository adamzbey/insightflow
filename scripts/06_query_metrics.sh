#!/bin/bash
# STEP 6 - Run every query in sql/redshift/ and save the answers in results/*.csv
set -euo pipefail
cd "$(dirname "$0")"; source config.sh
export WAREHOUSE_SECRET=$(out WarehouseSecretArn)
python3 run_sql.py metrics
