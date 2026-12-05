from __future__ import annotations

from datetime import date
from decimal import Decimal
import pytest

from bond_engine.contracts import (
    BondTermSheet,
    BusinessDayConvention,
    DayCountConvention,
)
from bond_engine.phases.phase2_valuation import (
    compute_accrued_interest,
    price_from_yield,
    solve_yield_from_price,
)


def _sample_bond(**overrides: object) -> BondTermSheet:
    defaults: dict[str, object] = {
        "bond_id": "BOND-P2-01",
        "currency": "INR",
        "notional": Decimal("1000"),
        "coupon_rate": Decimal("0.08"),
        "frequency": 2,
        "issue_date": date(2025, 1, 1),
        "first_coupon_date": date(2025, 7, 1),
        "maturity_date": date(2028, 1, 1),
        "settlement_date": date(2025, 7, 1),  # Exact coupon date -> 0 accrued
        "day_count": DayCountConvention.THIRTY_360,
        "business_day_convention": BusinessDayConvention.NONE,
    }
    defaults.update(overrides)
    return BondTermSheet(**defaults)  # type: ignore[arg-type]


def test_par_bond_prices_at_par_on_coupon_date() -> None:
    # Coupon = 8%, YTM = 8%, 30/360, settled on exact coupon date -> Clean == Dirty == Notional
    bond = _sample_bond()
    metrics = price_from_yield(bond, Decimal("0.08"))

    assert metrics.accrued_interest == Decimal("0")
    assert abs(metrics.clean_price - Decimal("1000")) < Decimal("1E-12")
    assert abs(metrics.dirty_price - Decimal("1000")) < Decimal("1E-12")
    assert metrics.macaulay_duration > Decimal("0")
    assert metrics.modified_duration < metrics.macaulay_duration
    assert metrics.convexity > Decimal("0")
    assert metrics.dv01 > Decimal("0")


def test_zero_coupon_bond_analytical_parity() -> None:
    # 2-year zero coupon bond with annual compounding, YTM = 10%, Notional = 1000
    # Expected PV = 1000 / (1.10)^2 = 826.4462809917355...
    zcb = _sample_bond(
        coupon_rate=Decimal("0"),
        frequency=1,
        issue_date=date(2025, 1, 1),
        first_coupon_date=date(2026, 1, 1),
        maturity_date=date(2027, 1, 1),
        settlement_date=date(2025, 1, 1),
        day_count=DayCountConvention.THIRTY_360,
    )
    metrics = price_from_yield(zcb, Decimal("0.10"))
    expected_pv = Decimal("1000") / (Decimal("1.10") ** 2)

    assert metrics.accrued_interest == Decimal("0")
    assert abs(metrics.dirty_price - expected_pv) < Decimal("1E-12")
    assert abs(metrics.macaulay_duration - Decimal("2.0")) < Decimal("1E-12")


def test_accrued_interest_mid_period() -> None:
    # Halfway through a 180-day 30/360 coupon period: 90/180 of 40 = 20
    bond = _sample_bond(settlement_date=date(2025, 4, 1))
    accrued = compute_accrued_interest(bond)
    assert accrued == Decimal("20")

    metrics = price_from_yield(bond, Decimal("0.075"))
    assert abs((metrics.clean_price + metrics.accrued_interest) - metrics.dirty_price) < Decimal("1E-14")


def test_yield_solver_round_trip_parity() -> None:
    bond = _sample_bond(
        settlement_date=date(2025, 9, 15),
        day_count=DayCountConvention.ACT_365F,
    )
    true_ytm = Decimal("0.06425")
    priced = price_from_yield(bond, true_ytm)

    solved_from_clean = solve_yield_from_price(bond, priced.clean_price, is_clean=True)
    solved_from_dirty = solve_yield_from_price(bond, priced.dirty_price, is_clean=False)

    assert abs(solved_from_clean - true_ytm) < Decimal("1E-12")
    assert abs(solved_from_dirty - true_ytm) < Decimal("1E-12")


def test_price_yield_monotonicity() -> None:
    bond = _sample_bond(settlement_date=date(2025, 8, 10))
    p_low_y = price_from_yield(bond, Decimal("0.05")).dirty_price
    p_mid_y = price_from_yield(bond, Decimal("0.08")).dirty_price
    p_high_y = price_from_yield(bond, Decimal("0.12")).dirty_price

    assert p_low_y > p_mid_y > p_high_y


def test_rejects_invalid_yield_below_bound() -> None:
    bond = _sample_bond(frequency=2)
    with pytest.raises(ValueError, match="strictly greater than"):
        price_from_yield(bond, Decimal("-2.0"))