# Crossref Agent Miner (OpenClaw Agent Edition)

Crossref-first literature mining toolkit designed for agent invocation.

## What This Project Provides

- Crossref DOI metadata retrieval
- Query search with cursor pagination
- Topic scan with checkpoint resume
- Reference graph expansion from seed DOI
- Dataset export (`jsonl`, `csv`, `bibtex`)
- On-demand web abstract fallback (only when Crossref has no abstract and abstract is explicitly requested)

## Single Entrypoint

```bash
python -m crossref_agent_miner.agent_tools --tool <tool_name> --input '<json>'
```

`stdout` always returns exactly one JSON envelope:

```json
{
  "success": true,
  "data": {},
  "error": null,
  "meta": {
    "request_id": "...",
    "source": "crossref",
    "count": 0,
    "next_cursor": null,
    "elapsed_ms": 0
  },
  "trace": []
}
```

## Tools

- `crossref_get_work`
- `crossref_search_works`
- `crossref_scan_topic`
- `crossref_expand_references`
- `crossref_export_dataset`
- `fetch_abstract_on_demand`

## Usage Examples

### 1) Get one DOI

```bash
python -m crossref_agent_miner.agent_tools \
  --tool crossref_get_work \
  --input '{"doi":"10.1038/s41586-021-03819-2"}'
```

### 2) Search works

```bash
python -m crossref_agent_miner.agent_tools \
  --tool crossref_search_works \
  --input '{"query":"graph neural network","rows":50,"cursor":"*"}'
```

### 3) Scan topic with persistence

```bash
python -m crossref_agent_miner.agent_tools \
  --tool crossref_scan_topic \
  --input '{"topic":"multimodal foundation model","from_date":"2021-01-01","max_records":500}'
```

### 4) Expand references

```bash
python -m crossref_agent_miner.agent_tools \
  --tool crossref_expand_references \
  --input '{"seed_doi":"10.1038/s41586-021-03819-2","depth":1,"max_nodes":120}'
```

### 5) Export dataset

```bash
python -m crossref_agent_miner.agent_tools \
  --tool crossref_export_dataset \
  --input '{"dataset_id":"<dataset-id>","format":"csv"}'
```

### 6) On-demand abstract fallback

```bash
python -m crossref_agent_miner.agent_tools \
  --tool fetch_abstract_on_demand \
  --input '{"doi":"10.1038/s41586-021-03819-2","agent_requested_abstract":true,"allow_web_fallback":true}'
```

## Data Layout

- SQLite: `data/crossref_agent_miner.db`
- Dataset snapshots: `data/datasets/<dataset_id>.jsonl`
- Exports: `data/exports/<dataset_id>.<format>`

## Environment Variables

- `CROSSREF_AGENT_MINER_DB_PATH` (default `./data/crossref_agent_miner.db`)
- `CROSSREF_AGENT_MINER_DATASETS_DIR` (default `./data/datasets`)
- `CROSSREF_AGENT_MINER_EXPORTS_DIR` (default `./data/exports`)

## Skill Bundle

Skill files live under `crossref_agent_miner/skill/`:

- `SKILL.md`
- `references/`
- `scripts/`
- `agents/openai.yaml`

## Installation

```bash
uv venv
source .venv/bin/activate
uv pip install -e .
```

With web fallback support:

```bash
uv pip install -e ".[web]"
```
