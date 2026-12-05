from __future__ import annotations

from datetime import date
from decimal import Decimal
import pytest

from bond_engine.contracts import (
    BondTermSheet,
    BusinessDayConvention,
    DayCountConvention,
)
from bond_engine.phases.phase1_schedule import (
    CashFlowType,
    adjust_business_day,
    day_count_fraction,
    generate_cash_flow_schedule,
)
from bond_engine.precision import INTERNAL_PRECISION, pricing_precision

TOL = Decimal("1E-24")


def _make_bond(**overrides: object) -> BondTermSheet:
    defaults: dict[str, object] = {
        "bond_id": "BOND-P1-01",
        "currency": "INR",
        "notional": Decimal("100000"),
        "coupon_rate": Decimal("0.08"),
        "frequency": 2,
        "issue_date": date(2025, 1, 15),
        "first_coupon_date": date(2025, 7, 15),
        "maturity_date": date(2027, 1, 15),
        "settlement_date": date(2025, 3, 1),
        "day_count": DayCountConvention.ACT_365F,
        "business_day_convention": BusinessDayConvention.FOLLOWING,
    }
    defaults.update(overrides)
    return BondTermSheet(**defaults)  # type: ignore[arg-type]


def test_business_day_adjustments() -> None:
    sat = date(2026, 12, 5)
    assert adjust_business_day(sat, BusinessDayConvention.FOLLOWING) == date(2026, 12, 7)
    assert adjust_business_day(sat, BusinessDayConvention.PRECEDING) == date(2026, 12, 4)

    oct_sat = date(2026, 10, 31)
    assert adjust_business_day(oct_sat, BusinessDayConvention.MODIFIED_FOLLOWING) == date(
        2026, 10, 30
    )


def test_day_count_conventions() -> None:
    d1 = date(2025, 1, 1)
    d2 = date(2025, 7, 1)

    assert day_count_fraction(d1, d1, DayCountConvention.ACT_365F) == Decimal("0")
    with pricing_precision(INTERNAL_PRECISION):
        assert abs(day_count_fraction(d1, d2, DayCountConvention.ACT_365F) - (Decimal("181") / Decimal("365"))) < TOL
        assert abs(day_count_fraction(d1, d2, DayCountConvention.ACT_360) - (Decimal("181") / Decimal("360"))) < TOL
        assert abs(day_count_fraction(d1, d2, DayCountConvention.THIRTY_360) - (Decimal("180") / Decimal("360"))) < TOL
        assert abs(day_count_fraction(d1, d2, DayCountConvention.THIRTY_E_360) - (Decimal("180") / Decimal("360"))) < TOL

        leap_frac = day_count_fraction(
            date(2024, 1, 1), date(2024, 7, 1), DayCountConvention.ACT_ACT
        )
        assert abs(leap_frac - (Decimal("182") / Decimal("366"))) < TOL


def test_schedule_generation_and_settlement_filtering() -> None:
    bond = _make_bond(
        settlement_date=date(2025, 9, 1),
    )
    future_flows = generate_cash_flow_schedule(bond, include_settled_or_past=False)
    all_flows = generate_cash_flow_schedule(bond, include_settled_or_past=True)

    assert len(all_flows) == 4
    assert len(future_flows) == 3
    assert all(cf.payment_date > bond.settlement_date for cf in future_flows)
    assert future_flows[-1].flow_type == CashFlowType.REDEMPTION
    assert future_flows[-1].principal_amount == Decimal("100000")
    with pricing_precision(INTERNAL_PRECISION):
        expected_total = future_flows[-1].coupon_amount + Decimal("100000")
        assert abs(future_flows[-1].total_cash_flow - expected_total) < TOL


def test_rejects_reversed_day_count_dates() -> None:
    with pytest.raises(ValueError, match="cannot precede"):
        day_count_fraction(date(2026, 5, 1), date(2026, 4, 1), DayCountConvention.ACT_365F)