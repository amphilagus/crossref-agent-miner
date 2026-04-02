"""SQLite + JSONL persistence layer for agent tools."""
from __future__ import annotations

import csv
import json
import os
import sqlite3
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional


DEFAULT_DB_PATH = Path("./data/crossref_agent_miner.db")
DEFAULT_DATASETS_DIR = Path("./data/datasets")
DEFAULT_EXPORTS_DIR = Path("./data/exports")


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass
class Checkpoint:
    dataset_id: str
    cursor: str
    fetched_count: int
    updated_at: str


class Repository:
    """Repository for datasets, checkpoints, runs, and works."""

    def __init__(
        self,
        db_path: Optional[str] = None,
        datasets_dir: Optional[str] = None,
        exports_dir: Optional[str] = None,
    ) -> None:
        self.db_path = Path(
            db_path
            or os.getenv("CROSSREF_AGENT_MINER_DB_PATH")
            or os.getenv("DOI_EXTRACTOR_DB_PATH")
            or str(DEFAULT_DB_PATH)
        )
        self.datasets_dir = Path(
            datasets_dir
            or os.getenv("CROSSREF_AGENT_MINER_DATASETS_DIR")
            or os.getenv("DOI_EXTRACTOR_DATASETS_DIR")
            or str(DEFAULT_DATASETS_DIR)
        )
        self.exports_dir = Path(
            exports_dir
            or os.getenv("CROSSREF_AGENT_MINER_EXPORTS_DIR")
            or os.getenv("DOI_EXTRACTOR_EXPORTS_DIR")
            or str(DEFAULT_EXPORTS_DIR)
        )

        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.datasets_dir.mkdir(parents=True, exist_ok=True)
        self.exports_dir.mkdir(parents=True, exist_ok=True)

        self.conn = sqlite3.connect(str(self.db_path))
        self.conn.row_factory = sqlite3.Row
        self._init_db()

    def close(self) -> None:
        self.conn.close()

    def _init_db(self) -> None:
        with self.conn:
            self.conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS works (
                    doi TEXT PRIMARY KEY,
                    payload TEXT NOT NULL,
                    title TEXT,
                    journal TEXT,
                    published TEXT,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS datasets (
                    dataset_id TEXT PRIMARY KEY,
                    tool TEXT NOT NULL,
                    query TEXT,
                    filters_json TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    total_count INTEGER NOT NULL DEFAULT 0,
                    status TEXT NOT NULL DEFAULT 'running'
                );

                CREATE TABLE IF NOT EXISTS dataset_items (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    dataset_id TEXT NOT NULL,
                    doi TEXT NOT NULL,
                    payload TEXT NOT NULL,
                    cursor TEXT,
                    created_at TEXT NOT NULL,
                    UNIQUE(dataset_id, doi),
                    FOREIGN KEY(dataset_id) REFERENCES datasets(dataset_id)
                );

                CREATE INDEX IF NOT EXISTS idx_dataset_items_dataset_id
                    ON dataset_items(dataset_id);

                CREATE TABLE IF NOT EXISTS checkpoints (
                    dataset_id TEXT PRIMARY KEY,
                    cursor TEXT NOT NULL,
                    fetched_count INTEGER NOT NULL DEFAULT 0,
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY(dataset_id) REFERENCES datasets(dataset_id)
                );

                CREATE TABLE IF NOT EXISTS runs (
                    run_id TEXT PRIMARY KEY,
                    tool TEXT NOT NULL,
                    input_json TEXT,
                    status TEXT NOT NULL,
                    error_json TEXT,
                    started_at TEXT NOT NULL,
                    finished_at TEXT
                );
                """
            )

    def start_run(self, tool: str, payload: Dict[str, Any]) -> str:
        run_id = str(uuid.uuid4())
        started_at = utc_now_iso()
        with self.conn:
            self.conn.execute(
                """
                INSERT INTO runs(run_id, tool, input_json, status, started_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (run_id, tool, json.dumps(payload, ensure_ascii=False), "running", started_at),
            )
        return run_id

    def finish_run(self, run_id: str, status: str, error: Optional[Dict[str, Any]] = None) -> None:
        with self.conn:
            self.conn.execute(
                """
                UPDATE runs
                SET status = ?, error_json = ?, finished_at = ?
                WHERE run_id = ?
                """,
                (
                    status,
                    json.dumps(error, ensure_ascii=False) if error else None,
                    utc_now_iso(),
                    run_id,
                ),
            )

    def create_dataset(
        self,
        *,
        tool: str,
        query: Optional[str],
        filters: Dict[str, Any],
        dataset_id: Optional[str] = None,
    ) -> str:
        resolved_dataset_id = dataset_id or str(uuid.uuid4())
        now = utc_now_iso()

        with self.conn:
            self.conn.execute(
                """
                INSERT OR IGNORE INTO datasets(dataset_id, tool, query, filters_json, created_at, updated_at, status)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    resolved_dataset_id,
                    tool,
                    query,
                    json.dumps(filters, ensure_ascii=False),
                    now,
                    now,
                    "running",
                ),
            )

        return resolved_dataset_id

    def update_dataset(self, dataset_id: str, *, total_count: Optional[int] = None, status: Optional[str] = None) -> None:
        now = utc_now_iso()
        updates: List[str] = ["updated_at = ?"]
        params: List[Any] = [now]

        if total_count is not None:
            updates.append("total_count = ?")
            params.append(total_count)

        if status is not None:
            updates.append("status = ?")
            params.append(status)

        params.append(dataset_id)

        with self.conn:
            self.conn.execute(
                f"UPDATE datasets SET {', '.join(updates)} WHERE dataset_id = ?",
                tuple(params),
            )

    def get_dataset(self, dataset_id: str) -> Optional[Dict[str, Any]]:
        row = self.conn.execute(
            "SELECT * FROM datasets WHERE dataset_id = ?",
            (dataset_id,),
        ).fetchone()
        if not row:
            return None
        return dict(row)

    def upsert_work(self, work: Dict[str, Any]) -> None:
        doi = work.get("doi")
        if not doi:
            return

        now = utc_now_iso()
        with self.conn:
            self.conn.execute(
                """
                INSERT INTO works(doi, payload, title, journal, published, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(doi) DO UPDATE SET
                    payload = excluded.payload,
                    title = excluded.title,
                    journal = excluded.journal,
                    published = excluded.published,
                    updated_at = excluded.updated_at
                """,
                (
                    doi,
                    json.dumps(work, ensure_ascii=False),
                    work.get("title"),
                    work.get("journal"),
                    work.get("published"),
                    now,
                ),
            )

    def get_work(self, doi: str) -> Optional[Dict[str, Any]]:
        row = self.conn.execute(
            "SELECT payload FROM works WHERE doi = ?",
            (doi,),
        ).fetchone()
        if not row:
            return None
        return json.loads(row["payload"])

    def insert_dataset_items(self, dataset_id: str, cursor: str, works: List[Dict[str, Any]]) -> int:
        inserted = 0
        now = utc_now_iso()

        with self.conn:
            for work in works:
                doi = work.get("doi")
                if not doi:
                    continue
                self.conn.execute(
                    """
                    INSERT INTO works(doi, payload, title, journal, published, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    ON CONFLICT(doi) DO UPDATE SET
                        payload = excluded.payload,
                        title = excluded.title,
                        journal = excluded.journal,
                        published = excluded.published,
                        updated_at = excluded.updated_at
                    """,
                    (
                        doi,
                        json.dumps(work, ensure_ascii=False),
                        work.get("title"),
                        work.get("journal"),
                        work.get("published"),
                        now,
                    ),
                )
                cur = self.conn.execute(
                    """
                    INSERT OR IGNORE INTO dataset_items(dataset_id, doi, payload, cursor, created_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        dataset_id,
                        doi,
                        json.dumps(work, ensure_ascii=False),
                        cursor,
                        now,
                    ),
                )
                if cur.rowcount > 0:
                    inserted += 1

        return inserted

    def count_dataset_items(self, dataset_id: str) -> int:
        row = self.conn.execute(
            "SELECT COUNT(*) AS c FROM dataset_items WHERE dataset_id = ?",
            (dataset_id,),
        ).fetchone()
        return int(row["c"]) if row else 0

    def get_dataset_items(self, dataset_id: str) -> List[Dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT payload FROM dataset_items WHERE dataset_id = ? ORDER BY id ASC",
            (dataset_id,),
        ).fetchall()
        return [json.loads(row["payload"]) for row in rows]

    def upsert_checkpoint(self, dataset_id: str, cursor: str, fetched_count: int) -> None:
        with self.conn:
            self.conn.execute(
                """
                INSERT INTO checkpoints(dataset_id, cursor, fetched_count, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(dataset_id) DO UPDATE SET
                    cursor = excluded.cursor,
                    fetched_count = excluded.fetched_count,
                    updated_at = excluded.updated_at
                """,
                (dataset_id, cursor, fetched_count, utc_now_iso()),
            )

    def get_checkpoint(self, dataset_id: str) -> Optional[Checkpoint]:
        row = self.conn.execute(
            "SELECT dataset_id, cursor, fetched_count, updated_at FROM checkpoints WHERE dataset_id = ?",
            (dataset_id,),
        ).fetchone()
        if not row:
            return None
        return Checkpoint(
            dataset_id=row["dataset_id"],
            cursor=row["cursor"],
            fetched_count=int(row["fetched_count"]),
            updated_at=row["updated_at"],
        )

    def write_dataset_snapshot(self, dataset_id: str) -> Path:
        items = self.get_dataset_items(dataset_id)
        snapshot_path = self.datasets_dir / f"{dataset_id}.jsonl"
        with snapshot_path.open("w", encoding="utf-8") as fh:
            for item in items:
                fh.write(json.dumps(item, ensure_ascii=False) + "\n")
        return snapshot_path

    def export_dataset(self, dataset_id: str, fmt: str) -> Path:
        items = self.get_dataset_items(dataset_id)
        if not items:
            raise ValueError(f"Dataset {dataset_id} has no records")

        export_path = self.exports_dir / f"{dataset_id}.{fmt}"

        if fmt == "jsonl":
            with export_path.open("w", encoding="utf-8") as fh:
                for item in items:
                    fh.write(json.dumps(item, ensure_ascii=False) + "\n")
            return export_path

        if fmt == "csv":
            fieldnames = [
                "doi",
                "title",
                "authors",
                "published",
                "journal",
                "abstract",
                "url",
                "citation_count",
                "issn",
                "eissn",
                "work_type",
                "publisher",
            ]
            with export_path.open("w", encoding="utf-8", newline="") as fh:
                writer = csv.DictWriter(fh, fieldnames=fieldnames)
                writer.writeheader()
                for item in items:
                    row = {key: item.get(key) for key in fieldnames}
                    row["authors"] = " | ".join(item.get("authors") or [])
                    writer.writerow(row)
            return export_path

        if fmt == "bibtex":
            with export_path.open("w", encoding="utf-8") as fh:
                for item in items:
                    entry = self._to_bibtex_entry(item)
                    fh.write(entry + "\n\n")
            return export_path

        raise ValueError(f"Unsupported export format: {fmt}")

    def _to_bibtex_entry(self, item: Dict[str, Any]) -> str:
        doi = item.get("doi", "unknown")
        year = ""
        published = item.get("published")
        if isinstance(published, str) and len(published) >= 4:
            year = published[:4]

        authors = item.get("authors") or []
        key_prefix = "unknown"
        if authors:
            key_prefix = authors[0].split(" ")[-1].lower()
        citation_key = f"{key_prefix}{year or 'noyear'}"

        lines = [f"@article{{{citation_key},"]
        if item.get("title"):
            lines.append(f"  title = {{{item['title']}}},")
        if authors:
            lines.append(f"  author = {{{' and '.join(authors)}}},")
        if item.get("journal"):
            lines.append(f"  journal = {{{item['journal']}}},")
        if year:
            lines.append(f"  year = {{{year}}},")
        lines.append(f"  doi = {{{doi}}},")
        if item.get("url"):
            lines.append(f"  url = {{{item['url']}}},")
        lines.append("}")
        return "\n".join(lines)
