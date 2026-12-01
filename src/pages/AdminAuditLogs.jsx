import { useCallback, useEffect, useState } from "react";
import { get } from "../api";

function fmtDate(value) {
  if (!value) return "—";
  const d = new Date(value);
  return Number.isNaN(d.getTime()) ? String(value).slice(0, 19) : d.toLocaleString("en-IN");
}

export default function AdminAuditLogs() {
  const [page, setPage] = useState(1);
  const [result, setResult] = useState({ logs: [], total: 0, page: 1, pageSize: 25 });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const params = new URLSearchParams({ page: String(page), pageSize: "25" });
      const data = await get(`/admin/audit-logs?${params.toString()}`);
      setResult(data);
    } catch (e) {
      setError(e.message || "Could not load audit logs");
    } finally {
      setLoading(false);
    }
  }, [page]);

  useEffect(() => { load(); }, [load]);

  const pages = Math.max(1, Math.ceil(Number(result.total || 0) / 25));

  return (
    <div className="main-area">
      <div className="topbar">
        <div>
          <div className="topbar-title">Audit Logs</div>
          <div className="topbar-subtitle">Admin actions with timestamps and admin identification.</div>
        </div>
      </div>
      <div className="page-content">
        {error && <div className="auth-error" role="alert">{error}</div>}
        <div className="card">
          <div className="card-header">
            <div>
              <div className="card-title">Admin Audit Trail</div>
              <div className="card-subtitle">{loading ? "Loading…" : `${Number(result.total || 0).toLocaleString("en-IN")} entries`}</div>
            </div>
          </div>
          <div className="card-body">
            {loading ? <div className="loading-state">Loading…</div> : result.logs?.length ? (
              <div className="table-wrapper">
                <table>
                  <thead><tr><th>Time</th><th>Admin</th><th>Action</th><th>Target</th><th>Details</th></tr></thead>
                  <tbody>
                    {result.logs.map((l) => (
                      <tr key={l.audit_id}>
                        <td>{fmtDate(l.created_at)}</td>
                        <td>{l.admin_name || l.admin_email || `#${l.admin_id}`}</td>
                        <td className="td-symbol">{l.action}</td>
                        <td>{l.target_type ? `${l.target_type} #${l.target_id || ""}` : "—"}</td>
                        <td>{l.details || "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : <div className="empty-state"><p>No audit entries yet.</p></div>}
            {pages > 1 && (
              <div className="pagination-bar">
                <button className="btn btn-outline btn-sm" disabled={page <= 1} onClick={() => setPage((v) => v - 1)}>← Previous</button>
                <span>Page {page} of {pages}</span>
                <button className="btn btn-outline btn-sm" disabled={page >= pages} onClick={() => setPage((v) => v + 1)}>Next →</button>
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}