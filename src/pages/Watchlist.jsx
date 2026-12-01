import { useEffect, useMemo, useState } from "react";
import { useApp } from "../context/AppContext";
import AssetDetailsModal from "../components/AssetDetailsModal";
import { assetView, fmtDate, fmtMoney, sourceLabel } from "../utils/assets";

const TYPE_OPTIONS = [
  ["ALL", "All types"], ["Equity", "Stocks"], ["Mutual Fund", "Mutual Funds"],
  ["ETF", "ETFs"], ["Index", "Indices"], ["Other", "Other"],
];

const matchesType = (category, filter) => {
  if (filter === "ALL") return true;
  if (filter === "Other") return !["Equity", "Mutual Fund", "ETF", "Index", "Index Fund"].includes(category);
  if (filter === "Index") return ["Index", "Index Fund"].includes(category);
  return category === filter;
};

export default function Watchlist({ onNavigate }) {
  const { watchlist, toggleWatchlist, searchAssets, isInWatchlist } = useApp();
  const [search, setSearch] = useState("");
  const [debounced, setDebounced] = useState("");
  const [results, setResults] = useState([]);
  const [loading, setLoading] = useState(false);
  const [filter, setFilter] = useState("ALL");
  const [sort, setSort] = useState("name");
  const [details, setDetails] = useState(null);

  useEffect(() => {
    const t = setTimeout(() => setDebounced(search.trim()), 300);
    return () => clearTimeout(t);
  }, [search]);

  useEffect(() => {
    let alive = true;
    setLoading(true);
    searchAssets({ search: debounced, pageSize: 10, sort: "name" })
      .then((d) => { if (alive) { setResults(d.stocks || []); setLoading(false); } })
      .catch(() => { if (alive) setLoading(false); });
    return () => { alive = false; };
  }, [debounced, searchAssets]);

  const rows = useMemo(() => {
    const mapped = watchlist.map((w) => assetView(w.raw || { ...w, id: w.stock_id }));
    const needle = debounced.toLowerCase();
    return mapped
      .filter((a) => matchesType(a.category, filter))
      .filter((a) => !needle || [a.name, a.symbol, a.amfiCode, a.amc, a.category]
        .some((v) => String(v || "").toLowerCase().includes(needle)))
      .sort((x, y) => {
        if (sort === "type") return x.category.localeCompare(y.category) || x.name.localeCompare(y.name);
        return x.name.localeCompare(y.name);
      });
  }, [watchlist, filter, sort, debounced]);

  const buy = (asset) => onNavigate && onNavigate("buysell", asset);

  return (
    <div className="main-area">
      <div className="topbar">
        <div>
          <div className="topbar-title">Watchlist</div>
          <div className="topbar-subtitle">Assets of interest you want to track — not necessarily purchased</div>
        </div>
        <div className="topbar-actions">
          <button className="btn btn-ghost btn-sm" onClick={() => onNavigate && onNavigate("markets")}>Explore Markets →</button>
        </div>
      </div>
      <div className="page-content">
        <div className="info-strip" style={{ marginBottom: 16 }}>
          <div><span>What this means</span><strong>Watching an asset does not create a holding, investment or transaction.</strong></div>
          <div><span>Prices</span><strong>“Not Updated” means no manual price exists; AMFI NAV is a dated reference snapshot.</strong></div>
        </div>

        <div className="card" style={{ marginBottom: 18 }}>
          <div className="card-header">
            <div>
              <div className="card-title">Add assets to track</div>
              <div className="card-subtitle">Search by company name, symbol, scheme name, AMC or AMFI code</div>
            </div>
          </div>
          <div className="card-body" style={{ paddingTop: 12 }}>
            <div className="search-bar" style={{ marginBottom: 10 }}>
              <span>🔍</span>
              <input placeholder="Find an asset to watch" value={search} onChange={(e) => setSearch(e.target.value)} />
            </div>
            <div className="table-wrapper" style={{ maxHeight: 240, overflowY: "auto" }}>
              <table>
                <thead><tr><th>Asset</th><th>Type</th><th style={{ textAlign: "right" }}>Price / NAV</th><th style={{ textAlign: "center" }}>Action</th></tr></thead>
                <tbody>
                  {results.map((raw) => {
                    const a = assetView(raw);
                    const watching = isInWatchlist(a.id);
                    return (
                      <tr key={a.id}>
                        <td>
                          <div className="td-name" style={{ color: "#0f172a", fontWeight: 700 }}>{a.name}</div>
                          <div className="asset-subline">{a.amfiCode ? `AMFI ${a.amfiCode}` : a.symbol || "—"} · {a.amc || a.exchange || "—"}</div>
                        </td>
                        <td><span className="sector-pill">{a.category}</span></td>
                        <td style={{ textAlign: "right" }}>
                          <div>{a.price == null ? "Not Updated" : fmtMoney(a.price, 4)}</div>
                          <div className="asset-subline">{a.nav == null ? "No ref. NAV" : `NAV ${fmtMoney(a.nav, 2)} · ${fmtDate(a.navDate)}`}</div>
                        </td>
                        <td style={{ textAlign: "center" }}>
                          <button className={`btn ${watching ? "btn-outline" : "btn-primary"} btn-sm`} onClick={() => toggleWatchlist(a.raw)}>
                            {watching ? "★ Remove" : "☆ Add"}
                          </button>
                        </td>
                      </tr>
                    );
                  })}
                  {!loading && results.length === 0 && <tr><td colSpan={4}><div className="empty-state"><p>No assets found for that search.</p></div></td></tr>}
                </tbody>
              </table>
            </div>
          </div>
        </div>

        {watchlist.length === 0 ? (
          <div className="card empty-state">
            <div className="empty-state-icon">⭐</div>
            <p>Your watchlist is empty. Add stocks or mutual funds you want to track.</p>
            <button className="btn btn-primary btn-sm" onClick={() => onNavigate && onNavigate("markets")}>Browse Markets</button>
          </div>
        ) : (
          <div className="card">
            <div className="card-header">
              <div>
                <div className="card-title">Tracked assets</div>
                <div className="card-subtitle">{rows.length} of {watchlist.length} watched assets shown</div>
              </div>
              <div className="search-filter-row">
                <select className="form-control" style={{ width: 150 }} value={filter} onChange={(e) => setFilter(e.target.value)}>
                  {TYPE_OPTIONS.map(([id, label]) => <option key={id} value={id}>{label}</option>)}
                </select>
                <select className="form-control" style={{ width: 160 }} value={sort} onChange={(e) => setSort(e.target.value)}>
                  <option value="name">Sort: Name (A–Z)</option>
                  <option value="type">Sort: Type</option>
                </select>
              </div>
            </div>
            <div className="table-wrapper">
              <table>
                <thead>
                  <tr>
                    <th>Asset</th><th>Type</th><th>Exchange / AMC</th>
                    <th style={{ textAlign: "right" }}>Manual price</th>
                    <th style={{ textAlign: "right" }}>Reference NAV</th>
                    <th style={{ textAlign: "center" }}>Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((a) => (
                    <tr key={a.id}>
                      <td>
                        <div className="td-name" style={{ color: "#0f172a", fontWeight: 700 }}>{a.name}</div>
                        <div className="asset-subline">{a.amfiCode ? `AMFI ${a.amfiCode}` : a.symbol || "—"}</div>
                      </td>
                      <td><span className="sector-pill">{a.category}</span></td>
                      <td style={{ fontSize: "0.8rem", color: "#64748b" }}>{a.amc || a.exchange || "—"}</td>
                      <td style={{ textAlign: "right" }}>
                        <div style={{ fontWeight: 700 }}>{a.price == null ? "Not Updated" : fmtMoney(a.price, 4)}</div>
                        <div className="asset-subline">{a.price == null ? "—" : fmtDate(a.priceDate)}</div>
                      </td>
                      <td style={{ textAlign: "right" }}>
                        <div>{a.nav == null ? "—" : fmtMoney(a.nav, 4)}</div>
                        <div className="asset-subline">{a.nav == null ? "No published snapshot" : fmtDate(a.navDate)}</div>
                      </td>
                      <td>
                        <div className="row-actions" style={{ justifyContent: "center" }}>
                          <button className="btn btn-ghost btn-sm" onClick={() => setDetails(a.raw)}>View Details</button>
                          <button className="btn btn-primary btn-sm" disabled={!a.isInvestable} onClick={() => buy(a.raw)}>Buy</button>
                          <button className="btn btn-danger btn-sm" onClick={() => toggleWatchlist(a.raw)}>Remove</button>
                        </div>
                      </td>
                    </tr>
                  ))}
                  {rows.length === 0 && (
                    <tr><td colSpan={6}><div className="empty-state"><p>No watched assets match this filter.</p></div></td></tr>
                  )}
                </tbody>
              </table>
            </div>
            <div style={{ padding: "10px 16px", borderTop: "1px solid #f1f5f9", fontSize: "0.74rem", color: "#94a3b8" }}>
              Watchlist changes never create trades or alter invested capital. Price source: {sourceLabel(rows[0]?.priceSource || "NOT_UPDATED")}.
            </div>
          </div>
        )}
      </div>
      {details && (
        <AssetDetailsModal
          asset={details}
          onClose={() => setDetails(null)}
          onWatchlist={toggleWatchlist}
          inWatchlist={isInWatchlist(assetView(details).id)}
          onBuy={buy}
        />
      )}
    </div>
  );
}
