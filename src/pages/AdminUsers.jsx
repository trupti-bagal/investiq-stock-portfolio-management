import { useCallback, useEffect, useState } from "react";
import { get, post } from "../api";
import ConfirmDialog from "../components/ConfirmDialog";

function fmtDate(value) {
  if (!value) return "—";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? String(value).slice(0, 10) : date.toLocaleDateString("en-IN");
}

function statusBadge(status) {
  const active = String(status || "ACTIVE").toUpperCase() === "ACTIVE";
  return <span className={`badge ${active ? "badge-success" : "badge-danger"}`}>{status || "ACTIVE"}</span>;
}

export default function AdminUsers() {
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState("ALL");
  const [page, setPage] = useState(1);
  const [result, setResult] = useState({ users: [], total: 0, page: 1, pageSize: 20 });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [refresh, setRefresh] = useState(0);

  const [detail, setDetail] = useState(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [action, setAction] = useState(null);
  const [confirmText, setConfirmText] = useState("");
  const [busy, setBusy] = useState(false);

  const pageSize = 20;

  const loadUsers = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const params = new URLSearchParams({
        search, status: status === "ALL" ? "" : status, page: String(page), pageSize: String(pageSize),
      });
      const data = await get(`/admin/users?${params.toString()}`);
      setResult(data);
    } catch (err) {
      setError(err.message || "Could not load users");
    } finally {
      setLoading(false);
    }
  }, [search, status, page]);

  useEffect(() => {
    const timer = setTimeout(() => { void loadUsers(); }, 250);
    return () => clearTimeout(timer);
  }, [loadUsers, refresh]);

  useEffect(() => { setPage(1); }, [search, status]);

  const openDetail = async (investorId) => {
    setDetailLoading(true);
    setDetail({ investor_id: investorId });
    setError("");
    try {
      setDetail(await get(`/admin/users/${investorId}`));
    } catch (err) {
      setDetail(null);
      setError(err.message || "Could not load user details");
    } finally {
      setDetailLoading(false);
    }
  };

  const confirmStatus = async () => {
    if (!action) return;
    setBusy(true);
    setError("");
    try {
      const response = await post(`/admin/users/${action.user.investor_id}/status`, {
        accountStatus: action.status,
      });
      setNotice(response.message || "Account status updated.");
      setAction(null);
      setConfirmText("");
      setRefresh((value) => value + 1);
      if (detail?.user?.investor_id === action.user.investor_id) setDetail(null);
    } catch (err) {
      setError(err.message || "Could not update account status");
    } finally {
      setBusy(false);
    }
  };

  const pages = Math.max(1, Math.ceil(Number(result.total || 0) / pageSize));
  const deactivating = action?.status === "DEACTIVATED";
  const typedConfirmed = !deactivating || confirmText === "DEACTIVATE";

  return (
    <div className="main-area">
      <div className="topbar">
        <div>
          <div className="topbar-title">User Management</div>
          <div className="topbar-subtitle">Review customer accounts and control sign-in status.</div>
        </div>
      </div>

      <div className="page-content">
        {notice && <div className="auth-success" role="status" onClick={() => setNotice("")}>{notice}</div>}
        {error && <div className="auth-error" role="alert">{error}</div>}

        <div className="card" style={{ marginBottom: 18 }}>
          <div className="card-body">
            <div className="search-filter-row">
              <div className="search-bar" style={{ flex: 1, minWidth: 220 }}>
                <span>🔍</span>
                <input
                  className="form-control"
                  value={search}
                  onChange={(event) => setSearch(event.target.value)}
                  placeholder="Search by name, username or email"
                  aria-label="Search users"
                />
              </div>
              <select className="form-control" style={{ maxWidth: 180 }} value={status} onChange={(event) => setStatus(event.target.value)} aria-label="Account status filter">
                <option value="ALL">All statuses</option>
                <option value="ACTIVE">Active</option>
                <option value="DEACTIVATED">Deactivated</option>
              </select>
              <button
                className="btn btn-outline btn-sm"
                onClick={() => { setSearch(""); setStatus("ALL"); }}
                disabled={!search && status === "ALL"}
              >
                Clear
              </button>
            </div>
          </div>
        </div>

        <div className="card">
          <div className="card-header">
            <div>
              <div className="card-title">Registered Customers</div>
              <div className="card-subtitle">
                {loading ? "Loading…" : `${Number(result.total || 0).toLocaleString("en-IN")} account${Number(result.total || 0) === 1 ? "" : "s"}`}
              </div>
            </div>
          </div>
          <div className="card-body">
            {loading ? (
              <div className="loading-state">Loading users…</div>
            ) : result.users?.length ? (
              <div className="table-wrapper">
                <table>
                  <thead>
                    <tr>
                      <th>Name</th><th>Email</th><th>Username</th><th>Registered</th>
                      <th>Status</th><th>Last Login</th><th>Actions</th>
                    </tr>
                  </thead>
                  <tbody>
                    {result.users.map((user) => (
                      <tr key={user.investor_id}>
                        <td className="td-name">{user.name}</td>
                        <td>{user.email}</td>
                        <td className="td-symbol">{user.username || "—"}</td>
                        <td>{fmtDate(user.registration_date)}</td>
                        <td>{statusBadge(user.account_status)}</td>
                        <td>{fmtDate(user.last_login_at)}</td>
                        <td>
                          <div className="row-actions">
                            <button className="btn btn-ghost btn-sm" onClick={() => openDetail(user.investor_id)}>View</button>
                            <button
                              className={`btn btn-sm ${String(user.account_status || "ACTIVE").toUpperCase() === "ACTIVE" ? "btn-danger" : "btn-success"}`}
                              onClick={() => {
                                setAction({
                                  user,
                                  status: String(user.account_status || "ACTIVE").toUpperCase() === "ACTIVE" ? "DEACTIVATED" : "ACTIVE",
                                });
                                setConfirmText("");
                              }}
                            >
                              {String(user.account_status || "ACTIVE").toUpperCase() === "ACTIVE" ? "Deactivate" : "Reactivate"}
                            </button>
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <div className="empty-state">
                <div className="empty-state-icon">👤</div>
                <p>{search || status !== "ALL" ? "No users match these filters." : "No customer accounts yet."}</p>
              </div>
            )}

            {pages > 1 && (
              <div className="pagination-bar">
                <button className="btn btn-outline btn-sm" disabled={page <= 1} onClick={() => setPage((value) => value - 1)}>← Previous</button>
                <span>Page {page} of {pages}</span>
                <button className="btn btn-outline btn-sm" disabled={page >= pages} onClick={() => setPage((value) => value + 1)}>Next →</button>
              </div>
            )}
          </div>
        </div>

        <ConfirmDialog
          open={Boolean(action)}
          title={deactivating ? "Deactivate account" : "Reactivate account"}
          description={deactivating
            ? `Sign out ${action?.user?.name || "this user"} and block sign-in. Financial history is retained.`
            : `Allow ${action?.user?.name || "this user"} to sign in again. Existing sessions stay signed out.`}
          confirmLabel={deactivating ? "Deactivate" : "Reactivate"}
          danger={deactivating}
          busy={busy}
          disabled={!typedConfirmed}
          confirmationText={deactivating ? "DEACTIVATE" : undefined}
          confirmationValue={confirmText}
          onConfirmationChange={setConfirmText}
          onCancel={() => { if (!busy) { setAction(null); setConfirmText(""); } }}
          onConfirm={confirmStatus}
        />

        {detail && (
          <div className="modal-overlay" onMouseDown={(event) => { if (event.target === event.currentTarget) setDetail(null); }}>
            <div className="modal" role="dialog" aria-modal="true" aria-label="User details">
              <div className="modal-header">
                <div className="card-title">User Details</div>
                <button className="modal-close" type="button" aria-label="Close dialog" onClick={() => setDetail(null)}>×</button>
              </div>
              <div className="modal-body">
                {detailLoading ? (
                  <div className="loading-state">Loading details…</div>
                ) : (
                  <>
                    <div className="detail-table">
                      <div><span>Name</span><strong>{detail.user?.name}</strong></div>
                      <div><span>Email</span><strong>{detail.user?.email}</strong></div>
                      <div><span>Username</span><strong>{detail.user?.username || "—"}</strong></div>
                      <div><span>Risk profile</span><strong>{detail.user?.risk_profile || "—"}</strong></div>
                      <div><span>Registered</span><strong>{fmtDate(detail.user?.registration_date)}</strong></div>
                      <div><span>Account status</span><strong>{detail.user?.account_status || "ACTIVE"}</strong></div>
                      <div><span>Email verified</span><strong>{detail.user?.email_verified ? "Yes" : "No"}</strong></div>
                      <div><span>Last login</span><strong>{fmtDate(detail.user?.last_login_at)}</strong></div>
                    </div>
                    <div className="divider" />
                    <div className="card-title" style={{ fontSize: "0.95rem", marginBottom: 8 }}>Recorded activity</div>
                    <div className="mini-stat-row">
                      {Object.entries(detail.activity || {}).map(([key, value]) => (
                        <div className="mini-stat" key={key}>
                          <span>{key.replace(/([A-Z])/g, " $1")}</span>
                          <strong>{Number(value || 0).toLocaleString("en-IN")}</strong>
                        </div>
                      ))}
                    </div>
                  </>
                )}
              </div>
              <div className="modal-footer">
                <button className="btn btn-outline" type="button" onClick={() => setDetail(null)}>Close</button>
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
