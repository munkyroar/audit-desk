import React from "react";
import { api, SevStamp, useAsync } from "../ui.jsx";

export default function Rules() {
  const { data, loading } = useAsync(() => api.get("/api/rules"), []);
  return (
    <>
      <h1 className="page-title">Rule catalog</h1>
      <p className="page-sub">
        The 12 compliance rules the engine applies to every submission. Thresholds live in{" "}
        <span className="code">backend/app/engine/rules.yaml</span> — adjust tolerances,
        eligible categories or grace periods there and re-run the audit; no code changes needed.
      </p>
      {loading && <p className="mut">Loading rules…</p>}
      {data && (
        <table className="table">
          <thead>
            <tr><th>ID</th><th>Rule</th><th>Severity</th><th>Parameters</th></tr>
          </thead>
          <tbody>
            {data.map((r) => (
              <tr key={r.id}>
                <td className="code">{r.id}</td>
                <td>
                  <b>{r.name}</b>
                  <div className="small mut">{r.description}</div>
                </td>
                <td><SevStamp sev={r.severity} /></td>
                <td className="code small">
                  {Object.entries(r.params || {}).map(([k, v]) =>
                    `${k}: ${Array.isArray(v) ? v.join(", ") : v}`).join("  ·  ") || "—"}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </>
  );
}
