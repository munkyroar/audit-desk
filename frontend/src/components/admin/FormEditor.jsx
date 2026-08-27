import React from "react";
import { api } from "../../ui.jsx";

const FIELD_TYPES = ["text", "email", "textarea", "number", "select", "checkbox", "date"];
const EDITABLE_FORMS = [
  ["signup", "Signup form", "Fields a new user fills in when requesting access."],
  ["upload", "Upload form", "Extra fields shown on the user submission screen."],
];

function blankField() {
  return { name: "", label: "", type: "text", required: false, help: "", options: [] };
}

export default function FormEditor() {
  const [formKey, setFormKey] = React.useState("signup");
  const [title, setTitle] = React.useState("");
  const [fields, setFields] = React.useState([]);
  const [status, setStatus] = React.useState({ loading: true });

  const load = React.useCallback((key) => {
    setStatus({ loading: true });
    api.get(`/api/admin/forms/${key}`).then(
      (f) => { setTitle(f.title || ""); setFields(f.fields || []); setStatus({ loading: false }); },
      // 404 = form not created yet; start from a blank canvas
      () => { setTitle(""); setFields([]); setStatus({ loading: false }); }
    );
  }, []);

  React.useEffect(() => { load(formKey); }, [formKey, load]);

  const patch = (i, key, val) =>
    setFields((fs) => fs.map((f, j) => (j === i ? { ...f, [key]: val } : f)));
  const move = (i, dir) =>
    setFields((fs) => {
      const j = i + dir;
      if (j < 0 || j >= fs.length) return fs;
      const copy = [...fs];
      [copy[i], copy[j]] = [copy[j], copy[i]];
      return copy;
    });
  const remove = (i) => setFields((fs) => fs.filter((_, j) => j !== i));
  const add = () => setFields((fs) => [...fs, blankField()]);

  const save = async () => {
    // basic client-side guard: names must be present + unique
    const names = fields.map((f) => f.name.trim());
    if (names.some((n) => !n)) return setStatus({ loading: false, err: "Every field needs a name." });
    if (new Set(names).size !== names.length)
      return setStatus({ loading: false, err: "Field names must be unique." });
    setStatus({ loading: false, saving: true });
    try {
      const cleaned = fields.map((f) => ({
        ...f,
        name: f.name.trim(),
        options: f.type === "select"
          ? (Array.isArray(f.options) ? f.options : String(f.options).split(",").map((s) => s.trim()).filter(Boolean))
          : undefined,
      }));
      await api.put(`/api/admin/forms/${formKey}`, { title: title || formKey, fields: cleaned });
      setStatus({ loading: false, ok: "Saved. The portal picks this up immediately." });
    } catch (e) {
      setStatus({ loading: false, err: String(e.message || e) });
    }
  };

  const meta = EDITABLE_FORMS.find(([k]) => k === formKey);

  return (
    <>
      <h1 className="page-title">Form editor</h1>
      <p className="page-sub">
        Change the fields users see — no redeploy. Edits save straight to the database
        and both portals render from this definition.
      </p>

      <div className="seg" style={{ marginBottom: 14 }}>
        {EDITABLE_FORMS.map(([k, label]) => (
          <button key={k} className={"seg-btn" + (formKey === k ? " active" : "")}
            onClick={() => setFormKey(k)}>{label}</button>
        ))}
      </div>

      {status.loading ? <p className="mut">Loading…</p> : (
        <div className="panel">
          <label className="fld">
            <span className="fld-lbl">Form title</span>
            <input className="inp" value={title} onChange={(e) => setTitle(e.target.value)}
              placeholder={meta ? meta[1] : formKey} />
          </label>
          <p className="small mut" style={{ margin: "2px 0 14px" }}>{meta && meta[2]}</p>

          {fields.length === 0 && <div className="empty">No fields yet — add one below.</div>}

          {fields.map((f, i) => (
            <div key={i} className="field-row">
              <div className="field-grid">
                <label className="fld">
                  <span className="fld-lbl">Field name (key)</span>
                  <input className="inp code" value={f.name}
                    onChange={(e) => patch(i, "name", e.target.value.replace(/\s/g, "_"))}
                    placeholder="full_name" />
                </label>
                <label className="fld">
                  <span className="fld-lbl">Label (shown to user)</span>
                  <input className="inp" value={f.label}
                    onChange={(e) => patch(i, "label", e.target.value)} placeholder="Full name" />
                </label>
                <label className="fld">
                  <span className="fld-lbl">Type</span>
                  <select className="inp" value={f.type}
                    onChange={(e) => patch(i, "type", e.target.value)}>
                    {FIELD_TYPES.map((t) => <option key={t} value={t}>{t}</option>)}
                  </select>
                </label>
                <label className="fld chk">
                  <input type="checkbox" checked={!!f.required}
                    onChange={(e) => patch(i, "required", e.target.checked)} />
                  <span>Required</span>
                </label>
              </div>

              {f.type === "select" && (
                <label className="fld">
                  <span className="fld-lbl">Options (comma-separated)</span>
                  <input className="inp" value={Array.isArray(f.options) ? f.options.join(", ") : f.options || ""}
                    onChange={(e) => patch(i, "options", e.target.value.split(",").map((s) => s.trim()))} />
                </label>
              )}

              <label className="fld">
                <span className="fld-lbl">Help text (optional)</span>
                <input className="inp" value={f.help || ""}
                  onChange={(e) => patch(i, "help", e.target.value)} />
              </label>

              <div className="field-actions">
                <button className="btn xs" onClick={() => move(i, -1)} disabled={i === 0} title="Move up">↑</button>
                <button className="btn xs" onClick={() => move(i, 1)} disabled={i === fields.length - 1} title="Move down">↓</button>
                <button className="btn xs danger" onClick={() => remove(i)}>Remove</button>
              </div>
            </div>
          ))}

          <div style={{ display: "flex", gap: 10, marginTop: 14 }}>
            <button className="btn" onClick={add}>+ Add field</button>
            <button className="btn primary" onClick={save} disabled={status.saving}>
              {status.saving ? "Saving…" : "Save form"}
            </button>
          </div>

          {status.err && <div className="note err">{status.err}</div>}
          {status.ok && <div className="note ok">{status.ok}</div>}
        </div>
      )}
    </>
  );
}
