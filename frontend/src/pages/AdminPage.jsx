import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  ArrowRightLeft,
  CheckCircle2,
  Database,
  KeyRound,
  Loader2,
  Lock,
  LogOut,
  Trash2,
  TrendingDown,
  TrendingUp,
  Upload,
  AlertTriangle,
} from "lucide-react";
import {
  apiUrl,
  deleteReferencePattern,
  fetchAdminPatterns,
  fetchAdminStatus,
  getStoredToken,
  loginAdmin,
  moveReferencePatternSide,
  saveGeminiApiKey,
  saveOpenAiApiKey,
  saveQdrantConfig,
  setStoredToken,
  uploadReferenceBatch,
} from "../api";

function SideUploadPanel({ side, patterns, onUploaded, onDelete, onMoveSide, disabled }) {
  const isCall = side === "CALL";
  const targetSide = isCall ? "PUT" : "CALL";
  const inputRef = useRef(null);
  const [dragging, setDragging] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [uploadProgress, setUploadProgress] = useState({ done: 0, total: 0 });
  const [uploadNotice, setUploadNotice] = useState(null);

  const handleFiles = async (fileList) => {
    const files = Array.from(fileList || []).filter((f) => f.type.startsWith("image/"));
    if (!files.length) return;
    setUploading(true);
    setUploadProgress({ done: 0, total: files.length });
    setUploadNotice(null);

    try {
      let totalOk = 0;
      let totalFail = 0;
      const failErrors = [];
      const chunkSize = 5;
      for (let i = 0; i < files.length; i += chunkSize) {
        const chunk = files.slice(i, i + chunkSize);
        const res = await uploadReferenceBatch(side, chunk);
        totalOk += res.uploaded_count || 0;
        totalFail += res.failed_count || 0;
        for (const f of res.failed || []) {
          failErrors.push(`${f.filename}: ${f.error}`);
        }
        setUploadProgress({ done: Math.min(files.length, i + chunk.length), total: files.length });
      }
      setUploadNotice({
        type: totalFail > 0 ? "warn" : "ok",
        text: `Embedded & indexed ${totalOk} ${side} chart(s) in Qdrant${
          totalFail ? ` (${totalFail} failed — ${failErrors[0] || "unknown error"})` : ""
        }.`,
      });
      await onUploaded();
    } catch (err) {
      setUploadNotice({
        type: "error",
        text: err?.message || `Failed uploading ${side} photos.`,
      });
    } finally {
      setUploading(false);
      setUploadProgress({ done: 0, total: 0 });
      if (inputRef.current) inputRef.current.value = "";
    }
  };

  return (
    <div className="card" style={{ borderColor: isCall ? "rgba(16,185,129,0.35)" : "rgba(239,68,68,0.35)" }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "1rem" }}>
        <div style={{ display: "flex", alignItems: "center", gap: "0.55rem" }}>
          {isCall ? <TrendingUp size={22} color="#10b981" /> : <TrendingDown size={22} color="#ef4444" />}
          <div>
            <h2 style={{ margin: 0, fontSize: "1.15rem" }}>
              {isCall ? "CALL (CE) Reference Charts" : "PUT (PE) Reference Charts"}
            </h2>
            <span style={{ fontSize: "0.78rem", color: "var(--text-sub)" }}>
              {isCall
                ? "Upload charts showing bullish setups where CALL should be taken"
                : "Upload charts showing bearish setups where PUT should be taken"}
            </span>
          </div>
        </div>
        <span className={`pill ${isCall ? "pill-call" : "pill-put"}`}>{patterns.length} Photos</span>
      </div>

      <div
        className={`dropzone ${isCall ? "dropzone-call" : "dropzone-put"} ${dragging ? "dragging" : ""}`}
        onClick={() => !disabled && !uploading && inputRef.current?.click()}
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDragging(false);
          if (!disabled && !uploading) handleFiles(e.dataTransfer.files);
        }}
      >
        <input
          ref={inputRef}
          type="file"
          accept="image/*"
          multiple
          hidden
          onChange={(e) => handleFiles(e.target.files)}
        />
        {uploading ? (
          <div style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: "0.5rem" }}>
            <Loader2 size={28} className="spin" color={isCall ? "#10b981" : "#ef4444"} />
            <div style={{ fontWeight: 600 }}>
              Embedding {uploadProgress.done}/{uploadProgress.total} via Gemini Embedding 2 → Qdrant...
            </div>
          </div>
        ) : (
          <div style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: "0.45rem" }}>
            <Upload size={26} color={isCall ? "#10b981" : "#ef4444"} />
            <div style={{ fontWeight: 600 }}>
              Drop multiple {side} chart photos here or click to select
            </div>
            <div style={{ fontSize: "0.78rem", color: "var(--text-muted)" }}>
              Supports PNG, JPG, WebP — multiple files supported
            </div>
          </div>
        )}
      </div>

      {uploadNotice && (
        <div
          style={{
            marginTop: "0.85rem",
            padding: "0.6rem 0.85rem",
            borderRadius: "10px",
            fontSize: "0.84rem",
            background:
              uploadNotice.type === "error"
                ? "rgba(239,68,68,0.12)"
                : uploadNotice.type === "warn"
                ? "rgba(245,158,11,0.12)"
                : "rgba(16,185,129,0.12)",
            color:
              uploadNotice.type === "error"
                ? "#fca5a5"
                : uploadNotice.type === "warn"
                ? "#fcd34d"
                : "#6ee7b7",
          }}
        >
          {uploadNotice.text}
        </div>
      )}

      <div className="gallery-grid" style={{ marginTop: "1.15rem", maxHeight: "460px", overflowY: "auto" }}>
        {patterns.map((p) => (
          <div key={p.id} className="pattern-thumb-card">
            <img src={apiUrl(p.image_url)} alt={p.filename} loading="lazy" />
            <div className="pattern-thumb-body">
              <div style={{ fontSize: "0.75rem", fontWeight: 600, wordBreak: "break-word" }}>{p.filename}</div>
              <div style={{ fontSize: "0.72rem", color: "var(--text-sub)", lineHeight: 1.35, flex: 1 }}>
                {p.pattern_summary}
              </div>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "0.35rem", marginTop: "0.25rem" }}>
                <span style={{ fontSize: "0.66rem", color: "var(--text-muted)", fontFamily: "var(--font-mono)" }}>
                  {p.width}×{p.height}
                </span>
                <div style={{ display: "flex", alignItems: "center", gap: "0.35rem" }}>
                  <button
                    type="button"
                    className="btn"
                    style={{
                      padding: "0.28rem 0.5rem",
                      fontSize: "0.7rem",
                      borderRadius: "8px",
                      color: isCall ? "#f87171" : "#34d399",
                      borderColor: isCall ? "rgba(239,68,68,0.35)" : "rgba(16,185,129,0.38)",
                    }}
                    onClick={() => onMoveSide(p.id, targetSide)}
                    title={`Move this setup to ${targetSide}`}
                  >
                    <ArrowRightLeft size={11} />
                    {targetSide}
                  </button>
                  <button
                    type="button"
                    className="btn btn-danger"
                    onClick={() => onDelete(p.id)}
                    title="Delete reference image"
                  >
                    <Trash2 size={12} />
                  </button>
                </div>
              </div>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

export default function AdminPage() {
  const [token, setToken] = useState(getStoredToken());
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [loginError, setLoginError] = useState("");
  const [loggingIn, setLoggingIn] = useState(false);

  const [status, setStatus] = useState(null);
  const [callPatterns, setCallPatterns] = useState([]);
  const [putPatterns, setPutPatterns] = useState([]);
  const [apiKeyInput, setApiKeyInput] = useState("");
  const [keyStatusMsg, setKeyStatusMsg] = useState("");
  const [openAiKeyInput, setOpenAiKeyInput] = useState("");
  const [openAiKeyMsg, setOpenAiKeyMsg] = useState("");
  const [qdrantUrlInput, setQdrantUrlInput] = useState("");
  const [qdrantKeyInput, setQdrantKeyInput] = useState("");
  const [qdrantCollectionInput, setQdrantCollectionInput] = useState("");
  const [qdrantMsg, setQdrantMsg] = useState("");
  const [savingQdrant, setSavingQdrant] = useState(false);

  const loadAdminData = useCallback(async () => {
    try {
      const [st, pats] = await Promise.all([fetchAdminStatus(), fetchAdminPatterns()]);
      setStatus(st);
      const list = pats.patterns || [];
      setCallPatterns(list.filter((p) => p.side === "CALL"));
      setPutPatterns(list.filter((p) => p.side === "PUT"));
    } catch (err) {
      if (err.status === 401 || err.status === 403) {
        setStoredToken("");
        setToken("");
      }
    }
  }, []);

  useEffect(() => {
    if (token) {
      loadAdminData();
    }
  }, [token, loadAdminData]);

  const handleLogin = async (e) => {
    e.preventDefault();
    setLoginError("");
    setLoggingIn(true);
    try {
      const res = await loginAdmin(username, password);
      setToken(res.access_token);
    } catch (err) {
      setLoginError(err?.message || "Invalid credentials.");
    } finally {
      setLoggingIn(false);
    }
  };

  const handleLogout = () => {
    setStoredToken("");
    setToken("");
    setStatus(null);
  };

  const handleSaveKey = async (e) => {
    e.preventDefault();
    setKeyStatusMsg("");
    try {
      const res = await saveGeminiApiKey(apiKeyInput);
      setApiKeyInput("");
      setKeyStatusMsg(
        `Saved ${res.keys_count || 1} Gemini key(s) (Primary: ${res.api_key_masked}) to backend/.env with auto-failover`
      );
      await loadAdminData();
    } catch (err) {
      setKeyStatusMsg(err?.message || "Failed to save API key.");
    }
  };

  const handleSaveOpenAiKey = async (e) => {
    e.preventDefault();
    setOpenAiKeyMsg("");
    try {
      const res = await saveOpenAiApiKey(openAiKeyInput);
      setOpenAiKeyInput("");
      setOpenAiKeyMsg(
        `Saved ${res.keys_count || 1} OpenRouter/OpenAI key(s) (Primary: ${res.openai_key_masked}) to backend/.env with auto-failover`
      );
      await loadAdminData();
    } catch (err) {
      setOpenAiKeyMsg(err?.message || "Failed to save OpenAI API key.");
    }
  };

  const handleSaveQdrant = async (e) => {
    e.preventDefault();
    setQdrantMsg("");
    setSavingQdrant(true);
    try {
      const targetCollection = qdrantCollectionInput.trim() || status?.vector_db?.collection || "scorpian_patterns";
      const res = await saveQdrantConfig(qdrantUrlInput, qdrantKeyInput, targetCollection);
      setQdrantUrlInput("");
      setQdrantKeyInput("");
      setQdrantCollectionInput("");
      setQdrantMsg(
        `Connected to Qdrant Cloud (${res.vector_db.collection} · ${res.vector_db.points_count} vectors)!`
      );
      await loadAdminData();
    } catch (err) {
      setQdrantMsg(err?.message || "Failed connecting to Qdrant Cloud.");
    } finally {
      setSavingQdrant(false);
    }
  };

  const handleDelete = async (id) => {
    await deleteReferencePattern(id);
    await loadAdminData();
  };

  const handleMoveSide = async (id, nextSide) => {
    await moveReferencePatternSide(id, nextSide);
    await loadAdminData();
  };

  if (!token) {
    return (
      <div style={{ maxWidth: "420px", margin: "4rem auto" }}>
        <div className="card">
          <div style={{ display: "flex", alignItems: "center", gap: "0.6rem", marginBottom: "1rem" }}>
            <Lock size={22} color="#f59e0b" />
            <h1 style={{ margin: 0, fontSize: "1.35rem" }}>Scorpian Admin Login</h1>
          </div>
          <p style={{ margin: "0 0 1.25rem", fontSize: "0.86rem", color: "var(--text-sub)" }}>
            Sign in to upload &amp; manage CALL / PUT candlestick reference photos.
          </p>
          <form onSubmit={handleLogin} style={{ display: "flex", flexDirection: "column", gap: "0.85rem" }}>
            <div>
              <label style={{ display: "block", fontSize: "0.78rem", color: "var(--text-sub)", marginBottom: "0.3rem" }}>
                Username
              </label>
              <input
                className="input-field"
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                placeholder="Enter admin username"
                required
              />
            </div>
            <div>
              <label style={{ display: "block", fontSize: "0.78rem", color: "var(--text-sub)", marginBottom: "0.3rem" }}>
                Password
              </label>
              <input
                className="input-field"
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="Enter password"
                required
              />
            </div>

            {loginError && (
              <div style={{ color: "#fca5a5", fontSize: "0.84rem" }}>{loginError}</div>
            )}

            <button type="submit" className="btn btn-primary" disabled={loggingIn}>
              {loggingIn ? <Loader2 size={16} className="spin" /> : <Lock size={16} />}
              {loggingIn ? "Signing In..." : "Sign In"}
            </button>
          </form>
        </div>
      </div>
    );
  }

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: "1.5rem" }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: "1rem" }}>
        <div>
          <h1 style={{ margin: 0, fontSize: "1.65rem" }}>Scorpian Admin Studio</h1>
          <p style={{ margin: "0.25rem 0 0", color: "var(--text-sub)", fontSize: "0.9rem" }}>
            Upload Nifty/BankNifty 5m–15m CALL &amp; PUT chart examples. Each image is embedded automatically with{" "}
            <code>{status?.embedding_model || "gemini-embedding-2"}</code>.
          </p>
        </div>
        <button type="button" className="btn" onClick={handleLogout}>
          <LogOut size={15} />
          Logout
        </button>
      </div>

      {/* API Key & Engine Status */}
      <div className="card" style={{ display: "flex", flexDirection: "column", gap: "1.1rem" }}>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: "1rem" }}>
          <div style={{ display: "flex", alignItems: "center", gap: "0.65rem", flexWrap: "wrap" }}>
            <KeyRound size={18} color="#38bdf8" />
            <strong>Google AI Studio Keys (Embedding):</strong>
            {status?.api_key_configured ? (
              <span className="pill pill-call">
                <CheckCircle2 size={12} /> Active Key {status?.gemini_pool?.active_index || 1}/
                {status?.gemini_pool?.total_keys || 1} ({status.api_key_masked})
              </span>
            ) : (
              <span className="pill pill-put">
                <AlertTriangle size={12} /> Not Configured
              </span>
            )}
            <span className="pill pill-info">Embed: {status?.embedding_model || "gemini-embedding-2"}</span>
          </div>

          <form onSubmit={handleSaveKey} autoComplete="off" style={{ display: "flex", gap: "0.5rem", alignItems: "center", flexWrap: "wrap" }}>
            <textarea
              name="gemini-api-key-field"
              autoComplete="off"
              data-lpignore="true"
              className="input-field"
              rows={2}
              style={{ width: "310px", resize: "vertical", fontSize: "0.8rem", fontFamily: "var(--font-mono)" }}
              value={apiKeyInput}
              onChange={(e) => setApiKeyInput(e.target.value)}
              placeholder="Paste 1 or multiple Gemini keys (comma or new-line separated)..."
            />
            <button type="submit" className="btn btn-primary" disabled={!apiKeyInput.trim()}>
              Save Keys
            </button>
          </form>
        </div>
        {keyStatusMsg && (
          <div style={{ fontSize: "0.82rem", color: "#6ee7b7" }}>{keyStatusMsg}</div>
        )}

        <hr style={{ border: "none", borderTop: "1px solid var(--border)", margin: 0 }} />

        {/* OpenAI / OpenRouter Vision Keys (gpt-4.1) */}
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: "1rem" }}>
          <div style={{ display: "flex", alignItems: "center", gap: "0.65rem", flexWrap: "wrap" }}>
            <KeyRound size={18} color="#10b981" />
            <strong>OpenRouter / OpenAI Keys (Vision):</strong>
            {status?.openai_key_configured ? (
              <span className="pill pill-call">
                <CheckCircle2 size={12} /> Active Key {status?.openai_pool?.active_index || 1}/
                {status?.openai_pool?.total_keys || 1} ({status.openai_key_masked})
              </span>
            ) : (
              <span className="pill pill-put">
                <AlertTriangle size={12} /> Not Configured
              </span>
            )}
            <span className="pill pill-info">Vision: {status?.vision_model || "gpt-4.1"}</span>
          </div>

          <form onSubmit={handleSaveOpenAiKey} autoComplete="off" style={{ display: "flex", gap: "0.5rem", alignItems: "center", flexWrap: "wrap" }}>
            <textarea
              name="openai-api-key-field"
              autoComplete="off"
              data-lpignore="true"
              className="input-field"
              rows={2}
              style={{ width: "310px", resize: "vertical", fontSize: "0.8rem", fontFamily: "var(--font-mono)" }}
              value={openAiKeyInput}
              onChange={(e) => setOpenAiKeyInput(e.target.value)}
              placeholder="Paste 1 or multiple OpenRouter/OpenAI keys (comma or new-line separated)..."
            />
            <button type="submit" className="btn btn-primary" disabled={!openAiKeyInput.trim()}>
              Save Keys
            </button>
          </form>
        </div>
        {openAiKeyMsg && (
          <div style={{ fontSize: "0.82rem", color: "#6ee7b7" }}>{openAiKeyMsg}</div>
        )}

        <hr style={{ border: "none", borderTop: "1px solid var(--border)", margin: 0 }} />

        {/* Qdrant Cloud Settings */}
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: "1rem" }}>
          <div style={{ display: "flex", alignItems: "center", gap: "0.65rem", flexWrap: "wrap" }}>
            <Database size={18} color="#a78bfa" />
            <strong>Qdrant Cloud (cloud.qdrant.io):</strong>
            {status?.vector_db?.connected ? (
              <span className="pill pill-call">
                <CheckCircle2 size={12} /> Connected · {status.vector_db.collection} ({status.vector_db.points_count} vectors)
              </span>
            ) : (
              <span className="pill pill-put">
                <AlertTriangle size={12} /> Not Connected
              </span>
            )}
          </div>

          <form onSubmit={handleSaveQdrant} autoComplete="off" style={{ display: "flex", gap: "0.5rem", alignItems: "center", flexWrap: "wrap" }}>
            <input
              type="search"
              name="qdrant-cluster-endpoint"
              autoComplete="off"
              data-lpignore="true"
              className="input-field"
              style={{ width: "270px" }}
              value={qdrantUrlInput}
              onChange={(e) => setQdrantUrlInput(e.target.value)}
              placeholder={status?.vector_db?.connected ? "Update QDRANT_URL..." : "Paste Qdrant Cluster URL..."}
            />
            <input
              type="password"
              name="qdrant-token-field"
              autoComplete="new-password"
              data-lpignore="true"
              className="input-field"
              style={{ width: "220px" }}
              value={qdrantKeyInput}
              onChange={(e) => setQdrantKeyInput(e.target.value)}
              placeholder={status?.vector_db?.connected ? "Update QDRANT_API_KEY..." : "Paste Qdrant API Key..."}
            />
            <input
              type="text"
              name="qdrant-collection-field"
              autoComplete="off"
              data-lpignore="true"
              className="input-field"
              style={{ width: "170px" }}
              value={qdrantCollectionInput}
              onChange={(e) => setQdrantCollectionInput(e.target.value)}
              placeholder={status?.vector_db?.collection || "scorpian_patterns"}
            />
            <button type="submit" className="btn btn-primary" disabled={savingQdrant || !qdrantUrlInput.trim() || !qdrantKeyInput.trim()}>
              {savingQdrant ? "Connecting..." : "Connect Qdrant Cloud"}
            </button>
          </form>
        </div>
        {status?.vector_db?.error && !qdrantMsg && (
          <div style={{ fontSize: "0.82rem", color: "#fca5a5" }}>{status.vector_db.error}</div>
        )}
        {qdrantMsg && (
          <div style={{ fontSize: "0.82rem", color: "#6ee7b7" }}>{qdrantMsg}</div>
        )}
      </div>

      {/* Two dedicated sides: CALL and PUT */}
      <div className="split-grid">
        <SideUploadPanel
          side="CALL"
          patterns={callPatterns}
          onUploaded={loadAdminData}
          onDelete={handleDelete}
          onMoveSide={handleMoveSide}
          disabled={!status?.api_key_configured || !status?.vector_db?.connected}
        />
        <SideUploadPanel
          side="PUT"
          patterns={putPatterns}
          onUploaded={loadAdminData}
          onDelete={handleDelete}
          onMoveSide={handleMoveSide}
          disabled={!status?.api_key_configured || !status?.vector_db?.connected}
        />
      </div>
    </div>
  );
}
