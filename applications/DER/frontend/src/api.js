// DER API (/der/api/*) with the portal sign-in.
import { getToken, goToPortal, refreshToken } from "./session";

const BASE = "/der/api";

export class ApiError extends Error {
    constructor(message, status, data) { super(message); this.status = status; this.data = data; }
}

function message(data, fallback) {
    const d = data?.detail;
    if (typeof d === "string") return d;
    if (d?.errors) return d.errors.join(" ");
    if (d?.message) return d.message;
    if (Array.isArray(d)) return d[0]?.msg || fallback;
    return fallback;
}

export async function api(path, { method = "GET", body, form, raw = false } = {}) {
    for (let attempt = 0; attempt < 2; attempt++) {
        const token = attempt === 0 ? await getToken() : await refreshToken();
        if (!token) { goToPortal("/login"); throw new ApiError("Not signed in.", 401); }
        const headers = { Authorization: `Bearer ${token}` };
        if (body !== undefined) headers["Content-Type"] = "application/json";
        const r = await fetch(`${BASE}${path}`, { method, headers, body: form ?? (body === undefined ? undefined : JSON.stringify(body)) });
        if (r.status === 401 && attempt === 0) continue;
        if (raw && r.ok) return r;
        let data = null;
        try { data = await r.json(); } catch { /* no body */ }
        if (!r.ok) throw new ApiError(message(data, `Request failed (${r.status}).`), r.status, data);
        return data;
    }
    goToPortal("/login");
    throw new ApiError("Not signed in.", 401);
}

export async function download(path, fallbackName) {
    const r = await api(path, { raw: true });
    const blob = await r.blob();
    const cd = r.headers.get("Content-Disposition") || "";
    const name = decodeURIComponent((cd.match(/filename\*?=(?:UTF-8'')?"?([^";]+)"?/i) || [])[1] || fallbackName);
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a"); a.href = url; a.download = name; document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 2000);
}

export async function openHtml(path) {
    const w = window.open("", "_blank");
    const r = await api(path, { raw: true });
    const html = await r.text();
    if (w) { w.document.open(); w.document.write(html); w.document.close(); }
}
