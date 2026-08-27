import React from "react";
import { api } from "../ui.js";

export default function ContactInfo() {
  const [f, setF] = React.useState({ organization: "", phone: "", address: "", website: "" });
  const [msg, setMsg] = React.useState(null);
  React.useEffect(() => {
    api.get("/api/contact").then((d) => setF({
      organization: d.organization || "", phone: d.phone || "",
      address: d.address || "", website: d.website || "" })).catch(() => {});
  }, []);
  const save = async () => {
    setMsg(null);
    try { await api.put("/api/contact", { ...f, extra: {} }); setMsg("Saved."); }
    catch (e) { setMsg(String(e.message || e)); }
  };
  return (
    <div className="contact-center">
      <div className="panel">
        <h3 style={{ textAlign: "center" }}>Contact information</h3>
        <label className="fld"><span className="fld-lbl">Organization</span>
          <input className="inp inp-lg" value={f.organization} onChange={(e) => setF({ ...f, organization: e.target.value })} /></label>
        <label className="fld"><span className="fld-lbl">Phone</span>
          <input className="inp inp-lg" value={f.phone} onChange={(e) => setF({ ...f, phone: e.target.value })} /></label>
        <label className="fld"><span className="fld-lbl">Address</span>
          <input className="inp inp-lg" value={f.address} onChange={(e) => setF({ ...f, address: e.target.value })} /></label>
        <label className="fld"><span className="fld-lbl">Website</span>
          <input className="inp inp-lg" value={f.website} onChange={(e) => setF({ ...f, website: e.target.value })} /></label>
        <button className="btn primary" onClick={save} style={{ width: "100%" }}>Save</button>
        {msg && <div className="note">{msg}</div>}
      </div>
    </div>
  );
}
