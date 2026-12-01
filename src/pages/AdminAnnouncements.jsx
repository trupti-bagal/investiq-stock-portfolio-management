import { useCallback, useEffect, useState } from "react";
import { del, get, post } from "../api";

function fmtDate(value) {
  if (!value) return "—";
  const d = new Date(value);
  return Number.isNaN(d.getTime()) ? String(value).slice(0, 10) : d.toLocaleString("en-IN");
}

export default function AdminAnnouncements() {
  const [title, setTitle] = useState("");
  const [message, setMessage] = useState("");
  const [audience, setAudience] = useState("ALL");
  const [expiresAt, setExpiresAt] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [items, setItems] = useState([]);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const data = await get("/admin/announcements");
      setItems(data.announcements || []);
    } catch (e) {
      setError(e.message || "Could not load announcements");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const res = await post("/admin/announcements", {
        title, message, audience, expiresAt: expiresAt || undefined,
      });
      setNotice(`Announcement created (${res.recipients} recipients).`);
      setTitle("");
      setMessage("");
      setExpiresAt("");
      load();
    } catch (e2) {
      setError(e2.message || "Could not create announcement");
    } finally {
      setBusy(false);
    }
  };

  const remove = async (id) => {
    if (!window.confirm("Delete this announcement and its notifications?")) return;
    try {
      await del(`/admin/announcements/${id}`);
      setNotice("Announcement deleted.");
      load();
    } catch (e) {
      setError(e.message || "Could not delete announcement");
    }
  };

  return (
    <div className="main-area">
      <div className="topbar">
        <div>
          <div className="topbar-title">Notification Center</div>
          <div className="topbar-subtitle">Create announcements and send in-app notifications to users.</div>
        </div>
      </div>
      <div className="page-content">
        {notice && <div className="auth-success" role="status" onClick={() => setNotice("")}>{notice}</div>}
        {error && <div className="auth-error" role="alert">{error}</div>}

        <div className="card" style={{ marginBottom: 18 }}>
          <div className="card-header"><div className="card-title">New Announcement</div></div>
          <div className="card-body">
            <form onSubmit={submit}>
              <div className="form-group">
                <label className="form-label">Title</label>
                <input className="form-control" value={title} onChange={(e) => setTitle(e.target.value)} required />
              </div>
              <div className="form-group">
                <label className="form-label">Message</label>
                <textarea className="form-control" rows={4} value={message} onChange={(e) => setMessage(e.target.value)} required />
              </div>
              <div className="form-grid-3">
                <div className="form-group">
                  <label className="form-label">Audience</label>
                  <select className="form-control" value={audience} onChange={(e) => setAudience(e.target.value)}>
                    <option value="ALL">All customers</option>
                    <option value="ACTIVE">Active customers only</option>
                  </select>
                </div>
                <div className="form-group">
                  <label className="form-label">Expires (optional)</label>
                  <input type="date" className="form-control" value={expiresAt} onChange={(e) => setExpiresAt(e.target.value)} />
                </div>
              </div>
              <button className="btn btn-primary btn-sm" type="submit" disabled={busy}>{busy ? "Sending…" : "Send announcement"}</button>
            </form>
          </div>
        </div>

        <div className="card">
          <div className="card-header">
            <div>
              <div className="card-title">Announcements</div>
              <div className="card-subtitle">{loading ? "Loading…" : `${items.length} created`}</div>
            </div>
          </div>
          <div className="card-body">
            {loading ? <div className="loading-state">Loading…</div> : items.length ? (
              <div className="table-wrapper">
                <table>
                  <thead><tr><th>Title</th><th>Audience</th><th>Created</th><th>Expires</th><th>Actions</th></tr></thead>
                  <tbody>
                    {items.map((a) => (
                      <tr key={a.announcement_id}>
                        <td className="td-name">{a.title}</td>
                        <td>{a.audience}</td>
                        <td>{fmtDate(a.created_at)}</td>
                        <td>{a.expires_at ? fmtDate(a.expires_at) : "—"}</td>
                        <td><button className="btn btn-danger btn-sm" onClick={() => remove(a.announcement_id)}>Delete</button></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : <div className="empty-state"><p>No announcements yet.</p></div>}
          </div>
        </div>
      </div>
    </div>
  );
}