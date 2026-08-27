import React from "react";
import { api, useAsync, useSort, SortTh } from "../../ui.jsx";
import { ProjectDetail } from "./Projects.jsx";

export default function Board() {
  const [tab, setTab] = React.useState("overview");
  return (
    <>
      <h1 className="page-title">Board Oversight</h1>
      <div className="seg" style={{ marginBottom: 16 }}>
        <button className={"seg-btn" + (tab === "overview" ? " active" : "")} onClick={() => setTab("overview")}>Overview</button>
        <button className={"seg-btn" + (tab === "bids" ? " active" : "")} onClick={() => setTab("bids")}>Bids</button>
      </div>
      {tab === "overview" ? <Overview /> : <Bids />}
    </>
  );
}

function Overview() {
  const [tick, setTick] = React.useState(0);
  const { data, loading } = useAsync(() => api.get("/api/board/overview"), [tick]);
  const [f, setF] = React.useState({ project_id: "", title: "", explanation: "", severity: "medium" });
  const [msg, setMsg] = React.useState(null);
  const [openPid, setOpenPid] = React.useState(null);
  const projects = data?.projects || [];
  const { sorted, sort, toggle } = useSort(projects, "open_flags", "desc");

  const raise = async () => {
    setMsg(null);
    try { await api.post("/api/board/flag", { ...f, project_id: Number(f.project_id) });
      setMsg("Flag raised."); setF({ project_id: "", title: "", explanation: "", severity: "medium" }); setTick((t) => t + 1); }
    catch (e) { setMsg(String(e.message || e)); }
  };

  if (openPid) return <ProjectDetail key={openPid} pid={openPid} onBack={() => setOpenPid(null)} />;
  if (loading) return <p className="mut">Loading…</p>;
  return (
    <>
      <div style={{ display: "flex", gap: 12, marginBottom: 16 }}>
        <Stat label="Projects" value={projects.length} />
        <Stat label="Pending proposals" value={data.pending_proposals} />
        <Stat label="Open bids" value={data.open_bids} />
      </div>
      <table className="table">
        <thead><tr>
          <SortTh sortKey="code" sort={sort} toggle={toggle} numeric={false}>Project</SortTh>
          <SortTh sortKey="status" sort={sort} toggle={toggle} numeric={false}>Status</SortTh>
          <SortTh sortKey="total_budget" sort={sort} toggle={toggle}>Budget</SortTh>
          <SortTh sortKey="open_flags" sort={sort} toggle={toggle}>Open flags</SortTh>
          <th></th>
        </tr></thead>
        <tbody>
          {sorted.map((p) => (
            <tr key={p.id}>
              <td><b>{p.code}</b> {p.name}</td>
              <td><span className={"stamp " + (p.status === "closed" ? "plain" : "ok")}>{p.status}</span></td>
              <td className="num">${(p.total_budget || 0).toLocaleString()}</td>
              <td className="num">{p.open_flags > 0 ? <span className="stamp high">{p.open_flags}</span> : "—"}</td>
              <td style={{ whiteSpace: "nowrap" }}>
                <button className="btn xs" onClick={() => setOpenPid(p.id)}>Open</button>
                <button className="btn xs" style={{ marginLeft: 6 }}
                  onClick={() => { setF((s) => ({ ...s, project_id: String(p.id) })); document.getElementById("board-flag-form")?.scrollIntoView({ behavior: "smooth" }); }}>
                  Flag</button>
              </td>
            </tr>
          ))}
          {!sorted.length && <tr><td colSpan={5} className="empty">No projects.</td></tr>}
        </tbody>
      </table>
      <div className="panel" id="board-flag-form" style={{ marginTop: 16 }}>
        <h3 className="sec-title">Raise a flag</h3>
        <div className="field-grid">
          <label className="fld"><span className="fld-lbl">Project</span>
            <select className="inp" value={f.project_id} onChange={(e) => setF({ ...f, project_id: e.target.value })}>
              <option value="">Select a project…</option>
              {projects.map((p) => <option key={p.id} value={p.id}>{p.code} — {p.name}</option>)}
            </select></label>
          <label className="fld"><span className="fld-lbl">Severity</span>
            <select className="inp" value={f.severity} onChange={(e) => setF({ ...f, severity: e.target.value })}>
              <option value="low">low</option><option value="medium">medium</option><option value="high">high</option></select></label>
        </div>
        <label className="fld"><span className="fld-lbl">Title</span>
          <input className="inp" value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} /></label>
        <label className="fld"><span className="fld-lbl">Explanation</span>
          <input className="inp" value={f.explanation} onChange={(e) => setF({ ...f, explanation: e.target.value })} /></label>
        <button className="btn primary" onClick={raise} disabled={!f.project_id || !f.title}>Raise flag</button>
        {msg && <div className="note ok">{msg}</div>}
      </div>
    </>
  );
}

function Stat({ label, value }) {
  return (
    <div className="panel" style={{ flex: 1, textAlign: "center" }}>
      <div style={{ fontSize: 26, fontWeight: 700 }}>{value}</div>
      <div className="small mut">{label}</div>
    </div>
  );
}

function Bids() {
  const [tick, setTick] = React.useState(0);
  const { data, loading } = useAsync(() => api.get("/api/bids/offers"), [tick]);
  const [b, setB] = React.useState({ title: "", summary: "", budget_ceiling: "", deadline: "" });
  const [msg, setMsg] = React.useState(null);
  const post = async () => {
    setMsg(null);
    try { await api.post("/api/bids", { ...b, budget_ceiling: Number(b.budget_ceiling) || null, deadline: b.deadline || null });
      setMsg("Bid posted — all applicants notified."); setB({ title: "", summary: "", budget_ceiling: "", deadline: "" }); setTick((t) => t + 1); }
    catch (e) { setMsg(String(e.message || e)); }
  };
  const stageStamp = (status) => {
    const kind = status === "approved" ? "ok" : status === "rejected" ? "high"
      : status === "submitted" ? "plain" : "accent";
    return kind;
  };
  return (
    <>
      <div className="panel" style={{ marginBottom: 16 }}>
        <h3 className="sec-title">Post an open bid</h3>
        <label className="fld"><span className="fld-lbl">Title</span>
          <input className="inp" value={b.title} onChange={(e) => setB({ ...b, title: e.target.value })} /></label>
        <label className="fld"><span className="fld-lbl">Summary</span>
          <input className="inp" value={b.summary} onChange={(e) => setB({ ...b, summary: e.target.value })} /></label>
        <div className="field-grid">
          <label className="fld"><span className="fld-lbl">Budget ceiling</span>
            <input className="inp" type="number" value={b.budget_ceiling} onChange={(e) => setB({ ...b, budget_ceiling: e.target.value })} /></label>
          <label className="fld"><span className="fld-lbl">Deadline</span>
            <input className="inp" type="date" value={b.deadline} onChange={(e) => setB({ ...b, deadline: e.target.value })} /></label>
        </div>
        <button className="btn primary" onClick={post} disabled={!b.title}>Post bid</button>
        {msg && <div className="note ok">{msg}</div>}
      </div>

      <h3 className="sec-title">Bids &amp; offers</h3>
      {loading ? <p className="mut">Loading…</p> : (
        <>
          {(data || []).map((bid) => (
            <div key={bid.id} className="panel" style={{ marginBottom: 14 }}>
              <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                <b>{bid.title}</b>
                <span className={"stamp " + (bid.status === "open" ? "ok" : "plain")}>{bid.status}</span>
                <span className="small mut" style={{ marginLeft: "auto" }}>
                  {bid.offer_count} offer{bid.offer_count === 1 ? "" : "s"}
                  {bid.budget_ceiling ? ` · ceiling $${bid.budget_ceiling.toLocaleString()}` : ""}
                </span>
              </div>
              {bid.summary && <div className="small mut" style={{ marginTop: 2 }}>{bid.summary}</div>}
              {bid.offers.length > 0 ? (
                <table className="table" style={{ marginTop: 10 }}>
                  <thead><tr><th>Applicant</th><th>Offer</th><th>Price</th><th>Approval stage</th></tr></thead>
                  <tbody>
                    {bid.offers.map((o) => (
                      <tr key={o.id}>
                        <td>{o.applicant || "—"}</td>
                        <td>{o.title}</td>
                        <td className="num">{o.requested_budget ? "$" + o.requested_budget.toLocaleString() : "—"}</td>
                        <td><span className={"stamp " + stageStamp(o.status)}>{o.stage}</span></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              ) : <div className="small mut" style={{ marginTop: 8 }}>No offers yet.</div>}
            </div>
          ))}
          {!data?.length && <div className="empty">No bids posted yet.</div>}
        </>
      )}
    </>
  );
}
