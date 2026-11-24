const BASE = import.meta.env.VITE_API_URL || "http://127.0.0.1:8000";

export function getToken() {
  return localStorage.getItem("recruitlens_token") || "";
}

export function setSession(token, user) {
  if (token) localStorage.setItem("recruitlens_token", token);
  if (user) localStorage.setItem("recruitlens_user", JSON.stringify(user));
}

export function clearSession() {
  localStorage.removeItem("recruitlens_token");
  localStorage.removeItem("recruitlens_user");
}

export function getUser() {
  try {
    return JSON.parse(localStorage.getItem("recruitlens_user") || "null");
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
  if (!res.ok) {
    const detail = data?.detail;
    const message =
      typeof detail === "string"
        ? detail
        : detail?.message || detail?.code || `Request failed (${res.status})`;
    const err = new Error(message);
    err.status = res.status;
    err.data = data;
    throw err;
  }
  return data;
}
