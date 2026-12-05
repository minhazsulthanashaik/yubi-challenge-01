from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from bond_engine.contracts import (
    BondTermSheet,
    BusinessDayConvention,
    DayCountConvention,
    InstrumentMarketData,
    MarketSnapshot,
)
from bond_engine.phases.phase1_schedule import generate_cash_flow_schedule
from bond_engine.phases.phase2_valuation import price_from_yield, solve_yield_from_price
from bond_engine.phases.phase3_elasticity import evaluate_demand_at_price
from bond_engine.phases.phase4_batch import price_batch

TOL = Decimal("1E-12")


def test_invariants_across_conventions_and_yields() -> None:
    conventions = [
        (DayCountConvention.ACT_360, BusinessDayConvention.FOLLOWING),
        (DayCountConvention.ACT_365F, BusinessDayConvention.MODIFIED_FOLLOWING),
        (DayCountConvention.THIRTY_360, BusinessDayConvention.NONE),
        (DayCountConvention.THIRTY_E_360, BusinessDayConvention.PRECEDING),
        (DayCountConvention.ACT_ACT, BusinessDayConvention.FOLLOWING),
    ]

    for dcf_conv, bdc in conventions:
        sheet = BondTermSheet(
            bond_id=f"INV-{dcf_conv.name}",
            currency="INR",
            notional=Decimal("250000"),
            coupon_rate=Decimal("0.0825"),
            frequency=2,
            issue_date=date(2024, 3, 15),
            first_coupon_date=date(2024, 9, 15),
            maturity_date=date(2030, 3, 15),
            settlement_date=date(2026, 7, 10),
            day_count=dcf_conv,
            business_day_convention=bdc,
            elasticity=Decimal("-1.35"),
            baseline_demand=Decimal("400"),
        )

        # Invariant 1: Future cash flows strictly after settlement & non-decreasing payment dates
        future_flows = generate_cash_flow_schedule(sheet, include_settled_or_past=False)
        assert len(future_flows) >= 1
        assert all(ev.payment_date > sheet.settlement_date for ev in future_flows)
        for i in range(1, len(future_flows)):
            assert future_flows[i].payment_date >= future_flows[i - 1].payment_date

        # Invariant 2: Dirty == Clean + Accrued and Price decreases as Yield increases
        m_low = price_from_yield(sheet, Decimal("0.05"))
        m_high = price_from_yield(sheet, Decimal("0.11"))
        for m in (m_low, m_high):
            assert abs((m.clean_price + m.accrued_interest) - m.dirty_price) < TOL
        assert m_low.dirty_price > m_high.dirty_price

        # Invariant 3: YTM round-trip recovery
        solved_y = solve_yield_from_price(sheet, m_low.clean_price, is_clean=True)
        assert abs(solved_y - Decimal("0.05")) < Decimal("1E-10")

        # Invariant 4: Demand decreases as price increases when elasticity < 0
        q_low = evaluate_demand_at_price(
            Decimal("95"), Decimal("100"), sheet.baseline_demand, sheet.elasticity
        )
        q_high = evaluate_demand_at_price(
            Decimal("105"), Decimal("100"), sheet.baseline_demand, sheet.elasticity
        )
        assert q_low > q_high

        # Invariant 5: Batch replay determinism
        snap = MarketSnapshot(
            as_of=datetime(2026, 7, 10, tzinfo=timezone.utc) + timedelta(minutes=1),
            quotes={
                sheet.bond_id: InstrumentMarketData(
                    yield_to_maturity=Decimal("0.075"),
                    price_shock_pct=Decimal("-0.01"),
                )
            },
        )
        r1 = price_batch([sheet], snap, workers=1)
        r2 = price_batch([sheet], snap, workers=2)
        assert [r.financial_snapshot() for r in r1.results] == [
            r.financial_snapshot() for r in r2.results
        ]