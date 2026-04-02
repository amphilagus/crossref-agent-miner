"""Tests for agent tool service behavior and schema envelope."""
from __future__ import annotations

from pathlib import Path

import pytest

from crossref_agent_miner.services import LiteratureService
from crossref_agent_miner.storage import Repository


RAW_WORK_SEED = {
    "DOI": "10.1000/seed",
    "title": ["Seed Paper"],
    "author": [{"given": "Ada", "family": "Lovelace"}],
    "container-title": ["Journal A"],
    "published": {"date-parts": [[2024, 1, 2]]},
    "URL": "https://doi.org/10.1000/seed",
    "reference": [{"DOI": "10.1000/ref1"}, {"DOI": "10.1000/ref2"}],
}

RAW_WORK_REF1 = {
    "DOI": "10.1000/ref1",
    "title": ["Reference Paper One"],
    "author": [{"given": "Grace", "family": "Hopper"}],
    "container-title": ["Journal B"],
    "published": {"date-parts": [[2023, 5, 8]]},
    "URL": "https://doi.org/10.1000/ref1",
    "reference": [],
}

RAW_WORK_REF2 = {
    "DOI": "10.1000/ref2",
    "title": ["Reference Paper Two"],
    "author": [{"given": "Alan", "family": "Turing"}],
    "container-title": ["Journal C"],
    "published": {"date-parts": [[2022, 9, 12]]},
    "URL": "https://doi.org/10.1000/ref2",
    "reference": [],
}


class FakeCrossrefClient:
    def __init__(self) -> None:
        self._works = {
            "10.1000/seed": RAW_WORK_SEED,
            "10.1000/ref1": RAW_WORK_REF1,
            "10.1000/ref2": RAW_WORK_REF2,
        }

    async def get_work(self, doi: str):
        item = self._works.get(doi)
        if not item:
            from crossref_agent_miner.providers.crossref_client import CrossrefClientError

            raise CrossrefClientError("not found", status_code=404)
        return item

    async def search_works(self, params):
        query = params.get("query", "")
        if "empty" in query:
            return {"items": [], "next-cursor": "cursor-empty", "total-results": 0}

        return {
            "items": [RAW_WORK_SEED, RAW_WORK_REF1],
            "next-cursor": "cursor-next",
            "total-results": 2,
        }

    async def close(self):
        return None


@pytest.fixture()
def service(tmp_path: Path):
    repository = Repository(
        db_path=str(tmp_path / "test.db"),
        datasets_dir=str(tmp_path / "datasets"),
        exports_dir=str(tmp_path / "exports"),
    )
    svc = LiteratureService(repository=repository, crossref_client=FakeCrossrefClient())
    yield svc
    repository.close()


@pytest.mark.asyncio
async def test_search_returns_envelope_and_cursor(service: LiteratureService):
    result = await service.crossref_search_works(
        {
            "query": "graph mining",
            "cursor": "*",
            "rows": 10,
        }
    )

    assert result.success is True
    assert result.error is None
    assert "items" in result.data
    assert result.meta.next_cursor == "cursor-next"
    assert set(result.model_dump().keys()) == {"success", "data", "error", "meta", "trace"}


@pytest.mark.asyncio
async def test_search_empty_result_uses_standard_error_code(service: LiteratureService):
    result = await service.crossref_search_works(
        {
            "query": "empty query",
            "cursor": "*",
            "rows": 10,
        }
    )

    assert result.success is False
    assert result.error is not None
    assert result.error.code.value == "EMPTY_RESULT"
    assert result.error.retryable is False


@pytest.mark.asyncio
async def test_scan_persists_dataset_and_exports(service: LiteratureService, tmp_path: Path):
    scan = await service.crossref_scan_topic(
        {
            "topic": "foundation models",
            "max_records": 2,
            "rows": 2,
        }
    )
    assert scan.success is True
    dataset_id = scan.data["dataset_id"]

    exported = await service.crossref_export_dataset({"dataset_id": dataset_id, "format": "csv"})
    assert exported.success is True
    assert exported.data["record_count"] >= 1
    assert Path(exported.data["file_path"]).exists()


@pytest.mark.asyncio
async def test_expand_references_graph(service: LiteratureService):
    result = await service.crossref_expand_references(
        {
            "seed_doi": "10.1000/seed",
            "depth": 1,
            "max_nodes": 10,
        }
    )

    assert result.success is True
    assert result.data["stats"]["node_count"] >= 1
    assert result.data["stats"]["edge_count"] >= 2


@pytest.mark.asyncio
async def test_fetch_abstract_uses_crossref_when_present(service: LiteratureService):
    seed = await service.crossref_get_work({"doi": "10.1000/seed"})
    assert seed.success is True

    # Inject abstract into cached record and verify web fallback is skipped.
    work = service.repository.get_work("10.1000/seed")
    work["abstract"] = "A" * 80
    service.repository.upsert_work(work)

    result = await service.fetch_abstract_on_demand(
        {
            "doi": "10.1000/seed",
            "agent_requested_abstract": True,
            "allow_web_fallback": True,
        }
    )
    assert result.success is True
    assert result.data["abstract_source"] == "crossref"
    assert result.data["confidence"] > 0.9


@pytest.mark.asyncio
async def test_validation_error_shape(service: LiteratureService):
    result = await service.crossref_get_work({})
    assert result.success is False
    assert result.error is not None
    assert result.error.code.value == "VALIDATION_ERROR"
    assert "success" in result.model_dump()
