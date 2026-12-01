"""Pure SIP schedule and investment calculations.

This module has no database, network or Flask dependency. It is the single
source of truth for the numbers shown in the SIP dashboard and timeline:

* the automatic monthly schedule stops at the as-of date (today by default)
  and never passes the SIP end date;
* an explicitly selected end date defines the full planned SIP term, even when
  that end date is still in the future; without one the term is elapsed months
  through today/the as-of date;
* ``expected investment = scheduled months x monthly amount`` and
  ``planned investment = planned months x monthly amount``;
* ``actual invested`` only sums explicitly PAID instalments;
* ``units`` only come from PAID instalments that have an official NAV;
* valuation uses one latest official NAV on or before the as-of date.

Keeping this logic pure makes the exact examples in the final report testable
without a live AMFI request.
"""
from calendar import monthrange
from datetime import date
from decimal import Decimal, ROUND_HALF_UP

MONEY = Decimal("0.01")
UNITS = Decimal("0.0001")
NAV = Decimal("0.000001")


def parse_date(value):
    """Return a date from a date object or ISO date string."""
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value)[:10])


def month_key(value):
    return parse_date(value).strftime("%Y-%m")


def add_month(month, delta=1):
    year, number = (int(part) for part in str(month)[:7].split("-"))
    index = year * 12 + number - 1 + delta
    return f"{index // 12:04d}-{index % 12 + 1:02d}"


def installment_date(month, start_date):
    """Configured SIP day, clamped to the last day of shorter months."""
    year, number = (int(part) for part in str(month)[:7].split("-"))
    day = min(parse_date(start_date).day, monthrange(year, number)[1])
    return date(year, number, day).isoformat()


def _months_through(start_date, cutoff, end_date=None):
    """Months whose configured instalment day is due by both cutoffs."""
    start = month_key(start_date)
    last = month_key(cutoff)
    if end_date:
        end = month_key(end_date)
        if end < last:
            last = end
    if last < start:
        return []
    cutoff_date = parse_date(cutoff)
    end_date_value = parse_date(end_date) if end_date else None
    months = []
    cursor = start
    while cursor <= last:
        due = parse_date(installment_date(cursor, start_date))
        if due <= cutoff_date and (end_date_value is None or due <= end_date_value):
            months.append(cursor)
        cursor = add_month(cursor)
        if len(months) > 1200:  # defensive stop: 100 years of monthly rows
            break
    return months


def month_sequence(start_date, end_date=None, as_of=None):
    """Elapsed months from the start date, never future or past the end date."""
    today = date.today()
    cutoff = parse_date(as_of) if as_of else today
    if cutoff > today:
        cutoff = today
    return _months_through(start_date, cutoff, end_date)


def planned_month_sequence(start_date, end_date=None, as_of=None):
    """Full selected term; an explicit end date may legitimately be in future."""
    cutoff = (parse_date(end_date) if end_date else
              (parse_date(as_of) if as_of else date.today()))
    if not end_date and cutoff > date.today():
        cutoff = date.today()
    return _months_through(start_date, cutoff, end_date)


def _decimal(value, default=0):
    if value is None or value == "":
        return Decimal(str(default))
    return Decimal(str(value))


def _money(value):
    return float(_decimal(value).quantize(MONEY, rounding=ROUND_HALF_UP))


def _units(value):
    return float(_decimal(value).quantize(UNITS, rounding=ROUND_HALF_UP))


def summarize(monthly_amount, start_date, end_date=None, as_of=None,
              month_rows=None, latest_nav=None, latest_nav_date=None,
              latest_nav_source=None):
    """Calculate every expected-vs-actual metric from timeline month rows."""
    months = month_sequence(start_date, end_date, as_of)
    planned_months = planned_month_sequence(start_date, end_date, as_of)
    by_month = {str(row.get("month"))[:7]: row
                for row in (month_rows or []) if row.get("month")}

    paid = skipped = failed = pending = unpaid = upcoming = 0
    pending_nav_months = set()
    actual = Decimal("0")
    total_units = Decimal("0")
    monthly = _decimal(monthly_amount)

    for month in months:
        row = by_month.get(month) or {}
        status = str(row.get("status") or "UNPAID").upper()
        if status == "PAID":
            paid += 1
            actual += _decimal(row.get("amount") if row.get("amount") is not None else monthly)
            if row.get("nav") is not None:
                total_units += _decimal(row.get("units"), 0)
        elif status == "SKIPPED":
            skipped += 1
        elif status == "FAILED":
            failed += 1
        elif status == "PENDING":
            pending += 1
        elif status == "UPCOMING":
            upcoming += 1
        else:
            unpaid += 1
        if (str(row.get("navStatus") or "").upper() == "PENDING_NAV"
                or (row.get("nav") is None and status in ("PENDING", "FAILED"))):
            pending_nav_months.add(month)

    expected = monthly * len(months)
    difference = expected - actual
    remaining = difference if difference > 0 else Decimal("0")
    overpaid = -difference if difference < 0 else Decimal("0")

    nav_value = _decimal(latest_nav) if latest_nav is not None else None
    # Valuation is only meaningful when a confirmed instalment produced real
    # units. Pending, skipped, failed or NAV-less months never create a value.
    valuation_complete = nav_value is not None and paid > 0 and total_units > 0
    current_value = (_money(total_units * nav_value) if valuation_complete else None)
    profit_loss = (Decimal(str(current_value)) - actual
                   if current_value is not None else None)
    return_pct = (float((profit_loss / actual * Decimal("100")).quantize(
        MONEY, rounding=ROUND_HALF_UP))
        if profit_loss is not None and actual > 0 else None)

    as_of_date = (parse_date(as_of) if as_of else date.today())
    if as_of_date > date.today():
        as_of_date = date.today()

    return {
        "asOfDate": as_of_date.isoformat(),
        "scheduledInstallments": len(months),
        "expectedInstallments": len(months),
        "expectedInvestment": _money(expected),
        "expectedTotalInvestment": _money(expected),
        "plannedInstallments": len(planned_months),
        "plannedInvestment": _money(monthly * len(planned_months)),
        "plannedTotalInstallments": len(planned_months),
        "plannedTotalInvestment": _money(monthly * len(planned_months)),
        "paidInstallments": paid,
        "actualInvested": _money(actual),
        "amountPaid": _money(actual),
        "totalSipInvestment": _money(actual),
        "expectedMinusPaid": _money(difference),
        "pendingAmount": _money(remaining),
        "remainingUnpaidAmount": _money(remaining),
        "overpaidAmount": _money(overpaid),
        "unpaidInstallments": unpaid,
        "unpaidAmount": _money(monthly * unpaid),
        "skippedInstallments": skipped,
        "skippedAmount": _money(monthly * skipped),
        "failedInstallments": failed,
        "failedAmount": _money(monthly * failed),
        "pendingInstallments": pending,
        "pendingNavInstallments": len(pending_nav_months),
        "upcomingInstallments": upcoming,
        "totalUnits": _units(total_units),
        "accumulatedUnits": _units(total_units),
        "latestNav": float(nav_value) if nav_value is not None else None,
        "latestNavDate": str(latest_nav_date)[:10] if latest_nav_date else None,
        "navSource": latest_nav_source,
        "currentValue": current_value,
        "profitLoss": _money(profit_loss) if profit_loss is not None else None,
        "returns": _money(profit_loss) if profit_loss is not None else None,
        "returnPercentage": return_pct,
        "returnsPct": return_pct,
        "valuationPending": not valuation_complete,
        "valuationComplete": valuation_complete,
    }
