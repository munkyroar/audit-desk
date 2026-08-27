import React from "react";
import { api } from "./ui.js";
import { Login, Signup, ForgotPassword, ChangePassword } from "./components/Auth.jsx";
import UploadPanel from "./components/UploadPanel.jsx";
import Submissions from "./components/Submissions.jsx";
import MyProjects from "./components/MyProjects.jsx";
import Proposals from "./components/Proposals.jsx";
import ContactInfo from "./components/ContactInfo.jsx";
import PortalBell from "./components/PortalBell.jsx";

// Where the audit workspace lives. Auditors and super-admins who sign in here
// are sent there instead of seeing the grantee portal. Configurable via
// VITE_ADMIN_URL so it isn't hardcoded to localhost in production.
const ADMIN_URL = import.meta.env.VITE_ADMIN_URL || "http://localhost:8000";
// Everyone who works inside the org (not applicants) belongs in the workspace app.
const STAFF = ["auditor", "super_admin", "evaluation", "monitoring", "finance", "board"];
const isAdminRole = (role) => STAFF.includes(role);

export default function App() {
  const [checked, setChecked] = React.useState(false);
  const [user, setUser] = React.useState(null);
  const [screen, setScreen] = React.useState("login");   // login | signup | forgot
  const [tab, setTab] = React.useState("projects");
  const [tick, setTick] = React.useState(0);
  const [redirecting, setRedirecting] = React.useState(false);
  const [notifyTarget, setNotifyTarget] = React.useState(null);   // {tab, kind, id} from a clicked notification

  // A notification's link names a tab (and optionally a specific item within
  // it); jump there and stash the item id for that tab's component to consume.
  const navigateToNotification = (target) => {
    setTab(target.tab);
    setNotifyTarget(target);
  };

  // Central place to accept a logged-in user: a 'user' stays on the portal;
  // an auditor/super-admin is bounced to the audit workspace.
  const acceptUser = React.useCallback((u) => {
    if (u && isAdminRole(u.role) && !u.must_change_password) {
      setRedirecting(true);
      window.location.href = ADMIN_URL;
      return;
    }
    setUser(u);
  }, []);

  React.useEffect(() => {
    api.get("/api/auth/me").then(acceptUser).catch(() => setUser(null)).finally(() => setChecked(true));
  }, [acceptUser]);

  const logout = async () => {
    await api.post("/api/auth/logout").catch(() => {});
    setUser(null); setScreen("login"); setTab("projects");
  };

  if (!checked) return null;
  if (redirecting) {
    return (
      <div className="auth-wrap">
        <div className="auth-card" style={{ textAlign: "center" }}>
          <img src="/logo-mark.svg" alt="" style={{ width: 34, height: 34 }} />
          <h1 className="auth-title">Taking you to the audit workspace…</h1>
          <p className="auth-sub">
            If you're not redirected, <a href={ADMIN_URL}>open it here</a>.
          </p>
        </div>
      </div>
    );
  }

  // logged out → auth screens
  if (!user) {
    if (screen === "signup") return <Signup go={setScreen} />;
    if (screen === "forgot") return <ForgotPassword go={setScreen} />;
    return <Login onLoggedIn={acceptUser} go={setScreen} />;
  }

  // first login with a generated password → force change before anything else.
  // After the change we re-route by role (an auditor lands in the admin app).
  if (user.must_change_password) {
    return <ChangePassword onDone={() => acceptUser({ ...user, must_change_password: false })} />;
  }

  // auditors/super-admins who land here belong in the main app, but the portal
  // still works for them; a plain 'user' only ever sees this.
  return (
    <div className="pshell">
      <div className="ptop">
        <img src="/logo-mark.svg" alt="" />
        <span className="name">Audit Desk — Portal</span>
        <span className="spacer" />
        <span className="who">Signed in as <b>{user.display_name}</b></span>
        <PortalBell onNavigate={navigateToNotification} />
        <button className="btn sm" onClick={logout}>Sign out</button>
      </div>
      <div className="ptabs">
        <button className={"ptab" + (tab === "projects" ? " active" : "")}
          onClick={() => setTab("projects")}>My Projects</button>
        <button className={"ptab" + (tab === "proposals" ? " active" : "")}
          onClick={() => setTab("proposals")}>Proposals & Bids</button>
        <button className={"ptab" + (tab === "submissions" ? " active" : "")}
          onClick={() => setTab("submissions")}>My Submissions</button>
        <button className={"ptab" + (tab === "upload" ? " active" : "")}
          onClick={() => setTab("upload")}>Double-check</button>
        <button className={"ptab" + (tab === "contact" ? " active" : "")}
          onClick={() => setTab("contact")}>Contact Info</button>
      </div>
      <div className="pbody">
        {tab === "projects" && <MyProjects
          openTarget={notifyTarget?.tab === "projects" ? notifyTarget : null}
          onConsumeTarget={() => setNotifyTarget(null)} />}
        {tab === "proposals" && <Proposals
          openTarget={notifyTarget?.tab === "proposals" ? notifyTarget : null}
          onConsumeTarget={() => setNotifyTarget(null)} />}
        {tab === "submissions" && <Submissions tick={tick} />}
        {tab === "upload" && (
          <UploadPanel onSubmitted={() => { setTick((t) => t + 1); setTab("submissions"); }} />
        )}
        {tab === "contact" && <ContactInfo />}
      </div>
    </div>
  );
}
