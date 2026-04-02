#!/usr/bin/env bash
set -euo pipefail

if [[ $# -lt 1 ]]; then
  echo "Usage: $0 <topic> [from_date] [until_date] [max_records]" >&2
  exit 2
fi

topic="$1"
from_date="${2:-}"
until_date="${3:-}"
max_records="${4:-500}"

payload=$(TOPIC="$topic" FROM_DATE="$from_date" UNTIL_DATE="$until_date" MAX_RECORDS="$max_records" python3 - <<'PY'
import json
import os

topic = os.environ["TOPIC"]
from_date = os.environ["FROM_DATE"]
until_date = os.environ["UNTIL_DATE"]
max_records = int(os.environ["MAX_RECORDS"])

payload = {"topic": topic, "max_records": max_records}
if from_date:
    payload["from_date"] = from_date
if until_date:
    payload["until_date"] = until_date

print(json.dumps(payload, ensure_ascii=False))
PY
)

python -m crossref_agent_miner.agent_tools --tool crossref_scan_topic --input "$payload"
