from __future__ import annotations

import io
import uuid
import numpy as np
import pytest
from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials
from PIL import Image

from app.ai_engine import (
    _get_openai_client,
    _run_with_key_failover,
    get_key_pool_status,
    reset_key_pool,
)
from app.auth import create_admin_token, require_admin, verify_admin_login
from app.config import get_gemini_api_keys, get_openai_api_keys, parse_api_key_list
from app.db import ScorpianDatabase
from app.main import app
from app.routers.admin_router import (
    MoveSideRequest,
    delete_reference_pattern,
    get_admin_status,
    move_reference_pattern_side,
    upload_reference_images,
)
from app.routers.auth_router import LoginRequest, admin_login
from app.routers.user_router import (
    analyze_chart,
    clear_all_analysis_history,
    delete_analysis_history_item,
    get_analysis_history,
    get_library_stats,
)
from app.vector_store import QdrantNotConfiguredError, ScorpianVectorStore


def _make_dummy_png_bytes(color=(16, 185, 129)) -> bytes:
    img = Image.new("RGB", (320, 180), color=color)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_fastapi_routes_registered():
    paths = {route.path for route in app.routes}
    assert "/api/health" in paths
    assert "/api/auth/login" in paths
    assert "/api/admin/upload" in paths
    assert "/api/admin/patterns" in paths
    assert "/api/user/analyze" in paths
    assert "/api/user/library-stats" in paths


def test_admin_credentials_and_jwt_guard():
    assert verify_admin_login("scorpian", "n737") is True
    assert verify_admin_login("scorpian", "wrong") is False
    assert verify_admin_login("other", "n737") is False

    with pytest.raises(HTTPException) as exc_info:
        require_admin(None)
    assert exc_info.value.status_code == 401

    token = create_admin_token("scorpian")
    user = require_admin(HTTPAuthorizationCredentials(scheme="Bearer", credentials=token))
    assert user == {"username": "scorpian", "role": "admin"}


def test_qdrant_vector_store_cosine_similarity_ranking():
    store = ScorpianVectorStore(in_memory=True, vector_size=4)

    call_id = str(uuid.uuid4())
    put_id = str(uuid.uuid4())

    store.upsert_pattern(
        call_id,
        np.array([1.0, 0.0, 0.0, 0.0], dtype=np.float32),
        {"side": "CALL", "filename": "call1.png", "stored_name": "call1.jpg", "pattern_summary": "Bullish engulfing"},
    )
    store.upsert_pattern(
        put_id,
        np.array([0.0, 1.0, 0.0, 0.0], dtype=np.float32),
        {"side": "PUT", "filename": "put1.png", "stored_name": "put1.jpg", "pattern_summary": "Bearish pinbar"},
    )

    query_vec = np.array([0.95, 0.05, 0.0, 0.0], dtype=np.float32)
    matches = store.search_similar_patterns(query_vec, top_k_per_side=3)

    assert len(matches["CALL"]) == 1
    assert len(matches["PUT"]) == 1
    assert matches["CALL"][0]["id"] == call_id
    assert matches["CALL"][0]["similarity"] > matches["PUT"][0]["similarity"]
    assert store.get_status()["points_count"] == 2


def test_qdrant_cloud_required_raises_when_missing_credentials():
    with pytest.raises(QdrantNotConfiguredError):
        ScorpianVectorStore(url="", api_key="", require_cloud=True)


def test_openrouter_key_auto_routes_to_openrouter(monkeypatch):
    monkeypatch.setattr("app.ai_engine.get_openai_api_key", lambda: "sk-or-v1-dummytestkey123456789")
    monkeypatch.setattr("app.ai_engine.get_vision_model", lambda: "gpt-4.1")
    client, model_name = _get_openai_client()
    assert "openrouter.ai" in str(client.base_url)
    assert model_name == "openai/gpt-4.1"


def test_multi_photo_upload_qdrant_and_analyze_mocked(monkeypatch, tmp_path):
    test_db = ScorpianDatabase(db_path=tmp_path / "pipeline.db")
    test_store = ScorpianVectorStore(in_memory=True, vector_size=3)

    call_dir = tmp_path / "call"
    put_dir = tmp_path / "put"
    queries_dir = tmp_path / "queries"
    for d in (call_dir, put_dir, queries_dir):
        d.mkdir(parents=True, exist_ok=True)

    monkeypatch.setattr("app.routers.admin_router.get_db", lambda: test_db)
    monkeypatch.setattr("app.routers.user_router.get_db", lambda: test_db)
    monkeypatch.setattr("app.routers.admin_router.get_vector_store", lambda: test_store)
    monkeypatch.setattr("app.routers.user_router.get_vector_store", lambda: test_store)
    monkeypatch.setattr("app.routers.admin_router.CALL_DIR", call_dir)
    monkeypatch.setattr("app.routers.admin_router.PUT_DIR", put_dir)
    monkeypatch.setattr("app.routers.user_router.QUERIES_DIR", queries_dir)
    monkeypatch.setattr("app.ai_engine.CALL_DIR", call_dir)
    monkeypatch.setattr("app.ai_engine.PUT_DIR", put_dir)
    monkeypatch.setattr("app.routers.admin_router.get_gemini_api_key", lambda: "AIzaDummyTestKey123456789")
    monkeypatch.setattr("app.routers.user_router.get_gemini_api_key", lambda: "AIzaDummyTestKey123456789")
    monkeypatch.setattr("app.routers.admin_router.get_openai_api_key", lambda: "sk-proj-DummyOpenAiKey123456789")
    monkeypatch.setattr("app.routers.user_router.get_openai_api_key", lambda: "sk-proj-DummyOpenAiKey123456789")

    call_vec = np.array([1.0, 0.0, 0.0], dtype=np.float32)
    put_vec = np.array([0.0, 1.0, 0.0], dtype=np.float32)
    step = {"n": 0}

    def fake_embed(image_bytes, mime_type="image/jpeg"):
        step["n"] += 1
        # First 2 uploads are CALL batch, 3rd upload is PUT, 4th is User query (matches CALL)
        return put_vec if step["n"] == 3 else call_vec

    monkeypatch.setattr("app.routers.admin_router.embed_image_bytes", fake_embed)
    monkeypatch.setattr("app.routers.user_router.embed_image_bytes", fake_embed)
    monkeypatch.setattr(
        "app.routers.admin_router.describe_reference_chart",
        lambda b, m, side: f"Mock {side} candle pattern",
    )
    monkeypatch.setattr(
        "app.routers.user_router.analyze_user_chart",
        lambda b, m, top_c, top_p: {
            "action": "CALL",
            "confidence": 91,
            "detected_timeframe": "5m",
            "recommended_duration": "10-15 mins (next 2-3 candles on 5m)",
            "pattern_detected": "Bullish Engulfing Breakout",
            "market_bias": "Bullish",
            "entry_trigger": "Above signal candle high",
            "invalidation_note": "Below signal candle low",
            "reasoning": "Strong green breakout candle matching Admin CALL setup.",
            "matched_side_explanation": "Closely aligns with CALL Ref #1.",
        },
    )

    png_bytes = _make_dummy_png_bytes()

    class _FakeUpload:
        def __init__(self, filename: str, data: bytes):
            self.filename = filename
            self._data = data

        async def read(self) -> bytes:
            return self._data

    async def _run():
        login_res = await admin_login(LoginRequest(username="scorpian", password="n737"))
        admin_user = require_admin(
            HTTPAuthorizationCredentials(scheme="Bearer", credentials=login_res["access_token"])
        )

        st = await get_admin_status(_admin=admin_user)
        assert st["vector_db"]["engine"] == "Qdrant"
        assert st["vision_model"] == "gpt-4.1"
        assert st["openai_key_configured"] is True
        assert st["counts"]["TOTAL"] == 0

        # Upload 2 CALL photos in one batch
        up_call = await upload_reference_images(
            side="CALL",
            files=[
                _FakeUpload("call_1.png", png_bytes),
                _FakeUpload("call_2.png", png_bytes),
            ],
            _admin=admin_user,
        )
        assert up_call["uploaded_count"] == 2

        # Upload 1 PUT photo
        up_put = await upload_reference_images(
            side="PUT",
            files=[_FakeUpload("put_1.png", png_bytes)],
            _admin=admin_user,
        )
        assert up_put["uploaded_count"] == 1

        lib_stats = await get_library_stats()
        assert lib_stats["counts"]["CALL"] == 2
        assert lib_stats["counts"]["PUT"] == 1
        assert lib_stats["vector_db"]["points_count"] == 3

        res = await analyze_chart(
            file=_FakeUpload("live_nifty_5m.png", png_bytes)
        )
        assert res["action"] == "CALL"
        assert res["confidence"] == 91
        assert len(res["matched_refs"]["CALL"]) == 2
        assert len(res["matched_refs"]["PUT"]) == 1

        # Verify 1-click move between CALL <-> PUT updates SQLite, Qdrant payload, and disk folder
        move_id = up_call["uploaded"][1]["id"]
        move_res = await move_reference_pattern_side(
            move_id,
            MoveSideRequest(side="PUT"),
            _admin=admin_user,
        )
        assert move_res["moved"] is True
        assert move_res["pattern"]["side"] == "PUT"
        assert move_res["counts"]["CALL"] == 1
        assert move_res["counts"]["PUT"] == 2
        assert (put_dir / move_res["pattern"]["stored_name"]).exists()
        assert len(test_store.search_similar_patterns(call_vec, top_k_per_side=3)["PUT"]) == 2
        # Move it back to CALL so existing downstream count assertions hold
        move_back = await move_reference_pattern_side(
            move_id,
            MoveSideRequest(side="CALL"),
            _admin=admin_user,
        )
        assert move_back["moved"] is True
        assert move_back["counts"]["CALL"] == 2
        assert move_back["counts"]["PUT"] == 1
        assert (call_dir / move_back["pattern"]["stored_name"]).exists()

        # Verify delete removes from both SQLite and Qdrant
        deleted_id = up_call["uploaded"][0]["id"]
        del_res = await delete_reference_pattern(deleted_id, _admin=admin_user)
        assert del_res["deleted"] is True
        assert test_store.get_status()["points_count"] == 2

        # Verify orphan vector in Qdrant (whose image file was deleted) is filtered out & auto-pruned
        orphan_id = str(uuid.uuid4())
        test_store.upsert_pattern(
            orphan_id,
            call_vec,
            {"side": "CALL", "filename": "orphan.png", "stored_name": "missing.jpg", "pattern_summary": "Orphan"},
        )
        assert test_store.get_status()["points_count"] == 3
        res2 = await analyze_chart(file=_FakeUpload("live_nifty_5m_2.png", png_bytes))
        returned_ids = {r["id"] for r in res2["matched_refs"]["CALL"] + res2["matched_refs"]["PUT"]}
        assert orphan_id not in returned_ids
        assert test_store.get_status()["points_count"] == 2
        await delete_analysis_history_item(res2["id"])

        # Verify user can delete recent analysis history item and clear all
        hist_before = await get_analysis_history()
        assert len(hist_before["history"]) == 1
        del_hist = await delete_analysis_history_item(res["id"])
        assert del_hist["deleted"] is True
        hist_after = await get_analysis_history()
        assert len(hist_after["history"]) == 0

        clear_res = await clear_all_analysis_history()
        assert clear_res["cleared"] is True

    def _run_coro(coro):
        try:
            while True:
                coro.send(None)
        except StopIteration as stop:
            return stop.value

    _run_coro(_run())


def test_multi_key_parsing_comma_and_numbered_env_vars(monkeypatch, tmp_path):
    empty_env = tmp_path / ".env"
    empty_env.write_text("", encoding="utf-8")
    monkeypatch.setattr("app.config.ENV_PATH", empty_env)

    # Clear existing keys in env cleanly for isolated test
    for k in list(__import__("os").environ.keys()):
        if k.startswith(("GEMINI_API_KEY", "OPENAI_API_KEY", "OPENROUTER_API_KEY")):
            monkeypatch.delenv(k, raising=False)

    monkeypatch.setenv("GEMINI_API_KEY", "gem-key-1-aaaaaaaaaaaa, gem-key-2-bbbbbbbbbbbb")
    monkeypatch.setenv("GEMINI_API_KEY_3", "gem-key-3-cccccccccccc")
    monkeypatch.setenv("GEMINI_API_KEY_4", "gem-key-2-bbbbbbbbbbbb")  # duplicate skipped
    monkeypatch.setenv("GEMINI_API_KEY_5", "gem-key-5-eeeeeeeeeeee")

    assert get_gemini_api_keys() == [
        "gem-key-1-aaaaaaaaaaaa",
        "gem-key-2-bbbbbbbbbbbb",
        "gem-key-3-cccccccccccc",
        "gem-key-5-eeeeeeeeeeee",
    ]

    monkeypatch.setenv("OPENAI_API_KEY", "sk-or-v1-key1-aaaaaaaa\nsk-or-v1-key2-bbbbbbbb")
    monkeypatch.setenv("OPENROUTER_API_KEY_1", "sk-or-v1-key3-cccccccc")
    assert get_openai_api_keys() == [
        "sk-or-v1-key1-aaaaaaaa",
        "sk-or-v1-key2-bbbbbbbb",
        "sk-or-v1-key3-cccccccc",
    ]
    assert parse_api_key_list("k1, k2;k3\nk4") == ["k1", "k2", "k3", "k4"]


def test_key_failover_advances_from_exhausted_key_to_next(monkeypatch):
    keys = [
        "sk-or-v1-111111111111111",
        "sk-or-v1-222222222222222",
        "sk-or-v1-333333333333333",
    ]
    reset_key_pool("openai")
    monkeypatch.setattr("app.ai_engine.get_openai_api_keys", lambda: keys)
    monkeypatch.setattr("app.ai_engine.get_openai_api_key", lambda: keys[0])

    calls = []

    def _call_one(api_key: str) -> str:
        calls.append(api_key)
        if api_key == keys[0]:
            raise RuntimeError("Error code: 429 - quota exceeded")
        return f"ok:{api_key}"

    # Key 1 fails -> seamlessly retries Key 2 and succeeds; active index advances to 2
    assert _run_with_key_failover("openai", _call_one) == f"ok:{keys[1]}"
    assert calls == [keys[0], keys[1]]
    assert get_key_pool_status()["openai"]["active_index"] == 2

    # Next request skips exhausted Key 1 and goes straight to Key 2 -> Key 2 fails (402 credits) -> switches to Key 3
    calls.clear()

    def _call_two(api_key: str) -> str:
        calls.append(api_key)
        if api_key == keys[1]:
            raise RuntimeError("402 Payment Required: insufficient credits")
        return f"ok:{api_key}"

    assert _run_with_key_failover("openai", _call_two) == f"ok:{keys[2]}"
    assert calls == [keys[1], keys[2]]
    assert get_key_pool_status()["openai"]["active_index"] == 3

    # If all 3 keys fail, raise clear aggregated RuntimeError
    def _call_all_fail(api_key: str) -> str:
        raise RuntimeError(f"429 rate limit on {api_key}")

    with pytest.raises(RuntimeError, match="All 3 OPENAI API key\\(s\\) failed"):
        _run_with_key_failover("openai", _call_all_fail)
    reset_key_pool("openai")
