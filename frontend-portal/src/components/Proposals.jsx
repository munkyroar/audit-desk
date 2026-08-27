import React from "react";
import { api, money } from "../ui.js";

export default function Proposals({ openTarget, onConsumeTarget }) {
  const [sub, setSub] = React.useState("mine");

  React.useEffect(() => {
    if (!openTarget) return;
    if (openTarget.kind === "bid") setSub("bids");
    else if (openTarget.kind === "proposal") setSub("mine");
  }, [openTarget]);

  return (
    <div>
      <div className="ptabs" style={{ marginBottom: 16 }}>
        <button className={"ptab" + (sub === "mine" ? " active" : "")} onClick={() => setSub("mine")}>My Proposals</button>
        <button className={"ptab" + (sub === "new" ? " active" : "")} onClick={() => setSub("new")}>New Proposal</button>
        <button className={"ptab" + (sub === "bids" ? " active" : "")} onClick={() => setSub("bids")}>Open Bids</button>
      </div>
      {sub === "mine" && <MineList
        highlightId={openTarget?.kind === "proposal" ? openTarget.id : null}
        onConsumeTarget={onConsumeTarget} />}
      {sub === "new" && <NewProposal onDone={() => setSub("mine")} />}
      {sub === "bids" && <OpenBids onOffer={() => setSub("mine")} />}
    </div>
  );
}

function MineList({ highlightId, onConsumeTarget }) {
  const [rows, setRows] = React.useState(null);
  const rowRefs = React.useRef({});
  React.useEffect(() => { api.get("/api/proposals/mine").then(setRows).catch(() => setRows([])); }, []);

  // Jumped here from a notification: scroll to and briefly highlight that card.
  React.useEffect(() => {
    if (!highlightId || !rows?.length) return;
    const match = rows.find((p) => String(p.id) === String(highlightId));
    if (match) rowRefs.current[match.id]?.scrollIntoView({ behavior: "smooth", block: "center" });
    onConsumeTarget?.();
  }, [highlightId, rows]); // eslint-disable-line

  if (rows == null) return <p className="mut">Loading…</p>;
  if (!rows.length) return <div className="empty">No proposals yet.</div>;
  const pill = (s) => {
    const ok = s === "approved", bad = s === "rejected";
    return <span className={"pill " + (ok ? "ok" : bad ? "" : "warn")}>{s.replace(/_/g, " ")}</span>;
  };
  return (
    <div className="pcards">
      {rows.map((p) => (
        <div key={p.id} ref={(el) => { rowRefs.current[p.id] = el; }} className="pcard"
          style={{ outline: String(p.id) === String(highlightId) ? "2px solid var(--accent)" : "none" }}>
          <div className="pcard-h"><b>{p.title}</b>{pill(p.status)}</div>
          <div className="mut small">{p.kind === "bid_offer" ? "Bid offer" : "Proposal"} · {money(p.requested_budget)}</div>
          {p.meeting_at && <div className="small">Meeting: {p.meeting_at} @ {p.meeting_location}</div>}
          {p.decision_note && <div className="small mut">Note: {p.decision_note}</div>}
        </div>
      ))}
    </div>
  );
}

function NewProposal({ onDone }) {
  const [f, setF] = React.useState({ title: "", summary: "", requested_budget: "" });
  const [objectives, setObjectives] = React.useState([]);
  const [draft, setDraft] = React.useState({ title: "", description: "", due_date: "" });
  const [msg, setMsg] = React.useState(null);

  const addObjective = () => {
    if (!draft.title) return;
    setObjectives((o) => [...o, draft]);
    setDraft({ title: "", description: "", due_date: "" });
  };
  const removeObjective = (i) => setObjectives((o) => o.filter((_, idx) => idx !== i));

  const submit = async () => {
    setMsg(null);
    try {
      await api.post("/api/proposals", {
        title: f.title, summary: f.summary,
        requested_budget: Number(f.requested_budget) || null,
        objectives: objectives.map((o) => ({
          title: o.title, description: o.description, due_date: o.due_date || null })),
      });
      onDone();
    } catch (e) { setMsg(String(e.message || e)); }
  };

  return (
    <div className="contact-center">
      <div className="panel">
        <h3 style={{ textAlign: "center" }}>Submit a new proposal</h3>
        <label className="fld"><span className="fld-lbl">Title</span>
          <input className="inp inp-lg" value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} /></label>
        <label className="fld"><span className="fld-lbl">Summary</span>
          <textarea className="inp inp-lg" rows={4} value={f.summary} onChange={(e) => setF({ ...f, summary: e.target.value })} /></label>
        <label className="fld"><span className="fld-lbl">Requested budget</span>
          <input className="inp inp-lg" type="number" value={f.requested_budget} onChange={(e) => setF({ ...f, requested_budget: e.target.value })} /></label>

        <div className="fld">
          <span className="fld-lbl">Objectives &amp; timelines</span>
          <div className="mut small" style={{ marginBottom: 8 }}>
            Define what you'll deliver and when. Each objective is tracked once the project
            starts — if it isn't complete by its target date it gets flagged automatically.
          </div>
          {objectives.map((o, i) => (
            <div key={i} className="obj-row" style={{ cursor: "default" }}>
              <div>
                <b>{o.title}</b>
                <div className="small mut">{o.description}</div>
                <div className="small">{o.due_date ? `Target: ${o.due_date}` : "No target date"}</div>
              </div>
              <button className="btn sm" onClick={() => removeObjective(i)}>Remove</button>
            </div>
          ))}
          <div style={{ display: "grid", gridTemplateColumns: "1fr", gap: 8, marginTop: 8 }}>
            <label className="fld" style={{ margin: 0 }}><span className="fld-lbl">Objective</span>
              <input className="inp inp-lg" value={draft.title} onChange={(e) => setDraft({ ...draft, title: e.target.value })} placeholder="e.g. Train 200 farmers" /></label>
            <label className="fld" style={{ margin: 0 }}><span className="fld-lbl">Detail</span>
              <input className="inp inp-lg" value={draft.description} onChange={(e) => setDraft({ ...draft, description: e.target.value })} /></label>
            <label className="fld" style={{ margin: 0 }}><span className="fld-lbl">Target date</span>
              <input className="inp inp-lg" type="date" value={draft.due_date} onChange={(e) => setDraft({ ...draft, due_date: e.target.value })} /></label>
            <button className="btn primary" onClick={addObjective} disabled={!draft.title} style={{ justifySelf: "start" }}>+ Add objective</button>
          </div>
        </div>

        <button className="btn primary" onClick={submit} disabled={!f.title} style={{ width: "100%" }}>Submit proposal</button>
        {msg && <div className="note">{msg}</div>}
      </div>
    </div>
  );
}

function OpenBids({ onOffer }) {
  const [bids, setBids] = React.useState(null);
  const [offer, setOffer] = React.useState(null);
  React.useEffect(() => { api.get("/api/bids?status=open").then(setBids).catch(() => setBids([])); }, []);
  if (offer) return <BidOffer bid={offer} onBack={() => setOffer(null)} onDone={onOffer} />;
  if (bids == null) return <p className="mut">Loading…</p>;
  if (!bids.length) return <div className="empty">No open bids right now.</div>;
  return (
    <div className="pcards">
      {bids.map((b) => (
        <div key={b.id} className="pcard bid">
          <div className="pcard-h"><b>{b.title}</b><span className="pill ok">open</span></div>
          <div className="bid-summary">{b.summary}</div>
          <div className="mut small">Ceiling {money(b.budget_ceiling)}{b.deadline ? ` · due ${b.deadline}` : ""}</div>
          <button className="btn sm primary" style={{ marginTop: 12 }} onClick={() => setOffer(b)}>Submit an offer</button>
        </div>
      ))}
    </div>
  );
}

function BidOffer({ bid, onBack, onDone }) {
  const [f, setF] = React.useState({ title: `Offer: ${bid.title}`, summary: "", requested_budget: "" });
  const [msg, setMsg] = React.useState(null);
  const submit = async () => {
    setMsg(null);
    try {
      await api.post("/api/proposals", { title: f.title, summary: f.summary,
        requested_budget: Number(f.requested_budget) || null, bid_id: bid.id });
      onDone();
    } catch (e) { setMsg(String(e.message || e)); }
  };
  return (
    <div className="panel">
      <button className="btn sm" onClick={onBack} style={{ marginBottom: 12 }}>← Back</button>
      <h3>Offer against: {bid.title}</h3>
      <label className="fld"><span className="fld-lbl">Offer title</span>
        <input className="inp" value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} /></label>
      <label className="fld"><span className="fld-lbl">How you'll deliver it</span>
        <textarea className="inp" rows={4} value={f.summary} onChange={(e) => setF({ ...f, summary: e.target.value })} /></label>
      <label className="fld"><span className="fld-lbl">Your price</span>
        <input className="inp" type="number" value={f.requested_budget} onChange={(e) => setF({ ...f, requested_budget: e.target.value })} /></label>
      <button className="btn primary" onClick={submit} disabled={!f.title}>Submit offer</button>
      {msg && <div className="note">{msg}</div>}
    </div>
  );
}
