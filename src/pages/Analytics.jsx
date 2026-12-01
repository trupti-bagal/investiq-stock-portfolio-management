import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Area, AreaChart, Bar, BarChart, CartesianGrid, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";
import { useApp } from "../context/AppContext";
import { get } from "../api";
import { download } from "../api";
import { fmtDate } from "../utils/assets";

const number = (value) => {
  if (value == null || value === "") return null;
  const n = Number(value);
  return Number.isFinite(n) ? n : null;
};

const fmtK = (value) => {
  const n = number(value);
  if (n == null) return "—";
  const abs = Math.abs(n);
  const sign = n < 0 ? "-" : "";
  if (abs >= 100000) return `${sign}₹${(abs / 100000).toFixed(2)}L`;
  if (abs >= 1000) return `${sign}₹${(abs / 1000).toFixed(1)}K`;
  return `${sign}₹${abs.toFixed(0)}`;
};

const fmtExact = (value, digits = 2) => {
  const n = number(value);
  return n == null ? "—" : `₹${n.toLocaleString("en-IN", { maximumFractionDigits: digits })}`;
};

const pct = (value, digits = 2) => {
  const n = number(value);
  return n == null ? "—" : `${n.toFixed(digits)}%`;
};

const signedClass = (value) => {
  const n = number(value);
  return n == null ? "" : n >= 0 ? "text-success" : "text-danger";
};

function normaliseHoldings(valuation, holdings) {
  const source = valuation?.holdings?.length ? valuation.holdings : holdings;
  return (source || []).map((h) => {
    const quantity = number(h.quantity) || 0;
    const average = number(h.average_buy_price ?? h.averageBuyPrice) || 0;
    const manual = number(h.current_price ?? h.currentPrice);
    const cost = number(h.totalInvestment) ?? quantity * average;
    const value = number(h.currentValuation) ?? (manual == null ? null : manual * quantity);
    return {
      id: h.stockId ?? h.stock_id,
      name: h.name ?? h.company_name ?? h.symbol ?? "Asset",
      symbol: h.symbol,
      category: h.assetCategory ?? h.asset_category ?? "Other",
      sector: h.sector || "Unspecified",
      cost,
      value,
      needsPrice: h.needsPrice ?? manual == null,
      quantity,
      average,
    };
  });
}

function groupTotals(rows, keyFn) {
  const map = new Map();
  rows.forEach((row) => {
    const key = keyFn(row) || "Unspecified";
    const entry = map.get(key) || { label: key, cost: 0, value: 0, count: 0, priced: 0 };
    entry.cost += row.cost || 0;
    entry.value += row.value || 0;
    entry.count += 1;
    if (row.value != null) entry.priced += 1;
    map.set(key, entry);
  });
  const totalCost = rows.reduce((sum, row) => sum + (row.cost || 0), 0);
  return [...map.values()]
    .map((row) => ({ ...row, pct: totalCost ? (row.cost / totalCost) * 100 : 0 }))
    .sort((a, b) => b.cost - a.cost || a.label.localeCompare(b.label));
}

function AllocationList({ rows, title, subtitle }) {
  if (!rows.length) return <div className="empty-state"><p>No holdings are available for this breakdown yet.</p></div>;
  return (
    <div>
      <div className="card-subtitle" style={{ marginBottom: 10 }}>{subtitle}</div>
      {rows.map((row) => (
        <div key={row.label} className="allocation-row">
          <div className="allocation-title">
            <span>{row.label}</span>
            <strong>{pct(row.pct, 1)}</strong>
          </div>
          <div className="progress-track"><div className="progress-fill" style={{ width: `${Math.max(0, Math.min(100, row.pct))}%` }} /></div>
          <div className="allocation-meta">
            Cost {fmtExact(row.cost)} · {row.priced === row.count ? `Valued ${fmtExact(row.value)}` : `${row.priced}/${row.count} priced`}
          </div>
        </div>
      ))}
      <div className="form-hint" style={{ marginTop: 10 }}>{title}</div>
    </div>
  );
}

function SectionState({ state, children, emptyText, retry }) {
  if (state === "loading") return <div className="loading-state">Loading analytics…</div>;
  if (state === "error") return (
    <div className="error-state">
      <span>This section could not be loaded. Your data is unchanged.</span>
      <button className="btn btn-ghost btn-sm" onClick={retry}>Retry</button>
    </div>
  );
  if (!children) return <div className="empty-state"><p>{emptyText}</p></div>;
  return children;
}

export default function Analytics({ onNavigate }) {
  const {
    portfolios, currentPortfolioId, holdings, transactions, dividends, sips, stocks,
    dataVersion, portfolioMetrics, summary, fetchValuation, fetchValuationHistory,
  } = useApp();
  const [valuation, setValuation] = useState(null);
  const [history, setHistory] = useState([]);
  const [state, setState] = useState("loading");
  const [range, setRange] = useState("ALL");
  const [attempt, setAttempt] = useState(0);

  // Advanced analytics state
  const [perfPeriod, setPerfPeriod] = useState("monthly");
  const [perfFrom, setPerfFrom] = useState("");
  const [perfTo, setPerfTo] = useState("");
  const [perfData, setPerfData] = useState([]);
  const [perfLoading, setPerfLoading] = useState(false);
  const [perfError, setPerfError] = useState("");
  const [holdingsData, setHoldingsData] = useState({ topPerformers: [], worstPerformers: [], holdings: [] });
  const [compareIds, setCompareIds] = useState([]);
  const [compareData, setCompareData] = useState([]);
  const [compareLoading, setCompareLoading] = useState(false);
  const [advFilters, setAdvFilters] = useState({ sectors: [], assetTypes: [] });

  const retry = useCallback(() => setAttempt((n) => n + 1), []);

  useEffect(() => {
    if (!currentPortfolioId) { setValuation(null); setHistory([]); setState("empty"); return undefined; }
    let alive = true;
    setState("loading");
    Promise.all([fetchValuation(), fetchValuationHistory()])
      .then(([valuationData, historyData]) => {
        if (!alive) return;
        setValuation(valuationData || null);
        setHistory((historyData?.history || []).filter((h) => number(h.value) != null));
        setState("ready");
      })
      .catch(() => { if (alive) setState("error"); });
    return () => { alive = false; };
  }, [currentPortfolioId, dataVersion, attempt, fetchValuation, fetchValuationHistory]);

  // Fetch advanced analytics whenever portfolio/data changes.
  useEffect(() => {
    if (!currentPortfolioId) return;
    let alive = true;
    setPerfLoading(true);
    setPerfError("");
    const qs = new URLSearchParams({ portfolio_id: currentPortfolioId, period: perfPeriod });
    if (perfFrom) qs.set("from", perfFrom);
    if (perfTo) qs.set("to", perfTo);
    get(`/analytics/performance?${qs.toString()}`)
      .then((d) => { if (alive) setPerfData(d.series || []); })
      .catch((e) => { if (alive) setPerfError(e.message || "Performance data unavailable."); })
      .finally(() => { if (alive) setPerfLoading(false); });
    get(`/analytics/holdings?portfolio_id=${currentPortfolioId}`)
      .then((d) => { if (alive) setHoldingsData(d); })
      .catch(() => {});
    get("/analytics/filters")
      .then((d) => { if (alive) setAdvFilters(d); })
      .catch(() => {});
    return () => { alive = false; };
  }, [currentPortfolioId, dataVersion, perfPeriod, perfFrom, perfTo]);

  useEffect(() => {
    if (!compareIds.length) { setCompareData([]); return; }
    let alive = true;
    setCompareLoading(true);
    get(`/analytics/compare?portfolio_ids=${compareIds.join(",")}`)
      .then((d) => { if (alive) setCompareData(d.portfolios || []); })
      .catch(() => { if (alive) setCompareData([]); })
      .finally(() => { if (alive) setCompareLoading(false); });
    return () => { alive = false; };
  }, [compareIds, dataVersion]);

  const metrics = portfolioMetrics();
  const pricedHoldings = normaliseHoldings(valuation, holdings);
  const assetRows = useMemo(() => groupTotals(pricedHoldings, (h) => h.category), [pricedHoldings]);
  const sectorRows = useMemo(() => groupTotals(pricedHoldings, (h) => h.sector), [pricedHoldings]);

  const chartData = useMemo(() => {
    if (range === "ALL") return history;
    if (!history.length) return [];
    const latest = new Date(String(history[history.length - 1].date));
    const days = range === "30D" ? 30 : 90;
    const cutoff = new Date(latest.getTime() - days * 86400000);
    return history.filter((h) => new Date(String(h.date)) >= cutoff);
  }, [history, range]);

  const periodChange = chartData.length > 1
    ? number(chartData[chartData.length - 1].value) - number(chartData[0].value)
    : null;
  const periodPct = periodChange != null && number(chartData[0].value)
    ? (periodChange / number(chartData[0].value)) * 100
    : null;

  const mfRows = useMemo(() => pricedHoldings.filter((h) => h.category === "Mutual Fund"), [pricedHoldings]);
  const sipSummary = useMemo(() => {
    const active = sips.filter((s) => s.status === "ACTIVE");
    return {
      count: sips.length,
      active: active.length,
      monthly: active.reduce((sum, s) => sum + (number(s.amount) || 0), 0),
      invested: sips.reduce((sum, s) => sum + (number(s.totalInvested) || 0), 0),
      pending: sips.filter((s) => s.valuationPending).length,
    };
  }, [sips]);

  const dividendSummary = useMemo(() => {
    const total = dividends.reduce((sum, d) => sum + (number(d.amount) || 0), 0);
    const byType = {};
    dividends.forEach((d) => {
      const key = d.dividendType || "DIVIDEND";
      byType[key] = (byType[key] || 0) + (number(d.amount) || 0);
    });
    const byMonth = {};
    dividends.forEach((d) => {
      const key = String(d.date || "").slice(0, 7) || "Undated";
      byMonth[key] = (byMonth[key] || 0) + (number(d.amount) || 0);
    });
    return {
      total,
      count: dividends.length,
      types: Object.entries(byType).map(([label, amount]) => ({ label, amount })),
      months: Object.entries(byMonth).sort(([a], [b]) => a.localeCompare(b))
        .map(([label, amount]) => ({ label: new Date(`${label}-01`).toLocaleString("en-IN", { month: "short", year: "2-digit" }), amount })),
    };
  }, [dividends]);

  const needsPrices = (valuation?.assetsNeedingPrice ?? metrics.unavailablePrices ?? 0) > 0;
  const currentValue = valuation?.currentValuation ?? metrics.currentValue;
  const unrealised = valuation?.totalReturns ?? metrics.profitLoss;
  const invested = valuation?.totalInvestment ?? metrics.totalInvested;
  const realised = valuation?.realizedPnl ?? summary?.realized_pnl ?? metrics.realizedPnl;
  const dividendIncome = valuation?.dividendIncome ?? summary?.dividend_income ?? metrics.dividendIncome;
  const complete = valuation ? valuation.valuationComplete : metrics.valuationComplete;

  const tooltip = ({ active, payload, label }) => active && payload?.length ? (
    <div className="chart-tooltip"><div>{label}</div><strong>{fmtK(payload[0].value)}</strong></div>
  ) : null;

  return (
    <div className="main-area">
      <div className="topbar">
        <div>
          <div className="topbar-title">Analytics</div>
          <div className="topbar-subtitle">Insights calculated only from recorded trades, dividends and manual prices</div>
        </div>
        <div className="topbar-actions">
          <button className="btn btn-primary btn-sm" onClick={async () => {
            try { await download("/export/portfolio-report", "investiq-portfolio-report.pdf"); }
            catch (e) { alert(e.message || "Report download failed"); }
          }}>📄 Download Portfolio Report (PDF)</button>
          <button className="btn btn-ghost btn-sm" onClick={() => onNavigate && onNavigate("pricehistory")}>Price history →</button>
        </div>
      </div>
      <div className="page-content">
        {state === "error" && (
          <div className="error-state" style={{ marginBottom: 16 }}>
            <span>Analytics data could not be refreshed. Previously saved data is safe.</span>
            <button className="btn btn-primary btn-sm" onClick={retry}>Retry</button>
          </div>
        )}
        {state === "loading" && <div className="loading-state" style={{ marginBottom: 16 }}>Loading analytics…</div>}
        {state === "empty" && (
          <div className="info-strip warning" style={{ marginBottom: 16 }}>Select a portfolio to see its analytics.</div>
        )}
        {needsPrices && (
          <div className="valuation-banner" style={{ marginBottom: 16 }}>
            <div>
              <strong>Valuation is incomplete.</strong>
              <div className="form-hint">Update your asset prices to calculate your current portfolio valuation.</div>
            </div>
            <button className="btn btn-primary btn-sm" onClick={() => onNavigate && onNavigate("pricehistory")}>Update Prices →</button>
          </div>
        )}
        <div className="info-strip" style={{ marginBottom: 16 }}>
          Realised P&amp;L, unrealised P&amp;L and dividend income are shown separately and are never added together as one “profit”.
        </div>

        <div className="section-title">Portfolio overview</div>
        <div className="stat-grid" style={{ marginBottom: 22 }}>
          <div className="stat-card"><div className="stat-icon" style={{ background: "#eff6ff" }}>📊</div><div className="stat-label">Invested cost</div><div className="stat-value" style={{ fontSize: "1.25rem" }}>{fmtExact(invested)}</div><div className="stat-change neutral">From recorded BUY trades</div></div>
          <div className="stat-card"><div className="stat-icon" style={{ background: "#f0fdf4" }}>🏦</div><div className="stat-label">Current valuation</div><div className="stat-value" style={{ fontSize: "1.25rem" }}>{complete ? fmtExact(currentValue) : "Incomplete"}</div><div className="stat-change neutral">{complete ? "Manual prices complete" : `${valuation?.assetsNeedingPrice ?? metrics.unavailablePrices} asset(s) need prices`}</div></div>
          <div className="stat-card"><div className="stat-icon" style={{ background: "#f5f3ff" }}>📈</div><div className="stat-label">Unrealised P&amp;L</div><div className={`stat-value ${signedClass(unrealised)}`} style={{ fontSize: "1.25rem" }}>{complete ? fmtExact(unrealised) : "—"}</div><div className="stat-change neutral">{complete ? `${pct(valuation?.returnsPercentage ?? metrics.returns)} on cost` : "Requires all manual prices"}</div></div>
          <div className="stat-card"><div className="stat-icon" style={{ background: "#fffbeb" }}>✅</div><div className="stat-label">Realised P&amp;L</div><div className={`stat-value ${signedClass(realised)}`} style={{ fontSize: "1.25rem" }}>{fmtExact(realised)}</div><div className="stat-change neutral">Only from completed SELL trades</div></div>
          <div className="stat-card"><div className="stat-icon" style={{ background: "#ecfdf5" }}>💰</div><div className="stat-label">Dividend income</div><div className="stat-value text-success" style={{ fontSize: "1.25rem" }}>{fmtExact(dividendIncome)}</div><div className="stat-change neutral">Recorded separately</div></div>
          <div className="stat-card"><div className="stat-icon" style={{ background: "#f1f5f9" }}>🧾</div><div className="stat-label">Active holdings</div><div className="stat-value" style={{ fontSize: "1.25rem" }}>{pricedHoldings.length}</div><div className="stat-change neutral">{transactions.length} recorded trades</div></div>
        </div>

        <div className="grid-2" style={{ marginBottom: 22 }}>
          <div className="card">
            <div className="card-header"><div><div className="card-title">Asset allocation</div><div className="card-subtitle">By invested cost so incomplete prices do not distort the split</div></div></div>
            <div className="card-body">
              <SectionState state={state} retry={retry} emptyText="Add a trade to see asset allocation.">
                <AllocationList rows={assetRows} title="Percentages use cost basis; valued amounts appear only where a manual price exists." subtitle={`${assetRows.length} asset type(s)`} />
              </SectionState>
            </div>
          </div>
          <div className="card">
            <div className="card-header"><div><div className="card-title">Sector allocation</div><div className="card-subtitle">By invested cost; mutual funds use their published category when no sector exists</div></div></div>
            <div className="card-body">
              <SectionState state={state} retry={retry} emptyText="No sector data is available yet.">
                <AllocationList rows={sectorRows} title="Unspecified means the catalogue has no sector for this asset." subtitle={`${sectorRows.length} sector(s)`} />
              </SectionState>
            </div>
          </div>
        </div>

        <div className="card" style={{ marginBottom: 22 }}>
          <div className="card-header">
            <div>
              <div className="card-title">Performance / historical valuation</div>
              <div className="card-subtitle">
                From dated manual price snapshots · period change {periodChange == null ? "—" : `${fmtK(periodChange)} (${pct(periodPct)})`}
              </div>
            </div>
            <div className="tab-group">
              {[["30D", "30D"], ["90D", "90D"], ["ALL", "All"]].map(([id, label]) => (
                <button key={id} className={`tab-btn ${range === id ? "active" : ""}`} onClick={() => setRange(id)}>{label}</button>
              ))}
            </div>
          </div>
          <div className="card-body">
            {state === "error" ? (
              <div className="error-state"><span>Valuation history could not be loaded.</span><button className="btn btn-primary btn-sm" onClick={retry}>Retry</button></div>
            ) : state === "loading" ? <div className="loading-state">Loading history…</div> : chartData.length > 1 ? (
              <ResponsiveContainer width="100%" height={260}>
                <AreaChart data={chartData}>
                  <defs><linearGradient id="analyticsValue" x1="0" y1="0" x2="0" y2="1"><stop offset="5%" stopColor="#2563eb" stopOpacity={0.18} /><stop offset="95%" stopColor="#2563eb" stopOpacity={0} /></linearGradient></defs>
                  <CartesianGrid strokeDasharray="3 3" stroke="#f1f5f9" />
                  <XAxis dataKey="date" tick={{ fontSize: 10, fill: "#94a3b8" }} tickFormatter={(v) => String(v).slice(5)} />
                  <YAxis tick={{ fontSize: 10, fill: "#94a3b8" }} width={64} tickFormatter={fmtK} />
                  <Tooltip content={tooltip} />
                  <Area type="monotone" dataKey="value" stroke="#2563eb" strokeWidth={2.5} fill="url(#analyticsValue)" dot={false} />
                </AreaChart>
              </ResponsiveContainer>
            ) : (
              <div className="empty-state" style={{ minHeight: 200 }}>
                <div className="empty-state-icon">📅</div>
                <p>Not enough recorded price snapshots yet. Record prices on different dates to build a real valuation history.</p>
              </div>
            )}
          </div>
        </div>

        <div className="grid-2" style={{ marginBottom: 22 }}>
          <div className="card">
            <div className="card-header"><div><div className="card-title">Mutual fund analysis</div><div className="card-subtitle">Verified AMFI data, without invented returns</div></div></div>
            <div className="card-body">
              {mfRows.length === 0 ? (
                <div className="empty-state"><p>No mutual fund holdings yet. Fund analysis appears once you record a fund trade.</p></div>
              ) : (
                <>
                  <div className="mini-stat-row" style={{ marginBottom: 14 }}>
                    <div className="mini-stat"><span>Fund holdings</span><strong>{mfRows.length}</strong></div>
                    <div className="mini-stat"><span>Invested</span><strong>{fmtExact(mfRows.reduce((s, h) => s + h.cost, 0))}</strong></div>
                    <div className="mini-stat"><span>Priced</span><strong>{mfRows.filter((h) => h.value != null).length}/{mfRows.length}</strong></div>
                    <div className="mini-stat"><span>NAV history</span><strong>Not available</strong></div>
                  </div>
                  <div className="table-wrapper" style={{ maxHeight: 240 }}>
                    <table>
                      <thead><tr><th>Scheme</th><th style={{ textAlign: "right" }}>Invested</th><th style={{ textAlign: "right" }}>Current / NAV</th></tr></thead>
                      <tbody>
                        {mfRows.slice(0, 6).map((h) => {
                          const stock = stocks.find((s) => s.id === h.id);
                          return (
                            <tr key={h.id}>
                              <td>
                                <div className="td-name" style={{ color: "#0f172a", fontWeight: 600 }}>{stock?.schemeName || stock?.name || h.name}</div>
                                <div className="asset-subline">{stock?.amfiCode ? `AMFI ${stock.amfiCode}` : h.symbol || "—"} · {stock?.amcName || "AMC not published"}</div>
                              </td>
                              <td style={{ textAlign: "right" }}>{fmtExact(h.cost)}</td>
                              <td style={{ textAlign: "right" }}>{h.value == null ? "Price required" : fmtExact(h.value, 4)}<div className="asset-subline">Ref. NAV {stock?.referenceNav == null ? "—" : fmtExact(stock.referenceNav, 4)}</div></td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
                  <div className="form-hint" style={{ marginTop: 10 }}>AMFI NAVAll.txt provides one dated NAV snapshot per scheme, so return-over-time charts are not shown.</div>
                </>
              )}
            </div>
          </div>

          <div className="card">
            <div className="card-header"><div><div className="card-title">SIP analysis</div><div className="card-subtitle">Manual tracking only — no bank mandate, auto-debit or payment collection</div></div></div>
            <div className="card-body">
              {sipSummary.count === 0 ? (
                <div className="empty-state"><p>No SIP plans recorded. Create one from the Mutual Funds page to track instalments manually.</p></div>
              ) : (
                <>
                  <div className="mini-stat-row" style={{ marginBottom: 14 }}>
                    <div className="mini-stat"><span>Total plans</span><strong>{sipSummary.count}</strong></div>
                    <div className="mini-stat"><span>Active</span><strong>{sipSummary.active}</strong></div>
                    <div className="mini-stat"><span>Monthly commitment</span><strong>{fmtExact(sipSummary.monthly)}</strong></div>
                    <div className="mini-stat"><span>Instalments invested</span><strong>{fmtExact(sipSummary.invested)}</strong></div>
                  </div>
                  <div className="table-wrapper" style={{ maxHeight: 240 }}>
                    <table>
                      <thead><tr><th>Plan</th><th style={{ textAlign: "right" }}>Invested</th><th style={{ textAlign: "right" }}>Return</th></tr></thead>
                      <tbody>
                        {sips.slice(0, 6).map((s) => (
                          <tr key={s.sip_id}>
                            <td>
                              <div className="td-name" style={{ color: "#0f172a", fontWeight: 600 }}>{s.scheme_name || s.symbol || `SIP #${s.sip_id}`}</div>
                              <div className="asset-subline">{s.frequency} · {s.status} · {s.instalments || 0} instalment(s)</div>
                            </td>
                            <td style={{ textAlign: "right" }}>{fmtExact(s.totalInvested)}</td>
                            <td style={{ textAlign: "right" }}>
                              {s.valuationPending ? "Price required" : <span className={signedClass(s.returns)}>{fmtExact(s.returns)} ({pct(s.returnsPct)})</span>}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  {sipSummary.pending > 0 && <div className="form-hint" style={{ marginTop: 10 }}>{sipSummary.pending} plan(s) cannot be valued until a manual price or published NAV is available.</div>}
                </>
              )}
            </div>
          </div>
        </div>

        <div className="card">
          <div className="card-header">
            <div>
              <div className="card-title">Dividend analysis</div>
              <div className="card-subtitle">Recorded distributions only — never included in realised or unrealised capital P&amp;L</div>
            </div>
          </div>
          <div className="card-body">
            {dividendSummary.count === 0 ? (
              <div className="empty-state"><p>No dividends recorded yet. Add one from the Dividends page to see trends.</p></div>
            ) : (
              <>
                <div className="mini-stat-row" style={{ marginBottom: 14 }}>
                  <div className="mini-stat"><span>Total income</span><strong className="text-success">{fmtExact(dividendSummary.total)}</strong></div>
                  <div className="mini-stat"><span>Payments</span><strong>{dividendSummary.count}</strong></div>
                  <div className="mini-stat"><span>Types</span><strong>{dividendSummary.types.length}</strong></div>
                  <div className="mini-stat"><span>Months active</span><strong>{dividendSummary.months.length}</strong></div>
                </div>
                {dividendSummary.months.length > 1 ? (
                  <ResponsiveContainer width="100%" height={200}>
                    <BarChart data={dividendSummary.months} barSize={22}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#f1f5f9" />
                      <XAxis dataKey="label" tick={{ fontSize: 10 }} />
                      <YAxis tick={{ fontSize: 10 }} width={62} tickFormatter={fmtK} />
                      <Tooltip formatter={(v) => fmtExact(v)} />
                      <Bar dataKey="amount" name="Dividend income" radius={[3, 3, 0, 0]}>
                        {dividendSummary.months.map((d, i) => <Cell key={i} fill="#16a34a" />)}
                      </Bar>
                    </BarChart>
                  </ResponsiveContainer>
                ) : (
                  <div className="form-hint">A monthly trend needs dividends on more than one date.</div>
                )}
                <div className="legend-row" style={{ marginTop: 12 }}>
                  {dividendSummary.types.map((t) => <span key={t.label} className="sector-pill">{t.label}: {fmtExact(t.amount)}</span>)}
                </div>
                <div className="form-hint" style={{ marginTop: 8 }}>Latest recorded dividend: {fmtDate(dividends[0]?.date)}.</div>
              </>
            )}
          </div>
        </div>

        {/* Advanced analytics: performance periods */}
        <div className="card" style={{ marginBottom: 22 }}>
          <div className="card-header">
            <div>
              <div className="card-title">Performance (advanced)</div>
              <div className="card-subtitle">Monthly, quarterly or yearly growth from recorded price snapshots only</div>
            </div>
            <div className="tab-group">
              {[["monthly", "Monthly"], ["quarterly", "Quarterly"], ["yearly", "Yearly"]].map(([id, label]) => (
                <button key={id} className={`tab-btn ${perfPeriod === id ? "active" : ""}`}
                  onClick={() => setPerfPeriod(id)}>{label}</button>
              ))}
            </div>
          </div>
          <div className="card-body">
            <div style={{ display: "flex", gap: 8, marginBottom: 12, flexWrap: "wrap", alignItems: "center" }}>
              <input type="date" className="form-control" value={perfFrom} onChange={(e) => setPerfFrom(e.target.value)} style={{ maxWidth: 160 }} />
              <span className="form-hint">to</span>
              <input type="date" className="form-control" value={perfTo} onChange={(e) => setPerfTo(e.target.value)} style={{ maxWidth: 160 }} />
              {(perfFrom || perfTo) && (
                <button className="btn btn-ghost btn-sm" onClick={() => { setPerfFrom(""); setPerfTo(""); }}>Clear</button>
              )}
            </div>
            {perfLoading && <div className="loading-state">Loading performance…</div>}
            {perfError && <div className="error-state"><span>{perfError}</span></div>}
            {!perfLoading && !perfError && perfData.length === 0 && (
              <div className="empty-state"><p>No recorded price snapshots in the selected range.</p></div>
            )}
            {!perfLoading && perfData.length > 0 && (
              <ResponsiveContainer width="100%" height={260}>
                <AreaChart data={perfData}>
                  <defs><linearGradient id="advValue" x1="0" y1="0" x2="0" y2="1"><stop offset="5%" stopColor="#2563eb" stopOpacity={0.18} /><stop offset="95%" stopColor="#2563eb" stopOpacity={0} /></linearGradient></defs>
                  <CartesianGrid strokeDasharray="3 3" stroke="#f1f5f9" />
                  <XAxis dataKey="period" tick={{ fontSize: 10, fill: "#94a3b8" }} />
                  <YAxis tick={{ fontSize: 10, fill: "#94a3b8" }} width={64} tickFormatter={fmtK} />
                  <Tooltip content={({ active, payload, label }) => active && payload?.length ? (
                    <div className="chart-tooltip"><div>{label}</div><strong>{fmtK(payload[0].value)}</strong></div>
                  ) : null} />
                  <Area type="monotone" dataKey="value" stroke="#2563eb" strokeWidth={2.5} fill="url(#advValue)" dot={{ r: 3 }} />
                </AreaChart>
              </ResponsiveContainer>
            )}
            {!perfLoading && perfData.length > 0 && (
              <div className="table-wrapper" style={{ marginTop: 12, maxHeight: 220 }}>
                <table>
                  <thead><tr><th>Period</th><th style={{ textAlign: "right" }}>Value</th><th style={{ textAlign: "right" }}>Invested</th><th style={{ textAlign: "right" }}>P&L</th><th style={{ textAlign: "right" }}>Return %</th><th>Status</th></tr></thead>
                  <tbody>
                    {perfData.map((p) => (
                      <tr key={p.period}>
                        <td>{p.period}</td>
                        <td style={{ textAlign: "right" }}>{p.complete ? fmtExact(p.value) : "Incomplete"}</td>
                        <td style={{ textAlign: "right" }}>{fmtExact(p.investment)}</td>
                        <td style={{ textAlign: "right" }} className={signedClass(p.returns)}>{p.complete ? fmtExact(p.returns) : "—"}</td>
                        <td style={{ textAlign: "right" }}>{p.complete ? pct(p.returnsPct) : "—"}</td>
                        <td>{p.complete ? "Complete" : `${p.assetsNeedingPrice} need price`}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>

        {/* Top / worst performers */}
        <div className="grid-2" style={{ marginBottom: 22 }}>
          <div className="card">
            <div className="card-header"><div><div className="card-title">Top performers</div><div className="card-subtitle">By unrealised profit/loss</div></div></div>
            <div className="card-body">
              {holdingsData.topPerformers?.length ? (
                <div className="table-wrapper">
                  <table>
                    <thead><tr><th>Asset</th><th style={{ textAlign: "right" }}>Invested</th><th style={{ textAlign: "right" }}>P&L</th></tr></thead>
                    <tbody>
                      {holdingsData.topPerformers.map((h) => (
                        <tr key={h.stockId}>
                          <td>{h.name || h.symbol}</td>
                          <td style={{ textAlign: "right" }}>{fmtExact(h.totalInvestment)}</td>
                          <td style={{ textAlign: "right" }} className="text-success">{fmtExact(h.profitLoss)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : <div className="empty-state"><p>No priced holdings yet.</p></div>}
            </div>
          </div>
          <div className="card">
            <div className="card-header"><div><div className="card-title">Worst performers</div><div className="card-subtitle">By unrealised profit/loss</div></div></div>
            <div className="card-body">
              {holdingsData.worstPerformers?.length ? (
                <div className="table-wrapper">
                  <table>
                    <thead><tr><th>Asset</th><th style={{ textAlign: "right" }}>Invested</th><th style={{ textAlign: "right" }}>P&L</th></tr></thead>
                    <tbody>
                      {holdingsData.worstPerformers.map((h) => (
                        <tr key={h.stockId}>
                          <td>{h.name || h.symbol}</td>
                          <td style={{ textAlign: "right" }}>{fmtExact(h.totalInvestment)}</td>
                          <td style={{ textAlign: "right" }} className="text-danger">{fmtExact(h.profitLoss)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : <div className="empty-state"><p>No priced holdings yet.</p></div>}
            </div>
          </div>
        </div>

        {/* Portfolio comparison */}
        <div className="card" style={{ marginBottom: 22 }}>
          <div className="card-header">
            <div>
              <div className="card-title">Portfolio comparison</div>
              <div className="card-subtitle">Compare your own portfolios — investment, valuation, returns, allocation and sector exposure</div>
            </div>
          </div>
          <div className="card-body">
            <div style={{ display: "flex", gap: 8, marginBottom: 12, flexWrap: "wrap" }}>
              {portfolios.map((p) => (
                <label key={p.portfolio_id} style={{ display: "flex", alignItems: "center", gap: 4, fontSize: 13 }}>
                  <input type="checkbox" checked={compareIds.includes(p.portfolio_id)}
                    onChange={(e) => {
                      setCompareIds((prev) => e.target.checked
                        ? [...prev, p.portfolio_id]
                        : prev.filter((id) => id !== p.portfolio_id));
                    }} />
                  {p.portfolio_name}
                </label>
              ))}
            </div>
            {compareLoading && <div className="loading-state">Loading comparison…</div>}
            {!compareLoading && compareData.length === 0 && (
              <div className="empty-state"><p>Select at least one portfolio to compare.</p></div>
            )}
            {!compareLoading && compareData.length > 0 && (
              <div className="table-wrapper">
                <table>
                  <thead><tr><th>Portfolio</th><th style={{ textAlign: "right" }}>Invested</th><th style={{ textAlign: "right" }}>Valuation</th><th style={{ textAlign: "right" }}>P&L</th><th style={{ textAlign: "right" }}>Return %</th><th style={{ textAlign: "right" }}>Holdings</th><th style={{ textAlign: "right" }}>Active SIPs</th></tr></thead>
                  <tbody>
                    {compareData.map((p) => (
                      <tr key={p.portfolioId}>
                        <td>{p.portfolioName}</td>
                        <td style={{ textAlign: "right" }}>{fmtExact(p.totalInvestment)}</td>
                        <td style={{ textAlign: "right" }}>{p.valuationComplete ? fmtExact(p.currentValuation) : "Incomplete"}</td>
                        <td style={{ textAlign: "right" }} className={signedClass(p.totalReturns)}>{p.valuationComplete ? fmtExact(p.totalReturns) : "—"}</td>
                        <td style={{ textAlign: "right" }}>{p.valuationComplete ? pct(p.returnsPercentage) : "—"}</td>
                        <td style={{ textAlign: "right" }}>{p.holdingCount}</td>
                        <td style={{ textAlign: "right" }}>{p.activeSips}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
