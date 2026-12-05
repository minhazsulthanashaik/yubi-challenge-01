from __future__ import annotations

from decimal import Decimal

from pydantic import BaseModel, ConfigDict

from bond_engine.contracts import BondTermSheet
from bond_engine.precision import (
    FiniteDecimal,
    INTERNAL_PRECISION,
    parse_finite_decimal,
    pricing_precision,
)


class DemandShockResult(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    bond_id: str
    reference_price: FiniteDecimal
    shocked_price: FiniteDecimal
    price_shock_pct: FiniteDecimal
    elasticity: FiniteDecimal
    baseline_demand: FiniteDecimal
    adjusted_demand: FiniteDecimal
    demand_change_pct: FiniteDecimal
    notional_demand_value: FiniteDecimal


class MarketClearingResult(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    bond_id: str
    target_supply: FiniteDecimal
    clearing_price: FiniteDecimal
    cleared_demand: FiniteDecimal
    price_ratio_to_reference: FiniteDecimal
    clamped_to_bounds: bool


def _decimal_pow(base: Decimal, exponent: Decimal) -> Decimal:
    """Compute base ** exponent in high-precision Decimal using exp(exponent * ln(base))."""
    if base <= Decimal("0"):
        raise ValueError(f"Power base must be strictly positive, got {base}")
    if exponent == Decimal("0"):
        return Decimal("1")
    return (exponent * base.ln()).exp()


def evaluate_demand_at_price(
    price: Decimal,
    reference_price: Decimal,
    baseline_demand: Decimal,
    elasticity: Decimal,
) -> Decimal:
    """Compute Q(P) = Q0 * (P / P0) ** elasticity deterministically."""
    p = parse_finite_decimal(price, "price")
    p0 = parse_finite_decimal(reference_price, "reference_price")
    q0 = parse_finite_decimal(baseline_demand, "baseline_demand")
    eps = parse_finite_decimal(elasticity, "elasticity")

    if p <= Decimal("0"):
        raise ValueError(f"price must be strictly positive, got {p}")
    if p0 <= Decimal("0"):
        raise ValueError(f"reference_price must be strictly positive, got {p0}")
    if q0 < Decimal("0"):
        raise ValueError(f"baseline_demand cannot be negative, got {q0}")

    if q0 == Decimal("0"):
        return Decimal("0")

    with pricing_precision(INTERNAL_PRECISION):
        ratio = p / p0
        factor = _decimal_pow(ratio, eps)
        demand = q0 * factor
        return max(Decimal("0"), demand)


def simulate_price_shock(
    sheet: BondTermSheet,
    reference_price: Decimal,
    price_shock_pct: Decimal,
    elasticity_override: Decimal | None = None,
) -> DemandShockResult:
    """Simulate demand response to a fractional price shock s where P1 = P0 * (1 + s)."""
    p0 = parse_finite_decimal(reference_price, "reference_price")
    shock = parse_finite_decimal(price_shock_pct, "price_shock_pct")
    q0 = parse_finite_decimal(sheet.baseline_demand, "baseline_demand")
    eps = (
        parse_finite_decimal(elasticity_override, "elasticity_override")
        if elasticity_override is not None
        else parse_finite_decimal(sheet.elasticity, "elasticity")
    )

    if p0 <= Decimal("0"):
        raise ValueError(f"reference_price must be strictly positive, got {p0}")
    if shock <= Decimal("-1"):
        raise ValueError(f"price_shock_pct must be strictly greater than -1.0, got {shock}")

    with pricing_precision(INTERNAL_PRECISION):
        p1 = p0 * (Decimal("1") + shock)
        if p1 <= Decimal("0"):
            raise ValueError(f"Shocked price must be strictly positive, got {p1}")

        q1 = evaluate_demand_at_price(
            price=p1,
            reference_price=p0,
            baseline_demand=q0,
            elasticity=eps,
        )

        if q0 > Decimal("0"):
            demand_change_pct = (q1 - q0) / q0
        else:
            demand_change_pct = Decimal("0")

        notional_demand_value = p1 * q1

    return DemandShockResult(
        bond_id=sheet.bond_id,
        reference_price=p0,
        shocked_price=p1,
        price_shock_pct=shock,
        elasticity=eps,
        baseline_demand=q0,
        adjusted_demand=q1,
        demand_change_pct=demand_change_pct,
        notional_demand_value=notional_demand_value,
    )


def solve_clearing_price(
    sheet: BondTermSheet,
    reference_price: Decimal,
    target_supply: Decimal,
    min_price: Decimal,
    max_price: Decimal,
    elasticity_override: Decimal | None = None,
    tol: Decimal = Decimal("1E-12"),
    max_iter: int = 120,
) -> MarketClearingResult:
    """Solve deterministically for clearing price P* matching target_supply within [min_price, max_price]."""
    p0 = parse_finite_decimal(reference_price, "reference_price")
    q_target = parse_finite_decimal(target_supply, "target_supply")
    p_low = parse_finite_decimal(min_price, "min_price")
    p_high = parse_finite_decimal(max_price, "max_price")
    q0 = parse_finite_decimal(sheet.baseline_demand, "baseline_demand")
    eps = (
        parse_finite_decimal(elasticity_override, "elasticity_override")
        if elasticity_override is not None
        else parse_finite_decimal(sheet.elasticity, "elasticity")
    )

    if p0 <= Decimal("0"):
        raise ValueError(f"reference_price must be strictly positive, got {p0}")
    if q_target < Decimal("0"):
        raise ValueError(f"target_supply cannot be negative, got {q_target}")
    if p_low <= Decimal("0") or p_high <= Decimal("0") or p_low > p_high:
        raise ValueError(f"Invalid price bracket [{p_low}, {p_high}]")
    if tol <= Decimal("0"):
        raise ValueError("tol must be strictly positive")

    with pricing_precision(INTERNAL_PRECISION):
        q_at_low = evaluate_demand_at_price(p_low, p0, q0, eps)
        q_at_high = evaluate_demand_at_price(p_high, p0, q0, eps)

        # Standard downward-sloping demand (eps < 0): demand decreases as price increases
        if eps < Decimal("0"):
            if q_target >= q_at_low:
                cleared_p = p_low
                clamped = True
            elif q_target <= q_at_high:
                cleared_p = p_high
                clamped = True
            else:
                clamped = False
                lo, hi = p_low, p_high
                cleared_p = (lo + hi) / Decimal("2")
                for _ in range(max_iter):
                    mid = (lo + hi) / Decimal("2")
                    q_mid = evaluate_demand_at_price(mid, p0, q0, eps)
                    if abs(q_mid - q_target) <= tol or abs(hi - lo) <= tol:
                        cleared_p = mid
                        break
                    if q_mid > q_target:
                        lo = mid
                    else:
                        hi = mid
                    cleared_p = (lo + hi) / Decimal("2")

        # Upward-sloping / positive elasticity (eps > 0): demand increases with price
        elif eps > Decimal("0"):
            if q_target <= q_at_low:
                cleared_p = p_low
                clamped = True
            elif q_target >= q_at_high:
                cleared_p = p_high
                clamped = True
            else:
                clamped = False
                lo, hi = p_low, p_high
                cleared_p = (lo + hi) / Decimal("2")
                for _ in range(max_iter):
                    mid = (lo + hi) / Decimal("2")
                    q_mid = evaluate_demand_at_price(mid, p0, q0, eps)
                    if abs(q_mid - q_target) <= tol or abs(hi - lo) <= tol:
                        cleared_p = mid
                        break
                    if q_mid < q_target:
                        lo = mid
                    else:
                        hi = mid
                    cleared_p = (lo + hi) / Decimal("2")

        # Zero elasticity (eps == 0): demand is constant Q0; return reference price clamped to bounds
        else:
            cleared_p = min(max(p0, p_low), p_high)
            clamped = cleared_p != p0

        cleared_q = evaluate_demand_at_price(cleared_p, p0, q0, eps)
        price_ratio = cleared_p / p0

    return MarketClearingResult(
        bond_id=sheet.bond_id,
        target_supply=q_target,
        clearing_price=cleared_p,
        cleared_demand=cleared_q,
        price_ratio_to_reference=price_ratio,
        clamped_to_bounds=clamped,
    )