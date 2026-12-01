const asNumber = (value) => {
  if (value == null || value === "") return null;
  const n = Number(value);
  return Number.isFinite(n) ? n : null;
};

export function assetView(asset = {}) {
  const price = asNumber(asset.price ?? asset.current_price ?? asset.manual_price);
  const nav = asNumber(asset.referenceNav ?? asset.reference_nav ?? asset.official_nav);
  const priceDate = asset.priceDate ?? asset.price_date ?? asset.valuation_date ?? asset.manual_price_date ?? null;
  const navDate = asset.referenceNavDate ?? asset.reference_nav_date ?? asset.official_nav_date ?? null;
  return {
    id: asset.id ?? asset.stock_id ?? null,
    name: asset.displayName ?? asset.name ?? asset.company_name ?? asset.schemeName ?? asset.scheme_name ?? asset.symbol ?? "Unnamed asset",
    symbol: asset.symbol ?? null,
    amfiCode: asset.amfiCode ?? asset.amfi_code ?? null,
    category: asset.category ?? asset.asset_category ?? "Asset",
    exchange: asset.exchange ?? asset.exchangeName ?? null,
    amc: asset.fundHouse ?? asset.amcName ?? asset.amc_name ?? asset.industryName ?? asset.industry ?? null,
    sector: asset.sector ?? null,
    industry: asset.industry ?? asset.industryName ?? null,
    schemeCategory: asset.schemeCategory ?? asset.scheme_category ?? null,
    schemeSubcategory: asset.schemeSubcategory ?? asset.scheme_subcategory ?? null,
    schemePlan: asset.schemePlan ?? asset.scheme_plan ?? null,
    schemeOption: asset.schemeOption ?? asset.scheme_option ?? null,
    price,
    priceDate,
    nav,
    navDate,
    navSource: asset.referenceSource ?? asset.reference_source ?? "AMFI",
    priceSource: asset.priceSource ?? asset.price_source ?? "NOT_UPDATED",
    isInvestable: (asset.isInvestable ?? asset.is_investable) !== false,
    raw: asset,
  };
}

export const fmtMoney = (value, digits = 2) => {
  const n = asNumber(value);
  return n == null ? "—" : `₹${n.toLocaleString("en-IN", { maximumFractionDigits: digits })}`;
};

let activeDateFormat = "YYYY-MM-DD";

export function setDateFormatPreference(format) {
  activeDateFormat = ["YYYY-MM-DD", "DD/MM/YYYY", "MM/DD/YYYY", "DD MMM YYYY"].includes(format)
    ? format
    : "YYYY-MM-DD";
}

export const fmtDate = (value) => {
  if (!value) return "—";
  const text = String(value);
  const match = text.match(/^(\d{4})-(\d{2})-(\d{2})/);
  if (!match) return text.slice(0, 10);
  const [, year, month, day] = match;
  if (activeDateFormat === "DD/MM/YYYY") return `${day}/${month}/${year}`;
  if (activeDateFormat === "MM/DD/YYYY") return `${month}/${day}/${year}`;
  if (activeDateFormat === "DD MMM YYYY") {
    const monthName = new Date(Number(year), Number(month) - 1, 1).toLocaleString("en", { month: "short" });
    return `${day} ${monthName} ${year}`;
  }
  return `${year}-${month}-${day}`;
};

export const sourceLabel = (source) => ({
  MANUAL: "Manually Updated",
  NOT_UPDATED: "Not Updated",
  UNAVAILABLE: "Not Updated",
  UNKNOWN: "Not Updated",
}[String(source || "").toUpperCase()] || "Not Updated");

export const secondaryCode = (asset) => {
  const a = assetView(asset);
  if (a.amfiCode) return `AMFI ${a.amfiCode}`;
  return a.symbol || "—";
};

export const displayName = (asset) => assetView(asset).name;

export const priceLine = (asset) => {
  const a = assetView(asset);
  if (a.price == null) return "Not Updated";
  return `${fmtMoney(a.price, 4)} · ${fmtDate(a.priceDate)}`;
};

export const navLine = (asset) => {
  const a = assetView(asset);
  if (a.nav == null) return "NAV unavailable";
  return `${fmtMoney(a.nav, 4)} · ${fmtDate(a.navDate)}`;
};
