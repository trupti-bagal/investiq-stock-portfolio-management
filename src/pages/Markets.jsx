import { useEffect, useMemo, useState } from "react";
import { useApp } from "../context/AppContext";
import AssetDetailsModal from "../components/AssetDetailsModal";
import { assetView, fmtDate, fmtMoney } from "../utils/assets";

const TABS = [
  { id: "ALL", label: "All Assets" },
  { id: "Equity", label: "Stocks" },
  { id: "Mutual Fund", label: "Mutual Funds" },
  { id: "ETF", label: "ETFs" },
  { id: "Index", label: "Indices" },
  { id: "Other", label: "Other" },
];

const SORTS = [
  ["name", "Alphabetical (A–Z)"],
  ["symbol", "Symbol / code"],
  ["price", "Published NAV"],
  ["fundHouse", "Fund house (A–Z)"],
  ["updated", "Recently updated"],
];

function uniqueAssets(rows = []) {
  return [...new Map(rows.map((row) => [row.id ?? row.stock_id, row])).values()];
}

function PopularFunds({ onDetails, onWatchlist, isInWatchlist, onBuy, onFilter }) {
  const { fetchPopularFunds } = useApp();
  const [groups, setGroups] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let alive = true;
    setLoading(true);
    setError("");
    fetchPopularFunds()
      .then((d) => { if (alive) { setGroups(d.groups || []); setLoading(false); } })
      .catch((e) => { if (alive) { setError(e.message || "Popular funds could not be loaded."); setLoading(false); } });
    return () => { alive = false; };
  }, [fetchPopularFunds, attempt]);

  return (
    <div className="card" style={{ marginBottom: 18 }}>
      <div className="card-header">
        <div>
          <div className="card-title">Mutual funds by fund house</div>
          <div className="card-subtitle">Verified AMFI schemes grouped by fund house · alphabetical, not a ranking or recommendation</div>
        </div>
        <div className="topbar-actions">
          <button className="btn btn-ghost btn-sm" onClick={() => onFilter("Mutual Fund")}>Browse all funds →</button>
          <button className="btn btn-ghost btn-sm" onClick={() => setAttempt((n) => n + 1)}>Refresh</button>
        </div>
      </div>
      <div className="card-body">
        {error ? (
          <div className="error-state">
            <span>{error}</span>
            <button className="btn btn-primary btn-sm" onClick={() => setAttempt((n) => n + 1)}>Retry</button>
          </div>
        ) : loading ? (
          <div className="loading-state">Loading verified schemes…</div>
        ) : (
          <div className="fund-groups">
            {groups.filter((g) => (g.items || []).length).map((group) => (
              <div key={group.fundHouse} className="fund-group">
                <div className="fund-group-title">{group.fundHouse}{group.totalSchemes ? ` · ${group.totalSchemes} schemes` : ""}</div>
                {uniqueAssets(group.items).slice(0, 5).map((raw) => {
                  const a = assetView(raw);
                  return (
                    <div key={a.id} className="fund-item">
                      <div style={{ minWidth: 0 }}>
                        <div className="td-name" style={{ color: "#0f172a", fontWeight: 700 }}>{raw.schemeName || raw.displayName || a.name}</div>
                        <div className="asset-subline">
                          {a.amfiCode ? `AMFI ${a.amfiCode}` : a.symbol || "—"} · {raw.schemePlan || "Plan not published"} · {raw.schemeOption || "Option not published"}
                        </div>
                        <div className="asset-subline">{raw.fundHouse || a.amc || "Fund house not published"} · {a.schemeSubcategory || a.schemeCategory || "Category not published"}</div>
                        <div className="asset-subline">Ref. NAV {fmtMoney(a.nav, 4)} · {fmtDate(a.navDate)}</div>
                      </div>
                      <div className="row-actions" style={{ justifyContent: "flex-end" }}>
                        <button className="btn btn-ghost btn-sm" onClick={() => onDetails(a.raw)}>Details</button>
                        <button className="btn btn-ghost btn-sm" title="Watchlist" onClick={() => onWatchlist(a.raw)}>{isInWatchlist(a.id) ? "★" : "☆"}</button>
                        {a.isInvestable && <button className="btn btn-primary btn-sm" onClick={() => onBuy(a.raw)}>Buy</button>}
                      </div>
                    </div>
                  );
                })}
              </div>
            ))}
            {!groups.some((g) => (g.items || []).length) && <div className="empty-state"><p>No verified schemes are available right now.</p></div>}
          </div>
        )}
        <div className="form-hint">AMFI NAVAll.txt is the source. NAV is a dated reference snapshot, not a live price or a recommendation.</div>
      </div>
    </div>
  );
}

export default function Markets({ onNavigate }) {
  const { searchAssets, isInWatchlist, toggleWatchlist } = useApp();
  const [tab, setTab] = useState("ALL");
  const [search, setSearch] = useState("");
  const [debounced, setDebounced] = useState("");
  const [advancedOpen, setAdvancedOpen] = useState(false);
  const [exchange, setExchange] = useState("ALL");
  const [sector, setSector] = useState("ALL");
  const [industry, setIndustry] = useState("ALL");
  const [amc, setAmc] = useState("ALL");
  const [schemeCategory, setSchemeCategory] = useState("ALL");
  const [plan, setPlan] = useState("ALL");
  const [option, setOption] = useState("ALL");
  const [navStatus, setNavStatus] = useState("ALL");
  const [sort, setSort] = useState("name");
  const [page, setPage] = useState(1);
  const [data, setData] = useState({ stocks: [], total: 0, hasMore: false, facets: {}, page: 1 });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);
  const [details, setDetails] = useState(null);

  useEffect(() => {
    const t = setTimeout(() => setDebounced(search.trim()), 300);
    return () => clearTimeout(t);
  }, [search]);

  useEffect(() => { setPage(1); }, [tab, debounced, exchange, sector, industry, amc, schemeCategory, plan, option, navStatus, sort]);

  useEffect(() => {
    let alive = true;
    setLoading(true);
    setError("");
    searchAssets({
      search: debounced, category: tab, exchange, sector, industry, amc,
      schemeCategory, plan, option, navStatus, sort, page, pageSize: 20,
    })
      .then((d) => { if (alive) { setData(d); setLoading(false); } })
      .catch((e) => { if (alive) { setError(e.message || "Search failed."); setLoading(false); } });
    return () => { alive = false; };
  }, [tab, debounced, exchange, sector, industry, amc, schemeCategory, plan, option, navStatus, sort, page, searchAssets, attempt]);

  const facets = data.facets || {};
  const rows = useMemo(() => uniqueAssets(data.stocks || []), [data.stocks]);
  const isFund = tab === "Mutual Fund" || tab === "ALL";

  const clearAdvanced = () => {
    setExchange("ALL"); setSector("ALL"); setIndustry("ALL"); setAmc("ALL");
    setSchemeCategory("ALL"); setPlan("ALL"); setOption("ALL"); setNavStatus("ALL");
  };

  const buy = (asset) => onNavigate && onNavigate("buysell", asset);

  return (
    <div className="main-area">
      <div className="topbar">
        <div>
          <div className="topbar-title">Markets</div>
          <div className="topbar-subtitle">Discover verified assets by name, symbol, AMFI code, AMC or category</div>
        </div>
      </div>
      <div className="page-content">
        <div className="info-strip warning" style={{ marginBottom: 16 }}>
          <div><span>Manual prices</span><strong>“Not Updated” means you have not recorded a price — nothing here is a live quote.</strong></div>
          <div><span>Reference NAV</span><strong>AMFI NAV is dated published data, not your portfolio valuation.</strong></div>
        </div>

        <PopularFunds
          onDetails={setDetails}
          onWatchlist={toggleWatchlist}
          isInWatchlist={isInWatchlist}
          onBuy={buy}
          onFilter={(category) => { setTab(category); setSearch(""); }}
        />

        <div className="card" style={{ marginBottom: 16 }}>
          <div className="card-body" style={{ paddingTop: 14 }}>
            <div className="chips" style={{ marginBottom: 12 }}>
              {TABS.map((t) => (
                <span key={t.id} className={`chip ${tab === t.id ? "active" : ""}`} onClick={() => setTab(t.id)}>{t.label}</span>
              ))}
            </div>
            <div className="search-filter-row">
              <div className="search-bar" style={{ flex: 1, minWidth: 240 }}>
                <span>🔍</span>
                <input
                  placeholder="Search company, symbol, scheme name, AMC or AMFI code"
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                />
              </div>
              <select className="form-control" style={{ width: 180 }} value={sort} onChange={(e) => setSort(e.target.value)}>
                {SORTS.map(([id, label]) => <option key={id} value={id}>{label}</option>)}
              </select>
              <button className={`btn ${advancedOpen ? "btn-primary" : "btn-outline"}`} onClick={() => setAdvancedOpen((v) => !v)}>
                {advancedOpen ? "Hide advanced filters" : "Advanced filters"}
              </button>
            </div>
            {advancedOpen && (
              <div className="advanced-panel">
                <div className="form-row">
                  <div className="form-group">
                    <label className="form-label">Exchange</label>
                    <select className="form-control" value={exchange} onChange={(e) => setExchange(e.target.value)}>
                      <option value="ALL">All exchanges</option>
                      {(facets.exchanges || []).map((x) => <option key={x.value} value={x.value}>{x.value}</option>)}
                    </select>
                  </div>
                  {tab === "Equity" && (
                    <>
                      <div className="form-group">
                        <label className="form-label">Sector</label>
                        <select className="form-control" value={sector} onChange={(e) => setSector(e.target.value)}>
                          <option value="ALL">All sectors</option>
                          {(facets.sectors || []).map((x) => <option key={x.value} value={x.value}>{x.value}</option>)}
                        </select>
                      </div>
                      <div className="form-group">
                        <label className="form-label">Industry</label>
                        <select className="form-control" value={industry} onChange={(e) => setIndustry(e.target.value)}>
                          <option value="ALL">All industries</option>
                          {(facets.industries || []).map((x) => <option key={x.value} value={x.value}>{x.value}</option>)}
                        </select>
                      </div>
                    </>
                  )}
                  {isFund && (
                    <>
                      <div className="form-group">
                        <label className="form-label">AMC</label>
                        <select className="form-control" value={amc} onChange={(e) => setAmc(e.target.value)}>
                          <option value="ALL">All AMCs</option>
                          {(facets.amcs || []).map((x) => <option key={x.value} value={x.value}>{x.value}</option>)}
                        </select>
                      </div>
                      <div className="form-group">
                        <label className="form-label">Scheme category</label>
                        <select className="form-control" value={schemeCategory} onChange={(e) => setSchemeCategory(e.target.value)}>
                          <option value="ALL">All scheme categories</option>
                          {(facets.schemeCategories || []).map((x) => <option key={x.value} value={x.value}>{x.value}</option>)}
                        </select>
                      </div>
                      <div className="form-group">
                        <label className="form-label">Plan</label>
                        <select className="form-control" value={plan} onChange={(e) => setPlan(e.target.value)}>
                          <option value="ALL">Direct &amp; Regular</option>
                          {(facets.plans || []).map((x) => <option key={x.value} value={x.value}>{x.value}</option>)}
                        </select>
                      </div>
                      <div className="form-group">
                        <label className="form-label">Option</label>
                        <select className="form-control" value={option} onChange={(e) => setOption(e.target.value)}>
                          <option value="ALL">Growth &amp; IDCW</option>
                          {(facets.options || []).map((x) => <option key={x.value} value={x.value}>{x.value}</option>)}
                        </select>
                      </div>
                      <div className="form-group">
                        <label className="form-label">Published NAV</label>
                        <select className="form-control" value={navStatus} onChange={(e) => setNavStatus(e.target.value)}>
                          <option value="ALL">Any NAV status</option>
                          <option value="available">NAV available</option>
                          <option value="missing">NAV missing</option>
                        </select>
                      </div>
                    </>
                  )}
                </div>
                <div className="filter-actions">
                  <button className="btn btn-ghost btn-sm" onClick={clearAdvanced}>Clear filters</button>
                </div>
              </div>
            )}
          </div>
        </div>

        <div className="card">
          <div className="card-header">
            <div>
              <div className="card-title">Asset catalogue</div>
              <div className="card-subtitle">{loading ? "Searching…" : `${Number(data.total || 0).toLocaleString("en-IN")} instruments · page ${data.page || page}`}</div>
            </div>
          </div>
          {error ? (
            <div className="error-state"><span>{error}</span><button className="btn btn-primary btn-sm" onClick={() => setAttempt((n) => n + 1)}>Retry</button></div>
          ) : (
            <>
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
                    {rows.map((raw) => {
                      const a = assetView(raw);
                      return (
                        <tr key={a.id}>
                          <td>
                            <div className="td-name" style={{ color: "#0f172a", fontWeight: 700 }}>{a.name}</div>
                            <div className="asset-subline">{a.amfiCode ? `AMFI ${a.amfiCode}` : a.symbol || "—"}</div>
                          </td>
                          <td><span className="sector-pill">{a.category}</span></td>
                          <td style={{ fontSize: "0.8rem", color: "#64748b" }}>{a.amc || a.exchange || "—"}</td>
                          <td style={{ textAlign: "right" }}>
                            <div style={{ fontWeight: 700 }}>{a.price == null ? "Not Updated" : fmtMoney(a.price, 4)}</div>
                            <div className="asset-subline">{a.price == null ? "Record a price to value this asset" : fmtDate(a.priceDate)}</div>
                          </td>
                          <td style={{ textAlign: "right" }}>
                            <div>{a.nav == null ? "—" : fmtMoney(a.nav, 4)}</div>
                            <div className="asset-subline">{a.nav == null ? "No published snapshot" : fmtDate(a.navDate)}</div>
                          </td>
                          <td>
                            <div className="row-actions" style={{ justifyContent: "center" }}>
                              <button className="btn btn-ghost btn-sm" onClick={() => setDetails(a.raw)}>View Details</button>
                              <button className="btn btn-ghost btn-sm" title="Watchlist" onClick={() => toggleWatchlist(a.raw)}>{isInWatchlist(a.id) ? "★" : "☆"}</button>
                              <button className="btn btn-primary btn-sm" disabled={!a.isInvestable} title={a.isInvestable ? "Buy or sell" : "Reference instruments cannot be purchased"} onClick={() => buy(a.raw)}>Buy</button>
                            </div>
                          </td>
                        </tr>
                      );
                    })}
                    {!loading && rows.length === 0 && (
                      <tr><td colSpan={6}><div className="empty-state"><p>No assets match these filters. Try a name, symbol, AMFI code or AMC.</p></div></td></tr>
                    )}
                  </tbody>
                </table>
              </div>
              <div className="pagination-bar">
                <button className="btn btn-ghost btn-sm" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>← Previous</button>
                <span>Page {data.page || page}</span>
                <button className="btn btn-ghost btn-sm" disabled={!data.hasMore} onClick={() => setPage((p) => p + 1)}>Next →</button>
              </div>
            </>
          )}
        </div>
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
