import React from "react";
import { api, DataTable, Stamp } from "../ui.jsx";

const EXAMPLES = [
  "Show me all projects where consultant fees grew more than 50% quarter-over-quarter",
  "Submissions with risk above 40",
  "Invoices from Meridian Field Services",
  "Expenses over $8,000 in Equipment",
  "Open high flags",
];

export default function QueryPanel({ onOpen }) {
  const [q, setQ] = React.useState("");
  const [res, setRes] = React.useState(null);
  const [busy, setBusy] = React.useState(false);

  const run = async (text) => {
    const query = text ?? q;
    if (!query.trim()) return;
    setBusy(true);
    try { setRes(await api.post("/api/query", { q: query })); }
    finally { setBusy(false); }
  };

  return (
    <>
      <h1 className="page-title">Ask the ledger</h1>
      <p className="page-sub">
        Plain-language questions are translated into database queries — every figure is
        computed from the extracted records, never generated. If an LLM key is configured,
        it is used only to translate questions the parser can't handle, and those answers
        are labeled.
      </p>
      <div className="query-bar">
        <input className="inp" value={q} placeholder="e.g. expenses over $8,000 in Equipment"
          onChange={(e) => setQ(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && run()} />
        <button className="btn primary" onClick={() => run()} disabled={busy}>
          {busy ? "Querying…" : "Run query"}
        </button>
      </div>
      <div className="chips">
        {EXAMPLES.map((ex) => (
          <button key={ex} className="chip" onClick={() => { setQ(ex); run(ex); }}>{ex}</button>
        ))}
      </div>

      {res && (
        <div className="section-gap">
          <div className="btn-row" style={{ marginBottom: 8 }}>
            {res.engine === "parser" && <Stamp kind="accent">deterministic parser</Stamp>}
            {res.engine === "llm" && <Stamp kind="medium">LLM-translated · draft</Stamp>}
            {!res.engine && <Stamp kind="plain">not understood</Stamp>}
            {!res.llm_available && res.engine !== "parser" && (
              <span className="small mut">LLM translation off (no ANTHROPIC_API_KEY set)</span>
            )}
          </div>
          <p style={{ margin: "0 0 10px" }}>{res.answer}</p>
          {res.disclaimer && <p className="small mut" style={{ marginTop: -6 }}>{res.disclaimer}</p>}
          {res.columns?.length > 0 && (
            <DataTable columns={res.columns} rows={res.rows} onRow={onOpen} />
          )}
        </div>
      )}
    </>
  );
}
