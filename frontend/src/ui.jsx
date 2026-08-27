import React from "react";

/* ── api client ──────────────────────────────────────────────────────── */
const base = "";
async function req(path, opts) {
  const r = await fetch(base + path, { credentials: "same-origin", ...opts });
  if (!r.ok) throw new Error((await r.text()) || r.statusText);
  return r.json();
}
export const api = {
  get: (p) => req(p),
  post: (p, body) =>
    req(p, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: body ? JSON.stringify(body) : undefined,
    }),
  put: (p, body) =>
    req(p, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: body ? JSON.stringify(body) : undefined,
    }),
  del: (p) => req(p, { method: "DELETE" }),
};

/* ── formatting ──────────────────────────────────────────────────────── */
export const money = (x) =>
  x == null ? "—" : "$" + Number(x).toLocaleString("en-US", { maximumFractionDigits: 2, minimumFractionDigits: x % 1 ? 2 : 0 });
export const pct = (x) => (x == null ? "—" : `${Number(x).toFixed(x % 1 ? 1 : 0)}%`);

// The backend stores/returns timestamps in UTC, some with a trailing "Z"/offset
// and some as naive "YYYY-MM-DD HH:MM:SS" strings. Every viewer of this app is
// in Pakistan, so always render in Asia/Karachi regardless of what timezone the
// server or the viewer's own machine happens to be set to -- that way the time
// shown is consistent and correct for everyone, not dependent on browser locale.
export function fmtPKT(input, { withSeconds = false } = {}) {
  if (input == null || input === "") return "—";
  let s = String(input).trim();
  if (!/[zZ]|[+-]\d{2}:?\d{2}$/.test(s)) {
    // no timezone marker -- it's a naive UTC timestamp from the backend
    s = s.replace(" ", "T") + "Z";
  }
  const d = new Date(s);
  if (isNaN(d.getTime())) return String(input);
  const out = d.toLocaleString("en-US", {
    timeZone: "Asia/Karachi",
    year: "numeric", month: "short", day: "numeric",
    hour: "2-digit", minute: "2-digit",
    ...(withSeconds ? { second: "2-digit" } : {}),
  });
  return out + " PKT";
}

/* ── error boundary: prevents one broken panel from blanking the whole app ── */
export class ErrorBoundary extends React.Component {
  constructor(props) { super(props); this.state = { error: null }; }
  static getDerivedStateFromError(error) { return { error }; }
  componentDidCatch(error, info) {
    // Keep a trace in the console for whoever's debugging -- the UI itself
    // just shows a friendly recoverable message instead of going blank.
    console.error("UI crashed:", error, info?.componentStack);
  }
  render() {
    if (this.state.error) {
      return (
        <div className="empty" style={{ borderColor: "var(--high)" }}>
          <p><b>Something went wrong loading this view.</b></p>
          <p className="small mut">{String(this.state.error.message || this.state.error)}</p>
          <button className="btn" style={{ marginTop: 8 }}
            onClick={() => this.setState({ error: null })}>Try again</button>
        </div>
      );
    }
    return this.props.children;
  }
}

/* ── stamps (signature element) ──────────────────────────────────────── */
export function Stamp({ kind, children }) {
  return <span className={`stamp ${kind || "plain"}`}>{children}</span>;
}
export const SevStamp = ({ sev }) => <Stamp kind={sev}>{sev}</Stamp>;
export const StatusStamp = ({ status }) => (
  <Stamp kind={status === "confirmed" ? "high" : status === "dismissed" ? "ok" : "plain"}>
    {status}
  </Stamp>
);

/* ── risk meter: ruled ledger gauge ──────────────────────────────────── */
export function RiskMeter({ score, band, width = 130 }) {
  const w = width, h = 16, x = (score / 100) * w;
  const color = band === "high" ? "var(--high)" : band === "medium" ? "var(--medium)" : "var(--low)";
  return (
    <span className="riskmeter" title={`Risk ${score}/100 (${band})`}>
      <svg width={w} height={h} role="img" aria-label={`risk ${score} of 100`}>
        <line x1="0" y1={h - 3.5} x2={w} y2={h - 3.5} stroke="var(--hairline)" strokeWidth="1" />
        {Array.from({ length: 11 }, (_, i) => (
          <line key={i} x1={(i * w) / 10} y1={i % 5 === 0 ? h - 9 : h - 7}
            x2={(i * w) / 10} y2={h - 3.5} stroke="var(--hairline)" strokeWidth="1" />
        ))}
        <rect x="0" y={h - 6} width={Math.max(2, x)} height="3" fill={color} rx="1" />
        <line x1={x} y1="1" x2={x} y2={h - 2} stroke={color} strokeWidth="1.5" />
      </svg>
      <span className={`score ${band}`}>{Math.round(score)}</span>
    </span>
  );
}

/* ── sorting: one hook, reusable by any table ──────────────────────────── */
export function useSort(rows, defaultKey = null, defaultDir = "desc") {
  const [sort, setSort] = React.useState({ key: defaultKey, dir: defaultDir });
  const toggle = (key, numeric = true) => {
    setSort((s) => (s.key === key
      ? { key, dir: s.dir === "asc" ? "desc" : "asc" }
      : { key, dir: numeric ? "desc" : "asc" }));
  };
  const sorted = React.useMemo(() => {
    if (!rows || !sort.key) return rows;
    const copy = [...rows];
    copy.sort((a, b) => {
      const av = a[sort.key], bv = b[sort.key];
      if (av == null && bv == null) return 0;
      if (av == null) return 1;
      if (bv == null) return -1;
      const cmp = typeof av === "number" && typeof bv === "number"
        ? av - bv : String(av).localeCompare(String(bv));
      return sort.dir === "asc" ? cmp : -cmp;
    });
    return copy;
  }, [rows, sort]);
  return { sorted, sort, toggle };
}

export function SortTh({ sortKey, sort, toggle, numeric = true, children }) {
  const active = sort.key === sortKey;
  return (
    <th className="sortable" onClick={() => toggle(sortKey, numeric)}>
      {children}<span className="sort-arrow">{active ? (sort.dir === "asc" ? " ▲" : " ▼") : ""}</span>
    </th>
  );
}

/* ── generic results table ───────────────────────────────────────────── */
const MONEY_COLS = new Set(["amount", "from_amount", "to_amount", "total_reported", "requested_amount"]);
export function DataTable({ columns, rows, onRow }) {
  const { sorted, sort, toggle } = useSort(rows);
  if (!rows?.length) return <div className="empty">No rows returned.</div>;
  return (
    <table className="table">
      <thead>
        <tr>{columns.map((c) => (
          <SortTh key={c} sortKey={c} sort={sort} toggle={toggle} numeric={typeof rows[0][c] === "number"}>
            {c.replaceAll("_", " ")}
          </SortTh>
        ))}</tr>
      </thead>
      <tbody>
        {sorted.map((r, i) => (
          <tr key={i} className={onRow && r.submission_id ? "row-click" : ""}
            onClick={() => onRow && r.submission_id && onRow(r.submission_id)}>
            {columns.map((c) => (
              <td key={c} className={typeof r[c] === "number" ? "num" : ""}>
                {c === "severity" ? <SevStamp sev={r[c]} /> :
                 c === "status" ? <StatusStamp status={r[c]} /> :
                 c === "growth_pct" ? <b className="num">{pct(r[c])}</b> :
                 MONEY_COLS.has(c) ? money(r[c]) : String(r[c] ?? "—")}
              </td>
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export function useAsync(fn, deps) {
  const [state, set] = React.useState({ loading: true });
  React.useEffect(() => {
    let live = true;
    set({ loading: true });
    fn().then(
      (data) => live && set({ loading: false, data }),
      (error) => live && set({ loading: false, error: String(error) })
    );
    return () => { live = false; };
  }, deps);   // eslint-disable-line
  return state;
}

// multipart upload helper for the expanded-scope progress/bills uploads
api.upload = (p, formData) =>
  fetch(p, { method: "POST", credentials: "same-origin", body: formData })
    .then(async (r) => {
      const t = await r.text();
      if (!r.ok) { let m = t; try { m = JSON.parse(t).detail || t; } catch {} const e = new Error(m); e.status = r.status; throw e; }
      return t ? JSON.parse(t) : null;
    });
