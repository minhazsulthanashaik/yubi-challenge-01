from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
import json
from pathlib import Path

from bond_engine.cli import main as cli_main
from bond_engine.contracts import BondTermSheet, InstrumentMarketData, MarketSnapshot
from bond_engine.phases.phase4_batch import price_batch


def _make_sheets(count: int = 5) -> list[BondTermSheet]:
    out: list[BondTermSheet] = []
    for idx in range(count, 0, -1):
        out.append(
            BondTermSheet(
                bond_id=f"BOND-P4-{idx:03d}",
                currency="INR",
                notional=Decimal("10000"),
                coupon_rate=Decimal("0.075"),
                frequency=2,
                issue_date=date(2025, 1, 1),
                first_coupon_date=date(2025, 7, 1),
                maturity_date=date(2029, 1, 1),
                settlement_date=date(2026, 6, 15),
                elasticity=Decimal("-1.2"),
                baseline_demand=Decimal("150"),
            )
        )
    return out


def test_batch_determinism_across_workers() -> None:
    sheets = _make_sheets(6)
    quotes = {
        s.bond_id: InstrumentMarketData(
            yield_to_maturity=Decimal("0.071"),
            price_shock_pct=Decimal("0.01"),
        )
        for s in sheets
    }
    snap = MarketSnapshot(as_of=datetime(2026, 6, 15, tzinfo=timezone.utc), quotes=quotes)

    rep_1 = price_batch(sheets, snap, workers=1)
    rep_4 = price_batch(sheets, snap, workers=4)

    assert [r.bond_id for r in rep_1.results] == sorted(s.bond_id for s in sheets)
    assert [r.financial_snapshot() for r in rep_1.results] == [
    r.financial_snapshot() for r in rep_4.results
]


def test_end_to_end_cli_execution(tmp_path: Path, capsys) -> None:
    root = Path(__file__).resolve().parents[2]
    out_file = tmp_path / "batch_out.json"
    code = cli_main(
        [
            "--input",
            str(root / "data" / "sample" / "bonds_sample.json"),
            "--market",
            str(root / "data" / "sample" / "market_sample.json"),
            "--output",
            str(out_file),
            "--workers",
            "2",
        ]
    )
    assert code == 0
    assert out_file.exists()
    data = json.loads(out_file.read_text(encoding="utf-8"))
    stdout_data = json.loads(capsys.readouterr().out)
    assert data == stdout_data
    assert len(data["results"]) == 1
    assert data["results"][0]["bond_id"] == "BOND-IN-2031-01"