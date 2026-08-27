import React from "react";
import { api, useAsync, useSort, SortTh, fmtPKT } from "../../ui.jsx";

// Staff view of all projects with drill-in to objectives/KPIs, timeline, close-out.
export default function Projects({ role, openTarget, onConsumeTarget }) {
  const { data, loading } = useAsync(() => api.get("/api/projects-overview"), []);
  const [open, setOpen] = React.useState(null);

  // projects-overview returns {projects:[...]} for every staff role
  const rows = (data?.projects || []).map((p) => ({
    id: p.id, code: p.code, name: p.name || "",
    status: p.status || "active", open_flags: p.open_flags ?? null,
    total_budget: p.total_budget ?? null,
  }));
  const { sorted, sort, toggle } = useSort(rows, "code", "asc");

  // Notification click hands us a project id directly -- ProjectDetail fetches
  // by id on its own, so no need to wait for the project list to load first.
  React.useEffect(() => {
    if (openTarget?.kind !== "project") return;
    setOpen(openTarget.id);
    onConsumeTarget?.();
  }, [openTarget]); // eslint-disable-line

  if (open) return <ProjectDetail key={open} pid={open} role={role} onBack={() => setOpen(null)} />;
  return (
    <>
      <h1 className="page-title">Projects</h1>
      {loading ? <p className="mut">Loading…</p> : (
        <table className="table">
          <thead><tr>
            <SortTh sortKey="code" sort={sort} toggle={toggle} numeric={false}>Project</SortTh>
            <SortTh sortKey="status" sort={sort} toggle={toggle} numeric={false}>Status</SortTh>
            {rows[0]?.total_budget != null && <SortTh sortKey="total_budget" sort={sort} toggle={toggle}>Budget</SortTh>}
            {rows[0]?.open_flags != null && <SortTh sortKey="open_flags" sort={sort} toggle={toggle}>Open flags</SortTh>}
            <th></th>
          </tr></thead>
          <tbody>
            {sorted.map((p) => (
              <tr key={p.id}>
                <td><b>{p.code}</b> {p.name}</td>
                <td><span className="stamp plain">{p.status}</span></td>
                {rows[0]?.total_budget != null && <td className="num">${(p.total_budget || 0).toLocaleString()}</td>}
                {rows[0]?.open_flags != null && <td className="num">{p.open_flags > 0 ? <span className="stamp high">{p.open_flags}</span> : "—"}</td>}
                <td><button className="btn xs" onClick={() => setOpen(p.id)}>Open</button></td>
              </tr>
            ))}
            {!sorted.length && <tr><td colSpan={5} className="empty">No projects.</td></tr>}
          </tbody>
        </table>
      )}
    </>
  );
}

export function ProjectDetail({ pid, role, onBack }) {
  // Finance only needs the money + schedule view; it doesn't handle objectives,
  // flags, or close-out. Everyone else gets the full set.
  const isFinance = role === "finance";
  const tabs = isFinance
    ? [["timeline", "Timeline"], ["funding", "Funding & Spending"]]
    : [["objectives", "Objectives"], ["flags", "Flags"], ["timeline", "Timeline"], ["closeout", "Closeout"]];
  const [tab, setTab] = React.useState(tabs[0][0]);
  return (
    <div>
      <button className="btn" style={{ marginBottom: 12 }} onClick={onBack}>← Back</button>
      <div className="seg" style={{ marginBottom: 16 }}>
        {tabs.map(([t, label]) => (
          <button key={t} className={"seg-btn" + (tab === t ? " active" : "")} onClick={() => setTab(t)}>
            {label}</button>
        ))}
      </div>
      {tab === "objectives" && <Objectives pid={pid} />}
      {tab === "flags" && <Flags pid={pid} />}
      {tab === "timeline" && <Timeline pid={pid} />}
      {tab === "funding" && <FinanceFunding pid={pid} />}
      {tab === "closeout" && <Closeout pid={pid} />}
    </div>
  );
}

// A compact money view for Finance inside Projects: budget, released, and the
// phased spending breakdown (read-only; full controls live in the Finance tab).
function FinanceFunding({ pid }) {
  const { data: plan, loading } = useAsync(() => api.get(`/api/finance-plan/project/${pid}`), []);
  const { data: spending } = useAsync(() => api.get(`/api/finance-plan/project/${pid}/spending`), []);
  if (loading) return <p className="mut">Loading…</p>;
  if (!plan) return <div className="empty">No funding plan yet.</div>;
  return (
    <div className="panel">
      <h3 className="sec-title">Funding &amp; spending</h3>
      <p className="small mut" style={{ marginTop: -6 }}>
        Budget ${plan.total_budget.toLocaleString()} · planned ${plan.total_planned.toLocaleString()} ·
        spent ${plan.total_spent.toLocaleString()} · unallocated ${plan.unallocated.toLocaleString()}
      </p>
      {plan.phases.map((ph) => (
        <div key={ph.id} className="panel" style={{ marginBottom: 12 }}>
          <div style={{ display: "flex", justifyContent: "space-between" }}>
            <b>{ph.name}</b>
            <span className="small mut">${ph.spent.toLocaleString()} / ${ph.planned_amount.toLocaleString()} ({ph.used_pct}%)</span>
          </div>
          <div className="usagebar" style={{ marginTop: 6 }}>
            <div className="usagebar-fill" style={{ width: `${Math.min(100, ph.used_pct)}%`,
              background: ph.used_pct > 100 ? "var(--high)" : "var(--ok)" }} />
          </div>
          <div style={{ marginTop: 8 }}>
            {ph.categories.map((cc) => (
              <div key={cc.id} className="plan-cat">
                <span>{cc.name}</span>
                <span className="mut">${cc.spent.toLocaleString()} / ${cc.planned_amount.toLocaleString()} ({cc.used_pct}%)</span>
              </div>
            ))}
            {!ph.categories.length && <div className="small mut">No categories.</div>}
          </div>
        </div>
      ))}
      {!plan.phases.length && <div className="empty">No phases defined yet.</div>}
      {spending?.length > 0 && (
        <table className="table" style={{ marginTop: 12 }}>
          <thead><tr><th>Date</th><th>Phase</th><th>Category</th><th>Description</th><th>Vendor</th><th>Amount</th></tr></thead>
          <tbody>
            {spending.map((s) => (
              <tr key={s.id}>
                <td className="small">{s.spent_on || "—"}</td>
                <td className="small">{s.phase_name || "—"}</td>
                <td className="small">{s.category_name || "—"}</td>
                <td className="small">{s.description}</td>
                <td className="small">{s.vendor}</td>
                <td className="num">${(s.amount || 0).toLocaleString()}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}

function Flags({ pid }) {
  const { data, loading } = useAsync(() => api.get(`/api/timeline/project/${pid}/flags`), []);
  const { sorted, sort, toggle } = useSort(data, "severity", "desc");
  if (loading) return <p className="mut">Loading…</p>;
  if (!data?.length) return <div className="empty">No flags on this project.</div>;
  const sevStamp = (s) => <span className={"stamp " + s}>{s}</span>;
  return (
    <table className="table">
      <thead><tr>
        <SortTh sortKey="severity" sort={sort} toggle={toggle} numeric={false}>Severity</SortTh>
        <SortTh sortKey="source" sort={sort} toggle={toggle} numeric={false}>Source</SortTh>
        <SortTh sortKey="title" sort={sort} toggle={toggle} numeric={false}>Finding</SortTh>
        <SortTh sortKey="status" sort={sort} toggle={toggle} numeric={false}>Status</SortTh>
      </tr></thead>
      <tbody>
        {sorted.map((f) => (
          <tr key={f.id}>
            <td>{sevStamp(f.severity)}</td>
            <td className="small mut">{f.source}/{f.detector}</td>
            <td><b>{f.title}</b><div className="small mut">{f.explanation}</div></td>
            <td><span className="stamp plain">{f.status}</span></td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function Objectives({ pid }) {
  const [tick, setTick] = React.useState(0);
  const { data, loading } = useAsync(() => api.get(`/api/objectives/project/${pid}`), [tick]);
  const [obj, setObj] = React.useState({ title: "", description: "", due_date: "" });
  const [kpi, setKpi] = React.useState({});
  const [detail, setDetail] = React.useState(null);
  const reload = () => setTick((t) => t + 1);

  const addObj = async () => {
    await api.post(`/api/objectives/project/${pid}`, { ...obj, due_date: obj.due_date || null, scope: "project" });
    setObj({ title: "", description: "", due_date: "" }); reload();
  };
  const addKpi = async (oid) => {
    const k = kpi[oid] || {};
    await api.post(`/api/objectives/${oid}/kpi`, {
      name: k.name, tangible_output: k.tangible_output || k.name, unit: k.unit || "",
      target_value: Number(k.target_value), due_date: k.due_date || null,
      budget_ceiling: Number(k.budget_ceiling) || null });
    setKpi((m) => ({ ...m, [oid]: {} })); reload();
  };
  const setK = (oid, field, v) => setKpi((m) => ({ ...m, [oid]: { ...(m[oid] || {}), [field]: v } }));

  if (loading) return <p className="mut">Loading…</p>;
  const statusColor = { met: "ok", on_track: "ok", at_risk: "medium", behind: "high" };
  return (
    <div>
      {data.objectives.map((o) => (
        <div key={o.id} className="panel" style={{ marginBottom: 14,
          borderLeft: o.flagged ? "3px solid var(--high)" : o.status === "complete" ? "3px solid var(--ok)" : undefined }}>
          <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
            <b>{o.title}</b>
            <span className={"stamp " + (o.status === "complete" ? "ok" : o.flagged ? "high" : "plain")}>{o.status}</span>
            {o.flagged && <span className="stamp high">flagged</span>}
            <span className="small mut">{o.scope === "proposal" ? "applicant-set" : "board-set"}</span>
            <button className="btn xs" style={{ marginLeft: "auto" }} onClick={() => setDetail(o.id)}>Details</button>
          </div>
          <div className="small mut">{o.description}
            {o.due_date ? ` · target ${o.due_date}` : ""} · {Math.round(o.progress_pct || 0)}% complete</div>
          {o.flagged && <div className="small" style={{ color: "var(--high)", marginTop: 4 }}>⚑ {o.flag_reason}</div>}
          <table className="table" style={{ marginTop: 10 }}>
            <thead><tr><th>KPI</th><th>Progress</th><th>Due</th><th>Budget</th><th>Status</th></tr></thead>
            <tbody>
              {o.kpis.map((k) => (
                <tr key={k.id}>
                  <td>{k.name}<div className="small mut">{k.tangible_output}</div></td>
                  <td>{k.current_value}/{k.target_value} {k.unit} ({k.progress_pct}%)</td>
                  <td className="small">{k.due_date || "—"}</td>
                  <td className="small">{k.budget_ceiling ? "$" + k.budget_ceiling.toLocaleString() : "—"}</td>
                  <td><span className={"stamp " + (statusColor[k.status] || "plain")}>{k.status}</span></td>
                </tr>
              ))}
              {!o.kpis.length && <tr><td colSpan={5} className="empty">No KPIs yet.</td></tr>}
            </tbody>
          </table>
          <div className="field-grid" style={{ marginTop: 10 }}>
            <input className="inp" placeholder="KPI name" value={kpi[o.id]?.name || ""} onChange={(e) => setK(o.id, "name", e.target.value)} />
            <input className="inp" placeholder="target #" type="number" value={kpi[o.id]?.target_value || ""} onChange={(e) => setK(o.id, "target_value", e.target.value)} />
            <input className="inp" placeholder="unit" value={kpi[o.id]?.unit || ""} onChange={(e) => setK(o.id, "unit", e.target.value)} />
            <input className="inp" type="date" value={kpi[o.id]?.due_date || ""} onChange={(e) => setK(o.id, "due_date", e.target.value)} />
          </div>
          <div style={{ display: "flex", gap: 8, marginTop: 8 }}>
            <input className="inp" placeholder="budget ceiling" type="number" value={kpi[o.id]?.budget_ceiling || ""} onChange={(e) => setK(o.id, "budget_ceiling", e.target.value)} style={{ maxWidth: 180 }} />
            <button className="btn xs primary" onClick={() => addKpi(o.id)} disabled={!kpi[o.id]?.name || !kpi[o.id]?.target_value}>+ KPI</button>
          </div>
        </div>
      ))}
      <div className="panel">
        <h3 className="sec-title">Add objective (Board)</h3>
        <div className="field-grid" style={{ gridTemplateColumns: "1.3fr 1.6fr 0.9fr" }}>
          <label className="fld"><span className="fld-lbl">Title</span>
            <input className="inp" value={obj.title} onChange={(e) => setObj({ ...obj, title: e.target.value })} /></label>
          <label className="fld"><span className="fld-lbl">Description</span>
            <input className="inp" value={obj.description} onChange={(e) => setObj({ ...obj, description: e.target.value })} /></label>
          <label className="fld"><span className="fld-lbl">Target date</span>
            <input className="inp" type="date" value={obj.due_date} onChange={(e) => setObj({ ...obj, due_date: e.target.value })} /></label>
        </div>
        <button className="btn primary" onClick={addObj} disabled={!obj.title}>Add objective</button>
      </div>
      {detail && <StaffObjectiveDetail oid={detail} onClose={() => { setDetail(null); reload(); }} />}
    </div>
  );
}

function StaffObjectiveDetail({ oid, onClose }) {
  const { data: d } = useAsync(() => api.get(`/api/objectives/${oid}/detail`), [oid]);
  return (
    <div className="modal-back" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()}>
        {!d ? <p className="mut">Loading…</p> : (
          <>
            <div style={{ display: "flex", justifyContent: "space-between" }}>
              <h3 style={{ margin: 0 }}>{d.title}</h3>
              <button className="btn xs" onClick={onClose}>Close</button>
            </div>
            <div className="small mut" style={{ marginTop: 4 }}>{d.description}</div>
            <div className="small" style={{ marginTop: 6 }}>Target: {d.due_date || "—"} · {Math.round(d.progress_pct || 0)}% · {d.status}</div>
            {d.flagged && <div className="note err" style={{ marginTop: 8 }}>⚑ {d.flag_reason}</div>}
            <h4 style={{ margin: "14px 0 6px" }}>Progress history</h4>
            {!d.progress_history?.length ? <div className="empty">No updates yet.</div> : (
              <div style={{ borderLeft: "2px solid var(--hairline)", paddingLeft: 14 }}>
                {d.progress_history.map((h, i) => (
                  <div key={i} style={{ marginBottom: 10 }}>
                    <div className="small mut">{fmtPKT(h.created_at)} · {h.reported_by}</div>
                    <div><b>{Math.round(h.progress_pct)}%</b>{h.note ? ` — ${h.note}` : ""}</div>
                  </div>
                ))}
              </div>
            )}
          </>
        )}
      </div>
    </div>
  );
}

function Timeline({ pid }) {
  const { data, loading } = useAsync(() => api.get(`/api/timeline/project/${pid}`), []);
  const { data: objData } = useAsync(() => api.get(`/api/objectives/project/${pid}`), []);
  if (loading) return <p className="mut">Loading…</p>;
  const objs = objData?.objectives || [];
  const done = objs.filter((o) => o.status === "complete").length;

  // colour the timeline node by event kind so milestones stand out
  const nodeColor = (kind) => {
    if (kind.startsWith("objective.flagged")) return "var(--high)";
    if (kind.includes("complete") || kind === "proposal.approved" || kind === "project.created") return "var(--ok)";
    if (kind.startsWith("disbursement") || kind.startsWith("spending")) return "var(--medium)";
    return "var(--accent)";
  };

  return (
    <div>
      {objs.length > 0 && (
        <div className="panel" style={{ marginBottom: 14 }}>
          <h3 className="sec-title">Objectives progress — {done}/{objs.length} complete</h3>
          <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
            {objs.map((o) => {
              const isDone = o.status === "complete";
              const kind = isDone ? "ok" : o.flagged ? "high" : "plain";
              return (
                <div key={o.id} style={{
                  border: "1px solid var(--hairline)", borderRadius: 8, padding: "8px 12px",
                  minWidth: 180, flex: "1 1 180px",
                  background: isDone ? "var(--ok-soft)" : o.flagged ? "var(--high-soft)" : "var(--surface)",
                  borderColor: isDone ? "var(--ok)" : o.flagged ? "var(--high)" : "var(--hairline)" }}>
                  <div style={{ display: "flex", justifyContent: "space-between", gap: 6, alignItems: "center" }}>
                    <b style={{ fontSize: 13 }}>{o.title}</b>
                    <span className={"stamp " + kind}>{isDone ? "✓ done" : o.flagged ? "flagged" : o.status}</span>
                  </div>
                  <div className="usagebar" style={{ marginTop: 6 }}>
                    <div className="usagebar-fill" style={{ width: `${Math.min(100, o.progress_pct || 0)}%`,
                      background: isDone ? "var(--ok)" : "var(--accent)" }} />
                    <span className="usagebar-label">{Math.round(o.progress_pct || 0)}%</span>
                  </div>
                  {o.due_date && <div className="small mut" style={{ marginTop: 4 }}>target {o.due_date}</div>}
                </div>
              );
            })}
          </div>
        </div>
      )}

      <div className="panel">
        <h3 className="sec-title">Project timeline</h3>
        {!data?.length ? <div className="empty">No events.</div> : (
          <div style={{ borderLeft: "2px solid var(--hairline)", paddingLeft: 16 }}>
            {data.map((e) => (
              <div key={e.id} style={{ marginBottom: 14, position: "relative" }}>
                <div style={{ position: "absolute", left: -21, top: 4, width: 8, height: 8, borderRadius: 4, background: nodeColor(e.kind) }} />
                <div className="small mut">{fmtPKT(e.created_at)} · {e.actor} ({e.actor_role})</div>
                <div><b>{e.summary}</b></div>
                <div className="small mut">{e.kind}</div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

function Closeout({ pid }) {
  const [tick, setTick] = React.useState(0);
  const { data, loading } = useAsync(() => api.get(`/api/closeout/project/${pid}/status`), [tick]);
  const [msg, setMsg] = React.useState(null);
  const reload = () => setTick((t) => t + 1);
  const clear = async () => { try { await api.post(`/api/closeout/project/${pid}/clear-funds`); reload(); } catch (e) { setMsg(String(e.message || e)); } };
  const close = async () => { try { await api.post(`/api/closeout/project/${pid}/close`); reload(); } catch (e) { setMsg(String(e.message || e)); } };
  if (loading) return <p className="mut">Loading…</p>;
  return (
    <div className="panel">
      <h3 className="sec-title">Close-out</h3>
      <p className="small"><b>Budget:</b> ${data.budget?.toLocaleString()} · <b>Released:</b> ${data.released?.toLocaleString()} ·
        <b> Remaining:</b> ${data.remaining?.toLocaleString()}</p>
      <p className="small"><b>Open flags:</b> {data.open_flags} · <b>Objectives complete:</b> {data.objectives_complete ? "yes" : "no"} ·
        <b> Funds cleared:</b> {data.funds_cleared ? "yes" : "no"}</p>
      <div style={{ display: "flex", gap: 10, margin: "10px 0" }}>
        <a className="btn" href={`/api/closeout/project/${pid}/final-report`} target="_blank" rel="noreferrer">Final report PDF</a>
        <a className="btn" href={`/api/closeout/project/${pid}/completion-letter`} target="_blank" rel="noreferrer">Completion letter PDF</a>
      </div>
      <div style={{ display: "flex", gap: 10 }}>
        <button className="btn" onClick={clear} disabled={data.funds_cleared}>Clear funds</button>
        <button className="btn primary" onClick={close} disabled={!data.funds_cleared || data.status === "closed"}>Close project</button>
      </div>
      {data.status === "closed" && <div className="note ok" style={{ marginTop: 10 }}>Project is closed.</div>}
      {msg && <div className="note err">{msg}</div>}
    </div>
  );
}
