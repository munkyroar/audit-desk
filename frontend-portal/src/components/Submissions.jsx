import React from "react";
import { api } from "../ui.js";

export default function Submissions({ tick }) {
  const [rows, setRows] = React.useState(null);
  const [patterns, setPatterns] = React.useState([]);
  const [chosen, setChosen] = React.useState({});
  const [err, setErr] = React.useState(null);

  React.useEffect(() => {
    api.get("/api/portal/my-submissions").then(setRows, (e) => setErr(e.message));
    api.get("/api/portal/report-patterns").then(setPatterns, () => {});
  }, [tick]);

  const download = (sid) => {
    const pattern = chosen[sid] || (patterns[0]?.key ?? "standard");
    // plain navigation so the session cookie rides along and the PDF downloads
    window.open(`/api/portal/submissions/${sid}/report?pattern=${encodeURIComponent(pattern)}`, "_blank");
  };

  return (
    <div className="card">
      <h2 style={{ marginTop: 0 }}>Your submissions</h2>
      {err && <div className="note err">{err}</div>}
      {rows == null ? <p className="mut">Loading…</p> : rows.length === 0 ? (
        <div className="empty">No submissions yet. Use the Submit tab to upload documents.</div>
      ) : (
        <table className="table">
          <thead><tr><th>Project</th><th>Quarter</th><th>Status</th><th>Risk</th><th>Report</th></tr></thead>
          <tbody>
            {rows.map((s) => (
              <tr key={s.id}>
                <td><b>{s.project_code}</b><div className="small mut">{s.project_name}</div></td>
                <td>{s.quarter}</td>
                <td><span className={"stamp " + (s.status === "closed" ? "ok" : "plain")}>{s.status}</span></td>
                <td><span className={"stamp " + (s.risk_band || "plain")}>{s.risk_band || "—"}</span></td>
                <td>
                  <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
                    <select className="inp" style={{ width: "auto", padding: "5px 8px" }}
                      value={chosen[s.id] || patterns[0]?.key || ""}
                      onChange={(e) => setChosen((m) => ({ ...m, [s.id]: e.target.value }))}>
                      {patterns.map((p) => <option key={p.key} value={p.key}>{p.name}</option>)}
                    </select>
                    <button className="btn sm" onClick={() => download(s.id)}>Download</button>
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}
