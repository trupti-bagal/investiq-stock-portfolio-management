// Pure, dependency-free mirror of backend/sip_calculation.py for instant form
// previews. The backend remains authoritative; this only makes the calculator
// respond while the user is still filling in the SIP form.

const pad = (value) => String(value).padStart(2, "0");

const todayISO = () => {
  const now = new Date();
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
};

const monthOf = (value) => (value ? String(value).slice(0, 7) : "");

export function addMonth(month, delta = 1) {
  const [year, number] = String(month).slice(0, 7).split("-").map(Number);
  if (!year || !number) return "";
  const index = year * 12 + number - 1 + delta;
  return `${Math.floor(index / 12).toString().padStart(4, "0")}-${pad((index % 12) + 1)}`;
}

export function installmentDate(month, startDate) {
  const [year, number] = String(month).slice(0, 7).split("-").map(Number);
  if (!year || !number) return "";
  const rawDay = Number(String(startDate || "").slice(8, 10));
  const day = Number.isFinite(rawDay) && rawDay > 0 ? rawDay : 1;
  const lastDay = new Date(year, number, 0).getDate();
  return `${year}-${pad(number)}-${pad(Math.min(day, lastDay))}`;
}

function monthsThrough(startMonth, cutoff, { startDate, endDate } = {}) {
  if (!/^\d{4}-\d{2}$/.test(String(startMonth || ""))) return [];
  const endMonth = endDate ? monthOf(endDate) : "";
  let last = monthOf(cutoff);
  if (endMonth && endMonth < last) last = endMonth;
  if (last < startMonth) return [];
  const months = [];
  let cursor = startMonth;
  while (cursor <= last && months.length <= 1200) {
    const due = installmentDate(cursor, startDate);
    if (due <= String(cutoff).slice(0, 10) && (!endDate || due <= String(endDate).slice(0, 10))) {
      months.push(cursor);
    }
    cursor = addMonth(cursor);
  }
  return months;
}

export function sipPlan({ amount, startMonth, endDate, startDate } = {}) {
  const monthly = Number(amount) > 0 ? Number(amount) : 0;
  const start = monthOf(startMonth);
  const today = todayISO();
  const plannedCutoff = endDate ? String(endDate).slice(0, 10) : today;
  const planned = monthsThrough(start, plannedCutoff, { startDate, endDate });
  const elapsed = monthsThrough(start, today, { startDate, endDate });
  const money = (count) => Number((monthly * count).toFixed(2));
  return {
    monthlyAmount: monthly,
    startMonth: start,
    endDate: endDate ? String(endDate).slice(0, 10) : "",
    plannedInstallments: planned.length,
    plannedInvestment: money(planned.length),
    plannedEndDate: planned.length ? installmentDate(planned[planned.length - 1], startDate) : "",
    scheduledInstallments: elapsed.length,
    scheduledInvestment: money(elapsed.length),
    scheduledEndDate: elapsed.length ? installmentDate(elapsed[elapsed.length - 1], startDate) : "",
  };
}
