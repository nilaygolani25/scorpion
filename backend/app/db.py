from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Generator, List, Optional
from zoneinfo import ZoneInfo

from app.config import DB_PATH

IST = ZoneInfo("Asia/Kolkata")


def now_ist_str() -> str:
    return datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST")


class ScorpianDatabase:
    """SQLite persistence for Admin CALL/PUT pattern metadata and User analysis logs (vectors live in Qdrant)."""

    def __init__(self, db_path: Path = DB_PATH) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextmanager
    def _conn(self) -> Generator[sqlite3.Connection, None, None]:
        conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._conn() as conn:
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS reference_patterns (
                    id TEXT PRIMARY KEY,
                    side TEXT NOT NULL CHECK(side IN ('CALL', 'PUT')),
                    filename TEXT NOT NULL,
                    stored_name TEXT NOT NULL,
                    mime_type TEXT NOT NULL,
                    width INTEGER NOT NULL,
                    height INTEGER NOT NULL,
                    pattern_summary TEXT NOT NULL,
                    embedding_dim INTEGER NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            # Auto-migrate legacy schema that had `embedding BLOB NOT NULL`
            cols = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(reference_patterns)").fetchall()
            }
            if "embedding" in cols:
                conn.execute(
                    """
                    CREATE TABLE reference_patterns_new (
                        id TEXT PRIMARY KEY,
                        side TEXT NOT NULL CHECK(side IN ('CALL', 'PUT')),
                        filename TEXT NOT NULL,
                        stored_name TEXT NOT NULL,
                        mime_type TEXT NOT NULL,
                        width INTEGER NOT NULL,
                        height INTEGER NOT NULL,
                        pattern_summary TEXT NOT NULL,
                        embedding_dim INTEGER NOT NULL,
                        created_at TEXT NOT NULL
                    )
                    """
                )
                conn.execute(
                    """
                    INSERT INTO reference_patterns_new (
                        id, side, filename, stored_name, mime_type,
                        width, height, pattern_summary, embedding_dim, created_at
                    )
                    SELECT id, side, filename, stored_name, mime_type,
                           width, height, pattern_summary, embedding_dim, created_at
                    FROM reference_patterns
                    """
                )
                conn.execute("DROP TABLE reference_patterns")
                conn.execute("ALTER TABLE reference_patterns_new RENAME TO reference_patterns")
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_ref_side_created ON reference_patterns(side, created_at DESC);"
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS analysis_history (
                    id TEXT PRIMARY KEY,
                    query_filename TEXT NOT NULL,
                    query_stored_name TEXT NOT NULL,
                    action TEXT NOT NULL,
                    confidence INTEGER NOT NULL,
                    detected_timeframe TEXT NOT NULL,
                    recommended_duration TEXT NOT NULL,
                    pattern_detected TEXT NOT NULL,
                    market_bias TEXT NOT NULL,
                    entry_trigger TEXT NOT NULL,
                    invalidation_note TEXT NOT NULL,
                    reasoning TEXT NOT NULL,
                    matched_refs_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )

    def insert_pattern(
        self,
        *,
        pattern_id: str,
        side: str,
        filename: str,
        stored_name: str,
        mime_type: str,
        width: int,
        height: int,
        pattern_summary: str,
        embedding_dim: int,
    ) -> Dict[str, Any]:
        created_at = now_ist_str()
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO reference_patterns (
                    id, side, filename, stored_name, mime_type,
                    width, height, pattern_summary, embedding_dim, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    pattern_id,
                    side.upper(),
                    filename,
                    stored_name,
                    mime_type,
                    width,
                    height,
                    pattern_summary,
                    int(embedding_dim),
                    created_at,
                ),
            )
        return {
            "id": pattern_id,
            "side": side.upper(),
            "filename": filename,
            "stored_name": stored_name,
            "mime_type": mime_type,
            "width": width,
            "height": height,
            "pattern_summary": pattern_summary,
            "embedding_dim": int(embedding_dim),
            "created_at": created_at,
        }

    def list_patterns(
        self,
        side: Optional[str] = None,
        limit: int = 200,
        offset: int = 0,
    ) -> List[Dict[str, Any]]:
        cols = (
            "id, side, filename, stored_name, mime_type, width, height, "
            "pattern_summary, embedding_dim, created_at"
        )
        query = f"SELECT {cols} FROM reference_patterns"
        params: List[Any] = []
        if side in ("CALL", "PUT"):
            query += " WHERE side = ?"
            params.append(side)
        query += " ORDER BY created_at DESC LIMIT ? OFFSET ?"
        params.extend([limit, offset])

        with self._conn() as conn:
            rows = conn.execute(query, tuple(params)).fetchall()
        return [dict(row) for row in rows]

    def get_pattern(self, pattern_id: str) -> Optional[Dict[str, Any]]:
        with self._conn() as conn:
            row = conn.execute(
                """
                SELECT id, side, filename, stored_name, mime_type, width, height,
                       pattern_summary, embedding_dim, created_at
                FROM reference_patterns WHERE id = ?
                """,
                (pattern_id,),
            ).fetchone()
        return dict(row) if row else None

    def delete_pattern(self, pattern_id: str) -> Optional[Dict[str, Any]]:
        item = self.get_pattern(pattern_id)
        if not item:
            return None
        with self._conn() as conn:
            conn.execute("DELETE FROM reference_patterns WHERE id = ?", (pattern_id,))
        return item

    def update_pattern_side(
        self, pattern_id: str, new_side: str, new_stored_name: str
    ) -> Optional[Dict[str, Any]]:
        item = self.get_pattern(pattern_id)
        if not item:
            return None
        side_clean = new_side.upper()
        with self._conn() as conn:
            conn.execute(
                "UPDATE reference_patterns SET side = ?, stored_name = ? WHERE id = ?",
                (side_clean, new_stored_name, pattern_id),
            )
        return self.get_pattern(pattern_id)

    def get_counts(self) -> Dict[str, int]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT side, COUNT(*) AS cnt FROM reference_patterns GROUP BY side"
            ).fetchall()
        counts = {"CALL": 0, "PUT": 0}
        for row in rows:
            counts[row["side"]] = int(row["cnt"])
        counts["TOTAL"] = counts["CALL"] + counts["PUT"]
        return counts

    def save_analysis(self, record: Dict[str, Any]) -> Dict[str, Any]:
        created_at = now_ist_str()
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO analysis_history (
                    id, query_filename, query_stored_name, action, confidence,
                    detected_timeframe, recommended_duration, pattern_detected,
                    market_bias, entry_trigger, invalidation_note, reasoning,
                    matched_refs_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record["id"],
                    record["query_filename"],
                    record["query_stored_name"],
                    record["action"],
                    int(record["confidence"]),
                    record["detected_timeframe"],
                    record["recommended_duration"],
                    record["pattern_detected"],
                    record["market_bias"],
                    record["entry_trigger"],
                    record["invalidation_note"],
                    record["reasoning"],
                    json.dumps(record.get("matched_refs", {}), ensure_ascii=False),
                    created_at,
                ),
            )
        return {**record, "created_at": created_at}

    def list_analysis_history(self, limit: int = 20) -> List[Dict[str, Any]]:
        with self._conn() as conn:
            rows = conn.execute(
                """
                SELECT * FROM analysis_history
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        items: List[Dict[str, Any]] = []
        for row in rows:
            d = dict(row)
            try:
                d["matched_refs"] = json.loads(d.pop("matched_refs_json", "{}"))
            except json.JSONDecodeError:
                d["matched_refs"] = {}
            items.append(d)
        return items

    def delete_analysis(self, analysis_id: str) -> Optional[Dict[str, Any]]:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT id, query_stored_name FROM analysis_history WHERE id = ?",
                (analysis_id,),
            ).fetchone()
            if not row:
                return None
            conn.execute("DELETE FROM analysis_history WHERE id = ?", (analysis_id,))
        return dict(row)

    def clear_analysis_history(self) -> List[Dict[str, Any]]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT id, query_stored_name FROM analysis_history"
            ).fetchall()
            conn.execute("DELETE FROM analysis_history")
        return [dict(r) for r in rows]
