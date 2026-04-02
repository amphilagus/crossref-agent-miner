"""Crossref API client with retry and backoff."""
from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import Any, Dict, Optional
from urllib.parse import quote

import httpx


logger = logging.getLogger(__name__)


@dataclass
class CrossrefClientError(Exception):
    """Error raised for Crossref API failures."""

    message: str
    status_code: Optional[int] = None

    def __str__(self) -> str:
        if self.status_code is None:
            return self.message
        return f"{self.message} (status={self.status_code})"


class CrossrefClient:
    """HTTP client for Crossref works endpoint."""

    BASE_URL = "https://api.crossref.org/works"

    def __init__(
        self,
        *,
        timeout_seconds: float = 30.0,
        max_attempts: int = 5,
        user_agent: str = "doi-extractor-agent/1.0 (mailto:agent@example.com)",
    ) -> None:
        self.timeout_seconds = timeout_seconds
        self.max_attempts = max_attempts
        self._backoffs = (1, 2, 4, 8)
        self._client = httpx.AsyncClient(timeout=timeout_seconds)
        self._headers = {
            "User-Agent": user_agent,
            "Accept": "application/json",
        }

    async def close(self) -> None:
        await self._client.aclose()

    async def get_work(self, doi: str) -> Dict[str, Any]:
        """Fetch a single work by DOI."""
        encoded_doi = quote(doi, safe="")
        url = f"{self.BASE_URL}/{encoded_doi}"
        response = await self._request(url=url, params=None)
        message = response.get("message")
        if not isinstance(message, dict):
            raise CrossrefClientError("Crossref response missing message payload")
        return message

    async def search_works(self, params: Dict[str, Any]) -> Dict[str, Any]:
        """Search works with query/filter/cursor params."""
        response = await self._request(url=self.BASE_URL, params=params)
        message = response.get("message")
        if not isinstance(message, dict):
            raise CrossrefClientError("Crossref response missing message payload")
        return message

    async def _request(self, *, url: str, params: Optional[Dict[str, Any]]) -> Dict[str, Any]:
        last_error: Optional[CrossrefClientError] = None

        for attempt in range(self.max_attempts):
            try:
                resp = await self._client.get(url, params=params, headers=self._headers)

                if resp.status_code == 404:
                    raise CrossrefClientError("Crossref resource not found", status_code=404)

                if resp.status_code == 429 or resp.status_code >= 500:
                    raise CrossrefClientError(
                        "Crossref upstream temporarily unavailable",
                        status_code=resp.status_code,
                    )

                resp.raise_for_status()
                return resp.json()
            except CrossrefClientError as error:
                last_error = error
                if error.status_code in (429, 500, 502, 503, 504) and attempt < self.max_attempts - 1:
                    backoff_seconds = self._backoffs[min(attempt, len(self._backoffs) - 1)]
                    logger.warning(
                        "Crossref request failed (%s), retrying in %ss (%s/%s)",
                        error,
                        backoff_seconds,
                        attempt + 1,
                        self.max_attempts,
                    )
                    await asyncio.sleep(backoff_seconds)
                    continue
                raise
            except httpx.HTTPStatusError as error:
                status_code = error.response.status_code if error.response else None
                raise CrossrefClientError("Crossref request failed", status_code=status_code) from error
            except httpx.RequestError as error:
                last_error = CrossrefClientError("Network error while contacting Crossref")
                if attempt < self.max_attempts - 1:
                    backoff_seconds = self._backoffs[min(attempt, len(self._backoffs) - 1)]
                    logger.warning(
                        "Crossref network request failed (%s), retrying in %ss (%s/%s)",
                        error,
                        backoff_seconds,
                        attempt + 1,
                        self.max_attempts,
                    )
                    await asyncio.sleep(backoff_seconds)
                    continue
                raise last_error from error

        raise last_error or CrossrefClientError("Crossref request failed after retries")
