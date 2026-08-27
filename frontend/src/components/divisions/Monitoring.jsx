import React from "react";
import { api, useAsync, useSort, SortTh } from "../../ui.jsx";
import { ProjectDetail } from "./Projects.jsx";

export default function Monitoring({ readOnly = false, openTarget, onConsumeTarget }) {
  const [tab, setTab] = React.useState("flagged");
  React.useEffect(() => {
    if (openTarget?.kind === "upload") setTab("uploads");
  }, [openTarget]);
  return (
    <>
      <h1 className="page-title">Monitoring Division{readOnly && <span className="stamp plain" style={{ marginLeft: 10, verticalAlign: "middle" }}>read-only</span>}</h1>
      <div className="seg" style={{ marginBottom: 16 }}>
        <button className={"seg-btn" + (tab === "flagged" ? " active" : "")} onClick={() => setTab("flagged")}>Flagged Projects</button>
        <button className={"seg-btn" + (tab === "uploads" ? " active" : "")} onClick={() => setTab("uploads")}>Progress Uploads</button>
      </div>
      {tab === "flagged" ? <FlaggedProjects /> : (
        <UploadQueue readOnly={readOnly}
          openUploadId={openTarget?.kind === "upload" ? openTarget.id : null}
          onConsumeTarget={onConsumeTarget} />
      )}
    </>
  );
}

// Projects that currently carry open/escalated flags — the monitoring worklist.
function FlaggedProjects() {
  const { data, loading } = useAsync(() => api.get("/api/projects-overview?flagged_only=true"), []);
  const [open, setOpen] = React.useState(null);
  const rows = data?.projects || [];
  const { sorted, sort, toggle } = useSort(rows, "open_flags", "desc");

  if (open) return <ProjectDetail key={open} pid={open} onBack={() => setOpen(null)} />;
  if (loading) return <p className="mut">Loading…</p>;
  return (
    <table className="table">
      <thead><tr>
        <SortTh sortKey="code" sort={sort} toggle={toggle} numeric={false}>Project</SortTh>
        <SortTh sortKey="status" sort={sort} toggle={toggle} numeric={false}>Status</SortTh>
        <SortTh sortKey="open_flags" sort={sort} toggle={toggle}>Open flags</SortTh>
        <SortTh sortKey="escalated_flags" sort={sort} toggle={toggle}>Escalated</SortTh>
        <th></th>
      </tr></thead>
      <tbody>
        {sorted.map((p) => (
          <tr key={p.id}>
            <td><b>{p.code}</b> {p.name}</td>
            <td><span className={"stamp " + (p.status === "closed" ? "plain" : "ok")}>{p.status}</span></td>
            <td className="num">{p.open_flags > 0 ? <span className="stamp high">{p.open_flags}</span> : "—"}</td>
            <td className="num">{p.escalated_flags > 0 ? <span className="stamp medium">{p.escalated_flags}</span> : "—"}</td>
            <td><button className="btn xs" onClick={() => setOpen(p.id)}>Open</button></td>
          </tr>
        ))}
        {!sorted.length && <tr><td colSpan={5} className="empty">No flagged projects right now.</td></tr>}
      </tbody>
    </table>
  );
}

function UploadQueue({ readOnly = false, openUploadId, onConsumeTarget }) {
  const [tick, setTick] = React.useState(0);
  const { data, loading } = useAsync(() => api.get("/api/monitoring/queue?status=all"), [tick]);
  const [open, setOpen] = React.useState(null);
  const reload = () => setTick((t) => t + 1);
  const { sorted, sort, toggle } = useSort(data, "created_at", "desc");

  // Notification click hands us just an id -- find the matching row once the
  // queue has loaded and open it the same way clicking "Review" would.
  React.useEffect(() => {
    if (!openUploadId || !data?.length) return;
    const match = data.find((u) => String(u.id) === String(openUploadId));
    if (match) setOpen(match);
    onConsumeTarget?.();
  }, [openUploadId, data]); // eslint-disable-line

  if (open) return <UploadReview key={open.id} up={open} readOnly={readOnly} onBack={() => { setOpen(null); reload(); }} />;

  return (
    <>
      {loading ? <p className="mut">Loading…</p> : (
        <table className="table">
          <thead><tr>
            <SortTh sortKey="project_code" sort={sort} toggle={toggle} numeric={false}>Project</SortTh>
            <SortTh sortKey="period_label" sort={sort} toggle={toggle} numeric={false}>Period</SortTh>
            <SortTh sortKey="status" sort={sort} toggle={toggle} numeric={false}>Status</SortTh>
            <SortTh sortKey="flag_count" sort={sort} toggle={toggle}>Flags</SortTh>
            <th></th>
          </tr></thead>
          <tbody>
            {sorted?.map((u) => (
              <tr key={u.id}>
                <td><b>{u.project_code}</b><div className="small mut">{u.project_name}</div></td>
                <td>{u.period_label}</td>
                <td><span className={"stamp " + (u.status === "flagged" ? "high" : u.status === "reviewed" ? "ok" : "plain")}>{u.status}</span></td>
                <td className="num">{u.flag_count}</td>
                <td><button className="btn xs" onClick={() => setOpen(u)}>{readOnly ? "View" : "Review"}</button></td>
              </tr>
            ))}
            {!sorted?.length && <tr><td colSpan={5} className="empty">No uploads to review.</td></tr>}
          </tbody>
        </table>
      )}
    </>
  );
}

function UploadReview({ up, onBack, readOnly = false }) {
  const [flags, setFlags] = React.useState(null);
  const [note, setNote] = React.useState({});
  const [msg, setMsg] = React.useState(null);

  const loadFlags = React.useCallback(() => {
    api.get(`/api/monitoring/uploads/${up.id}/flags`).then(setFlags);
  }, [up.id]);
  React.useEffect(() => { loadFlags(); }, [loadFlags]);

  const runChecks = async () => {
    setMsg(null);
    try {
      const r = await api.post(`/api/monitoring/uploads/${up.id}/run-checks`);
      setMsg(`Checks complete: ${r.financial_flags} financial, ${r.performance_flags} performance flags.`);
      loadFlags();
    } catch (e) { setMsg(String(e.message || e)); }
  };
  const act = async (fid, kind) => {
    await api.post(`/api/monitoring/flags/${fid}/${kind}`, { note: note[fid] || "" });
    loadFlags();
  };

  return (
    <div className="panel">
      <button className="btn" style={{ marginBottom: 12 }} onClick={onBack}>← Back</button>
      <h2 className="sec-title">{up.project_code} — {up.period_label}</h2>
      <p>{up.narrative}</p>
      {!readOnly && <button className="btn primary" onClick={runChecks} style={{ margin: "8px 0" }}>Run AI checks</button>}
      {msg && <div className="note ok">{msg}</div>}

      <h3 className="sec-title" style={{ marginTop: 14 }}>Flags</h3>
      {flags == null ? <p className="mut">…</p> : !flags.length ? <div className="empty">No flags.</div> : flags.map((f) => (
        <div key={f.id} style={{ border: "1px solid var(--hairline)", borderRadius: 8, padding: 12, marginBottom: 10 }}>
          <span className={"stamp " + f.severity}>{f.severity}</span>
          <span className="small mut" style={{ marginLeft: 8 }}>{f.source}/{f.detector}</span>
          <div><b>{f.title}</b></div>
          <p className="small">{f.explanation}</p>
          {(f.status === "open" && !readOnly) ? (
            <>
              <input className="inp" placeholder="Note" value={note[f.id] || ""}
                onChange={(e) => setNote((m) => ({ ...m, [f.id]: e.target.value }))} style={{ marginBottom: 8 }} />
              <div style={{ display: "flex", gap: 8 }}>
                <button className="btn xs primary" onClick={() => act(f.id, "escalate")}>Escalate to evaluation</button>
                <button className="btn xs" onClick={() => act(f.id, "dismiss")}>Dismiss</button>
              </div>
            </>
          ) : <span className="stamp plain">{f.status}</span>}
        </div>
      ))}
    </div>
  );
}
