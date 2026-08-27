import React from "react";
import { api, ErrorBoundary } from "./ui.jsx";
import Login from "./components/Login.jsx";
import Dashboard from "./components/Dashboard.jsx";
import Queue from "./components/Queue.jsx";
import Upload from "./components/Upload.jsx";
import CaseDetail from "./components/CaseDetail.jsx";
import Portfolio from "./components/Portfolio.jsx";
import Disbursement from "./components/Disbursement.jsx";
import QueryPanel from "./components/QueryPanel.jsx";
import FormEditor from "./components/admin/FormEditor.jsx";
import TemplateEditor from "./components/admin/TemplateEditor.jsx";
import RoleManager from "./components/admin/RoleManager.jsx";
import LiveSessions from "./components/admin/LiveSessions.jsx";
import MailConfig from "./components/admin/MailConfig.jsx";
import ChangePasswordGate from "./components/ChangePasswordGate.jsx";
import Evaluation from "./components/divisions/Evaluation.jsx";
import Finance from "./components/divisions/Finance.jsx";
import Monitoring from "./components/divisions/Monitoring.jsx";
import Board from "./components/divisions/Board.jsx";
import Projects from "./components/divisions/Projects.jsx";
import NotificationBell from "./components/NotificationBell.jsx";

// The original audit-workspace ops tabs (evaluation/auditor + super_admin use these).
const OPS_TABS = [
  ["dashboard", "Dashboard"],
  ["queue", "Case Queue"],
  ["upload", "Upload Submission"],
  ["portfolio", "Portfolio Scan"],
  ["disburse", "Disbursement Check"],
  ["query", "Ask the Ledger"],
];
const ADMIN_TABS = [
  ["roles", "Roles & Access"],
  ["forms", "Form Editor"],
  ["templates", "Report Patterns"],
  ["sessions", "Who's Online"],
  ["mail", "Mail Config"],
];
// Division tabs, keyed by role. Each division sees its own workspace + Projects.
const DIVISION_TABS = {
  evaluation: [["evaluation", "Evaluation"], ["projects", "Projects"]],
  monitoring: [["monitoring", "Monitoring"], ["projects", "Projects"]],
  finance: [["finance", "Finance"], ["projects", "Projects"]],
  board: [["board", "Board"], ["projects", "Projects"]],
};
const ALL_LABELS = [
  ...OPS_TABS, ...ADMIN_TABS,
  ["evaluation", "Evaluation"], ["monitoring", "Monitoring"],
  ["finance", "Finance"], ["board", "Board"], ["projects", "Projects"],
];
const LABELS = Object.fromEntries(ALL_LABELS);
const initials = (label) => label.split(" ").map((w) => w[0]).join("").slice(0, 2);

// What each role sees in the nav, and where it lands by default.
function navFor(role) {
  if (role === "super_admin") {
    // Root is an administrative account, not an operations/division seat --
    // it manages access, forms, report patterns, sessions and mail, and has
    // no business in the day-to-day audit workspace tabs.
    return {
      sections: [
        ["Administration", ADMIN_TABS],
      ],
      home: "roles",
    };
  }
  if (role === "evaluation" || role === "auditor") {
    return { sections: [["Operations", OPS_TABS],
      ["Evaluation", DIVISION_TABS.evaluation]], home: "dashboard" };
  }
  // The board oversees the whole org, so it sees every division in the sidebar
  // (read-only on the division actions, but full visibility).
  if (role === "board") {
    return {
      sections: [
        ["Board", [["board", "Board"]]],
        ["Divisions", [["evaluation", "Evaluation"], ["monitoring", "Monitoring"],
          ["finance", "Finance"], ["projects", "Projects"]]],
      ],
      home: "board",
    };
  }
  if (DIVISION_TABS[role]) {
    const label = role[0].toUpperCase() + role.slice(1);
    return { sections: [[label, DIVISION_TABS[role]]], home: role };
  }
  return { sections: [], home: "dashboard" };
}

export default function App() {
  const [authChecked, setAuthChecked] = React.useState(false);
  const [user, setUser] = React.useState(null);
  const [tab, setTab] = React.useState(null);       // set from the role's home once known
  const [caseId, setCaseId] = React.useState(null);
  const [summary, setSummary] = React.useState(null);
  const [q, setQ] = React.useState("");
  const [refreshTick, setRefreshTick] = React.useState(0);
  const [collapsed, setCollapsed] = React.useState(true);
  const [notifyTarget, setNotifyTarget] = React.useState(null);   // {tab, kind, id} from a clicked notification

  React.useEffect(() => {
    api.get("/api/auth/me").then(setUser).catch(() => setUser(null)).finally(() => setAuthChecked(true));
  }, []);

  const refreshSummary = React.useCallback(
    () => api.get("/api/summary").then(setSummary).catch(() => {}),
    []
  );
  React.useEffect(() => { if (user) refreshSummary(); }, [user, refreshSummary]);
  // Land each role on its home tab the first time we know who they are.
  React.useEffect(() => {
    if (user && tab === null) setTab(navFor(user.role).home);
  }, [user, tab]);

  const openCase = (id) => { setCaseId(id); setTab("queue"); window.scrollTo(0, 0); };

  const runSearch = async (e) => {
    e.preventDefault();
    if (!q.trim()) return;
    const rows = await api.get(`/api/submissions?q=${encodeURIComponent(q)}`);
    if (rows[0]) openCase(rows[0].id);
  };

  // A notification's link names a tab (and optionally a specific item within
  // it); jump there and stash the item id for that tab's component to consume.
  const navigateToNotification = (target) => {
    setTab(target.tab);
    if (target.tab !== "queue") setCaseId(null);
    setNotifyTarget(target);
  };

  const logout = async () => {
    await api.post("/api/auth/logout");
    setUser(null);
    setTab(null);        // so the next login lands on that role's home tab, not the last one
    setCaseId(null);
  };

  if (!authChecked) return null;                 // avoid a login-screen flash while checking
  if (!user) return <Login onLoggedIn={setUser} />;

  // First login on a generated password: force a change before entering.
  if (user.must_change_password) {
    return <ChangePasswordGate user={user}
      onDone={() => setUser({ ...user, must_change_password: false })}
      onLogout={logout} />;
  }

  // A plain portal user has no business in the audit workspace.
  if (user.role === "user") {
    const portalUrl = import.meta.env.VITE_PORTAL_URL || "http://localhost:5174";
    return (
      <div className="auth-guard">
        <div className="card" style={{ maxWidth: 420, textAlign: "center" }}>
          <img src="/logo-mark.svg" alt="" style={{ width: 34, height: 34 }} />
          <h2>Audit workspace</h2>
          <p className="mut">This area is for auditors and administrators. Your account
            uses the grantee portal instead.</p>
          <div style={{ display: "flex", gap: 10, justifyContent: "center", marginTop: 8 }}>
            <a className="btn primary" href={portalUrl}>Go to the portal</a>
            <button className="btn" onClick={logout}>Sign out</button>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="shell">
      <aside className={"rail" + (collapsed ? " collapsed" : "")}>
        <div className="rail-top">
          {collapsed ? (
            <button className="mark-btn" onClick={() => setCollapsed(false)}
              title="Expand sidebar" aria-label="Expand sidebar">
              <img className="mark" src="/logo-mark.svg" alt="" />
            </button>
          ) : (
            <>
              <div className="wordmark">
                <img className="mark" src="/logo-mark.svg" alt="Audit Desk" />
                <span className="name">Audit Desk</span>
              </div>
              <button className="rail-toggle" onClick={() => setCollapsed(true)}
                title="Collapse sidebar" aria-label="Collapse sidebar">«</button>
            </>
          )}
        </div>

        <div className="rail-scroll">
          {navFor(user.role).sections.map(([section, tabs]) => (
            <React.Fragment key={section}>
              <div className="rail-section">{!collapsed && section}</div>
              <nav aria-label={section}>
                {tabs.map(([id, label]) => (
                  <button key={id}
                    className={"navbtn" + (tab === id ? " active" : "")}
                    title={label}
                    onClick={() => { setTab(id); if (id !== "queue") setCaseId(null); }}>
                    <span>{collapsed ? initials(label) : label}</span>
                    {id === "queue" && summary?.open_flags > 0 && (
                      collapsed
                        ? <span className="dot" aria-label={`${summary.open_flags} open flags`} />
                        : <span className="count">{summary.open_flags}</span>
                    )}
                  </button>
                ))}
              </nav>
            </React.Fragment>
          ))}
        </div>

        <div className="rail-foot">
          {!collapsed ? (
            <>
              Signed in as <b style={{ color: "#fff" }}>{user.display_name}</b>
              <br />
              <button className="navbtn" style={{ padding: "4px 0", marginTop: 4 }} onClick={logout}>
                Sign out
              </button>
            </>
          ) : (
            <button className="navbtn" title="Sign out" onClick={logout}>⏻</button>
          )}
        </div>
      </aside>

      <div className="content">
        <div className="topbar">
          <span className="breadcrumb">Audit Desk <b>{LABELS[caseId ? "queue" : tab]}</b></span>
          <form onSubmit={runSearch} style={{ flex: 1, display: "flex", justifyContent: "center" }}>
            <input className="topsearch" placeholder="Search projects, flags…"
              value={q} onChange={(e) => setQ(e.target.value)} />
          </form>
          <NotificationBell onNavigate={navigateToNotification} />
          <button className="btn" onClick={() => { refreshSummary(); setRefreshTick((t) => t + 1); }}>
            ⟳ Refresh
          </button>
        </div>

        <div className="page">
          {/* Keying on tab+refreshTick forces a full remount of whatever's showing
              when Refresh is clicked, so its data actually reloads -- before this,
              the Refresh button only ever updated the sidebar badge/Dashboard and
              silently did nothing on every other portal. The ErrorBoundary means a
              crash in one view (a failed fetch a component didn't guard against)
              shows a recoverable message instead of blanking the whole page. */}
          <ErrorBoundary key={`${tab}-${caseId || ""}-${refreshTick}`}>
            {tab === "dashboard" && <Dashboard onOpen={openCase} refreshTick={refreshTick} />}
            {tab === "queue" && (caseId
              ? <CaseDetail id={caseId} onBack={() => setCaseId(null)} onChanged={refreshSummary} />
              : <Queue onOpen={openCase} />)}
            {tab === "upload" && <Upload onOpen={openCase} />}
            {tab === "portfolio" && <Portfolio onOpen={openCase} onChanged={refreshSummary} />}
            {tab === "disburse" && <Disbursement onOpen={openCase} />}
            {tab === "query" && <QueryPanel onOpen={openCase} />}
            {tab === "roles" && user.role === "super_admin" && <RoleManager onChange={refreshSummary} />}
            {tab === "forms" && user.role === "super_admin" && <FormEditor />}
            {tab === "templates" && user.role === "super_admin" && <TemplateEditor />}
            {tab === "sessions" && user.role === "super_admin" && <LiveSessions />}
            {tab === "mail" && user.role === "super_admin" && <MailConfig />}
            {tab === "evaluation" && <Evaluation readOnly={user.role === "board"}
              openTarget={notifyTarget?.tab === "evaluation" ? notifyTarget : null}
              onConsumeTarget={() => setNotifyTarget(null)} />}
            {tab === "monitoring" && <Monitoring readOnly={user.role === "board"}
              openTarget={notifyTarget?.tab === "monitoring" ? notifyTarget : null}
              onConsumeTarget={() => setNotifyTarget(null)} />}
            {tab === "finance" && <Finance readOnly={user.role === "board"}
              openTarget={notifyTarget?.tab === "finance" ? notifyTarget : null}
              onConsumeTarget={() => setNotifyTarget(null)} />}
            {tab === "board" && <Board />}
            {tab === "projects" && <Projects role={user.role}
              openTarget={notifyTarget?.tab === "projects" ? notifyTarget : null}
              onConsumeTarget={() => setNotifyTarget(null)} />}
          </ErrorBoundary>
        </div>
      </div>
    </div>
  );
}
