import { useEffect, useMemo, useState } from "react";
import { download, get, post } from "../api";
import { useApp } from "../context/AppContext";
import { greetingForUser } from "../utils/greeting";
import {
  AreaChart, Area, XAxis, YAxis, CartesianGrid, Tooltip,
  ResponsiveContainer, PieChart, Pie, Cell,
} from "recharts";

const COLORS = ["#2563eb", "#16a34a", "#d97706", "#7c3aed", "#0891b2", "#db2777", "#65a30d", "#dc2626"];
const missing = (n) => n == null || Number.isNaN(Number(n));
const fmt = (n) => (missing(n) ? "Not Available" : "₹" + Number(n).toLocaleString("en-IN", { maximumFractionDigits: 2 }));
const fmtK = (n) => {
  if (missing(n)) return "Not Available";
  const a = Math.abs(n);
  if (a >= 100000) return (n < 0 ? "-" : "") + "₹" + (a / 100000).toFixed(2) + "L";
  if (a >= 1000) return (n < 0 ? "-" : "") + "₹" + (a / 1000).toFixed(1) + "K";
  return (n < 0 ? "-" : "") + "₹" + a.toFixed(0);
};
const sign = (n, text) => (missing(n) ? "Not Available" : `${Number(n) >= 0 ? "+" : ""}${text}`);
const tone = (n) => (missing(n) ? "" : Number(n) >= 0 ? "text-success" : "text-danger");
const fmtUnits = (n) => (missing(n) ? "Not Available"
  : Number(n).toLocaleString("en-IN", { maximumFractionDigits: 4 }));
const signedMoney = (n) => (missing(n) ? "Not Available"
  : `${Number(n) < 0 ? "−" : Number(n) > 0 ? "+" : ""}${fmt(Math.abs(Number(n)))}`);
const signedPct = (n) => (missing(n) ? "Not Available"
  : `${Number(n) < 0 ? "−" : Number(n) > 0 ? "+" : ""}${Math.abs(Number(n)).toFixed(2)}%`);

function AllocationCard({ title, subtitle, data, emptyText }) {
  const total = data.reduce((a, d) => a + d.value, 0);
  return (
    <div className="card">
      <div className="card-header">
        <div><div className="card-title">{title}</div><div className="card-subtitle">{subtitle}</div></div>
      </div>
      <div className="card-body" style={{ display: "flex", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
        {data.length ? (
          <>
            <ResponsiveContainer width="50%" minWidth={160} height={170}>
              <PieChart>
                <Pie data={data} cx="50%" cy="50%" innerRadius={42} outerRadius={70} paddingAngle={3} dataKey="value">
                  {data.map((_, i) => <Cell key={i} fill={COLORS[i % COLORS.length]} />)}
                </Pie>
                <Tooltip formatter={(v) => fmt(v)} />
              </PieChart>
            </ResponsiveContainer>
            <div style={{ flex: 1, minWidth: 130 }}>
              {data.map((d, i) => (
                <div key={d.name} className="legend-row">
                  <span className="legend-dot" style={{ background: COLORS[i % COLORS.length] }} />
                  <span className="legend-name">{d.name}</span>
                  <strong>{total ? (d.value / total * 100).toFixed(1) : "0.0"}%</strong>
                </div>
              ))}
            </div>
          </>
        ) : <div className="empty-state"><p>{emptyText}</p></div>}
      </div>
    </div>
  );
}

export default function Dashboard({ onNavigate }) {
  const {
    holdings, transactions, goals, dividends, sips, sipSummary, currentPortfolioId, user,
    fetchValuation, fetchValuationHistory, dataVersion,
  } = useApp();
  const [valuation, setValuation] = useState(null);
  const [history, setHistory] = useState([]);
  const [notifications, setNotifications] = useState({ notifications: [], unread: 0 });
  // The greeting follows India time and refreshes while the page stays open.
  const [now, setNow] = useState(() => new Date());

  useEffect(() => {
    const refresh = () => setNow(new Date());
    const timer = setInterval(refresh, 60_000);
    document.addEventListener("visibilitychange", refresh);
    return () => {
      clearInterval(timer);
      document.removeEventListener("visibilitychange", refresh);
    };
  }, []);

  useEffect(() => {
    if (!currentPortfolioId) return;
    let alive = true;
    setValuation(null);
    fetchValuation()
      .then((v) => { if (alive) setValuation(v); })
      .catch(() => { if (alive) setValuation(null); });
    fetchValuationHistory()
      .then((d) => { if (alive) setHistory(d.history || []); })
      .catch(() => { if (alive) setHistory([]); });
    return () => { alive = false; };
  }, [currentPortfolioId, holdings.length, dataVersion, fetchValuation, fetchValuationHistory]);

  useEffect(() => {
    let alive = true;
    get("/notifications")
      .then((d) => { if (alive) setNotifications(d); })
      .catch(() => {});
    return () => { alive = false; };
  }, []);

  const assetAllocation = useMemo(() => {
    const map = {};
    (valuation?.holdings || []).forEach((h) => {
      const key = h.assetCategory || "Other";
      map[key] = (map[key] || 0) + Number(h.totalInvestment || 0);
    });
    return Object.entries(map).map(([name, value]) => ({ name, value: Math.round(value * 100) / 100 }));
  }, [valuation]);

  const sectorAllocation = useMemo(() => {
    const map = {};
    (valuation?.holdings || []).forEach((h) => {
      const key = h.sector || "Other";
      map[key] = (map[key] || 0) + Number(h.totalInvestment || 0);
    });
    return Object.entries(map).map(([name, value]) => ({ name, value: Math.round(value * 100) / 100 }));
  }, [valuation]);

  const totalGoalTarget = goals.reduce((a, g) => a + Number(g.targetAmount || 0), 0);
  const totalGoalSaved = goals.reduce((a, g) => a + Number(g.currentAmount || 0), 0);
  const goalProgress = totalGoalTarget ? Math.min(100, Math.round(totalGoalSaved / totalGoalTarget * 100)) : 0;
  const activeSips = sips.filter((s) => String(s.sipStatus || s.status || "").toUpperCase() === "ACTIVE");
  const sipMonthly = activeSips.reduce((a, s) => a + Number(s.amount || 0), 0);
  const dividendTotal = valuation?.dividendIncome ?? dividends.reduce((a, d) => a + Number(d.amount || 0), 0);
  const needsPrices = valuation?.assetsNeedingPrice || 0;
  const incomplete = valuation ? !valuation.valuationComplete : false;

  const tooltip = ({ active, payload, label }) => active && payload?.length ? (
    <div className="chart-tooltip">
      <div>{String(label).slice(0, 10)}</div>
      <strong>{fmtK(payload[0].value)}</strong>
      <div className="form-hint">Recorded prices only</div>
    </div>
  ) : null;

  return (
    <div className="main-area" style={{ overflow: "hidden", display: "flex", flexDirection: "column" }}>
      <div className="topbar">
        <div>
          <div className="topbar-title dashboard-greeting">{greetingForUser(user, now)}</div>
          <div className="topbar-subtitle">Here's your portfolio at a glance.</div>
        </div>
        <div className="topbar-actions">
          <button className="btn btn-outline btn-sm" onClick={async () => {
            try { await download("/export/portfolio-report", "investiq-portfolio-report.pdf"); }
            catch (e) { alert(e.message || "Report download failed"); }
          }}>📄 Download Portfolio Report (PDF)</button>
          <button className="btn btn-success btn-sm" onClick={() => onNavigate("pricehistory")}>💹 Update Prices</button>
          <button className="btn btn-primary btn-sm" onClick={() => onNavigate("buysell")}>+ Buy / Sell</button>
        </div>
      </div>

      <div className="page-content">
        {notifications.unread > 0 && (
          <div className="card" style={{ marginBottom: 16 }}>
            <div className="card-header">
              <div><div className="card-title">Notifications</div><div className="card-subtitle">{notifications.unread} unread</div></div>
              <button className="btn btn-ghost btn-sm" onClick={async () => {
                try { await post("/notifications/read-all"); setNotifications((p) => ({ ...p, unread: 0, notifications: p.notifications.map((n) => ({ ...n, is_read: 1 })) })); }
                catch { /* ignore */ }
              }}>Mark all read</button>
            </div>
            <div className="card-body" style={{ padding: "12px 0 0" }}>
              {notifications.notifications.filter((n) => !n.is_read).slice(0, 5).map((n) => (
                <div key={n.notification_id} className="summary-row">
                  <div>
                    <div className="summary-title">{n.title}</div>
                    <div className="form-hint">{n.message}</div>
                  </div>
                  <button className="btn btn-ghost btn-sm" onClick={async () => {
                    try { await post(`/notifications/${n.notification_id}/read`); setNotifications((p) => ({ ...p, unread: Math.max(0, p.unread - 1), notifications: p.notifications.map((x) => x.notification_id === n.notification_id ? { ...x, is_read: 1 } : x) })); }
                    catch { /* ignore */ }
                  }}>Mark read</button>
                </div>
              ))}
            </div>
          </div>
        )}
        <div className="info-strip" style={{ marginBottom: 16 }}>
          <strong>How to read this page:</strong> Total Investment is the cost of assets you still own.
          Returns are unrealised changes at your latest <em>manually recorded</em> prices. Realised profits from sales and
          dividends are shown separately and are never mixed in.
        </div>

        {incomplete && (
          <div className="valuation-banner">
            <div>
              <strong>Update your asset prices to calculate your current portfolio valuation.</strong>
              <div className="form-hint" style={{ marginTop: 4 }}>
                {needsPrices} asset{needsPrices === 1 ? "" : "s"} still need a price. Partial values are not shown as complete returns.
              </div>
            </div>
            <button className="btn btn-success" onClick={() => onNavigate("pricehistory")}>Update Prices →</button>
          </div>
        )}

        <div className="stat-grid">
          <div className="stat-card">
            <div className="stat-icon" style={{ background: "#eff6ff" }}>💰</div>
            <div className="stat-label">Total Investment</div>
            <div className="stat-value">{fmtK(valuation?.totalInvestment)}</div>
            <div className="stat-change neutral metric-help">Cost basis of assets you still hold</div>
          </div>
          <div className="stat-card">
            <div className="stat-icon" style={{ background: incomplete ? "#f1f5f9" : "#f0fdf4" }}>📊</div>
            <div className="stat-label">Current Valuation</div>
            <div className="stat-value">{fmtK(valuation?.currentValuation)}</div>
            <div className="stat-change neutral metric-help">
              {incomplete ? "Waiting for price updates" : `Latest prices as of ${valuation?.lastPriceDate || "—"}`}
            </div>
          </div>
          <div className="stat-card">
            <div className="stat-icon" style={{ background: valuation?.totalReturns == null ? "#f1f5f9" : (valuation.totalReturns >= 0 ? "#f0fdf4" : "#fef2f2") }}>
              {valuation?.totalReturns == null ? "📊" : (valuation.totalReturns >= 0 ? "📈" : "📉")}
            </div>
            <div className="stat-label">Total Returns</div>
            <div className={`stat-value ${tone(valuation?.totalReturns)}`}>
              {sign(valuation?.totalReturns, fmtK(valuation?.totalReturns))}
            </div>
            <div className="stat-change neutral metric-help">Current valuation − total investment</div>
          </div>
          <div className="stat-card">
            <div className="stat-icon" style={{ background: "#f5f3ff" }}>📈</div>
            <div className="stat-label">Returns %</div>
            <div className={`stat-value ${tone(valuation?.returnsPercentage)}`}>
              {sign(valuation?.returnsPercentage, `${Math.abs(valuation?.returnsPercentage ?? 0).toFixed(2)}%`)}
            </div>
            <div className="stat-change neutral metric-help">Returns ÷ investment × 100</div>
          </div>
        </div>

        <div className="mini-stat-row">
          <div className="mini-stat"><span>Holdings</span><strong>{valuation?.holdingCount ?? holdings.length}</strong></div>
          <div className="mini-stat" onClick={() => onNavigate("pricehistory")}>
            <span>Awaiting price updates</span>
            <strong className={needsPrices ? "text-danger" : "text-success"}>{needsPrices}</strong>
          </div>
          <div className="mini-stat"><span>Last valuation update</span><strong>{valuation?.lastValuationUpdateDate || "Not Available"}</strong></div>
          <div className="mini-stat" onClick={() => onNavigate("dividends")}>
            <span>Dividend income</span><strong className="text-success">{fmtK(dividendTotal)}</strong>
          </div>
          <div className="mini-stat" onClick={() => onNavigate("sips")}>
            <span>Active SIPs</span><strong>{activeSips.length} · {fmtK(sipMonthly)}/mo</strong>
            <div className="form-hint">
              Next due {sipSummary.nextInstalmentDate || "Not scheduled"} · {sipSummary.pendingInstallments} pending
            </div>
          </div>
          <div className="mini-stat" onClick={() => onNavigate("goals")}>
            <span>Goals progress</span><strong>{goalProgress}%</strong>
          </div>
        </div>

        <div className="card" style={{ marginBottom: 20 }}>
          <div className="card-header">
            <div>
              <div className="card-title">SIP Tracking</div>
              <div className="card-subtitle">SIP-only view · separate from portfolio investment and returns</div>
            </div>
            <div className="sip-status-line">
              {sips.length > 0 && (
                <span className={`sip-status ${String(sipSummary.overallStatus).toLowerCase()}`}>
                  {sipSummary.overallStatus}
                </span>
              )}
              <button className="btn btn-ghost btn-sm" onClick={() => onNavigate("sips")}>View SIPs →</button>
            </div>
          </div>
          <div className="card-body">
            {sips.length === 0 ? (
              <div className="empty-state" style={{ minHeight: 120 }}>
                <div className="empty-state-icon">📆</div>
                <p>No SIPs yet. Create a SIP to track instalments, units and NAV here.</p>
              </div>
            ) : (
              <>
                <div className="table-wrapper" style={{ marginBottom: 12 }}>
                  <table>
                    <thead><tr>
                      <th>Fund</th><th>Monthly</th><th>Start date</th><th>Expected till date</th>
                      <th>Actual invested</th><th>Total units</th><th>Current value</th>
                      <th>Profit / loss</th><th>Next instalment</th><th>Status</th>
                    </tr></thead>
                    <tbody>
                      {sips.map((sip) => {
                        const incomplete = !!sip.valuationPending || sip.latestNav == null;
                        const pnl = sip.profitLoss ?? sip.returns;
                        const status = sip.sipStatus || sip.status;
                        return (
                          <tr key={sip.sip_id}>
                            <td><strong>{sip.scheme_name || "Mutual fund SIP"}</strong>
                              <div className="form-hint">As of {sip.asOfDate || "today"}</div>
                            </td>
                            <td>{fmt(sip.amount)}</td>
                            <td>{String(sip.start_date || "").slice(0, 10) || "—"}</td>
                            <td>{fmt(sip.expectedInvestment)}<div className="form-hint">{sip.scheduledInstallments ?? 0} scheduled</div></td>
                            <td>{fmt(sip.actualInvested ?? sip.amountPaid)}<div className="form-hint">{sip.paidInstallments ?? 0} paid</div></td>
                            <td>{fmtUnits(sip.totalUnits ?? sip.accumulatedUnits)}</td>
                            <td>{incomplete ? "Valuation pending" : fmt(sip.currentValue)}</td>
                            <td className={tone(pnl)}>{incomplete ? "Not Available" : signedMoney(pnl)}</td>
                            <td>{sip.nextInstalmentDate || "Not scheduled"}</td>
                            <td><span className={`sip-status ${String(status || "").toLowerCase()}`}>{status || "—"}</span></td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
                <div className="sip-metric-grid">
                  <div className="sip-metric">
                    <span>Scheduled instalments</span>
                    <strong>{sipSummary.scheduledInstallments}</strong>
                    <div className="form-hint">Start month through today or the end date</div>
                  </div>
                  <div className="sip-metric">
                    <span>Expected investment till date</span>
                    <strong>{fmt(sipSummary.expectedInvestment)}</strong>
                    <div className="form-hint">Scheduled months × monthly amount</div>
                  </div>
                  <div className="sip-metric">
                    <span>Actual invested</span>
                    <strong>{fmt(sipSummary.actualInvested)}</strong>
                    <div className="form-hint">Only explicitly confirmed paid months</div>
                  </div>
                  <div className="sip-metric">
                    <span>Pending amount</span>
                    <strong>{fmt(sipSummary.pendingAmount)}</strong>
                    <div className="form-hint">Expected minus actual, never counted as paid</div>
                  </div>
                  <div className="sip-metric">
                    <span>Total units</span>
                    <strong>{fmtUnits(sipSummary.totalUnits ?? sipSummary.accumulatedUnits)}</strong>
                    <div className="form-hint">Paid amount ÷ official NAV</div>
                  </div>
                  <div className="sip-metric">
                    <span>Latest NAV</span>
                    <strong>{sipSummary.latestNav == null ? "NAV Not Available" : fmt(sipSummary.latestNav)}</strong>
                    <div className="form-hint">
                      {sipSummary.latestNavDate ? `Actual NAV date: ${sipSummary.latestNavDate}` : "Actual NAV date unavailable"}
                      {sipSummary.navSource ? ` · Source: ${sipSummary.navSource}` : ""}
                    </div>
                  </div>
                  <div className="sip-metric">
                    <span>Current SIP value</span>
                    <strong>{sipSummary.currentValue == null ? "Valuation pending" : fmt(sipSummary.currentValue)}</strong>
                    <div className="form-hint">Total units × latest actual NAV</div>
                  </div>
                  <div className="sip-metric">
                    <span>Profit / loss</span>
                    <strong className={tone(sipSummary.profitLoss)}>{signedMoney(sipSummary.profitLoss)}</strong>
                    <div className="form-hint">Current value − actual invested</div>
                  </div>
                  <div className="sip-metric">
                    <span>Return %</span>
                    <strong className={tone(sipSummary.returnPercentage)}>{signedPct(sipSummary.returnPercentage)}</strong>
                    <div className="form-hint">Profit / loss ÷ actual invested × 100</div>
                  </div>
                  <div className="sip-metric">
                    <span>Next instalment date</span>
                    <strong>{sipSummary.nextInstalmentDate || "Not scheduled"}</strong>
                    <div className="form-hint">{sipSummary.pendingInstallments} pending · {sipSummary.upcomingInstallments} upcoming</div>
                  </div>
                </div>
                <div className="sip-status-line" style={{ marginTop: 12 }}>
                  <span className="sip-status active">{sipSummary.activeSips} active</span>
                  <span className="sip-status paused">{sipSummary.pausedSips} paused</span>
                  <span className="sip-status paid">{sipSummary.paidInstallments} paid</span>
                  <span className="sip-status pending">{sipSummary.pendingInstallments} pending</span>
                  <span className="sip-status upcoming">{sipSummary.upcomingInstallments} upcoming</span>
                  <span className="sip-status failed">{sipSummary.failedInstallments} failed</span>
                  <span className="sip-status skipped">{sipSummary.skippedInstallments} skipped</span>
                  {sipSummary.valuationPending > 0 && (
                    <span className="sip-status unpaid">{sipSummary.valuationPending} valuation pending</span>
                  )}
                </div>
              </>
            )}
          </div>
        </div>

        <div className="grid-2" style={{ marginBottom: 20 }}>
          <AllocationCard title="Asset Allocation" subtitle="By amount invested" data={assetAllocation}
            emptyText="No holdings yet. Buy an asset to see allocation." />
          <AllocationCard title="Sector Allocation" subtitle="By amount invested" data={sectorAllocation}
            emptyText="No sector data yet." />
        </div>

        <div className="grid-2" style={{ marginBottom: 20 }}>
          <div className="card">
            <div className="card-header">
              <div><div className="card-title">Recorded Valuation History</div><div className="card-subtitle">From actual price entries only</div></div>
              <button className="btn btn-ghost btn-sm" onClick={() => onNavigate("pricehistory")}>Open Price History →</button>
            </div>
            <div className="card-body">
              {history.length > 1 ? (
                <ResponsiveContainer width="100%" height={190}>
                  <AreaChart data={history}>
                    <defs><linearGradient id="dashValue" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="5%" stopColor="#2563eb" stopOpacity={0.2} /><stop offset="95%" stopColor="#2563eb" stopOpacity={0} />
                    </linearGradient></defs>
                    <CartesianGrid strokeDasharray="3 3" stroke="#f1f5f9" />
                    <XAxis dataKey="date" tick={{ fontSize: 10, fill: "#94a3b8" }} tickFormatter={(v) => String(v).slice(5)} />
                    <YAxis tick={{ fontSize: 10, fill: "#94a3b8" }} tickFormatter={fmtK} width={55} />
                    <Tooltip content={tooltip} />
                    <Area type="monotone" dataKey="value" stroke="#2563eb" strokeWidth={2} fill="url(#dashValue)" dot={{ r: 3 }} />
                  </AreaChart>
                </ResponsiveContainer>
              ) : (
                <div className="empty-state" style={{ minHeight: 170 }}>
                  <div className="empty-state-icon">📅</div>
                  <p>Not Available — record prices on different dates to compare valuations.</p>
                </div>
              )}
            </div>
          </div>

          <div className="card">
            <div className="card-header"><div className="card-title">Goals &amp; Dividends</div></div>
            <div className="card-body">
              <div className="flex-between" style={{ marginBottom: 8 }}>
                <div><strong>Investment goals</strong><div className="form-hint">{goals.length} goal{goals.length === 1 ? "" : "s"} · {fmtK(totalGoalSaved)} of {fmtK(totalGoalTarget)}</div></div>
                <strong>{goalProgress}%</strong>
              </div>
              <div className="progress-bar"><div className="progress-fill" style={{ width: `${goalProgress}%` }} /></div>
              <div className="divider" />
              <div className="flex-between" style={{ marginBottom: 8 }}>
                <div><strong>Dividend summary</strong><div className="form-hint">{dividends.length} record{dividends.length === 1 ? "" : "s"} received</div></div>
                <strong className="text-success">{fmtK(dividendTotal)}</strong>
              </div>
              <div className="flex-between" style={{ marginBottom: 8 }}>
                <div><strong>Realised P&amp;L</strong><div className="form-hint">From completed sales only</div></div>
                <strong className={tone(valuation?.realizedPnl)}>{fmtK(valuation?.realizedPnl)}</strong>
              </div>
              <div className="flex-between">
                <div><strong>Active SIPs</strong><div className="form-hint">Monthly contribution</div></div>
                <strong>{activeSips.length} · {fmtK(sipMonthly)}/mo</strong>
              </div>
              {sipSummary.valuationPending > 0 && (
                <div className="form-hint" style={{ marginTop: 6, color: "var(--warning)" }}>
                  SIP valuation pending for {sipSummary.valuationPending} plan(s) — NAV unavailable.
                </div>
              )}
              <div className="mt-3 flex gap-2">
                <button className="btn btn-outline btn-sm" onClick={() => onNavigate("goals")}>View Goals</button>
                <button className="btn btn-outline btn-sm" onClick={() => onNavigate("dividends")}>View Dividends</button>
                <button className="btn btn-outline btn-sm" onClick={() => onNavigate("sips")}>View SIPs</button>
                <button className="btn btn-outline btn-sm" onClick={() => onNavigate("mutualfunds")}>Mutual Funds</button>
              </div>
            </div>
          </div>
        </div>

        <div className="grid-2">
          <div className="card">
            <div className="card-header"><div className="card-title">Holdings Summary</div><button className="btn btn-ghost btn-sm" onClick={() => onNavigate("portfolio")}>View All →</button></div>
            <div className="card-body" style={{ padding: "12px 0 0" }}>
              {(valuation?.holdings || []).slice(0, 5).map((h) => (
                <div key={h.stockId} className="summary-row">
                  <div><div className="summary-title">{h.symbol}</div>
                    <div className="form-hint">{Number(h.quantity).toFixed(2)} units @ {fmt(h.averageBuyPrice)} · {h.needsPrice ? "Not Updated" : "Manually Updated"}</div></div>
                  <div style={{ textAlign: "right" }}>
                    <div className="summary-title">{h.needsPrice ? "Not Updated" : fmt(h.currentValuation)}</div>
                    <div className="form-hint" style={{ color: h.profitLoss == null ? "#64748b" : (h.profitLoss >= 0 ? "#16a34a" : "#dc2626"), fontWeight: 600 }}>
                      {sign(h.profitLoss, fmt(h.profitLoss))}
                    </div>
                  </div>
                </div>
              ))}
              {!valuation?.holdings?.length && <div className="empty-state"><p>No holdings yet. Record a buy to get started.</p></div>}
            </div>
          </div>

          <div className="card">
            <div className="card-header"><div className="card-title">Recent Transactions</div><button className="btn btn-ghost btn-sm" onClick={() => onNavigate("transactions")}>View All →</button></div>
            <div className="card-body" style={{ padding: "12px 0 0" }}>
              {transactions.slice(0, 5).map((t) => (
                <div key={t.transaction_id || t.id} className="summary-row">
                  <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
                    <div className={`trade-badge ${t.transaction_type === "BUY" ? "buy" : "sell"}`}>{t.transaction_type}</div>
                    <div><div className="summary-title">{t.symbol}</div>
                      <div className="form-hint">{Number(t.quantity).toFixed(2)} units · {String(t.transaction_date || "").slice(0, 10)}</div></div>
                  </div>
                  <div className="summary-title" style={{ color: t.transaction_type === "BUY" ? "#dc2626" : "#16a34a" }}>
                    {t.transaction_type === "BUY" ? "-" : "+"}{fmtK(t.total_amount)}
                  </div>
                </div>
              ))}
              {transactions.length === 0 && <div className="empty-state"><p>No transactions yet.</p></div>}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
