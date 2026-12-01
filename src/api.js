const BASE = (import.meta.env.VITE_API_URL || "/api").replace(/\/+$/, "") || "/api";

export function getToken() { return localStorage.getItem("investiq_token"); }
export function setToken(t) { if (t) localStorage.setItem("investiq_token", t); else localStorage.removeItem("investiq_token"); }

function friendlyMessage(res, data) {
  if ([502, 503, 504].includes(res?.status)) {
    return "Backend service is unavailable. Please try again in a moment.";
  }
  if (data && typeof data === "object" && data.error) return data.error;
  if (typeof data === "string" && data.trim()) return data.trim();
  return res?.statusText || "Request failed";
}

export async function api(path, options = {}) {
  const token = getToken();
  const headers = { "Content-Type": "application/json", ...(options.headers || {}) };
  if (token) headers.Authorization = `Bearer ${token}`;
  let res;
  try {
    res = await fetch(`${BASE}${path}`, { ...options, headers });
  } catch {
    const err = new Error("Cannot reach the server. Check your connection and try again.");
    err.status = 0;
    throw err;
  }
  const text = await res.text();
  let data = null;
  try { data = text ? JSON.parse(text) : null; } catch { data = text; }
  if (!res.ok) {
    const err = new Error(friendlyMessage(res, data));
    err.status = res.status;
    err.data = data;
    throw err;
  }
  return data;
}
export const get = (p) => api(p);
export const post = (p, body) => api(p, { method: "POST", body: JSON.stringify(body) });
export const put = (p, body) => api(p, { method: "PUT", body: JSON.stringify(body) });
export const del = (p, body) => api(p, {
  method: "DELETE",
  ...(body ? { body: JSON.stringify(body) } : {}),
});

export async function download(path, filename) {
  const token = getToken();
  const headers = token ? { Authorization: `Bearer ${token}` } : {};
  let res;
  try {
    res = await fetch(`${BASE}${path}`, { headers });
  } catch {
    const err = new Error("Cannot reach the server. Check your connection and try again.");
    err.status = 0;
    throw err;
  }
  if (!res.ok) {
    const text = await res.text();
    let data = null;
    try { data = text ? JSON.parse(text) : null; } catch { data = null; }
    const err = new Error(friendlyMessage(res, data));
    err.status = res.status;
    err.data = data;
    throw err;
  }
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(url);
}
