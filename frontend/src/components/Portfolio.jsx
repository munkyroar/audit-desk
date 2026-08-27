import React from "react";
import { api, money, SevStamp, useAsync } from "../ui.jsx";

function NetworkGraph({ graph }) {
  if (!graph?.nodes?.length) return null;
  const W = 560, H = 240, cx = W / 2, cy = H / 2;
  const vendor = graph.nodes.find((n) => n.type === "vendor");
  const projects = graph.nodes.filter((n) => n.type === "project");
  const pos = { [vendor.id]: [cx, cy] };
  projects.forEach((p, i) => {
    const a = (i / projects.length) * 2 * Math.PI - Math.PI / 2;
    pos[p.id] = [cx + Math.cos(a) * 180, cy + Math.sin(a) * 78];
  });
  return (
    <div className="graph-box">
      <svg viewBox={`0 0 ${W} ${H}`} width="100%" role="img"
        aria-label={`Vendor ${vendor.id} linked to ${projects.length} projects`}>
        {graph.edges.map((e, i) => {
          const [x1, y1] = pos[e.from], [x2, y2] = pos[e.to];
          const mx = (x1 + x2) / 2, my = (y1 + y2) / 2 + (i % 2 ? 9 : -6);
          return (
            <g key={i}>
              <line x1={x1} y1={y1} x2={x2} y2={y2} stroke="var(--hairline)" strokeWidth="1.4" />
              <text x={mx} y={my} fontSize="9" fill="var(--muted)" textAnchor="middle"
                fontFamily="var(--mono)">{e.label}</text>
            </g>
          );
        })}
        {projects.map((p) => (
          <g key={p.id}>
            <circle cx={pos[p.id][0]} cy={pos[p.id][1]} r="7" fill="var(--surface)"
              stroke="var(--accent)" strokeWidth="1.5" />
            <text x={pos[p.id][0]} y={pos[p.id][1] - 13} fontSize="10.5" textAnchor="middle"
              fontFamily="var(--mono)" fill="var(--ink)">{p.id}</text>
          </g>
        ))}
        <circle cx={cx} cy={cy} r="10" fill="var(--high)" />
        <text x={cx} y={cy + 24} fontSize="11" textAnchor="middle" fontWeight="600"
          fill="var(--high)">{vendor.id}</text>
      </svg>
    </div>
  );
}

export default function Portfolio({ onOpen, onChanged }) {
  const [running, setRunning] = React.useState(false);
  const [refresh, setRefresh] = React.useState(0);
  const [msg, setMsg] = React.useState(null);
  const { data, loading, error } = useAsync(() => api.get("/api/portfolio/alerts"), [refresh]);

  const scan = async () => {
    setRunning(true);
    setMsg(null);
    try {
      const r = await api.post("/api/portfolio/scan");
      setRefresh((n) => n + 1);
      onChanged?.();
      // Previously this swallowed errors silently and gave no feedback either
      // way, which read as "the button does nothing" -- now every scan
      // attempt ends with a visible result, success or failure.
      setMsg({ kind: "ok", text: r.alerts_raised > 0
        ? `Scan complete — ${r.alerts_raised} alert(s) raised.`
        : "Scan complete — no cross-project patterns found this time." });
    } catch (e) {
      setMsg({ kind: "err", text: `Scan failed: ${e.message || e}` });
    } finally {
      setRunning(false);
    }
  };

  return (
    <>
      <h1 className="page-title">Portfolio scan</h1>
      <p className="page-sub">
        Cross-project detectors: shared vendors with near-sequential invoice numbers,
        identical document templates, and portfolio-wide statistical outliers. Run after
        new submissions arrive.
      </p>
      <div className="btn-row" style={{ marginBottom: 16 }}>
        <button className="btn primary" onClick={scan} disabled={running}>
          {running ? "Scanning portfolio…" : "Run portfolio scan"}
        </button>
        {loading && <span className="mut small">Loading alerts…</span>}
      </div>

      {msg && <div className={`note ${msg.kind === "ok" ? "ok" : "err"}`} style={{ marginBottom: 14 }}>{msg.text}</div>}
      {error && <div className="note err" style={{ marginBottom: 14 }}>Couldn't load existing alerts: {error}</div>}

      {data && data.length === 0 && (
        <div className="empty">No portfolio alerts. Run a scan to check the current data.</div>
      )}
      {data && data.map((a) => (
        <div className={`flag sev-${a.severity}`} key={a.id}>
          <div className="flag-head">
            <SevStamp sev={a.severity} />
            <span className="flag-title">{a.title}</span>
          </div>
          <p className="flag-expl">{a.explanation}</p>
          <NetworkGraph graph={a.evidence?.graph} />
          {a.evidence?.invoices && (
            <table className="table" style={{ marginTop: 10 }}>
              <thead><tr><th>Project</th><th>Invoice</th><th>Date</th><th>Amount</th><th>Case</th><th>Doc</th></tr></thead>
              <tbody>
                {a.evidence.invoices.map((i, k) => (
                  <tr key={k}>
                    <td className="code">{i.project}</td>
                    <td className="code">{i.invoice_number}</td>
                    <td className="num">{i.date}</td>
                    <td className="num">{money(i.amount)}</td>
                    <td>{i.submission_id &&
                      <button className="btn" onClick={() => onOpen(i.submission_id)}>Open case</button>}</td>
                    <td>{i.invoice_id &&
                      <a href={`/api/invoices/${i.invoice_id}/file`} target="_blank" rel="noreferrer">PDF</a>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      ))}
    </>
  );
}
