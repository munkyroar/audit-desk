import React from "react";
import { api } from "../ui.jsx";

export default function Login({ onLoggedIn }) {
  const [username, setUsername] = React.useState("");
  const [password, setPassword] = React.useState("");
  const [error, setError] = React.useState(null);
  const [busy, setBusy] = React.useState(false);

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true); setError(null);
    try {
      const user = await api.post("/api/auth/login", { username, password });
      onLoggedIn(user);
    } catch {
      setError("Incorrect username or password.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div style={{
      minHeight: "100vh", display: "flex", alignItems: "center", justifyContent: "center",
      background: "var(--navy)",
    }}>
      <form onSubmit={submit} className="card"
        style={{
          width: 340, display: "grid", gap: 14,
          boxShadow: "0 10px 30px rgba(217,154,61,0.35), 0 0 55px rgba(217,154,61,0.28), 0 2px 8px rgba(0,0,0,0.25)",
        }}>
        <div style={{ display: "flex", alignItems: "center", gap: 9 }}>
          <img src="/logo-mark.svg" alt="Audit Desk" style={{ width: 30, height: 30 }} />
          <span style={{ fontWeight: 700, fontSize: 16 }}>Audit Desk</span>
        </div>
        <input className="inp" placeholder="Username" autoFocus
          value={username} onChange={(e) => setUsername(e.target.value)} required />
        <input className="inp" type="password" placeholder="Password"
          value={password} onChange={(e) => setPassword(e.target.value)} required />
        <button className="btn primary" disabled={busy}>{busy ? "Signing in…" : "Sign in"}</button>
        {error && <p className="small" style={{ color: "var(--high)", margin: 0 }}>{error}</p>}
      </form>
    </div>
  );
}
