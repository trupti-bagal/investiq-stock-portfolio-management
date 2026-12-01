import { useEffect, useState } from "react";
import { Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { get } from "../api";
import { assetView, fmtDate, fmtMoney, navLine, priceLine, sourceLabel } from "../utils/assets";

export default function AssetDetailsModal({ asset, onClose, onWatchlist, inWatchlist, onBuy }) {
  const a = assetView(asset);
  const [history, setHistory] = useState([]);
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    if (!a.id) return undefined;
    let alive = true;
    setError("");
    get(`/stocks/${a.id}/history`)
      .then((d) => { if (alive) setHistory((d.history || []).filter((h) => Number.isFinite(Number(h.price)))); })
      .catch((e) => { if (alive) setError(e.message || "Price history could not be loaded."); });
    return () => { alive = false; };
  }, [a.id, attempt]);

  const facts = [
    ["Asset type", a.category],
    ["Symbol / AMFI code", a.amfiCode ? `AMFI ${a.amfiCode}` : (a.symbol || "—")],
    [a.category === "Mutual Fund" ? "AMC" : "Exchange", a.amc || a.exchange || "—"],
    ["Category / sector", a.schemeSubcategory || a.schemeCategory || a.sector || "—"],
    ["Plan / option", [a.schemePlan, a.schemeOption].filter(Boolean).join(" · ") || "—"],
    ["Latest manual price", priceLine(a)],
    ["AMFI reference NAV", navLine(a)],
    ["NAV source / date", a.nav == null ? "—" : `${a.navSource || "AMFI"} · ${fmtDate(a.navDate)}`],
    ["Tradable", a.isInvestable ? "Yes — manual portfolio tracking" : "No — reference instrument only"],
  ];

  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()} style={{ maxWidth: 720 }}>
        <div className="modal-header">
          <div>
            <div className="modal-title">{a.name}</div>
            <div className="card-subtitle">{a.category} · {a.amfiCode ? `AMFI ${a.amfiCode}` : a.symbol || "—"}</div>
          </div>
          <button className="modal-close" onClick={onClose}>✕</button>
        </div>
        <div className="modal-body">
          {a.price == null && (
            <div className="valuation-banner" style={{ marginBottom: 14 }}>
              <div>
                <strong>Manual price update required.</strong>
                <div className="form-hint">Record your own price before this asset can affect current valuation. AMFI NAV is published reference data, not your transaction price.</div>
              </div>
            </div>
          )}
          <div className="delete-detail-card">
            {facts.map(([label, value]) => (
              <div key={label}>
                <span>{label}</span>
                <strong>{value}</strong>
              </div>
            ))}
          </div>

          <div className="section-title" style={{ marginTop: 18 }}>Recorded price history</div>
          {error ? (
            <div className="error-state">
              <span>{error}</span>
              <button className="btn btn-ghost btn-sm" onClick={() => setAttempt((n) => n + 1)}>Retry</button>
            </div>
          ) : history.length > 1 ? (
            <ResponsiveContainer width="100%" height={200}>
              <AreaChart data={history}>
                <CartesianGrid strokeDasharray="3 3" stroke="#f1f5f9" />
                <XAxis dataKey="date" tick={{ fontSize: 10, fill: "#94a3b8" }} tickFormatter={(v) => String(v).slice(5)} />
                <YAxis tick={{ fontSize: 10, fill: "#94a3b8" }} width={64} tickFormatter={(v) => fmtMoney(v, 0)} />
                <Tooltip formatter={(v) => fmtMoney(v, 4)} />
                <Area type="monotone" dataKey="price" stroke="#2563eb" fill="#dbeafe" dot={false} />
              </AreaChart>
            </ResponsiveContainer>
          ) : (
            <div className="form-hint">No manual price snapshots recorded yet. A chart is shown only from real recorded prices.</div>
          )}
          <div className="form-hint" style={{ marginTop: 10 }}>
            Price source: {sourceLabel(a.priceSource)}. {a.nav == null ? "No published NAV is available for this instrument." : `Published NAV is a dated snapshot from ${a.navSource || "AMFI"}.`}
          </div>
        </div>
        <div className="modal-footer">
          <button className="btn btn-ghost" onClick={onClose}>Close</button>
          {onWatchlist && (
            <button className="btn btn-outline" onClick={() => onWatchlist(a.raw)}>
              {inWatchlist ? "★ Remove from watchlist" : "☆ Add to watchlist"}
            </button>
          )}
          {onBuy && (a.isInvestable
            ? <button className="btn btn-primary" onClick={() => { onClose(); onBuy(a.raw); }}>Buy / Sell</button>
            : <button className="btn btn-primary" disabled title="Reference instruments cannot be purchased">Not purchasable</button>)}
        </div>
      </div>
    </div>
  );
}
