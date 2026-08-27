import React from "react";
import { api, useAsync } from "../../ui.jsx";

const ROLES = ["user", "evaluation", "monitoring", "finance", "board", "super_admin"];
const ROLE_LABEL = {
  user: "User (portal)",
  evaluation: "Evaluation Team",
  monitoring: "Monitoring Team",
  finance: "Finance Team",
  board: "Board",
  super_admin: "Super Admin",
};

function PendingSignups({ onChange }) {
  const [tick, setTick] = React.useState(0);
  const { data, loading } = useAsync(() => api.get("/api/admin/signups?status=pending"), [tick]);
  const [roleSel, setRoleSel] = React.useState({});
  const [result, setResult] = React.useState(null);

  const approve = async (id) => {
    const role = roleSel[id] || "user";
    try {
      const r = await api.post(`/api/admin/signups/${id}/approve`, { role });
      // surface the generated credentials once (email stub isn't wired to a real inbox yet)
      setResult({ email: r.email, username: r.username, role: r.role,
        preview: r.email_delivery?.preview });
      setTick((t) => t + 1); onChange && onChange();
    } catch (e) { setResult({ err: String(e.message || e) }); }
  };
  const reject = async (id) => {
    await api.post(`/api/admin/signups/${id}/reject`);
    setTick((t) => t + 1);
  };

  return (
    <div className="panel">
      <h2 className="sec-title">Pending signups</h2>
      {loading ? <p className="mut">Loading…</p> : !data?.length ? (
        <div className="empty">No signups waiting for approval.</div>
      ) : (
        <table className="table">
          <thead><tr><th>Email</th><th>Details</th><th>Assign role</th><th></th></tr></thead>
          <tbody>
            {data.map((s) => (
              <tr key={s.id}>
                <td><b>{s.email}</b><div className="small mut">{new Date(s.created_at).toLocaleString()}</div></td>
                <td className="small">
                  {Object.entries(s.form_data || {}).map(([k, v]) =>
                    <div key={k}><span className="mut">{k}:</span> {String(v)}</div>)}
                  {!Object.keys(s.form_data || {}).length && "—"}
                </td>
                <td>
                  <select className="inp" value={roleSel[s.id] || "user"}
                    onChange={(e) => setRoleSel((m) => ({ ...m, [s.id]: e.target.value }))}>
                    {ROLES.map((r) => <option key={r} value={r}>{ROLE_LABEL[r]}</option>)}
                  </select>
                </td>
                <td style={{ whiteSpace: "nowrap" }}>
                  <button className="btn xs primary" onClick={() => approve(s.id)}>Approve</button>{" "}
                  <button className="btn xs danger" onClick={() => reject(s.id)}>Reject</button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}

      {result?.err && <div className="note err">{result.err}</div>}
      {result?.username && (
        <div className="note ok">
          <b>Approved {result.email}</b> — generated credentials were emailed. Username:{" "}
          <span className="code">{result.username}</span>, role {result.role}.
          {result.preview && (
            <details style={{ marginTop: 6 }}>
              <summary className="small">Show credential email (dev — email not yet wired to a real inbox)</summary>
              <pre className="cred-preview">{result.preview}</pre>
            </details>
          )}
        </div>
      )}
    </div>
  );
}

function UserTable() {
  const [tick, setTick] = React.useState(0);
  const { data, loading } = useAsync(() => api.get("/api/admin/users"), [tick]);
  const [busy, setBusy] = React.useState(null);

  const setRole = async (uid, role) => {
    setBusy(uid);
    try { await api.put(`/api/admin/users/${uid}/role`, { role }); }
    catch (e) { window.alert(String(e.message || e)); }
    finally { setBusy(null); setTick((t) => t + 1); }
  };
  const setActive = async (uid, active) => {
    setBusy(uid);
    try { await api.put(`/api/admin/users/${uid}/active?active=${active}`); }
    catch (e) { window.alert(String(e.message || e)); }
    finally { setBusy(null); setTick((t) => t + 1); }
  };

  return (
    <div className="panel" style={{ marginTop: 18 }}>
      <h2 className="sec-title">All users</h2>
      {loading ? <p className="mut">Loading…</p> : (
        <table className="table">
          <thead><tr><th>Username</th><th>Email</th><th>Role</th><th>Status</th><th>Last login</th></tr></thead>
          <tbody>
            {data?.map((u) => (
              <tr key={u.id} style={{ opacity: busy === u.id ? 0.5 : 1 }}>
                <td><b>{u.username}</b><div className="small mut">{u.display_name}</div></td>
                <td className="small">{u.email || "—"}</td>
                <td>
                  <select className="inp" value={u.role} onChange={(e) => setRole(u.id, e.target.value)}>
                    {ROLES.map((r) => <option key={r} value={r}>{ROLE_LABEL[r]}</option>)}
                  </select>
                </td>
                <td>
                  {u.is_active
                    ? <button className="btn xs" onClick={() => setActive(u.id, false)}>Deactivate</button>
                    : <button className="btn xs danger" onClick={() => setActive(u.id, true)}>Reactivate</button>}
                </td>
                <td className="small mut">{u.last_login_at ? new Date(u.last_login_at).toLocaleString() : "never"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}

export default function RoleManager({ onChange }) {
  return (
    <>
      <h1 className="page-title">Roles &amp; access</h1>
      <p className="page-sub">
        Approve new signups and assign each person a role. Approving generates a username and
        password and emails them to the user. Users only reach the portal; auditors reach the
        audit workspace; super-admins reach everything.
      </p>
      <PendingSignups onChange={onChange} />
      <UserTable />
    </>
  );
}
