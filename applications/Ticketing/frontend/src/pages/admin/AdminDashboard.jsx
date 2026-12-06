import { useEffect, useState } from "react";
import AdminLayout from "../../layouts/AdminLayout";
import DashboardCard from "../../components/DashboardCard";
import { getDashboardData, getMailStatus, sendTestMail } from "../../services/adminService";
import { wsService } from "../../services/websocketService";

function AdminDashboard() {
  const [stats, setStats] = useState({
    totalUsers: 0,
    totalEngineers: 0,
    openTickets: 0,
    resolvedTickets: 0,
  });

  const [mail, setMail] = useState(null);
  const [mailTo, setMailTo] = useState("");
  const [mailBusy, setMailBusy] = useState(false);
  const [mailMsg, setMailMsg] = useState(null);

  const loadMail = async () => {
    try { setMail(await getMailStatus()); } catch { /* not critical */ }
  };

  const testMail = async () => {
    setMailBusy(true);
    setMailMsg(null);
    try {
      const r = await sendTestMail(mailTo.trim());
      setMail(r);
      setMailMsg(r.testOk
        ? { ok: true, text: `Sent to ${r.testTo}. Check that inbox (and Spam).` }
        : { ok: false, text: `Not sent: ${r.lastError}` });
    } catch (err) {
      setMailMsg({ ok: false, text: err.response?.data?.message || "Test failed." });
    } finally {
      setMailBusy(false);
    }
  };

  const loadDashboard = async () => {
    try {
      const data = await getDashboardData();
      setStats(data);
    } catch (error) {
      console.error("Failed to load dashboard data:", error);
    }
  };

  useEffect(() => {
    loadDashboard();
    loadMail();

    wsService.connect(() => {
      // Refresh counters when tickets are created, updated, or deleted
      wsService.subscribe("/topic/tickets", () => {
        loadDashboard();
        setTimeout(loadMail, 8000);   // ticket mails are sent in the background
      });

      // Refresh counters when users or engineers are created, updated, or deleted
      wsService.subscribe("/topic/users", () => {
        loadDashboard();
      });
    });

    return () => {
      wsService.unsubscribe("/topic/tickets");
      wsService.unsubscribe("/topic/users");
    };
  }, []);

  return (
    <AdminLayout>
      <div>
        <h1 className="text-1xl font-bold text-gray-800 mb-6">
          Admin Dashboard
        </h1>

        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-6">
          <DashboardCard
            title="Total Users"
            count={stats.totalUsers}
            to="/admin/users"
          />

          <DashboardCard
            title="Engineers"
            count={stats.totalEngineers}
            to="/admin/engineers"
          />

          <DashboardCard
            title="Open Tickets"
            count={stats.openTickets}
            to="/admin/tickets?filter=OPEN"
          />

          <DashboardCard
            title="Resolved Tickets"
            count={stats.resolvedTickets}
            to="/admin/tickets?filter=RESOLVED"
          />
        </div>

        {mail && (
          <div className="mt-8 bg-white rounded-lg shadow p-5 max-w-3xl">
            <div className="flex items-center justify-between gap-3 flex-wrap">
              <h2 className="font-semibold text-gray-800">E-mail</h2>
              <span className={`px-2 py-0.5 rounded text-xs font-semibold ${
                !mail.enabled ? "bg-gray-200 text-gray-700"
                  : mail.lastOk === false ? "bg-red-100 text-red-800"
                  : mail.lastOk ? "bg-green-100 text-green-800" : "bg-amber-100 text-amber-800"}`}>
                {!mail.enabled ? "SWITCHED OFF" : mail.lastOk === false ? "LAST MAIL FAILED" : mail.lastOk ? "WORKING" : "NOT TESTED YET"}
              </span>
            </div>
            <p className="text-sm text-gray-500 mt-1">
              From {mail.from || "—"} via {mail.host || "—"}:{mail.port}{!mail.passwordSet && " · no password set"}
              {mail.lastAt && <> · last mail {new Date(mail.lastAt).toLocaleString()} to {mail.lastTo}</>}
            </p>
            {mail.lastOk === false && (
              <div className="bg-red-50 text-red-800 text-sm px-3 py-2 rounded mt-3 break-words">{mail.lastError}</div>
            )}
            <div className="flex gap-2 mt-4 flex-wrap">
              <input type="email" value={mailTo} onChange={(e) => setMailTo(e.target.value)}
                placeholder="Send a test to (empty = me)"
                className="border border-gray-300 rounded px-3 py-1.5 text-sm flex-1 min-w-[220px]" />
              <button onClick={testMail} disabled={mailBusy}
                className="bg-red-600 hover:bg-red-700 text-white px-4 py-1.5 rounded text-sm disabled:opacity-60">
                {mailBusy ? "Sending..." : "Send test e-mail"}
              </button>
            </div>
            {mailMsg && <p className={`text-sm mt-2 ${mailMsg.ok ? "text-green-700" : "text-red-700"}`}>{mailMsg.text}</p>}
          </div>
        )}
      </div>
    </AdminLayout>
  );
}

export default AdminDashboard;