import React from "react";
import { api, useAsync } from "../../ui.jsx";

const SECTIONS = ["summary", "findings", "evidence", "recommendations", "signoff"];

function Editor({ tpl, onSaved }) {
  const [name, setName] = React.useState(tpl?.name || "");
  const [key, setKey] = React.useState(tpl?.key || "");
  const [description, setDescription] = React.useState(tpl?.description || "");
  const [accent, setAccent] = React.useState(tpl?.layout?.accent || "#D99A3D");
  const [sections, setSections] = React.useState(tpl?.layout?.sections || ["summary", "findings"]);
  const [showEvidence, setShowEvidence] = React.useState(tpl?.layout?.show_evidence ?? true);
  const [isActive, setIsActive] = React.useState(tpl?.is_active ?? true);
  const [msg, setMsg] = React.useState(null);

  const toggleSection = (s) =>
    setSections((cur) => cur.includes(s) ? cur.filter((x) => x !== s) : [...cur, s]);

  const save = async () => {
    const k = (key || name).trim().toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_|_$/g, "");
    if (!k) return setMsg({ err: "Give the pattern a name." });
    try {
      await api.put(`/api/admin/templates/${k}`, {
        name: name || k, description,
        layout: { sections, accent, show_evidence: showEvidence },
        is_active: isActive,
      });
      setMsg({ ok: "Saved." });
      onSaved();
    } catch (e) { setMsg({ err: String(e.message || e) }); }
  };

  return (
    <div className="panel">
      <div className="field-grid">
        <label className="fld">
          <span className="fld-lbl">Pattern name</span>
          <input className="inp" value={name} onChange={(e) => setName(e.target.value)}
            placeholder="Standard Findings Letter" />
        </label>
        <label className="fld">
          <span className="fld-lbl">Key {tpl && "(fixed)"}</span>
          <input className="inp code" value={key} disabled={!!tpl}
            onChange={(e) => setKey(e.target.value)} placeholder="auto from name" />
        </label>
        <label className="fld">
          <span className="fld-lbl">Accent color</span>
          <input className="inp" type="color" value={accent}
            onChange={(e) => setAccent(e.target.value)} style={{ height: 34, padding: 2 }} />
        </label>
        <label className="fld chk">
          <input type="checkbox" checked={isActive} onChange={(e) => setIsActive(e.target.checked)} />
          <span>Active (offered to users)</span>
        </label>
      </div>

      <label className="fld">
        <span className="fld-lbl">Description (users see this)</span>
        <input className="inp" value={description} onChange={(e) => setDescription(e.target.value)} />
      </label>

      <div className="fld">
        <span className="fld-lbl">Sections included</span>
        <div className="chip-row">
          {SECTIONS.map((s) => (
            <button key={s} className={"chip" + (sections.includes(s) ? " on" : "")}
              onClick={() => toggleSection(s)}>{s}</button>
          ))}
        </div>
      </div>

      <label className="fld chk">
        <input type="checkbox" checked={showEvidence} onChange={(e) => setShowEvidence(e.target.checked)} />
        <span>Include structured evidence under each finding</span>
      </label>

      <div style={{ marginTop: 12 }}>
        <button className="btn primary" onClick={save}>Save pattern</button>
      </div>
      {msg?.err && <div className="note err">{msg.err}</div>}
      {msg?.ok && <div className="note ok">{msg.ok}</div>}
    </div>
  );
}

export default function TemplateEditor() {
  const [tick, setTick] = React.useState(0);
  const { data, loading } = useAsync(() => api.get("/api/admin/templates"), [tick]);
  const [editing, setEditing] = React.useState(null);   // null | "new" | tpl object
  const reload = () => { setEditing(null); setTick((t) => t + 1); };

  const del = async (key) => {
    if (!window.confirm(`Delete pattern "${key}"?`)) return;
    await api.del(`/api/admin/templates/${key}`);
    setTick((t) => t + 1);
  };

  return (
    <>
      <h1 className="page-title">Report patterns</h1>
      <p className="page-sub">
        The report layouts a user can choose from when requesting a findings report.
        Toggle a pattern inactive to hide it without deleting it.
      </p>

      {editing ? (
        <>
          <button className="btn" style={{ marginBottom: 12 }} onClick={() => setEditing(null)}>← Back to list</button>
          <Editor tpl={editing === "new" ? null : editing} onSaved={reload} />
        </>
      ) : (
        <>
          <button className="btn primary" style={{ marginBottom: 14 }} onClick={() => setEditing("new")}>
            + New pattern
          </button>
          {loading ? <p className="mut">Loading…</p> : (
            <table className="table">
              <thead><tr><th>Name</th><th>Key</th><th>Sections</th><th>Active</th><th></th></tr></thead>
              <tbody>
                {data?.map((t) => (
                  <tr key={t.key}>
                    <td><b>{t.name}</b><div className="small mut">{t.description}</div></td>
                    <td className="code">{t.key}</td>
                    <td className="small">{(t.layout?.sections || []).join(", ") || "—"}</td>
                    <td>{t.is_active ? <span className="stamp ok">active</span> : <span className="stamp plain">hidden</span>}</td>
                    <td style={{ whiteSpace: "nowrap" }}>
                      <button className="btn xs" onClick={() => setEditing(t)}>Edit</button>{" "}
                      <button className="btn xs danger" onClick={() => del(t.key)}>Delete</button>
                    </td>
                  </tr>
                ))}
                {!data?.length && <tr><td colSpan={5} className="empty">No patterns yet.</td></tr>}
              </tbody>
            </table>
          )}
        </>
      )}
    </>
  );
}
