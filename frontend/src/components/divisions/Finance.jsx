import React from "react";
import { api, useAsync, useSort, SortTh, fmtPKT } from "../../ui.jsx";

export default function Finance({ readOnly = false, openTarget, onConsumeTarget }) {
  const [tick, setTick] = React.useState(0);
  const { data, loading } = useAsync(() => api.get("/api/finance/projects"), [tick]);
  const [open, setOpen] = React.useState(null);
  const reload = () => setTick((t) => t + 1);
  const { sorted, sort, toggle } = useSort(data, "used_pct", "desc");

  // Notification click hands us a project id directly -- FinanceDetail fetches
  // by id on its own, so no need to wait for the project list to load first.
  React.useEffect(() => {
    if (openTarget?.kind !== "project") return;
    setOpen(openTarget.id);
    onConsumeTarget?.();
  }, [openTarget]); // eslint-disable-line

  if (open != null) return <FinanceDetail key={open} pid={open} readOnly={readOnly} onBack={() => { setOpen(null); reload(); }} />;

  return (
    <>
      <h1 className="page-title">Finance Division{readOnly && <span className="stamp plain" style={{ marginLeft: 10, verticalAlign: "middle" }}>read-only</span>}</h1>
      {loading ? <p className="mut">Loading…</p> : (
        <table className="table">
          <thead><tr>
            <SortTh sortKey="code" sort={sort} toggle={toggle} numeric={false}>Project</SortTh>
            <SortTh sortKey="total_budget" sort={sort} toggle={toggle}>Budget</SortTh>
            <SortTh sortKey="released" sort={sort} toggle={toggle}>Released</SortTh>
            <SortTh sortKey="used_pct" sort={sort} toggle={toggle}>Usage</SortTh>
            <SortTh sortKey="threshold_pct" sort={sort} toggle={toggle}>Threshold</SortTh>
            <th></th>
          </tr></thead>
          <tbody>
            {sorted?.map((p) => (
              <tr key={p.project_id}>
                <td><b>{p.code}</b></td>
                <td className="num">${p.total_budget.toLocaleString()}</td>
                <td className="num">${p.released.toLocaleString()}</td>
                <td style={{ minWidth: 150 }}><UsageBar pct={p.used_pct} threshold={p.threshold_pct} locked={p.locked} /></td>
                <td className="num">{p.threshold_pct}%{p.locked && <span className="stamp high" style={{ marginLeft: 6 }}>locked</span>}</td>
                <td><button className="btn xs" onClick={() => setOpen(p.project_id)}>{readOnly ? "View" : "Manage"}</button></td>
              </tr>
            ))}
            {!sorted?.length && <tr><td colSpan={6} className="empty">No active projects.</td></tr>}
          </tbody>
        </table>
      )}
    </>
  );
}

// Read-only visual bar (used in the list).
function UsageBar({ pct, threshold, locked }) {
  const capped = Math.min(100, pct);
  const over = pct >= threshold;
  const color = locked ? "var(--high)" : over ? "var(--medium)" : "var(--ok)";
  return (
    <div className="usagebar">
      <div className="usagebar-fill" style={{ width: capped + "%", background: color }} />
      <div className="usagebar-thresh" style={{ left: threshold + "%" }} title={`threshold ${threshold}%`} />
      <span className="usagebar-label">{pct.toFixed(0)}%</span>
    </div>
  );
}

// Interactive bar: drag the threshold marker to change it (plus the numeric input).
function DraggableBar({ usedPct, threshold, locked, onCommit }) {
  const ref = React.useRef(null);
  const [dragVal, setDragVal] = React.useState(null);       // live value while dragging
  const shown = dragVal != null ? dragVal : threshold;
  const capped = Math.min(100, usedPct);
  const over = usedPct >= shown;
  const color = locked ? "var(--high)" : over ? "var(--medium)" : "var(--ok)";

  const pctFromEvent = (clientX) => {
    const r = ref.current.getBoundingClientRect();
    return Math.round(Math.max(0, Math.min(100, ((clientX - r.left) / r.width) * 100)));
  };

  React.useEffect(() => {
    if (dragVal == null) return;
    const move = (e) => { const x = e.touches ? e.touches[0].clientX : e.clientX; setDragVal(pctFromEvent(x)); };
    const up = () => { setDragVal((v) => { if (v != null && v !== threshold) onCommit(v); return null; }); };
    window.addEventListener("mousemove", move);
    window.addEventListener("mouseup", up);
    window.addEventListener("touchmove", move, { passive: false });
    window.addEventListener("touchend", up);
    return () => {
      window.removeEventListener("mousemove", move);
      window.removeEventListener("mouseup", up);
      window.removeEventListener("touchmove", move);
      window.removeEventListener("touchend", up);
    };
  }, [dragVal, threshold, onCommit]);   // eslint-disable-line

  const start = (e) => {
    if (locked) return;
    const x = e.touches ? e.touches[0].clientX : e.clientX;
    setDragVal(pctFromEvent(x));
  };

  return (
    <div className={"usagebar big" + (dragVal != null ? " dragging" : "")} ref={ref}
      onMouseDown={start} onTouchStart={start}
      style={{ cursor: locked ? "not-allowed" : "ew-resize" }}>
      <div className="usagebar-fill" style={{ width: capped + "%", background: color }} />
      <div className={"usagebar-handle" + (locked ? " locked" : "")} style={{ left: shown + "%" }}>
        <span className="usagebar-handle-flag">{shown}%</span>
      </div>
      <span className="usagebar-label">{usedPct.toFixed(0)}% used</span>
    </div>
  );
}

function FinanceDetail({ pid, onBack, readOnly = false }) {
  const [tick, setTick] = React.useState(0);
  const { data, loading, error } = useAsync(() => api.get(`/api/finance/projects/${pid}`), [tick]);
  const [amount, setAmount] = React.useState("");
  const [note, setNote] = React.useState("");
  const [threshold, setThreshold] = React.useState("");
  const [msg, setMsg] = React.useState(null);
  const [tab, setTab] = React.useState("overview");
  const reload = () => setTick((t) => t + 1);
  const disbSort = useSort(data?.disbursements, "released_at", "desc");

  React.useEffect(() => { if (data) setThreshold(String(data.threshold_pct)); }, [data?.threshold_pct]);

  const disburse = async () => {
    setMsg(null);
    try { await api.post(`/api/finance/projects/${pid}/disburse`, { amount: Number(amount), note }); setAmount(""); setNote(""); reload(); }
    catch (e) { setMsg(String(e.message || e)); }
  };
  const setThr = async (value) => {
    setMsg(null);
    try { await api.put(`/api/finance/projects/${pid}/threshold`, { threshold_pct: Number(value) }); reload(); }
    catch (e) { setMsg(String(e.message || e)); }
  };

  if (loading) return <p className="mut">Loading…</p>;
  // The fetch can fail (network hiccup, rate limit, a transient 500) -- show a
  // recoverable message instead of dereferencing `data` and crashing the page.
  if (error || !data) {
    return (
      <div className="panel">
        <button className="btn" style={{ marginBottom: 12 }} onClick={onBack}>← Back</button>
        <div className="note err">Couldn't load this project's finance data.{error ? ` ${error}` : ""}</div>
        <button className="btn" style={{ marginTop: 10 }} onClick={reload}>Retry</button>
      </div>
    );
  }
  return (
    <div className="panel">
      <button className="btn" style={{ marginBottom: 12 }} onClick={onBack}>← Back</button>
      <h2 className="sec-title">{data.code}</h2>
      <p className="small"><b>Budget:</b> ${data.total_budget.toLocaleString()} ·
        <b> Released:</b> ${data.released.toLocaleString()} ·
        <b> Used:</b> {data.used_pct}%</p>

      <div style={{ margin: "16px 0" }}>
        {readOnly
          ? <UsageBar pct={data.used_pct} threshold={data.threshold_pct} locked={data.locked} />
          : <DraggableBar usedPct={data.used_pct} threshold={data.threshold_pct}
              locked={data.locked} onCommit={(v) => { setThreshold(String(v)); setThr(v); }} />}
      </div>

      {data.locked && <div className="note err">Bar is locked at {data.threshold_pct}%. Monitoring
        {data.mon_ok ? " ✓" : " ✗"} and Evaluation{data.eval_ok ? " ✓" : " ✗"} must both re-approve
        (from their portals) before the threshold can move or more funds release.</div>}

      <div className="seg" style={{ marginTop: 16, marginBottom: 16 }}>
        <button className={"seg-btn" + (tab === "overview" ? " active" : "")} onClick={() => setTab("overview")}>Overview</button>
        <button className={"seg-btn" + (tab === "history" ? " active" : "")} onClick={() => setTab("history")}>Disbursement History</button>
        <button className={"seg-btn" + (tab === "plan" ? " active" : "")} onClick={() => setTab("plan")}>Funding Plan</button>
        <button className={"seg-btn" + (tab === "spending" ? " active" : "")} onClick={() => setTab("spending")}>Spending</button>
      </div>

      {tab === "overview" && (
        readOnly ? (
          <div className="note">Board oversight view — disbursement actions are read-only here.</div>
        ) : (
          <>
            <div className="field-grid">
              <label className="fld"><span className="fld-lbl">Disburse amount</span>
                <input className="inp" type="number" value={amount} onChange={(e) => setAmount(e.target.value)} /></label>
              <label className="fld"><span className="fld-lbl">Note</span>
                <input className="inp" value={note} onChange={(e) => setNote(e.target.value)} /></label>
            </div>
            <button className="btn primary" onClick={disburse} disabled={!amount || data.locked}>Release disbursement</button>

            <div style={{ borderTop: "1px solid var(--hairline)", margin: "16px 0", paddingTop: 14 }}>
              <h3 className="sec-title">Move the usage threshold</h3>
              <p className="small mut" style={{ marginTop: -4 }}>Drag the bar above, or set an exact value here.</p>
              <div style={{ display: "flex", gap: 10, alignItems: "flex-end" }}>
                <label className="fld" style={{ margin: 0 }}><span className="fld-lbl">Threshold %</span>
                  <input className="inp" type="number" value={threshold} onChange={(e) => setThreshold(e.target.value)}
                    style={{ width: 120 }} /></label>
                <button className="btn" onClick={() => setThr(threshold)} disabled={!threshold || data.locked}>Update</button>
              </div>
            </div>
            {msg && <div className="note err">{msg}</div>}
          </>
        )
      )}

      {tab === "history" && (
        <>
          <h3 className="sec-title">Disbursement history</h3>
          <table className="table">
            <thead><tr>
              <SortTh sortKey="amount" sort={disbSort.sort} toggle={disbSort.toggle}>Amount</SortTh>
              <SortTh sortKey="note" sort={disbSort.sort} toggle={disbSort.toggle} numeric={false}>Note</SortTh>
              <SortTh sortKey="released_by" sort={disbSort.sort} toggle={disbSort.toggle} numeric={false}>By</SortTh>
              <SortTh sortKey="released_at" sort={disbSort.sort} toggle={disbSort.toggle} numeric={false}>When</SortTh>
            </tr></thead>
            <tbody>
              {disbSort.sorted?.map((d) => (
                <tr key={d.id}><td className="num">${d.amount.toLocaleString()}</td><td>{d.note}</td><td>{d.released_by}</td>
                  <td className="small mut">{fmtPKT(d.released_at)}</td></tr>
              ))}
              {!disbSort.sorted?.length && <tr><td colSpan={4} className="empty">None yet.</td></tr>}
            </tbody>
          </table>
        </>
      )}

      {tab === "plan" && <FundingPlanTab pid={pid} readOnly={readOnly} />}
      {tab === "spending" && <SpendingTab pid={pid} readOnly={readOnly} />}
    </div>
  );
}

// Phased + categorised funding: phases, categories, actual-vs-planned.
function FundingPlanTab({ pid, readOnly = false }) {
  const [tick, setTick] = React.useState(0);
  const { data: plan, loading, error } = useAsync(() => api.get(`/api/finance-plan/project/${pid}`), [tick]);
  const [phase, setPhase] = React.useState({ name: "", planned_amount: "" });
  const [cat, setCat] = React.useState({});
  const reload = () => setTick((t) => t + 1);

  const addPhase = async () => {
    await api.post(`/api/finance-plan/project/${pid}/phase`, { name: phase.name, planned_amount: Number(phase.planned_amount) || 0 });
    setPhase({ name: "", planned_amount: "" }); reload();
  };
  const addCat = async (phaseId) => {
    const c = cat[phaseId] || {};
    await api.post(`/api/finance-plan/phase/${phaseId}/category`, { name: c.name, planned_amount: Number(c.planned_amount) || 0 });
    setCat((m) => ({ ...m, [phaseId]: {} })); reload();
  };
  const setC = (p, k, v) => setCat((m) => ({ ...m, [p]: { ...(m[p] || {}), [k]: v } }));

  if (loading) return <p className="mut">Loading…</p>;
  if (error || !plan) {
    return (
      <div>
        <div className="note err">Couldn't load the funding plan.{error ? ` ${error}` : ""}</div>
        <button className="btn" style={{ marginTop: 8 }} onClick={reload}>Retry</button>
      </div>
    );
  }
  return (
    <div>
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
            {ph.categories.map((c) => (
              <div key={c.id} className="plan-cat">
                <span>{c.name}</span>
                <span className="mut">${c.spent.toLocaleString()} / ${c.planned_amount.toLocaleString()} ({c.used_pct}%)</span>
              </div>
            ))}
            {!ph.categories.length && <div className="small mut">No categories.</div>}
          </div>
          {!readOnly && (
            <div style={{ display: "flex", gap: 8, marginTop: 8 }}>
              <input className="inp" placeholder="category" value={cat[ph.id]?.name || ""} onChange={(e) => setC(ph.id, "name", e.target.value)} />
              <input className="inp" type="number" placeholder="planned" style={{ width: 120 }} value={cat[ph.id]?.planned_amount || ""} onChange={(e) => setC(ph.id, "planned_amount", e.target.value)} />
              <button className="btn xs primary" onClick={() => addCat(ph.id)} disabled={!cat[ph.id]?.name}>+ Category</button>
            </div>
          )}
        </div>
      ))}
      {!plan.phases.length && <div className="empty">No phases yet.</div>}
      {!readOnly && (
        <div style={{ display: "flex", gap: 8, alignItems: "flex-end", marginTop: 12 }}>
          <label className="fld" style={{ margin: 0, flex: 1 }}><span className="fld-lbl">New phase</span>
            <input className="inp" placeholder="Phase 1" value={phase.name} onChange={(e) => setPhase({ ...phase, name: e.target.value })} /></label>
          <label className="fld" style={{ margin: 0, width: 140 }}><span className="fld-lbl">Planned</span>
            <input className="inp" type="number" value={phase.planned_amount} onChange={(e) => setPhase({ ...phase, planned_amount: e.target.value })} /></label>
          <button className="btn primary" onClick={addPhase} disabled={!phase.name}>+ Phase</button>
        </div>
      )}
    </div>
  );
}

// Spending sheet ingest + the resulting spending history.
function SpendingTab({ pid, readOnly = false }) {
  const [tick, setTick] = React.useState(0);
  const { data: spending, loading } = useAsync(() => api.get(`/api/finance-plan/project/${pid}/spending`), [tick]);
  const [file, setFile] = React.useState(null);
  const [msg, setMsg] = React.useState(null);
  const reload = () => setTick((t) => t + 1);

  const upload = async () => {
    if (!file) return; setMsg(null);
    try {
      const fd = new FormData(); fd.append("sheet", file);
      const r = await api.upload(`/api/finance-plan/project/${pid}/spending/upload`, fd);
      setMsg(`Ingested ${r.ingested} rows ($${r.total.toLocaleString()}).`); setFile(null); reload();
    } catch (e) { setMsg(String(e.message || e)); }
  };

  return (
    <div>
      {!readOnly && (
        <div style={{ marginBottom: 14 }}>
          <span className="fld-lbl">Upload spending sheet (Excel)</span>
          <div style={{ display: "flex", gap: 8, alignItems: "center", marginTop: 6 }}>
            <input className="inp" type="file" accept=".xlsx,.xlsm" onChange={(e) => setFile(e.target.files[0])} />
            <button className="btn" onClick={upload} disabled={!file}>Upload &amp; ingest</button>
          </div>
          {msg && <div className="note ok" style={{ marginTop: 8 }}>{msg}</div>}
        </div>
      )}
      {loading ? <p className="mut">Loading…</p> : (
        spending?.length > 0 ? (
          <table className="table">
            <thead><tr><th>Date</th><th>Phase</th><th>Category</th><th>Description</th><th>Vendor</th><th>Amount</th></tr></thead>
            <tbody>
              {spending.map((s) => (
                <tr key={s.id}>
                  <td className="small">{s.spent_on || "—"}</td>
                  <td className="small">{s.phase_name || "—"}{!s.phase_id && s.phase_name ? " ⚠" : ""}</td>
                  <td className="small">{s.category_name || "—"}</td>
                  <td className="small">{s.description}</td>
                  <td className="small">{s.vendor}</td>
                  <td className="num">${(s.amount || 0).toLocaleString()}</td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : <div className="empty">No spending recorded yet.</div>
      )}
    </div>
  );
}
