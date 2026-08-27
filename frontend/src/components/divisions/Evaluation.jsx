import React from "react";
import { api, money, useAsync, useSort, SortTh } from "../../ui.jsx";

export default function Evaluation({ readOnly = false, openTarget, onConsumeTarget }) {
  const [tab, setTab] = React.useState("queue");
  React.useEffect(() => {
    if (!openTarget) return;
    if (openTarget.kind === "flag") setTab("flags");
    else if (openTarget.kind === "proposal") setTab("queue");
  }, [openTarget]);
  return (
    <>
      <h1 className="page-title">Evaluation Division{readOnly && <span className="stamp plain" style={{ marginLeft: 10, verticalAlign: "middle" }}>read-only</span>}</h1>
      <div className="seg" style={{ marginBottom: 16 }}>
        <button className={"seg-btn" + (tab === "queue" ? " active" : "")} onClick={() => setTab("queue")}>Proposal Queue</button>
        <button className={"seg-btn" + (tab === "flags" ? " active" : "")} onClick={() => setTab("flags")}>Escalated Flags</button>
      </div>
      {tab === "queue"
        ? <ProposalQueue readOnly={readOnly}
            openProposalId={openTarget?.kind === "proposal" ? openTarget.id : null}
            onConsumeTarget={onConsumeTarget} />
        : <EscalatedFlags readOnly={readOnly}
            highlightFlagId={openTarget?.kind === "flag" ? openTarget.id : null}
            onConsumeTarget={onConsumeTarget} />}
    </>
  );
}

function ProposalQueue({ readOnly = false, openProposalId, onConsumeTarget }) {
  const [tick, setTick] = React.useState(0);
  const { data, loading } = useAsync(() => api.get("/api/eval/queue?status=all"), [tick]);
  const [open, setOpen] = React.useState(null);
  const reload = () => { setOpen(null); setTick((t) => t + 1); };
  const { sorted, sort, toggle } = useSort(data, "created_at", "desc");

  // A notification click hands us a proposal id, not the full row the list
  // click path uses -- find it once the queue has loaded and open it the
  // same way a manual click would.
  React.useEffect(() => {
    if (!openProposalId || !data?.length) return;
    const match = data.find((p) => String(p.id) === String(openProposalId));
    if (match) setOpen(match);
    onConsumeTarget?.();
  }, [openProposalId, data]); // eslint-disable-line

  if (open) return <ProposalDetail key={open.id} p={open} readOnly={readOnly} onBack={() => setOpen(null)} onChanged={reload} />;
  if (loading) return <p className="mut">Loading…</p>;

  const badge = (s) => {
    const map = { submitted: "medium", under_review: "low", meeting_scheduled: "low",
      approved: "ok", rejected: "plain" };
    return <span className={"stamp " + (map[s] || "plain")}>{s.replace("_", " ")}</span>;
  };
  return (
    <table className="table">
      <thead><tr>
        <SortTh sortKey="title" sort={sort} toggle={toggle} numeric={false}>Title</SortTh>
        <SortTh sortKey="applicant" sort={sort} toggle={toggle} numeric={false}>Applicant</SortTh>
        <SortTh sortKey="kind" sort={sort} toggle={toggle} numeric={false}>Type</SortTh>
        <SortTh sortKey="requested_budget" sort={sort} toggle={toggle}>Budget</SortTh>
        <SortTh sortKey="status" sort={sort} toggle={toggle} numeric={false}>Status</SortTh>
        <th></th>
      </tr></thead>
      <tbody>
        {sorted?.map((p) => (
          <tr key={p.id}>
            <td><b>{p.title}</b></td>
            <td>{p.applicant}</td>
            <td className="small">{p.kind === "bid_offer" ? "Bid offer" : "Proposal"}</td>
            <td className="num">{p.requested_budget ? "$" + p.requested_budget.toLocaleString() : "—"}</td>
            <td>{badge(p.status)}</td>
            <td><button className="btn xs" onClick={() => setOpen(p)}>Open</button></td>
          </tr>
        ))}
        {!sorted?.length && <tr><td colSpan={6} className="empty">No proposals yet.</td></tr>}
      </tbody>
    </table>
  );
}

function ProposalDetail({ p, onBack, onChanged, readOnly = false }) {
  const [note, setNote] = React.useState("");
  const [loc, setLoc] = React.useState("");
  const [when, setWhen] = React.useState("");
  const [outcome, setOutcome] = React.useState("");
  const [budget, setBudget] = React.useState(p.requested_budget || "");
  const [start, setStart] = React.useState("");
  const [end, setEnd] = React.useState("");
  const [msg, setMsg] = React.useState(null);

  const act = async (fn) => { try { await fn(); onChanged(); } catch (e) { setMsg(String(e.message || e)); } };
  const schedule = () => act(() => api.post(`/api/eval/${p.id}/schedule-meeting`, { meeting_at: when, location: loc }));
  const decide = (approve) => act(() => api.post(`/api/eval/${p.id}/decide`,
    { approve, note, meeting_outcome: outcome, total_budget: Number(budget) || null,
      start_date: start || null, end_date: end || null }));

  return (
    <div className="panel">
      <button className="btn" style={{ marginBottom: 12 }} onClick={onBack}>← Back</button>
      <h2 className="sec-title">{p.title}</h2>
      <p className="small mut">By {p.applicant} · {p.kind === "bid_offer" ? "Bid offer" : "Proposal"}
        {" "}· requested ${(p.requested_budget || 0).toLocaleString()}</p>
      <p>{p.summary}</p>
      {p.meeting_at && <p className="small"><b>Meeting:</b> {p.meeting_at} at {p.meeting_location}</p>}

      {readOnly ? (
        <div className="note" style={{ marginTop: 12 }}>Board oversight view — evaluation actions are read-only here.</div>
      ) : (
      <>
      <div style={{ borderTop: "1px solid var(--hairline)", margin: "14px 0", paddingTop: 14 }}>
        <h3 className="sec-title">Schedule presentation meeting</h3>
        <div className="field-grid">
          <label className="fld"><span className="fld-lbl">Date & time</span>
            <input className="inp" type="datetime-local" value={when} onChange={(e) => setWhen(e.target.value)} /></label>
          <label className="fld"><span className="fld-lbl">Location</span>
            <input className="inp" value={loc} onChange={(e) => setLoc(e.target.value)} placeholder="HQ Room 3" /></label>
        </div>
        <button className="btn" onClick={schedule} disabled={!when || !loc}>Schedule & email applicant</button>
      </div>

      <div style={{ borderTop: "1px solid var(--hairline)", margin: "14px 0", paddingTop: 14 }}>
        <h3 className="sec-title">Decision</h3>
        <label className="fld"><span className="fld-lbl">Meeting outcome</span>
          <input className="inp" value={outcome} onChange={(e) => setOutcome(e.target.value)} /></label>
        <label className="fld"><span className="fld-lbl">Decision note</span>
          <input className="inp" value={note} onChange={(e) => setNote(e.target.value)} /></label>
        <p className="small mut" style={{ marginTop: 8 }}>On approval a project is created with these:</p>
        <div className="field-grid">
          <label className="fld"><span className="fld-lbl">Budget</span>
            <input className="inp" type="number" value={budget} onChange={(e) => setBudget(e.target.value)} /></label>
          <label className="fld"><span className="fld-lbl">Start date</span>
            <input className="inp" type="date" value={start} onChange={(e) => setStart(e.target.value)} /></label>
          <label className="fld"><span className="fld-lbl">End date</span>
            <input className="inp" type="date" value={end} onChange={(e) => setEnd(e.target.value)} /></label>
        </div>
        <div style={{ display: "flex", gap: 10 }}>
          <button className="btn primary" onClick={() => decide(true)}>Approve → create project</button>
          <button className="btn danger" onClick={() => decide(false)}>Reject</button>
        </div>
      </div>
      </>
      )}
      {msg && <div className="note err">{msg}</div>}
    </div>
  );
}

// Renders whatever's in a flag's evidence blob (varies by detector: expense/
// invoice refs, vendor totals, statistical breakdowns, a project graph, ...)
// so the reviewer can actually see what triggered the flag instead of just
// the one-line explanation.
function FlagEvidence({ ev }) {
  if (!ev || !Object.keys(ev).length) return <p className="small mut">No further evidence attached.</p>;
  const invoices = ev.invoices || (ev.invoice ? [ev.invoice] : null);
  const expenses = ev.expenses || (ev.expense ? [ev.expense] : null);
  const skip = new Set(["invoices", "invoice", "expenses", "expense", "graph",
    "observed_pct", "expected_pct", "feature_z", "vendor_totals", "parent"]);
  const scalars = Object.entries(ev).filter(([k]) => !skip.has(k));
  return (
    <div className="evidence-body" style={{ marginTop: 8 }}>
      {scalars.map(([k, v]) => (v == null || typeof v === "object") ? null : (
        <div key={k} className="small"><span className="mut">{k.replaceAll("_", " ")}:</span>{" "}
          <span className="num">{typeof v === "number" ? v.toLocaleString() : String(v)}</span></div>
      ))}
      {ev.vendor_totals && (
        <div className="small" style={{ marginTop: 4 }}><span className="mut">vendor totals:</span>{" "}
          {Object.entries(ev.vendor_totals).map(([v, a]) => `${v} ${money(a)}`).join(" · ")}</div>
      )}
      {expenses?.length > 0 && (
        <table className="table" style={{ marginTop: 8 }}>
          <thead><tr><th>Row</th><th>Category</th><th>Vendor</th><th>Date</th><th>Amount</th></tr></thead>
          <tbody>
            {expenses.map((e, k) => (
              <tr key={k}>
                <td className="code">{e.row_ref}</td><td>{e.category}</td>
                <td>{e.vendor}</td><td className="num">{e.date}</td><td className="num">{money(e.amount)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {invoices?.length > 0 && (
        <table className="table" style={{ marginTop: 8 }}>
          <thead><tr><th>Invoice</th><th>Vendor</th><th>Date</th><th>Amount</th><th>Document</th></tr></thead>
          <tbody>
            {invoices.map((i, k) => (
              <tr key={k}>
                <td className="code">{i.invoice_number}</td>
                <td>{i.vendor}{i.project ? <span className="mut small"> · {i.project}</span> : null}</td>
                <td className="num">{i.date}</td><td className="num">{money(i.amount)}</td>
                <td>{i.invoice_id
                  ? <a href={`/api/invoices/${i.invoice_id}/file`} target="_blank" rel="noreferrer">open PDF</a>
                  : <span className="mut">—</span>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}

function EscalatedFlags({ readOnly = false, highlightFlagId, onConsumeTarget }) {
  const [tick, setTick] = React.useState(0);
  const { data, loading } = useAsync(() => api.get("/api/eval-flags/escalated"), [tick]);
  const [note, setNote] = React.useState({});
  const [expanded, setExpanded] = React.useState(null);
  const rowRefs = React.useRef({});
  const act = async (id, kind) => {
    await api.post(`/api/eval-flags/${id}/${kind}`, { note: note[id] || "" });
    setTick((t) => t + 1);
  };

  // Jumped here from a notification: expand and scroll to that specific flag.
  React.useEffect(() => {
    if (!highlightFlagId || !data?.length) return;
    const match = data.find((f) => String(f.id) === String(highlightFlagId));
    if (match) {
      setExpanded(match.id);
      rowRefs.current[match.id]?.scrollIntoView({ behavior: "smooth", block: "center" });
    }
    onConsumeTarget?.();
  }, [highlightFlagId, data]); // eslint-disable-line

  if (loading) return <p className="mut">Loading…</p>;
  return (
    <div>
      {!data?.length && <div className="empty">No escalated flags.</div>}
      {data?.map((f) => (
        <div key={f.id} ref={(el) => { rowRefs.current[f.id] = el; }} className="panel"
          style={{ marginBottom: 12, outline: String(f.id) === String(highlightFlagId) ? "2px solid var(--accent)" : "none" }}>
          <span className={"stamp " + f.severity}>{f.severity}</span>
          <b style={{ marginLeft: 8 }}>{f.title}</b>
          <span className="small mut" style={{ marginLeft: 8 }}>{f.source}/{f.detector}</span>
          <p className="small">{f.explanation}</p>
          {f.review_note && (
            <div className="small mut" style={{ marginBottom: 6 }}><b>Note so far:</b> {f.review_note}</div>
          )}
          <button className="btn xs" style={{ marginBottom: 8 }}
            onClick={() => setExpanded((id) => (id === f.id ? null : f.id))}>
            {expanded === f.id ? "Hide detail ▲" : "View full detail ▼"}
          </button>
          {expanded === f.id && <FlagEvidence ev={f.evidence} />}
          {!readOnly && (
            <>
              <input className="inp" placeholder="Note" value={note[f.id] || ""}
                onChange={(e) => setNote((m) => ({ ...m, [f.id]: e.target.value }))}
                style={{ marginBottom: 8, marginTop: 8 }} />
              <div style={{ display: "flex", gap: 8 }}>
                <button className="btn xs primary" onClick={() => act(f.id, "call-meeting")}>Call meeting (request proof)</button>
                <button className="btn xs" onClick={() => act(f.id, "resolve")}>Confirm & resolve</button>
              </div>
            </>
          )}
        </div>
      ))}
    </div>
  );
}
