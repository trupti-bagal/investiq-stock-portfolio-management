import { useEffect, useState } from "react";
import {
  Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";
import { download, get } from "../api";

function fmtNumber(value) {
  return Number(value || 0).toLocaleString("en-IN");
}

function fmtDate(value) {
  if (!value) return "—";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? String(value).slice(0, 10) : date.toLocaleDateString("en-IN");
}

const STAT_CARDS = [
  { key: "totalUsers", label: "Total Registered Users", icon: "👥", color: "#eff6ff", hint: "Customer accounts only" },
  { key: "activeUsers", label: "Total Active Users", icon: "✅", color: "#f0fdf4", hint: "Accounts allowed to sign in" },
  { key: "totalTransactions", label: "Total Transactions", icon: "🔄", color: "#f5f3ff", hint: "Recorded buy and sell history" },
  { key: "totalStockHoldings", label: "Total Stock Holdings", icon: "📈", color: "#fff7ed", hint: "Current equity positions" },
  { key: "totalMutualFundInvestments", label: "Mutual Fund Investments", icon: "🏦", color: "#ecfeff", hint: "Current MF positions" },
  { key: "totalSips", label: "Total SIPs", icon: "🔁", color: "#fdf2f8", hint: "Customer SIP plans" },
  { key: "newUsersThisMonth", label: "New Users This Month", icon: "🆕", color: "#fefce8", hint: "Registrations in the current month" },
];

export default function AdminDashboard({ onNavigate }) {
  const [stats, setStats] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    setLoading(true);
    get("/admin/stats")
      .then((data) => { if (active) setStats(data); })
      .catch((err) => { if (active) setError(err.message || "Could not load platform statistics"); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, []);

  const trend = stats?.registrationTrend || [];

  return (
    <div className="main-area">
      <div className="topbar">
        <div>
          <div className="topbar-title">Admin Dashboard</div>
          <div className="topbar-subtitle">Platform activity calculated from live database records.</div>
        </div>
        <div className="topbar-actions">
          <button className="btn btn-outline btn-sm" onClick={async () => {
            try { await download("/admin/export/stats", "investiq-platform-stats.csv"); }
            catch (e) { alert(e.message || "Export failed"); }
          }}>⬇ Export Stats (CSV)</button>
          <button className="btn btn-primary btn-sm" onClick={() => onNavigate("admin-users")}>Manage Users →</button>
        </div>
      </div>

      <div className="page-content">
        {error && <div className="auth-error" role="alert">{error}</div>}
        {loading ? (
          <div className="loading-state">Loading platform statistics…</div>
        ) : stats ? (
          <>
            <div className="stat-grid">
              {STAT_CARDS.map((card) => (
                <div className="stat-card" key={card.key}>
                  <div className="stat-icon" style={{ background: card.color }}>{card.icon}</div>
                  <div className="stat-label">{card.label}</div>
                  <div className="stat-value">{fmtNumber(stats[card.key])}</div>
                  <div className="stat-change neutral metric-help">{card.hint}</div>
                </div>
              ))}
            </div>

            <div className="grid-2" style={{ marginBottom: 20 }}>
              <div className="card">
                <div className="card-header">
                  <div>
                    <div className="card-title">User Registrations</div>
                    <div className="card-subtitle">Last six months · actual registration dates</div>
                  </div>
                </div>
                <div className="card-body">
                  {trend.some((row) => row.count > 0) ? (
                    <ResponsiveContainer width="100%" height={220}>
                      <BarChart data={trend} margin={{ top: 8, right: 8, left: -18, bottom: 0 }}>
                        <CartesianGrid strokeDasharray="3 3" stroke="#f1f5f9" />
                        <XAxis dataKey="label" tick={{ fontSize: 10, fill: "#94a3b8" }} />
                        <YAxis allowDecimals={false} tick={{ fontSize: 10, fill: "#94a3b8" }} />
                        <Tooltip contentStyle={{ borderRadius: 10, border: "1px solid var(--border)" }} />
                        <Bar dataKey="count" name="Registrations" fill="#2563eb" radius={[6, 6, 0, 0]} />
                      </BarChart>
                    </ResponsiveContainer>
                  ) : (
                    <div className="empty-state" style={{ minHeight: 200 }}>
                      <div className="empty-state-icon">📅</div>
                      <p>No customer registrations in the last six months.</p>
                    </div>
                  )}
                </div>
              </div>

              <div className="card">
                <div className="card-header">
                  <div>
                    <div className="card-title">Account Status</div>
                    <div className="card-subtitle">Current customer account states</div>
                  </div>
                </div>
                <div className="card-body">
                  {(stats.accountStatusBreakdown || []).length ? (
                    stats.accountStatusBreakdown.map((row) => {
                      const pct = stats.totalUsers ? Math.round(row.count / stats.totalUsers * 100) : 0;
                      return (
                        <div key={row.status} style={{ marginBottom: 18 }}>
                          <div className="flex-between" style={{ marginBottom: 6 }}>
                            <div>
                              <strong>{row.status}</strong>
                              <div className="form-hint">{fmtNumber(row.count)} of {fmtNumber(stats.totalUsers)} users</div>
                            </div>
                            <strong>{pct}%</strong>
                          </div>
                          <div className="progress-bar">
                            <div className={`progress-fill ${row.status === "Active" ? "bg-success" : ""}`} style={{ width: `${pct}%` }} />
                          </div>
                        </div>
                      );
                    })
                  ) : (
                    <div className="empty-state"><p>No customer accounts yet.</p></div>
                  )}
                </div>
              </div>
            </div>

            <div className="card">
              <div className="card-header">
                <div>
                  <div className="card-title">Recent User Registrations</div>
                  <div className="card-subtitle">Newest customer accounts first</div>
                </div>
                <button className="btn btn-ghost btn-sm" onClick={() => onNavigate("admin-users")}>View all users →</button>
              </div>
              <div className="card-body">
                {stats.recentRegistrations?.length ? (
                  <div className="table-wrapper">
                    <table>
                      <thead>
                        <tr><th>Name</th><th>Email</th><th>Registered</th><th>Status</th><th>Last Login</th></tr>
                      </thead>
                      <tbody>
                        {stats.recentRegistrations.map((user) => (
                          <tr key={user.investor_id}>
                            <td className="td-name">{user.name}</td>
                            <td>{user.email}</td>
                            <td>{fmtDate(user.registration_date)}</td>
                            <td>
                              <span className={`badge ${String(user.account_status || "ACTIVE").toUpperCase() === "ACTIVE" ? "badge-success" : "badge-danger"}`}>
                                {String(user.account_status || "ACTIVE")}
                              </span>
                            </td>
                            <td>{fmtDate(user.last_login_at)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                ) : (
                  <div className="empty-state"><div className="empty-state-icon">👤</div><p>No customer registrations yet.</p></div>
                )}
              </div>
            </div>
          </>
        ) : (
          <div className="error-state">Platform statistics are unavailable.</div>
        )}
      </div>
    </div>
  );
}
