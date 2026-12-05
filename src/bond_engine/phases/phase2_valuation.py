from __future__ import annotations

from datetime import date
from decimal import Decimal

from pydantic import BaseModel, ConfigDict

from bond_engine.contracts import BondTermSheet
from bond_engine.phases.phase1_schedule import (
    CashFlowEvent,
    day_count_fraction,
    generate_cash_flow_schedule,
)
from bond_engine.precision import (
    FiniteDecimal,
    INTERNAL_PRECISION,
    parse_finite_decimal,
    pricing_precision,
)


class ValuationMetrics(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    bond_id: str
    settlement_date: date
    clean_price: FiniteDecimal
    accrued_interest: FiniteDecimal
    dirty_price: FiniteDecimal
    yield_to_maturity: FiniteDecimal
    macaulay_duration: FiniteDecimal
    modified_duration: FiniteDecimal
    convexity: FiniteDecimal
    dv01: FiniteDecimal


def _decimal_pow(base: Decimal, exponent: Decimal) -> Decimal:
    """Compute base ** exponent in high-precision Decimal using exp(exponent * ln(base))."""
    if base <= Decimal("0"):
        raise ValueError(f"Discount base must be strictly positive, got {base}")
    if exponent == Decimal("0"):
        return Decimal("1")
    return (exponent * base.ln()).exp()


def compute_accrued_interest(
    sheet: BondTermSheet,
    full_schedule: list[CashFlowEvent] | None = None,
) -> Decimal:
    """Compute deterministic accrued interest as of settlement_date."""
    if sheet.settlement_date <= sheet.issue_date or sheet.coupon_rate == Decimal("0"):
        return Decimal("0")

    schedule = (
        full_schedule
        if full_schedule is not None
        else generate_cash_flow_schedule(sheet, include_settled_or_past=True)
    )

    with pricing_precision(INTERNAL_PRECISION):
        for event in schedule:
            if event.accrual_start <= sheet.settlement_date < event.accrual_end:
                if sheet.settlement_date == event.accrual_start:
                    return Decimal("0")
                elapsed_dcf = day_count_fraction(
                    event.accrual_start, sheet.settlement_date, sheet.day_count
                )
                period_dcf = event.day_count_fraction
                if period_dcf <= Decimal("0"):
                    return Decimal("0")
                ratio = elapsed_dcf / period_dcf
                return event.coupon_amount * ratio

    return Decimal("0")


def _time_in_years(sheet: BondTermSheet, payment_date: date) -> Decimal:
    """Compute compounding year fraction from settlement_date to payment_date."""
    return day_count_fraction(sheet.settlement_date, payment_date, sheet.day_count)


def price_from_yield(
    sheet: BondTermSheet,
    ytm: Decimal,
    full_schedule: list[CashFlowEvent] | None = None,
) -> ValuationMetrics:
    """Compute Dirty Price, Clean Price, Accrued Interest, Duration, Convexity, and DV01 from YTM."""
    y = parse_finite_decimal(ytm, "yield_to_maturity")
    freq = parse_finite_decimal(sheet.frequency, "frequency")

    if y <= -freq:
        raise ValueError(f"Yield {y} must be strictly greater than -frequency ({-freq})")

    all_events = (
        full_schedule
        if full_schedule is not None
        else generate_cash_flow_schedule(sheet, include_settled_or_past=True)
    )
    future_events = [ev for ev in all_events if ev.payment_date > sheet.settlement_date]
    if not future_events:
        raise ValueError(f"No future cash flows after settlement_date for {sheet.bond_id}")

    accrued = compute_accrued_interest(sheet, full_schedule=all_events)

    with pricing_precision(INTERNAL_PRECISION):
        comp_base = Decimal("1") + (y / freq)
        dirty_price = Decimal("0")
        weighted_t_pv = Decimal("0")
        convexity_sum = Decimal("0")

        for ev in future_events:
            t = _time_in_years(sheet, ev.payment_date)
            periods = freq * t
            df = _decimal_pow(comp_base, -periods)
            pv = ev.total_cash_flow * df

            dirty_price += pv
            weighted_t_pv += t * pv
            # Discrete compounding second-derivative term: t * (t + 1/f) * PV / (1 + y/f)^2
            convexity_sum += t * (t + (Decimal("1") / freq)) * pv

        clean_price = dirty_price - accrued

        if dirty_price > Decimal("0"):
            mac_duration = weighted_t_pv / dirty_price
            mod_duration = mac_duration / comp_base
            convexity = convexity_sum / (dirty_price * comp_base * comp_base)
            # DV01 = dollar price sensitivity to a 1 bp (0.0001) yield move
            dv01 = dirty_price * mod_duration * Decimal("0.0001")
        else:
            mac_duration = Decimal("0")
            mod_duration = Decimal("0")
            convexity = Decimal("0")
            dv01 = Decimal("0")

    return ValuationMetrics(
        bond_id=sheet.bond_id,
        settlement_date=sheet.settlement_date,
        clean_price=clean_price,
        accrued_interest=accrued,
        dirty_price=dirty_price,
        yield_to_maturity=y,
        macaulay_duration=mac_duration,
        modified_duration=mod_duration,
        convexity=convexity,
        dv01=dv01,
    )


def solve_yield_from_price(
    sheet: BondTermSheet,
    target_price: Decimal,
    is_clean: bool = True,
    tol: Decimal = Decimal("1E-14"),
    max_iter: int = 100,
    full_schedule: list[CashFlowEvent] | None = None,
) -> Decimal:
    """Deterministically solve YTM from a Clean or Dirty price using safeguarded Newton-Bisection."""
    price_in = parse_finite_decimal(target_price, "target_price")
    if price_in <= Decimal("0"):
        raise ValueError("target_price must be strictly positive")

    all_events = (
        full_schedule
        if full_schedule is not None
        else generate_cash_flow_schedule(sheet, include_settled_or_past=True)
    )
    accrued = compute_accrued_interest(sheet, full_schedule=all_events)
    target_dirty = price_in + accrued if is_clean else price_in
    if target_dirty <= Decimal("0"):
        raise ValueError("Implied dirty price must be strictly positive")

    freq = parse_finite_decimal(sheet.frequency, "frequency")

    def _f_and_df(y_val: Decimal) -> tuple[Decimal, Decimal]:
        metrics = price_from_yield(sheet, y_val, full_schedule=all_events)
        diff = metrics.dirty_price - target_dirty
        # d(DirtyPrice)/dy = -DirtyPrice * ModifiedDuration
        deriv = -metrics.dirty_price * metrics.modified_duration
        return diff, deriv

    with pricing_precision(INTERNAL_PRECISION):
        low = (-freq) + Decimal("0.0001")
        high = Decimal("5.0")

        f_low, _ = _f_and_df(low)
        f_high, _ = _f_and_df(high)

        while f_high > Decimal("0") and high < Decimal("50.0"):
            high *= Decimal("2")
            f_high, _ = _f_and_df(high)

        if f_low < Decimal("0") or f_high > Decimal("0"):
            raise ValueError(f"Target price {price_in} is outside solvable yield bracket [{low}, {high}]")

        # Initial guess: coupon rate if valid inside bracket, else midpoint
        guess = sheet.coupon_rate if low < sheet.coupon_rate < high else (low + high) / Decimal("2")

        for _ in range(max_iter):
            f_val, df_val = _f_and_df(guess)
            if abs(f_val) <= tol:
                return guess

            if f_val > Decimal("0"):
                low = guess
            else:
                high = guess

            if abs(high - low) <= tol:
                return (low + high) / Decimal("2")

            # Safeguarded Newton step
            if df_val != Decimal("0"):
                cand = guess - (f_val / df_val)
                if low < cand < high:
                    guess = cand
                    continue

            # Fallback bisection step
            guess = (low + high) / Decimal("2")

        raise ValueError(f"YTM solver did not converge within {max_iter} iterations for {sheet.bond_id}")