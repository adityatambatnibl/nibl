// Pop-up "e-mail sent" (or "e-mail NOT sent") whenever IT Support sends a ticket mail.
// The backend announces each mail on /topic/mail with a masked address (ab***@nibl.in).
import { useEffect, useState } from "react";
import { wsService } from "../services/websocketService";

const WHAT = { assigned: "New-ticket e-mail", resolved: "Resolved e-mail", rejected: "Rejected e-mail", test: "Test e-mail" };

function MailToast() {
  const [toasts, setToasts] = useState([]);

  useEffect(() => {
    const onMail = (m) => {
      const id = Date.now() + Math.random();
      setToasts((t) => [...t, { id, ...m }].slice(-3));
      setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), m.ok ? 6000 : 12000);
    };
    wsService.connect(() => wsService.subscribe("/topic/mail", onMail));
    return () => wsService.unsubscribe("/topic/mail", onMail);   // only this listener
  }, []);

  if (!toasts.length) return null;
  return (
    <div className="fixed bottom-4 right-4 z-50 flex flex-col gap-2 w-80">
      {toasts.map((t) => (
        <div key={t.id} role="status"
          className={`rounded-lg shadow-lg border px-4 py-3 text-sm bg-white ${t.ok ? "border-green-300" : "border-red-300"}`}>
          <div className={`font-semibold ${t.ok ? "text-green-700" : "text-red-700"}`}>
            {t.ok ? "✓ E-mail sent" : "✗ E-mail NOT sent"}
          </div>
          <div className="text-gray-700">
            {WHAT[t.kind] || "E-mail"} {t.ok ? "sent to" : "to"} {t.to}
            {t.ticketId ? ` (ticket #${t.ticketId})` : ""}
          </div>
          {!t.ok && t.error && <div className="text-xs text-red-600 mt-1 break-words">{t.error}</div>}
        </div>
      ))}
    </div>
  );
}

export default MailToast;
