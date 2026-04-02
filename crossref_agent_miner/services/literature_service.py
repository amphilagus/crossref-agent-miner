"""Service orchestration for Crossref literature mining tools."""
from __future__ import annotations

import asyncio
import time
import uuid
from collections import deque
from typing import Any, Dict, List, Optional, Tuple

from pydantic import ValidationError

from crossref_agent_miner.enrichments import fetch_abstract_by_doi
from crossref_agent_miner.providers import CrossrefClient, CrossrefClientError, build_search_params, normalize_crossref_work
from crossref_agent_miner.schemas import (
    ErrorCode,
    ErrorInfo,
    ExpandReferencesInput,
    ExportDatasetInput,
    FetchAbstractInput,
    GetWorkInput,
    ScanTopicInput,
    SearchWorksInput,
    ToolEnvelope,
    ToolMeta,
)
from crossref_agent_miner.storage import Repository


class LiteratureService:
    """Main service exposing all agent tool methods."""

    def __init__(
        self,
        *,
        repository: Optional[Repository] = None,
        crossref_client: Optional[CrossrefClient] = None,
    ) -> None:
        self.repository = repository or Repository()
        self.crossref_client = crossref_client or CrossrefClient(timeout_seconds=30.0, max_attempts=5)

    async def close(self) -> None:
        await self.crossref_client.close()
        self.repository.close()

    async def crossref_get_work(self, payload: Dict[str, Any]) -> ToolEnvelope:
        return await self._run_tool(
            tool_name="crossref_get_work",
            payload=payload,
            handler=self._crossref_get_work,
        )

    async def crossref_search_works(self, payload: Dict[str, Any]) -> ToolEnvelope:
        return await self._run_tool(
            tool_name="crossref_search_works",
            payload=payload,
            handler=self._crossref_search_works,
        )

    async def crossref_scan_topic(self, payload: Dict[str, Any]) -> ToolEnvelope:
        return await self._run_tool(
            tool_name="crossref_scan_topic",
            payload=payload,
            handler=self._crossref_scan_topic,
        )

    async def crossref_expand_references(self, payload: Dict[str, Any]) -> ToolEnvelope:
        return await self._run_tool(
            tool_name="crossref_expand_references",
            payload=payload,
            handler=self._crossref_expand_references,
        )

    async def crossref_export_dataset(self, payload: Dict[str, Any]) -> ToolEnvelope:
        return await self._run_tool(
            tool_name="crossref_export_dataset",
            payload=payload,
            handler=self._crossref_export_dataset,
        )

    async def fetch_abstract_on_demand(self, payload: Dict[str, Any]) -> ToolEnvelope:
        return await self._run_tool(
            tool_name="fetch_abstract_on_demand",
            payload=payload,
            handler=self._fetch_abstract_on_demand,
        )

    async def _run_tool(self, tool_name: str, payload: Dict[str, Any], handler) -> ToolEnvelope:
        run_id = self.repository.start_run(tool_name, payload)
        started_at = time.perf_counter()

        try:
            envelope = await handler(payload=payload, started_at=started_at)
            status = "success" if envelope.success else "failed"
            self.repository.finish_run(run_id, status, envelope.error.model_dump() if envelope.error else None)
            return envelope
        except ValidationError as error:
            envelope = self._error_envelope(
                code=ErrorCode.VALIDATION_ERROR,
                message="Input payload validation failed",
                retryable=False,
                hint=str(error),
                started_at=started_at,
            )
            self.repository.finish_run(run_id, "failed", envelope.error.model_dump())
            return envelope
        except Exception as error:  # pragma: no cover - top-level defensive guard
            envelope = self._error_envelope(
                code=ErrorCode.INTERNAL_ERROR,
                message="Unexpected internal error",
                retryable=False,
                hint=str(error),
                started_at=started_at,
            )
            self.repository.finish_run(run_id, "failed", envelope.error.model_dump())
            return envelope

    async def _crossref_get_work(self, payload: Dict[str, Any], started_at: float) -> ToolEnvelope:
        validated = GetWorkInput.model_validate(payload)

        try:
            work_raw = await self.crossref_client.get_work(validated.doi)
            work = normalize_crossref_work(work_raw)
            self.repository.upsert_work(work)
            return self._success_envelope(
                data={"work": work},
                count=1,
                started_at=started_at,
                trace=[{"event": "crossref_get_work", "doi": validated.doi}],
            )
        except CrossrefClientError as error:
            return self._crossref_error_envelope(error=error, started_at=started_at)

    async def _crossref_search_works(self, payload: Dict[str, Any], started_at: float) -> ToolEnvelope:
        validated = SearchWorksInput.model_validate(payload)
        params = build_search_params(
            validated.query,
            filters=validated.filters,
            cursor=validated.cursor,
            rows=validated.rows,
            sort=validated.sort,
            order=validated.order,
        )

        try:
            message = await self.crossref_client.search_works(params)
        except CrossrefClientError as error:
            return self._crossref_error_envelope(error=error, started_at=started_at)

        items_raw = message.get("items") or []
        items = [normalize_crossref_work(item) for item in items_raw if item.get("DOI")]
        next_cursor = message.get("next-cursor")

        if not items:
            return self._error_envelope(
                code=ErrorCode.EMPTY_RESULT,
                message="No works matched the query",
                retryable=False,
                hint="Try broadening query/filter conditions",
                started_at=started_at,
                next_cursor=next_cursor,
            )

        dataset_id: Optional[str] = None
        inserted_count = 0
        if validated.persist:
            dataset_id = self.repository.create_dataset(
                tool="crossref_search_works",
                query=validated.query,
                filters=validated.filters,
                dataset_id=validated.dataset_id,
            )
            inserted_count = self.repository.insert_dataset_items(dataset_id, validated.cursor, items)
            total_count = self.repository.count_dataset_items(dataset_id)
            self.repository.update_dataset(dataset_id, total_count=total_count, status="partial")
            self.repository.upsert_checkpoint(dataset_id, next_cursor or validated.cursor, total_count)
            self.repository.write_dataset_snapshot(dataset_id)

        return self._success_envelope(
            data={
                "items": items,
                "total_results": message.get("total-results", 0),
                "cursor": validated.cursor,
                "next_cursor": next_cursor,
                "dataset_id": dataset_id,
                "inserted": inserted_count,
            },
            count=len(items),
            next_cursor=next_cursor,
            started_at=started_at,
            trace=[{"event": "crossref_search_works", "persist": validated.persist}],
        )

    async def _crossref_scan_topic(self, payload: Dict[str, Any], started_at: float) -> ToolEnvelope:
        validated = ScanTopicInput.model_validate(payload)

        filters = dict(validated.filters)
        if validated.from_date:
            filters["from-pub-date"] = validated.from_date
        if validated.until_date:
            filters["until-pub-date"] = validated.until_date

        dataset_id = self.repository.create_dataset(
            tool="crossref_scan_topic",
            query=validated.topic,
            filters=filters,
            dataset_id=validated.dataset_id,
        )

        checkpoint = self.repository.get_checkpoint(dataset_id)
        cursor = checkpoint.cursor if checkpoint else "*"
        fetched_count = checkpoint.fetched_count if checkpoint else 0

        trace = [
            {
                "event": "scan_start",
                "dataset_id": dataset_id,
                "cursor": cursor,
                "fetched_count": fetched_count,
            }
        ]

        has_more = True
        pages = 0
        while fetched_count < validated.max_records and has_more:
            rows = min(validated.rows, validated.max_records - fetched_count)
            params = build_search_params(validated.topic, filters=filters, cursor=cursor, rows=rows)

            try:
                message = await self.crossref_client.search_works(params)
            except CrossrefClientError as error:
                return self._crossref_error_envelope(error=error, started_at=started_at)

            items_raw = message.get("items") or []
            if not items_raw:
                has_more = False
                break

            works = [normalize_crossref_work(item) for item in items_raw if item.get("DOI")]
            inserted = self.repository.insert_dataset_items(dataset_id, cursor, works)
            # Keep fetched_count idempotent for resumed or repeated cursor runs.
            fetched_count = self.repository.count_dataset_items(dataset_id)
            pages += 1

            next_cursor = message.get("next-cursor")
            self.repository.upsert_checkpoint(dataset_id, next_cursor or cursor, fetched_count)
            trace.append(
                {
                    "event": "scan_page",
                    "page": pages,
                    "cursor": cursor,
                    "next_cursor": next_cursor,
                    "fetched": len(works),
                    "inserted": inserted,
                }
            )

            if not next_cursor or next_cursor == cursor:
                has_more = False
            cursor = next_cursor or cursor

        total_count = self.repository.count_dataset_items(dataset_id)
        self.repository.update_dataset(dataset_id, total_count=total_count, status="completed")
        snapshot_path = self.repository.write_dataset_snapshot(dataset_id)
        checkpoint = self.repository.get_checkpoint(dataset_id)

        return self._success_envelope(
            data={
                "dataset_id": dataset_id,
                "topic": validated.topic,
                "total_count": total_count,
                "fetched_count": fetched_count,
                "pages": pages,
                "has_more": has_more,
                "checkpoint": {
                    "cursor": checkpoint.cursor if checkpoint else cursor,
                    "fetched_count": checkpoint.fetched_count if checkpoint else fetched_count,
                },
                "snapshot_path": str(snapshot_path.resolve()),
            },
            count=total_count,
            next_cursor=checkpoint.cursor if checkpoint else cursor,
            started_at=started_at,
            trace=trace,
        )

    async def _crossref_expand_references(self, payload: Dict[str, Any], started_at: float) -> ToolEnvelope:
        validated = ExpandReferencesInput.model_validate(payload)

        seed_work = await self._fetch_work_with_cache(validated.seed_doi)
        if not seed_work:
            return self._error_envelope(
                code=ErrorCode.NOT_FOUND,
                message=f"Seed DOI not found: {validated.seed_doi}",
                retryable=False,
                hint="Confirm DOI and try again",
                started_at=started_at,
            )

        nodes: Dict[str, Dict[str, Any]] = {
            seed_work["doi"]: self._node_payload(seed_work),
        }
        edges: List[Dict[str, str]] = []
        visited = {seed_work["doi"]}
        queue: deque[Tuple[str, int]] = deque([(seed_work["doi"], 0)])

        while queue and len(nodes) < validated.max_nodes:
            current_doi, level = queue.popleft()
            current_work = await self._fetch_work_with_cache(current_doi)
            if not current_work:
                continue

            if level >= validated.depth:
                continue

            for ref_doi in current_work.get("references", []):
                if not ref_doi:
                    continue

                edges.append({"from": current_doi, "to": ref_doi})
                if ref_doi not in nodes and len(nodes) < validated.max_nodes:
                    ref_work = await self._fetch_work_with_cache(ref_doi)
                    if ref_work:
                        nodes[ref_doi] = self._node_payload(ref_work)
                    else:
                        nodes[ref_doi] = {
                            "doi": ref_doi,
                            "title": None,
                            "journal": None,
                            "published": None,
                            "citation_count": 0,
                        }

                if ref_doi not in visited and level + 1 < validated.depth and len(nodes) < validated.max_nodes:
                    visited.add(ref_doi)
                    queue.append((ref_doi, level + 1))

        return self._success_envelope(
            data={
                "seed_doi": validated.seed_doi,
                "depth": validated.depth,
                "max_nodes": validated.max_nodes,
                "nodes": list(nodes.values()),
                "edges": edges,
                "stats": {
                    "node_count": len(nodes),
                    "edge_count": len(edges),
                },
            },
            count=len(nodes),
            started_at=started_at,
            trace=[{"event": "crossref_expand_references", "seed": validated.seed_doi}],
        )

    async def _crossref_export_dataset(self, payload: Dict[str, Any], started_at: float) -> ToolEnvelope:
        validated = ExportDatasetInput.model_validate(payload)

        dataset = self.repository.get_dataset(validated.dataset_id)
        if not dataset:
            return self._error_envelope(
                code=ErrorCode.NOT_FOUND,
                message=f"Dataset not found: {validated.dataset_id}",
                retryable=False,
                hint="Run crossref_scan_topic or search with persist=true first",
                started_at=started_at,
            )

        try:
            snapshot_path = self.repository.write_dataset_snapshot(validated.dataset_id)
            export_path = self.repository.export_dataset(validated.dataset_id, validated.format)
        except ValueError as error:
            return self._error_envelope(
                code=ErrorCode.EMPTY_RESULT,
                message=str(error),
                retryable=False,
                hint="Ensure dataset contains records before exporting",
                started_at=started_at,
            )

        total_count = self.repository.count_dataset_items(validated.dataset_id)
        return self._success_envelope(
            data={
                "dataset_id": validated.dataset_id,
                "format": validated.format,
                "record_count": total_count,
                "snapshot_path": str(snapshot_path.resolve()),
                "file_path": str(export_path.resolve()),
            },
            count=total_count,
            started_at=started_at,
            trace=[{"event": "crossref_export_dataset", "format": validated.format}],
        )

    async def _fetch_abstract_on_demand(self, payload: Dict[str, Any], started_at: float) -> ToolEnvelope:
        validated = FetchAbstractInput.model_validate(payload)

        if not validated.agent_requested_abstract:
            return self._error_envelope(
                code=ErrorCode.VALIDATION_ERROR,
                message="fetch_abstract_on_demand requires agent_requested_abstract=true",
                retryable=False,
                hint="Only call this tool when the user explicitly requests abstract content",
                started_at=started_at,
            )

        work = await self._fetch_work_with_cache(validated.doi)
        if work and work.get("abstract"):
            return self._success_envelope(
                data={
                    "doi": validated.doi,
                    "abstract": work["abstract"],
                    "abstract_source": "crossref",
                    "confidence": 0.98,
                    "url": work.get("url"),
                },
                count=1,
                started_at=started_at,
                trace=[{"event": "abstract_from_crossref", "doi": validated.doi}],
            )

        if not validated.allow_web_fallback:
            return self._success_envelope(
                data={
                    "doi": validated.doi,
                    "abstract": None,
                    "abstract_source": "none",
                    "confidence": 0.0,
                    "url": work.get("url") if work else None,
                },
                count=0,
                started_at=started_at,
                trace=[{"event": "abstract_fallback_disabled", "doi": validated.doi}],
            )

        loop = asyncio.get_running_loop()
        article_url, extracted_abstract = await loop.run_in_executor(None, fetch_abstract_by_doi, validated.doi)

        if self._is_valid_web_abstract(extracted_abstract):
            if work:
                work["abstract"] = extracted_abstract
                if article_url and not work.get("url"):
                    work["url"] = article_url
                self.repository.upsert_work(work)

            return self._success_envelope(
                data={
                    "doi": validated.doi,
                    "abstract": extracted_abstract,
                    "abstract_source": "web",
                    "confidence": 0.7,
                    "url": article_url,
                },
                count=1,
                started_at=started_at,
                trace=[{"event": "abstract_from_web", "doi": validated.doi}],
            )

        return self._success_envelope(
            data={
                "doi": validated.doi,
                "abstract": None,
                "abstract_source": "none",
                "confidence": 0.0,
                "url": article_url,
            },
            count=0,
            started_at=started_at,
            trace=[{"event": "abstract_not_found", "doi": validated.doi}],
        )

    async def _fetch_work_with_cache(self, doi: str) -> Optional[Dict[str, Any]]:
        cached = self.repository.get_work(doi)
        if cached:
            return cached

        try:
            raw = await self.crossref_client.get_work(doi)
        except CrossrefClientError:
            return None

        work = normalize_crossref_work(raw)
        if work.get("doi"):
            self.repository.upsert_work(work)
        return work

    def _crossref_error_envelope(self, *, error: CrossrefClientError, started_at: float) -> ToolEnvelope:
        if error.status_code == 404:
            return self._error_envelope(
                code=ErrorCode.NOT_FOUND,
                message=str(error),
                retryable=False,
                hint="Verify DOI/query parameters",
                started_at=started_at,
            )

        if error.status_code == 429:
            return self._error_envelope(
                code=ErrorCode.RATE_LIMITED,
                message=str(error),
                retryable=True,
                hint="Retry later or reduce rows",
                started_at=started_at,
            )

        return self._error_envelope(
            code=ErrorCode.UPSTREAM_ERROR,
            message=str(error),
            retryable=True,
            hint="Crossref upstream may be temporarily unavailable",
            started_at=started_at,
        )

    def _success_envelope(
        self,
        *,
        data: Dict[str, Any],
        count: int,
        started_at: float,
        next_cursor: Optional[str] = None,
        trace: Optional[List[Dict[str, Any]]] = None,
    ) -> ToolEnvelope:
        elapsed_ms = int((time.perf_counter() - started_at) * 1000)
        return ToolEnvelope(
            success=True,
            data=data,
            error=None,
            meta=ToolMeta(
                request_id=str(uuid.uuid4()),
                source="crossref",
                count=count,
                next_cursor=next_cursor,
                elapsed_ms=elapsed_ms,
            ),
            trace=trace or [],
        )

    def _error_envelope(
        self,
        *,
        code: ErrorCode,
        message: str,
        retryable: bool,
        hint: Optional[str],
        started_at: float,
        next_cursor: Optional[str] = None,
    ) -> ToolEnvelope:
        elapsed_ms = int((time.perf_counter() - started_at) * 1000)
        return ToolEnvelope(
            success=False,
            data=None,
            error=ErrorInfo(code=code, message=message, retryable=retryable, hint=hint),
            meta=ToolMeta(
                request_id=str(uuid.uuid4()),
                source="crossref",
                count=0,
                next_cursor=next_cursor,
                elapsed_ms=elapsed_ms,
            ),
            trace=[],
        )

    def _node_payload(self, work: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "doi": work.get("doi"),
            "title": work.get("title"),
            "journal": work.get("journal"),
            "published": work.get("published"),
            "citation_count": work.get("citation_count", 0),
        }

    def _is_valid_web_abstract(self, value: Optional[str]) -> bool:
        if not value:
            return False
        invalid_prefixes = (
            "Abstract not found",
            "Error",
            "Selenium",
            "Failed",
        )
        return len(value) > 50 and not value.startswith(invalid_prefixes)
