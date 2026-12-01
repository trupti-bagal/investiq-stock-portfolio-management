import { Fragment, useCallback, useEffect, useRef, useState } from "react";
import { useApp } from "../context/AppContext";
import { useAuth } from "../context/AuthContext";
import ConfirmDialog from "../components/ConfirmDialog";
import { sipPlan } from "../utils/sipCalculation";

const fmt = (n) => (n == null ? "—" : "₹" + Number(n).toLocaleString("en-IN", { maximumFractionDigits: 2 }));
const unitsText = (n) => (n == null ? "—" : Number(n).toFixed(4));
const signedFmt = (n) => (n == null ? "—" : Number(n) === 0 ? fmt(0) : `${Number(n) < 0 ? "−" : "+"}${fmt(Math.abs(Number(n)))}`);
const pctText = (n) => (n == null ? "—" : `${Number(n) > 0 ? "+" : ""}${Number(n).toFixed(2)}%`);
const iso = (v) => (v ? String(v).slice(0, 10) : "—");
const monthLabel = (v) => {
  if (!v) return "—";
  const [year, month] = String(v).split("-");
  return new Date(Number(year), Number(month) - 1, 1).toLocaleString("en-IN", { month: "long", year: "numeric" });
};
const STATUS_LABEL = {
  PAID: "Paid", UNPAID: "Unpaid", UPCOMING: "Upcoming", PENDING: "Pending",
  FAILED: "Failed", SKIPPED: "Skipped",
};

// Keeps the existing look while making every dialog keyboard-accessible.
function useModalA11y(onClose, active = true) {
  const ref = useRef(null);
  const closeRef = useRef(onClose);
  closeRef.current = onClose;
  useEffect(() => {
    if (!active) return undefined;
    ref.current?.focus();
    const onKey = (e) => { if (e.key === "Escape") closeRef.current(); };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [active]);
  return ref;
}

function ModalShell({ titleId, title, subtitle, onClose, width = 560, active = true, children }) {
  const ref = useModalA11y(onClose, active);
  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal" ref={ref} tabIndex={-1} role="dialog" aria-modal="true" aria-labelledby={titleId}
        onClick={(e) => e.stopPropagation()} style={{ maxWidth: width }}>
        <div className="modal-header">
          <div>
            <div className="modal-title" id={titleId}>{title}</div>
            {subtitle && <div className="form-hint">{subtitle}</div>}
          </div>
          <button className="modal-close" onClick={onClose} aria-label="Close dialog">✕</button>
        </div>
        {children}
      </div>
    </div>
  );
}

function FundDetailsModal({ fund, onClose, onInvest, onSip }) {
  const { fetchStock } = useApp();
  const [details, setDetails] = useState(null);
  const [error, setError] = useState("");
  const dialogRef = useModalA11y(onClose);
  useEffect(() => {
    let alive = true;
    fetchStock(fund.id)
      .then((data) => { if (alive) setDetails(data); })
      .catch((e) => { if (alive) setError(e.message); });
    return () => { alive = false; };
  }, [fund.id, fetchStock]);

  const rows = [
    ["Fund house", details?.fundHouse || details?.amcName || "—"],
    ["AMFI scheme code", details?.amfiCode || fund.symbol || "—"],
    ["Category", details?.schemeCategory || fund.sector || "—"],
    ["Subcategory", details?.schemeSubcategory || "—"],
    ["Plan", details?.schemePlan || "Not published"],
    ["Option", details?.schemeOption || "Not published"],
    ["Latest AMFI NAV", details?.referenceNav == null ? "Not published" : fmt(details.referenceNav)],
    ["NAV date", iso(details?.referenceNavDate)],
    ["Benchmark", details?.benchmark || "Not available from AMFI"],
    ["Your manual price", details?.price == null ? "Not Updated" : fmt(details.price)],
  ];
  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal" ref={dialogRef} tabIndex={-1} role="dialog" aria-modal="true" aria-labelledby="fund-details-modal-title"
        onClick={(e) => e.stopPropagation()} style={{ maxWidth: 620 }}>
        <div className="modal-header">
          <div><div className="modal-title" id="fund-details-modal-title">Scheme details</div><div className="form-hint">{details?.schemeName || details?.displayName || fund.name}</div></div>
          <button className="modal-close" onClick={onClose} aria-label="Close dialog">✕</button>
        </div>
        <div className="modal-body">
          {error && <div className="notification error" style={{ position: "static", marginBottom: 12 }}>{error}</div>}
          <div className="info-strip warning">
            Mutual funds are pooled schemes with a published NAV. AMFI NAVs are reference data with their published date. They are never used as a historical NAV for a past SIP month.
          </div>
          <table className="detail-table"><tbody>
            {rows.map(([label, value]) => <tr key={label}><th>{label}</th><td>{value}</td></tr>)}
          </tbody></table>
        </div>
        <div className="modal-footer">
          <button className="btn btn-ghost" onClick={onClose}>Close</button>
          <button className="btn btn-outline" onClick={() => onSip(fund)}>Create SIP</button>
          <button className="btn btn-primary" onClick={() => onInvest(fund)}>Record one-time purchase</button>
        </div>
      </div>
    </div>
  );
}

function FundInvestModal({ fund, portfolioName, onClose }) {
  const { buyStock } = useApp();
  const dialogRef = useModalA11y(onClose);
  const [amount, setAmount] = useState("");
  const [nav, setNav] = useState(fund.referenceNav ?? "");
  const [date, setDate] = useState(new Date().toISOString().slice(0, 10));
  const [confirm, setConfirm] = useState(false);
  const [error, setError] = useState("");
  const units = Number(amount) > 0 && Number(nav) > 0 ? Number(amount) / Number(nav) : 0;
  const valid = Number(amount) > 0 && Number(nav) > 0 && !!date;

  const save = async () => {
    setError("");
    const res = await buyStock(fund.id, Number(units.toFixed(4)), Number(nav), date);
    if (res && res.success) onClose(); else setError(res?.message || "Could not record investment");
  };

  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal" ref={dialogRef} tabIndex={-1} role="dialog" aria-modal="true" aria-labelledby="fund-invest-modal-title"
        onClick={(e) => e.stopPropagation()} style={{ maxWidth: 480 }}>
        <div className="modal-header">
          <div><div className="modal-title" id="fund-invest-modal-title">Record one-time mutual fund purchase</div><div className="form-hint">{fund.schemeName || fund.displayName || fund.name}</div></div>
          <button className="modal-close" onClick={onClose} aria-label="Close dialog">✕</button>
        </div>
        <div className="modal-body">
          <div className="demo-banner">One-time manual portfolio entry only — this is not a SIP. SIPs fetch NAV automatically; this form asks for the NAV you confirmed for this single purchase. No payment is processed. Portfolio: <strong>{portfolioName || "current portfolio"}</strong>.</div>
          {fund.referenceNav != null && (
            <div className="form-hint" style={{ marginBottom: 10 }}>
              Latest published AMFI NAV {fmt(fund.referenceNav)} is dated {iso(fund.referenceNavDate)}. Confirm the NAV for your purchase date before recording.
            </div>
          )}
          {error && <div className="notification error" style={{ position: "static", marginBottom: 10 }}>{error}</div>}
          <div className="form-group">
            <label className="form-label">Investment amount (₹) *</label>
            <input className="form-control" type="number" min="1" step="0.01" value={amount} onChange={(e) => setAmount(e.target.value)} />
          </div>
          <div className="form-row">
            <div className="form-group">
              <label className="form-label">Confirmed purchase NAV (₹) * — manual entry only</label>
              <input className="form-control" type="number" min="0.0001" step="0.0001" value={nav} onChange={(e) => setNav(e.target.value)} />
            </div>
            <div className="form-group">
              <label className="form-label">Purchase date *</label>
              <input className="form-control" type="date" value={date} onChange={(e) => setDate(e.target.value)} />
            </div>
          </div>
          <div className="info-strip"><div><span>Units to be recorded</span><strong>{units.toFixed(4)}</strong></div><div><span>NAV source</span><strong>Manual portfolio entry</strong></div></div>
        </div>
        <div className="modal-footer">
          <button className="btn btn-ghost" onClick={onClose}>Cancel</button>
          {confirm
            ? <button className="btn btn-success" onClick={save}>Confirm Investment</button>
            : <button className="btn btn-success" disabled={!valid} onClick={() => setConfirm(true)}>Review</button>}
        </div>
      </div>
    </div>
  );
}

function SipModal({ sip, initialFund, onClose }) {
  const { addSIP, updateSIP, searchAssets, currentPortfolioId } = useApp();
  const [form, setForm] = useState(sip ? {
    schemeCode: sip.scheme_code || "", schemeName: sip.scheme_name,
    stockId: sip.stock_id, amount: sip.amount, frequency: "MONTHLY",
    startMonth: String(sip.start_date || "").slice(0, 7),
    endDate: sip.end_date ? iso(sip.end_date) : "",
    notes: sip.notes || "",
  } : {
    schemeCode: initialFund?.schemeCode || initialFund?.amfiCode || initialFund?.symbol || "",
    schemeName: initialFund?.schemeName || initialFund?.displayName || initialFund?.name || "",
    stockId: initialFund?.id || null,
    amount: 1000, frequency: "MONTHLY",
    startMonth: new Date().toISOString().slice(0, 7), endDate: "",
    notes: "",
  });
  const [results, setResults] = useState([]);
  const [error, setError] = useState("");
  const [created, setCreated] = useState(null);
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });
  const startDate = sip ? String(sip.start_date || "").slice(0, 10) : `${form.startMonth}-01`;
  const plan = sipPlan({
    amount: form.amount, startMonth: form.startMonth,
    endDate: form.endDate, startDate,
  });

  useEffect(() => {
    if (form.stockId || form.schemeName) { setResults([]); return; }
    let alive = true;
    const timer = setTimeout(() => {
      searchAssets({ category: "Mutual Fund", search: form.search || "", pageSize: 15, sort: "fundHouse" })
        .then((data) => { if (alive) setResults(data.stocks); }).catch(() => {});
    }, 300);
    return () => { alive = false; clearTimeout(timer); };
  }, [form.stockId, form.schemeName, form.search, searchAssets]);

  const submit = async (e) => {
    e.preventDefault();
    setError("");
    if (!form.stockId) return setError("Select a mutual fund scheme from the search results.");
    if (!(Number(form.amount) > 0)) return setError("Enter a positive monthly amount.");
    if (!form.startMonth) return setError("Choose the SIP start month and year.");
    const payload = {
      stockId: form.stockId, schemeCode: form.schemeCode, schemeName: form.schemeName,
      amount: Number(form.amount), frequency: "MONTHLY", startMonth: form.startMonth,
      endDate: form.endDate, notes: form.notes,
      portfolioId: currentPortfolioId,
    };
    const res = sip ? await updateSIP(sip.sip_id, payload) : await addSIP(payload);
    if (!res || !res.success) {
      setError(res?.message || "Could not save SIP");
      return;
    }
    if (!sip) {
      const saved = res.sip || {};
      setCreated({
        sipId: saved.sip_id,
        schemeName: saved.scheme_name || form.schemeName,
        monthlyAmount: Number(saved.amount ?? plan.monthlyAmount),
        startMonth: String(saved.start_date || form.startMonth).slice(0, 7),
        endDate: saved.end_date ? String(saved.end_date).slice(0, 10) : "",
        plannedInstallments: saved.plannedInstallments ?? plan.plannedInstallments,
        plannedInvestment: saved.plannedInvestment ?? plan.plannedInvestment,
        scheduledInstallments: saved.scheduledInstallments ?? plan.scheduledInstallments,
        scheduledInvestment: saved.expectedInvestment ?? plan.scheduledInvestment,
      });
      return;
    }
    onClose();
  };

  if (created) {
    return (
      <ModalShell titleId="sip-created-title" title="SIP created" onClose={onClose}>
        <div className="modal-body">
          <div className="demo-banner">SIP #{created.sipId} is saved as a tracking plan. No bank mandate is created and no instalment is marked paid.</div>
          <div className="info-strip" style={{ marginTop: 12 }}>
            <div><span>Scheme</span><strong>{created.schemeName}</strong></div>
            <div><span>Monthly SIP amount</span><strong>{fmt(created.monthlyAmount)}</strong></div>
            <div><span>Start month</span><strong>{monthLabel(created.startMonth)}</strong></div>
            <div><span>End date</span><strong>{created.endDate ? iso(created.endDate) : "Open-ended"}</strong></div>
            <div><span>Planned installments</span><strong>{created.plannedInstallments}</strong></div>
            <div><span>Expected SIP investment</span><strong>{fmt(created.plannedInvestment)}</strong></div>
            <div><span>Scheduled till today</span><strong>{created.scheduledInstallments}</strong></div>
            <div><span>Expected till today</span><strong>{fmt(created.scheduledInvestment)}</strong></div>
          </div>
          <div className="form-hint" style={{ marginTop: 10 }}>
            Expected SIP investment = {fmt(created.monthlyAmount)} × {created.plannedInstallments} planned installments = {fmt(created.plannedInvestment)}.
            NAV is fetched automatically from official AMFI data when you confirm a payment. If NAV is unavailable, that month shows “NAV unavailable” and stays pending; investment totals still show and no NAV is invented.
          </div>
        </div>
        <div className="modal-footer">
          <button type="button" className="btn btn-ghost" onClick={() => setCreated(null)}>Create another</button>
          <button type="button" className="btn btn-primary" onClick={onClose}>Done</button>
        </div>
      </ModalShell>
    );
  }

  return (
    <ModalShell titleId="sip-modal-title" title={sip ? "Edit SIP" : "Create monthly SIP"} onClose={onClose}>
        <form onSubmit={submit}>
          <div className="modal-body">
            <div className="demo-banner">SIPs are tracking reminders only. The monthly timeline is generated automatically; no bank mandate or automatic payment is created.</div>
            {error && <div className="notification error" style={{ position: "static", marginBottom: 10 }}>{error}</div>}
            {!sip && (
              <div className="form-group">
                <label className="form-label">Find a mutual fund scheme *</label>
                {!form.stockId ? (
                  <>
                    <input className="form-control" placeholder="Type scheme name, fund house or AMFI code" value={form.search || ""} onChange={set("search")} />
                    <div className="search-results">
                      {results.slice(0, 8).map((f) => (
                        <button type="button" key={f.id} onClick={() => setForm({
                          ...form, stockId: f.id, schemeCode: f.amfiCode || f.symbol,
                          schemeName: f.schemeName || f.displayName || f.name, search: "",
                        })}>
                          <span>{(f.schemeName || f.displayName || f.name).slice(0, 70)}</span>
                          <small>{f.fundHouse || f.amcName || "—"} · {f.amfiCode || f.symbol}</small>
                        </button>
                      ))}
                    </div>
                  </>
                ) : (
                  <div className="info-strip"><div><span>Selected scheme</span><strong>{form.schemeName}</strong></div><button type="button" className="btn btn-ghost btn-sm" onClick={() => setForm({ ...form, stockId: null, schemeName: "", schemeCode: "" })}>Change</button></div>
                )}
              </div>
            )}
            <div className="form-row">
              <div className="form-group">
                <label className="form-label">Monthly amount (₹) *</label>
                <input className="form-control" type="number" min="1" step="0.01" value={form.amount} onChange={set("amount")} />
              </div>
              <div className="form-group">
                <label className="form-label">Frequency</label>
                <input className="form-control" value="Monthly" readOnly />
              </div>
            </div>
            <div className="form-row">
              <div className="form-group"><label className="form-label">Start month / year *</label><input className="form-control" type="month" value={form.startMonth} onChange={set("startMonth")} required /></div>
              <div className="form-group"><label className="form-label">End date (optional)</label><input className="form-control" type="date" value={form.endDate} onChange={set("endDate")} /></div>
            </div>
            <div className="sip-calculation-preview" data-testid="sip-calculation-preview" style={{ marginBottom: 12, padding: 12, border: "1px solid var(--border, #d8dee9)", borderRadius: 8, background: "var(--surface-2, #f7f9fc)" }}>
              <div className="form-label" style={{ marginBottom: 6 }}>Automatic SIP calculation</div>
              <div className="info-strip">
                <div><span>Monthly SIP amount</span><strong>{fmt(plan.monthlyAmount)}</strong></div>
                <div><span>Planned installments</span><strong>{plan.plannedInstallments}</strong></div>
                <div><span>Expected SIP investment</span><strong>{fmt(plan.plannedInvestment)}</strong></div>
                <div><span>Scheduled till today</span><strong>{plan.scheduledInstallments}</strong></div>
                <div><span>Expected till today</span><strong>{fmt(plan.scheduledInvestment)}</strong></div>
              </div>
              <div className="form-hint" style={{ marginTop: 8 }}>
                Expected SIP investment = {fmt(plan.monthlyAmount)} × {plan.plannedInstallments} planned installments = {fmt(plan.plannedInvestment)}.
                {form.endDate
                  ? " The full planned term includes the selected end month; future months are never counted as paid."
                  : " With no end date, the automatic schedule runs through today only."}
                {" "}NAV is looked up automatically when a payment is confirmed; no monthly NAV entry is needed.
              </div>
            </div>
            <div className="form-group"><label className="form-label">Notes</label><input className="form-control" value={form.notes} onChange={set("notes")} placeholder="Optional" /></div>
          </div>
          <div className="modal-footer">
            <button type="button" className="btn btn-ghost" onClick={onClose}>Cancel</button>
            <button type="submit" className="btn btn-primary">Save SIP</button>
          </div>
        </form>
    </ModalShell>
  );
}

function PaymentModal({ sip, month, row, onClose, onDone, onTimeline }) {
  const { setSipTimelineMonth } = useApp();
  const [amount, setAmount] = useState(row?.amount ?? sip.amount);
  const today = new Date().toISOString().slice(0, 10);
  const dueDate = String(row?.date || "").slice(0, 10);
  const [paymentDate, setPaymentDate] = useState(
    row?.paymentDate || (dueDate && dueDate <= today ? dueDate : today));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [canRetry, setCanRetry] = useState(!!row?.canRetry);

  const submit = async (action) => {
    setBusy(true); setError(""); setNotice("");
    try {
      const res = await setSipTimelineMonth(sip.sip_id, month, {
        action, ...(Number(amount) > 0 ? { amount: Number(amount) } : {}),
        paymentDate,
      });
      if (res?.timeline) onTimeline?.(res.timeline);
      const updated = res?.timeline?.months?.find((m) => m.month === month);
      setCanRetry(Boolean(updated?.canRetry || res?.status === "PENDING" || res?.status === "FAILED"));
      if (!res?.success) setError(res?.message || "Could not update this month");
      else if (res.pendingNav || res.status === "PENDING" || res.status === "FAILED") {
        setNotice(res.message || "No official NAV is available yet. This month stays Pending and no units were calculated.");
      } else onDone();
    } catch (e) {
      setError(e?.message || "Could not update this month");
    } finally { setBusy(false); }
  };

  return (
    <ModalShell titleId="payment-modal-title" title={`Confirm payment · ${monthLabel(month)}`} onClose={onClose} width={520}>
      <div className="modal-body">
        <div className="demo-banner">Recording a payment confirmation creates a real BUY in your portfolio. No bank mandate is used and no money is debited.</div>
        <p className="form-hint" style={{ marginBottom: 12 }}>
          The official AMFI NAV is fetched automatically for {monthLabel(month)} — you do not enter a NAV. On non-business days the last published NAV is used with its real published date. Your units are calculated automatically as amount ÷ NAV.
        </p>
        {error && <div className="notification error" style={{ position: "static", marginBottom: 10 }} role="alert">{error}</div>}
        {notice && <div className="info-strip warning" style={{ marginBottom: 10 }} role="status">{notice}</div>}
        <div className="form-row">
          <div className="form-group"><label className="form-label">Amount for this month (₹) *</label><input className="form-control" type="number" min="1" step="0.01" value={amount} onChange={(e) => setAmount(e.target.value)} /></div>
          <div className="form-group"><label className="form-label">Actual payment date *</label><input className="form-control" type="date" max={today} value={paymentDate} onChange={(e) => setPaymentDate(e.target.value)} />
            <div className="form-hint">Configured due date: {iso(row?.date)}</div>
          </div>
        </div>
        <div className="info-strip">
          <div><span>NAV</span><strong>Official AMFI lookup · automatic</strong></div>
          <div><span>Units</span><strong>Calculated automatically</strong></div>
          <div><span>Bank debit</span><strong>None</strong></div>
        </div>
      </div>
      <div className="modal-footer">
        <button className="btn btn-ghost" onClick={onClose}>Cancel</button>
        {canRetry && <button className="btn btn-outline" disabled={busy || !(Number(amount) > 0) || !paymentDate} onClick={() => submit("RETRY_NAV")}>Retry official NAV</button>}
        <button className="btn btn-primary" disabled={busy || !(Number(amount) > 0) || !paymentDate} onClick={() => submit("CONFIRM_PAYMENT")}>Confirm payment</button>
      </div>
    </ModalShell>
  );
}

function CorrectionModal({ sip, month, row, onClose, onDone, onTimeline }) {
  const { correctSipTimelineMonth } = useApp();
  const [amount, setAmount] = useState(row?.amount ?? sip.amount);
  const [notes, setNotes] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const save = async () => {
    setBusy(true); setError("");
    try {
      const res = await correctSipTimelineMonth(sip.sip_id, month, {
        amount: Number(amount), notes,
      });
      if (res?.timeline) onTimeline?.(res.timeline);
      if (res?.success) onDone();
      else setError(res?.message || "Could not correct this instalment");
    } catch (e) {
      setError(e?.message || "Could not correct this instalment");
    } finally { setBusy(false); }
  };

  return (
    <ModalShell titleId="correction-modal-title" title={`Correct instalment · ${monthLabel(month)}`} onClose={onClose} width={520}>
      <div className="modal-body">
        <div className="info-strip warning">
          The original transaction stays in immutable history. This records a reversing SELL and a replacement BUY so holdings match the corrected amount.
        </div>
        <p className="form-hint" style={{ marginBottom: 12 }}>
          The official AMFI NAV is fetched automatically for this month, including the last published NAV on non-business days. Corrected units are calculated for you — no NAV, NAV date or unit entry is needed, and no bank debit happens.
        </p>
        {error && <div className="notification error" style={{ position: "static", marginBottom: 10 }} role="alert">{error}</div>}
        <div className="form-group"><label className="form-label">Correct amount (₹) *</label><input className="form-control" type="number" min="1" step="0.01" value={amount} onChange={(e) => setAmount(e.target.value)} /></div>
        <div className="form-group"><label className="form-label">Notes (optional)</label><textarea className="form-control" rows={3} value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="Why is this instalment being corrected?" /></div>
      </div>
      <div className="modal-footer">
        <button className="btn btn-ghost" onClick={onClose}>Cancel</button>
        <button className="btn btn-primary" disabled={busy || !(Number(amount) > 0)} onClick={save}>Correct instalment</button>
      </div>
    </ModalShell>
  );
}

function TimelineModal({ sip, onClose }) {
  const { fetchSipTimeline, setSipTimelineMonth } = useApp();
  const [timeline, setTimeline] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [actionError, setActionError] = useState("");
  const [notice, setNotice] = useState("");
  const [payment, setPayment] = useState(null);
  const [correction, setCorrection] = useState(null);
  const [asOfDate, setAsOfDate] = useState(() => new Date().toISOString().slice(0, 10));

  const load = useCallback(async () => {
    setLoading(true); setError(""); setTimeline(null);
    try {
      const data = await fetchSipTimeline(sip.sip_id, asOfDate);
      if (data) setTimeline(data); else setError("Timeline could not be loaded");
    } catch (e) {
      setError(e?.message || "Timeline could not be loaded");
    } finally { setLoading(false); }
  }, [sip.sip_id, asOfDate, fetchSipTimeline]);
  useEffect(() => { load(); }, [load]);

  const runAction = async (row, action) => {
    setActionError(""); setNotice("");
    const res = await setSipTimelineMonth(sip.sip_id, row.month, { action });
    if (res?.timeline) setTimeline(res.timeline);
    if (!res?.success) setActionError(res?.message || "Could not update this month");
    else if (res.pendingNav || res.status === "PENDING" || res.status === "FAILED") {
      setNotice(res.message || "No official NAV is available yet. This month stays Pending and no units were calculated.");
    } else if (res.message) setNotice(res.message);
  };

  return (
    <>
      <ModalShell titleId="timeline-modal-title" title="Monthly SIP timeline"
        subtitle={`${sip.scheme_name} · ${fmt(sip.amount)} monthly from ${monthLabel(String(sip.start_date).slice(0, 7))}`}
        onClose={onClose} width={1100} active={!payment && !correction}>
        <div className="modal-body">
          {error && <div className="notification error" style={{ position: "static", marginBottom: 10 }} role="alert">
            {error} <button className="btn btn-ghost btn-sm" onClick={load}>Retry</button>
          </div>}
          {actionError && <div className="notification error" style={{ position: "static", marginBottom: 10 }} role="alert">{actionError}</div>}
          {notice && <div className="info-strip warning" style={{ marginBottom: 10 }} role="status">{notice}</div>}
          {loading ? (
            <div className="empty-state" role="status">
              <div style={{ height: 12, width: "45%", background: "#e2e8f0", borderRadius: 6, margin: "0 auto 8px" }} />
              <div style={{ height: 12, width: "75%", background: "#e2e8f0", borderRadius: 6, margin: "0 auto 8px" }} />
              <div style={{ height: 12, width: "60%", background: "#e2e8f0", borderRadius: 6, margin: "0 auto 12px" }} />
              <p>Loading timeline…</p>
            </div>
          ) : timeline && (
            <>
              <div className="info-strip" style={{ marginBottom: 12 }}>
                <div><span>Scheduled</span><strong>{timeline.scheduledInstallments}</strong></div>
                <div><span>Expected investment</span><strong>{fmt(timeline.expectedInvestment)}</strong></div>
                <div><span>Paid</span><strong>{timeline.paidInstallments}</strong></div>
                <div><span>Actual invested</span><strong>{fmt(timeline.actualInvested)}</strong></div>
                <div><span>Pending amount</span><strong>{fmt(timeline.pendingAmount)}</strong></div>
                <div><span>Skipped</span><strong>{timeline.skippedInstallments}</strong></div>
                <div><span>Failed</span><strong>{timeline.failedInstallments}</strong></div>
              </div>
              <div className="info-strip" style={{ marginBottom: 12 }}>
                <div>
                  <span>Valuation as of</span>
                  <strong><input className="form-control" type="date" max={new Date().toISOString().slice(0, 10)}
                    value={asOfDate} onChange={(e) => setAsOfDate(e.target.value)} style={{ width: 150 }} /></strong>
                </div>
                <div><span>SIP status</span><strong><span className={`sip-status ${String(timeline.sipStatus || "").toLowerCase()}`}>{timeline.sipStatus || "—"}</span></strong></div>
                <div><span>Next instalment date</span><strong>{iso(timeline.nextInstalmentDate)}</strong></div>
                <div><span>Total units</span><strong>{unitsText(timeline.summary?.totalUnits)}</strong></div>
                <div><span>Current value</span><strong>{timeline.summary?.currentValue == null ? "Valuation pending" : fmt(timeline.summary.currentValue)}</strong></div>
                <div><span>Latest official NAV</span><strong>{timeline.valuationNav == null ? "Not available" : fmt(timeline.valuationNav)}</strong></div>
                <div><span>NAV date / source</span><strong>{timeline.valuationNav == null ? "—" : `${iso(timeline.valuationNavDate)} · ${timeline.valuationNavSource || "AMFI"}`}</strong></div>
              </div>
              {timeline.explanation && <div className="form-hint" style={{ marginBottom: 10 }}>{timeline.explanation}</div>}
              {timeline.navUpdate?.message && <div className="form-hint" style={{ marginBottom: 10 }}>{timeline.navUpdate.message}</div>}
              <div className="table-wrapper">
                <table>
                  <thead><tr>
                    <th>Month</th><th>Amount</th><th>Payment date</th><th>NAV</th><th>Units</th>
                    <th>Payment status</th><th style={{ textAlign: "right" }}>Current value</th><th>Actions</th>
                  </tr></thead>
                  <tbody>
                    {timeline.months.map((row) => {
                      const pendingNav = row.navStatus === "PENDING_NAV" || (row.nav == null && ["PENDING", "FAILED"].includes(row.status));
                      return (
                        <tr key={row.month}>
                          <td>{monthLabel(row.month)}{row.date && <div className="form-hint">Due {iso(row.date)}</div>}</td>
                          <td>{fmt(row.amount)}</td>
                          <td>{iso(row.paymentDate)}</td>
                          <td>
                            {pendingNav
                              ? <span className="sip-status pending-nav" title={row.navMessage || "Official NAV not published"}>Pending NAV</span>
                              : row.nav == null
                                ? <span className="form-hint">Not looked up</span>
                                : <>{fmt(row.nav)} · {iso(row.navDate)}
                                    <div className="form-hint">{row.navSource || "AMFI"}{row.correctedAt ? " · corrected" : ""}</div>
                                  </>}
                          </td>
                          <td>{Number(row.units) > 0 ? unitsText(row.units) : "—"}</td>
                          <td>
                            <span className={`sip-status ${String(row.status).toLowerCase()}`} title={row.message || undefined}>{STATUS_LABEL[row.status] || row.status}</span>
                            {row.message && <div className="form-hint">{row.message}</div>}
                          </td>
                          <td style={{ textAlign: "right" }}>{row.currentValue == null ? (row.status === "PAID" ? "Valuation pending" : "—") : fmt(row.currentValue)}</td>
                          <td>
                            <div className="row-actions">
                              {row.canConfirm && <button className="btn btn-success btn-sm" onClick={() => setPayment(row)}>Confirm</button>}
                              {row.canRetry && <button className="btn btn-outline btn-sm" onClick={() => runAction(row, "RETRY_NAV")}>Retry</button>}
                              {row.canSkip && <button className="btn btn-ghost btn-sm" onClick={() => runAction(row, row.status === "SKIPPED" ? "MARK_UNPAID" : "MARK_SKIPPED")}>{row.status === "SKIPPED" ? "Unskip" : "Skip"}</button>}
                              {row.canCorrect && <button className="btn btn-ghost btn-sm" onClick={() => setCorrection(row)}>Correct</button>}
                            </div>
                          </td>
                        </tr>
                      );
                    })}
                    {timeline.months.length === 0 && <tr><td colSpan={8}><div className="empty-state"><p>No months generated yet. The start month is in the future.</p></div></td></tr>}
                  </tbody>
                </table>
              </div>
              {timeline.note && <div className="form-hint" style={{ marginTop: 10 }}>{timeline.note}</div>}
            </>
          )}
          {!loading && !error && !timeline && (
            <div className="empty-state"><p>No timeline is available yet.</p><button className="btn btn-ghost btn-sm" onClick={load}>Retry</button></div>
          )}
        </div>
        <div className="modal-footer"><button className="btn btn-ghost" onClick={onClose}>Close</button></div>
      </ModalShell>
      {payment && <PaymentModal sip={sip} month={payment.month} row={payment} onClose={() => setPayment(null)}
        onDone={() => { setPayment(null); load(); }} onTimeline={setTimeline} />}
      {correction && <CorrectionModal sip={sip} month={correction.month} row={correction} onClose={() => setCorrection(null)}
        onDone={() => { setCorrection(null); load(); }} onTimeline={setTimeline} />}
    </>
  );
}

function HistoryModal({ sip, onClose }) {
  const { fetchSipInstalments } = useApp();
  const [rows, setRows] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const load = useCallback(async () => {
    setLoading(true); setError("");
    try { setRows(await fetchSipInstalments(sip.sip_id)); }
    catch (e) { setError(e?.message || "Could not load installments"); }
    finally { setLoading(false); }
  }, [sip.sip_id, fetchSipInstalments]);
  useEffect(() => { load(); }, [load]);
  return (
    <ModalShell titleId="history-modal-title" title="SIP installment history" onClose={onClose} width={700}>
      <div className="modal-body">
        {error && <div className="notification error" style={{ position: "static", marginBottom: 10 }} role="alert">
          {error} <button className="btn btn-ghost btn-sm" onClick={load}>Retry</button>
        </div>}
        {loading ? <div className="empty-state" role="status"><p>Loading installments…</p></div>
          : rows.length === 0 ? <div className="empty-state"><p>No installments recorded yet.</p></div> : (
            <div className="table-wrapper"><table><thead><tr><th>Date</th><th>Amount</th><th>NAV</th><th>Units</th><th>Reference</th><th>Notes</th></tr></thead><tbody>
              {rows.map((r) => <tr key={r.transaction_id}><td>{iso(r.transaction_date)}</td><td>{fmt(r.amount)}</td><td>{fmt(r.nav)}</td><td>{Number(r.units).toFixed(4)}</td><td>{r.reference || "—"}</td><td>{r.notes || "—"}</td></tr>)}
            </tbody></table></div>
          )}
      </div>
      <div className="modal-footer"><button className="btn btn-ghost" onClick={onClose}>Close</button></div>
    </ModalShell>
  );
}

function SipDetailsModal({ sip, onClose }) {
  const pending = !!sip.valuationPending || sip.latestNav == null;
  const status = sip.sipStatus || sip.status;
  const rows = [
    ["Scheme", sip.scheme_name],
    ["AMFI code", sip.scheme_code || "—"],
    ["Amount / frequency", `${fmt(sip.amount)} · monthly`],
    ["Start / end", `${iso(sip.start_date)} / ${iso(sip.end_date)}`],
    ["SIP status", <span key="sip-status" className={`sip-status ${String(status || "").toLowerCase()}`}>{status || "—"}</span>],
    ["Next instalment date", iso(sip.nextInstalmentDate)],
    ["Scheduled instalments", sip.scheduledInstallments ?? 0],
    ["Expected investment till date", fmt(sip.expectedInvestment)],
    ["Actual invested", `${fmt(sip.actualInvested ?? sip.amountPaid ?? sip.totalInvested)} across ${sip.paidInstallments ?? sip.instalments ?? 0} paid instalment(s)`],
    ["Pending amount", fmt(sip.pendingAmount)],
    ["Skipped / failed", `${sip.skippedInstallments ?? 0} / ${sip.failedInstallments ?? 0}`],
    ["Accumulated units", unitsText(sip.totalUnits ?? sip.accumulatedUnits ?? sip.units)],
    ["Latest official NAV", pending ? "Not available" : fmt(sip.latestNav ?? sip.valuationNav)],
    ["NAV date / source", pending ? "—" : `${iso(sip.latestNavDate || sip.navDate)} · ${sip.navSource || "AMFI"}`],
    ["Current value", pending ? "Valuation pending — NAV unavailable" : fmt(sip.currentValue)],
    ["Profit / loss", pending ? "—" : signedFmt(sip.returns ?? sip.profitLoss)],
    ["Return %", pending ? "—" : pctText(sip.returnPercentage ?? sip.returnsPct)],
    ["Pending NAV instalments", sip.pendingInstallments ?? 0],
    ["Notes", sip.notes || "—"],
  ];
  return (
    <ModalShell titleId="sip-details-modal-title" title="SIP details" onClose={onClose} width={540}>
      <div className="modal-body">
        <table className="detail-table"><tbody>
          {rows.map(([label, value]) => <tr key={label}><th>{label}</th><td>{value}</td></tr>)}
        </tbody></table>
      </div>
      <div className="modal-footer"><button className="btn btn-ghost" onClick={onClose}>Close</button></div>
    </ModalShell>
  );
}

function Filters({ facets, filters, setFilters, clear }) {
  const options = (items, label) => (
    <>
      <option value="">All {label}</option>
      {(items || []).map((item) => <option key={item.code || item.value} value={item.value}>{item.value}</option>)}
    </>
  );
  return (
    <div className="filter-bar">
      <select className="form-control" value={filters.fundHouse} onChange={(e) => setFilters({ ...filters, fundHouse: e.target.value })}>
        {options(facets.fundHouses, "fund houses")}
      </select>
      <select className="form-control" value={filters.schemeCategory} onChange={(e) => setFilters({ ...filters, schemeCategory: e.target.value })}>
        {options(facets.schemeCategories, "categories")}
      </select>
      <select className="form-control" value={filters.plan} onChange={(e) => setFilters({ ...filters, plan: e.target.value })}>
        {options(facets.plans, "plans")}
      </select>
      <select className="form-control" value={filters.option} onChange={(e) => setFilters({ ...filters, option: e.target.value })}>
        {options(facets.options, "options")}
      </select>
      <select className="form-control" value={filters.navStatus} onChange={(e) => setFilters({ ...filters, navStatus: e.target.value })}>
        <option value="">Any NAV status</option><option value="available">NAV published</option><option value="missing">NAV missing</option>
      </select>
      <button className="btn btn-ghost btn-sm" onClick={clear}>Clear filters</button>
    </div>
  );
}

export default function MutualFunds({ initialTab = "funds" }) {
  const { searchAssets, sips, setSIPStatus, deleteSIP, portfolios, currentPortfolioId } = useApp();
  const { user } = useAuth();
  const [tab, setTab] = useState(initialTab);
  useEffect(() => setTab(initialTab), [initialTab]);
  const [search, setSearch] = useState("");
  const [debounced, setDebounced] = useState("");
  const [page, setPage] = useState(1);
  const [sort, setSort] = useState("fundHouse");
  const [facets, setFacets] = useState({});
  const [filters, setFilters] = useState({ fundHouse: "", schemeCategory: "", plan: "", option: "", navStatus: "" });
  const [data, setData] = useState({ stocks: [], total: 0, hasMore: false });
  const [loading, setLoading] = useState(true);
  const [details, setDetails] = useState(null);
  const [invest, setInvest] = useState(null);
  const [sipModal, setSipModal] = useState(undefined);
  const [timeline, setTimeline] = useState(null);
  const [history, setHistory] = useState(null);
  const [sipDetails, setSipDetails] = useState(null);
  const [sipAction, setSipAction] = useState(null);
  const portfolioName = portfolios.find((p) => Number(p.portfolio_id) === Number(currentPortfolioId))?.portfolio_name;

  useEffect(() => { const timer = setTimeout(() => setDebounced(search.trim()), 300); return () => clearTimeout(timer); }, [search]);
  useEffect(() => setPage(1), [debounced, filters, sort]);
  useEffect(() => {
    if (!user) return;
    let alive = true;
    setLoading(true);
    searchAssets({
      category: "Mutual Fund", search: debounced, page, pageSize: 20, sort,
      amc: filters.fundHouse,
      schemeCategory: filters.schemeCategory,
      plan: filters.plan, option: filters.option, navStatus: filters.navStatus,
    }).then((result) => {
      if (alive) { setData(result); setFacets(result.facets || {}); setLoading(false); }
    }).catch(() => { if (alive) setLoading(false); });
    return () => { alive = false; };
  }, [debounced, page, filters, sort, searchAssets, user]);

  const clear = () => {
    setSearch(""); setFilters({ fundHouse: "", schemeCategory: "", plan: "", option: "", navStatus: "" });
    setSort("fundHouse"); setPage(1);
  };
  const activeFilters = search || sort !== "fundHouse" || Object.values(filters).some(Boolean);

  return (
    <div className="main-area" style={{ overflow: "hidden", display: "flex", flexDirection: "column" }}>
      <div className="topbar">
        <div><div className="topbar-title">Mutual Funds &amp; SIPs</div><div className="topbar-subtitle">Official AMFI schemes by fund house · manual tracking only</div></div>
        <div className="topbar-actions"><button className="btn btn-primary btn-sm" onClick={() => setSipModal(null)}>+ New SIP</button></div>
      </div>
      <div className="page-content">
        <div className="info-strip warning" style={{ marginBottom: 16 }}>
          Reference NAVs come from AMFI's official daily file and show their published date. They are not purchase prices and are never copied into a past SIP month. No real purchases or bank debits occur here.
        </div>
        <div className="tab-group" style={{ marginBottom: 16 }}>
          <button className={`tab-btn ${tab === "funds" ? "active" : ""}`} onClick={() => setTab("funds")}>Fund catalogue ({data.total.toLocaleString("en-IN")})</button>
          <button className={`tab-btn ${tab === "sips" ? "active" : ""}`} onClick={() => setTab("sips")}>My SIPs ({sips.length})</button>
        </div>

        {tab === "funds" && (
          <div className="card">
            <div style={{ padding: 16 }}>
              <div style={{ display: "flex", gap: 12, flexWrap: "wrap" }}>
                <div className="search-bar" style={{ maxWidth: 420, flex: 1 }}><span>🔍</span><input placeholder="Search scheme, fund house, category or AMFI code" value={search} onChange={(e) => setSearch(e.target.value)} /></div>
                <select className="form-control" style={{ width: 170 }} value={sort} onChange={(e) => setSort(e.target.value)}>
                  <option value="fundHouse">Sort: Fund house A–Z</option>
                  <option value="name">Sort: Scheme A–Z</option>
                  <option value="symbol">Sort: AMFI code</option>
                </select>
              </div>
              <Filters facets={facets} filters={filters} setFilters={setFilters} clear={clear} />
              {activeFilters && <div className="form-hint">Filters apply to the whole catalogue, not just this page.</div>}
            </div>
            <div className="table-wrapper">
              <table><thead><tr><th>Fund house / scheme</th><th>Plan · option</th><th>Category</th><th style={{ textAlign: "right" }}>Latest NAV</th><th style={{ textAlign: "right" }}>NAV date</th><th style={{ textAlign: "center" }}>Actions</th></tr></thead><tbody>
                {data.stocks.map((f, index) => {
                  const house = f.fundHouse || f.amcName || "Other fund house";
                  const previous = index > 0 ? (data.stocks[index - 1].fundHouse || data.stocks[index - 1].amcName) : null;
                  return (
                    <Fragment key={f.id}>
                      {house !== previous && (
                        <tr><td colSpan={6} style={{ background: "var(--primary-light)", color: "var(--primary)", fontWeight: 700, fontSize: "0.82rem", padding: "8px 12px" }}>{house}</td></tr>
                      )}
                      <tr>
                        <td>
                          <div className="td-name" style={{ fontWeight: 600 }}>{f.schemeName || f.displayName || f.name}</div>
                          <div className="form-hint">AMFI {f.amfiCode || f.symbol}</div>
                        </td>
                        <td>{[f.schemePlan, f.schemeOption].filter(Boolean).join(" · ") || "Plan/option not published"}</td>
                        <td><span className="sector-pill">{f.schemeCategory || f.schemeSubcategory || "—"}</span></td>
                        <td style={{ textAlign: "right", fontWeight: 700 }}>{f.referenceNav == null ? "Not published" : fmt(f.referenceNav)}</td>
                        <td style={{ textAlign: "right", fontSize: "0.78rem", color: "#64748b" }}>{iso(f.referenceNavDate)}</td>
                        <td style={{ textAlign: "center" }}>
                          <div className="row-actions">
                            <button className="btn btn-ghost btn-sm" onClick={() => setDetails(f)}>Details</button>
                            <button className="btn btn-primary btn-sm" onClick={() => setInvest(f)}>Add</button>
                          </div>
                        </td>
                      </tr>
                    </Fragment>
                  );
                })}
                {!loading && data.stocks.length === 0 && <tr><td colSpan={6}><div className="empty-state"><p>No schemes match these filters.</p><button className="btn btn-ghost btn-sm" onClick={clear}>Clear filters</button></div></td></tr>}
              </tbody></table>
            </div>
            <div className="pagination-bar">
              <button className="btn btn-ghost btn-sm" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>← Previous</button>
              <span>{loading ? "Loading…" : `${data.total.toLocaleString("en-IN")} schemes · page ${page}`}</span>
              <button className="btn btn-ghost btn-sm" disabled={!data.hasMore} onClick={() => setPage((p) => p + 1)}>Next →</button>
            </div>
          </div>
        )}

        {tab === "sips" && (
          sips.length === 0 ? (
            <div className="card empty-state"><div className="empty-state-icon">🔁</div><p>No SIPs yet. Create one to track periodic investments.</p><button className="btn btn-primary btn-sm" onClick={() => setSipModal(null)}>+ Create SIP</button></div>
          ) : (
            <div className="stats-grid" style={{ marginBottom: 16 }}>
              {sips.map((s) => {
                const status = s.sipStatus || s.status;
                const pendingValuation = !!s.valuationPending || s.latestNav == null;
                return (
                <div className="stat-card" key={s.sip_id}>
                  <div className="stat-icon">🔁</div>
                  <div className="stat-label">{String(s.scheme_name).slice(0, 45)}</div>
                  <div className="stat-value">{fmt(s.amount)}<span className="stat-unit"> / month</span></div>
                  <div className="stat-sub">Started {monthLabel(String(s.start_date).slice(0, 7))}</div>
                  <div className="stat-sub">Expected till date {fmt(s.expectedInvestment)} · {s.scheduledInstallments || 0} scheduled</div>
                  <div className="stat-sub">Actual invested {fmt(s.actualInvested ?? s.amountPaid ?? s.totalInvested)} · {s.paidInstallments ?? s.instalments ?? 0} paid</div>
                  <div className="stat-sub">Pending amount {fmt(s.pendingAmount)}</div>
                  <div className="stat-sub">Total units {unitsText(s.totalUnits ?? s.accumulatedUnits ?? s.units)}</div>
                  <div className="stat-sub">Latest NAV {pendingValuation ? "not available" : `${fmt(s.latestNav ?? s.valuationNav)} · ${iso(s.latestNavDate || s.navDate)} · ${s.navSource || "AMFI"}`}</div>
                  <div className="stat-sub">{pendingValuation ? "Valuation pending — NAV unavailable" : `Current value ${fmt(s.currentValue)} · Profit/loss ${signedFmt(s.returns ?? s.profitLoss)} (${pctText(s.returnPercentage ?? s.returnsPct)})`}</div>
                  <div className="stat-sub">Next instalment {iso(s.nextInstalmentDate)}</div>
                  <div className="stat-sub">Pending NAV {s.pendingInstallments ?? 0} · Skipped {s.skippedInstallments ?? 0} · Failed {s.failedInstallments ?? 0}</div>
                  <div className={`sip-status ${String(status || "").toLowerCase()}`}>{status}</div>
                  <div className="row-actions" style={{ marginTop: 10 }}>
                    <button className="btn btn-primary btn-sm" onClick={() => setTimeline(s)}>Timeline</button>
                    <button className="btn btn-ghost btn-sm" onClick={() => setSipDetails(s)}>Details</button>
                    <button className="btn btn-ghost btn-sm" onClick={() => setSipModal(s)}>Edit</button>
                    <button className="btn btn-ghost btn-sm" onClick={() => setHistory(s)}>History</button>
                    {(status || "ACTIVE") === "ACTIVE" ? (
                      <>
                        <button className="btn btn-ghost btn-sm" onClick={() => setSIPStatus(s.sip_id, "PAUSED")}>Pause</button>
                        <button className="btn btn-ghost btn-sm" onClick={() => setSIPStatus(s.sip_id, "COMPLETED")}>Complete</button>
                        <button className="btn btn-danger btn-sm" onClick={() => setSipAction({ type: "stop", sip: s })}>Stop</button>
                      </>
                    ) : (
                      <button className="btn btn-ghost btn-sm" onClick={() => setSIPStatus(s.sip_id, "ACTIVE")}>Resume</button>
                    )}
                    {s.instalments === 0 && <button className="btn btn-ghost btn-sm" onClick={() => setSipAction({ type: "delete", sip: s })}>Delete</button>}
                  </div>
                </div>
                );
              })}
            </div>
          )
        )}
      </div>
      {details && <FundDetailsModal fund={details} onClose={() => setDetails(null)} onInvest={(fund) => { setDetails(null); setInvest(fund); }} onSip={(fund) => { setDetails(null); setSipModal({ schemeName: fund.schemeName || fund.displayName || fund.name, stockId: fund.id, schemeCode: fund.amfiCode || fund.symbol }); }} />}
      {invest && <FundInvestModal fund={invest} portfolioName={portfolioName} onClose={() => setInvest(null)} />}
      {sipModal !== undefined && (
        <SipModal
          sip={sipModal?.sip_id ? sipModal : null}
          initialFund={sipModal?.stockId ? sipModal : null}
          onClose={() => setSipModal(undefined)}
        />
      )}
      {timeline && <TimelineModal sip={timeline} onClose={() => setTimeline(null)} />}
      {history && <HistoryModal sip={history} onClose={() => setHistory(null)} />}
      {sipDetails && <SipDetailsModal sip={sipDetails} onClose={() => setSipDetails(null)} />}
      <ConfirmDialog
        open={!!sipAction}
        title={sipAction?.type === "stop" ? "Stop this SIP?" : "Delete this SIP?"}
        description={sipAction?.type === "stop"
          ? `${sipAction.sip?.scheme_name || "This SIP"} will be marked STOPPED. Recorded instalments are retained.`
          : `${sipAction?.sip?.scheme_name || "This SIP"} has no recorded instalments and will be removed. This cannot be undone.`}
        confirmLabel={sipAction?.type === "stop" ? "Stop SIP" : "Delete SIP"}
        danger={sipAction?.type === "delete"}
        onCancel={() => setSipAction(null)}
        onConfirm={async () => {
          if (!sipAction) return;
          if (sipAction.type === "stop") await setSIPStatus(sipAction.sip.sip_id, "STOPPED");
          else await deleteSIP(sipAction.sip.sip_id);
          setSipAction(null);
        }}
      />
    </div>
  );
}
