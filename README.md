# SCORPIAN — Candlestick Options AI (Nifty / BankNifty 5m–15m)

AI-powered visual candlestick pattern matcher using **Google Gemini** (`gemini-embedding-2` for multimodal image embeddings + `gemini-4-hydrogen` for visual comparison & structured trade signals).

## Features

- **Admin Studio (`/admin`)**:
  - Protected login (`username`: `scorpian`, `password`: `n737` — configurable in `backend/.env`).
  - Save Google AI Studio `GEMINI_API_KEY` directly in `backend/.env` or via the Admin UI.
  - Upload multiple reference chart photos under **CALL (CE)** and **PUT (PE)** categories.
  - Every photo is validated, normalized, embedded into `1536`-dim vectors via `gemini-embedding-2`, summarized via `gemini-4-hydrogen`, and stored persistently in SQLite (`backend/data/scorpian.db`).
- **User Live Analyzer (`/`)**:
  - Drag & drop, browse, or press `Ctrl+V` to paste any live Nifty/BankNifty 5m–15m chart screenshot.
  - Cosine similarity retrieves top matching CALL & PUT setups from Admin's library, then `gemini-4-hydrogen` visually compares the live candles against those references.
  - Outputs: `CALL` / `PUT` / `WAIT`, Confidence %, Detected Timeframe, Recommended Holding Time, Entry Trigger, Invalidation/SL Zone, Full Reasoning, and side-by-side matched Admin reference photos.

## Quick Start

1. **Add your Google AI Studio API key** in `d:\trad\backend\.env` (`GEMINI_API_KEY=...`) or paste it inside `/admin` after logging in.
2. **Start Backend**:
   ```powershell
   cd d:\trad\backend
   python -m uvicorn app.main:app --reload --port 8000
   ```
3. **Start Frontend**:
   ```powershell
   cd d:\trad\frontend
   npm run dev
   ```
4. Open `http://localhost:5173` (or `/admin` to log in as `scorpian` / `n737`).
