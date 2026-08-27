import React from "react";

// Renders one field from a super-admin form definition.
export default function DynamicField({ field, value, onChange }) {
  const { name, label, type, required, help, options } = field;
  const common = {
    className: "inp",
    value: value ?? "",
    onChange: (e) => onChange(name, e.target.value),
    required,
  };
  return (
    <label className="fld">
      <span className="fld-lbl">{label || name}{required && <span className="req"> *</span>}</span>
      {type === "textarea" ? (
        <textarea {...common} />
      ) : type === "select" ? (
        <select {...common}>
          <option value="">Select…</option>
          {(options || []).map((o) => <option key={o} value={o}>{o}</option>)}
        </select>
      ) : type === "checkbox" ? (
        <input type="checkbox" checked={!!value}
          onChange={(e) => onChange(name, e.target.checked)} />
      ) : (
        <input type={type === "number" ? "number" : type === "date" ? "date" : "text"} {...common} />
      )}
      {help && <span className="fld-help">{help}</span>}
    </label>
  );
}
