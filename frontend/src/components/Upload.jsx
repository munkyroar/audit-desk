import React from "react";
import { api, useAsync } from "../ui.jsx";

export default function Upload({ onOpen }) {
  const { data: projects } = useAsync(() => api.get("/api/projects"), []);
  const [form, setForm] = React.useState({
    project_id: "", quarter: "", period_start: "", period_end: "", submitted_at: "",
  });
  const [xls, setXls] = React.useState(null);
  const [invFiles, setInvFiles] = React.useState([]);
  const [busy, setBusy] = React.useState(false);
  const [error, setError] = React.useState(null);

  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }));

  const submit = async (e) => {
    e.preventDefault();
    if (!form.project_id || !form.quarter || !xls) return;
    setBusy(true); setError(null);
    const fd = new FormData();
    Object.entries(form).forEach(([k, v]) => fd.append(k, v));
    fd.append("utilization_report", xls);
    invFiles.forEach((f) => fd.append("invoices", f));
    try {
      const r = await fetch("/api/submissions/upload", { method: "POST", body: fd, credentials: "same-origin" });
      if (!r.ok) throw new Error(await r.text());
      const sub = await r.json();
      onOpen(sub.id);
    } catch (err) {
      setError(String(err).slice(0, 300));
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <h1 className="page-title">Upload submission</h1>
      <div className="upload-center">
        <form onSubmit={submit} className="card upload-card">
          <div className="field-box">
            <label className="small mut">Project</label>
            <select className="inp" value={form.project_id} onChange={set("project_id")} required>
              <option value="">Choose a project…</option>
              {(projects || []).map((p) => <option key={p.id} value={p.id}>{p.code} — {p.name}</option>)}
            </select>
          </div>

          <div className="field-box">
            <label className="small mut">Quarter</label>
            <input className="inp" placeholder="e.g. 2025Q3" value={form.quarter} onChange={set("quarter")} required />
          </div>

          <div className="field-box">
            <label className="small mut">Reporting period</label>
            <div className="btn-row">
              <input className="inp" type="date" value={form.period_start} onChange={set("period_start")} required title="Period start" />
              <input className="inp" type="date" value={form.period_end} onChange={set("period_end")} required title="Period end" />
            </div>
          </div>

          <div className="field-box">
            <label className="small mut">Submitted on</label>
            <input className="inp" type="date" value={form.submitted_at} onChange={set("submitted_at")} required />
          </div>

          <div className="field-box">
            <label className="small mut">Utilization report (.xlsx)</label>
            <input className="inp" type="file" accept=".xlsx,.xlsm" onChange={(e) => setXls(e.target.files[0])} required />
          </div>

          <div className="field-box">
            <label className="small mut">Invoice PDFs (optional, select multiple)</label>
            <input className="inp" type="file" accept=".pdf" multiple onChange={(e) => setInvFiles([...e.target.files])} />
          </div>

          <button className="btn primary" disabled={busy}>{busy ? "Uploading & auditing…" : "Upload & audit"}</button>
          {error && <p className="small" style={{ color: "var(--high)" }}>{error}</p>}
        </form>
      </div>
    </>
  );
}
