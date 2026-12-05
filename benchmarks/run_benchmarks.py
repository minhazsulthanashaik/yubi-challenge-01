from __future__ import annotations

import argparse
from datetime import date, datetime, timezone
from decimal import Decimal
import json
from pathlib import Path

from bond_engine.contracts import (
    BondTermSheet,
    BusinessDayConvention,
    DayCountConvention,
    InstrumentMarketData,
    MarketSnapshot,
)
from bond_engine.phases.phase4_batch import price_batch


def generate_synthetic_universe(n_bonds: int) -> tuple[list[BondTermSheet], MarketSnapshot]:
    sheets: list[BondTermSheet] = []
    quotes: dict[str, InstrumentMarketData] = {}

    for i in range(n_bonds):
        bond_id = f"BOND-SYN-{i:06d}"
        maturity_year = 2028 + (i % 15)
        sheet = BondTermSheet(
            bond_id=bond_id,
            currency="INR",
            notional=Decimal("100000.00"),
            coupon_rate=Decimal("0.0725"),
            frequency=2,
            issue_date=date(2024, 6, 15),
            first_coupon_date=date(2024, 12, 15),
            maturity_date=date(maturity_year, 6, 15),
            settlement_date=date(2026, 12, 5),
            day_count=DayCountConvention.ACT_365F,
            business_day_convention=BusinessDayConvention.FOLLOWING,
            elasticity=Decimal("-1.10"),
            baseline_demand=Decimal("250.00"),
        )
        sheets.append(sheet)
        quotes[bond_id] = InstrumentMarketData(
            yield_to_maturity=Decimal("0.0700"),
            price_shock_pct=Decimal("0.0025"),
        )

    snapshot = MarketSnapshot(
        as_of=datetime(2026, 12, 5, 1, 34, 0, tzinfo=timezone.utc),
        quotes=quotes,
    )
    return sheets, snapshot


def main() -> int:
    parser = argparse.ArgumentParser(description="Benchmark High-Precision Bond Pricing Engine")
    parser.add_argument("--bonds", type=int, default=500, help="Number of synthetic bonds")
    parser.add_argument("--workers", type=int, default=4, help="Worker thread count")
    parser.add_argument("--output", type=str, default="", help="Optional JSON report path")
    args = parser.parse_args()

    sheets, snapshot = generate_synthetic_universe(args.bonds)
    report_single = price_batch(sheets, snapshot, workers=1)
    report_parallel = price_batch(sheets, snapshot, workers=args.workers)

    summary = {
        "bonds": args.bonds,
        "single_worker": report_single.benchmark.model_dump(mode="json"),
        "multi_worker": report_parallel.benchmark.model_dump(mode="json"),
    }
    text = json.dumps(summary, indent=2, sort_keys=True)
    if args.output:
        out_path = Path(args.output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())