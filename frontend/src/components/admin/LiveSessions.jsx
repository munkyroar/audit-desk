import React from "react";
import { api, fmtPKT } from "../../ui.jsx";

export default function LiveSessions() {
  const [rows, setRows] = React.useState(null);
  const [err, setErr] = React.useState(null);

  const load = React.useCallback(() => {
    api.get("/api/admin/sessions").then(setRows, (e) => setErr(String(e.message || e)));
  }, []);

  React.useEffect(() => {
    load();
    const t = setInterval(load, 15000);   // refresh "who's online" every 15s
    return () => clearInterval(t);
  }, [load]);

  const revoke = async (id) => {
    if (!window.confirm("Sign this session out?")) return;
    await api.post(`/api/admin/sessions/${id}/revoke`);
    load();
  };

  const ago = (t) => {
    const s = Math.round((Date.now() - new Date(t + "Z").getTime()) / 1000);
    if (s < 60) return `${s}s ago`;
    if (s < 3600) return `${Math.round(s / 60)}m ago`;
    return `${Math.round(s / 3600)}h ago`;
  };

  return (
    <>
      <h1 className="page-title">Who's online</h1>
      <p className="page-sub">
        Every currently-valid session. Auto-refreshes every 15 seconds. Revoke a session to
        sign that person out immediately.
      </p>
      {err && <div className="note err">{err}</div>}
      {rows == null ? <p className="mut">Loading…</p> : rows.length === 0 ? (
        <div className="empty">Nobody is signed in right now.</div>
      ) : (
        <table className="table">
          <thead><tr><th>User</th><th>Role</th><th>IP</th><th>Signed in (PKT)</th><th>Last seen</th><th></th></tr></thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.id}>
                <td><b>{r.username}</b></td>
                <td><span className="stamp accent">{r.role}</span></td>
                <td className="code small">{r.ip || "—"}</td>
                <td className="small mut">{fmtPKT(r.created_at)}</td>
                <td className="small">{ago(r.last_seen_at)}</td>
                <td><button className="btn xs danger" onClick={() => revoke(r.id)}>Revoke</button></td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </>
  );
}
