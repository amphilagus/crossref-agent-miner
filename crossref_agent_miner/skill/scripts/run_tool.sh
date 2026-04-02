#!/usr/bin/env bash
set -euo pipefail

if [[ $# -lt 2 ]]; then
  echo "Usage: $0 <tool-name> '<json-input>'" >&2
  exit 2
fi

tool_name="$1"
input_json="$2"

python -m crossref_agent_miner.agent_tools --tool "${tool_name}" --input "${input_json}"
