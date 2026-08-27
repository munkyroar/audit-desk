import React from "react";
import { api } from "../ui.js";

// Notification `link` values are "<tab>:<kind>:<id>" (id optional), written by
// the backend when it creates the notification -- e.g. "projects:project:12".
export function parseNotificationLink(link) {
  if (!link) return null;
  const [tab, kind, id] = link.split(":");
  if (!tab) return null;
  return { tab, kind: kind || null, id: id || null };
}

export default function PortalBell({ onNavigate }) {
  const [open, setOpen] = React.useState(false);
  const [items, setItems] = React.useState([]);
  const count = items.filter((n) => !n.read).length;

  const load = React.useCallback(() => {
    api.get("/api/notifications").then((d) => setItems(d || [])).catch(() => {});
  }, []);
  React.useEffect(() => { load(); const t = setInterval(load, 30000); return () => clearInterval(t); }, [load]);

  const markAll = async () => { await api.post("/api/notifications/read-all"); load(); };

  const openNotification = async (n) => {
    if (!n.read) api.post(`/api/notifications/${n.id}/read`).catch(() => {});
    setItems((rows) => rows.map((r) => (r.id === n.id ? { ...r, read: true } : r)));
    const target = parseNotificationLink(n.link);
    if (target && onNavigate) { onNavigate(target); setOpen(false); }
  };

  return (
    <div style={{ position: "relative", marginRight: 8 }}>
      <button className="btn sm" onClick={() => { setOpen((o) => !o); if (!open) load(); }}>
        🔔{count > 0 ? ` ${count}` : ""}
      </button>
      {open && (
        <div style={{ position: "absolute", right: 0, top: "115%", width: 300, maxHeight: 400,
          overflow: "auto", background: "#fff", color: "var(--ink)", border: "1px solid #e7e8f0", borderRadius: 10,
          boxShadow: "0 8px 30px rgba(0,0,0,.12)", zIndex: 50, padding: 8 }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", padding: "4px 8px" }}>
            <b style={{ color: "var(--ink)" }}>Notifications</b><button className="btn sm" onClick={markAll}>Mark all read</button>
          </div>
          {!items.length && <div className="empty">Nothing yet.</div>}
          {items.map((n) => {
            const clickable = !!parseNotificationLink(n.link);
            return (
              <div key={n.id} onClick={clickable ? () => openNotification(n) : undefined}
                style={{ padding: 8, borderRadius: 8, marginBottom: 4, cursor: clickable ? "pointer" : "default",
                  background: n.read ? "transparent" : "#f5f6fa" }}>
                <div style={{ fontSize: 13, fontWeight: 600, color: "var(--ink)" }}>{n.title}</div>
                {n.body && <div className="small" style={{ color: "var(--muted)" }}>{n.body}</div>}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
