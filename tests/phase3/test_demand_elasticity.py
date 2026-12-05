from __future__ import annotations

from datetime import date
from decimal import Decimal
import pytest

from bond_engine.contracts import BondTermSheet
from bond_engine.phases.phase3_elasticity import (
    evaluate_demand_at_price,
    simulate_price_shock,
    solve_clearing_price,
)
from bond_engine.precision import INTERNAL_PRECISION, pricing_precision

TOL = Decimal("1E-12")


def _sample_sheet(**overrides: object) -> BondTermSheet:
    defaults: dict[str, object] = {
        "bond_id": "BOND-P3-01",
        "currency": "INR",
        "notional": Decimal("1000"),
        "coupon_rate": Decimal("0.075"),
        "frequency": 2,
        "issue_date": date(2025, 1, 1),
        "first_coupon_date": date(2025, 7, 1),
        "maturity_date": date(2030, 1, 1),
        "settlement_date": date(2026, 6, 1),
        "elasticity": Decimal("-1.5"),
        "baseline_demand": Decimal("200"),
    }
    defaults.update(overrides)
    return BondTermSheet(**defaults)  # type: ignore[arg-type]


def test_demand_monotonicity_under_negative_elasticity() -> None:
    p0 = Decimal("100")
    q0 = Decimal("200")
    eps = Decimal("-1.2")

    q_low_p = evaluate_demand_at_price(Decimal("90"), p0, q0, eps)
    q_ref_p = evaluate_demand_at_price(Decimal("100"), p0, q0, eps)
    q_high_p = evaluate_demand_at_price(Decimal("110"), p0, q0, eps)

    assert q_low_p > q_ref_p > q_high_p
    assert abs(q_ref_p - q0) < TOL


def test_constant_elasticity_analytical_value() -> None:
    # Q(120) = 100 * (120 / 100) ** (-2) = 100 * (1.2) ** (-2) = 100 / 1.44
    with pricing_precision(INTERNAL_PRECISION):
        expected = Decimal("100") / (Decimal("1.2") ** 2)
    actual = evaluate_demand_at_price(
        price=Decimal("120"),
        reference_price=Decimal("100"),
        baseline_demand=Decimal("100"),
        elasticity=Decimal("-2"),
    )
    assert abs(actual - expected) < TOL


def test_simulate_price_shock_positive_and_negative() -> None:
    sheet = _sample_sheet(elasticity=Decimal("-0.8"), baseline_demand=Decimal("500"))

    up_shock = simulate_price_shock(sheet, reference_price=Decimal("100"), price_shock_pct=Decimal("0.05"))
    assert up_shock.shocked_price == Decimal("105.00")
    assert up_shock.adjusted_demand < Decimal("500")
    assert up_shock.demand_change_pct < Decimal("0")

    down_shock = simulate_price_shock(sheet, reference_price=Decimal("100"), price_shock_pct=Decimal("-0.05"))
    assert down_shock.shocked_price == Decimal("95.00")
    assert down_shock.adjusted_demand > Decimal("500")
    assert down_shock.demand_change_pct > Decimal("0")


def test_clearing_price_solver_round_trip() -> None:
    sheet = _sample_sheet(elasticity=Decimal("-1.5"), baseline_demand=Decimal("200"))
    p0 = Decimal("100")
    target_q = evaluate_demand_at_price(Decimal("108.5"), p0, Decimal("200"), Decimal("-1.5"))

    result = solve_clearing_price(
        sheet=sheet,
        reference_price=p0,
        target_supply=target_q,
        min_price=Decimal("50"),
        max_price=Decimal("200"),
    )

    assert not result.clamped_to_bounds
    assert abs(result.clearing_price - Decimal("108.5")) < Decimal("1E-9")
    assert abs(result.cleared_demand - target_q) < Decimal("1E-9")


def test_clearing_price_clamps_out_of_bracket_supply() -> None:
    sheet = _sample_sheet(elasticity=Decimal("-1.0"), baseline_demand=Decimal("100"))
    # Huge supply demand pushes clearing price to min_price bound
    res = solve_clearing_price(
        sheet=sheet,
        reference_price=Decimal("100"),
        target_supply=Decimal("100000"),
        min_price=Decimal("80"),
        max_price=Decimal("120"),
    )
    assert res.clamped_to_bounds
    assert res.clearing_price == Decimal("80")


def test_rejects_non_positive_price_and_invalid_bracket() -> None:
    sheet = _sample_sheet()
    with pytest.raises(ValueError, match="strictly positive"):
        evaluate_demand_at_price(Decimal("0"), Decimal("100"), Decimal("100"), Decimal("-1"))

    with pytest.raises(ValueError, match="Invalid price bracket"):
        solve_clearing_price(
            sheet=sheet,
            reference_price=Decimal("100"),
            target_supply=Decimal("100"),
            min_price=Decimal("120"),
            max_price=Decimal("90"),
        )