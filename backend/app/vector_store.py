from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np
from qdrant_client import QdrantClient, models

from app.config import QDRANT_DIR, get_embedding_dim, get_qdrant_config


class QdrantNotConfiguredError(RuntimeError):
    """Raised when Qdrant Cloud mode is required but QDRANT_URL / QDRANT_API_KEY are missing."""


def l2_normalize(vec: np.ndarray) -> np.ndarray:
    arr = np.asarray(vec, dtype=np.float32)
    norm = float(np.linalg.norm(arr))
    if norm == 0.0:
        return arr
    return arr / norm


class ScorpianVectorStore:
    """Qdrant Cloud Vector DB wrapper (cloud.qdrant.io)."""

    def __init__(
        self,
        *,
        local_path: Optional[Path] = None,
        url: Optional[str] = None,
        api_key: Optional[str] = None,
        collection_name: Optional[str] = None,
        vector_size: Optional[int] = None,
        in_memory: bool = False,
        require_cloud: Optional[bool] = None,
    ) -> None:
        cfg = get_qdrant_config()
        self.collection = collection_name or cfg["collection"]
        self.vector_size = vector_size or get_embedding_dim()
        self.remote_url = url if url is not None else cfg["url"]
        self.remote_api_key = api_key if api_key is not None else cfg["api_key"]
        self.require_cloud = cfg["require_cloud"] if require_cloud is None else require_cloud
        self.local_path = local_path or QDRANT_DIR

        if in_memory:
            self.mode = "memory"
            self.client = QdrantClient(":memory:")
        elif self.remote_url:
            if self.require_cloud and not self.remote_api_key:
                raise QdrantNotConfiguredError(
                    "QDRANT_API_KEY is missing. Add your cloud.qdrant.io API key in backend/.env or /admin."
                )
            self.mode = "cloud"
            self.client = QdrantClient(
                url=self.remote_url,
                api_key=self.remote_api_key or None,
                timeout=30,
            )
        elif self.require_cloud:
            raise QdrantNotConfiguredError(
                "Qdrant Cloud is not configured. Add QDRANT_URL and QDRANT_API_KEY from cloud.qdrant.io."
            )
        else:
            self.mode = "local"
            self.local_path.mkdir(parents=True, exist_ok=True)
            self.client = QdrantClient(path=str(self.local_path))

        self._ensure_collection()

    def _ensure_collection(self) -> None:
        existing = [c.name for c in self.client.get_collections().collections]
        if self.collection not in existing:
            self.client.create_collection(
                collection_name=self.collection,
                vectors_config=models.VectorParams(
                    size=self.vector_size,
                    distance=models.Distance.COSINE,
                ),
            )

        # Qdrant Cloud requires a keyword payload index on 'side' before filtering by CALL/PUT.
        if self.mode == "cloud":
            info = self.client.get_collection(self.collection)
            indexed_fields = set((info.payload_schema or {}).keys())
            if "side" not in indexed_fields:
                self.client.create_payload_index(
                    collection_name=self.collection,
                    field_name="side",
                    field_schema=models.PayloadSchemaType.KEYWORD,
                )

    def upsert_pattern(self, pattern_id: str, embedding: np.ndarray, payload: Dict[str, Any]) -> None:
        vec = l2_normalize(embedding).tolist()
        self.client.upsert(
            collection_name=self.collection,
            points=[
                models.PointStruct(
                    id=pattern_id,
                    vector=vec,
                    payload=payload,
                )
            ],
        )

    def delete_pattern(self, pattern_id: str) -> None:
        self.client.delete(
            collection_name=self.collection,
            points_selector=models.PointIdsList(points=[pattern_id]),
        )

    def update_pattern_side(self, pattern_id: str, new_side: str, new_stored_name: str) -> None:
        self.client.set_payload(
            collection_name=self.collection,
            payload={
                "side": new_side.upper(),
                "stored_name": new_stored_name,
            },
            points=[pattern_id],
        )

    def prune_orphan_points(self, valid_ids: set[str]) -> int:
        """Delete any vectors in Qdrant whose pattern ID no longer exists in SQLite/disk."""
        orphan_ids: List[str] = []
        offset = None
        while True:
            points, next_offset = self.client.scroll(
                collection_name=self.collection,
                limit=256,
                offset=offset,
                with_payload=False,
                with_vectors=False,
            )
            if not points:
                break
            for pt in points:
                pid = str(pt.id)
                if pid not in valid_ids:
                    orphan_ids.append(pid)
            if next_offset is None:
                break
            offset = next_offset

        if orphan_ids:
            self.client.delete(
                collection_name=self.collection,
                points_selector=models.PointIdsList(points=orphan_ids),
            )
        return len(orphan_ids)

    def search_similar_patterns(
        self,
        query_embedding: np.ndarray,
        *,
        top_k_per_side: int = 4,
    ) -> Dict[str, List[Dict[str, Any]]]:
        """Search Qdrant HNSW index for the closest CALL and PUT reference patterns."""
        q_vec = l2_normalize(query_embedding).tolist()
        results: Dict[str, List[Dict[str, Any]]] = {"CALL": [], "PUT": []}

        for side in ("CALL", "PUT"):
            response = self.client.query_points(
                collection_name=self.collection,
                query=q_vec,
                query_filter=models.Filter(
                    must=[
                        models.FieldCondition(
                            key="side",
                            match=models.MatchValue(value=side),
                        )
                    ]
                ),
                limit=top_k_per_side,
                with_payload=True,
            )
            side_matches: List[Dict[str, Any]] = []
            for point in response.points:
                payload = dict(point.payload or {})
                score = float(point.score or 0.0)
                side_matches.append(
                    {
                        "id": str(point.id),
                        "side": payload.get("side", side),
                        "filename": payload.get("filename", ""),
                        "stored_name": payload.get("stored_name", ""),
                        "pattern_summary": payload.get("pattern_summary", ""),
                        "similarity": round(score, 4),
                        "similarity_pct": round(max(0.0, min(100.0, score * 100.0)), 1),
                    }
                )
            results[side] = side_matches

        return results

    def get_status(self) -> Dict[str, Any]:
        info = self.client.get_collection(self.collection)
        return {
            "engine": "Qdrant Cloud" if self.mode == "cloud" else "Qdrant",
            "mode": self.mode,
            "configured": True,
            "connected": True,
            "collection": self.collection,
            "points_count": int(info.points_count or 0),
            "location": self.remote_url if self.mode == "cloud" else str(self.local_path),
            "requires_api_key": self.mode == "cloud",
        }
