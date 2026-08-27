import React from "react";
import { api, money, fmtPKT } from "../ui.js";

export default function MyProjects({ openTarget, onConsumeTarget }) {
  const [projects, setProjects] = React.useState(null);
  const [open, setOpen] = React.useState(null);

  const load = React.useCallback(() => {
    api.get("/api/portal/my-projects").then(setProjects).catch(() => setProjects([]));
  }, []);
  React.useEffect(() => { load(); }, [load]);

  // A notification click hands us just a project id -- find the matching row
  // once the list has loaded and open it the same way clicking the card would.
  React.useEffect(() => {
    if (openTarget?.kind !== "project" || !projects?.length) return;
    const match = projects.find((p) => String(p.id) === String(openTarget.id));
    if (match) setOpen(match);
    onConsumeTarget?.();
  }, [openTarget, projects]); // eslint-disable-line

  if (open) return <ProjectWorkspace key={open.id} project={open} onBack={() => { setOpen(null); load(); }} />;
  if (projects == null) return <p className="mut">Loading…</p>;
  if (!projects.length) return <div className="empty">You don't have any approved projects yet.</div>;

  return (
    <div className="pcards">
      {projects.map((p) => (
        <div key={p.id} className="pcard">
          <div className="pcard-h">
            <b>{p.code}</b>
            <span className={"pill " + (p.status === "closed" ? "warn" : "ok")}>{p.status}</span>
          </div>
          <div className="pcard-title">{p.name}</div>
          <div className="mut small">Budget {money(p.total_budget)} · {p.objectives} objective(s)</div>
          <button className="btn sm primary" onClick={() => setOpen(p)}>
            Open project
          </button>
        </div>
      ))}
    </div>
  );
}

function ProjectWorkspace({ project, onBack }) {
  const [tab, setTab] = React.useState("objectives");
  return (
    <div>
      <button className="btn sm" onClick={onBack} style={{ marginBottom: 12 }}>← Back</button>
      <h3 style={{ margin: "0 0 4px" }}>{project.code} — {project.name}</h3>
      <div className="ptabs" style={{ marginBottom: 16 }}>
        {[["objectives", "Objectives"], ["finance", "Funding & Spending"], ["progress", "Submit progress"]].map(([k, l]) => (
          <button key={k} className={"ptab" + (tab === k ? " active" : "")} onClick={() => setTab(k)}>{l}</button>
        ))}
      </div>
      {tab === "objectives" && <Objectives project={project} />}
      {tab === "finance" && <FinancePlan project={project} />}
      {tab === "progress" && <SubmitProgress project={project} />}
    </div>
  );
}

/* Objectives: status, red flags, click-through detail */

function Objectives({ project }) {
  const [data, setData] = React.useState(null);
  const [detail, setDetail] = React.useState(null);
  const load = React.useCallback(() => {
    api.get(`/api/objectives/project/${project.id}`).then(setData).catch(() => setData({ objectives: [] }));
  }, [project.id]);
  React.useEffect(() => { load(); }, [load]);

  if (data == null) return <p className="mut">Loading…</p>;
  const objs = data.objectives || [];
  if (!objs.length) return <div className="empty">No objectives on this project yet.</div>;

  return (
    <div className="panel">
      <div className="mut small" style={{ marginBottom: 10 }}>
        Objectives you set on your proposal plus any set by the Board. Overdue ones are flagged —
        tap any objective to see its full progress and why it was flagged.
      </div>
      {objs.map((o) => {
        const done = o.status === "complete";
        return (
          <div key={o.id} className={"obj-row" + (o.flagged ? " flagged" : done ? " done" : "")}
            onClick={() => setDetail(o.id)}>
            <div style={{ flex: 1 }}>
              <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                <b>{o.title}</b>
                {done && <span className="pill ok">complete</span>}
                {o.flagged && <span className="pill high">flagged</span>}
                {!done && !o.flagged && <span className="pill warn">{o.status.replace(/_/g, " ")}</span>}
              </div>
              <div className="small mut">
                {o.scope === "proposal" ? "Your objective" : "Board objective"}
                {o.due_date ? ` · target ${o.due_date}` : ""}
              </div>
              {o.flagged && <div className="obj-reason">⚑ {o.flag_reason}</div>}
            </div>
            <div style={{ textAlign: "right" }}>
              <div className="pbar"><i style={{ width: `${o.progress_pct || 0}%` }} /></div>
              <div className="small mut" style={{ marginTop: 3 }}>{Math.round(o.progress_pct || 0)}%</div>
            </div>
          </div>
        );
      })}
      {detail && <ObjectiveDetail oid={detail} onClose={() => { setDetail(null); load(); }} />}
    </div>
  );
}

function ObjectiveDetail({ oid, onClose }) {
  const [d, setD] = React.useState(null);
  const [pct, setPct] = React.useState("");
  const [note, setNote] = React.useState("");
  const [busy, setBusy] = React.useState(false);
  const load = React.useCallback(() => {
    api.get(`/api/objectives/${oid}/detail`).then((x) => { setD(x); setPct(String(Math.round(x.progress_pct || 0))); }).catch(() => {});
  }, [oid]);
  React.useEffect(() => { load(); }, [load]);

  const report = async () => {
    setBusy(true);
    try {
      await api.post(`/api/objectives/${oid}/progress`, { progress_pct: Number(pct), note });
      setNote(""); load();
    } finally { setBusy(false); }
  };

  return (
    <div className="modal-back" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()}>
        {d == null ? <p className="mut">Loading…</p> : (
          <>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start" }}>
              <h3 style={{ margin: 0 }}>{d.title}</h3>
              <button className="btn sm" onClick={onClose}>Close</button>
            </div>
            <div className="small mut" style={{ marginTop: 4 }}>{d.description}</div>
            <div className="small" style={{ marginTop: 6 }}>
              Target date: {d.due_date || "—"} · Progress: {Math.round(d.progress_pct || 0)}% · Status: {d.status}
            </div>
            {d.flagged && (
              <div className="note" style={{ background: "var(--high-soft)", color: "var(--high)", border: "1px solid var(--high)" }}>
                ⚑ Flagged: {d.flag_reason}
              </div>
            )}

            <h4 style={{ margin: "16px 0 6px" }}>Progress history</h4>
            {!d.progress_history?.length ? <div className="empty">No updates recorded yet.</div> : (
              <div style={{ borderLeft: "2px solid var(--hairline)", paddingLeft: 14 }}>
                {d.progress_history.map((h, i) => (
                  <div key={i} style={{ marginBottom: 12, position: "relative" }}>
                    <div style={{ position: "absolute", left: -20, top: 4, width: 8, height: 8, borderRadius: 4, background: "var(--accent)" }} />
                    <div className="small mut">{fmtPKT(h.created_at)} · {h.reported_by}</div>
                    <div><b>{Math.round(h.progress_pct)}%</b>{h.note ? ` — ${h.note}` : ""}</div>
                  </div>
                ))}
              </div>
            )}

            {d.status !== "complete" && (
              <div style={{ borderTop: "1px solid var(--hairline)", marginTop: 14, paddingTop: 12 }}>
                <span className="fld-lbl">Report progress</span>
                <div style={{ display: "flex", gap: 8, alignItems: "flex-end", marginTop: 6 }}>
                  <label className="fld" style={{ margin: 0, width: 110 }}><span className="fld-lbl">% complete</span>
                    <input className="inp" type="number" min="0" max="100" value={pct} onChange={(e) => setPct(e.target.value)} /></label>
                  <label className="fld" style={{ margin: 0, flex: 1 }}><span className="fld-lbl">Note</span>
                    <input className="inp" value={note} onChange={(e) => setNote(e.target.value)} /></label>
                  <button className="btn primary" onClick={report} disabled={busy || pct === ""}>Save</button>
                </div>
              </div>
            )}
          </>
        )}
      </div>
    </div>
  );
}

/* Funding: phases -> categories, plus spending-sheet upload */

function FinancePlan({ project }) {
  const [plan, setPlan] = React.useState(null);
  const [spending, setSpending] = React.useState([]);
  const [phase, setPhase] = React.useState({ name: "", planned_amount: "" });
  const [cat, setCat] = React.useState({});
  const [file, setFile] = React.useState(null);
  const [msg, setMsg] = React.useState(null);
  const [busy, setBusy] = React.useState(false);

  const load = React.useCallback(() => {
    api.get(`/api/finance-plan/project/${project.id}`).then(setPlan).catch(() => setPlan(null));
    api.get(`/api/finance-plan/project/${project.id}/spending`).then(setSpending).catch(() => setSpending([]));
  }, [project.id]);
  React.useEffect(() => { load(); }, [load]);

  const addPhase = async () => {
    await api.post(`/api/finance-plan/project/${project.id}/phase`,
      { name: phase.name, planned_amount: Number(phase.planned_amount) || 0 });
    setPhase({ name: "", planned_amount: "" }); load();
  };
  const addCat = async (phaseId) => {
    const c = cat[phaseId] || {};
    await api.post(`/api/finance-plan/phase/${phaseId}/category`,
      { name: c.name, planned_amount: Number(c.planned_amount) || 0 });
    setCat((m) => ({ ...m, [phaseId]: {} })); load();
  };
  const setC = (pid, k, v) => setCat((m) => ({ ...m, [pid]: { ...(m[pid] || {}), [k]: v } }));

  const upload = async () => {
    if (!file) return;
    setBusy(true); setMsg(null);
    try {
      const fd = new FormData(); fd.append("sheet", file);
      const r = await api.upload(`/api/finance-plan/project/${project.id}/spending/upload`, fd);
      setMsg(`Ingested ${r.ingested} rows (${money(r.total)}). Columns read: ${r.columns.join(", ")}.`);
      setFile(null); load();
    } catch (e) { setMsg(String(e.message || e)); }
    finally { setBusy(false); }
  };

  if (plan == null) return <p className="mut">Loading…</p>;

  return (
    <div className="panel">
      <div className="small" style={{ marginBottom: 10 }}>
        <b>Budget:</b> {money(plan.total_budget)} · <b>Planned:</b> {money(plan.total_planned)} ·
        <b> Spent:</b> {money(plan.total_spent)} · <b>Unallocated:</b> {money(plan.unallocated)}
      </div>

      {plan.phases.map((ph) => (
        <div key={ph.id} className="pcard" style={{ marginBottom: 12 }}>
          <div className="pcard-h">
            <b>{ph.name}</b>
            <span className="small mut">{money(ph.spent)} / {money(ph.planned_amount)} ({ph.used_pct}%)</span>
          </div>
          <div className="pbar" style={{ width: "100%" }}><i style={{ width: `${Math.min(100, ph.used_pct)}%` }} /></div>
          <div style={{ marginTop: 10 }}>
            {ph.categories.map((c) => (
              <div key={c.id} className="plan-cat">
                <span>{c.name}</span>
                <span className="mut">{money(c.spent)} / {money(c.planned_amount)} ({c.used_pct}%)</span>
              </div>
            ))}
            {!ph.categories.length && <div className="small mut">No categories yet — split this phase below.</div>}
          </div>
          <div style={{ display: "flex", gap: 8, marginTop: 10 }}>
            <input className="inp" placeholder="category (HR, Tech…)" value={cat[ph.id]?.name || ""} onChange={(e) => setC(ph.id, "name", e.target.value)} />
            <input className="inp" type="number" placeholder="planned" style={{ maxWidth: 130 }} value={cat[ph.id]?.planned_amount || ""} onChange={(e) => setC(ph.id, "planned_amount", e.target.value)} />
            <button className="btn sm primary" onClick={() => addCat(ph.id)} disabled={!cat[ph.id]?.name}>+ Category</button>
          </div>
        </div>
      ))}

      <div style={{ display: "flex", gap: 8, alignItems: "flex-end", marginTop: 6 }}>
        <label className="fld" style={{ margin: 0, flex: 1 }}><span className="fld-lbl">New phase</span>
          <input className="inp" placeholder="e.g. Phase 1" value={phase.name} onChange={(e) => setPhase({ ...phase, name: e.target.value })} /></label>
        <label className="fld" style={{ margin: 0, width: 150 }}><span className="fld-lbl">Planned amount</span>
          <input className="inp" type="number" value={phase.planned_amount} onChange={(e) => setPhase({ ...phase, planned_amount: e.target.value })} /></label>
        <button className="btn primary" onClick={addPhase} disabled={!phase.name}>+ Phase</button>
      </div>

      <div style={{ borderTop: "1px solid var(--hairline)", marginTop: 16, paddingTop: 14 }}>
        <span className="fld-lbl">Upload spending detail (Excel)</span>
        <div className="mut small" style={{ marginBottom: 8 }}>
          Columns like Phase, Category, Description, Vendor, Amount, Date are read automatically and
          matched to the phases/categories above.
        </div>
        <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
          <input className="inp" type="file" accept=".xlsx,.xlsm" onChange={(e) => setFile(e.target.files[0])} />
          <button className="btn primary" onClick={upload} disabled={!file || busy}>{busy ? "Uploading…" : "Upload & ingest"}</button>
        </div>
        {msg && <div className="note">{msg}</div>}
      </div>

      {spending.length > 0 && (
        <div style={{ marginTop: 16 }}>
          <span className="fld-lbl">Recorded spending ({spending.length})</span>
          <table className="table" style={{ marginTop: 6 }}>
            <thead><tr><th>Date</th><th>Phase</th><th>Category</th><th>Description</th><th>Vendor</th><th>Amount</th></tr></thead>
            <tbody>
              {spending.map((s) => (
                <tr key={s.id}>
                  <td className="small">{s.spent_on || "—"}</td>
                  <td className="small">{s.phase_name || "—"}{!s.phase_id && s.phase_name ? " ⚠" : ""}</td>
                  <td className="small">{s.category_name || "—"}</td>
                  <td className="small">{s.description}</td>
                  <td className="small">{s.vendor}</td>
                  <td className="small">{money(s.amount)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <div className="small mut" style={{ marginTop: 4 }}>⚠ = phase/category label didn't match a defined phase; add it above and re-upload to attribute it.</div>
        </div>
      )}
    </div>
  );
}

/* Periodic progress upload */

function SubmitProgress({ project }) {
  const [objectives, setObjectives] = React.useState([]);
  const [period, setPeriod] = React.useState("");
  const [narrative, setNarrative] = React.useState("");
  const [ticks, setTicks] = React.useState({});
  const [xls, setXls] = React.useState(null);
  const [invoices, setInvoices] = React.useState([]);
  const [msg, setMsg] = React.useState(null);
  const [busy, setBusy] = React.useState(false);

  React.useEffect(() => {
    api.get(`/api/objectives/project/${project.id}`)
      .then((d) => setObjectives(d.objectives || [])).catch(() => {});
  }, [project.id]);

  const submit = async () => {
    setBusy(true); setMsg(null);
    try {
      const fd = new FormData();
      fd.append("period_label", period);
      fd.append("narrative", narrative);
      fd.append("objective_ticks", Object.keys(ticks).filter((k) => ticks[k]).join(","));
      if (xls) fd.append("utilization_report", xls);
      invoices.forEach((f) => fd.append("invoices", f));
      await api.upload(`/api/portal/projects/${project.id}/progress`, fd);
      setMsg("Progress submitted. Monitoring will review it.");
      setPeriod(""); setNarrative(""); setTicks({}); setXls(null); setInvoices([]);
    } catch (e) { setMsg(String(e.message || e)); }
    finally { setBusy(false); }
  };

  return (
    <div className="panel">
      <label className="fld"><span className="fld-lbl">Period label</span>
        <input className="inp" value={period} onChange={(e) => setPeriod(e.target.value)} placeholder="e.g. Month 3 / 2026-Q1" /></label>
      <label className="fld"><span className="fld-lbl">Performance narrative</span>
        <textarea className="inp" rows={4} value={narrative} onChange={(e) => setNarrative(e.target.value)} /></label>

      {objectives.length > 0 && (
        <div className="fld">
          <span className="fld-lbl">Objectives completed this period</span>
          {objectives.map((o) => (
            <label key={o.id} style={{ display: "flex", gap: 8, alignItems: "center", marginBottom: 4 }}>
              <input type="checkbox" checked={!!ticks[o.id]}
                onChange={(e) => setTicks((m) => ({ ...m, [o.id]: e.target.checked }))} />
              <span>{o.title}</span>
            </label>
          ))}
        </div>
      )}

      <label className="fld"><span className="fld-lbl">Utilization report (Excel, optional)</span>
        <input className="inp" type="file" accept=".xlsx,.xls" onChange={(e) => setXls(e.target.files[0])} /></label>
      <label className="fld"><span className="fld-lbl">Invoice PDFs (optional)</span>
        <input className="inp" type="file" accept=".pdf" multiple onChange={(e) => setInvoices([...e.target.files])} /></label>

      <button className="btn primary" onClick={submit} disabled={!period || busy}>
        {busy ? "Submitting…" : "Submit progress"}</button>
      {msg && <div className="note">{msg}</div>}
    </div>
  );
}
