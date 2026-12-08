from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any, Dict, Literal

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import FileResponse

from app.ai_engine import (
    analyze_user_chart,
    embed_image_bytes,
    pattern_file_exists,
    validate_and_normalize_image,
)
from app.config import CALL_DIR, PUT_DIR, QUERIES_DIR, get_gemini_api_key, get_openai_api_key, get_qdrant_config
from app.services import get_db, get_vector_store
from app.vector_store import QdrantNotConfiguredError

router = APIRouter(prefix="/api", tags=["User & Media"])


def _format_ref(item: Dict[str, Any]) -> Dict[str, Any]:
    category = "call" if item["side"] == "CALL" else "put"
    return {
        "id": item["id"],
        "side": item["side"],
        "filename": item["filename"],
        "similarity": item.get("similarity", 0.0),
        "similarity_pct": item.get("similarity_pct", 0.0),
        "pattern_summary": item["pattern_summary"],
        "image_url": f"/api/media/{category}/{item['stored_name']}",
    }


@router.get("/user/library-stats")
async def get_library_stats() -> Dict[str, Any]:
    db = get_db()
    counts = db.get_counts()
    cfg = get_qdrant_config()
    try:
        vec_status = get_vector_store().get_status()
    except Exception as exc:
        vec_status = {
            "engine": "Qdrant Cloud",
            "mode": "cloud",
            "configured": False,
            "connected": False,
            "collection": cfg["collection"],
            "points_count": 0,
            "error": str(exc),
        }

    return {
        "api_key_configured": bool(get_gemini_api_key()),
        "openai_key_configured": bool(get_openai_api_key()),
        "qdrant_connected": bool(vec_status.get("connected")),
        "counts": counts,
        "vector_db": vec_status,
        "ready": (
            bool(get_gemini_api_key())
            and bool(get_openai_api_key())
            and bool(vec_status.get("connected"))
            and counts["TOTAL"] > 0
        ),
    }


@router.post("/user/analyze")
async def analyze_chart(file: UploadFile = File(...)) -> Dict[str, Any]:
    if not get_gemini_api_key():
        raise HTTPException(
            status_code=400,
            detail="GEMINI_API_KEY is not configured yet. Please log in to Admin (/admin) and add your Gemini key.",
        )
    if not get_openai_api_key():
        raise HTTPException(
            status_code=400,
            detail="OPENAI_API_KEY is not configured yet. Please log in to Admin (/admin) and add your OpenAI key for gpt-4.1.",
        )

    db = get_db()
    try:
        vector_store = get_vector_store()
    except QdrantNotConfiguredError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    counts = db.get_counts()
    if counts["CALL"] == 0 and counts["PUT"] == 0:
        raise HTTPException(
            status_code=400,
            detail="Admin library is empty. Please upload CALL and PUT candlestick photos in /admin first.",
        )

    orig_name = file.filename or "live_chart.jpg"
    try:
        raw_bytes = await file.read()
        norm_bytes, mime_type, width, height = validate_and_normalize_image(raw_bytes)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    try:
        query_embedding = embed_image_bytes(norm_bytes, mime_type)
        matches = vector_store.search_similar_patterns(query_embedding, top_k_per_side=8)
        top_call: list[Dict[str, Any]] = []
        top_put: list[Dict[str, Any]] = []
        orphan_ids: list[str] = []

        for side, bucket in (("CALL", top_call), ("PUT", top_put)):
            for ref in matches.get(side, []):
                pid = ref.get("id", "")
                db_row = db.get_pattern(pid)
                if db_row and pattern_file_exists(db_row["side"], db_row["stored_name"]):
                    if len(bucket) < 4:
                        bucket.append({**ref, "side": db_row["side"], "stored_name": db_row["stored_name"]})
                else:
                    if pid:
                        orphan_ids.append(pid)
                        if db_row:
                            db.delete_pattern(pid)

        for oid in orphan_ids:
            try:
                vector_store.delete_pattern(oid)
            except Exception:
                pass

        ai_result = analyze_user_chart(norm_bytes, mime_type, top_call, top_put)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"AI Analysis failed: {exc}")

    analysis_id = str(uuid.uuid4())
    query_stored = f"query_{analysis_id.replace('-', '')[:16]}.jpg"
    (QUERIES_DIR / query_stored).write_bytes(norm_bytes)

    matched_refs = {
        "CALL": [_format_ref(r) for r in top_call],
        "PUT": [_format_ref(r) for r in top_put],
    }

    saved = db.save_analysis(
        {
            "id": analysis_id,
            "query_filename": orig_name,
            "query_stored_name": query_stored,
            "action": ai_result["action"],
            "confidence": int(ai_result["confidence"]),
            "detected_timeframe": ai_result["detected_timeframe"],
            "recommended_duration": ai_result["recommended_duration"],
            "pattern_detected": ai_result["pattern_detected"],
            "market_bias": ai_result["market_bias"],
            "entry_trigger": ai_result["entry_trigger"],
            "invalidation_note": ai_result["invalidation_note"],
            "reasoning": ai_result["reasoning"],
            "matched_side_explanation": ai_result.get("matched_side_explanation", ""),
            "matched_refs": matched_refs,
        }
    )

    return {
        **saved,
        "query_image_url": f"/api/media/queries/{query_stored}",
        "library_counts": counts,
    }


@router.get("/user/history")
async def get_analysis_history() -> Dict[str, Any]:
    db = get_db()
    items = db.list_analysis_history(limit=15)
    for item in items:
        item["query_image_url"] = f"/api/media/queries/{item['query_stored_name']}"
        refs = item.get("matched_refs") or {}
        for side_key in ("CALL", "PUT"):
            valid_list = []
            for ref in refs.get(side_key, []):
                image_url = ref.get("image_url", "")
                stored_name = image_url.rsplit("/", 1)[-1] if "/" in image_url else ""
                if stored_name and pattern_file_exists(side_key, stored_name):
                    valid_list.append(ref)
            refs[side_key] = valid_list
        item["matched_refs"] = refs
    return {"history": items}


@router.delete("/user/history/{analysis_id}")
async def delete_analysis_history_item(analysis_id: str) -> Dict[str, Any]:
    db = get_db()
    deleted = db.delete_analysis(analysis_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Analysis record not found.")

    file_path = QUERIES_DIR / deleted["query_stored_name"]
    if file_path.exists():
        file_path.unlink()

    return {"deleted": True, "id": analysis_id}


@router.delete("/user/history")
async def clear_all_analysis_history() -> Dict[str, Any]:
    db = get_db()
    deleted_rows = db.clear_analysis_history()
    for row in deleted_rows:
        file_path = QUERIES_DIR / row["query_stored_name"]
        if file_path.exists():
            file_path.unlink()
    return {"cleared": True, "deleted_count": len(deleted_rows)}


@router.get("/media/{category}/{filename}")
async def get_media_file(category: Literal["call", "put", "queries"], filename: str):
    if "/" in filename or "\\" in filename or ".." in filename:
        raise HTTPException(status_code=400, detail="Invalid filename.")

    folder_map = {
        "call": CALL_DIR,
        "put": PUT_DIR,
        "queries": QUERIES_DIR,
    }
    file_path: Path = folder_map[category] / filename
    if not file_path.exists() or not file_path.is_file():
        raise HTTPException(status_code=404, detail="Image not found.")

    return FileResponse(path=file_path, media_type="image/jpeg")
