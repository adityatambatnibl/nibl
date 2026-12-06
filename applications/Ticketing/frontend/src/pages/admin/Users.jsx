// Users & Approvals.
// People register once in the NIBL portal. They appear here as PENDING; the IT Support
// admin approves them, chooses their role (User / IT Engineer / Admin) and can deactivate them.
import { useEffect, useMemo, useState } from "react";
import AdminLayout from "../../layouts/AdminLayout";
import { getUsers, deleteUser, setApproval, setRole, setActive } from "../../services/adminService";
import { wsService } from "../../services/websocketService";
import { me } from "../../session";

const ROLES = [
  { value: "USER", label: "User" },
  { value: "IT_ENGINEER", label: "IT Engineer" },
  { value: "ADMIN", label: "Admin" },
];

const statusOf = (u) => {
  if (u.active === false) return "INACTIVE";
  return u.status || "APPROVED"; // accounts from before single sign-on have no status = approved
};

const BADGE = {
  PENDING: "bg-amber-100 text-amber-800",
  APPROVED: "bg-green-100 text-green-800",
  REJECTED: "bg-red-100 text-red-800",
  INACTIVE: "bg-gray-200 text-gray-700",
};

const FILTERS = ["ALL", "PENDING", "APPROVED", "REJECTED", "INACTIVE"];

function Users() {
  const [users, setUsers] = useState([]);
  const [loaded, setLoaded] = useState(false);
  const [filter, setFilter] = useState("ALL");
  const [search, setSearch] = useState("");
  const [busy, setBusy] = useState(null);
  const [error, setError] = useState("");
  const myEmail = me("email");

  const loadUsers = async () => {
    try {
      const response = await getUsers();
      setUsers(response.data || []);
    } catch (err) {
      setError(err.response?.data?.message || "Failed to load users.");
    } finally {
      setLoaded(true);
    }
  };

  useEffect(() => {
    loadUsers();
    wsService.connect(() => {
      wsService.subscribe("/topic/users", () => loadUsers());
    });
    return () => wsService.unsubscribe("/topic/users");
  }, []);

  const run = async (id, action) => {
    setBusy(id);
    setError("");
    try {
      await action();
      await loadUsers();
    } catch (err) {
      setError(err.response?.data?.message || "The change could not be saved.");
    } finally {
      setBusy(null);
    }
  };

  const pendingCount = users.filter((u) => statusOf(u) === "PENDING").length;

  const shown = useMemo(() => {
    const q = search.trim().toLowerCase();
    return users
      .filter((u) => filter === "ALL" || statusOf(u) === filter)
      .filter((u) => !q || `${u.firstName} ${u.lastName} ${u.email} ${u.employeeCode || ""} ${u.department || ""}`.toLowerCase().includes(q))
      .sort((a, b) => (statusOf(a) === "PENDING" ? -1 : 0) - (statusOf(b) === "PENDING" ? -1 : 0));
  }, [users, filter, search]);

  return (
    <AdminLayout>
      <div className="flex flex-col h-full overflow-hidden">
        <div className="flex flex-wrap items-center justify-between gap-3 mb-4">
          <div>
            <h1 className="text-xl font-bold">Users & Approvals</h1>
            <p className="text-sm text-gray-500">
              People register in the NIBL portal. Approve them here and choose their role.
              {pendingCount > 0 && <b className="text-amber-700"> {pendingCount} waiting for approval.</b>}
            </p>
          </div>
          <div className="flex gap-2">
            <input
              type="search"
              placeholder="Search name, e-mail, code"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              className="border border-gray-300 rounded px-3 py-1.5 text-sm"
            />
            <select value={filter} onChange={(e) => setFilter(e.target.value)} className="border border-gray-300 rounded px-2 py-1.5 text-sm">
              {FILTERS.map((f) => <option key={f} value={f}>{f === "ALL" ? "All" : f.charAt(0) + f.slice(1).toLowerCase()}</option>)}
            </select>
          </div>
        </div>

        {error && <div className="bg-red-100 text-red-700 text-sm px-3 py-2 rounded mb-3">{error}</div>}

        <div className="bg-white rounded-lg shadow overflow-auto flex-1">
          <table className="w-full text-sm">
            <thead className="bg-gray-100 sticky top-0">
              <tr>
                <th className="p-3 text-left">Name</th>
                <th className="p-3 text-left">E-mail</th>
                <th className="p-3 text-left">Emp. code</th>
                <th className="p-3 text-left">Department</th>
                <th className="p-3 text-left">Status</th>
                <th className="p-3 text-left">Role</th>
                <th className="p-3 text-center">Actions</th>
              </tr>
            </thead>
            <tbody>
              {shown.length === 0 ? (
                <tr><td colSpan="7" className="p-6 text-center text-gray-500">{loaded ? "No users found." : "Loading users..."}</td></tr>
              ) : (
                shown.map((u) => {
                  const st = statusOf(u);
                  const self = u.email === myEmail;
                  const disabled = self || busy === u.id;
                  return (
                    <tr key={u.id} className="border-t hover:bg-gray-50">
                      <td className="p-3 font-medium text-gray-900">{u.firstName} {u.lastName}{self && <span className="text-gray-400"> (you)</span>}</td>
                      <td className="p-3 text-gray-600">{u.email}</td>
                      <td className="p-3 text-gray-600">{u.employeeCode || "—"}</td>
                      <td className="p-3 text-gray-600">{u.department || "—"}</td>
                      <td className="p-3"><span className={`px-2 py-0.5 rounded text-xs font-semibold ${BADGE[st]}`}>{st}</span></td>
                      <td className="p-3">
                        <select
                          value={u.role || "USER"}
                          disabled={disabled}
                          onChange={(e) => run(u.id, () => setRole(u.id, e.target.value))}
                          className="border border-gray-300 rounded px-2 py-1 disabled:bg-gray-100"
                        >
                          {ROLES.map((r) => <option key={r.value} value={r.value}>{r.label}</option>)}
                        </select>
                      </td>
                      <td className="p-3">
                        <div className="flex flex-wrap gap-1.5 justify-center">
                          {(st === "PENDING" || st === "REJECTED") && (
                            <button disabled={disabled} onClick={() => run(u.id, () => setApproval(u.id, "APPROVED", u.role || "USER"))}
                              className="bg-green-600 hover:bg-green-700 text-white px-3 py-1 rounded disabled:opacity-50">Approve</button>
                          )}
                          {st === "PENDING" && (
                            <button disabled={disabled} onClick={() => run(u.id, () => setApproval(u.id, "REJECTED"))}
                              className="bg-red-600 hover:bg-red-800 text-white px-3 py-1 rounded disabled:opacity-50">Reject</button>
                          )}
                          {st === "INACTIVE" ? (
                            <button disabled={disabled} onClick={() => run(u.id, () => setActive(u.id, true))}
                              className="border border-gray-300 hover:bg-gray-100 px-3 py-1 rounded disabled:opacity-50">Activate</button>
                          ) : st === "APPROVED" && (
                            <button disabled={disabled} onClick={() => run(u.id, () => setActive(u.id, false))}
                              className="border border-gray-300 hover:bg-gray-100 px-3 py-1 rounded disabled:opacity-50">Deactivate</button>
                          )}
                          <button disabled={disabled}
                            onClick={() => {
                              if (window.confirm(`Delete ${u.firstName} ${u.lastName}? Their tickets are deleted too. Use Deactivate to keep the history.`)) {
                                run(u.id, () => deleteUser(u.id));
                              }
                            }}
                            className="bg-red-700 hover:bg-red-900 text-white px-3 py-1 rounded disabled:opacity-50">Delete</button>
                        </div>
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </div>
    </AdminLayout>
  );
}

export default Users;
