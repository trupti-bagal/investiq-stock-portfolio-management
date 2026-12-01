import { createContext, useContext, useState, useEffect, useCallback, useMemo, useRef } from "react";
import { useAuth } from "./AuthContext";
import { get, post, put, del } from "../api";
import { setDateFormatPreference } from "../utils/assets";

const AppContext = createContext(null);

const DEFAULT_DISPLAY = { compactTables: false, highContrast: false, reduceMotion: false };

// LIGHT is the only fallback. Legacy SYSTEM values are deliberately mapped to
// LIGHT so the operating system can never override the saved choice.
function normalizeTheme(value) {
  return String(value || "").toUpperCase() === "DARK" ? "DARK" : "LIGHT";
}

function initialPreferences() {
  const fallback = {
    theme: "LIGHT",
    currency: "INR",
    dateFormat: "YYYY-MM-DD",
    defaultPortfolioId: null,
    display: { ...DEFAULT_DISPLAY },
  };
  try {
    const raw = localStorage.getItem("investiq_theme");
    const stored = JSON.parse(localStorage.getItem("investiq_preferences") || "null");
    if (stored && typeof stored === "object") {
      return {
        ...fallback,
        ...stored,
        theme: normalizeTheme(stored.theme || raw),
        display: { ...DEFAULT_DISPLAY, ...(stored.display || {}) },
      };
    }
    return { ...fallback, theme: normalizeTheme(raw) };
  } catch {
    return fallback;
  }
}

function inferNotificationCategory(message, type) {
  if (type === "error") return "security";
  const text = String(message || "").toLowerCase();
  if (/password|signed out|session|account|security/.test(text)) return "security";
  if (/sip|instalment/.test(text)) return "sip";
  if (/goal/.test(text)) return "goal";
  if (/price|nav|valuation/.test(text)) return "price";
  if (/bought|sold|trade|transaction/.test(text)) return "trade";
  return "general";
}

// Enriched SIP responses may use camelCase or snake_case depending on the
// endpoint. Read both without ever falling back to a planned amount.
function pick(source, ...keys) {
  for (const key of keys) {
    const value = source?.[key];
    if (value != null && value !== "") return value;
  }
  return null;
}

function numeric(value) {
  if (value == null || value === "" || Number.isNaN(Number(value))) return 0;
  return Number(value);
}

function mapStock(s) {
  // Never fall back to average cost, seeded values or simulated prices.
  const price = s.price != null ? Number(s.price) : null;
  const source = s.priceSource || s.price_source || "NOT_UPDATED";
  return {
    id: s.stock_id ?? s.id,
    symbol: s.symbol,
    name: s.company_name || s.name,
    displayName: s.displayName || s.company_name || s.name || s.symbol,
    displaySector: s.displaySector || s.sector,
    sector: s.sector,
    industry: s.industry || s.industryName,
    category: s.asset_category || s.category || "Equity",
    exchange: s.exchange || s.exchangeName,
    exchanges: [s.exchange || s.exchangeName],
    price,
    priceDisplay: s.priceDisplay || (price == null ? "Not Updated" : `₹${price.toLocaleString("en-IN")}`),
    priceSource: source,
    referenceNav: s.referenceNav != null ? Number(s.referenceNav) : null,
    referenceNavDate: s.referenceNavDate || null,
    referenceSource: s.referenceSource || null,
    amfiCode: s.amfiCode || s.amfi_code || null,
    schemeName: s.schemeName || s.scheme_name || null,
    amcName: s.amcName || s.amc_name || s.industry || null,
    fundHouse: s.fundHouse || null,
    schemePlan: s.schemePlan || s.scheme_plan || null,
    schemeOption: s.schemeOption || s.scheme_option || null,
    schemeType: s.schemeType || s.scheme_type || null,
    schemeCategory: s.schemeCategory || s.scheme_category || null,
    schemeSubcategory: s.schemeSubcategory || s.scheme_subcategory || null,
    benchmark: s.benchmark || null,
    change: Number(s.change || 0),
    changePct: Number(s.changePct || 0),
    high: price,
    low: price,
    marketCap: "—",
    pe: null,
    volume: "—",
    unit: "per unit",
    underlying: null,
    lastUpdated: s.valuation_date || s.last_updated || s.lastUpdated,
    isCustom: !!(s.is_custom ?? s.isCustom),
    createdByInvestorId: s.createdByInvestorId ?? s.created_by_investor_id ?? null,
    isInvestable: (s.is_investable ?? s.isInvestable) !== false,
  };
}

function mergeStocks(prev, incoming) {
  const map = new Map(prev.map((s) => [s.id, s]));
  incoming.forEach((s) => map.set(s.id, s));
  return [...map.values()];
}

export function AppProvider({ children }) {
  const { user } = useAuth();
  const [notification, setNotification] = useState(null);
  const toastTimer = useRef(null);
  const [preferences, setPreferences] = useState(initialPreferences);
  const [notificationPrefs, setNotificationPrefs] = useState(null);
  const notificationPrefsRef = useRef(null);
  const [portfolios, setPortfolios] = useState([]);
  const [currentPortfolioId, setCurrentPortfolioId] = useState(null);
  const [stocks, setStocks] = useState([]);
  const stocksRef = useRef([]);
  const [holdings, setHoldings] = useState([]);
  const [transactions, setTransactions] = useState([]);
  const [watchlist, setWatchlist] = useState([]);
  const [sips, setSips] = useState([]);
  const [goals, setGoals] = useState([]);
  const [dividends, setDividends] = useState([]);
  const [summary, setSummary] = useState(null);
  const [extras, setExtras] = useState({ dividends: null, sips: null });
  const [loading, setLoading] = useState(true);
  const [dataVersion, setDataVersion] = useState(0);
  const bumpDataVersion = useCallback(() => setDataVersion((v) => v + 1), []);

  useEffect(() => { stocksRef.current = stocks; }, [stocks]);
  useEffect(() => { notificationPrefsRef.current = notificationPrefs; }, [notificationPrefs]);
  useEffect(() => () => { if (toastTimer.current) clearTimeout(toastTimer.current); }, []);

  useEffect(() => {
    const root = document.documentElement;
    const theme = normalizeTheme(preferences.theme);
    root.dataset.theme = theme.toLowerCase();
    root.dataset.themeChoice = theme;
  }, [preferences.theme]);

  useEffect(() => {
    const root = document.documentElement;
    const display = preferences.display || DEFAULT_DISPLAY;
    root.classList.toggle("compact-tables", !!display.compactTables);
    root.classList.toggle("high-contrast", !!display.highContrast);
    root.classList.toggle("reduce-motion", !!display.reduceMotion);
    const theme = normalizeTheme(preferences.theme);
    localStorage.setItem("investiq_theme", theme);
    localStorage.setItem("investiq_preferences", JSON.stringify({ ...preferences, theme }));
    setDateFormatPreference(preferences.dateFormat);
  }, [preferences]);

  useEffect(() => {
    if (!user) return;
    let alive = true;
    get("/settings/preferences").then((data) => {
      if (alive && data) {
        setPreferences((prev) => ({
          ...prev,
          theme: normalizeTheme(data.theme || prev.theme),
          currency: data.currency || "INR",
          dateFormat: data.dateFormat || "YYYY-MM-DD",
          defaultPortfolioId: data.defaultPortfolioId ?? null,
          display: { ...DEFAULT_DISPLAY, ...(data.display || {}) },
        }));
      }
    }).catch(() => { /* local preferences remain usable when offline */ });
    get("/settings/notifications").then((data) => {
      if (alive && Array.isArray(data.events)) {
        setNotificationPrefs(Object.fromEntries(data.events.map((event) => [event.type, !!event.enabled])));
      }
    }).catch(() => { /* default: show every in-app message */ });
    return () => { alive = false; };
  }, [user]);

  const showNotification = useCallback((msg, type = "success", category = null) => {
    if (type !== "error") {
      const prefs = notificationPrefsRef.current;
      const key = category || inferNotificationCategory(msg, type);
      if (prefs && key !== "general" && prefs[key] === false) return;
    }
    if (toastTimer.current) clearTimeout(toastTimer.current);
    setNotification({ msg, type });
    toastTimer.current = setTimeout(() => setNotification(null), 3500);
  }, []);

  const savePreferences = useCallback(async (patch) => {
    const next = {
      ...preferences,
      ...patch,
      display: { ...(preferences.display || DEFAULT_DISPLAY), ...(patch.display || {}) },
    };
    if (patch.theme) next.theme = normalizeTheme(patch.theme);
    // Apply locally first so the choice is visible immediately; roll back if
    // the server rejects it.
    setPreferences(next);
    try {
      const saved = await put("/settings/preferences", next);
      const confirmed = {
        theme: normalizeTheme(saved.theme), currency: saved.currency, dateFormat: saved.dateFormat,
        defaultPortfolioId: saved.defaultPortfolioId ?? null,
        display: { ...DEFAULT_DISPLAY, ...(saved.display || {}) },
      };
      setPreferences(confirmed);
      showNotification("Preferences saved", "success", "security");
      return { ...saved, ...confirmed };
    } catch (error) {
      setPreferences(preferences);
      throw error;
    }
  }, [preferences, showNotification]);

  const saveNotificationPreferences = useCallback(async (events) => {
    const saved = await put("/settings/notifications", { events });
    const map = Object.fromEntries((saved.events || []).map((event) => [event.type, !!event.enabled]));
    setNotificationPrefs(map);
    showNotification("Notification preferences saved", "success", "security");
    return saved;
  }, [showNotification]);

  const creatingRef = useRef(false);
  const loadPortfolios = useCallback(async () => {
    if (!user) return;
    const data = await get("/portfolios");
    let list = data.portfolios || [];
    if (list.length === 0 && !creatingRef.current) {
      creatingRef.current = true;
      try {
        await post("/portfolios", { portfolio_name: "My Portfolio", description: "Default portfolio" });
      } catch { /* ignore */ }
      creatingRef.current = false;
      list = (await get("/portfolios")).portfolios || [];
    }
    setPortfolios(list);
    if (list.length && !currentPortfolioId) {
      const preferred = list.find((p) => p.portfolio_id === preferences.defaultPortfolioId);
      setCurrentPortfolioId((preferred || list[0]).portfolio_id);
    }
  }, [user, currentPortfolioId, preferences.defaultPortfolioId]);

  useEffect(() => {
    if (!preferences.defaultPortfolioId || !portfolios.length) return;
    if (portfolios.some((p) => p.portfolio_id === preferences.defaultPortfolioId)) {
      setCurrentPortfolioId(preferences.defaultPortfolioId);
    }
  }, [preferences.defaultPortfolioId, portfolios]);

  const loadStocks = useCallback(async () => {
    // The full catalogue has 17,000+ instruments: only load a small, useful
    // subset here. Search pages use searchAssets() with server-side paging.
    const data = await get("/stocks?page=1&pageSize=100");
    setStocks((prev) => mergeStocks(prev, (data.stocks || []).map(mapStock)));
    return data;
  }, []);

  const searchAssets = useCallback(async (params = {}) => {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => { if (v !== "" && v != null) qs.set(k, v); });
    const data = await get(`/stocks?${qs.toString()}`);
    return { ...data, stocks: (data.stocks || []).map(mapStock) };
  }, []);

  const fetchStock = useCallback(async (id) => {
    const cached = stocksRef.current.find((s) => s.id === id);
    if (cached) return cached;
    const data = await get(`/stocks/${id}`);
    const mapped = mapStock(data.stock);
    setStocks((prev) => mergeStocks(prev, [mapped]));
    return mapped;
  }, []);

  const loadHoldings = useCallback(async () => {
    if (!currentPortfolioId) return;
    const data = await get(`/portfolios/${currentPortfolioId}`);
    const list = data.holdings || [];
    setHoldings(list);
    setSummary(data.summary || null);
    setExtras({ dividends: data.dividends || null, sips: data.sips || null });
    const missing = [...new Set(list.map((h) => h.stock_id))]
      .filter((id) => !stocksRef.current.some((s) => s.id === id));
    if (missing.length) {
      const found = await Promise.all(missing.map((id) => get(`/stocks/${id}`).then((d) => mapStock(d.stock)).catch(() => null)));
      const valid = found.filter(Boolean);
      if (valid.length) setStocks((prev) => mergeStocks(prev, valid));
    }
  }, [currentPortfolioId]);

  const loadTransactions = useCallback(async () => {
    if (!currentPortfolioId) return;
    const data = await get(`/transactions?portfolio_id=${currentPortfolioId}`);
    setTransactions(data.transactions || []);
  }, [currentPortfolioId]);

  const loadWatchlist = useCallback(async () => {
    if (!user) return;
    const data = await get("/watchlist");
    setWatchlist(data.watchlist || []);
    const missing = (data.watchlist || [])
      .map((w) => w.stock_id)
      .filter((id) => !stocksRef.current.some((s) => s.id === id));
    if (missing.length) {
      const found = await Promise.all(missing.map((id) => get(`/stocks/${id}`).then((d) => mapStock(d.stock)).catch(() => null)));
      const valid = found.filter(Boolean);
      if (valid.length) setStocks((prev) => mergeStocks(prev, valid));
    }
  }, [user]);

  const loadDividends = useCallback(async () => {
    if (!currentPortfolioId) { setDividends([]); return; }
    const data = await get(`/dividends?portfolio_id=${currentPortfolioId}`);
    setDividends((data.dividends || []).map((d) => ({
      id: d.dividend_id,
      stock_id: d.stock_id,
      portfolio_id: d.portfolio_id,
      symbol: d.symbol,
      name: d.company_name,
      perShare: Number(d.dividend_per_share),
      quantity: Number(d.eligible_shares),
      amount: Number(d.dividend_amount),
      dividendType: d.dividend_type || "DIVIDEND",
      notes: d.notes || "",
      date: typeof d.payment_date === "string" ? d.payment_date.slice(0, 10) : d.payment_date,
    })));
  }, [currentPortfolioId]);

  const loadGoals = useCallback(async () => {
    if (!user) return;
    const data = await get("/goals");
    setGoals(data.goals || []);
  }, [user]);

  const loadSips = useCallback(async () => {
    if (!user) return;
    const data = await get("/sips");
    setSips(data.sips || []);
  }, [user]);

  useEffect(() => {
    if (!user) { setLoading(false); return; }
    setLoading(true);
    Promise.all([loadPortfolios(), loadStocks(), loadWatchlist(), loadGoals(), loadSips()])
      .catch((e) => showNotification(e.message, "error"))
      .finally(() => setLoading(false));
  }, [user, loadPortfolios, loadStocks, loadWatchlist, loadGoals, loadSips, showNotification]);

  useEffect(() => {
    if (currentPortfolioId) {
      loadHoldings().catch((e) => showNotification(e.message, "error"));
      loadTransactions().catch((e) => showNotification(e.message, "error"));
      loadDividends().catch((e) => showNotification(e.message, "error"));
    }
  }, [currentPortfolioId, loadHoldings, loadTransactions, loadDividends, showNotification]);

  const getStockById = useCallback((id) => stocks.find((s) => s.id === id), [stocks]);

  const portfolioMetrics = useCallback(() => {
    let totalInvested = 0, pricedInvested = 0, currentValue = 0, unavailable = 0, pricedCount = 0;
    holdings.forEach((h) => {
      const quantity = Number(h.quantity);
      const average = Number(h.average_buy_price);
      const price = h.current_price != null ? Number(h.current_price) : null;
      totalInvested += average * quantity;
      if (price == null) {
        unavailable += 1;
      } else {
        pricedCount += 1;
        pricedInvested += average * quantity;
        currentValue += price * quantity;
      }
    });
    const hasPrices = pricedCount > 0;
    const profitLoss = hasPrices ? currentValue - pricedInvested : null;
    return {
      totalInvested,
      pricedInvested,
      currentValue: hasPrices ? currentValue : null,
      profitLoss,
      returns: hasPrices && pricedInvested > 0 ? (profitLoss / pricedInvested) * 100 : null,
      unavailablePrices: unavailable,
      valuationComplete: !unavailable,
      realizedPnl: summary ? Number(summary.realized_pnl || 0) : 0,
      dividendIncome: summary ? Number(summary.dividend_income || 0) : 0,
    };
  }, [holdings, summary]);

  // Simplified, read-only SIP view. Only amounts actually paid are treated as
  // invested; pending, skipped and failed instalments are excluded by the
  // backend fields used here. This never feeds into portfolioMetrics().
  const sipSummary = useMemo(() => {
    const plans = Array.isArray(sips) ? sips : [];
    const statuses = plans.map((s) => String(pick(s, "sipStatus", "status") || "").toUpperCase());
    const activeSips = statuses.filter((status) => status === "ACTIVE").length;
    const pausedSips = statuses.filter((status) => status === "PAUSED").length;
    const overallStatus = activeSips ? "ACTIVE" : pausedSips ? "PAUSED" : plans.length ? "STOPPED" : "NONE";

    let totalSipInvestment = 0;
    let amountPaid = 0;
    let accumulatedUnits = null;
    let currentValue = null;
    let profitLoss = null;
    plans.forEach((s) => {
      const paid = pick(s, "amountPaid", "amount_paid");
      const invested = pick(s, "totalInvested", "total_invested");
      const recorded = paid != null ? numeric(paid) : invested != null ? numeric(invested) : 0;
      totalSipInvestment += recorded;
      amountPaid += paid != null ? numeric(paid) : recorded;

      const units = pick(s, "accumulatedUnits", "accumulated_units", "units");
      if (units != null) accumulatedUnits = (accumulatedUnits || 0) + numeric(units);

      const value = pick(s, "currentValue", "current_value");
      if (value != null) currentValue = (currentValue || 0) + numeric(value);

      const pnl = pick(s, "profitLoss", "profit_loss", "returns");
      if (pnl != null) profitLoss = (profitLoss || 0) + numeric(pnl);
    });

    const reportedReturns = plans
      .map((s) => pick(s, "returnPercentage", "returnsPct", "return_percentage", "returns_pct"))
      .filter((value) => value != null)
      .map(numeric);
    const averageReportedReturn = reportedReturns.length
      ? reportedReturns.reduce((a, v) => a + v, 0) / reportedReturns.length
      : null;
    const returnPercentage = profitLoss != null && amountPaid > 0
      ? (profitLoss / amountPaid) * 100
      : averageReportedReturn;

    const nextDates = plans
      .filter((_, index) => statuses[index] === "ACTIVE" || statuses[index] === "PAUSED")
      .map((s) => pick(s, "nextInstalmentDate", "next_instalment_date"))
      .filter((date) => date != null)
      .map((date) => String(date).slice(0, 10))
      .filter(Boolean)
      .sort();

    const sumField = (...keys) => plans.reduce((sum, s) => sum + numeric(pick(s, ...keys)), 0);
    const datedPlans = plans
      .map((s) => ({ s, date: pick(s, "latestNavDate", "latest_nav_date") }))
      .filter((entry) => entry.date != null && String(entry.date).trim() !== "")
      .sort((a, b) => String(b.date).localeCompare(String(a.date)));
    const navPlan = datedPlans.find((entry) => pick(entry.s, "latestNav", "latest_nav") != null) || datedPlans[0];

    return {
      planCount: plans.length,
      activeSips,
      pausedSips,
      overallStatus,
      totalSipInvestment,
      amountPaid,
      accumulatedUnits,
      currentValue,
      profitLoss,
      returnPercentage,
      nextInstalmentDate: nextDates[0] || null,
      pendingInstallments: sumField("pendingInstallments", "pending_installments"),
      failedInstallments: sumField("failedInstallments", "failed_installments"),
      skippedInstallments: sumField("skippedInstallments", "skipped_installments"),
      upcomingInstallments: sumField("upcomingInstallments", "upcoming_installments"),
      paidInstallments: sumField("paidInstallments", "paid_installments"),
      scheduledInstallments: sumField("scheduledInstallments", "scheduled_installments"),
      expectedInvestment: sumField("expectedInvestment", "expected_investment"),
      actualInvested: sumField("actualInvested", "actual_invested"),
      pendingAmount: sumField("pendingAmount", "pending_amount"),
      totalUnits: sumField("totalUnits", "total_units"),
      valuationPending: plans.filter((s) => !!pick(s, "valuationPending", "valuation_pending")).length,
      latestNav: navPlan ? pick(navPlan.s, "latestNav", "latest_nav") : null,
      latestNavDate: navPlan ? String(navPlan.date).slice(0, 10) : null,
      navSource: navPlan ? pick(navPlan.s, "navSource", "nav_source") : null,
    };
  }, [sips]);

  const withError = (fn, successMsg) => async (...args) => {
    try {
      const result = await fn(...args);
      if (successMsg) showNotification(successMsg(...args, result));
      return { success: true, ...result };
    } catch (e) {
      showNotification(e.message, "error");
      return { success: false, message: e.message };
    }
  };

  const trade = useCallback(async (type, stockId, quantity, price, date, extras = {}) => {
    if (!currentPortfolioId) return { success: false, message: "No portfolio selected" };
    const body = {
      portfolio_id: currentPortfolioId,
      stock_id: stockId,
      transaction_type: type,
      quantity,
      price_per_share: price,
      brokerage: Number(extras.brokerage) || 0,
      notes: extras.notes || null,
      reference: extras.reference || null,
    };
    if (date) body.transaction_date = date;
    try {
      const res = await post("/transactions", body);
      await Promise.all([loadHoldings(), loadTransactions()]);
      bumpDataVersion();
      const symbol = getStockById(stockId)?.symbol || `#${stockId}`;
      showNotification(`✅ ${type === "BUY" ? "Bought" : "Sold"} ${quantity} units of ${symbol}`);
      return { ...res, success: true };
    } catch (e) {
      showNotification(e.message, "error");
      return { success: false, message: e.message };
    }
  }, [currentPortfolioId, loadHoldings, loadTransactions, getStockById, showNotification, bumpDataVersion]);

  const buyStock = useCallback((stockId, quantity, price, date, extras) =>
    trade("BUY", stockId, quantity, price, date, extras), [trade]);
  const sellStock = useCallback((stockId, quantity, price, date, extras) =>
    trade("SELL", stockId, quantity, price, date, extras), [trade]);

  const updatePrice = useCallback(withError(async (stockId, price, valuationDate) => {
    const valuation_date = valuationDate || new Date().toISOString().slice(0, 10);
    const res = await put("/prices", { stock_id: stockId, price, valuation_date });
    await loadHoldings();
    return { message: "Manually recorded price saved", latest: res.latest, entry: res.entry };
  }, (_stockId, _price, valuationDate) =>
    `Price saved for ${valuationDate || "today"} (Manually Updated)`),
  [loadHoldings, showNotification]);

  const fetchStockPriceHistory = useCallback(async (stockId, selectedDate) => {
    const query = selectedDate ? `?date=${encodeURIComponent(selectedDate)}` : "";
    return get(`/prices/history/${stockId}${query}`);
  }, []);

  const fetchPortfolioValuationHistory = useCallback(async () => {
    if (!currentPortfolioId) return { history: [] };
    return get(`/prices/portfolio/${currentPortfolioId}/history`);
  }, [currentPortfolioId]);

  // Part 2: server-calculated valuation from real trades and manual prices.
  const fetchValuation = useCallback(async (asOf) => {
    if (!currentPortfolioId) return null;
    const query = asOf ? `?as_of=${encodeURIComponent(asOf)}` : "";
    return get(`/valuation/portfolio/${currentPortfolioId}${query}`);
  }, [currentPortfolioId]);

  const fetchValuationHistory = useCallback(async () => {
    if (!currentPortfolioId) return { history: [] };
    return get(`/valuation/portfolio/${currentPortfolioId}/history`);
  }, [currentPortfolioId]);

  const fetchSipInstalments = useCallback(async (sipId) => {
    const data = await get(`/sips/${sipId}/instalments`);
    return data.instalments || [];
  }, []);

  const fetchSipTimeline = useCallback(async (sipId, asOfDate) => {
    const query = asOfDate ? `?asOfDate=${encodeURIComponent(asOfDate)}` : "";
    const data = await get(`/sips/${sipId}/timeline${query}`);
    return data.timeline || null;
  }, []);

  const lookupSipNav = useCallback(async (sipId, month) => {
    return get(`/sips/${sipId}/nav?month=${encodeURIComponent(month)}`);
  }, []);

  const setSipTimelineMonth = useCallback(withError(async (sipId, month, payload) => {
    const res = await post(`/sips/${sipId}/timeline/${month}`, payload);
    await Promise.all([loadSips(), loadTransactions(), loadHoldings()]);
    bumpDataVersion();
    return res;
  }, (_sipId, _month, payload) =>
    payload?.action === "TOGGLE" ? "Month status updated" : "SIP month saved"),
  [loadSips, loadTransactions, loadHoldings, bumpDataVersion, showNotification]);

  const correctSipTimelineMonth = useCallback(withError(async (sipId, month, payload) => {
    const res = await post(`/sips/${sipId}/timeline/${month}/correct`, payload);
    await Promise.all([loadSips(), loadTransactions(), loadHoldings()]);
    bumpDataVersion();
    return res;
  }, () => "Instalment corrected; original history retained"),
  [loadSips, loadTransactions, loadHoldings, bumpDataVersion, showNotification]);

  const fetchPopularFunds = useCallback(async () => get("/stocks/popular-mutual-funds"), []);

  const addDividend = useCallback(withError(async (payload) => {
    await post("/dividends", { ...payload, portfolio_id: currentPortfolioId });
    await Promise.all([loadDividends(), loadHoldings()]);
  }, () => "Dividend recorded"), [currentPortfolioId, loadDividends, loadHoldings, showNotification]);

  const updateDividend = useCallback(withError(async (id, payload) => {
    const res = await put(`/dividends/${id}`, payload);
    await Promise.all([loadDividends(), loadHoldings()]);
    return { data: res };
  }, () => "Dividend updated"), [loadDividends, loadHoldings, showNotification]);

  const deleteDividend = useCallback(withError(async (id) => {
    await del(`/dividends/${id}`);
    await Promise.all([loadDividends(), loadHoldings()]);
  }, () => "Dividend deleted"), [loadDividends, loadHoldings, showNotification]);

  const createCustomAsset = useCallback(withError(async (asset) => {
    const { price: _ignoredPrice, ...details } = asset || {};
    const res = await post("/stocks/custom", details);
    setStocks((prev) => mergeStocks(prev, [mapStock(res.stock)]));
    return res;
  }, (_asset, res) => res.created ? `Custom asset ${res.stock.symbol} added` : `${res.stock.symbol} already exists — using existing listing`), [showNotification]);

  const refreshAfterDeletion = useCallback(async () => {
    await Promise.all([
      loadHoldings(), loadTransactions(), loadDividends(),
      loadWatchlist(), loadGoals(), loadSips(),
    ]);
    bumpDataVersion();
  }, [loadHoldings, loadTransactions, loadDividends, loadWatchlist,
      loadGoals, loadSips, bumpDataVersion]);

  const previewTransactionDeletion = useCallback(
    async (transactionId) => get(`/transactions/${transactionId}/deletion-preview`), []);

  const deleteTransaction = useCallback(async (transactionId, reason) => {
    try {
      const res = await del(`/transactions/${transactionId}`, { reason });
      await refreshAfterDeletion();
      showNotification("Trade deleted from active history and records recalculated", "info");
      return { success: true, ...res };
    } catch (e) {
      showNotification(e.message, "error");
      return { success: false, message: e.message, data: e.data };
    }
  }, [refreshAfterDeletion, showNotification]);

  const previewAssetDeletion = useCallback(
    async (stockId) => get(`/stocks/${stockId}/deletion-preview`), []);

  const deleteCustomAsset = useCallback(async (stockId, reason) => {
    try {
      const res = await del(`/stocks/${stockId}`, { reason });
      setStocks((prev) => prev.filter((s) => s.id !== stockId));
      await refreshAfterDeletion();
      showNotification(`Custom asset ${res.symbol || ""} deleted`.trim(), "info");
      return { success: true, ...res };
    } catch (e) {
      showNotification(e.message, "error");
      return { success: false, message: e.message, data: e.data };
    }
  }, [refreshAfterDeletion, showNotification]);

  const toggleWatchlist = useCallback(async (stock) => {
    const exists = watchlist.some((w) => w.stock_id === stock.id);
    try {
      if (exists) {
        await del(`/watchlist/${stock.id}`);
        showNotification(`Removed ${stock.symbol} from watchlist`, "info");
      } else {
        await post("/watchlist", { stock_id: stock.id });
        showNotification(`Added ${stock.symbol} to watchlist`);
      }
      await loadWatchlist();
    } catch (e) { showNotification(e.message, "error"); }
  }, [watchlist, loadWatchlist, showNotification]);

  const isInWatchlist = useCallback((stockId) => watchlist.some((w) => w.stock_id === stockId), [watchlist]);

  const addGoal = useCallback(withError(async (goal) => {
    const res = await post("/goals", goal);
    setGoals((prev) => [res.goal, ...prev]);
  }, () => "Goal saved"), [showNotification]);
  const updateGoal = useCallback(withError(async (id, goal) => {
    const res = await put(`/goals/${id}`, goal);
    setGoals((prev) => prev.map((g) => (g.goal_id === id ? res.goal : g)));
  }, () => "Goal updated"), [showNotification]);
  const updateGoalSaved = useCallback(withError(async (id, amount) => {
    const res = await put(`/goals/${id}/saved`, { currentAmount: Number(amount) });
    setGoals((prev) => prev.map((g) => (g.goal_id === id ? res.goal : g)));
  }, () => "Saved amount updated"), [showNotification]);
  const deleteGoal = useCallback(withError(async (id) => {
    await del(`/goals/${id}`);
    setGoals((prev) => prev.filter((g) => g.goal_id !== id));
  }, () => "Goal deleted"), [showNotification]);

  const addSIP = useCallback(withError(async (payload) => {
    const res = await post("/sips", payload);
    setSips((prev) => [res.sip, ...prev]);
    return { sip: res.sip };
  }, () => "SIP created"), [showNotification]);
  const updateSIP = useCallback(withError(async (id, payload) => {
    const res = await put(`/sips/${id}`, payload);
    setSips((prev) => prev.map((s) => (s.sip_id === id ? res.sip : s)));
  }, () => "SIP updated"), [showNotification]);
  const setSIPStatus = useCallback(withError(async (id, status) => {
    await put(`/sips/${id}/status`, { status });
    setSips((prev) => prev.map((s) => (s.sip_id === id ? { ...s, status } : s)));
  }, (_id, status) => `SIP ${status.toLowerCase()}`), [showNotification]);
  const recordInstalment = useCallback(withError(async (id, payload) => {
    const res = await post(`/sips/${id}/instalment`, payload);
    setSips((prev) => prev.map((s) => (s.sip_id === id ? res.sip : s)));
    await Promise.all([loadTransactions(), loadHoldings()]);
    return { data: res };
  }, () => "Instalment recorded"), [loadTransactions, loadHoldings, showNotification]);
  const deleteSIP = useCallback(withError(async (id) => {
    await del(`/sips/${id}`);
    setSips((prev) => prev.filter((s) => s.sip_id !== id));
  }, () => "SIP deleted"), [showNotification]);

  return (
    <AppContext.Provider value={{
      user, portfolios, currentPortfolioId, setCurrentPortfolioId,
      stocks, holdings, transactions, watchlist, sips, sipSummary, dividends, goals, loading,
      dataVersion, bumpDataVersion,
      preferences, notificationPrefs, savePreferences, saveNotificationPreferences,
      notification, summary, extras, portfolioMetrics, buyStock, sellStock,
      toggleWatchlist, isInWatchlist, showNotification, getStockById,
      addDividend, updateDividend, deleteDividend, createCustomAsset, loadStocks,
      previewTransactionDeletion, deleteTransaction,
      previewAssetDeletion, deleteCustomAsset,
      searchAssets, fetchStock, updatePrice,
      fetchStockPriceHistory, fetchPortfolioValuationHistory,
      fetchValuation, fetchValuationHistory, fetchSipInstalments, fetchSipTimeline,
      lookupSipNav, setSipTimelineMonth, correctSipTimelineMonth, fetchPopularFunds,
      addGoal, updateGoal, updateGoalSaved, deleteGoal,
      addSIP, updateSIP, setSIPStatus, recordInstalment, deleteSIP,
    }}>
      {children}
    </AppContext.Provider>
  );
}

export function useApp() {
  const ctx = useContext(AppContext);
  if (!ctx) throw new Error("useApp must be used within AppProvider");
  return ctx;
}
