---
name: crossref-literature-miner
description: Crossref-focused literature mining for OpenClaw agents, including DOI lookup, query search, topic scanning with checkpoints, citation graph expansion, dataset export, and on-demand abstract fallback. Use when the task involves bibliographic discovery, corpus building, trend tracking, reference expansion, or exporting publication datasets; prefer Crossref as primary source and call web abstract fallback only when Crossref abstract is missing and the user explicitly requests abstract text.
---

# Crossref Literature Miner

Use the single entrypoint:

```bash
python -m crossref_agent_miner.agent_tools --tool <tool_name> --input '<json>'
```

Supported tools:
- `crossref_get_work`
- `crossref_search_works`
- `crossref_scan_topic`
- `crossref_expand_references`
- `crossref_export_dataset`
- `fetch_abstract_on_demand`

## Execution Order

1. Use `crossref_search_works` for quick exploratory retrieval.
2. Use `crossref_scan_topic` for batch corpus collection with checkpoints.
3. Use `crossref_expand_references` to build citation neighborhoods.
4. Use `crossref_export_dataset` after scan/search persistence.
5. Use `fetch_abstract_on_demand` only when:
   - Crossref has no abstract, and
   - The user or workflow explicitly asks for abstract text.

## Output Contract

Every tool returns one JSON envelope:
- `success`
- `data`
- `error`
- `meta`
- `trace`

Always surface:
- brief result summary
- source and confidence clues (`abstract_source`, `meta.source`)
- reproducible command used
- next action suggestion when `success=false`

## References

- Playbooks: `references/crossref-playbooks.md`
- Filters: `references/filter-cheatsheet.md`
- Wrappers: `scripts/run_tool.sh`, `scripts/batch_scan.sh`
