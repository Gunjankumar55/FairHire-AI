// In development the API runs on :8000. A production build defaults to same-origin requests, which
// is what the single-container deployment uses; set VITE_API_URL for a split frontend/backend host.
const BASE =
  import.meta.env.VITE_API_URL ?? (import.meta.env.DEV ? "http://127.0.0.1:8000" : "");

export { BASE };

export async function fetchBlob(path) {
  const headers = {};
  const token = getToken();
  if (token) headers.Authorization = `Bearer ${token}`;
  const res = await fetch(`${BASE}${path}`, { headers });
  if (!res.ok) {
    let message = `Request failed (${res.status})`;
    try {
      const data = await res.json();
      const detail = data?.detail;
      message = detail?.message || (typeof detail === "string" ? detail : message);
    } catch {
      /* binary error body */
    }
    throw new Error(message);
  }
  return res.blob();
}

export function getToken() {
  return localStorage.getItem("fairhire_token") || "";
}

export function setSession(token, user) {
  if (token) localStorage.setItem("fairhire_token", token);
  if (user) localStorage.setItem("fairhire_user", JSON.stringify(user));
}

export function clearSession() {
  localStorage.removeItem("fairhire_token");
  localStorage.removeItem("fairhire_user");
}

export function getUser() {
  try {
    return JSON.parse(localStorage.getItem("fairhire_user") || "null");
  } catch {
    return null;
  }
}

export async function api(path, { method = "GET", body, form } = {}) {
  const headers = {};
  const token = getToken();
  if (token) headers.Authorization = `Bearer ${token}`;
  let payload;
  if (form) {
    payload = form;
  } else if (body !== undefined) {
    headers["Content-Type"] = "application/json";
    payload = JSON.stringify(body);
  }
  const res = await fetch(`${BASE}${path}`, { method, headers, body: payload });
  const text = await res.text();
  let data = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = { detail: text };
  }
  if (res.status === 401 && token && path !== "/auth/login") {
    // The signing key may have changed or the session simply expired. Clear the stale token so the
    // app returns to the sign-in screen instead of showing "Invalid or expired token" on every page.
    clearSession();
    try {
      sessionStorage.setItem(
        "fairhire_notice",
        "Your session expired or the server signing key changed. Please sign in again."
      );
    } catch {
      /* storage unavailable */
    }
    if (typeof window !== "undefined") window.location.reload();
  }
  if (!res.ok) {
    const detail = data?.detail;
    const validationMessage = Array.isArray(detail)
      ? detail.map((issue) => {
          const field = issue.loc?.slice(-1)[0];
          return `${field ? `${String(field).replaceAll("_", " ")}: ` : ""}${issue.msg}`;
        }).join("; ")
      : "";
    const message =
      typeof detail === "string"
        ? detail
        : detail?.message || validationMessage || detail?.code || `Request failed (${res.status})`;
    const err = new Error(message);
    err.status = res.status;
    err.data = data;
    throw err;
  }
  return data;
}
