from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import os
import re
import shutil
import uuid
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from pydantic import BaseModel

from app.ai_engine import (
    describe_reference_chart,
    embed_image_bytes,
    get_key_pool_status,
    reset_key_pool,
    validate_and_normalize_image,
)
from app.auth import require_admin
from app.config import (
    CALL_DIR,
    ENV_PATH,
    PUT_DIR,
    get_embedding_dim,
    get_embedding_model,
    get_gemini_api_key,
    get_openai_api_key,
    get_qdrant_config,
    get_vision_model,
    parse_api_key_list,
)
from app.services import get_db, get_vector_store, reconcile_library_and_qdrant, reset_vector_store
from app.vector_store import QdrantNotConfiguredError

router = APIRouter(prefix="/api/admin", tags=["Admin"])


class ApiKeyUpdateRequest(BaseModel):
    api_key: str


class QdrantConfigRequest(BaseModel):
    url: str
    api_key: str
    collection: str = "scorpian_patterns"


class MoveSideRequest(BaseModel):
    side: Literal["CALL", "PUT"]


def _upsert_env_vars(updates: Dict[str, str]) -> None:
    content = ENV_PATH.read_text(encoding="utf-8") if ENV_PATH.exists() else ""
    for key, val in updates.items():
        pattern = rf"^{re.escape(key)}=.*$"
        if re.search(pattern, content, flags=re.MULTILINE):
            content = re.sub(pattern, f"{key}={val}", content, flags=re.MULTILINE)
        else:
            content = f"{content.rstrip()}\n{key}={val}\n".lstrip()
        os.environ[key] = val
    ENV_PATH.write_text(content, encoding="utf-8")


def _safe_vector_status() -> Dict[str, Any]:
    cfg = get_qdrant_config()
    try:
        store = get_vector_store()
        return store.get_status()
    except QdrantNotConfiguredError as exc:
        return {
            "engine": "Qdrant Cloud",
            "mode": "cloud",
            "configured": False,
            "connected": False,
            "collection": cfg["collection"],
            "points_count": 0,
            "location": cfg["url"] or "",
            "error": str(exc),
        }
    except Exception as exc:
        return {
            "engine": "Qdrant Cloud",
            "mode": "cloud",
            "configured": bool(cfg["url"] and cfg["api_key"]),
            "connected": False,
            "collection": cfg["collection"],
            "points_count": 0,
            "location": cfg["url"] or "",
            "error": str(exc),
        }


def _serialize_pattern(item: Dict[str, Any]) -> Dict[str, Any]:
    category = "call" if item["side"] == "CALL" else "put"
    return {
        **item,
        "image_url": f"/api/media/{category}/{item['stored_name']}",
    }


@router.get("/status")
async def get_admin_status(_admin=Depends(require_admin)) -> Dict[str, Any]:
    db = get_db()
    key = get_gemini_api_key()
    openai_key = get_openai_api_key()
    pool = get_key_pool_status()
    counts = db.get_counts()
    masked = f"{key[:6]}...{key[-4:]}" if len(key) > 12 else ("Configured" if key else "")
    openai_masked = (
        f"{openai_key[:7]}...{openai_key[-4:]}"
        if len(openai_key) > 12
        else ("Configured" if openai_key else "")
    )
    return {
        "api_key_configured": bool(key),
        "api_key_masked": masked,
        "gemini_pool": pool["gemini"],
        "openai_key_configured": bool(openai_key),
        "openai_key_masked": openai_masked,
        "openai_pool": pool["openai"],
        "embedding_model": get_embedding_model(),
        "vision_model": get_vision_model(),
        "embedding_dim": get_embedding_dim(),
        "counts": counts,
        "vector_db": _safe_vector_status(),
    }


@router.post("/api-key")
async def update_gemini_api_key(body: ApiKeyUpdateRequest, _admin=Depends(require_admin)) -> Dict[str, Any]:
    keys = [k for k in parse_api_key_list(body.api_key) if len(k) >= 15]
    if not keys:
        raise HTTPException(
            status_code=400,
            detail="Please provide at least one valid Google AI Studio API key (comma or new-line separated).",
        )

    _upsert_env_vars({"GEMINI_API_KEY": ",".join(keys)})
    reset_key_pool("gemini")
    primary = keys[0]
    return {
        "saved": True,
        "keys_count": len(keys),
        "api_key_masked": f"{primary[:6]}...{primary[-4:]}",
    }


@router.post("/openai-key")
async def update_openai_api_key(body: ApiKeyUpdateRequest, _admin=Depends(require_admin)) -> Dict[str, Any]:
    keys = [k for k in parse_api_key_list(body.api_key) if len(k) >= 15]
    if not keys:
        raise HTTPException(
            status_code=400,
            detail="Please provide at least one valid OpenAI / OpenRouter API key (comma or new-line separated).",
        )

    _upsert_env_vars({"OPENAI_API_KEY": ",".join(keys)})
    reset_key_pool("openai")
    primary = keys[0]
    return {
        "saved": True,
        "keys_count": len(keys),
        "openai_key_masked": f"{primary[:7]}...{primary[-4:]}",
    }


@router.post("/qdrant-config")
async def update_qdrant_config(body: QdrantConfigRequest, _admin=Depends(require_admin)) -> Dict[str, Any]:
    url = body.url.strip().rstrip("/")
    api_key = body.api_key.strip()
    collection = (body.collection or "scorpian_patterns").strip()

    if not url.startswith("http"):
        raise HTTPException(status_code=400, detail="Please enter a valid Qdrant Cloud URL (https://...).")
    if not api_key or len(api_key) < 10:
        raise HTTPException(status_code=400, detail="Please enter a valid Qdrant Cloud API key.")

    _upsert_env_vars(
        {
            "QDRANT_REQUIRE_CLOUD": "true",
            "QDRANT_URL": url,
            "QDRANT_API_KEY": api_key,
            "QDRANT_COLLECTION": collection,
        }
    )
    reset_vector_store()

    try:
        status = get_vector_store().get_status()
    except Exception as exc:
        reset_vector_store()
        raise HTTPException(
            status_code=400,
            detail=f"Saved credentials, but failed connecting to Qdrant Cloud: {exc}",
        )

    return {"saved": True, "vector_db": status}


@router.post("/upload")
async def upload_reference_images(
    side: Literal["CALL", "PUT"] = Form(...),
    files: List[UploadFile] = File(...),
    generate_summary: bool = Form(default=False),
    _admin=Depends(require_admin),
) -> Dict[str, Any]:
    if not get_gemini_api_key():
        raise HTTPException(
            status_code=400,
            detail="GEMINI_API_KEY is missing. Set it in backend/.env or save it in Admin API Key settings first.",
        )

    if not files:
        raise HTTPException(status_code=400, detail="Please select at least one candlestick image.")

    db = get_db()
    try:
        vector_store = get_vector_store()
    except QdrantNotConfiguredError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    target_dir: Path = CALL_DIR if side == "CALL" else PUT_DIR

    uploaded_items: List[Dict[str, Any]] = []
    failed_items: List[Dict[str, str]] = []

    raw_batch: List[tuple[str, bytes]] = []
    for upload in files:
        raw_bytes = await upload.read()
        raw_batch.append((upload.filename or "chart.jpg", raw_bytes))

    def _prepare_one(item: tuple[str, bytes]) -> tuple[str, Dict[str, Any] | Exception]:
        orig_name, raw_bytes = item
        try:
            norm_bytes, mime_type, width, height = validate_and_normalize_image(raw_bytes)
            embedding = embed_image_bytes(norm_bytes, mime_type)
            summary = (
                describe_reference_chart(norm_bytes, mime_type, side)
                if generate_summary
                else f"Admin {side} candlestick setup"
            )
            return orig_name, {
                "norm_bytes": norm_bytes,
                "mime_type": mime_type,
                "width": width,
                "height": height,
                "embedding": embedding,
                "summary": summary,
            }
        except Exception as exc:
            return orig_name, exc

    with ThreadPoolExecutor(max_workers=min(4, len(raw_batch))) as pool:
        prepared = list(pool.map(_prepare_one, raw_batch))

    for orig_name, res in prepared:
        if isinstance(res, Exception):
            failed_items.append({"filename": orig_name, "error": str(res)})
            continue

        try:
            pattern_id = str(uuid.uuid4())
            stored_name = f"{side.lower()}_{pattern_id.replace('-', '')[:16]}.jpg"
            saved_path = target_dir / stored_name
            saved_path.write_bytes(res["norm_bytes"])

            payload = {
                "side": side,
                "filename": orig_name,
                "stored_name": stored_name,
                "pattern_summary": res["summary"],
            }
            vector_store.upsert_pattern(pattern_id, res["embedding"], payload)

            try:
                saved = db.insert_pattern(
                    pattern_id=pattern_id,
                    side=side,
                    filename=orig_name,
                    stored_name=stored_name,
                    mime_type=res["mime_type"],
                    width=res["width"],
                    height=res["height"],
                    pattern_summary=res["summary"],
                    embedding_dim=int(res["embedding"].shape[0]),
                )
            except Exception:
                try:
                    vector_store.delete_pattern(pattern_id)
                except Exception:
                    pass
                if saved_path.exists():
                    saved_path.unlink()
                raise

            uploaded_items.append(_serialize_pattern(saved))
        except Exception as exc:
            failed_items.append({"filename": orig_name, "error": str(exc)})

    return {
        "side": side,
        "uploaded_count": len(uploaded_items),
        "failed_count": len(failed_items),
        "uploaded": uploaded_items,
        "failed": failed_items,
        "counts": db.get_counts(),
    }


@router.get("/patterns")
async def list_reference_patterns(
    side: Optional[Literal["CALL", "PUT"]] = Query(default=None),
    limit: int = Query(default=120, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    _admin=Depends(require_admin),
) -> Dict[str, Any]:
    reconcile_library_and_qdrant()
    db = get_db()
    items = db.list_patterns(side=side, limit=limit, offset=offset)
    return {
        "counts": db.get_counts(),
        "patterns": [_serialize_pattern(item) for item in items],
    }


@router.delete("/patterns/{pattern_id}")
async def delete_reference_pattern(pattern_id: str, _admin=Depends(require_admin)) -> Dict[str, Any]:
    db = get_db()
    vector_store = get_vector_store()

    deleted = db.delete_pattern(pattern_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Reference pattern not found.")

    try:
        vector_store.delete_pattern(pattern_id)
    except Exception:
        pass

    folder = CALL_DIR if deleted["side"] == "CALL" else PUT_DIR
    file_path = folder / deleted["stored_name"]
    if file_path.exists():
        file_path.unlink()

    return {
        "deleted": True,
        "id": pattern_id,
        "counts": db.get_counts(),
    }


@router.patch("/patterns/{pattern_id}/side")
async def move_reference_pattern_side(
    pattern_id: str,
    body: MoveSideRequest,
    _admin=Depends(require_admin),
) -> Dict[str, Any]:
    db = get_db()
    vector_store = get_vector_store()

    existing = db.get_pattern(pattern_id)
    if not existing:
        raise HTTPException(status_code=404, detail="Reference pattern not found.")

    target_side = body.side
    if existing["side"] == target_side:
        return {
            "moved": False,
            "pattern": _serialize_pattern(existing),
            "counts": db.get_counts(),
        }

    old_side = existing["side"]
    old_name = existing["stored_name"]
    new_name = f"{target_side.lower()}_{pattern_id.replace('-', '')[:16]}.jpg"

    old_dir = CALL_DIR if old_side == "CALL" else PUT_DIR
    new_dir = CALL_DIR if target_side == "CALL" else PUT_DIR
    old_path = old_dir / old_name
    new_path = new_dir / new_name

    moved_file = False
    if old_path.exists():
        shutil.move(str(old_path), str(new_path))
        moved_file = True

    try:
        vector_store.update_pattern_side(pattern_id, target_side, new_name)
    except Exception as exc:
        if moved_file and new_path.exists():
            shutil.move(str(new_path), str(old_path))
        raise HTTPException(status_code=500, detail=f"Failed to update Qdrant payload: {exc}")

    try:
        updated = db.update_pattern_side(pattern_id, target_side, new_name)
    except Exception as exc:
        try:
            vector_store.update_pattern_side(pattern_id, old_side, old_name)
        except Exception:
            pass
        if moved_file and new_path.exists():
            shutil.move(str(new_path), str(old_path))
        raise HTTPException(status_code=500, detail=f"Failed to update SQLite record: {exc}")

    return {
        "moved": True,
        "pattern": _serialize_pattern(updated),
        "counts": db.get_counts(),
    }
