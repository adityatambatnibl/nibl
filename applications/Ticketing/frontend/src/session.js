// Sign-in comes from the NIBL portal (same site), exactly like Drawing Control:
//  * the portal keeps its access token in localStorage("portal_access_token")
//  * when it is missing or expired we ask the portal for a new one with the
//    httpOnly refresh cookie (/portal-api/auth/refresh)
//  * if that fails the person is not signed in -> back to the portal
// IT Support keeps only ONE key of its own: localStorage("ticketing_user") (who am I + role).
// Never call localStorage.clear() here - it would sign the person out of every NIBL application.
import axios from "axios";

const PORTAL_API = "/portal-api";
export const API_BASE = "/ticketing/api";
const TOKEN_KEY = "portal_access_token";
const USER_KEY = "ticketing_user";

function expiry(token) {
  try {
    const p = JSON.parse(atob(token.split(".")[1].replace(/-/g, "+").replace(/_/g, "/")));
    return (p.exp ?? 0) * 1000;
  } catch {
    return 0;
  }
}

let pending = null;

export function refreshToken() {
  pending ??= fetch(`${PORTAL_API}/auth/refresh`, { method: "POST", credentials: "include" })
    .then(async (r) => {
      if (!r.ok) return null;
      const data = await r.json();
      localStorage.setItem(TOKEN_KEY, data.access_token);
      localStorage.setItem("portal_user", JSON.stringify(data.user));
      return data.access_token;
    })
    .catch(() => null)
    .finally(() => { pending = null; });
  return pending;
}

export async function getToken() {
  const t = localStorage.getItem(TOKEN_KEY);
  if (t && expiry(t) > Date.now() + 30_000) return t;
  return refreshToken();
}

export function goToPortal(path = "/") {
  window.location.replace(path);
}

/** Sign out of everything: the portal's /logout clears every application's session. */
export function logout() {
  localStorage.removeItem(USER_KEY);
  window.location.href = "/logout";
}

/** One field of the signed-in person (firstName, lastName, email, role, mobileNo, department, designation). */
export function me(field) {
  try {
    const u = JSON.parse(localStorage.getItem(USER_KEY) || "{}");
    return field ? (u[field] ?? "") : u;
  } catch {
    return field ? "" : {};
  }
}

// Every axios call in this app gets the current portal token; a 401 refreshes it once.
axios.interceptors.request.use(async (config) => {
  if (!config.url?.startsWith(API_BASE)) return config;
  const token = await getToken();
  if (!token) {
    goToPortal("/login");
    throw new axios.Cancel("Not signed in");
  }
  config.headers.Authorization = `Bearer ${token}`;
  return config;
});

axios.interceptors.response.use(undefined, async (err) => {
  const cfg = err.config;
  if (err.response?.status === 401 && cfg && !cfg._retried && cfg.url?.startsWith(API_BASE)) {
    cfg._retried = true;
    const token = await refreshToken();
    if (token) {
      cfg.headers.Authorization = `Bearer ${token}`;
      return axios.request(cfg);
    }
    goToPortal("/login");
  }
  return Promise.reject(err);
});

/**
 * On start: who am I in IT Support?
 * Returns {ok: true} or {ok: false, message} (not approved yet, rejected, ...).
 */
export async function startSession() {
  try {
    const { data } = await axios.get(`${API_BASE}/auth/me`);
    localStorage.setItem(USER_KEY, JSON.stringify(data));
    return { ok: true };
  } catch (err) {
    localStorage.removeItem(USER_KEY);
    if (axios.isCancel(err)) return { ok: false, redirecting: true };
    const message = err.response?.data?.message
      || (err.response ? "IT Support could not load your account." : "IT Support is not reachable right now. Please try again later.");
    return { ok: false, message };
  }
}

export function homeFor(role) {
  if (role === "ADMIN") return "/admin/dashboard";
  if (role === "IT_ENGINEER") return "/engineer/dashboard";
  return "/user/dashboard";
}
