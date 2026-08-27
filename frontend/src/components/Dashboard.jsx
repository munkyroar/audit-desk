import React from "react";
import {
  ResponsiveContainer, LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, Legend,
} from "recharts";
import { api, money, RiskMeter, Stamp, SevStamp } from "../ui.jsx";

const POLL_MS = 18000;
const CAT_COLORS = ["var(--high)", "var(--medium)", "var(--low)", "var(--ok)", "var(--accent)", "var(--muted)"];

const IconActivity = () => (
  <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.3" strokeLinecap="round" strokeLinejoin="round">
    <polyline points="2 14 8 14 10 8 14 20 16 14 22 14" />
  </svg>
);
const IconFlag = () => (
  <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.3" strokeLinecap="round" strokeLinejoin="round">
    <path d="M4 3v18" /><path d="M4 4h13l-2.5 4L17 12H4" />
  </svg>
);
const IconCheck = () => (
  <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.3" strokeLinecap="round" strokeLinejoin="round">
    <circle cx="12" cy="12" r="9" /><path d="M8 12l3 3 6-6" />
  </svg>
);
const IconShield = () => (
  <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.3" strokeLinecap="round" strokeLinejoin="round">
    <path d="M12 3l7 3v6c0 5-3.5 7.5-7 9-3.5-1.5-7-4-7-9V6l7-3z" />
  </svg>
);

function StatCard({ label, value, icon, tint, trendText, trendGood }) {
  return (
    <div className="stat-card">
      <div className="stat-head">
        <span className="stat-label">{label}</span>
        <span className="stat-icon" style={{ background: `var(--${tint}-soft)`, color: `var(--${tint})` }}>{icon}</span>
      </div>
      <div className="stat-value">{value}</div>
      {trendText && (
        <div className={`stat-trend ${trendGood == null ? "" : trendGood ? "up" : "down"}`}>{trendText}</div>
      )}
    </div>
  );
}

function BarRow({ name, count, pct, color }) {
  return (
    <div className="bar-row">
      <div className="bar-row-head">
        <span className="name">{name}</span>
        <span className="mut">{count} · {pct}%</span>
      </div>
      <div className="bar-track"><div className="bar-fill" style={{ width: `${pct}%`, background: color }} /></div>
    </div>
  );
}

function relTime(iso) {
  if (!iso) return "";
  const d = (Date.now() - new Date(iso).getTime()) / 1000;
  if (d < 3600) return `${Math.max(1, Math.round(d / 60))}m ago`;
  if (d < 86400) return `${Math.round(d / 3600)}h ago`;
  return `${Math.round(d / 86400)}d ago`;
}

export default function Dashboard({ onOpen, refreshTick }) {
  const [data, setData] = React.useState(null);
  const [loading, setLoading] = React.useState(true);
  const [syncedAt, setSyncedAt] = React.useState(null);

  const load = React.useCallback(async (silent) => {
    if (!silent) setLoading(true);
    try {
      const d = await api.get("/api/dashboard");
      setData(d);
      setSyncedAt(new Date());
    } finally {
      if (!silent) setLoading(false);
    }
  }, []);

  React.useEffect(() => { load(false); }, [load]);
  React.useEffect(() => {
    const id = setInterval(() => load(true), POLL_MS);
    return () => clearInterval(id);
  }, [load]);
  React.useEffect(() => { if (refreshTick) load(true); }, [refreshTick]); // eslint-disable-line

  if (loading || !data) return <p className="mut">Loading dashboard…</p>;
  const dl = data.deltas || {};

  return (
    <>
      <h1 className="page-title">Audit Dashboard</h1>
      <div className="live-line">
        <span className="live-dot" />
        <b style={{ color: "var(--ink)" }}>Live</b>
        <span>{data.total_submissions} submissions tracked</span>
        <span>·</span>
        <span>Last sync {syncedAt?.toLocaleTimeString()} — refreshes every {POLL_MS / 1000}s</span>
      </div>

      <div className="stat-grid">
        <StatCard label="Total Submissions" value={data.total_submissions} icon={<IconActivity />} tint="low"
          trendText={dl.from_quarter ? `${dl.from_quarter} → ${dl.to_quarter}` : null} />
        <StatCard label="Active Flags" value={data.active_flags} icon={<IconFlag />} tint="high"
          trendText={dl.flags_delta != null ? `${dl.flags_delta >= 0 ? "+" : ""}${dl.flags_delta} vs ${dl.from_quarter}` : null}
          trendGood={dl.flags_delta != null ? dl.flags_delta <= 0 : null} />
        <StatCard label="Pass Rate" value={`${data.pass_rate_pct}%`} icon={<IconCheck />} tint="ok"
          trendText={dl.pass_rate_delta != null ? `${dl.pass_rate_delta >= 0 ? "+" : ""}${dl.pass_rate_delta}pp vs ${dl.from_quarter}` : null}
          trendGood={dl.pass_rate_delta != null ? dl.pass_rate_delta >= 0 : null} />
        <StatCard label="Avg. Risk Score" value={data.avg_risk_score} icon={<IconShield />} tint="accent"
          trendText={dl.risk_score_delta != null ? `${dl.risk_score_delta >= 0 ? "+" : ""}${dl.risk_score_delta} pts vs ${dl.from_quarter}` : null}
          trendGood={dl.risk_score_delta != null ? dl.risk_score_delta <= 0 : null} />
      </div>

      <div className="grid-2">
        <div className="card">
          <p className="card-title">Submissions & Flags</p>
          <p className="card-sub">By week received (grantees submit in batches after each quarter, not daily)</p>
          <ResponsiveContainer width="100%" height={230}>
            <LineChart data={data.trend} margin={{ top: 4, right: 12, left: -18, bottom: 0 }}>
              <CartesianGrid stroke="var(--hairline)" vertical={false} />
              <XAxis dataKey="period" tick={{ fontSize: 11, fill: "var(--muted)" }} axisLine={{ stroke: "var(--hairline)" }} tickLine={false} />
              <YAxis tick={{ fontSize: 11, fill: "var(--muted)" }} axisLine={false} tickLine={false} />
              <Tooltip contentStyle={{ fontSize: 12, borderRadius: 8, border: "1px solid var(--hairline)" }} />
              <Legend wrapperStyle={{ fontSize: 12 }} />
              <Line type="monotone" dataKey="submissions" name="Submissions" stroke="var(--navy)" strokeWidth={2} dot={false} />
              <Line type="monotone" dataKey="flags" name="Flags" stroke="var(--high)" strokeWidth={2} strokeDasharray="5 4" dot={false} />
            </LineChart>
          </ResponsiveContainer>
        </div>

        <div className="card">
          <p className="card-title">Flag Categories</p>
          <p className="card-sub">Top detectors, this dataset</p>
          {data.flag_categories.map((c, i) => (
            <BarRow key={c.name} name={c.name} count={c.count} pct={c.pct} color={CAT_COLORS[i % CAT_COLORS.length]} />
          ))}
        </div>
      </div>

      <div className="card section-gap">
        <p className="card-title">Pass Rate by Sector</p>
        <p className="card-sub">Share of submissions in the low-risk band, per project sector</p>
        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))", gap: "6px 24px" }}>
          {data.sector_pass_rates.map((s) => (
            <BarRow key={s.sector} name={s.sector} count={s.n} pct={s.pass_pct} color="var(--ok)" />
          ))}
        </div>
      </div>

      <div className="grid-2-stretch section-gap">
        <div className="card">
          <p className="card-title">Recent Submissions</p>
          <table className="table" style={{ marginTop: 10 }}>
            <thead><tr><th>Project</th><th>Quarter</th><th>Status</th><th>Score</th><th>Flags</th></tr></thead>
            <tbody>
              {data.recent_submissions.map((s) => (
                <tr key={s.id} className="row-click" onClick={() => onOpen(s.id)}>
                  <td><span className="code">{s.project_code}</span><div className="small mut">{s.project_name}</div></td>
                  <td className="num">{s.quarter}</td>
                  <td>
                    <Stamp kind={s.risk_band === "high" ? "high" : s.risk_band === "medium" ? "medium" : "ok"}>
                      {s.risk_band === "high" ? "Failed" : s.risk_band === "medium" ? "Flagged" : "Passed"}
                    </Stamp>
                  </td>
                  <td className="num"><RiskMeter score={s.risk_score} band={s.risk_band} width={70} /></td>
                  <td className="num">{s.open_flags || "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <div className="card">
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline" }}>
            <p className="card-title">Active Flags</p>
            <Stamp kind="high">{data.active_flags} open</Stamp>
          </div>
          <div style={{ marginTop: 10 }}>
            {data.recent_flags.map((f) => (
              <div key={f.id} className={`flag sev-${f.severity}`} style={{ padding: "8px 10px", marginBottom: 6 }}>
                <div className="flag-head">
                  <SevStamp sev={f.severity} />
                  <span className="flag-title" style={{ fontSize: 12 }}>{f.title.replace(/^[A-Za-z0-9_]+ · /, "")}</span>
                  <span className="small mut" style={{ marginLeft: "auto" }}>{relTime(f.created_at)}</span>
                </div>
                <p className="flag-expl" style={{ fontSize: 12, margin: "4px 0 0" }}>
                  {f.explanation.length > 85 ? f.explanation.slice(0, 85).trim() + "…" : f.explanation}
                </p>
                <div className="small mut" style={{ marginTop: 2 }}>
                  <span className="code">{f.project_code || "portfolio"}</span> · {f.quarter}
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>

      <div className="dash-footer">
        <span>Audit Desk · Project Funding Agency prototype</span>
        <span>·</span>
        <span>{data.total_submissions} submissions across every tracked project</span>
        <span>·</span>
        <span>Advisory only — every finding requires human review before action</span>
      </div>
    </>  );
}
