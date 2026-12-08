from __future__ import annotations

import base64
import io
import json
import logging
import threading
from pathlib import Path
from typing import Any, Callable, Dict, List, Tuple, TypeVar

import numpy as np
from google import genai
from google.genai import types
from openai import OpenAI
from PIL import Image

from app.config import (
    CALL_DIR,
    PUT_DIR,
    get_embedding_dim,
    get_embedding_model,
    get_gemini_api_key,
    get_gemini_api_keys,
    get_openai_api_key,
    get_openai_api_keys,
    get_vision_model,
)
from app.vector_store import l2_normalize

logger = logging.getLogger(__name__)

_T = TypeVar("_T")
_pool_lock = threading.Lock()
_key_pool_state: Dict[str, Dict[str, Any]] = {
    "gemini": {"active_idx": 0, "keys_sig": (), "exhausted": set()},
    "openai": {"active_idx": 0, "keys_sig": (), "exhausted": set()},
}

_FAILOVER_STATUS_CODES = {401, 402, 403, 429}
_FAILOVER_MARKERS = (
    "quota",
    "rate limit",
    "ratelimit",
    "rate_limit",
    "resource_exhausted",
    "resource exhausted",
    "insufficient",
    "credit",
    "credits",
    "balance",
    "exhausted",
    "exceeded",
    "billing",
    "limit reached",
    "too many requests",
    "payment required",
    "api key expired",
    "api_key_invalid",
    "invalid api key",
    "invalid_api_key",
    "incorrect api key",
    "unauthorized",
    "permission denied",
    "429",
    "402",
    "401",
    "403",
)


def _mask_key(key: str) -> str:
    if len(key) > 12:
        return f"{key[:6]}...{key[-4:]}"
    return "Configured" if key else ""


def reset_key_pool(provider: str | None = None) -> None:
    """Reset active key pointer & exhausted flags (e.g. when keys are updated)."""
    with _pool_lock:
        targets = (provider,) if provider in _key_pool_state else tuple(_key_pool_state.keys())
        for name in targets:
            _key_pool_state[name]["active_idx"] = 0
            _key_pool_state[name]["exhausted"] = set()
            _key_pool_state[name]["keys_sig"] = ()


def _resolve_provider_keys(provider: str) -> List[str]:
    if provider == "gemini":
        keys = list(get_gemini_api_keys())
        primary = get_gemini_api_key()
    else:
        keys = list(get_openai_api_keys())
        primary = get_openai_api_key()

    if primary and primary not in keys:
        return [primary]
    return keys


def _sync_pool_state(provider: str, keys: List[str]) -> Dict[str, Any]:
    state = _key_pool_state[provider]
    sig = tuple(keys)
    if state["keys_sig"] != sig:
        state["keys_sig"] = sig
        state["active_idx"] = 0
        state["exhausted"] = set()
    return state


def get_key_pool_status() -> Dict[str, Any]:
    """Return non-secret key pool status for Admin diagnostics."""
    result: Dict[str, Any] = {}
    for provider in ("gemini", "openai"):
        keys = _resolve_provider_keys(provider)
        with _pool_lock:
            state = _sync_pool_state(provider, keys)
            total = len(keys)
            active_idx = (state["active_idx"] % total) if total else 0
            exhausted = sorted(i + 1 for i in state["exhausted"] if 0 <= i < total)
        result[provider] = {
            "total_keys": total,
            "active_index": (active_idx + 1) if total else 0,
            "masked_keys": [_mask_key(k) for k in keys],
            "exhausted_indices": exhausted,
        }
    return result


def _is_failover_error(exc: Exception) -> bool:
    code = getattr(exc, "status_code", None) or getattr(exc, "code", None)
    try:
        if code is not None and int(code) in _FAILOVER_STATUS_CODES:
            return True
    except (TypeError, ValueError):
        pass
    msg = str(exc).lower()
    return any(marker in msg for marker in _FAILOVER_MARKERS)


def _run_with_key_failover(provider: str, fn: Callable[[str], _T]) -> _T:
    keys = _resolve_provider_keys(provider)
    if not keys:
        env_hint = "GEMINI_API_KEY" if provider == "gemini" else "OPENAI_API_KEY"
        raise RuntimeError(
            f"{env_hint} is not configured. Add your API key(s) in backend/.env or /admin."
        )

    total = len(keys)
    with _pool_lock:
        state = _sync_pool_state(provider, keys)
        start_idx = state["active_idx"] % total

    attempt_order = [(start_idx + offset) % total for offset in range(total)]
    last_exc: Exception | None = None

    for step, idx in enumerate(attempt_order):
        key = keys[idx]
        try:
            res = fn(key)
            with _pool_lock:
                cur_state = _sync_pool_state(provider, keys)
                cur_state["active_idx"] = idx
                cur_state["exhausted"].discard(idx)
            return res
        except Exception as exc:
            last_exc = exc
            if not _is_failover_error(exc):
                raise

            next_idx = (idx + 1) % total
            with _pool_lock:
                cur_state = _sync_pool_state(provider, keys)
                cur_state["exhausted"].add(idx)
                cur_state["active_idx"] = next_idx

            if step < total - 1:
                logger.warning(
                    "%s key #%d/%d (%s) exhausted/failed (%s). Switching to key #%d.",
                    provider.upper(),
                    idx + 1,
                    total,
                    _mask_key(key),
                    exc,
                    next_idx + 1,
                )

    raise RuntimeError(
        f"All {total} {provider.upper()} API key(s) failed or exhausted quota. Last error: {last_exc}"
    ) from last_exc


def _get_gemini_client(api_key: str | None = None) -> genai.Client:
    chosen_key = (api_key or get_gemini_api_key()).strip()
    if not chosen_key:
        raise RuntimeError(
            "GEMINI_API_KEY is not configured. Add your Google AI Studio API key in backend/.env or /admin."
        )
    return genai.Client(
        api_key=chosen_key,
        http_options=types.HttpOptions(timeout=30000),
    )


def _get_openai_client(api_key: str | None = None) -> tuple[OpenAI, str]:
    chosen_key = (api_key or get_openai_api_key()).strip()
    if not chosen_key:
        raise RuntimeError(
            "OPENAI_API_KEY is not configured. Add your OpenAI or OpenRouter API key for gpt-4.1 in backend/.env or /admin."
        )
    model_name = get_vision_model()
    if chosen_key.startswith("sk-or-"):
        if "/" not in model_name:
            model_name = f"openai/{model_name}"
        client = OpenAI(
            api_key=chosen_key,
            base_url="https://openrouter.ai/api/v1",
            default_headers={
                "HTTP-Referer": "http://localhost:5173",
                "X-Title": "Scorpian Candlestick AI",
            },
            timeout=45.0,
        )
        return client, model_name
    return OpenAI(api_key=chosen_key, timeout=45.0), model_name


def validate_and_normalize_image(raw_bytes: bytes, max_side: int = 1600) -> Tuple[bytes, str, int, int]:
    """Validate uploaded image bytes, resize if oversized, and return normalized JPEG bytes."""
    try:
        img = Image.open(io.BytesIO(raw_bytes))
        img.load()
    except Exception as exc:
        raise ValueError(f"Invalid or corrupted image file: {exc}") from exc

    if img.mode != "RGB":
        img = img.convert("RGB")

    width, height = img.size
    if max(width, height) > max_side:
        img.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
        width, height = img.size

    out = io.BytesIO()
    img.save(out, format="JPEG", quality=92)
    return out.getvalue(), "image/jpeg", width, height


def embed_image_bytes(image_bytes: bytes, mime_type: str = "image/jpeg") -> np.ndarray:
    """Generate a normalized multimodal embedding vector for a chart image using gemini-embedding-2."""
    model = get_embedding_model()
    output_dim = get_embedding_dim()

    def _call(api_key: str) -> np.ndarray:
        client = _get_gemini_client(api_key)
        result = client.models.embed_content(
            model=model,
            contents=[
                types.Part.from_bytes(
                    data=image_bytes,
                    mime_type=mime_type,
                )
            ],
            config=types.EmbedContentConfig(output_dimensionality=output_dim),
        )
        if not result.embeddings or not result.embeddings[0].values:
            raise RuntimeError("Embedding API returned an empty vector.")
        vec = np.asarray(result.embeddings[0].values, dtype=np.float32)
        return l2_normalize(vec)

    return _run_with_key_failover("gemini", _call)


def describe_reference_chart(image_bytes: bytes, mime_type: str, side: str) -> str:
    """Optional technical candlestick summary using OpenAI Vision (skipped by default during fast batch upload)."""
    try:
        b64 = base64.b64encode(image_bytes).decode("utf-8")

        def _call(api_key: str) -> str:
            client, model_name = _get_openai_client(api_key)
            resp = client.chat.completions.create(
                model=model_name,
                max_tokens=160,
                temperature=0.2,
                messages=[
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "text",
                                "text": (
                                    f"This chart is an Admin-labeled {side} setup for Indian Stock/Index Options "
                                    f"(Nifty/BankNifty 5m-15m intraday). In 1-2 short sentences, describe the exact "
                                    f"candlestick formation, wick behavior, breakout/rejection level, and trend structure."
                                ),
                            },
                            {
                                "type": "image_url",
                                "image_url": {"url": f"data:{mime_type};base64,{b64}", "detail": "low"},
                            },
                        ],
                    }
                ],
            )
            text = (resp.choices[0].message.content or "").strip()
            return text or f"Admin {side} candlestick setup"

        return _run_with_key_failover("openai", _call)
    except Exception as exc:
        logger.warning("Pattern auto-description skipped (%s): %s", side, exc)
        return f"Admin {side} candlestick setup"


def pattern_file_exists(side: str, stored_name: str) -> bool:
    if not stored_name:
        return False
    folder = CALL_DIR if side == "CALL" else PUT_DIR
    path: Path = folder / stored_name
    return path.exists() and path.is_file()


def _load_reference_image_b64(side: str, stored_name: str) -> Tuple[str, str] | None:
    folder = CALL_DIR if side == "CALL" else PUT_DIR
    path: Path = folder / stored_name
    if not path.exists():
        return None
    raw = path.read_bytes()
    return base64.b64encode(raw).decode("utf-8"), "image/jpeg"


OPENAI_ANALYSIS_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "action": {
            "type": "string",
            "enum": ["CALL", "PUT", "WAIT"],
            "description": "Final trade instruction: CALL (bullish CE), PUT (bearish PE), or WAIT (no clear setup).",
        },
        "confidence": {
            "type": "integer",
            "description": "Confidence percentage 0-100 based on candlestick alignment with Admin reference patterns.",
        },
        "detected_timeframe": {
            "type": "string",
            "description": "Candle timeframe visible on the user chart (e.g. '5m', '15m', '3m', or 'Not visible').",
        },
        "recommended_duration": {
            "type": "string",
            "description": "Recommended intraday option holding duration/candles for Nifty/BankNifty (e.g. '10-20 mins (next 2-4 candles on 5m)', '15-30 mins (next 1-2 candles on 15m)', or 'Wait for confirmation candle').",
        },
        "pattern_detected": {
            "type": "string",
            "description": "Name and structure of the key candlestick formation observed on the user chart.",
        },
        "market_bias": {
            "type": "string",
            "enum": ["Bullish", "Bearish", "Sideways / Indecisive"],
        },
        "entry_trigger": {
            "type": "string",
            "description": "Exact candle price condition to enter (e.g. above signal candle high / below support breakdown).",
        },
        "invalidation_note": {
            "type": "string",
            "description": "Clear risk invalidation / stop-loss level based on candle structure.",
        },
        "reasoning": {
            "type": "string",
            "description": "Detailed candlestick analysis covering recent candles, wicks, momentum, trend, and how it matches Admin CALL vs PUT examples.",
        },
        "matched_side_explanation": {
            "type": "string",
            "description": "Direct visual comparison explaining why the chart aligns closer to Admin CALL setups, Admin PUT setups, or neither.",
        },
    },
    "required": [
        "action",
        "confidence",
        "detected_timeframe",
        "recommended_duration",
        "pattern_detected",
        "market_bias",
        "entry_trigger",
        "invalidation_note",
        "reasoning",
        "matched_side_explanation",
    ],
}


def _build_analysis_content(
    user_b64: str,
    mime_type: str,
    top_call_refs: List[Dict[str, Any]],
    top_put_refs: List[Dict[str, Any]],
    *,
    compact: bool = False,
) -> List[Dict[str, Any]]:
    user_detail = "low" if compact else "high"
    max_refs_per_side = 1 if compact else 2

    content_parts: List[Dict[str, Any]] = [
        {
            "type": "text",
            "text": (
                "You are SCORPIAN, an expert Indian Stock & Index Options (Nifty 50 / BankNifty 5m-15m intraday) "
                "candlestick pattern analyzer.\n\n"
                "TASK:\n"
                "1. Inspect the USER LIVE CHART carefully (last 5-15 candles, candle bodies, upper/lower wicks, "
                "breakout/breakdown, support/resistance, moving averages/indicators if drawn, and chart timeframe).\n"
                "2. Compare it directly against the ADMIN REFERENCE CHARTS provided below for CALL setups and PUT setups.\n"
                "3. Decide whether the live chart matches an Admin CALL setup, an Admin PUT setup, or is unclear (WAIT).\n"
                "4. Recommend exact intraday holding time/duration tailored to Nifty/BankNifty 5m-15m options "
                "(e.g., '10-15 mins (2-3 candles on 5m)' or '15-30 mins (1-2 candles on 15m)').\n"
                "5. Be strict and honest: if the chart is choppy/sideways or neither CALL nor PUT setups match cleanly, "
                "return action='WAIT' with confidence below 60.\n\n"
                "--- USER LIVE CANDLESTICK CHART (ANALYZE THIS) ---"
            ),
        },
        {
            "type": "image_url",
            "image_url": {
                "url": f"data:{mime_type};base64,{user_b64}",
                "detail": user_detail,
            },
        },
    ]

    for side_label, refs in (("CALL", top_call_refs), ("PUT", top_put_refs)):
        if not refs:
            continue
        content_parts.append(
            {
                "type": "text",
                "text": f"\n--- ADMIN REFERENCE SETUPS FOR '{side_label}' (Closest Qdrant Vector Matches) ---",
            }
        )
        for idx, ref in enumerate(refs[:max_refs_per_side], start=1):
            loaded = _load_reference_image_b64(side_label, ref["stored_name"])
            if loaded:
                b64, ref_mime = loaded
                content_parts.append(
                    {
                        "type": "text",
                        "text": (
                            f"{side_label} Ref #{idx} (Vector Similarity: {ref.get('similarity_pct', 0)}% | "
                            f"Notes: {ref.get('pattern_summary', '')})"
                        ),
                    }
                )
                content_parts.append(
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:{ref_mime};base64,{b64}", "detail": "low"},
                    }
                )

    return content_parts


def _is_budget_size_error(exc: Exception) -> bool:
    msg = str(exc).lower()
    return any(
        marker in msg
        for marker in ("weight_exceeds_budget", "lower max_tokens", "more credits", "can only afford")
    )


def analyze_user_chart(
    image_bytes: bytes,
    mime_type: str,
    top_call_refs: List[Dict[str, Any]],
    top_put_refs: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """
    Perform multimodal visual comparison between the User's uploaded live candle chart
    and the closest Admin CALL & PUT reference charts using OpenAI gpt-4.1 (or OpenRouter).
    """
    user_b64 = base64.b64encode(image_bytes).decode("utf-8")
    standard_parts = _build_analysis_content(
        user_b64, mime_type, top_call_refs, top_put_refs, compact=False
    )
    compact_parts = _build_analysis_content(
        user_b64, mime_type, top_call_refs, top_put_refs, compact=True
    )

    def _run_completion(client: OpenAI, model_name: str, parts: List[Dict[str, Any]], max_tokens: int) -> Dict[str, Any]:
        completion = client.chat.completions.create(
            model=model_name,
            temperature=0.1,
            max_tokens=max_tokens,
            messages=[{"role": "user", "content": parts}],
            response_format={
                "type": "json_schema",
                "json_schema": {
                    "name": "scorpian_candlestick_analysis",
                    "strict": True,
                    "schema": OPENAI_ANALYSIS_SCHEMA,
                },
            },
        )

        raw_text = (completion.choices[0].message.content or "").strip()
        if not raw_text:
            raise RuntimeError("OpenAI gpt-4.1 returned an empty response.")

        try:
            parsed = json.loads(raw_text)
        except json.JSONDecodeError as exc:
            raise RuntimeError(f"Failed to parse OpenAI structured output: {exc}") from exc

        parsed["confidence"] = max(0, min(100, int(parsed.get("confidence", 0))))
        return parsed

    def _call(api_key: str) -> Dict[str, Any]:
        client, model_name = _get_openai_client(api_key)
        try:
            return _run_completion(client, model_name, standard_parts, max_tokens=520)
        except Exception as exc:
            if _is_budget_size_error(exc):
                logger.warning("OpenRouter budget tight (%s); retrying compact low-token mode.", exc)
                return _run_completion(client, model_name, compact_parts, max_tokens=320)
            raise

    return _run_with_key_failover("openai", _call)
