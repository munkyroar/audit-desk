const base = "";

async function req(path, opts) {
  const r = await fetch(base + path, { credentials: "same-origin", ...opts });
  const text = await r.text();
  if (!r.ok) {
    let msg = text;
    try { msg = JSON.parse(text).detail || text; } catch { /* plain text */ }
    const err = new Error(msg || r.statusText);
    err.status = r.status;
    throw err;
  }
  return text ? JSON.parse(text) : null;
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
  // multipart form upload (files + fields); browser sets the boundary header
  upload: (p, formData) => req(p, { method: "POST", body: formData }),
};

export const money = (x) =>
  x == null ? "—" : "$" + Number(x).toLocaleString("en-US", { maximumFractionDigits: 2 });

// See frontend/src/ui.jsx's fmtPKT for why: the backend returns UTC timestamps
// (some naive, some with an explicit offset) and every viewer is in Pakistan,
// so always render in Asia/Karachi rather than trusting the browser's locale.
export function fmtPKT(input) {
  if (input == null || input === "") return "—";
  let s = String(input).trim();
  if (!/[zZ]|[+-]\d{2}:?\d{2}$/.test(s)) {
    s = s.replace(" ", "T") + "Z";
  }
  const d = new Date(s);
  if (isNaN(d.getTime())) return String(input);
  return d.toLocaleString("en-US", {
    timeZone: "Asia/Karachi",
    year: "numeric", month: "short", day: "numeric",
    hour: "2-digit", minute: "2-digit",
  }) + " PKT";
}
