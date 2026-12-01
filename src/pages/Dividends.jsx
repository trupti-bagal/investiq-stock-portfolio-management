import { useEffect, useState } from "react";
import { useApp } from "../context/AppContext";
import ConfirmDialog from "../components/ConfirmDialog";

const TYPES = ["DIVIDEND", "IDCW", "INTERIM", "FINAL", "BONUS", "OTHER"];
const fmt = (n) => (n == null || n === "" || isNaN(n) ? "₹0" : "₹" + Number(n).toLocaleString("en-IN", { maximumFractionDigits: 2 }));
const EMPTY = {
  stock_id: "", selectedLabel: "", dividend_type: "DIVIDEND",
  perShare: "", quantity: "", date: "", notes: "",
};

function DividendModal({ mode, initial, onSubmit, onClose }) {
  const { searchAssets } = useApp();
  const [form, setForm] = useState(initial || EMPTY);
  const [query, setQuery] = useState("");
  const [results, setResults] = useState([]);
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });

  useEffect(() => {
    if (form.stock_id) { setResults([]); return; }
    let alive = true;
    const timer = setTimeout(() => {
      searchAssets({ search: query.trim(), pageSize: 10, sort: "name" })
        .then((data) => { if (alive) setResults(data.stocks || []); })
        .catch(() => { if (alive) setResults([]); });
    }, 300);
    return () => { alive = false; clearTimeout(timer); };
  }, [form.stock_id, query, searchAssets]);

  const submit = async (e) => {
    e.preventDefault();
    setError("");
    if (!form.stock_id) return setError("Select an asset from the search results.");
    const perShare = Number(form.perShare);
    const quantity = Number(form.quantity);
    if (!(perShare >= 0)) return setError("Enter a valid amount per unit (0 or more).");
    if (!(quantity > 0)) return setError("Enter a valid eligible quantity (greater than 0).");
    if (!form.date) return setError("Payment date is required.");
    setSaving(true);
    const res = await onSubmit({
      stock_id: Number(form.stock_id),
      dividend_type: form.dividend_type,
      dividend_per_share: perShare,
      eligible_shares: quantity,
      payment_date: form.date,
      notes: form.notes || null,
    });
    setSaving(false);
    if (res && res.success) onClose();
    else if (res && res.message) setError(res.message);
  };

  const total = (Number(form.perShare) || 0) * (Number(form.quantity) || 0);

  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()} style={{ maxWidth: 520 }}>
        <div className="modal-header">
          <div>
            <div className="modal-title">{mode === "edit" ? "Edit Dividend" : "Record Dividend"}</div>
            <div className="form-hint">Income is tracked separately from invested capital.</div>
          </div>
          <button className="modal-close" onClick={onClose}>✕</button>
        </div>
        <form onSubmit={submit}>
          <div className="modal-body">
            <div className="demo-banner">Manual record only — no payment is collected or verified by this app.</div>
            {error && <div className="notification error" style={{ position: "static", marginBottom: 12 }}>{error}</div>}

            <div className="form-group">
              <label className="form-label">Asset *</label>
              {form.stock_id ? (
                <div className="info-strip">
                  <div><span>Selected</span><strong>{form.selectedLabel}</strong></div>
                  <button type="button" className="btn btn-ghost btn-sm" onClick={() => setForm({ ...form, stock_id: "", selectedLabel: "" })}>Change</button>
                </div>
              ) : (
                <>
                  <input className="form-control" placeholder="Search by company, symbol or AMFI code" value={query} onChange={(e) => setQuery(e.target.value)} />
                  <div className="search-results">
                    {results.slice(0, 8).map((s) => (
                      <button type="button" key={s.id} onClick={() => setForm({ ...form, stock_id: s.id, selectedLabel: `${s.symbol} — ${s.name}` })}>
                        <span>{s.symbol} — {s.name}</span>
                        <small>{s.category || "Asset"}{s.amfiCode ? ` · AMFI ${s.amfiCode}` : ""}</small>
                      </button>
                    ))}
                  </div>
                </>
              )}
            </div>

            <div className="form-row">
              <div className="form-group">
                <label className="form-label">Dividend type</label>
                <select className="form-control" value={form.dividend_type} onChange={set("dividend_type")}>
                  {TYPES.map((t) => <option key={t} value={t}>{t}</option>)}
                </select>
              </div>
              <div className="form-group">
                <label className="form-label">Payment date *</label>
                <input className="form-control" type="date" value={form.date} onChange={set("date")} required />
              </div>
            </div>

            <div className="form-row">
              <div className="form-group">
                <label className="form-label">Amount / unit (₹) *</label>
                <input className="form-control" type="number" min="0" step="0.0001" value={form.perShare} onChange={set("perShare")} placeholder="e.g. 12.50" required />
              </div>
              <div className="form-group">
                <label className="form-label">Eligible quantity *</label>
                <input className="form-control" type="number" min="0.0001" step="0.0001" value={form.quantity} onChange={set("quantity")} placeholder="e.g. 10" required />
              </div>
            </div>

            <div className="form-group">
              <label className="form-label">Notes</label>
              <input className="form-control" value={form.notes} onChange={set("notes")} placeholder="Optional reference or remarks" maxLength={500} />
            </div>

            <div style={{ background: "#f0fdf4", border: "1px solid #bbf7d0", borderRadius: 8, padding: "10px 14px", fontSize: "0.85rem", display: "flex", justifyContent: "space-between" }}>
              <span style={{ color: "#64748b" }}>Total dividend income</span>
              <strong style={{ color: "#16a34a" }}>+{fmt(total)}</strong>
            </div>
          </div>
          <div className="modal-footer">
            <button type="button" className="btn btn-ghost" onClick={onClose}>Cancel</button>
            <button type="submit" className="btn btn-primary" disabled={saving}>
              {saving ? "Saving…" : mode === "edit" ? "Save Changes" : "Record Dividend"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}

export default function Dividends() {
  const { dividends, addDividend, updateDividend, deleteDividend } = useApp();
  const [modal, setModal] = useState(null);
  const [deleteTarget, setDeleteTarget] = useState(null);
  const [filters, setFilters] = useState({ search: "", type: "", dateFrom: "", dateTo: "" });

  const filtered = dividends.filter((d) => {
    const text = `${d.symbol || ""} ${d.name || ""}`.toLowerCase();
    return (!filters.search || text.includes(filters.search.toLowerCase()))
      && (!filters.type || d.dividendType === filters.type)
      && (!filters.dateFrom || String(d.date) >= filters.dateFrom)
      && (!filters.dateTo || String(d.date) <= filters.dateTo);
  });
  const total = filtered.reduce((a, d) => a + (d.amount || 0), 0);
  const sorted = [...filtered].sort((a, b) => String(b.date).localeCompare(String(a.date)));
  const lastDate = sorted.length ? sorted[0].date : "—";
  const setFilter = (k) => (e) => setFilters({ ...filters, [k]: e.target.value });

  const handleSave = async (payload) => {
    if (!modal) return { success: false };
    return modal.mode === "edit"
      ? await updateDividend(modal.initial.id, payload)
      : await addDividend(payload);
  };

  const handleDelete = (d) => setDeleteTarget(d);

  const confirmDelete = async () => {
    if (!deleteTarget) return;
    await deleteDividend(deleteTarget.id);
    setDeleteTarget(null);
  };

  return (
    <div className="main-area" style={{ overflow: "hidden", display: "flex", flexDirection: "column" }}>
      <div className="topbar">
        <div>
          <div className="topbar-title">Dividends</div>
          <div className="topbar-subtitle">Income received from your holdings — tracked separately from capital</div>
        </div>
        <div className="topbar-actions">
          <button className="btn btn-primary btn-sm" onClick={() => setModal({ mode: "add", initial: EMPTY })}>
            + Record Dividend
          </button>
        </div>
      </div>

      <div className="page-content">
        <div className="demo-banner">
          ⚠️ Dividend records are entered manually and are <strong>not</strong> added to invested capital or unrealised valuation.
        </div>

        <div className="stat-grid" style={{ gridTemplateColumns: "repeat(3, 1fr)", marginBottom: 20 }}>
          <div className="stat-card">
            <div className="stat-icon" style={{ background: "#f0fdf4" }}>💰</div>
            <div className="stat-label">Filtered Dividend Income</div>
            <div className="stat-value text-success" style={{ fontSize: "1.3rem" }}>+{fmt(total)}</div>
          </div>
          <div className="stat-card">
            <div className="stat-icon" style={{ background: "#eff6ff" }}>📊</div>
            <div className="stat-label">Matching Payments</div>
            <div className="stat-value">{sorted.length}</div>
          </div>
          <div className="stat-card">
            <div className="stat-icon" style={{ background: "#fffbeb" }}>📅</div>
            <div className="stat-label">Latest Payment Date</div>
            <div className="stat-value" style={{ fontSize: "1rem" }}>{lastDate}</div>
          </div>
        </div>

        <div className="card">
          <div className="card-header"><div className="card-title">Dividend History</div></div>
          <div style={{ padding: "14px 16px" }}>
            <div className="filter-bar">
              <input className="form-control" placeholder="Search asset" value={filters.search} onChange={setFilter("search")} />
              <select className="form-control" value={filters.type} onChange={setFilter("type")}>
                <option value="">All types</option>
                {TYPES.map((t) => <option key={t} value={t}>{t}</option>)}
              </select>
              <input className="form-control" type="date" aria-label="From date" value={filters.dateFrom} onChange={setFilter("dateFrom")} />
              <input className="form-control" type="date" aria-label="To date" value={filters.dateTo} onChange={setFilter("dateTo")} />
            </div>
          </div>
          <div className="table-wrapper">
            {sorted.length === 0 ? (
              <div className="empty-state">
                <div className="empty-state-icon">💸</div>
                <p>{dividends.length ? "No dividends match these filters." : "No dividends recorded yet."}</p>
                <button className="btn btn-primary btn-sm" onClick={() => setModal({ mode: "add", initial: EMPTY })}>
                  Record your first dividend
                </button>
              </div>
            ) : (
              <table>
                <thead>
                  <tr>
                    <th>#</th>
                    <th>Asset</th>
                    <th>Type</th>
                    <th style={{ textAlign: "right" }}>Amount/Unit</th>
                    <th style={{ textAlign: "right" }}>Quantity</th>
                    <th style={{ textAlign: "right" }}>Total Received</th>
                    <th style={{ textAlign: "right" }}>Payment Date</th>
                    <th>Notes</th>
                    <th style={{ textAlign: "center" }}>Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {sorted.map((d, i) => (
                    <tr key={d.id}>
                      <td style={{ color: "#94a3b8", fontSize: "0.8rem" }}>{i + 1}</td>
                      <td>
                        <div style={{ fontWeight: 700 }}>{d.symbol}</div>
                        <div style={{ fontSize: "0.78rem", color: "#64748b" }}>{d.name}</div>
                      </td>
                      <td><span className="sector-pill">{d.dividendType}</span></td>
                      <td style={{ textAlign: "right" }}>{fmt(d.perShare)}</td>
                      <td style={{ textAlign: "right" }}>{d.quantity}</td>
                      <td style={{ textAlign: "right", fontWeight: 700, color: "#16a34a" }}>+{fmt(d.amount)}</td>
                      <td style={{ textAlign: "right", color: "#64748b", fontSize: "0.82rem" }}>{d.date}</td>
                      <td style={{ fontSize: "0.78rem", color: "#64748b", maxWidth: 180 }}>{d.notes || "—"}</td>
                      <td style={{ textAlign: "center" }}>
                        <div style={{ display: "flex", gap: 6, justifyContent: "center" }}>
                          <button className="btn btn-ghost btn-sm" onClick={() => setModal({
                            mode: "edit",
                            initial: {
                              id: d.id, stock_id: d.stock_id,
                              selectedLabel: `${d.symbol} — ${d.name}`,
                              dividend_type: d.dividendType,
                              perShare: d.perShare, quantity: d.quantity,
                              date: d.date, notes: d.notes || "",
                            },
                          })}>Edit</button>
                          <button className="btn btn-ghost btn-sm" style={{ color: "#dc2626" }} onClick={() => handleDelete(d)}>Delete</button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
        </div>

        <div className="card" style={{ marginTop: 16, padding: "14px 20px" }}>
          <div style={{ fontSize: "0.82rem", color: "#64748b" }}>
            <strong>Note:</strong> Dividend income is recorded separately and never counts as invested capital
            or current valuation of your holdings.
          </div>
        </div>
      </div>

      {modal && (
        <DividendModal mode={modal.mode} initial={modal.initial} onSubmit={handleSave} onClose={() => setModal(null)} />
      )}
      <ConfirmDialog
        open={!!deleteTarget}
        title="Delete dividend record?"
        description={deleteTarget ? `${deleteTarget.dividendType} for ${deleteTarget.symbol} on ${deleteTarget.date}. This record will be removed.` : ""}
        confirmLabel="Delete record"
        danger
        onCancel={() => setDeleteTarget(null)}
        onConfirm={confirmDelete}
      />
    </div>
  );
}
