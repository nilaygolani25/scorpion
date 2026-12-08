const TOKEN_KEY = "scorpian_admin_token";
const API_BASE = (import.meta.env.VITE_API_BASE_URL || "").replace(/\/+$/, "");

export function apiUrl(path) {
  if (!path) return "";
  if (/^https?:\/\//i.test(path)) return path;
  return `${API_BASE}${path.startsWith("/") ? path : `/${path}`}`;
}

export function getStoredToken() {
  return localStorage.getItem(TOKEN_KEY) || "";
}

export function setStoredToken(token) {
  if (token) {
    localStorage.setItem(TOKEN_KEY, token);
  } else {
    localStorage.removeItem(TOKEN_KEY);
  }
}

async function parseJsonOrThrow(res) {
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const err = new Error(data.detail || `Request failed (${res.status})`);
    err.status = res.status;
    throw err;
  }
  return data;
}

export async function loginAdmin(username, password) {
  const res = await fetch(apiUrl("/api/auth/login"), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ username, password }),
  });
  const data = await parseJsonOrThrow(res);
  setStoredToken(data.access_token);
  return data;
}

export async function fetchAdminStatus() {
  const res = await fetch(apiUrl("/api/admin/status"), {
    headers: { Authorization: `Bearer ${getStoredToken()}` },
  });
  return parseJsonOrThrow(res);
}

export async function saveGeminiApiKey(apiKey) {
  const res = await fetch(apiUrl("/api/admin/api-key"), {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${getStoredToken()}`,
    },
    body: JSON.stringify({ api_key: apiKey }),
  });
  return parseJsonOrThrow(res);
}

export async function saveOpenAiApiKey(apiKey) {
  const res = await fetch(apiUrl("/api/admin/openai-key"), {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${getStoredToken()}`,
    },
    body: JSON.stringify({ api_key: apiKey }),
  });
  return parseJsonOrThrow(res);
}

export async function saveQdrantConfig(url, apiKey, collection = "scorpian_patterns") {
  const res = await fetch(apiUrl("/api/admin/qdrant-config"), {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${getStoredToken()}`,
    },
    body: JSON.stringify({ url, api_key: apiKey, collection }),
  });
  return parseJsonOrThrow(res);
}

export async function fetchAdminPatterns(side = null) {
  const url = side ? `/api/admin/patterns?side=${encodeURIComponent(side)}` : "/api/admin/patterns";
  const res = await fetch(apiUrl(url), {
    headers: { Authorization: `Bearer ${getStoredToken()}` },
  });
  return parseJsonOrThrow(res);
}

export async function uploadReferenceBatch(side, files) {
  const form = new FormData();
  form.append("side", side);
  for (const file of files) {
    form.append("files", file);
  }
  const res = await fetch(apiUrl("/api/admin/upload"), {
    method: "POST",
    headers: { Authorization: `Bearer ${getStoredToken()}` },
    body: form,
  });
  return parseJsonOrThrow(res);
}

export async function deleteReferencePattern(patternId) {
  const res = await fetch(apiUrl(`/api/admin/patterns/${encodeURIComponent(patternId)}`), {
    method: "DELETE",
    headers: { Authorization: `Bearer ${getStoredToken()}` },
  });
  return parseJsonOrThrow(res);
}

export async function moveReferencePatternSide(patternId, side) {
  const res = await fetch(apiUrl(`/api/admin/patterns/${encodeURIComponent(patternId)}/side`), {
    method: "PATCH",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${getStoredToken()}`,
    },
    body: JSON.stringify({ side }),
  });
  return parseJsonOrThrow(res);
}

export async function fetchLibraryStats() {
  const res = await fetch(apiUrl("/api/user/library-stats"));
  return parseJsonOrThrow(res);
}

export async function analyzeUserChart(file) {
  const form = new FormData();
  form.append("file", file);
  const res = await fetch(apiUrl("/api/user/analyze"), {
    method: "POST",
    body: form,
  });
  return parseJsonOrThrow(res);
}

export async function fetchAnalysisHistory() {
  const res = await fetch(apiUrl("/api/user/history"));
  return parseJsonOrThrow(res);
}

export async function deleteAnalysisHistoryItem(analysisId) {
  const res = await fetch(apiUrl(`/api/user/history/${encodeURIComponent(analysisId)}`), {
    method: "DELETE",
  });
  return parseJsonOrThrow(res);
}

export async function clearAnalysisHistory() {
  const res = await fetch(apiUrl("/api/user/history"), {
    method: "DELETE",
  });
  return parseJsonOrThrow(res);
}
