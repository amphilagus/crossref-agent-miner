# Crossref Playbooks

## 1) Topic discovery then corpus build

1. `crossref_search_works` with a broad query and light filters.
2. Refine filters by year/type/source based on first page quality.
3. Launch `crossref_scan_topic` for full corpus with `max_records` and checkpointing.
4. Export with `crossref_export_dataset`.

## 2) Competitor or lab tracking

1. Start with organization or author terms in `crossref_search_works`.
2. Persist search if useful (`persist=true`) to get `dataset_id`.
3. Expand key seed papers with `crossref_expand_references`.
4. Export and compare snapshots over time.

## 3) Seed DOI expansion

1. Validate seed with `crossref_get_work`.
2. Expand references with controlled `depth` and `max_nodes`.
3. If abstract is missing and explicitly needed, call `fetch_abstract_on_demand`.

## 4) Missing abstract workflow

1. Fetch work metadata first (`crossref_get_work`).
2. Check whether `work.abstract` is empty.
3. Only then call `fetch_abstract_on_demand` with `agent_requested_abstract=true`.
4. Use returned `abstract_source` and `confidence` in response.
