import React from "react";
import { api, money, RiskMeter, SortTh, Stamp, useAsync, useSort } from "../ui.jsx";

export default function Queue({ onOpen }) {
  const [band, setBand] = React.useState("");
  const [q, setQ] = React.useState("");
  const [debounced, setDebounced] = React.useState("");
  React.useEffect(() => {
    const t = setTimeout(() => setDebounced(q), 250);
    return () => clearTimeout(t);
  }, [q]);

  const { data, loading, error } = useAsync(
    () => api.get(`/api/submissions?band=${band}&q=${encodeURIComponent(debounced)}`),
    [band, debounced]
  );
  const { sorted, sort, toggle } = useSort(data, "risk_score", "desc");

  return (
    <>
      <h1 className="page-title">Case queue</h1>
      <p className="page-sub">
        Every quarterly submission, ranked by composite risk. Click a column to sort;
        click again to reverse. Open a case to review its flags against the source documents.
      </p>
      <div className="btn-row" style={{ marginBottom: 12 }}>
        <input className="inp" placeholder="Search project code or name"
          value={q} onChange={(e) => setQ(e.target.value)} style={{ width: 260 }} />
        <select className="inp" value={band} onChange={(e) => setBand(e.target.value)}
          aria-label="Filter by risk band" style={{ width: 190 }}>
          <option value="">All risk bands</option>
          <option value="high">High</option>
          <option value="medium">Medium</option>
          <option value="low">Low</option>
        </select>
        {loading && <span className="mut small">Loading…</span>}
      </div>
      {error && <div className="empty">Could not load the queue. {error}</div>}
      {data && (
        <table className="table">
          <thead>
            <tr>
              <SortTh sortKey="project_code" sort={sort} toggle={toggle} numeric={false}>Project</SortTh>
              <SortTh sortKey="quarter" sort={sort} toggle={toggle} numeric={false}>Quarter</SortTh>
              <SortTh sortKey="total_reported" sort={sort} toggle={toggle}>Reported</SortTh>
              <SortTh sortKey="open_flags" sort={sort} toggle={toggle}>Flags</SortTh>
              <SortTh sortKey="risk_score" sort={sort} toggle={toggle}>Risk</SortTh>
              <SortTh sortKey="status" sort={sort} toggle={toggle} numeric={false}>Status</SortTh>
            </tr>
          </thead>
          <tbody>
            {sorted.map((s) => (
              <tr key={s.id} className="row-click" onClick={() => onOpen(s.id)}>
                <td>
                  <span className="code">{s.project_code}</span>
                  <div className="small mut">{s.project_name}</div>
                </td>
                <td className="num">{s.quarter}</td>
                <td className="num">{money(s.total_reported)}</td>
                <td>
                  {s.open_flags === 0
                    ? <Stamp kind="ok">clear</Stamp>
                    : <>
                        {s.high_flags > 0 && <Stamp kind="high">{s.high_flags} high</Stamp>}{" "}
                        <Stamp kind="plain">{s.open_flags} open</Stamp>
                      </>}
                </td>
                <td><RiskMeter score={s.risk_score} band={s.risk_band} /></td>
                <td><Stamp kind={s.status === "in_review" ? "accent" : "plain"}>{s.status}</Stamp></td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {data && data.length === 0 && <div className="empty">No submissions match. Clear the filters to see the full queue.</div>}
    </>
  );
}
