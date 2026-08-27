import React from "react";
import { api } from "../ui.jsx";

export default function ChangePasswordGate({ onDone, onLogout }) {
  const [cur, setCur] = React.useState("");
  const [next, setNext] = React.useState("");
  const [confirm, setConfirm] = React.useState("");
  const [err, setErr] = React.useState(null);
  const [busy, setBusy] = React.useState(false);

  const submit = async (e) => {
    e.preventDefault();
    setErr(null);
    if (next !== confirm) return setErr("New passwords don't match.");
    if (next.length < 8) return setErr("New password must be at least 8 characters.");
    setBusy(true);
    try {
      await api.post("/api/auth/change-password", { current_password: cur, new_password: next });
      onDone();
    } catch (e2) { setErr(String(e2.message || e2)); } finally { setBusy(false); }
  };

  return (
    <div style={{ minHeight: "100vh", display: "flex", alignItems: "center",
      justifyContent: "center", background: "var(--navy)" }}>
      <form onSubmit={submit} className="card" style={{ width: 360, display: "grid", gap: 12 }}>
        <div style={{ display: "flex", alignItems: "center", gap: 9 }}>
          <img src="/logo-mark.svg" alt="" style={{ width: 30, height: 30 }} />
          <span style={{ fontWeight: 700, fontSize: 16 }}>Set a new password</span>
        </div>
        <p className="small mut" style={{ margin: 0 }}>
          You're using a temporary password. Choose a new one to continue.
        </p>
        <input className="inp" type="password" placeholder="Current (temporary) password"
          value={cur} onChange={(e) => setCur(e.target.value)} required />
        <input className="inp" type="password" placeholder="New password"
          value={next} onChange={(e) => setNext(e.target.value)} required />
        <input className="inp" type="password" placeholder="Confirm new password"
          value={confirm} onChange={(e) => setConfirm(e.target.value)} required />
        <button className="btn primary" disabled={busy}>{busy ? "Saving…" : "Save password"}</button>
        {err && <p className="small" style={{ color: "var(--high)", margin: 0 }}>{err}</p>}
        <button type="button" className="btn" onClick={onLogout}>Cancel &amp; sign out</button>
      </form>
    </div>
  );
}
