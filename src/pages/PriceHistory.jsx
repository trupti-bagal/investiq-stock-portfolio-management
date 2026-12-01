import { useEffect, useMemo, useState } from "react";
import { useApp } from "../context/AppContext";
import {
  AreaChart, Area, XAxis, YAxis, CartesianGrid, Tooltip,
  ResponsiveContainer,
} from "recharts";

const money = (n) => (n == null || Number.isNaN(Number(n))
  ? "Not Available"
  : "₹" + Number(n).toLocaleString("en-IN", { maximumFractionDigits: 2 }));
const fmtK = (n) => {
  if (n == null || Number.isNaN(Number(n))) return "Not Available";
  const a = Math.abs(n);
  if (a >= 100000) return (n < 0 ? "-" : "") + "₹" + (a / 100000).toFixed(2) + "L";
  if (a >= 1000) return (n < 0 ? "-" : "") + "₹" + (a / 1000).toFixed(1) + "K";
  return (n < 0 ? "-" : "") + "₹" + a.toFixed(0);
};
const signed = (n, text) => (n == null ? "Not Available" : `${n >= 0 ? "+" : ""}${text}`);
const tone = (n) => (n == null ? "" : n >= 0 ? "text-success" : "text-danger");
const today = () => new Date().toISOString().slice(0, 10);

export default function PriceHistory({ onNavigate }) {
  const {
    holdings, currentPortfolioId, dataVersion, updatePrice, fetchValuation,
    fetchValuationHistory, fetchStockPriceHistory,
  } = useApp();
  const [selectedDate, setSelectedDate] = useState("");
  const [valuation, setValuation] = useState(null);
  const [history, setHistory] = useState([]);
  const [stockId, setStockId] = useState(null);
  const [entries, setEntries] = useState([]);
  const [entryDates, setEntryDates] = useState([]);
  const [entryDate, setEntryDate] = useState("");
  const [price, setPrice] = useState("");
  const [priceDate, setPriceDate] = useState(today());
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (!currentPortfolioId) return;
    let alive = true;
    fetchValuationHistory().then((d) => { if (alive) setHistory(d.history || []); }).catch(() => { if (alive) setHistory([]); });
    return () => { alive = false; };
  }, [currentPortfolioId, holdings.length, dataVersion, fetchValuationHistory]);

  useEffect(() => {
    if (!stockId) return;
    let alive = true;
    fetchStockPriceHistory(stockId)
      .then((d) => {
        if (!alive) return;
        const list = d.history || [];
        setEntries(list);
        setEntryDates([...new Set(list.map((e) => e.date))]);
      })
      .catch(() => { if (alive) { setEntries([]); setEntryDates([]); } });
    return () => { alive = false; };
  }, [stockId, holdings.length, fetchStockPriceHistory]);

  const viewDate = async (value) => {
    setSelectedDate(value);
    if (!currentPortfolioId) return;
    try {
      const data = await fetchValuation(value || undefined);
      setValuation(data);
    } catch {
      setValuation(null);
    }
  };

  useEffect(() => {
    if (!currentPortfolioId || selectedDate) return;
    // Show today's valuation immediately. Once recorded dates exist, open the
    // most recent one so the page always has a meaningful selected-date view.
    viewDate(history.length ? history[history.length - 1].date : "");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [currentPortfolioId, history.length]);

  const savePrice = async () => {
    const value = Number(price);
    if (!stockId || !Number.isFinite(value) || value <= 0 || !priceDate) return;
    setSaving(true);
    const result = await updatePrice(stockId, value, priceDate);
    setSaving(false);
    if (result?.success) {
      setPrice("");
      if (stockId) {
        const d = await fetchStockPriceHistory(stockId);
        const list = d.history || [];
        setEntries(list);
        setEntryDates([...new Set(list.map((e) => e.date))]);
      }
      if (selectedDate) await viewDate(selectedDate);
      const h = await fetchValuationHistory();
      setHistory(h.history || []);
    }
  };

  const chartData = useMemo(() => history.map((h) => ({
    date: h.date,
    value: h.value,
    incomplete: !h.complete,
  })), [history]);

  const tooltip = ({ active, payload, label }) => active && payload?.length ? (
    <div className="chart-tooltip">
      <div>{label}</div>
      <strong>{fmtK(payload[0].value)}</strong>
      <div className="form-hint">{payload[0].payload.incomplete ? "Incomplete — prices missing" : "Complete valuation"}</div>
    </div>
  ) : null;

  const selectedEntries = entryDate ? entries.filter((e) => e.date === entryDate) : entries;
  const assetOptions = holdings.map((h) => ({
    id: h.stock_id,
    label: `${h.symbol} — ${h.company_name || h.name || "Asset"}`,
  }));

  return (
    <div className="main-area" style={{ overflow: "hidden", display: "flex", flexDirection: "column" }}>
      <div className="topbar">
        <div>
          <div className="topbar-title">Price History &amp; Valuation</div>
          <div className="topbar-subtitle">Only prices you entered and valuations calculated from them</div>
        </div>
        <div className="topbar-actions">
          <button className="btn btn-primary btn-sm" onClick={() => onNavigate && onNavigate("buysell")}>+ Buy / Sell</button>
        </div>
      </div>

      <div className="page-content">
        <div className="info-strip" style={{ marginBottom: 16 }}>
          <strong>No generated history:</strong> every point below comes from a manually recorded price.
          Selecting an earlier date uses only prices recorded for that date or earlier, and trades completed on or before it.
        </div>

        <div className="card" style={{ marginBottom: 20 }}>
          <div className="card-header"><div><div className="card-title">Update a Current Price</div><div className="card-subtitle">One click from your holdings — previous entries stay untouched</div></div></div>
          <div className="card-body">
            <div className="form-grid-3">
              <div className="form-group">
                <label className="form-label">Asset</label>
                <select className="form-control" value={stockId || ""} onChange={(e) => setStockId(e.target.value ? Number(e.target.value) : null)}>
                  <option value="">Select a holding</option>
                  {assetOptions.map((a) => <option key={a.id} value={a.id}>{a.label}</option>)}
                </select>
              </div>
              <div className="form-group">
                <label className="form-label">Current price / NAV (₹)</label>
                <input className="form-control" type="number" min="0.0001" step="0.01"
                       value={price} onChange={(e) => setPrice(e.target.value)} placeholder="Verified price" />
              </div>
              <div className="form-group">
                <label className="form-label">Valuation date</label>
                <input className="form-control" type="date" max={today()} value={priceDate}
                       onChange={(e) => setPriceDate(e.target.value)} />
              </div>
            </div>
            <div className="flex between" style={{ marginTop: 6 }}>
              <div className="form-hint">Purchase and sale prices are never changed by this action.</div>
              <button className="btn btn-success" disabled={!stockId || !price || saving || !priceDate} onClick={savePrice}>
                {saving ? "Saving…" : "Save Price"}
              </button>
            </div>
          </div>
        </div>

        <div className="card" style={{ marginBottom: 20 }}>
          <div className="card-header">
            <div><div className="card-title">Select a Date</div><div className="card-subtitle">See what the portfolio was worth then</div></div>
            <div className="flex gap-2">
              <input className="form-control" type="date" max={today()} value={selectedDate}
                     onChange={(e) => viewDate(e.target.value)} style={{ width: 170 }} />
              <button className="btn btn-outline btn-sm" onClick={() => viewDate("")}>Today</button>
            </div>
          </div>
          <div className="card-body">
            {history.length > 0 && (
              <div className="flex gap-2" style={{ flexWrap: "wrap", marginBottom: 12 }}>
                {history.map((h) => (
                  <button key={h.date} className={`chip ${selectedDate === h.date ? "active" : ""}`}
                          onClick={() => viewDate(h.date)}>{h.date}</button>
                ))}
              </div>
            )}
            {valuation && (
              <>
                {!valuation.valuationComplete && (
                  <div className="info-strip warning" style={{ marginBottom: 12 }}>
                    Update your asset prices to calculate your current portfolio valuation.
                    {' '}{valuation.assetsNeedingPrice} asset{valuation.assetsNeedingPrice === 1 ? "" : "s"} missing on this date.
                  </div>
                )}
                <div className="stat-grid">
                  <div className="stat-card"><div className="stat-icon" style={{ background: "#eff6ff" }}>💰</div><div className="stat-label">Historical Total Investment</div><div className="stat-value">{money(valuation.totalInvestment)}</div><div className="stat-change neutral metric-help">Cost of holdings as of {valuation.asOf}</div></div>
                  <div className="stat-card"><div className="stat-icon" style={{ background: "#f0fdf4" }}>📊</div><div className="stat-label">Historical Current Valuation</div><div className="stat-value">{money(valuation.currentValuation)}</div><div className="stat-change neutral metric-help">{valuation.valuationComplete ? "All prices available" : "Not Available — prices missing"}</div></div>
                  <div className="stat-card"><div className="stat-icon" style={{ background: "#f5f3ff" }}>📈</div><div className="stat-label">Historical Unrealised Returns</div><div className={`stat-value ${tone(valuation.totalReturns)}`}>{signed(valuation.totalReturns, money(valuation.totalReturns))}</div><div className="stat-change neutral metric-help">Valuation − investment</div></div>
                  <div className="stat-card"><div className="stat-icon" style={{ background: "#fff7ed" }}>📉</div><div className="stat-label">Historical Returns %</div><div className={`stat-value ${tone(valuation.returnsPercentage)}`}>{signed(valuation.returnsPercentage, `${Math.abs(valuation.returnsPercentage ?? 0).toFixed(2)}%`)}</div><div className="stat-change neutral metric-help">Returns ÷ investment × 100</div></div>
                </div>
              </>
            )}
            {!valuation && <div className="empty-state"><p>Not Available — no valuation for this date.</p></div>}
          </div>
        </div>

        <div className="card" style={{ marginBottom: 20 }}>
          <div className="card-header"><div><div className="card-title">Recorded Valuation Chart</div><div className="card-subtitle">One point per date with a real price entry</div></div></div>
          <div className="card-body">
            {chartData.length > 1 ? (
              <ResponsiveContainer width="100%" height={230}>
                <AreaChart data={chartData}>
                  <defs><linearGradient id="historyValue" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor="#2563eb" stopOpacity={0.2} /><stop offset="95%" stopColor="#2563eb" stopOpacity={0} />
                  </linearGradient></defs>
                  <CartesianGrid strokeDasharray="3 3" stroke="#f1f5f9" />
                  <XAxis dataKey="date" tick={{ fontSize: 10, fill: "#94a3b8" }} tickFormatter={(v) => String(v).slice(5)} />
                  <YAxis tick={{ fontSize: 10, fill: "#94a3b8" }} tickFormatter={fmtK} width={60} />
                  <Tooltip content={tooltip} />
                  <Area type="monotone" dataKey="value" stroke="#2563eb" strokeWidth={2}
                        fill="url(#historyValue)" dot={{ r: 3 }} />
                </AreaChart>
              </ResponsiveContainer>
            ) : (
              <div className="empty-state" style={{ minHeight: 180 }}>
                <div className="empty-state-icon">📅</div>
                <p>Not Available — record prices on at least two dates to see a chart.</p>
              </div>
            )}
          </div>
        </div>

        <div className="grid-2">
          <div className="card">
            <div className="card-header">
              <div><div className="card-title">Previous Price Entries</div><div className="card-subtitle">Append-only history per asset</div></div>
              <select className="form-control" value={stockId || ""} onChange={(e) => setStockId(e.target.value ? Number(e.target.value) : null)} style={{ width: 180 }}>
                <option value="">Select asset</option>
                {assetOptions.map((a) => <option key={a.id} value={a.id}>{a.label}</option>)}
              </select>
            </div>
            <div className="card-body">
              <div className="form-group">
                <label className="form-label">Filter by valuation date</label>
                <select className="form-control" value={entryDate} onChange={(e) => setEntryDate(e.target.value)}>
                  <option value="">All dates</option>
                  {entryDates.map((d) => <option key={d} value={d}>{d}</option>)}
                </select>
              </div>
              {selectedEntries.length ? (
                <div className="table-wrapper">
                  <table>
                    <thead><tr><th>Date</th><th style={{ textAlign: "right" }}>Price</th><th>Entered by</th><th>Recorded at</th></tr></thead>
                    <tbody>{selectedEntries.map((e) => (
                      <tr key={e.price_entry_id}>
                        <td>{e.date}</td>
                        <td style={{ textAlign: "right", fontWeight: 700 }}>{money(e.price)}</td>
                        <td>{e.entered_by}</td>
                        <td className="form-hint">{String(e.recorded_at || "").slice(0, 16).replace("T", " ")}</td>
                      </tr>
                    ))}</tbody>
                  </table>
                </div>
              ) : (
                <div className="empty-state"><p>Not Available — no price entries for this asset or date.</p></div>
              )}
            </div>
          </div>

          <div className="card">
            <div className="card-header"><div><div className="card-title">Holdings on {valuation?.asOf || "Selected Date"}</div><div className="card-subtitle">Prices never come from a later date</div></div></div>
            <div className="card-body" style={{ padding: 0 }}>
              {valuation?.holdings?.length ? (
                <div className="table-wrapper">
                  <table>
                    <thead><tr><th>Asset</th><th style={{ textAlign: "right" }}>Qty</th><th style={{ textAlign: "right" }}>Price</th><th>Price date</th><th style={{ textAlign: "right" }}>Value</th></tr></thead>
                    <tbody>{valuation.holdings.map((h) => (
                      <tr key={h.stockId}>
                        <td><div className="td-symbol">{h.symbol}</div><div className="form-hint">{h.name}</div></td>
                        <td style={{ textAlign: "right" }}>{Number(h.quantity).toFixed(4)}</td>
                        <td style={{ textAlign: "right", fontWeight: 700 }}>{h.needsPrice ? "Not Updated" : money(h.currentPrice)}</td>
                        <td>{h.priceDate || "—"}</td>
                        <td style={{ textAlign: "right" }}>{h.needsPrice ? "Not Available" : money(h.currentValuation)}</td>
                      </tr>
                    ))}</tbody>
                  </table>
                </div>
              ) : <div className="empty-state"><p>Not Available — no holdings on this date.</p></div>}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
