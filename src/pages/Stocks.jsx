import { useEffect, useMemo, useState } from "react";
import { useApp } from "../context/AppContext";

const fmt = (n) => (n == null ? "—" : "₹" + Number(n).toLocaleString("en-IN", { maximumFractionDigits: 2 }));
const SOURCE_LABEL = {
  MANUAL: "Manually Updated", NOT_UPDATED: "Not Updated",
  UNAVAILABLE: "Not Updated", UNKNOWN: "Not Updated",
};
const CATEGORIES = ["Equity", "ETF", "Mutual Fund", "Index Fund", "Gold", "Silver", "Commodity", "Index", "Forex", "Other"];

function TradeModal({ stock, initialMode = "BUY", onClose }) {
  const { buyStock, sellStock, holdings } = useApp();
  const holding = holdings.find((h) => h.stock_id === stock.id);
  const available = holding ? Number(holding.quantity) : 0;
  const [mode, setMode] = useState(initialMode);
  const [qty, setQty] = useState(1);
  const [price, setPrice] = useState("");
  const [date, setDate] = useState(new Date().toISOString().slice(0, 10));
  const [confirming, setConfirming] = useState(false);

  const q = Number(qty);
  const p = Number(price);
  const total = (Number.isFinite(q) ? q : 0) * (Number.isFinite(p) ? p : 0);
  const average = holding ? Number(holding.average_buy_price) : 0;
  const estimatedPnl = mode === "SELL" && Number.isFinite(p) ? (p - average) * (Number.isFinite(q) ? q : 0) : 0;
  const canSubmit = q > 0 && p > 0 && !!date && (mode === "BUY" || q <= available + 0.00001);

  const submit = async () => {
    const res = mode === "BUY"
      ? await buyStock(stock.id, q, p, date)
      : await sellStock(stock.id, q, p, date);
    if (res && res.success) onClose();
  };

  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()} style={{ maxWidth: 520 }}>
        <div className="modal-header">
          <div>
            <div className="modal-title">{mode === "BUY" ? "Buy" : "Sell"} — {stock.symbol}</div>
            <div style={{ fontSize: "0.78rem", color: "#64748b" }}>{stock.name} · {stock.exchange}</div>
          </div>
          <button className="modal-close" onClick={onClose}>✕</button>
        </div>
        <div className="modal-body">
          <div className="demo-banner">⚠️ Manual portfolio tracking only — no real money or exchange orders are placed.</div>
          <div className="tab-group" style={{ margin: "14px 0" }}>
            <button className={`tab-btn ${mode === "BUY" ? "active" : ""}`} onClick={() => { setMode("BUY"); setConfirming(false); }}>Buy</button>
            <button className={`tab-btn ${mode === "SELL" ? "active" : ""}`} onClick={() => { setMode("SELL"); setConfirming(false); }}>Sell</button>
          </div>
          {mode === "SELL" && (
            <div className="info-strip" style={{ marginBottom: 12 }}>
              Available to sell: <strong>{available}</strong> units · Average cost: <strong>{fmt(average)}</strong>
            </div>
          )}
          <div className="form-row">
            <div className="form-group">
              <label className="form-label">Quantity *</label>
              <input className="form-control" type="number" min="0.0001" step="any" value={qty} onChange={(e) => setQty(e.target.value)} />
            </div>
            <div className="form-group">
              <label className="form-label">Price per unit (₹) *</label>
              <input className="form-control" type="number" min="0.0001" step="0.01" value={price} onChange={(e) => setPrice(e.target.value)} placeholder={stock.price == null ? "Enter actual price" : ""} />
            </div>
          </div>
          <div className="form-group">
            <label className="form-label">Transaction date *</label>
            <input className="form-control" type="date" value={date} onChange={(e) => setDate(e.target.value)} />
          </div>
          <div className="info-strip">
            <div><span>Estimated value</span><strong>{fmt(total)}</strong></div>
            {mode === "SELL" && <div><span>Estimated realised P&amp;L (average cost)</span><strong style={{ color: estimatedPnl >= 0 ? "#16a34a" : "#dc2626" }}>{fmt(estimatedPnl)}</strong></div>}
            <div><span>Fees / taxes</span><strong>Excluded</strong></div>
          </div>
          {mode === "SELL" && q > available && <div className="form-error">You cannot sell more than {available} units.</div>}
          {confirming && (
            <div className="demo-banner" style={{ marginTop: 12 }}>
              Confirm {mode.toLowerCase()} of {q} units of {stock.symbol} at {fmt(p)} on {date} for {fmt(total)}?
            </div>
          )}
        </div>
        <div className="modal-footer">
          <button className="btn btn-ghost" onClick={onClose}>Cancel</button>
          {confirming
            ? <button className={`btn ${mode === "BUY" ? "btn-success" : "btn-danger"}`} disabled={!canSubmit} onClick={submit}>Confirm {mode}</button>
            : <button className={`btn ${mode === "BUY" ? "btn-success" : "btn-danger"}`} disabled={!canSubmit} onClick={() => setConfirming(true)}>Review {mode}</button>}
        </div>
      </div>
    </div>
  );
}

function DeleteAssetModal({ stock, onClose, onDeleted }) {
  const { previewAssetDeletion, deleteCustomAsset, isInWatchlist, toggleWatchlist } = useApp();
  const [preview, setPreview] = useState(null);
  const [error, setError] = useState("");
  const [reason, setReason] = useState("");
  const [working, setWorking] = useState(false);

  const load = () => previewAssetDeletion(stock.id)
    .then(setPreview)
    .catch((e) => setError(e.message || "Could not load deletion preview."));

  useEffect(() => { load(); }, [stock.id]); // eslint-disable-line react-hooks/exhaustive-deps

  const confirm = async () => {
    setWorking(true);
    setError("");
    const res = await deleteCustomAsset(stock.id, reason);
    setWorking(false);
    if (res.success) onDeleted();
    else setError(res.message || "Deletion failed.");
  };

  const removeWatchlist = async () => {
    await toggleWatchlist(stock);
    await load();
  };

  return (
    <div className="modal-overlay" onClick={working ? undefined : onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()} style={{ maxWidth: 600 }}>
        <div className="modal-header">
          <div>
            <div className="modal-title">Delete custom asset?</div>
            <div style={{ fontSize: "0.78rem", color: "#64748b" }}>Official catalogue records are never deleted.</div>
          </div>
          <button className="modal-close" onClick={onClose} disabled={working}>✕</button>
        </div>
        <div className="modal-body">
          <div className="delete-detail-card">
            <div><span>Symbol</span><strong>{stock.symbol}</strong></div>
            <div><span>Name</span><strong>{stock.name}</strong></div>
            <div><span>Type</span><strong>{stock.category}</strong></div>
            <div><span>Exchange / fund house</span><strong>{stock.exchange}</strong></div>
            <div><span>Recorded by you</span><strong>{stock.createdByInvestorId ? "Yes" : "Ownership unverified"}</strong></div>
          </div>

          {!preview && !error && <div className="info-strip">Checking references and ownership…</div>}
          {error && <div className="notification error" style={{ position: "static", marginTop: 12 }}>{error}</div>}

          {preview && preview.dependencies.length > 0 && (
            <div className={preview.canDelete ? "delete-effects" : "delete-blocked"}>
              <strong>{preview.canDelete ? "Handled with this deletion" : "References that protect this asset"}</strong>
              <ul>
                {preview.dependencies.map((dep, i) => (
                  <li key={i}><b>{dep.type}</b> ({dep.count}): {dep.alternative}</li>
                ))}
              </ul>
            </div>
          )}

          {preview && !preview.canDelete && (
            <>
              <div className="delete-blocked">
                <strong>Deletion blocked to protect financial data.</strong>
                <ul>{preview.reasons.map((r, i) => <li key={i}>{r}</li>)}</ul>
              </div>
              {isInWatchlist(stock.id) && (
                <button className="btn btn-ghost btn-sm" onClick={removeWatchlist} style={{ marginTop: 10 }}>
                  Remove from my watchlist instead
                </button>
              )}
            </>
          )}

          {preview?.canDelete && (
            <>
              <div className="form-group" style={{ marginTop: 12 }}>
                <label className="form-label">Reason (optional, stored in audit)</label>
                <input className="form-control" value={reason} onChange={(e) => setReason(e.target.value)}
                       placeholder="e.g. Created by mistake" maxLength={500} />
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

function CustomAssetModal({ onClose }) {
  const { createCustomAsset, searchAssets } = useApp();
  const [form, setForm] = useState({ name: "", symbol: "", category: "Equity", exchange: "NSE", sector: "" });
  const [dup, setDup] = useState(null);
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });

  useEffect(() => {
    let alive = true;
    if (form.symbol.trim().length < 2) { setDup(null); return; }
    const timer = setTimeout(() => {
      searchAssets({ search: form.symbol.trim(), exchange: form.exchange.trim() || undefined, pageSize: 20 })
        .then((data) => {
          if (!alive) return;
          const match = data.stocks.find((s) => s.symbol.toUpperCase() === form.symbol.trim().toUpperCase());
          setDup(match || null);
        }).catch(() => {});
    }, 350);
    return () => { alive = false; clearTimeout(timer); };
  }, [form.symbol, form.exchange, searchAssets]);

  const submit = async (e) => {
    e.preventDefault();
    setError("");
    const name = form.name.trim();
    const symbol = form.symbol.trim().toUpperCase();
    const exchange = form.exchange.trim().toUpperCase();
    if (name.length < 2) return setError("Enter a name of at least 2 characters.");
    if (!/^[A-Z0-9&.\-/]{1,20}$/.test(symbol)) return setError("Symbol may contain letters, numbers, . - & or / (max 20).");
    if (!exchange) return setError("Exchange / fund house is required.");
    setSaving(true);
    const res = await createCustomAsset({
      name, symbol, exchange, category: form.category,
      sector: form.sector.trim() || "Custom",
    });
    setSaving(false);
    if (res && res.success) onClose();
    else setError(res?.message || "Could not save the asset.");
  };

  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()} style={{ maxWidth: 500 }}>
        <div className="modal-header">
          <div className="modal-title">Add Custom Asset</div>
          <button className="modal-close" onClick={onClose}>✕</button>
        </div>
        <form onSubmit={submit}>
          <div className="modal-body">
            <div className="demo-banner">Custom assets are marked and can be used in portfolios. Only add instruments you can verify yourself.</div>
            {error && <div className="notification error" style={{ position: "static", marginBottom: 12 }}>{error}</div>}
            <div className="form-group">
              <label className="form-label">Asset name *</label>
              <input className="form-control" value={form.name} onChange={set("name")} placeholder="e.g. My Private Fund" required />
            </div>
            <div className="form-row">
              <div className="form-group">
                <label className="form-label">Symbol / code *</label>
                <input className="form-control" value={form.symbol} onChange={(e) => setForm({ ...form, symbol: e.target.value.toUpperCase() })} placeholder="e.g. MYPFUND" required />
              </div>
              <div className="form-group">
                <label className="form-label">Asset type *</label>
                <select className="form-control" value={form.category} onChange={set("category")}>
                  {CATEGORIES.filter((c) => c !== "Index" && c !== "Forex").map((c) => <option key={c}>{c}</option>)}
                </select>
              </div>
            </div>
            <div className="form-row">
              <div className="form-group">
                <label className="form-label">Exchange / fund house *</label>
                <input className="form-control" value={form.exchange} onChange={(e) => setForm({ ...form, exchange: e.target.value.toUpperCase() })} placeholder="NSE / HDFC MF" required />
              </div>
              <div className="form-group">
                <label className="form-label">Sector</label>
                <input className="form-control" value={form.sector} onChange={set("sector")} placeholder="Optional" />
              </div>
            </div>
            <div className="info-strip">
              Current price is intentionally empty. Record it later from My Portfolio after verifying it yourself.
            </div>
            {dup && (
              <div className="info-strip warning">
                ⚠️ <strong>{dup.symbol}</strong> already exists on {dup.exchange} ({dup.name}). Saving will reuse it — no duplicate entry.
              </div>
            )}
          </div>
          <div className="modal-footer">
            <button type="button" className="btn btn-ghost" onClick={onClose}>Cancel</button>
            <button type="submit" className="btn btn-primary" disabled={saving}>
              {saving ? "Saving…" : dup ? "Use Existing Asset" : "Add Asset"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}

export default function Stocks() {
  const { searchAssets, isInWatchlist, toggleWatchlist, holdings } = useApp();
  const [search, setSearch] = useState("");
  const [debounced, setDebounced] = useState("");
  const [category, setCategory] = useState("ALL");
  const [exchange, setExchange] = useState("ALL");
  const [sector, setSector] = useState("ALL");
  const [sort, setSort] = useState("name");
  const [page, setPage] = useState(1);
  const [data, setData] = useState({ stocks: [], total: 0, page: 1, hasMore: false, facets: { categories: [], exchanges: [] } });
  const [loading, setLoading] = useState(true);
  const [selected, setSelected] = useState(null);
  const [tradeMode, setTradeMode] = useState("BUY");
  const [showCustom, setShowCustom] = useState(false);
  const [pendingDelete, setPendingDelete] = useState(null);
  const pageSize = 20;

  useEffect(() => {
    const t = setTimeout(() => setDebounced(search.trim()), 300);
    return () => clearTimeout(t);
  }, [search]);

  useEffect(() => { setPage(1); }, [debounced, category, exchange, sector, sort]);

  useEffect(() => {
    let alive = true;
    setLoading(true);
    searchAssets({
      search: debounced, category, exchange, sector, sort,
      page, pageSize,
    }).then((res) => {
      if (alive) { setData(res); setLoading(false); }
    }).catch(() => { if (alive) setLoading(false); });
    return () => { alive = false; };
  }, [debounced, category, exchange, sector, sort, page, searchAssets]);

  const clearFilters = () => {
    setSearch("");
    setCategory("ALL");
    setExchange("ALL");
    setSector("ALL");
    setSort("name");
    setPage(1);
  };

  const held = useMemo(() => new Set(holdings.map((h) => h.stock_id)), [holdings]);

  return (
    <div className="main-area" style={{ overflow: "hidden", display: "flex", flexDirection: "column" }}>
      <div className="topbar">
        <div>
          <div className="topbar-title">Asset Catalogue</div>
          <div className="topbar-subtitle">Search verified instruments across Indian exchanges and AMFI schemes</div>
        </div>
        <div className="topbar-actions">
          <button className="btn btn-primary btn-sm" onClick={() => setShowCustom(true)}>+ Add Custom Asset</button>
        </div>
      </div>
      <div className="page-content">
        <div className="info-strip warning" style={{ marginBottom: 16 }}>
          Catalogue prices are empty until you record a verified price in My Portfolio. “Not Updated” means no manual price exists for your account.
        </div>

        <div className="card" style={{ marginBottom: 16, padding: "16px 20px" }}>
          <div style={{ display: "flex", gap: 12, flexWrap: "wrap", alignItems: "center" }}>
            <div className="search-bar" style={{ flex: 1, minWidth: 220 }}>
              <span>🔍</span>
              <input placeholder="Search company, symbol, sector, AMC, exchange..." value={search} onChange={(e) => setSearch(e.target.value)} />
              {search && <button style={{ background: "none", border: "none", cursor: "pointer", color: "#94a3b8" }} onClick={() => setSearch("")}>✕</button>}
            </div>
            <select className="form-control" style={{ width: 160 }} value={category} onChange={(e) => setCategory(e.target.value)}>
              <option value="ALL">All asset types</option>
              {CATEGORIES.map((c) => <option key={c}>{c}</option>)}
            </select>
            <select className="form-control" style={{ width: 150 }} value={exchange} onChange={(e) => setExchange(e.target.value)}>
              <option value="ALL">All exchanges</option>
              {(data.facets?.exchanges || []).map((x) => <option key={x.value} value={x.value}>{x.value} ({x.n})</option>)}
            </select>
            <select className="form-control" style={{ width: 165 }} value={sector} onChange={(e) => setSector(e.target.value)}>
              <option value="ALL">All sectors</option>
              {(data.facets?.sectors || []).map((x) => <option key={x.value} value={x.value}>{x.value}</option>)}
            </select>
            <select className="form-control" style={{ width: 150 }} value={sort} onChange={(e) => setSort(e.target.value)}>
              <option value="name">Sort: Name A–Z</option>
              <option value="symbol">Sort: Symbol A–Z</option>
              <option value="fundHouse">Sort: Fund house A–Z</option>
              <option value="updated">Sort: Recently updated</option>
            </select>
            <button className="btn btn-ghost btn-sm" onClick={clearFilters}>Clear filters</button>
          </div>
          {(search || category !== "ALL" || exchange !== "ALL" || sector !== "ALL" || sort !== "name") && (
            <div className="chips" style={{ marginTop: 10 }}>
              {search && <span className="chip active" onClick={() => setSearch("")}>Search: {search} ✕</span>}
              {category !== "ALL" && <span className="chip active" onClick={() => setCategory("ALL")}>{category} ✕</span>}
              {exchange !== "ALL" && <span className="chip active" onClick={() => setExchange("ALL")}>{exchange} ✕</span>}
              {sector !== "ALL" && <span className="chip active" onClick={() => setSector("ALL")}>{sector} ✕</span>}
              {sort !== "name" && <span className="chip" onClick={() => setSort("name")}>Sort: {sort} ✕</span>}
            </div>
          )}
        </div>

        <div className="card">
          <div style={{ padding: "10px 16px", borderBottom: "1px solid #f1f5f9", fontSize: "0.8rem", color: "#64748b" }}>
            {loading ? "Searching…" : `${data.total.toLocaleString("en-IN")} instruments found · page ${data.page}`}
          </div>
          <div className="table-wrapper">
            <table>
              <thead>
                <tr>
                  <th>Instrument</th>
                  <th>Type</th>
                  <th>Exchange</th>
                  <th>Sector / AMC</th>
                  <th style={{ textAlign: "right" }}>Price / NAV</th>
                  <th>Source</th>
                  <th style={{ textAlign: "right" }}>Updated</th>
                  <th style={{ textAlign: "center" }}>Actions</th>
                </tr>
              </thead>
              <tbody>
                {data.stocks.map((s) => (
                  <tr key={s.id}>
                    <td>
                      <div className="td-name" style={{ fontWeight: 700 }}>
                        {s.displayName || s.name}
                        {s.isCustom && <span className="sector-pill" style={{ marginLeft: 6, background: "#f5f3ff", color: "#7c3aed" }}>Custom</span>}
                      </div>
                      <div className="td-symbol">{s.symbol}{s.category === "Mutual Fund" && (s.schemePlan || s.schemeOption) ? ` · ${[s.schemePlan, s.schemeOption].filter(Boolean).join(" · ")}` : ""}</div>
                    </td>
                    <td><span className="sector-pill">{s.category}</span></td>
                    <td style={{ fontSize: "0.8rem", color: "#64748b" }}>{s.exchange}</td>
                    <td style={{ fontSize: "0.8rem", color: "#64748b" }}>{s.category === "Mutual Fund" ? (s.fundHouse || s.amcName || "—") : (s.displaySector || s.sector || "—")}</td>
                    <td style={{ textAlign: "right", fontWeight: 700 }}>
                      {s.price != null ? fmt(s.price) : s.referenceNav != null ? `${fmt(s.referenceNav)} NAV` : "Not Updated"}
                    </td>
                    <td>
                      <span className={`price-source ${s.priceSource.toLowerCase()}`}>
                        {s.price == null && s.referenceNav != null ? (s.referenceSource || "AMFI reference") : (SOURCE_LABEL[s.priceSource] || s.priceSource)}
                      </span>
                      {s.price == null && s.referenceNavDate && <div style={{ fontSize: "0.7rem", color: "#94a3b8" }}>{String(s.referenceNavDate).slice(0, 10)}</div>}
                    </td>
                    <td style={{ textAlign: "right", fontSize: "0.72rem", color: "#94a3b8" }}>
                      {s.lastUpdated ? String(s.lastUpdated).slice(0, 16).replace("T", " ") : "—"}
                    </td>
                    <td>
                      <div style={{ display: "flex", gap: 4, justifyContent: "center", flexWrap: "wrap" }}>
                        <button className="btn btn-ghost btn-sm" onClick={() => toggleWatchlist(s)}
                                title={isInWatchlist(s.id) ? "Remove from watchlist" : "Add to watchlist"}>
                          {isInWatchlist(s.id) ? "★" : "☆"}
                        </button>
                        {s.isCustom && (
                          <button className="btn btn-ghost btn-sm" onClick={() => setPendingDelete(s)}
                                  title="Delete this custom asset if it has no financial history">🗑 Delete</button>
                        )}
                        {s.isInvestable && (
                          <>
                            <button className="btn btn-success btn-sm" onClick={() => { setSelected(s); setTradeMode("BUY"); }}>Buy</button>
                            {held.has(s.id) && <button className="btn btn-danger btn-sm" onClick={() => { setSelected(s); setTradeMode("SELL"); }}>Sell</button>}
                          </>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
                {!loading && data.stocks.length === 0 && (
                  <tr><td colSpan={8}>
                    <div className="empty-state">
                      <div className="empty-state-icon">🔍</div>
                      <p>No instruments match your search.</p>
                      <button className="btn btn-primary btn-sm" onClick={() => setShowCustom(true)}>+ Add Custom Asset</button>
                    </div>
                  </td></tr>
                )}
              </tbody>
            </table>
          </div>
          <div className="pagination-bar">
            <button className="btn btn-ghost btn-sm" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>← Previous</button>
            <span>Page {data.page}</span>
            <button className="btn btn-ghost btn-sm" disabled={!data.hasMore} onClick={() => setPage((p) => p + 1)}>Next →</button>
          </div>
        </div>
      </div>
      {selected && <TradeModal stock={selected} initialMode={tradeMode} onClose={() => setSelected(null)} />}
      {showCustom && <CustomAssetModal onClose={() => setShowCustom(false)} />}
      {pendingDelete && (
        <DeleteAssetModal stock={pendingDelete} onClose={() => setPendingDelete(null)}
                          onDeleted={() => {
                            setData((prev) => ({ ...prev,
                              stocks: prev.stocks.filter((s) => s.id !== pendingDelete.id),
                              total: Math.max(0, prev.total - 1),
                            }));
                            setPendingDelete(null);
                          }} />
      )}
    </div>
  );
}
