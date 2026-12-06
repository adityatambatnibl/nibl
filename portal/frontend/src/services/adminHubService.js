// Admin hub (button next to Profile): /portal-api/admin-hub/*
import { request } from "./authService";

let cached = null;   // { token, promise } - the Navbar asks once per sign-in

export function getHubMe(token, fresh = false) {
    if (!fresh && cached && cached.token === token) return cached.promise;
    const promise = request("/admin-hub/me", { token }).catch(() => ({ is_super: false, projects: [], portal_users: false }));
    cached = { token, promise };
    return promise;
}

export const hasAdmin = (me) => !!me && (me.is_super || me.portal_users || (me.projects || []).length > 0);
export const getProjectAdmin = (token, pid) => request(`/admin-hub/projects/${pid}`, { token });
export const getProjectLog = (token, pid) => request(`/admin-hub/projects/${pid}/log`, { token });
export const searchUsers = (token, q) => request(`/admin-hub/users?q=${encodeURIComponent(q)}`, { token });
export const setRoles = (token, pid, userId, roles) =>
    request(`/admin-hub/projects/${pid}/members/${userId}`, { method: "PUT", body: { roles }, token });
export const rejectRequest = (token, pid, userId, note = "") =>
    request(`/admin-hub/projects/${pid}/requests/${userId}/reject`, { method: "POST", body: { note }, token });
export const getSupers = (token) => request("/admin-hub/superadmins", { token });
export const setSuper = (token, userId, on) => request(`/admin-hub/superadmins/${userId}`, { method: "PUT", body: { on }, token });
export const requestAccess = (token, pid) => request(`/projects/${pid}/request-access`, { method: "POST", token });
