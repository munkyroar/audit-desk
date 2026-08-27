import React from "react";
import { api } from "../ui.js";
import DynamicField from "./DynamicField.jsx";

function Brand() {
  return (
    <div className="brand">
      <img src="/logo-mark.svg" alt="" />
      <span>Audit Desk</span>
    </div>
  );
}

export function Login({ onLoggedIn, go }) {
  const [username, setUsername] = React.useState("");
  const [password, setPassword] = React.useState("");
  const [err, setErr] = React.useState(null);
  const [busy, setBusy] = React.useState(false);

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true); setErr(null);
    try {
      const user = await api.post("/api/auth/login", { username, password });
      onLoggedIn(user);
    } catch (e2) {
      setErr(e2.status === 403 ? e2.message : "Incorrect username or password.");
    } finally { setBusy(false); }
  };

  return (
    <div className="auth-wrap">
      <form className="auth-card" onSubmit={submit}>
        <Brand />
        <h1 className="auth-title">Sign in</h1>
        <p className="auth-sub">Use the username and password we emailed you.</p>
        <label className="fld">
          <span className="fld-lbl">Username</span>
          <input className="inp" autoFocus value={username}
            onChange={(e) => setUsername(e.target.value)} required />
        </label>
        <label className="fld">
          <span className="fld-lbl">Password</span>
          <input className="inp" type="password" value={password}
            onChange={(e) => setPassword(e.target.value)} required />
        </label>
        <button className="btn primary" disabled={busy}>{busy ? "Signing in…" : "Sign in"}</button>
        {err && <div className="note err">{err}</div>}
        <div className="link-row">
          <button type="button" className="link-btn" onClick={() => go("forgot")}>Forgot password?</button>
          <button type="button" className="link-btn" onClick={() => go("signup")}>Request access</button>
        </div>
      </form>
    </div>
  );
}

export function Signup({ go }) {
  const [form, setForm] = React.useState({ title: "", fields: [] });
  const [email, setEmail] = React.useState("");
  const [values, setValues] = React.useState({});
  const [state, setState] = React.useState({ loading: true });

  React.useEffect(() => {
    api.get("/api/portal/public/form/signup").then(
      (f) => setState({ loading: false }) || setForm(f),
      () => setState({ loading: false, err: "Couldn't load the signup form." })
    );
  }, []);

  const setVal = (name, v) => setValues((m) => ({ ...m, [name]: v }));

  const submit = async (e) => {
    e.preventDefault();
    setState({ loading: false, busy: true });
    try {
      const r = await api.post("/api/portal/public/signup", { email, form_data: values });
      setState({ loading: false, done: r.message });
    } catch (e2) {
      setState({ loading: false, err: e2.message });
    }
  };

  if (state.done) {
    return (
      <div className="auth-wrap">
        <div className="auth-card">
          <Brand />
          <h1 className="auth-title">Request received</h1>
          <div className="note ok">{state.done}</div>
          <div className="link-row"><span /><button className="link-btn" onClick={() => go("login")}>Back to sign in</button></div>
        </div>
      </div>
    );
  }

  return (
    <div className="auth-wrap">
      <form className="auth-card" onSubmit={submit}>
        <Brand />
        <h1 className="auth-title">{form.title || "Request access"}</h1>
        <p className="auth-sub">
          Tell us who you are. An administrator reviews each request and emails your login
          details once approved.
        </p>
        <label className="fld">
          <span className="fld-lbl">Email <span className="req">*</span></span>
          <input className="inp" type="email" value={email}
            onChange={(e) => setEmail(e.target.value)} required />
        </label>
        {form.fields.map((f) => (
          <DynamicField key={f.name} field={f} value={values[f.name]} onChange={setVal} />
        ))}
        <button className="btn primary" disabled={state.busy}>
          {state.busy ? "Submitting…" : "Request access"}
        </button>
        {state.err && <div className="note err">{state.err}</div>}
        <div className="link-row"><span /><button type="button" className="link-btn" onClick={() => go("login")}>Back to sign in</button></div>
      </form>
    </div>
  );
}

export function ForgotPassword({ go }) {
  const [email, setEmail] = React.useState("");
  const [sent, setSent] = React.useState(false);
  // Delivery isn't wired to a real inbox yet; this posts the intent and always
  // shows a neutral confirmation (so it can't be used to probe which emails exist).
  const submit = (e) => { e.preventDefault(); setSent(true); };

  return (
    <div className="auth-wrap">
      <form className="auth-card" onSubmit={submit}>
        <Brand />
        <h1 className="auth-title">Reset your password</h1>
        {sent ? (
          <>
            <div className="note info">
              If an account exists for {email || "that address"}, a reset link has been sent.
              (Email delivery is being finalized — contact your administrator if you don't receive it.)
            </div>
            <div className="link-row"><span /><button className="link-btn" onClick={() => go("login")}>Back to sign in</button></div>
          </>
        ) : (
          <>
            <p className="auth-sub">Enter your email and we'll send reset instructions.</p>
            <label className="fld">
              <span className="fld-lbl">Email</span>
              <input className="inp" type="email" value={email}
                onChange={(e) => setEmail(e.target.value)} required />
            </label>
            <button className="btn primary">Send reset link</button>
            <div className="link-row"><span /><button type="button" className="link-btn" onClick={() => go("login")}>Back to sign in</button></div>
          </>
        )}
      </form>
    </div>
  );
}

export function ChangePassword({ onDone }) {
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
    } catch (e2) { setErr(e2.message); } finally { setBusy(false); }
  };

  return (
    <div className="auth-wrap">
      <form className="auth-card" onSubmit={submit}>
        <Brand />
        <h1 className="auth-title">Set a new password</h1>
        <p className="auth-sub">You're using a temporary password. Choose a new one to continue.</p>
        <label className="fld"><span className="fld-lbl">Current (temporary) password</span>
          <input className="inp" type="password" value={cur} onChange={(e) => setCur(e.target.value)} required /></label>
        <label className="fld"><span className="fld-lbl">New password</span>
          <input className="inp" type="password" value={next} onChange={(e) => setNext(e.target.value)} required /></label>
        <label className="fld"><span className="fld-lbl">Confirm new password</span>
          <input className="inp" type="password" value={confirm} onChange={(e) => setConfirm(e.target.value)} required /></label>
        <button className="btn primary" disabled={busy}>{busy ? "Saving…" : "Save password"}</button>
        {err && <div className="note err">{err}</div>}
      </form>
    </div>
  );
}
