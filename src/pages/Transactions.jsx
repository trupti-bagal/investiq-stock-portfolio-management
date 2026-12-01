import { useEffect, useMemo, useState } from "react";
import { useApp } from "../context/AppContext";
import { get } from "../api";

const fmt = (n) => (n == null ? "—" : "₹" + Number(n || 0).toLocaleString("en-IN", { maximumFractionDigits: 2 }));
const qty = (n) => (n == null ? "—" : Number(n).toLocaleString("en-IN", { maximumFractionDigits: 4 }));

function SummaryRow({ label, before, after }) {
  return (
    <div className="delete-compare-row">
      <span>{label}</span>
      <strong>{before}</strong>
      <span className="delete-arrow">→</span>
      <strong>{after}</strong>
    </div>
  );
}

function stockLine(summary) {
  const first = summary?.holdings?.[0];
  if (!first) return { quantity: 0, averageBuyPrice: null, investedAmount: 0 };
  return first;
}

function DeleteTransactionModal({ txn, onClose, onDeleted }) {
  const { previewTransactionDeletion, deleteTransaction } = useApp();
  const [preview, setPreview] = useState(null);
  const [error, setError] = useState("");
  const [reason, setReason] = useState("");
  const [working, setWorking] = useState(false);

  useEffect(() => {
    let alive = true;
    previewTransactionDeletion(txn.transaction_id)
      .then((data) => { if (alive) setPreview(data); })
      .catch((e) => { if (alive) setError(e.message || "Could not load deletion preview."); });
    return () => { alive = false; };
  }, [txn.transaction_id, previewTransactionDeletion]);

  const confirm = async () => {
    setWorking(true);
    setError("");
    const res = await deleteTransaction(txn.transaction_id, reason);
    setWorking(false);
    if (res.success) onDeleted();
    else setError(res.message || "Deletion failed.");
  };

  const before = stockLine(preview?.before);
  const after = stockLine(preview?.after);

  return (
    <div className="modal-overlay" onClick={working ? undefined : onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()} style={{ maxWidth: 620 }}>
        <div className="modal-header">
          <div>
            <div className="modal-title">Delete this transaction?</div>
            <div style={{ fontSize: "0.78rem", color: "#64748b" }}>
              This removes it from active history. The audit trail is preserved.
            </div>
          </div>
          <button className="modal-close" onClick={onClose} disabled={working}>✕</button>
        </div>
        <div className="modal-body">
          <div className="delete-detail-card">
            <div><span>Type</span><strong>{txn.transaction_type}</strong></div>
            <div><span>Asset</span><strong>{txn.symbol} · {txn.company_name}</strong></div>
            <div><span>Quantity</span><strong>{qty(txn.quantity)}</strong></div>
            <div><span>Price</span><strong>{fmt(txn.price_per_share)}</strong></div>
            <div><span>Amount</span><strong>{fmt(txn.total_amount)}</strong></div>
            <div><span>Date</span><strong>{String(txn.transaction_date || "").slice(0, 10)}</strong></div>
            {txn.sip_id && <div><span>Source</span><strong>SIP instalment</strong></div>}
          </div>

          {!preview && !error && <div className="info-strip">Checking dependencies and recalculation…</div>}
          {error && <div className="notification error" style={{ position: "static", marginTop: 12 }}>{error}</div>}

          {preview && !preview.canDelete && (
            <div className="delete-blocked">
              <strong>Deletion blocked to protect your financial records.</strong>
              <ul>
                {preview.reasons.map((r, i) => <li key={i}>{r}</li>)}
              </ul>
              {preview.dependencies.length > 0 && (
                <div className="delete-alternatives">
                  <em>Safe alternative</em>
                  <ul>{preview.dependencies.map((d, i) => (
                    <li key={i}>{d.type}: {d.alternative}</li>
                  ))}</ul>
                </div>
              )}
              <p className="delete-fineprint">No records were changed.</p>
            </div>
          )}

          {preview && preview.canDelete && (
            <>
              <div className="delete-effects">
                <h4>Recalculation preview</h4>
                <SummaryRow label="Holding quantity" before={qty(before.quantity)} after={qty(after.quantity)} />
                <SummaryRow label="Average purchase price" before={fmt(before.averageBuyPrice)} after={fmt(after.averageBuyPrice)} />
                <SummaryRow label="Invested amount (this asset)" before={fmt(before.investedAmount)} after={fmt(after.investedAmount)} />
                <SummaryRow label="Realised P&L (portfolio)" before={fmt(preview.portfolioBefore.realizedPnl)} after={fmt(preview.portfolioAfter.realizedPnl)} />
                <SummaryRow label="Invested amount (portfolio)" before={fmt(preview.portfolioBefore.investedAmount)} after={fmt(preview.portfolioAfter.investedAmount)} />
              </div>
              <div className="form-group" style={{ marginTop: 12 }}>
                <label className="form-label">Reason (optional, stored in audit)</label>
                <input className="form-control" value={reason} onChange={(e) => setReason(e.target.value)}
                       placeholder="e.g. Entered with the wrong date" maxLength={500} />
              </div>
              <div className="delete-fineprint">{preview.notice}</div>
            </>
          )}
        </div>
        <div className="modal-footer">
          <button className="btn btn-ghost" onClick={onClose} disabled={working}>Cancel</button>
          {preview?.canDelete && (
            <button className="btn btn-danger" onClick={confirm} disabled={working}>
              {working ? "Deleting…" : "Confirm deletion"}
            </button>
          )}
        </div>
      </div>
    </div>
  );
}

export default function Transactions() {
  const { currentPortfolioId, dataVersion } = useApp();
  const [search, setSearch] = useState("");
  const [debouncedSearch, setDebouncedSearch] = useState("");
  const [type, setType] = useState("ALL");
  const [category, setCategory] = useState("ALL");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [rows, setRows] = useState([]);
  const [loading, setLoading] = useState(true);
  const [pending, setPending] = useState(null);

  useEffect(() => {
    const timer = setTimeout(() => setDebouncedSearch(search.trim()), 300);
    return () => clearTimeout(timer);
  }, [search]);

  useEffect(() => {
    let alive = true;
    setLoading(true);
    const qs = new URLSearchParams();
    if (currentPortfolioId) qs.set("portfolio_id", currentPortfolioId);
    if (debouncedSearch) qs.set("search", debouncedSearch);
    if (type !== "ALL") qs.set("type", type);
    if (category !== "ALL") qs.set("category", category);
    if (dateFrom) qs.set("dateFrom", dateFrom);
    if (dateTo) qs.set("dateTo", dateTo);
    get(`/transactions?${qs}`).then((d) => { if (alive) { setRows(d.transactions || []); setLoading(false); } })
      .catch(() => { if (alive) setLoading(false); });
    return () => { alive = false; };
  }, [currentPortfolioId, debouncedSearch, type, category, dateFrom, dateTo, dataVersion]);

  const totals = useMemo(() => rows.reduce((a, t) => {
    if (t.transaction_type === "BUY") a.bought += Number(t.total_amount); else a.sold += Number(t.total_amount);
    return a;
  }, { bought: 0, sold: 0 }), [rows]);

  const reset = () => { setSearch(""); setType("ALL"); setCategory("ALL"); setDateFrom(""); setDateTo(""); };

  return (
    <div className="main-area" style={{ overflow: "hidden", display: "flex", flexDirection: "column" }}>
      <div className="topbar">
        <div><div className="topbar-title">Transaction History</div><div className="topbar-subtitle">Active trades with an audited correction trail</div></div>
      </div>
      <div className="page-content">
        <div className="info-strip" style={{ marginBottom: 16 }}>
          Trades remain immutable by design. A mistaken BUY or SELL can be removed from active history
          through an audited deletion; holdings, invested amount, average cost, realised P&amp;L and
          valuations are recalculated from the remaining trades.
        </div>
        <div className="stats-grid" style={{ marginBottom: 16 }}>
          <div className="stat-card"><div className="stat-icon">🔄</div><div className="stat-label">TOTAL TRANSACTIONS</div><div className="stat-value">{rows.length}</div></div>
          <div className="stat-card"><div className="stat-icon">🟢</div><div className="stat-label">TOTAL BOUGHT</div><div className="stat-value">{fmt(totals.bought)}</div></div>
          <div className="stat-card"><div className="stat-icon">🔴</div><div className="stat-label">TOTAL SOLD</div><div className="stat-value">{fmt(totals.sold)}</div></div>
        </div>

        <div className="card" style={{ marginBottom: 16, padding: 16 }}>
          <div style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
            <div className="search-bar" style={{ flex: 1, minWidth: 200 }}><span>🔍</span><input placeholder="Search symbol or company" value={search} onChange={(e) => setSearch(e.target.value)} /></div>
            <select className="form-control" style={{ width: 130 }} value={type} onChange={(e) => setType(e.target.value)}><option value="ALL">All types</option><option value="BUY">Buy only</option><option value="SELL">Sell only</option></select>
            <select className="form-control" style={{ width: 160 }} value={category} onChange={(e) => setCategory(e.target.value)}><option value="ALL">All asset types</option><option value="Equity">Equity</option><option value="Mutual Fund">Mutual Fund</option><option value="ETF">ETF</option><option value="Gold">Gold</option></select>
            <input className="form-control" style={{ width: 150 }} type="date" value={dateFrom} onChange={(e) => setDateFrom(e.target.value)} title="From date" />
            <input className="form-control" style={{ width: 150 }} type="date" value={dateTo} onChange={(e) => setDateTo(e.target.value)} title="To date" />
            <button className="btn btn-ghost btn-sm" onClick={reset}>Clear</button>
          </div>
        </div>

        <div className="card">
          <div style={{ padding: "10px 16px", fontSize: "0.8rem", color: "#64748b" }}>{loading ? "Loading…" : `${rows.length} active transactions`}</div>
          <div className="table-wrapper">
            <table>
              <thead><tr><th>#</th><th>Type</th><th>Asset</th><th>Quantity</th><th style={{ textAlign: "right" }}>Price</th><th style={{ textAlign: "right" }}>Amount</th><th style={{ textAlign: "right" }}>Realised P&amp;L</th><th>Date</th><th>Source</th><th style={{ textAlign: "center" }}>Action</th></tr></thead>
              <tbody>
                {rows.map((t, i) => (
                  <tr key={t.transaction_id || i}>
                    <td style={{ color: "#94a3b8" }}>{i + 1}</td>
                    <td><span className={`trade-badge ${t.transaction_type.toLowerCase()}`}>{t.transaction_type === "BUY" ? "↑ BUY" : "↓ SELL"}</span></td>
                    <td><div className="td-symbol">{t.symbol}</div><div className="td-name">{t.company_name}</div></td>
                    <td>{qty(t.quantity)}</td>
                    <td style={{ textAlign: "right" }}>{fmt(t.price_per_share)}</td>
                    <td style={{ textAlign: "right", fontWeight: 700 }}>{t.transaction_type === "BUY" ? "-" : "+"}{fmt(t.total_amount)}</td>
                    <td style={{ textAlign: "right", color: t.realized_pnl == null ? "#94a3b8" : (t.realized_pnl >= 0 ? "#16a34a" : "#dc2626"), fontWeight: 600 }}>{t.realized_pnl == null ? "—" : fmt(t.realized_pnl)}</td>
                    <td style={{ fontSize: "0.78rem", color: "#64748b" }}>{String(t.transaction_date || "").slice(0, 10)}</td>
                    <td>{t.sip_id ? <span className="sector-pill">SIP</span> : <span style={{ fontSize: "0.75rem", color: "#94a3b8" }}>Manual</span>}</td>
                    <td style={{ textAlign: "center" }}>
                      <button className="btn btn-ghost btn-sm" onClick={() => setPending(t)} title="Delete this transaction">🗑 Delete</button>
                    </td>
                  </tr>
                ))}
                {rows.length === 0 && <tr><td colSpan={10}><div className="empty-state"><p>No active transactions match your filters.</p></div></td></tr>}
              </tbody>
            </table>
          </div>
        </div>
      </div>
      {pending && (
        <DeleteTransactionModal txn={pending} onClose={() => setPending(null)}
                                onDeleted={() => { setPending(null); setRows((prev) => prev.filter((r) => r.transaction_id !== pending.transaction_id)); }} />
      )}
    </div>
  );
}
