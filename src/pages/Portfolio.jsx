import { useEffect, useMemo, useState } from "react";
import { useApp } from "../context/AppContext";
import { PieChart, Pie, Cell, Tooltip, ResponsiveContainer } from "recharts";

const COLORS = ["#2563eb", "#16a34a", "#d97706", "#7c3aed", "#0891b2", "#db2777", "#65a30d", "#dc2626"];
const money = (n) => (n == null || Number.isNaN(Number(n))
  ? "Not Available"
  : "₹" + Number(n).toLocaleString("en-IN", { maximumFractionDigits: 2 }));
const pct = (n) => (n == null || Number.isNaN(Number(n)) ? "Not Available" : `${Number(n).toFixed(2)}%`);
const signed = (n) => (n == null ? "Not Available" : `${n >= 0 ? "+" : ""}${money(n)}`);
const SOURCE_LABEL = {
  MANUAL: "Manually Updated", NOT_UPDATED: "Not Updated",
  UNAVAILABLE: "Not Updated", UNKNOWN: "Not Updated",
};

function PriceModal({ holding, onClose }) {
  const { updatePrice } = useApp();
  const [price, setPrice] = useState(holding.current_price == null ? "" : String(holding.current_price));
  const [date, setDate] = useState(new Date().toISOString().slice(0, 10));
  const value = Number(price);
  const valid = price !== "" && Number.isFinite(value) && value > 0 && !!date;

  const save = async () => {
    if (!valid) return;
    const result = await updatePrice(holding.stock_id, value, date);
    if (result && result.success) onClose();
  };

  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()} style={{ maxWidth: 480 }}>
        <div className="modal-header">
          <div>
            <div className="modal-title">Update Current Price</div>
            <div className="form-hint">{holding.name} · {holding.symbol} · {holding.exchange}</div>
          </div>
          <button className="modal-close" onClick={onClose}>✕</button>
        </div>
        <div className="modal-body">
          <div className="info-strip" style={{ marginBottom: 14 }}>
            Your purchase price stays permanently separate. Each price is saved with its valuation date,
            who entered it and a timestamp. Earlier entries are never overwritten.
          </div>
          <div className="form-row">
            <div className="form-group">
              <label className="form-label">Current price / NAV (₹) *</label>
              <input className="form-control" type="number" min="0.0001" step="0.01"
                     value={price} onChange={(e) => setPrice(e.target.value)} placeholder="Enter a verified price" />
              {!valid && price !== "" && <div className="form-error">Enter a price greater than zero.</div>}
            </div>
            <div className="form-group">
              <label className="form-label">Valuation date *</label>
              <input className="form-control" type="date" max={new Date().toISOString().slice(0, 10)}
                     value={date} onChange={(e) => setDate(e.target.value)} />
            </div>
          </div>
          <div className="form-hint">
            Original purchase price: <strong>{money(holding.average_buy_price)}</strong> · Quantity: <strong>{Number(holding.quantity).toFixed(4)}</strong>
          </div>
        </div>
        <div className="modal-footer">
          <button className="btn btn-ghost" onClick={onClose}>Cancel</button>
          <button className="btn btn-primary" disabled={!valid} onClick={save}>Save Price</button>
        </div>
      </div>
    </div>
  );
}

function HistoryModal({ holding, onUpdateToday, onClose }) {
  const { fetchStockPriceHistory } = useApp();
  const [entries, setEntries] = useState([]);
  const [dates, setDates] = useState([]);
  const [selectedDate, setSelectedDate] = useState("");
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let alive = true;
    fetchStockPriceHistory(holding.stock_id)
      .then((data) => {
        if (!alive) return;
        const list = data.history || [];
        setEntries(list);
        setDates([...new Set(list.map((item) => item.date))]);
      })
      .catch(() => { if (alive) { setEntries([]); setDates([]); } })
      .finally(() => { if (alive) setLoading(false); });
    return () => { alive = false; };
  }, [holding.stock_id, fetchStockPriceHistory]);

  const chooseDate = async (event) => {
    const value = event.target.value;
    setSelectedDate(value);
    setLoading(true);
    try {
      const data = await fetchStockPriceHistory(holding.stock_id, value || undefined);
      setEntries(data.history || []);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()} style={{ maxWidth: 620 }}>
        <div className="modal-header">
          <div>
            <div className="modal-title">Price History — {holding.symbol}</div>
            <div className="form-hint">{holding.name}</div>
          </div>
          <button className="modal-close" onClick={onClose}>✕</button>
        </div>
        <div className="modal-body">
          <div className="form-group">
            <label className="form-label">View prices recorded on a date</label>
            <select className="form-control" value={selectedDate} onChange={chooseDate}>
              <option value="">All dates</option>
              {dates.map((d) => <option key={d} value={d}>{d}</option>)}
            </select>
          </div>
          {loading ? (
            <div className="empty-state"><p>Loading price history…</p></div>
          ) : entries.length === 0 ? (
            <div className="empty-state"><p>Not Available — no price recorded for this selection.</p></div>
          ) : (
            <div className="table-wrapper">
              <table>
                <thead><tr><th>Date</th><th style={{ textAlign: "right" }}>Price</th><th>Entered by</th><th>Recorded at</th></tr></thead>
                <tbody>
                  {entries.map((entry) => (
                    <tr key={entry.price_entry_id}>
                      <td>{entry.date}</td>
                      <td style={{ textAlign: "right", fontWeight: 700 }}>{money(entry.price)}</td>
                      <td>{entry.entered_by}</td>
                      <td className="form-hint">{String(entry.recorded_at || "").slice(0, 16).replace("T", " ")}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
        <div className="modal-footer">
          <button className="btn btn-ghost" onClick={onClose}>Cancel</button>
          <button className="btn btn-primary" onClick={onUpdateToday}>Update today's price</button>
        </div>
      </div>
    </div>
  );
}

export default function Portfolio({ onNavigate }) {
  const { holdings, currentPortfolioId, dataVersion, fetchValuation, fetchValuationHistory } = useApp();
  const [valuation, setValuation] = useState(null);
  const [history, setHistory] = useState([]);
  const [editing, setEditing] = useState(null);
  const [historyFor, setHistoryFor] = useState(null);

  useEffect(() => {
    if (!currentPortfolioId) return;
    let alive = true;
    fetchValuation().then((v) => { if (alive) setValuation(v); }).catch(() => { if (alive) setValuation(null); });
    fetchValuationHistory().then((d) => { if (alive) setHistory(d.history || []); }).catch(() => { if (alive) setHistory([]); });
    return () => { alive = false; };
  }, [currentPortfolioId, holdings.length, dataVersion, fetchValuation, fetchValuationHistory]);

  // Server valuation is the single source of truth; raw holdings supply the
  // display fields needed by the edit/history modals.
  const enriched = useMemo(() => {
    const raw = new Map(holdings.map((h) => [h.stock_id, h]));
    return (valuation?.holdings || []).map((v) => ({
      ...(raw.get(v.stockId) || {}),
      ...v,
      name: raw.get(v.stockId)?.name || raw.get(v.stockId)?.company_name || v.name,
      avg: v.averageBuyPrice, qty: v.quantity, price: v.currentPrice,
      invested: v.totalInvestment, current: v.currentValuation,
      pl: v.profitLoss, plPct: v.profitLossPercentage,
      source: v.priceSource || "NOT_UPDATED",
    }));
  }, [valuation, holdings]);

  const sectorData = useMemo(() => {
    const map = {};
    enriched.forEach((h) => {
      const key = (h.sector || "Other").split(" ")[0];
      map[key] = (map[key] || 0) + Number(h.invested || 0);
    });
    return Object.entries(map).map(([name, value]) => ({ name, value: Math.round(value * 100) / 100 }));
  }, [enriched]);

  const missing = valuation?.assetsNeedingPrice || 0;

  return (
    <div className="main-area" style={{ overflow: "hidden", display: "flex", flexDirection: "column" }}>
      <div className="topbar">
        <div>
          <div className="topbar-title">My Portfolio</div>
          <div className="topbar-subtitle">Every holding, its real cost and your latest recorded price</div>
        </div>
        <div className="topbar-actions">
          <button className="btn btn-success btn-sm" onClick={() => onNavigate && onNavigate("pricehistory")}>💹 Update Prices</button>
          <button className="btn btn-primary btn-sm" onClick={() => onNavigate && onNavigate("buysell")}>+ Record a trade</button>
        </div>
      </div>
      <div className="page-content">
        <div className="info-strip" style={{ marginBottom: 16 }}>
          Unrealised P&amp;L covers holdings you still own. Realised profits from sales and dividends are shown separately.
          A holding without a manually recorded price is never given a value — the purchase price is not used as a current price.
        </div>
        {missing > 0 && (
          <div className="valuation-banner" style={{ marginBottom: 16 }}>
            <div>
              <strong>Update your asset prices to calculate your current portfolio valuation.</strong>
              <div className="form-hint" style={{ marginTop: 4 }}>{missing} holding{missing === 1 ? "" : "s"} need a price.</div>
            </div>
            <button className="btn btn-success" onClick={() => onNavigate && onNavigate("pricehistory")}>Update Prices →</button>
          </div>
        )}

        <div className="stat-grid" style={{ marginBottom: 18 }}>
          <div className="stat-card"><div className="stat-icon" style={{ background: "#eff6ff" }}>💰</div><div className="stat-label">Total Investment</div><div className="stat-value">{money(valuation?.totalInvestment)}</div><div className="stat-change neutral metric-help">Cost basis of holdings you own</div></div>
          <div className="stat-card"><div className="stat-icon" style={{ background: missing ? "#f1f5f9" : "#f0fdf4" }}>📊</div><div className="stat-label">Current Valuation</div><div className="stat-value">{money(valuation?.currentValuation)}</div><div className="stat-change neutral metric-help">{missing ? "Incomplete — prices missing" : `Prices as of ${valuation?.lastPriceDate || "—"}`}</div></div>
          <div className="stat-card"><div className="stat-icon" style={{ background: valuation?.totalReturns == null ? "#f1f5f9" : (valuation.totalReturns >= 0 ? "#f0fdf4" : "#fef2f2") }}>📈</div><div className="stat-label">Total Returns</div><div className={`stat-value ${valuation?.totalReturns >= 0 ? "text-success" : (valuation?.totalReturns < 0 ? "text-danger" : "")}`}>{signed(valuation?.totalReturns)}</div><div className="stat-change neutral metric-help">{pct(valuation?.returnsPercentage)} · unrealised</div></div>
          <div className="stat-card"><div className="stat-icon" style={{ background: "#f5f3ff" }}>🏁</div><div className="stat-label">Realised P&amp;L</div><div className={`stat-value ${valuation?.realizedPnl >= 0 ? "text-success" : (valuation?.realizedPnl < 0 ? "text-danger" : "")}`}>{money(valuation?.realizedPnl)}</div><div className="stat-change neutral metric-help">From completed sales only</div></div>
        </div>

        <div className="mini-stat-row" style={{ marginBottom: 20 }}>
          <div className="mini-stat"><span>Dividend income</span><strong className="text-success">{money(valuation?.dividendIncome)}</strong></div>
          <div className="mini-stat"><span>Assets awaiting price updates</span><strong className={missing ? "text-danger" : "text-success"}>{missing}</strong></div>
          <div className="mini-stat"><span>Last valuation update</span><strong>{valuation?.lastValuationUpdateDate || "Not Available"}</strong></div>
          <div className="mini-stat" onClick={() => onNavigate && onNavigate("transactions")}><span>Transaction history</span><strong>View all →</strong></div>
        </div>

        {enriched.length > 0 && (
          <div className="grid-2" style={{ marginBottom: 20 }}>
            <div className="card">
              <div className="card-header"><div className="card-title">Sector Allocation</div><div className="card-subtitle">By invested amount</div></div>
              <div className="card-body" style={{ display: "flex", alignItems: "center", gap: 16, flexWrap: "wrap" }}>
                <ResponsiveContainer width="55%" minWidth={160} height={190}>
                  <PieChart><Pie data={sectorData} cx="50%" cy="50%" innerRadius={45} outerRadius={75} paddingAngle={3} dataKey="value">{sectorData.map((_, i) => <Cell key={i} fill={COLORS[i % COLORS.length]} />)}</Pie><Tooltip formatter={(v) => money(v)} /></PieChart>
                </ResponsiveContainer>
                <div style={{ flex: 1, minWidth: 130 }}>
                  {sectorData.map((item, i) => <div key={i} className="legend-row"><span className="legend-dot" style={{ background: COLORS[i % COLORS.length] }} /><span className="legend-name">{item.name}</span><strong>{money(item.value)}</strong></div>)}
                </div>
              </div>
            </div>
            <div className="card">
              <div className="card-header"><div className="card-title">Valuation History</div><div className="card-subtitle">From recorded manual prices only</div></div>
              <div className="card-body" style={{ padding: 0 }}>
                {history.length === 0 ? (
                  <div className="empty-state"><p>Not Available — record prices on different dates to compare valuations.</p></div>
                ) : (
                  <div className="table-wrapper">
                    <table>
                      <thead><tr><th>Date</th><th style={{ textAlign: "right" }}>Value</th><th style={{ textAlign: "right" }}>Change</th><th>Status</th></tr></thead>
                      <tbody>
                        {history.map((row) => (
                          <tr key={row.date}>
                            <td>{row.date}</td>
                            <td style={{ textAlign: "right", fontWeight: 700 }}>{money(row.value)}</td>
                            <td style={{ textAlign: "right" }}>{row.change == null ? "—" : `${money(row.change)} (${pct(row.changePct)})`}</td>
                            <td><span className={`badge ${row.complete ? "badge-success" : "badge-warning"}`}>{row.complete ? "Complete" : `${row.assetsNeedingPrice} missing`}</span></td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>
            </div>
          </div>
        )}

        <div className="card">
          <div className="card-header"><div><div className="card-title">All Holdings</div><div className="card-subtitle">Purchase price and current price are stored separately</div></div></div>
          <div className="card-body" style={{ padding: 0 }}>
            {enriched.length === 0 ? (
              <div className="empty-state"><div className="empty-state-icon">📭</div><p>No holdings yet.</p><button className="btn btn-primary btn-sm" onClick={() => onNavigate && onNavigate("buysell")}>Record your first buy</button></div>
            ) : (
              <div className="table-wrapper">
                <table>
                  <thead><tr>
                    <th>Asset</th><th>Symbol</th><th style={{ textAlign: "right" }}>Qty</th>
                    <th style={{ textAlign: "right" }}>Avg buy price</th><th style={{ textAlign: "right" }}>Total investment</th>
                    <th style={{ textAlign: "right" }}>Current price</th><th>Price update date</th><th>Source</th>
                    <th style={{ textAlign: "right" }}>Current valuation</th><th style={{ textAlign: "right" }}>Profit / loss</th>
                    <th style={{ textAlign: "right" }}>Actions</th>
                  </tr></thead>
                  <tbody>
                    {enriched.map((h) => (
                      <tr key={h.holding_id || h.stockId}>
                        <td><div className="td-name">{h.name}</div><div className="form-hint">{h.exchange}</div></td>
                        <td><span className="td-symbol">{h.symbol}</span></td>
                        <td style={{ textAlign: "right" }}>{h.qty.toFixed(4)}</td>
                        <td style={{ textAlign: "right" }}>{money(h.avg)}</td>
                        <td style={{ textAlign: "right" }}>{money(h.invested)}</td>
                        <td style={{ textAlign: "right", fontWeight: 700 }}>{h.needsPrice ? "Not Updated" : money(h.price)}</td>
                        <td>{h.priceDate || h.valuation_date || "—"}</td>
                        <td><span className={`price-source ${(h.source || "not_updated").toLowerCase()}`}>{SOURCE_LABEL[h.source] || h.source}</span></td>
                        <td style={{ textAlign: "right", fontWeight: 600 }}>{h.needsPrice ? "Not Available" : money(h.current)}</td>
                        <td style={{ textAlign: "right", fontWeight: 700, color: h.pl == null ? "#64748b" : (h.pl >= 0 ? "#16a34a" : "#dc2626") }}>{signed(h.pl)}</td>
                        <td>
                          <div style={{ display: "flex", gap: 4, justifyContent: "flex-end" }}>
                            <button className="btn btn-success btn-sm" onClick={() => setEditing(h)}>Update price</button>
                            <button className="btn btn-ghost btn-sm" onClick={() => setHistoryFor(h)}>History</button>
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>
      </div>
      {editing && <PriceModal holding={editing} onClose={() => setEditing(null)} />}
      {historyFor && (
        <HistoryModal
          holding={historyFor}
          onClose={() => setHistoryFor(null)}
          onUpdateToday={() => { setEditing(historyFor); setHistoryFor(null); }}
        />
      )}
    </div>
  );
}
