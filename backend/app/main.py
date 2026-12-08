from __future__ import annotations

import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.routers.admin_router import router as admin_router
from app.routers.auth_router import router as auth_router
from app.routers.user_router import router as user_router
from app.services import reconcile_library_and_qdrant

app = FastAPI(
    title="Scorpian — Candlestick Pattern AI Platform",
    description="Visual embedding & Gemini multimodal candlestick analyzer for Nifty/BankNifty 5m-15m intraday options.",
    version="1.0.0",
)

_default_origins = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:3000",
    "http://127.0.0.1:3000",
]
_extra_origins = [
    origin.strip().rstrip("/")
    for origin in (os.getenv("CORS_ORIGINS") or os.getenv("FRONTEND_URL") or "").split(",")
    if origin.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=[*_default_origins, *_extra_origins],
    allow_origin_regex=r"https://.*\.onrender\.com",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_router)
app.include_router(admin_router)
app.include_router(user_router)


@app.on_event("startup")
def sync_storage_on_startup():
    reconcile_library_and_qdrant()


@app.get("/api/health")
def health_check():
    return {"status": "ok", "app": "Scorpian"}
