# Crossref Filter Cheatsheet

Use `filters` as key-value map in tool input. The system converts to Crossref `filter` syntax.

## Common filters

- `from-pub-date`: `YYYY-MM-DD`
- `until-pub-date`: `YYYY-MM-DD`
- `type`: `journal-article`, `proceedings-article`, etc.
- `publisher-name`: publisher name string
- `from-created-date`: index creation start date
- `until-created-date`: index creation end date
- `license.url`: open license URL match
- `has-abstract`: `true` or `false`
- `from-update-date` / `until-update-date`: update windows

## Example payloads

Search:

```json
{
  "query": "graph neural network",
  "filters": {
    "from-pub-date": "2022-01-01",
    "until-pub-date": "2025-12-31",
    "type": "journal-article"
  },
  "rows": 100,
  "cursor": "*"
}
```

Scan:

```json
{
  "topic": "multimodal foundation model",
  "from_date": "2021-01-01",
  "until_date": "2026-01-01",
  "max_records": 500,
  "rows": 100
}
```
