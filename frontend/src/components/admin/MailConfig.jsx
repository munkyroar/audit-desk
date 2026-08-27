import React from "react";
import { api, useAsync } from "../../ui.jsx";

export default function MailConfig() {
  const { data, loading } = useAsync(() => api.get("/api/admin/mail"), []);
  const [f, setF] = React.useState({ smtp_host: "", smtp_port: 587, use_tls: true,
    username: "", password: "", from_name: "Audit Desk", from_email: "" });
  const [msg, setMsg] = React.useState(null);

  React.useEffect(() => {
    if (data?.configured) setF((s) => ({ ...s, ...data, password: "" }));
  }, [data]);

  const save = async () => {
    setMsg(null);
    try { await api.put("/api/admin/mail", f); setMsg({ ok: true, text: "Saved." }); }
    catch (e) { setMsg({ ok: false, text: String(e.message || e) }); }
  };
  const test = async () => {
    setMsg(null);
    try {
      const r = await api.post("/api/admin/mail/test");
      if (r.sent) setMsg({ ok: true, text: "Test sent! Check the inbox." });
      else if (r.reason === "EMAIL_DEBUG") setMsg({ ok: false, text:
        "Not sent — the server is running in email-debug mode. Restart the backend WITHOUT EMAIL_DEBUG=1 (or set it to 0) to send real email; the message was written to the server log instead." });
      else if (r.reason === "no active mail config") setMsg({ ok: false, text:
        "Not sent — save an SMTP config first, then try again." });
      else setMsg({ ok: false, text: `Not sent: ${r.error || r.reason || "unknown error"}.` });
    }
    catch (e) { setMsg({ ok: false, text: String(e.message || e) }); }
  };

  if (loading) return <p className="mut">Loading…</p>;
  return (
    <div className="mail-center">
      <h1 className="page-title" style={{ textAlign: "center" }}>Mail Configuration</h1>
      <div className="panel">
        <div className="field-grid">
          <label className="fld"><span className="fld-lbl">SMTP host</span>
            <input className="inp" value={f.smtp_host} onChange={(e) => setF({ ...f, smtp_host: e.target.value })} placeholder="smtp.gmail.com" /></label>
          <label className="fld"><span className="fld-lbl">Port</span>
            <input className="inp" type="number" value={f.smtp_port} onChange={(e) => setF({ ...f, smtp_port: Number(e.target.value) })} /></label>
        </div>
        <label className="fld"><span className="fld-lbl">Username (sender mailbox)</span>
          <input className="inp" value={f.username} onChange={(e) => setF({ ...f, username: e.target.value })} placeholder="you@gmail.com" /></label>
        <label className="fld"><span className="fld-lbl">Password / app password</span>
          <input className="inp" type="password" value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} placeholder={data?.configured ? "•••• (unchanged)" : ""} /></label>
        <div className="field-grid">
          <label className="fld"><span className="fld-lbl">From name</span>
            <input className="inp" value={f.from_name} onChange={(e) => setF({ ...f, from_name: e.target.value })} /></label>
          <label className="fld"><span className="fld-lbl">From email</span>
            <input className="inp" value={f.from_email} onChange={(e) => setF({ ...f, from_email: e.target.value })} /></label>
        </div>
        <label className="fld" style={{ flexDirection: "row", alignItems: "center", gap: 8 }}>
          <input type="checkbox" checked={f.use_tls} onChange={(e) => setF({ ...f, use_tls: e.target.checked })} />
          <span>Use STARTTLS</span></label>
        <div style={{ display: "flex", gap: 10, marginTop: 10, justifyContent: "center" }}>
          <button className="btn primary" onClick={save} disabled={!f.smtp_host || !f.username}>Save</button>
          <button className="btn" onClick={test}>Send test email</button>
        </div>
        {msg && <div className={"note " + (msg.ok ? "ok" : "err")} style={{ marginTop: 10 }}>{msg.text}</div>}
      </div>
    </div>
  );
}
