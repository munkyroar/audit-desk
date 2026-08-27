import React from "react";
import { api, money } from "../ui.js";

// Two-step upload: precheck (parse without saving) → user confirms → commit.
export default function UploadPanel({ onSubmitted }) {
  const [projectId, setProjectId] = React.useState("");
  const [quarter, setQuarter] = React.useState("");
  const [periodStart, setPeriodStart] = React.useState("");
  const [periodEnd, setPeriodEnd] = React.useState("");
  const [submittedAt, setSubmittedAt] = React.useState(new Date().toISOString().slice(0, 10));
  const [report, setReport] = React.useState(null);
  const [invoices, setInvoices] = React.useState([]);
  const [preview, setPreview] = React.useState(null);
  const [state, setState] = React.useState({});

  const baseForm = () => {
    const fd = new FormData();
    fd.append("project_id", projectId);
    fd.append("quarter", quarter);
    if (report) fd.append("utilization_report", report);
    invoices.forEach((f) => fd.append("invoices", f));
    return fd;
  };

  const runPrecheck = async () => {
    setState({ busy: true }); setPreview(null);
    try {
      const r = await api.upload("/api/portal/submissions/precheck", baseForm());
      setPreview(r); setState({});
    } catch (e) { setState({ err: e.message }); }
  };

  const confirmSubmit = async () => {
    setState({ busy: true });
    try {
      const fd = baseForm();
      fd.append("period_start", periodStart);
      fd.append("period_end", periodEnd);
      fd.append("submitted_at", submittedAt);
      fd.append("confirm", "true");
      const r = await api.upload("/api/portal/submissions/upload", fd);
      setState({ ok: `Submitted. Risk band: ${r.submission?.risk_band ?? "—"}.` });
      setPreview(null); setReport(null); setInvoices([]);
      onSubmitted && onSubmitted();
    } catch (e) { setState({ err: e.message }); }
  };

  const canPrecheck = projectId && quarter && report;

  return (
    <div className="card">
      <h2 style={{ marginTop: 0 }}>Submit documents</h2>
      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 14 }}>
        <label className="fld"><span className="fld-lbl">Project ID <span className="req">*</span></span>
          <input className="inp" value={projectId} onChange={(e) => setProjectId(e.target.value)} placeholder="e.g. 1" /></label>
        <label className="fld"><span className="fld-lbl">Quarter <span className="req">*</span></span>
          <input className="inp" value={quarter} onChange={(e) => setQuarter(e.target.value)} placeholder="2025Q3" /></label>
        <label className="fld"><span className="fld-lbl">Period start</span>
          <input className="inp" type="date" value={periodStart} onChange={(e) => setPeriodStart(e.target.value)} /></label>
        <label className="fld"><span className="fld-lbl">Period end</span>
          <input className="inp" type="date" value={periodEnd} onChange={(e) => setPeriodEnd(e.target.value)} /></label>
      </div>

      <label className="fld">
        <span className="fld-lbl">Utilization report (.xlsx) <span className="req">*</span></span>
        <input className="inp" type="file" accept=".xlsx,.xlsm"
          onChange={(e) => setReport(e.target.files[0] || null)} />
      </label>
      <label className="fld">
        <span className="fld-lbl">Supporting invoices (PDF, optional)</span>
        <input className="inp" type="file" accept=".pdf" multiple
          onChange={(e) => setInvoices(Array.from(e.target.files))} />
      </label>

      {!preview && (
        <button className="btn primary" style={{ width: "auto" }} disabled={!canPrecheck || state.busy}
          onClick={runPrecheck}>{state.busy ? "Checking…" : "Check submission"}</button>
      )}

      {preview && (
        <div className="precheck">
          <h3>Confirm before submitting</h3>
          <div className="grid">
            <div className="stat"><div className="v">{preview.line_items}</div><div className="l">Line items</div></div>
            <div className="stat"><div className="v">{money(preview.total_amount)}</div><div className="l">Total</div></div>
            <div className="stat"><div className="v">{preview.invoice_pdfs}</div><div className="l">Invoices</div></div>
            <div className="stat"><div className="v">{preview.project.code}</div><div className="l">Project</div></div>
          </div>
          <p className="small mut" style={{ marginTop: 12 }}>
            {preview.project.name} · {preview.quarter}. If these figures look right, submit.
          </p>
          <div style={{ display: "flex", gap: 10, marginTop: 8 }}>
            <button className="btn sm" onClick={() => setPreview(null)}>Back</button>
            <button className="btn primary sm" style={{ width: "auto" }} disabled={state.busy}
              onClick={confirmSubmit}>{state.busy ? "Submitting…" : "Confirm & submit"}</button>
          </div>
        </div>
      )}

      {state.err && <div className="note err">{state.err}</div>}
      {state.ok && <div className="note ok">{state.ok}</div>}
    </div>
  );
}
