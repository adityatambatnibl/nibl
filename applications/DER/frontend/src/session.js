// Sign-in comes from the NIBL portal (same site) - same mechanism as Drawing Control.
//  * the portal keeps its access token in localStorage("portal_access_token")
//  * missing / expired -> ask the portal for a new one with the httpOnly refresh cookie
//  * if that fails the person is not signed in -> back to the portal
const PORTAL_API = "/portal-api";
const KEY = "portal_access_token";

function expiry(token) {
    try {
        const p = JSON.parse(atob(token.split(".")[1].replace(/-/g, "+").replace(/_/g, "/")));
        return (p.exp ?? 0) * 1000;
    } catch { return 0; }
}

let pending = null;
export function refreshToken() {
    pending ??= fetch(`${PORTAL_API}/auth/refresh`, { method: "POST", credentials: "include" })
        .then(async (r) => {
            if (!r.ok) return null;
            const data = await r.json();
            localStorage.setItem(KEY, data.access_token);
            localStorage.setItem("portal_user", JSON.stringify(data.user));
            return data.access_token;
        })
        .catch(() => null)
        .finally(() => { pending = null; });
    return pending;
}

export async function getToken() {
    const t = localStorage.getItem(KEY);
    if (t && expiry(t) > Date.now() + 30_000) return t;
    return refreshToken();
}

export function goToPortal(path = "/") { window.location.replace(path); }
