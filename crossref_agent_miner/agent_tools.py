"""Single entrypoint for all OpenClaw agent tools.

Usage:
    python -m crossref_agent_miner.agent_tools --tool crossref_get_work --input '{"doi": "10.1038/..."}'
"""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
import time
import uuid
from typing import Any, Awaitable, Callable, Dict

from crossref_agent_miner.schemas import ErrorCode, ErrorInfo, ToolEnvelope, ToolMeta
from crossref_agent_miner.services import LiteratureService


LOGGER = logging.getLogger(__name__)


TOOL_NAMES = (
    "crossref_get_work",
    "crossref_search_works",
    "crossref_expand_references",
    "crossref_scan_topic",
    "crossref_export_dataset",
    "fetch_abstract_on_demand",
)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="OpenClaw agent tools for Crossref literature mining")
    parser.add_argument("--tool", required=True, choices=TOOL_NAMES, help="Tool name to execute")
    parser.add_argument("--input", required=True, help="JSON payload string")
    return parser.parse_args(argv)


async def run_tool(tool_name: str, payload: Dict[str, Any]) -> ToolEnvelope:
    service = LiteratureService()
    handlers: Dict[str, Callable[[Dict[str, Any]], Awaitable[ToolEnvelope]]] = {
        "crossref_get_work": service.crossref_get_work,
        "crossref_search_works": service.crossref_search_works,
        "crossref_expand_references": service.crossref_expand_references,
        "crossref_scan_topic": service.crossref_scan_topic,
        "crossref_export_dataset": service.crossref_export_dataset,
        "fetch_abstract_on_demand": service.fetch_abstract_on_demand,
    }

    try:
        return await handlers[tool_name](payload)
    finally:
        await service.close()


def build_cli_error_envelope(message: str) -> ToolEnvelope:
    return ToolEnvelope(
        success=False,
        data=None,
        error=ErrorInfo(
            code=ErrorCode.VALIDATION_ERROR,
            message=message,
            retryable=False,
            hint="Provide --input as a valid JSON object",
        ),
        meta=ToolMeta(
            request_id=str(uuid.uuid4()),
            source="crossref",
            count=0,
            next_cursor=None,
            elapsed_ms=0,
        ),
        trace=[],
    )


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(
        level=logging.INFO,
        stream=sys.stderr,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )

    started_at = time.perf_counter()
    args = parse_args(argv)

    try:
        payload = json.loads(args.input)
        if not isinstance(payload, dict):
            raise ValueError("Input must be a JSON object")
    except Exception as error:  # noqa: BLE001 - CLI parsing guard
        envelope = build_cli_error_envelope(f"Invalid input JSON: {error}")
        print(envelope.model_dump_json(ensure_ascii=False))
        return 1

    envelope = asyncio.run(run_tool(args.tool, payload))

    elapsed_ms = int((time.perf_counter() - started_at) * 1000)
    envelope.meta.elapsed_ms = max(envelope.meta.elapsed_ms, elapsed_ms)

    # stdout must contain a single JSON payload only.
    print(envelope.model_dump_json(ensure_ascii=False))
    return 0 if envelope.success else 1


if __name__ == "__main__":
    raise SystemExit(main())
