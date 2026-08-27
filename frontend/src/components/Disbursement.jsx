import React from "react";
import { api, pct, Stamp, useAsync } from "../ui.jsx";

export default function Disbursement({ onOpen }) {
  const { data: projects } = useAsync(() => api.get("/api/projects"), []);
  const [pid, setPid] = React.useState("");
  const [result, setResult] = React.useState(null);
  const [busy, setBusy] = React.useState(false);

  const run = async () => {
    if (!pid) return;
    setBusy(true);
    try { setResult(await api.post(`/api/projects/${pid}/disbursement-check`)); }
    finally { setBusy(false); }
  };

  return (
    <>
      <h1 className="page-title">Pre-disbursement check</h1>
      <p className="page-sub">
        Before releasing the next tranche: utilization of released funds, unresolved
        high-severity flags, and reporting punctuality. The result is advisory — the
        finance officer makes the final call.
      </p>
      <div className="btn-row" style={{ marginBottom: 18 }}>
        <select className="inp" value={pid} onChange={(e) => { setPid(e.target.value); setResult(null); }}
          aria-label="Project" style={{ width: 320 }}>
          <option value="">Choose a project…</option>
          {(projects || []).map((p) => (
            <option key={p.id} value={p.id}>
              {p.code} — {p.name} ({p.open_flags} open flags)
            </option>
          ))}
        </select>
        <button className="btn primary" onClick={run} disabled={!pid || busy}>
          {busy ? "Checking…" : "Run readiness check"}
        </button>
      </div>

      {result && (
        <>
          <div className={`verdict ${result.recommendation}`}>
            <span className="light" aria-hidden="true" />
            <div>
              <h3>{result.recommendation === "green" ? "Clear to disburse"
                : result.recommendation === "amber" ? "Disburse with conditions"
                : "Hold disbursement"}</h3>
              <ul className="reasons">
                {result.reasons.map((r, i) => <li key={i}>{r}</li>)}
              </ul>
            </div>
          </div>

          <div className="card section-gap">
            <h3 className="page-title">Checks</h3>
            <dl className="kv">
              <dt>Utilization of released funds</dt>
              <dd className="num">
                {pct(result.checks.utilization.value_pct)} (min {result.checks.utilization.required_pct}%)
                {" "}<Stamp kind={result.checks.utilization.pass ? "ok" : "high"}>
                  {result.checks.utilization.pass ? "pass" : "fail"}</Stamp>
              </dd>
            </dl>
            <p className="small mut" style={{ marginTop: -4, marginBottom: 8 }}>
              Reported spend as a share of the budget prorated to elapsed reporting quarters —
              not a share of the total budget. Values above 100% mean the project has spent
              faster than its prorated schedule (expected for a fast-moving project, and still
              a "pass" since it clears the {result.checks.utilization.required_pct}% minimum);
              it does not by itself mean the total budget has been exceeded.
            </p>
            <dl className="kv">
              <dt>Unresolved high-severity flags</dt>
              <dd className="num">
                {result.checks.unresolved_high_flags.count}
                {" "}<Stamp kind={result.checks.unresolved_high_flags.pass ? "ok" : "high"}>
                  {result.checks.unresolved_high_flags.pass ? "pass" : "fail"}</Stamp>
              </dd>
              <dt>Reports on time</dt>
              <dd className="num">
                {result.checks.reports_on_time.pass ? "yes"
                  : `late: ${result.checks.reports_on_time.late_quarters.join(", ")}`}
                {" "}<Stamp kind={result.checks.reports_on_time.pass ? "ok" : "medium"}>
                  {result.checks.reports_on_time.pass ? "pass" : "fail"}</Stamp>
              </dd>
            </dl>
            {result.checks.unresolved_high_flags.flags?.length > 0 && (
              <>
                <div className="small mut" style={{ margin: "8px 0 4px" }}>
                  Resolve these before release:
                </div>
                {result.checks.unresolved_high_flags.flags.map((f) => (
                  <div className="btn-row" key={f.id} style={{ marginBottom: 6 }}>
                    <Stamp kind={f.severity}>{f.severity}</Stamp>
                    <span className="small">{f.title}</span>
                    {f.submission_id &&
                      <button className="btn" onClick={() => onOpen(f.submission_id)}>Open case</button>}
                  </div>
                ))}
              </>
            )}
          </div>
        </>
      )}
    </>
  );
}
