import React from "react";
import { api, money, RiskMeter, SevStamp, Stamp, StatusStamp, useAsync } from "../ui.jsx";

function EvidenceScalar({ k, v }) {
  if (v == null || typeof v === "object") return null;
  return (
    <div><span className="mut">{k.replaceAll("_", " ")}:</span>{" "}
      <span className="num">{typeof v === "number" ? v.toLocaleString() : String(v)}</span></div>
  );
}

function MiniInvoices({ list }) {
  return (
    <table className="table">
      <thead><tr><th>Invoice</th><th>Vendor</th><th>Date</th><th>Amount</th><th>Document</th></tr></thead>
      <tbody>
        {list.map((i, k) => (
          <tr key={k}>
            <td className="code">{i.invoice_number}</td>
            <td>{i.vendor}{i.project ? <span className="mut small"> · {i.project}</span> : null}</td>
            <td className="num">{i.date}</td>
            <td className="num">{money(i.amount)}</td>
            <td>{i.invoice_id
              ? <a href={`/api/invoices/${i.invoice_id}/file`} target="_blank" rel="noreferrer">open PDF</a>
              : <span className="mut">—</span>}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function MiniExpenses({ list }) {
  return (
    <table className="table">
      <thead><tr><th>Workbook row</th><th>Category</th><th>Vendor</th><th>Date</th><th>Amount</th></tr></thead>
      <tbody>
        {list.map((e, k) => (
          <tr key={k}>
            <td className="code">{e.row_ref}</td>
            <td>{e.category}</td>
            <td>{e.vendor}</td>
            <td className="num">{e.date}</td>
            <td className="num">{money(e.amount)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function Evidence({ ev }) {
  if (!ev || !Object.keys(ev).length) return null;
  const invoices = ev.invoices || (ev.invoice ? [ev.invoice] : null);
  const expenses = ev.expenses || (ev.expense ? [ev.expense] : null);
  const scalars = Object.entries(ev).filter(([k]) =>
    !["invoices", "invoice", "expenses", "expense", "graph", "observed_pct",
      "expected_pct", "feature_z", "vendor_totals", "parent"].includes(k));
  return (
    <details className="evidence">
      <summary>Evidence &amp; source documents</summary>
      <div className="evidence-body">
        {scalars.map(([k, v]) => <EvidenceScalar key={k} k={k} v={v} />)}
        {ev.vendor_totals && (
          <div><span className="mut">vendor totals:</span>{" "}
            {Object.entries(ev.vendor_totals).map(([v, a]) => `${v} ${money(a)}`).join(" · ")}</div>
        )}
        {ev.observed_pct && (
          <div className="small mut" style={{ marginTop: 4 }}>
            First-digit % (observed vs Benford):{" "}
            {Object.keys(ev.observed_pct).map((d) =>
              `${d}: ${ev.observed_pct[d]} vs ${ev.expected_pct[d]}`).join(" · ")}
          </div>
        )}
        {ev.feature_z && (
          <div className="small mut" style={{ marginTop: 4 }}>
            Feature z-scores: {Object.entries(ev.feature_z).map(([k, v]) => `${k} ${v}`).join(" · ")}
          </div>
        )}
        {expenses && <MiniExpenses list={expenses} />}
        {invoices && <MiniInvoices list={invoices} />}
      </div>
    </details>
  );
}

function FlagCard({ flag, onReview }) {
  const [mode, setMode] = React.useState(null); // 'confirm' | 'dismiss'
  const [note, setNote] = React.useState("");
  const [busy, setBusy] = React.useState(false);

  const act = async (action) => {
    setBusy(true);
    try { await onReview(flag.id, action, note || null); setMode(null); setNote(""); }
    finally { setBusy(false); }
  };

  return (
    <div className={`flag sev-${flag.severity}${flag.status === "dismissed" ? " dismissed" : ""}`}>
      <div className="flag-head">
        <SevStamp sev={flag.severity} />
        <Stamp kind="plain">{flag.source === "rule" ? flag.detector : flag.detector.replaceAll("_", " ")}</Stamp>
        <span className="flag-title">{flag.title}</span>
        <span style={{ marginLeft: "auto" }}><StatusStamp status={flag.status} /></span>
      </div>
      <p className="flag-expl">{flag.explanation}</p>
      <Evidence ev={flag.evidence} />
      {flag.review_note && (
        <div className="flag-note"><b>Auditor note</b> ({flag.reviewed_by}): {flag.review_note}</div>
      )}
      <div className="review-box">
        {mode ? (
          <>
            <textarea className="inp" placeholder={`Note for the findings letter (optional)`}
              value={note} onChange={(e) => setNote(e.target.value)} />
            <div className="btn-row">
              <button className={`btn ${mode === "confirm" ? "danger" : "primary"}`}
                disabled={busy} onClick={() => act(mode)}>
                {mode === "confirm" ? "Confirm finding" : "Dismiss flag"}
              </button>
              <button className="btn" onClick={() => setMode(null)}>Cancel</button>
            </div>
          </>
        ) : (
          <div className="btn-row">
            {flag.status === "open" ? (
              <>
                <button className="btn" onClick={() => setMode("confirm")}>Confirm…</button>
                <button className="btn" onClick={() => setMode("dismiss")}>Dismiss…</button>
              </>
            ) : (
              <button className="btn" onClick={() => act("reopen")}>Reopen</button>
            )}
          </div>
        )}
      </div>
    </div>
  );
}

export default function CaseDetail({ id, onBack, onChanged }) {
  const [detail, setDetail] = React.useState(null);
  const [err, setErr] = React.useState(null);
  const [toast, setToast] = React.useState(null);
  const load = React.useCallback(
    () => api.get(`/api/submissions/${id}`).then(setDetail).catch((e) => setErr(String(e))),
    [id]
  );
  React.useEffect(() => { load(); }, [load]);

  const review = async (fid, action, note) => {
    const r = await api.post(`/api/flags/${fid}/review`, { action, note });
    setDetail((d) => ({
      ...d,
      flags: d.flags.map((f) => (f.id === fid ? { ...f, ...r, submission_risk: undefined } : f)),
      ...(r.submission_risk
        ? { risk_score: r.submission_risk.score, risk_band: r.submission_risk.band,
            risk_breakdown: r.submission_risk.breakdown }
        : {}),
    }));
    setToast(action === "dismiss" ? "Flag dismissed — risk score updated"
      : action === "confirm" ? "Finding confirmed" : "Flag reopened");
    setTimeout(() => setToast(null), 2200);
    onChanged?.();
  };

  const reaudit = async () => {
    setDetail(await api.post(`/api/submissions/${id}/reaudit`));
    setToast("Audit re-run with the current rule catalog");
    setTimeout(() => setToast(null), 2200);
    onChanged?.();
  };

  if (err) return <div className="empty">Could not load this case. {err}</div>;
  if (!detail) return <p className="mut">Loading case…</p>;

  const d = detail;
  const spentByCat = {};
  d.expenses.forEach((e) => { if (e.amount > 0) spentByCat[e.category] = (spentByCat[e.category] || 0) + e.amount; });
  const breakdownItems = d.risk_breakdown?.items || [];

  return (
    <>
      {toast && <div className="toast" role="status">{toast}</div>}
      <div className="btn-row" style={{ marginBottom: 10 }}>
        <button className="btn" onClick={onBack}>← Back to queue</button>
        <span style={{ marginLeft: "auto" }} className="btn-row">
          <a className="btn" href={`/api/submissions/${d.id}/source`}>Download source workbook</a>
          <a className="btn primary" href={`/api/submissions/${d.id}/report`}>Download findings letter (PDF)</a>
          <button className="btn" onClick={reaudit}>Re-run audit</button>
        </span>
      </div>

      <h1 className="page-title">{d.project_code} · {d.quarter}</h1>
      <p className="page-sub" style={{ marginBottom: 8 }}>{d.project_name} — {d.sector}</p>
      <div className="btn-row" style={{ marginBottom: 16 }}>
        <RiskMeter score={d.risk_score} band={d.risk_band} width={180} />
        <Stamp kind={d.risk_band}>{d.risk_band} risk</Stamp>
        <Stamp kind={d.status === "in_review" ? "accent" : "plain"}>{d.status}</Stamp>
      </div>

      <div className="case-grid">
        <section>
          <h2 className="page-title">Flags ({d.flags.length})</h2>
          {d.flags.length === 0 && (
            <div className="empty">No flags on this submission. Generate the findings letter to certify it.</div>
          )}
          {d.flags.map((f) => <FlagCard key={f.id} flag={f} onReview={review} />)}
        </section>

        <aside className="side-panel">
          <div className="card">
            <h3 className="page-title">Submission</h3>
            <dl className="kv">
              <dt>Period</dt><dd className="num">{d.period_start} → {d.period_end}</dd>
              <dt>Submitted</dt><dd className="num">{d.submitted_at}</dd>
              <dt>Reported</dt><dd className="num">{money(d.total_reported)}</dd>
              <dt>Line items</dt><dd className="num">{d.expenses.length}</dd>
              <dt>Invoices</dt><dd className="num">{d.n_invoices}
                {d.invoices.some((i) => i.ocr_used) &&
                  <> · <Stamp kind="accent">OCR used</Stamp></>}</dd>
            </dl>
          </div>

          <div className="card">
            <h3 className="page-title">Risk composition</h3>
            <dl className="kv">
              <dt>Rule component</dt>
              <dd className="num">{d.risk_breakdown?.rule_component ?? 0} / {d.risk_breakdown?.rule_cap ?? 60}</dd>
              <dt>Anomaly component</dt>
              <dd className="num">{d.risk_breakdown?.anomaly_component ?? 0} / {d.risk_breakdown?.anomaly_cap ?? 40}</dd>
            </dl>
            {breakdownItems.length > 0 && (
              <div className="small mut" style={{ marginTop: 6 }}>
                {breakdownItems.map((it, i) => (
                  <div key={i}>+{it.points} · {it.detector} ({it.severity})</div>
                ))}
              </div>
            )}
          </div>

          <div className="card">
            <h3 className="page-title">Budget lines · this quarter</h3>
            {Object.entries(d.project.budget_lines).map(([cat, appr]) => {
              const spent = spentByCat[cat] || 0;
              const ratio = appr ? spent / appr : 0;
              return (
                <div className="budget-row" key={cat}>
                  <span>{cat}</span>
                  <span className="budget-bar">
                    <i className={ratio > 1 ? "over" : ""}
                      style={{ width: `${Math.min(100, ratio * 100)}%` }} />
                  </span>
                  <span className="num small">{money(spent)} / {money(appr)}</span>
                </div>
              );
            })}
            <div className="small mut" style={{ marginTop: 4 }}>
              Approved lines cover the whole grant period; overruns are checked cumulatively.
            </div>
          </div>

          <div className="card">
            <h3 className="page-title">Supporting invoices</h3>
            <table className="table">
              <thead><tr><th>No.</th><th>Vendor</th><th>Amount</th><th>Conf.</th><th></th></tr></thead>
              <tbody>
                {d.invoices.map((i) => (
                  <tr key={i.id}>
                    <td className="code">{i.invoice_number}</td>
                    <td className="small">{i.vendor_name}</td>
                    <td className="num">{money(i.amount)}</td>
                    <td className="num small">
                      {Math.round((i.extraction_confidence || 0) * 100)}%
                      {i.ocr_used ? " ·OCR" : ""}
                    </td>
                    <td><a href={`/api/invoices/${i.id}/file`} target="_blank" rel="noreferrer">PDF</a></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </aside>
      </div>
    </>
  );
}
