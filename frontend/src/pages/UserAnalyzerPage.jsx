import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  Clock,
  History,
  Image as ImageIcon,
  Loader2,
  ShieldAlert,
  Sparkles,
  Trash2,
  TrendingDown,
  TrendingUp,
  X,
} from "lucide-react";
import { ScorpionTitle } from "../components/ScorpionTitle";
import { ScorpionBackgroundStage } from "../components/ScorpionWatermark";
import {
  analyzeUserChart,
  apiUrl,
  clearAnalysisHistory,
  deleteAnalysisHistoryItem,
  fetchAnalysisHistory,
  fetchLibraryStats,
} from "../api";

export default function UserAnalyzerPage() {
  const fileInputRef = useRef(null);
  const [stats, setStats] = useState(null);
  const [selectedFile, setSelectedFile] = useState(null);
  const [previewUrl, setPreviewUrl] = useState("");
  const [dragging, setDragging] = useState(false);
  const [analyzing, setAnalyzing] = useState(false);
  const [stepLabel, setStepLabel] = useState("");
  const [result, setResult] = useState(null);
  const [overlayMode, setOverlayMode] = useState("none"); // "none" | "result" | "history"
  const [errorMsg, setErrorMsg] = useState("");
  const [history, setHistory] = useState([]);

  const loadMetadata = useCallback(async () => {
    try {
      const [st, hist] = await Promise.all([fetchLibraryStats(), fetchAnalysisHistory()]);
      setStats(st);
      setHistory(hist.history || []);
    } catch {
      // Ignore initial load error if backend isn't up yet
    }
  }, []);

  useEffect(() => {
    loadMetadata();
  }, [loadMetadata]);

  useEffect(() => {
    const onKeyDown = (e) => {
      if (e.key === "Escape") setOverlayMode("none");
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  const selectImageFile = useCallback((file) => {
    if (!file || !file.type.startsWith("image/")) return;
    setSelectedFile(file);
    setResult(null);
    setOverlayMode("none");
    setErrorMsg("");
    setPreviewUrl((prev) => {
      if (prev) URL.revokeObjectURL(prev);
      return URL.createObjectURL(file);
    });
  }, []);

  const clearSelectedFile = useCallback((e) => {
    e.stopPropagation();
    setSelectedFile(null);
    setResult(null);
    setOverlayMode("none");
    setErrorMsg("");
    setPreviewUrl((prev) => {
      if (prev) URL.revokeObjectURL(prev);
      return "";
    });
  }, []);

  // Support Ctrl+V direct screenshot paste anywhere on the User Analyzer page
  useEffect(() => {
    const onPaste = (e) => {
      const items = e.clipboardData?.items || [];
      for (const item of items) {
        if (item.type.startsWith("image/")) {
          const blob = item.getAsFile();
          if (blob) {
            selectImageFile(new File([blob], "pasted-chart.png", { type: blob.type }));
            break;
          }
        }
      }
    };
    window.addEventListener("paste", onPaste);
    return () => window.removeEventListener("paste", onPaste);
  }, [selectImageFile]);

  const handleAnalyze = async () => {
    if (!selectedFile) return;
    setAnalyzing(true);
    setErrorMsg("");
    setResult(null);

    try {
      setStepLabel("1/3 Embedding your candlestick chart & searching Admin CALL/PUT setups...");
      const timer = setTimeout(() => {
        setStepLabel("2/3 Comparing candle structure, wicks & Nifty/BankNifty 5m-15m momentum...");
      }, 1100);

      const data = await analyzeUserChart(selectedFile);
      clearTimeout(timer);
      setResult(data);
      setOverlayMode("result");
      setStepLabel("");
      await loadMetadata();
    } catch (err) {
      setErrorMsg(err?.message || "Failed to analyze chart.");
      setStepLabel("");
    } finally {
      setAnalyzing(false);
    }
  };

  const handleDeleteHistoryItem = async (e, id) => {
    e.stopPropagation();
    try {
      await deleteAnalysisHistoryItem(id);
      setHistory((prev) => prev.filter((item) => item.id !== id));
      if (result?.id === id) {
        setResult(null);
        setOverlayMode((prev) => (prev === "result" ? "none" : prev));
      }
    } catch (err) {
      setErrorMsg(err?.message || "Failed to delete history item.");
    }
  };

  const handleClearAllHistory = async () => {
    try {
      await clearAnalysisHistory();
      setHistory([]);
      setResult(null);
      setOverlayMode("none");
    } catch (err) {
      setErrorMsg(err?.message || "Failed to clear history.");
    }
  };

  const action = result?.action || "WAIT";
  const ActionIcon = action === "CALL" ? TrendingUp : action === "PUT" ? TrendingDown : ShieldAlert;

  return (
    <div className="user-analyzer-root">
      <ScorpionBackgroundStage analyzing={analyzing} />

      {/* Main Split: Left Hero Title + Video | Right Stacked HUD Boxes */}
      <div className="user-main-layout" style={{ position: "relative", zIndex: 2 }}>
        <div className="scorpion-left-column">
          <ScorpionTitle />
        </div>

        <div className="right-stack">
          <div className="card hud-panel animate-enter-delay-1" style={{ display: "flex", flexDirection: "column", gap: "0.85rem" }}>
            <div className="hud-scanner-header">
              <div className="hud-scanner-title">
                <span className="live-dot" style={{ background: "#10b981", width: "7px", height: "7px" }} />
                <span>AI CHART SCANNER</span>
              </div>
              <span className="hud-tf-tag">5m–15m ALGO</span>
            </div>

            <div className="hud-top-counts">
              <span className="pill pill-call hud-stat-pill">
                <TrendingUp size={13} />
                <span>CALL Setups: <strong style={{ color: "#ffffff" }}>{stats?.counts?.CALL ?? 0}</strong></span>
              </span>
              <span className="pill pill-put hud-stat-pill">
                <TrendingDown size={13} />
                <span>PUT Setups: <strong style={{ color: "#ffffff" }}>{stats?.counts?.PUT ?? 0}</strong></span>
              </span>
            </div>

            <div
              className={`dropzone hud-dropzone-pro ${dragging ? "dragging" : ""}`}
              onClick={() => fileInputRef.current?.click()}
              onDragOver={(e) => {
                e.preventDefault();
                setDragging(true);
              }}
              onDragLeave={() => setDragging(false)}
              onDrop={(e) => {
                e.preventDefault();
                setDragging(false);
                selectImageFile(e.dataTransfer.files?.[0]);
              }}
            >
              <input
                ref={fileInputRef}
                type="file"
                accept="image/*"
                hidden
                onChange={(e) => selectImageFile(e.target.files?.[0])}
              />
              {/* Faint background rising candlestick watermark matching mockup */}
              <svg className="hud-chart-bg-svg" viewBox="0 0 320 200" preserveAspectRatio="none" aria-hidden="true">
                <path
                  d="M0 165 Q 75 150, 140 120 T 255 68 T 320 22"
                  fill="none"
                  stroke="#f87171"
                  strokeWidth="1.2"
                  strokeOpacity="0.45"
                />
                {/* Bearish left candles */}
                <g fill="#ef4444" stroke="#ef4444" strokeWidth="1.2" opacity="0.55">
                  <line x1="26" y1="145" x2="26" y2="188" /><rect x="22" y="156" width="8" height="22" rx="1" />
                  <line x1="48" y1="152" x2="48" y2="195" /><rect x="44" y="160" width="8" height="26" rx="1" />
                  <line x1="70" y1="142" x2="70" y2="185" /><rect x="66" y="150" width="8" height="20" rx="1" />
                  <line x1="92" y1="138" x2="92" y2="176" /><rect x="88" y="146" width="8" height="18" rx="1" />
                </g>
                {/* Rising bullish right candles */}
                <g fill="#10b981" stroke="#10b981" strokeWidth="1.2" opacity="0.65">
                  <line x1="210" y1="78" x2="210" y2="122" /><rect x="206" y="88" width="8" height="22" rx="1" />
                  <line x1="232" y1="62" x2="232" y2="108" /><rect x="228" y="72" width="8" height="25" rx="1" />
                  <line x1="254" y1="45" x2="254" y2="94" /><rect x="250" y="55" width="8" height="26" rx="1" />
                  <line x1="276" y1="26" x2="276" y2="75" /><rect x="272" y="34" width="8" height="28" rx="1" />
                  <line x1="298" y1="12" x2="298" y2="62" /><rect x="294" y="20" width="8" height="29" rx="1" />
                </g>
              </svg>

              <div style={{ position: "relative", zIndex: 2, display: "flex", flexDirection: "column", alignItems: "center", gap: "0.55rem", textAlign: "center" }}>
                <svg className="hud-candles-emblem" viewBox="0 0 112 68" fill="none" aria-hidden="true">
                  <defs>
                    <linearGradient id="goldCandleGrad" x1="0%" y1="0%" x2="0%" y2="100%">
                      <stop offset="0%" stopColor="#fffbeb" />
                      <stop offset="48%" stopColor="#fbbf24" />
                      <stop offset="100%" stopColor="#ea580c" />
                    </linearGradient>
                  </defs>
                  {/* Concentric glowing radar arcs */}
                  <path d="M22 18 C14 26, 14 42, 22 50" stroke="#fb923c" strokeWidth="1.6" strokeLinecap="round" opacity="0.5" />
                  <path d="M15 12 C4 24, 4 44, 15 56" stroke="#ea580c" strokeWidth="1.2" strokeLinecap="round" opacity="0.3" />
                  <path d="M90 18 C98 26, 98 42, 90 50" stroke="#fb923c" strokeWidth="1.6" strokeLinecap="round" opacity="0.5" />
                  <path d="M97 12 C108 24, 108 44, 97 56" stroke="#ea580c" strokeWidth="1.2" strokeLinecap="round" opacity="0.3" />
                  {/* 4 glowing golden candlesticks */}
                  <line x1="34" y1="14" x2="34" y2="50" stroke="#fde68a" strokeWidth="2" strokeLinecap="round" />
                  <rect x="30" y="22" width="8" height="20" rx="2" fill="url(#goldCandleGrad)" />
                  <line x1="47" y1="8" x2="47" y2="44" stroke="#fde68a" strokeWidth="2" strokeLinecap="round" />
                  <rect x="43" y="15" width="8" height="20" rx="2" fill="url(#goldCandleGrad)" />
                  <line x1="60" y1="16" x2="60" y2="52" stroke="#fde68a" strokeWidth="2" strokeLinecap="round" />
                  <rect x="56" y="24" width="8" height="19" rx="2" fill="url(#goldCandleGrad)" />
                  <line x1="73" y1="10" x2="73" y2="38" stroke="#fde68a" strokeWidth="2" strokeLinecap="round" />
                  <rect x="69" y="16" width="8" height="16" rx="2" fill="url(#goldCandleGrad)" />
                  {/* Upload cloud arrow tucked at bottom-right */}
                  <path
                    d="M66 56 H80 C83 56 85 54 85 51.5 C85 49 83 47 80.5 47 C80 43.8 77 41.5 73.5 41.5 C70 41.5 67.2 44 66.8 47.2 C64.2 47.6 62.5 49.6 62.5 52 C62.5 54.4 64.2 56 66 56 Z"
                    fill="#160d0b"
                    stroke="#fbbf24"
                    strokeWidth="1.8"
                    strokeLinejoin="round"
                  />
                  <path d="M73.5 53 V46 M70.8 48.5 L73.5 45.5 L76.2 48.5" stroke="#fde68a" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
                </svg>

                <div style={{ fontWeight: 700, fontSize: "0.94rem", color: "#ffffff", letterSpacing: "0.01em" }}>
                  Drop Chart Screenshot
                </div>
                <div style={{ fontSize: "0.75rem", color: "#d6d3d1", lineHeight: 1.4 }}>
                  Click to browse or press <strong style={{ color: "#fde68a" }}>Ctrl+V</strong> to paste chart
                </div>
              </div>
            </div>

            {previewUrl && (
              <div style={{ borderRadius: "12px", overflow: "hidden", border: "1px solid rgba(251, 191, 36, 0.28)", background: "#090808" }} className="preview-scan-wrapper">
                <button
                  type="button"
                  className="hud-preview-clear"
                  onClick={clearSelectedFile}
                  title="Remove image"
                  aria-label="Remove uploaded chart"
                >
                  <X size={13} />
                </button>
                <img
                  src={previewUrl}
                  alt="Uploaded chart preview"
                  style={{ width: "100%", maxHeight: "130px", objectFit: "contain", display: "block" }}
                />
                {analyzing && (
                  <>
                    <div className="scan-overlay" />
                    <div className="scan-beam" />
                  </>
                )}
              </div>
            )}

            <button
              type="button"
              className="btn btn-primary btn-fire-glow btn-shimmer"
              style={{
                width: "100%",
                padding: "0.82rem",
                fontSize: "0.82rem",
                fontWeight: 700,
                letterSpacing: "0.04em",
                textTransform: "uppercase",
                borderRadius: "11px",
              }}
              onClick={handleAnalyze}
              disabled={!selectedFile || analyzing}
            >
              {analyzing ? <Loader2 size={16} className="spin" /> : <Sparkles size={16} color="#fde68a" />}
              {analyzing ? "Analyzing Candlesticks..." : "Analyze Chart & Generate Signal"}
            </button>

            {stepLabel && (
              <div style={{ fontSize: "0.78rem", color: "var(--accent)", fontFamily: "var(--font-mono)", textAlign: "center" }}>
                {stepLabel}
              </div>
            )}

            {errorMsg && (
              <div
                style={{
                  padding: "0.65rem 0.85rem",
                  borderRadius: "10px",
                  background: "rgba(239,68,68,0.12)",
                  border: "1px solid rgba(239,68,68,0.4)",
                  color: "#fca5a5",
                  fontSize: "0.82rem",
                  display: "flex",
                  alignItems: "center",
                  gap: "0.5rem",
                }}
              >
                <AlertTriangle size={16} />
                <span>{errorMsg}</span>
              </div>
            )}

            {(result || history.length > 0) && (
              <div style={{ display: "flex", gap: "0.5rem" }}>
                {result && (
                  <button
                    type="button"
                    className="btn"
                    style={{ flex: 1, fontSize: "0.76rem", padding: "0.48rem 0.65rem" }}
                    onClick={() => setOverlayMode((prev) => (prev === "result" ? "none" : "result"))}
                  >
                    {overlayMode === "result" ? "Hide Result" : `Result: ${action} ${result.confidence}%`}
                  </button>
                )}
                {history.length > 0 && (
                  <button
                    type="button"
                    className="btn"
                    style={{ flex: 1, fontSize: "0.76rem", padding: "0.48rem 0.65rem", color: "var(--text-sub)" }}
                    onClick={() => setOverlayMode((prev) => (prev === "history" ? "none" : "history"))}
                  >
                    <History size={13} />
                    {overlayMode === "history" ? "Hide History" : `History (${history.length})`}
                  </button>
                )}
              </div>
            )}

            <div className="hud-capability-row">
              <span>CALL / PUT / WAIT</span>
              <span>•</span>
              <span>Entry &amp; SL</span>
              <span>•</span>
              <span>Nifty / BankNifty</span>
            </div>
          </div>
        </div>
      </div>

      {/* Centered Floating Scrollable Result / History Overlay */}
      {((overlayMode === "result" && result) || (overlayMode === "history" && history.length > 0)) && (
        <div className="result-overlay-backdrop" onClick={() => setOverlayMode("none")}>
          <div
            className="result-overlay-card"
            role="dialog"
            aria-label="Signal Analysis Overlay"
            onClick={(e) => e.stopPropagation()}
          >
          <div className="result-overlay-header">
            <div style={{ display: "flex", alignItems: "center", gap: "0.55rem", flexWrap: "wrap" }}>
              {result && (
                <button
                  type="button"
                  className={`btn ${overlayMode === "result" ? "btn-primary" : ""}`}
                  style={{ padding: "0.35rem 0.72rem", fontSize: "0.78rem" }}
                  onClick={() => setOverlayMode("result")}
                >
                  Signal Result ({action} · {result.confidence}%)
                </button>
              )}
              {history.length > 0 && (
                <button
                  type="button"
                  className={`btn ${overlayMode === "history" ? "btn-primary" : ""}`}
                  style={{ padding: "0.35rem 0.72rem", fontSize: "0.78rem" }}
                  onClick={() => setOverlayMode("history")}
                >
                  <History size={13} />
                  Recent ({history.length})
                </button>
              )}
            </div>

            <div style={{ display: "flex", alignItems: "center", gap: "0.5rem" }}>
              {overlayMode === "history" && history.length > 0 && (
                <button
                  type="button"
                  className="btn btn-danger"
                  onClick={handleClearAllHistory}
                  title="Clear all recent analyses"
                >
                  <Trash2 size={13} />
                  Clear All
                </button>
              )}
              <button
                type="button"
                className="result-overlay-close"
                onClick={() => setOverlayMode("none")}
                title="Close panel"
                aria-label="Close result panel"
              >
                <X size={16} />
              </button>
            </div>
          </div>

          <div className="result-overlay-body">
            {overlayMode === "result" && result && (
              <>
                <div
                  className={`signal-banner-${action} signal-pop`}
                  style={{
                    borderRadius: "14px",
                    padding: "1.1rem 1.2rem",
                    display: "flex",
                    flexDirection: "column",
                    gap: "0.55rem",
                  }}
                >
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: "0.75rem" }}>
                    <div style={{ display: "flex", alignItems: "center", gap: "0.75rem" }}>
                      <ActionIcon
                        size={30}
                        color={action === "CALL" ? "#34d399" : action === "PUT" ? "#f87171" : "#fbbf24"}
                      />
                      <div>
                        <div style={{ fontSize: "0.72rem", fontFamily: "var(--font-mono)", color: "var(--text-sub)" }}>
                          SCORPIAN SIGNAL
                        </div>
                        <div style={{ fontSize: "1.45rem", fontWeight: 800 }}>
                          {action === "CALL"
                            ? "TAKE CALL (CE / UP)"
                            : action === "PUT"
                            ? "TAKE PUT (PE / DOWN)"
                            : "WAIT / NO TRADE"}
                        </div>
                      </div>
                    </div>
                    <span className={`pill pill-${action.toLowerCase()}`} style={{ fontSize: "0.92rem", padding: "0.38rem 0.85rem" }}>
                      {result.confidence}% Confidence
                    </span>
                  </div>
                  <div className="confidence-track">
                    <div
                      className="confidence-fill"
                      style={{
                        width: `${result.confidence}%`,
                        background: action === "CALL" ? "#059669" : action === "PUT" ? "#dc2626" : "#d97706",
                      }}
                    />
                  </div>
                </div>

                <div className="metrics-row">
                  <div className="metric-box">
                    <div className="metric-label">Recommended Holding Time</div>
                    <div className="metric-val" style={{ color: "#fbbf24", fontSize: "0.9rem" }}>
                      <Clock size={14} style={{ verticalAlign: "middle", marginRight: "5px" }} />
                      {result.recommended_duration}
                    </div>
                  </div>
                  <div className="metric-box">
                    <div className="metric-label">Detected Timeframe</div>
                    <div className="metric-val">{result.detected_timeframe}</div>
                  </div>
                  <div className="metric-box">
                    <div className="metric-label">Market Bias</div>
                    <div className="metric-val">{result.market_bias}</div>
                  </div>
                  <div className="metric-box">
                    <div className="metric-label">Pattern Detected</div>
                    <div className="metric-val" style={{ fontSize: "0.85rem" }}>{result.pattern_detected}</div>
                  </div>
                </div>

                <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))", gap: "0.75rem" }}>
                  <div className="metric-box">
                    <div className="metric-label" style={{ color: "var(--call)" }}>Entry Trigger</div>
                    <div style={{ fontSize: "0.84rem", lineHeight: 1.45 }}>{result.entry_trigger}</div>
                  </div>
                  <div className="metric-box">
                    <div className="metric-label" style={{ color: "var(--put)" }}>Invalidation / SL Zone</div>
                    <div style={{ fontSize: "0.84rem", lineHeight: 1.45 }}>{result.invalidation_note}</div>
                  </div>
                </div>

                <div className="metric-box">
                  <div className="metric-label">Candlestick &amp; Reference Comparison</div>
                  <p style={{ margin: "0.2rem 0 0.5rem", fontSize: "0.86rem", lineHeight: 1.55, color: "#e7e5e4" }}>
                    {result.reasoning}
                  </p>
                  {result.matched_side_explanation && (
                    <p style={{ margin: 0, fontSize: "0.81rem", color: "var(--text-sub)", lineHeight: 1.45 }}>
                      <strong>Library Match:</strong> {result.matched_side_explanation}
                    </p>
                  )}
                </div>

                {/* Matched Admin CALL & PUT Reference Charts */}
                <div style={{ display: "flex", flexDirection: "column", gap: "0.85rem", paddingTop: "0.25rem", borderTop: "1px solid rgba(255,255,255,0.08)" }}>
                  <h3 style={{ margin: 0, fontSize: "1rem" }}>
                    Closest Admin Reference Charts Compared
                  </h3>
                  <div className="split-grid">
                    <div>
                      <div style={{ display: "flex", alignItems: "center", gap: "0.4rem", marginBottom: "0.65rem" }}>
                        <TrendingUp size={16} color="#10b981" />
                        <strong style={{ fontSize: "0.88rem" }}>Top CALL Matches</strong>
                      </div>
                      <div className="gallery-grid">
                        {(result.matched_refs?.CALL || []).map((ref) => (
                          <div key={ref.id} className="pattern-thumb-card">
                            <img src={apiUrl(ref.image_url)} alt={ref.filename} />
                            <div className="pattern-thumb-body">
                              <span className="pill pill-call" style={{ alignSelf: "flex-start" }}>
                                {ref.similarity_pct}% Match
                              </span>
                              <div style={{ fontSize: "0.74rem", color: "var(--text-sub)" }}>{ref.pattern_summary}</div>
                            </div>
                          </div>
                        ))}
                      </div>
                    </div>

                    <div>
                      <div style={{ display: "flex", alignItems: "center", gap: "0.4rem", marginBottom: "0.65rem" }}>
                        <TrendingDown size={16} color="#ef4444" />
                        <strong style={{ fontSize: "0.88rem" }}>Top PUT Matches</strong>
                      </div>
                      <div className="gallery-grid">
                        {(result.matched_refs?.PUT || []).map((ref) => (
                          <div key={ref.id} className="pattern-thumb-card">
                            <img src={apiUrl(ref.image_url)} alt={ref.filename} />
                            <div className="pattern-thumb-body">
                              <span className="pill pill-put" style={{ alignSelf: "flex-start" }}>
                                {ref.similarity_pct}% Match
                              </span>
                              <div style={{ fontSize: "0.74rem", color: "var(--text-sub)" }}>{ref.pattern_summary}</div>
                            </div>
                          </div>
                        ))}
                      </div>
                    </div>
                  </div>
                </div>
              </>
            )}

            {overlayMode === "history" && history.length > 0 && (
              <div style={{ display: "flex", flexDirection: "column", gap: "0.85rem" }}>
                <div style={{ display: "flex", alignItems: "center", gap: "0.5rem" }}>
                  <ImageIcon size={17} color="#dc2626" />
                  <h3 style={{ margin: 0, fontSize: "1rem" }}>Recent Chart Analyses</h3>
                </div>
                <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(230px, 1fr))", gap: "0.85rem" }}>
                  {history.slice(0, 12).map((h) => (
                    <div
                      key={h.id}
                      className="metric-box"
                      style={{ cursor: "pointer", display: "flex", flexDirection: "column", gap: "0.45rem" }}
                      onClick={() => {
                        setResult(h);
                        setOverlayMode("result");
                      }}
                    >
                      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "0.4rem" }}>
                        <span className={`pill pill-${h.action.toLowerCase()}`}>
                          {h.action} · {h.confidence}%
                        </span>
                        <div style={{ display: "flex", alignItems: "center", gap: "0.4rem" }}>
                          <span style={{ fontSize: "0.7rem", color: "var(--text-muted)", fontFamily: "var(--font-mono)" }}>
                            {h.detected_timeframe}
                          </span>
                          <button
                            type="button"
                            className="btn btn-danger"
                            style={{ padding: "0.25rem 0.45rem" }}
                            onClick={(e) => handleDeleteHistoryItem(e, h.id)}
                            title="Delete this analysis"
                            aria-label="Delete analysis"
                          >
                            <Trash2 size={12} />
                          </button>
                        </div>
                      </div>
                      <div style={{ fontSize: "0.82rem", fontWeight: 600 }}>{h.pattern_detected}</div>
                      <div style={{ fontSize: "0.74rem", color: "var(--text-sub)" }}>{h.recommended_duration}</div>
                      <div style={{ fontSize: "0.68rem", color: "var(--text-muted)", fontFamily: "var(--font-mono)" }}>
                        {h.created_at}
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
          </div>
        </div>
      )}
    </div>
  );
}
