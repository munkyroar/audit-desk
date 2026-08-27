import React from "react";
import { api } from "../ui.jsx";

// Notification `link` values are "<tab>:<kind>:<id>" (id optional), written by
// the backend when it creates the notification -- e.g. "finance:project:12".
export function parseNotificationLink(link) {
  if (!link) return null;
  const [tab, kind, id] = link.split(":");
  if (!tab) return null;
  return { tab, kind: kind || null, id: id || null };
}

export default function NotificationBell({ onNavigate }) {
  const [open, setOpen] = React.useState(false);
  const [items, setItems] = React.useState([]);
  const [count, setCount] = React.useState(0);

  const load = React.useCallback(() => {
    api.get("/api/notifications?unread_only=false").then((d) => {
      setItems(d || []);
      setCount((d || []).filter((n) => !n.read).length);
    }).catch(() => {});
  }, []);

  React.useEffect(() => {
    load();
    const t = setInterval(load, 30000);
    return () => clearInterval(t);
  }, [load]);

  const markAll = async () => { await api.post("/api/notifications/read-all"); load(); };

  const openNotification = async (n) => {
    if (!n.read) api.post(`/api/notifications/${n.id}/read`).catch(() => {});
    setItems((rows) => rows.map((r) => (r.id === n.id ? { ...r, read: true } : r)));
    setCount((c) => (n.read ? c : Math.max(0, c - 1)));
    const target = parseNotificationLink(n.link);
    if (target && onNavigate) { onNavigate(target); setOpen(false); }
  };

  return (
    <div style={{ position: "relative" }}>
      <button className="btn" onClick={() => { setOpen((o) => !o); if (!open) load(); }} title="Notifications">
        🔔{count > 0 && <span className="count" style={{ marginLeft: 4 }}>{count}</span>}
      </button>
      {open && (
        <div style={{ position: "absolute", right: 0, top: "110%", width: 320, maxHeight: 420,
          overflow: "auto", background: "var(--surface)", border: "1px solid var(--hairline)",
          borderRadius: 10, boxShadow: "0 8px 30px rgba(0,0,0,.12)", zIndex: 50, padding: 8 }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", padding: "4px 8px" }}>
            <b>Notifications</b>
            <button className="btn xs" onClick={markAll}>Mark all read</button>
          </div>
          {!items.length && <div className="empty">Nothing yet.</div>}
          {items.map((n) => {
            const clickable = !!parseNotificationLink(n.link);
            return (
              <div key={n.id} onClick={clickable ? () => openNotification(n) : undefined}
                style={{ padding: "8px", borderRadius: 8, cursor: clickable ? "pointer" : "default",
                  background: n.read ? "transparent" : "var(--paper)", marginBottom: 4 }}>
                <div style={{ fontSize: 13, fontWeight: 600 }}>{n.title}</div>
                {n.body && <div className="small mut">{n.body}</div>}
                <div className="small mut">{new Date(n.created_at).toLocaleString()}</div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
