# from __future__ import annotations

# import calendar
# from datetime import date, timedelta
# from decimal import Decimal
# from enum import Enum

# from pydantic import BaseModel, ConfigDict

# from bond_engine.contracts import (
#     BondTermSheet,
#     BusinessDayConvention,
#     DayCountConvention,
# )
# from bond_engine.precision import (
#     FiniteDecimal,
#     INTERNAL_PRECISION,
#     parse_finite_decimal,
#     pricing_precision,
# )


# class CashFlowType(str, Enum):
#     COUPON = "COUPON"
#     REDEMPTION = "REDEMPTION"


# class CashFlowEvent(BaseModel):
#     model_config = ConfigDict(frozen=True, extra="forbid")

#     period_index: int
#     flow_type: CashFlowType
#     accrual_start: date
#     accrual_end: date
#     payment_date: date
#     day_count_fraction: FiniteDecimal
#     coupon_amount: FiniteDecimal
#     principal_amount: FiniteDecimal
#     total_cash_flow: FiniteDecimal


# def is_weekend(d: date) -> bool:
#     return d.weekday() >= 5  # 5 = Saturday, 6 = Sunday


# def adjust_business_day(
#     d: date,
#     convention: BusinessDayConvention = BusinessDayConvention.FOLLOWING,
# ) -> date:
#     """Adjust a date according to weekend business-day rules."""
#     if convention == BusinessDayConvention.NONE or not is_weekend(d):
#         return d

#     if convention == BusinessDayConvention.FOLLOWING:
#         cur = d
#         while is_weekend(cur):
#             cur += timedelta(days=1)
#         return cur

#     if convention == BusinessDayConvention.PRECEDING:
#         cur = d
#         while is_weekend(cur):
#             cur -= timedelta(days=1)
#         return cur

#     if convention == BusinessDayConvention.MODIFIED_FOLLOWING:
#         rolled = d
#         while is_weekend(rolled):
#             rolled += timedelta(days=1)
#         if rolled.month != d.month:
#             cur = d
#             while is_weekend(cur):
#                 cur -= timedelta(days=1)
#             return cur
#         return rolled

#     raise ValueError(f"Unsupported business day convention: {convention}")


# def add_months(d: date, months: int) -> date:
#     """Add `months` (positive or negative) to `d`, clamping day to month-end."""
#     total_months = (d.year * 12 + (d.month - 1)) + months
#     target_year, rem = divmod(total_months, 12)
#     target_month = rem + 1
#     last_day = calendar.monthrange(target_year, target_month)[1]
#     target_day = min(d.day, last_day)
#     return date(target_year, target_month, target_day)


# def _days_in_year(year: int) -> Decimal:
#     return Decimal("366") if calendar.isleap(year) else Decimal("365")


# def _act_act_fraction(start: date, end: date) -> Decimal:
#     """Compute ACT/ACT year fraction across one or more calendar years."""
#     if start == end:
#         return Decimal("0")
#     if start > end:
#         raise ValueError("accrual start date cannot be after accrual end date")

#     total = Decimal("0")
#     cur = start
#     while cur.year < end.year:
#         year_end = date(cur.year, 12, 31)
#         next_start = date(cur.year + 1, 1, 1)
#         days_in_segment = Decimal((year_end - cur).days + 1)
#         total += days_in_segment / _days_in_year(cur.year)
#         cur = next_start

#     days_in_final = Decimal((end - cur).days)
#     total += days_in_final / _days_in_year(cur.year)
#     return total


# def _thirty_360_days(start: date, end: date, eurobond: bool = False) -> Decimal:
#     """Compute 30/360 (US/Bond) or 30E/360 (Eurobond) day count numerator."""
#     if start == end:
#         return Decimal("0")
#     if start > end:
#         raise ValueError("accrual start date cannot be after accrual end date")

#     d1 = start.day
#     d2 = end.day
#     m1 = start.month
#     m2 = end.month
#     y1 = start.year
#     y2 = end.year

#     if eurobond:
#         if d1 == 31:
#             d1 = 30
#         if d2 == 31:
#             d2 = 30
#     else:
#         last_m1 = calendar.monthrange(y1, m1)[1]
#         last_m2 = calendar.monthrange(y2, m2)[1]
#         if m1 == 2 and d1 == last_m1 and m2 == 2 and d2 == last_m2:
#             d2 = 30
#         if m1 == 2 and d1 == last_m1:
#             d1 = 30
#         if d2 == 31 and d1 >= 30:
#             d2 = 30
#         if d1 == 31:
#             d1 = 30

#     days = (360 * (y2 - y1)) + (30 * (m2 - m1)) + (d2 - d1)
#     return Decimal(max(days, 0))


# def day_count_fraction(
#     start: date,
#     end: date,
#     convention: DayCountConvention,
# ) -> Decimal:
#     """Compute deterministic year fraction between `start` and `end`."""
#     if end < start:
#         raise ValueError(f"end date {end} cannot precede start date {start}")
#     if end == start:
#         return Decimal("0")

#     actual_days = Decimal((end - start).days)

#     with pricing_precision(INTERNAL_PRECISION):
#         if convention == DayCountConvention.ACT_360:
#             return actual_days / Decimal("360")
#         if convention == DayCountConvention.ACT_365F:
#             return actual_days / Decimal("365")
#         if convention == DayCountConvention.THIRTY_360:
#             return _thirty_360_days(start, end, eurobond=False) / Decimal("360")
#         if convention == DayCountConvention.THIRTY_E_360:
#             return _thirty_360_days(start, end, eurobond=True) / Decimal("360")
#         if convention == DayCountConvention.ACT_ACT:
#             return _act_act_fraction(start, end)

#     raise ValueError(f"Unsupported day count convention: {convention}")


# def _generate_unadjusted_dates(sheet: BondTermSheet) -> list[date]:
#     """Generate unadjusted coupon schedule dates from first_coupon_date to maturity_date."""
#     if 12 % sheet.frequency != 0:
#         raise ValueError(
#             f"Coupon frequency {sheet.frequency} must evenly divide 12 months for standard schedule"
#         )
#     step_months = 12 // sheet.frequency

#     dates: list[date] = []
#     cur = sheet.first_coupon_date
#     while cur < sheet.maturity_date:
#         dates.append(cur)
#         cur = add_months(cur, step_months)

#     if not dates or dates[-1] != sheet.maturity_date:
#         dates.append(sheet.maturity_date)

#     return dates


# def generate_cash_flow_schedule(
#     sheet: BondTermSheet,
#     include_settled_or_past: bool = False,
# ) -> list[CashFlowEvent]:
#     """Generate a deterministic cash-flow schedule for a bond term sheet."""
#     unadjusted_dates = _generate_unadjusted_dates(sheet)
#     freq_dec = parse_finite_decimal(sheet.frequency, "frequency")
#     notional = parse_finite_decimal(sheet.notional, "notional")
#     coupon_rate = parse_finite_decimal(sheet.coupon_rate, "coupon_rate")

#     events: list[CashFlowEvent] = []
#     prev_unadjusted = sheet.issue_date

#     with pricing_precision(INTERNAL_PRECISION):
#         for idx, unadj_end in enumerate(unadjusted_dates, start=1):
#             is_maturity = idx == len(unadjusted_dates)
#             payment_date = adjust_business_day(unadj_end, sheet.business_day_convention)
#             dcf = day_count_fraction(prev_unadjusted, unadj_end, sheet.day_count)

#             # Standard periodic coupon uses coupon_rate / frequency; stub periods scale proportionally
#             nominal_period_dcf = Decimal("1") / freq_dec
#             if dcf == nominal_period_dcf:
#                 coupon_amt = notional * coupon_rate / freq_dec
#             else:
#                 coupon_amt = notional * coupon_rate * dcf

#             principal_amt = notional if is_maturity else Decimal("0")
#             total_amt = coupon_amt + principal_amt
#             flow_type = CashFlowType.REDEMPTION if is_maturity else CashFlowType.COUPON

#             event = CashFlowEvent(
#                 period_index=idx,
#                 flow_type=flow_type,
#                 accrual_start=prev_unadjusted,
#                 accrual_end=unadj_end,
#                 payment_date=payment_date,
#                 day_count_fraction=dcf,
#                 coupon_amount=coupon_amt,
#                 principal_amount=principal_amt,
#                 total_cash_flow=total_amt,
#             )

#             if include_settled_or_past or payment_date > sheet.settlement_date:
#                 events.append(event)

#             prev_unadjusted = unadj_end

#     # Enforce strict chronological ordering of emitted events
#     for i in range(1, len(events)):
#         if events[i].payment_date < events[i - 1].payment_date:
#             raise ValueError(
#                 f"Non-monotonic payment dates in schedule for {sheet.bond_id}: "
#                 f"{events[i - 1].payment_date} -> {events[i].payment_date}"
#             )

#     return events

from __future__ import annotations

import calendar
from datetime import date, timedelta
from decimal import Decimal
from enum import Enum

from pydantic import BaseModel, ConfigDict

from bond_engine.contracts import (
    BondTermSheet,
    BusinessDayConvention,
    DayCountConvention,
)
from bond_engine.precision import (
    FiniteDecimal,
    INTERNAL_PRECISION,
    parse_finite_decimal,
    pricing_precision,
)


class CashFlowType(str, Enum):
    COUPON = "COUPON"
    REDEMPTION = "REDEMPTION"


class CashFlowEvent(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    period_index: int
    flow_type: CashFlowType
    accrual_start: date
    accrual_end: date
    payment_date: date
    day_count_fraction: FiniteDecimal
    coupon_amount: FiniteDecimal
    principal_amount: FiniteDecimal
    total_cash_flow: FiniteDecimal


def is_weekend(d: date) -> bool:
    return d.weekday() >= 5


def adjust_business_day(
    d: date,
    convention: BusinessDayConvention = BusinessDayConvention.FOLLOWING,
) -> date:
    if convention == BusinessDayConvention.NONE or not is_weekend(d):
        return d

    if convention == BusinessDayConvention.FOLLOWING:
        cur = d
        while is_weekend(cur):
            cur += timedelta(days=1)
        return cur

    if convention == BusinessDayConvention.PRECEDING:
        cur = d
        while is_weekend(cur):
            cur -= timedelta(days=1)
        return cur

    if convention == BusinessDayConvention.MODIFIED_FOLLOWING:
        rolled = d
        while is_weekend(rolled):
            rolled += timedelta(days=1)
        if rolled.month != d.month:
            cur = d
            while is_weekend(cur):
                cur -= timedelta(days=1)
            return cur
        return rolled

    raise ValueError(f"Unsupported business day convention: {convention}")


def add_months(d: date, months: int) -> date:
    total_months = (d.year * 12 + (d.month - 1)) + months
    target_year, rem = divmod(total_months, 12)
    target_month = rem + 1
    last_day = calendar.monthrange(target_year, target_month)[1]
    target_day = min(d.day, last_day)
    return date(target_year, target_month, target_day)


def _days_in_year(year: int) -> Decimal:
    return Decimal("366") if calendar.isleap(year) else Decimal("365")


def _act_act_fraction(start: date, end: date) -> Decimal:
    if start == end:
        return Decimal("0")
    if start > end:
        raise ValueError("accrual start date cannot be after accrual end date")

    total = Decimal("0")
    cur = start
    while cur.year < end.year:
        year_end = date(cur.year, 12, 31)
        next_start = date(cur.year + 1, 1, 1)
        days_in_segment = Decimal((year_end - cur).days + 1)
        total += days_in_segment / _days_in_year(cur.year)
        cur = next_start

    days_in_final = Decimal((end - cur).days)
    total += days_in_final / _days_in_year(cur.year)
    return total


def _thirty_360_days(start: date, end: date, eurobond: bool = False) -> Decimal:
    if start == end:
        return Decimal("0")
    if start > end:
        raise ValueError("accrual start date cannot be after accrual end date")

    d1, d2 = start.day, end.day
    m1, m2 = start.month, end.month
    y1, y2 = start.year, end.year

    if eurobond:
        if d1 == 31:
            d1 = 30
        if d2 == 31:
            d2 = 30
    else:
        last_m1 = calendar.monthrange(y1, m1)[1]
        last_m2 = calendar.monthrange(y2, m2)[1]
        if m1 == 2 and d1 == last_m1 and m2 == 2 and d2 == last_m2:
            d2 = 30
        if m1 == 2 and d1 == last_m1:
            d1 = 30
        if d2 == 31 and d1 >= 30:
            d2 = 30
        if d1 == 31:
            d1 = 30

    days = (360 * (y2 - y1)) + (30 * (m2 - m1)) + (d2 - d1)
    return Decimal(max(days, 0))


def day_count_fraction(
    start: date,
    end: date,
    convention: DayCountConvention,
) -> Decimal:
    if end < start:
        raise ValueError(f"end date {end} cannot precede start date {start}")
    if end == start:
        return Decimal("0")

    actual_days = Decimal((end - start).days)

    with pricing_precision(INTERNAL_PRECISION):
        if convention == DayCountConvention.ACT_360:
            return actual_days / Decimal("360")
        if convention == DayCountConvention.ACT_365F:
            return actual_days / Decimal("365")
        if convention == DayCountConvention.THIRTY_360:
            return _thirty_360_days(start, end, eurobond=False) / Decimal("360")
        if convention == DayCountConvention.THIRTY_E_360:
            return _thirty_360_days(start, end, eurobond=True) / Decimal("360")
        if convention == DayCountConvention.ACT_ACT:
            return _act_act_fraction(start, end)

    raise ValueError(f"Unsupported day count convention: {convention}")


def _generate_unadjusted_dates(sheet: BondTermSheet) -> list[date]:
    if 12 % sheet.frequency != 0:
        raise ValueError(
            f"Coupon frequency {sheet.frequency} must evenly divide 12 months for standard schedule"
        )
    step_months = 12 // sheet.frequency

    dates: list[date] = []
    cur = sheet.first_coupon_date
    while cur < sheet.maturity_date:
        dates.append(cur)
        cur = add_months(cur, step_months)

    if not dates or dates[-1] != sheet.maturity_date:
        dates.append(sheet.maturity_date)

    return dates


def generate_cash_flow_schedule(
    sheet: BondTermSheet,
    include_settled_or_past: bool = False,
) -> list[CashFlowEvent]:
    unadjusted_dates = _generate_unadjusted_dates(sheet)
    freq_dec = parse_finite_decimal(sheet.frequency, "frequency")
    notional = parse_finite_decimal(sheet.notional, "notional")
    coupon_rate = parse_finite_decimal(sheet.coupon_rate, "coupon_rate")

    events: list[CashFlowEvent] = []
    prev_unadjusted = sheet.issue_date

    with pricing_precision(INTERNAL_PRECISION):
        for idx, unadj_end in enumerate(unadjusted_dates, start=1):
            is_maturity = idx == len(unadjusted_dates)
            payment_date = adjust_business_day(unadj_end, sheet.business_day_convention)
            dcf = day_count_fraction(prev_unadjusted, unadj_end, sheet.day_count)

            nominal_period_dcf = Decimal("1") / freq_dec
            if dcf == nominal_period_dcf:
                coupon_amt = notional * coupon_rate / freq_dec
            else:
                coupon_amt = notional * coupon_rate * dcf

            principal_amt = notional if is_maturity else Decimal("0")
            total_amt = coupon_amt + principal_amt
            flow_type = CashFlowType.REDEMPTION if is_maturity else CashFlowType.COUPON

            event = CashFlowEvent(
                period_index=idx,
                flow_type=flow_type,
                accrual_start=prev_unadjusted,
                accrual_end=unadj_end,
                payment_date=payment_date,
                day_count_fraction=dcf,
                coupon_amount=coupon_amt,
                principal_amount=principal_amt,
                total_cash_flow=total_amt,
            )

            if include_settled_or_past or payment_date > sheet.settlement_date:
                events.append(event)

            prev_unadjusted = unadj_end

    for i in range(1, len(events)):
        if events[i].payment_date < events[i - 1].payment_date:
            raise ValueError(
                f"Non-monotonic payment dates in schedule for {sheet.bond_id}: "
                f"{events[i - 1].payment_date} -> {events[i].payment_date}"
            )

    return events