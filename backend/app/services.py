from __future__ import annotations

from typing import Dict, Optional

from app.ai_engine import pattern_file_exists
from app.db import ScorpianDatabase
from app.vector_store import ScorpianVectorStore

_db_instance: Optional[ScorpianDatabase] = None
_vector_store_instance: Optional[ScorpianVectorStore] = None


def get_db() -> ScorpianDatabase:
    global _db_instance
    if _db_instance is None:
        _db_instance = ScorpianDatabase()
    return _db_instance


def get_vector_store() -> ScorpianVectorStore:
    global _vector_store_instance
    if _vector_store_instance is None:
        _vector_store_instance = ScorpianVectorStore()
    return _vector_store_instance


def reset_vector_store() -> None:
    """Clear cached Qdrant client so updated .env credentials take effect immediately."""
    global _vector_store_instance
    _vector_store_instance = None


def reconcile_library_and_qdrant() -> Dict[str, int]:
    """Remove stale SQLite rows missing disk images and prune orphan Qdrant vectors."""
    db = get_db()
    rows = db.list_patterns(limit=1000)
    removed_missing_files = 0
    valid_ids: set[str] = set()

    for row in rows:
        if pattern_file_exists(row["side"], row["stored_name"]):
            valid_ids.add(row["id"])
        else:
            db.delete_pattern(row["id"])
            removed_missing_files += 1

    pruned_vectors = 0
    try:
        vector_store = get_vector_store()
        pruned_vectors = vector_store.prune_orphan_points(valid_ids)
    except Exception:
        pass

    return {
        "valid_patterns": len(valid_ids),
        "removed_missing_files": removed_missing_files,
        "pruned_vectors": pruned_vectors,
    }
