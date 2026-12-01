import { useEffect, useMemo, useState } from "react";
import { useApp } from "../context/AppContext";
import { assetView, fmtMoney, navLine, priceLine, sourceLabel } from "../utils/assets";

const today = () => new Date().toISOString().slice(0, 10);

export default function BuySell({ onNavigate, preselectedAsset }) {
  const { searchAssets, holdings, buyStock, sellStock } = useApp();
  const [search, setSearch] = useState("");
  const [debounced, setDebounced] = useState("");
  const [results, setResults] = useState([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [selected, setSelected] = useState(null);
  const [mode, setMode] = useState("BUY");
  const [qty, setQty] = useState("1");
  const [price, setPrice] = useState("");
  const [date, setDate] = useState(today());
  const [fee, setFee] = useState("");
  const [notes, setNotes] = useState("");
  const [reference, setReference] = useState("");
  const [confirming, setConfirming] = useState(false);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    const t = setTimeout(() => setDebounced(search.trim()), 300);
    return () => clearTimeout(t);
  }, [search]);

  useEffect(() => {
    let alive = true;
    setLoading(true);
    setError("");
    searchAssets({ search: debounced, pageSize: 12, sort: "name", investable: "true" })
      .then((d) => { if (alive) { setResults(d.stocks || []); setTotal(d.total || 0); setLoading(false); } })
      .catch((e) => { if (alive) { setError(e.message || "Search failed."); setLoading(false); } });
    return () => { alive = false; };
  }, [debounced, searchAssets]);

  const resetForm = () => {
    setSelected(null); setMode("BUY"); setQty("1"); setPrice("");
    setDate(today()); setFee(""); setNotes(""); setReference(""); setConfirming(false);
  };

  useEffect(() => {
    if (!preselectedAsset) return;
    setSelected(preselectedAsset);
    setMode("BUY");
    setQty("1");
    setPrice("");
    setFee(""); setNotes(""); setReference(""); setConfirming(false);
  }, [preselectedAsset]);

  const a = selected ? assetView(selected) : null;
  const holding = a ? holdings.find((h) => h.stock_id === a.id) : null;
  const available = holding ? Number(holding.quantity) || 0 : 0;
  const avg = holding ? Number(holding.average_buy_price) || 0 : 0;
  const q = Number(qty);
  const p = Number(price);
  const feeValue = Number(fee) || 0;
  const gross = Number.isFinite(q) && Number.isFinite(p) ? q * p : 0;
  const netTotal = mode === "BUY" ? gross + feeValue : Math.max(gross - feeValue, 0);
  const estimatedPnl = mode === "SELL" && Number.isFinite(p) ? (p - avg) * (Number.isFinite(q) ? q : 0) - feeValue : null;
  const valid = q > 0 && p > 0 && !!date && feeValue >= 0 && (mode === "BUY" || q <= available + 0.00001)
    && (mode === "BUY" || feeValue <= gross + 0.00001);

  const confirm = async () => {
    if (!a || !valid) return;
    setSaving(true);
    const extras = { brokerage: feeValue, notes: notes.trim() || null, reference: reference.trim() || null };
    const res = mode === "BUY"
      ? await buyStock(a.id, q, p, date, extras)
      : await sellStock(a.id, q, p, date, extras);
    setSaving(false);
    if (res && res.success) resetForm();
  };

  const selectedSummary = useMemo(() => (a ? [
    ["Asset", a.name],
    ["Side", mode],
    ["Quantity / units", String(q)],
    ["Price per unit", fmtMoney(p, 4)],
    [mode === "BUY" ? "Estimated total paid" : "Estimated net proceeds", fmtMoney(netTotal, 2)],
    ["Transaction date", date],
    ["Brokerage / fees", fmtMoney(feeValue, 2)],
  ] : []), [a, mode, q, p, netTotal, date, feeValue]);

  return (
    <div className="main-area">
      <div className="topbar">
        <div>
          <div className="topbar-title">Buy / Sell</div>
          <div className="topbar-subtitle">One manual trade form — no broker orders, bank debits or automatic NAV purchases</div>
        </div>
        <div className="topbar-actions">
          <button className="btn btn-ghost btn-sm" onClick={() => onNavigate && onNavigate("markets")}>Find assets in Markets →</button>
        </div>
      </div>
      <div className="page-content">
        <div className="info-strip warning" style={{ marginBottom: 16 }}>
          <div><span>Purchase price</span><strong>What you actually paid. It stays in your cost basis.</strong></div>
          <div><span>Current price / NAV</span><strong>Reference information only; it does not change past trades.</strong></div>
          <div><span>Selling price</span><strong>What you actually received; used to estimate realised P&amp;L.</strong></div>
        </div>

        <div className="grid-2" style={{ alignItems: "start" }}>
          <div className="card">
            <div className="card-header">
              <div>
                <div className="card-title">1. Find an asset</div>
                <div className="card-subtitle">{loading ? "Searching…" : `${Number(total || 0).toLocaleString("en-IN")} tradable assets found`}</div>
              </div>
            </div>
            <div className="card-body" style={{ paddingTop: 12 }}>
              <div className="search-bar" style={{ marginBottom: 12 }}>
                <span>🔍</span>
                <input
                  placeholder="Search name, symbol, scheme name, AMC or AMFI code"
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                />
              </div>
              {error ? (
                <div className="error-state"><span>{error}</span></div>
              ) : (
                <div className="table-wrapper" style={{ maxHeight: 440, overflowY: "auto" }}>
                  <table>
                    <thead>
                      <tr><th>Asset</th><th>Type</th><th style={{ textAlign: "right" }}>Price / NAV</th><th style={{ textAlign: "center" }}>Select</th></tr>
                    </thead>
                    <tbody>
                      {results.map((raw) => {
                        const item = assetView(raw);
                        return (
                          <tr key={item.id} className={a?.id === item.id ? "selected-row" : ""}>
                            <td>
                              <div className="td-name" style={{ color: "#0f172a", fontWeight: 700 }}>{item.name}</div>
                              <div className="asset-subline">{item.amfiCode ? `AMFI ${item.amfiCode}` : item.symbol || "—"}</div>
                            </td>
                            <td><span className="sector-pill">{item.category}</span></td>
                            <td style={{ textAlign: "right" }}>
                              <div style={{ fontWeight: 600 }}>{item.price == null ? "Not Updated" : fmtMoney(item.price, 4)}</div>
                              <div className="asset-subline">{item.nav == null ? "No ref. NAV" : `NAV ${fmtMoney(item.nav, 2)}`}</div>
                            </td>
                            <td style={{ textAlign: "center" }}>
                              <button className="btn btn-primary btn-sm" onClick={() => { setSelected(item.raw); setMode("BUY"); setQty("1"); setPrice(""); setConfirming(false); }}>Select</button>
                            </td>
                          </tr>
                        );
                      })}
                      {!loading && results.length === 0 && (
                        <tr><td colSpan={4}><div className="empty-state"><p>No tradable assets found. Try another search term.</p></div></td></tr>
                      )}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          </div>

          <div className="card">
            <div className="card-header">
              <div>
                <div className="card-title">2. Record the trade</div>
                <div className="card-subtitle">{a ? `${a.name} · ${a.amfiCode ? `AMFI ${a.amfiCode}` : a.symbol || "—"}` : "Select an asset first"}</div>
              </div>
            </div>
            <div className="card-body" style={{ paddingTop: 12 }}>
              {!a ? (
                <div className="empty-state" style={{ minHeight: 280 }}>
                  <div className="empty-state-icon">💱</div>
                  <p>Choose an asset to record a BUY or SELL.</p>
                </div>
              ) : (
                <>
                  <div className="info-strip" style={{ marginBottom: 14 }}>
                    <div><span>Manual price / date</span><strong>{priceLine(a)}</strong></div>
                    <div><span>AMFI reference NAV / date</span><strong>{navLine(a)}</strong></div>
                    <div><span>Price source</span><strong>{sourceLabel(a.priceSource)}</strong></div>
                    <div><span>Units owned</span><strong>{available}</strong></div>
                  </div>

                  <div className="tab-group" style={{ marginBottom: 14 }}>
                    <button className={`tab-btn ${mode === "BUY" ? "active" : ""}`} onClick={() => { setMode("BUY"); setConfirming(false); }}>Buy</button>
                    <button className={`tab-btn ${mode === "SELL" ? "active" : ""}`} disabled={available <= 0} onClick={() => { setMode("SELL"); setConfirming(false); }}>Sell</button>
                  </div>

                  <div className="form-row">
                    <div className="form-group">
                      <label className="form-label">Quantity / units *</label>
                      <input className="form-control" type="number" min="0.0001" step="any" value={qty} onChange={(e) => { setQty(e.target.value); setConfirming(false); }} />
                    </div>
                    <div className="form-group">
                      <label className="form-label">{mode === "BUY" ? "Purchase price per unit (₹) *" : "Selling price per unit (₹) *"}</label>
                      <input className="form-control" type="number" min="0.0001" step="0.0001" value={price} onChange={(e) => { setPrice(e.target.value); setConfirming(false); }} placeholder="Enter the actual price" />
                      <div className="form-hint">Not filled from current price or NAV — record what you actually traded at.</div>
                    </div>
                  </div>
                  <div className="form-row">
                    <div className="form-group">
                      <label className="form-label">Transaction date *</label>
                      <input className="form-control" type="date" value={date} onChange={(e) => { setDate(e.target.value); setConfirming(false); }} />
                    </div>
                    <div className="form-group">
                      <label className="form-label">Brokerage / fees (₹)</label>
                      <input className="form-control" type="number" min="0" step="0.01" value={fee} onChange={(e) => { setFee(e.target.value); setConfirming(false); }} placeholder="0.00" />
                      <div className="form-hint">Optional. Included in average cost or net proceeds.</div>
                    </div>
                  </div>
                  <div className="form-group">
                    <label className="form-label">Notes (optional)</label>
                    <input className="form-control" maxLength={500} value={notes} onChange={(e) => { setNotes(e.target.value); setConfirming(false); }} placeholder="Order reference, reason for trade, etc." />
                  </div>
                  <div className="form-group">
                    <label className="form-label">Broker / statement reference (optional)</label>
                    <input className="form-control" maxLength={120} value={reference} onChange={(e) => { setReference(e.target.value); setConfirming(false); }} placeholder="e.g. order ID" />
                  </div>

                  {mode === "SELL" && (
                    <div className="info-strip" style={{ marginBottom: 12 }}>
                      <div><span>Available to sell</span><strong>{available} units</strong></div>
                      <div><span>Average cost basis</span><strong>{fmtMoney(avg, 4)}</strong></div>
                      <div><span>Estimated realised P&amp;L</span><strong style={{ color: (estimatedPnl ?? 0) >= 0 ? "#16a34a" : "#dc2626" }}>{fmtMoney(estimatedPnl, 2)}</strong></div>
                    </div>
                  )}
                  <div className="info-strip" style={{ marginBottom: 12 }}>
                    <div><span>Gross value</span><strong>{fmtMoney(gross, 2)}</strong></div>
                    <div><span>{mode === "BUY" ? "Estimated total paid" : "Estimated net proceeds"}</span><strong>{fmtMoney(netTotal, 2)}</strong></div>
                  </div>
                  {mode === "SELL" && q > available + 0.00001 && (
                    <div className="form-error" style={{ marginBottom: 10 }}>You cannot sell more than {available} units.</div>
                  )}
                  {mode === "SELL" && feeValue > gross + 0.00001 && (
                    <div className="form-error" style={{ marginBottom: 10 }}>Brokerage cannot exceed the sale value.</div>
                  )}
                  <div className="form-hint" style={{ marginBottom: 12 }}>
                    Final realised P&amp;L and holdings are recalculated by the server from your confirmed trade.
                  </div>
                  <div style={{ display: "flex", gap: 10, justifyContent: "flex-end" }}>
                    <button className="btn btn-ghost" onClick={resetForm}>Cancel</button>
                    <button className={`btn ${mode === "BUY" ? "btn-success" : "btn-danger"}`} disabled={!valid} onClick={() => setConfirming(true)}>Review {mode}</button>
                  </div>
                </>
              )}
            </div>
          </div>
        </div>
      </div>

      {confirming && a && (
        <div className="modal-overlay" onClick={() => setConfirming(false)}>
          <div className="modal" onClick={(e) => e.stopPropagation()} style={{ maxWidth: 520 }}>
            <div className="modal-header">
              <div>
                <div className="modal-title">Confirm {mode.toLowerCase()}</div>
                <div className="card-subtitle">This records a manual trade in your portfolio</div>
              </div>
              <button className="modal-close" onClick={() => setConfirming(false)}>✕</button>
            </div>
            <div className="modal-body">
              <div className="delete-detail-card">
                {selectedSummary.map(([label, value]) => (
                  <div key={label}><span>{label}</span><strong>{value}</strong></div>
                ))}
              </div>
              <div className="form-hint" style={{ marginTop: 12 }}>
                Confirming updates holdings, average cost, transaction history and downstream analytics. No broker order or payment is placed.
              </div>
            </div>
            <div className="modal-footer">
              <button className="btn btn-ghost" disabled={saving} onClick={() => setConfirming(false)}>Back</button>
              <button className={`btn ${mode === "BUY" ? "btn-success" : "btn-danger"}`} disabled={saving} onClick={confirm}>
                {saving ? "Recording…" : `Confirm ${mode}`}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
