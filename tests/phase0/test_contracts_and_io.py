# from pathlib import Path
# import pytest
# from pydantic import ValidationError
# from bond_engine.phases.phase0_io import load_market_snapshot, load_term_sheets


# def test_load_sample() -> None:
#     root = Path(__file__).resolve().parents[2]
#     sheets = load_term_sheets(root / "data" / "sample" / "bonds_sample.json")
#     snap = load_market_snapshot(root / "data" / "sample" / "market_sample.json")
#     assert len(sheets) == 1
#     assert "BOND-IN-2031-01" in snap.quotes


# def test_rejects_bad_dates(tmp_path: Path) -> None:
#     f = tmp_path / "bad.json"
#     f.write_text(
#         '[{"bond_id":"B1","currency":"INR","notional":"1000","coupon_rate":"0.05","frequency":2,"issue_date":"2025-01-01","first_coupon_date":"2024-01-01","maturity_date":"2027-01-01","settlement_date":"2026-01-01"}]',
#         encoding="utf-8",
#     )
#     with pytest.raises(ValidationError):
#         load_term_sheets(f)

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import pytest
from pydantic import ValidationError

from bond_engine.cli import main as cli_main
from bond_engine.contracts import BondTermSheet, DayCountConvention
from bond_engine.phases.phase0_io import load_market_snapshot, load_term_sheets
from bond_engine.precision import parse_finite_decimal, quantize_decimal


def _sample_root() -> Path:
    return Path(__file__).resolve().parents[2]


def test_load_sample_fixtures() -> None:
    root = _sample_root()
    sheets = load_term_sheets(root / "data" / "sample" / "bonds_sample.json")
    snapshot = load_market_snapshot(root / "data" / "sample" / "market_sample.json")

    assert len(sheets) == 1
    assert sheets[0].bond_id == "BOND-IN-2031-01"
    assert sheets[0].day_count == DayCountConvention.ACT_365F
    assert sheets[0].notional == Decimal("1000000.00")
    assert "BOND-IN-2031-01" in snapshot.quotes
    assert snapshot.quotes["BOND-IN-2031-01"].yield_to_maturity == Decimal("0.0710")


def test_deterministic_sorting_by_bond_id(tmp_path: Path) -> None:
    bonds_file = tmp_path / "bonds.json"
    bonds_file.write_text(
        json.dumps(
            [
                {
                    "bond_id": "BOND-002",
                    "currency": "INR",
                    "notional": "500000",
                    "coupon_rate": "0.065",
                    "frequency": 2,
                    "issue_date": "2025-01-01",
                    "first_coupon_date": "2025-07-01",
                    "maturity_date": "2030-01-01",
                    "settlement_date": "2026-06-01",
                },
                {
                    "bond_id": "BOND-001",
                    "currency": "INR",
                    "notional": "1000000",
                    "coupon_rate": "0.070",
                    "frequency": 2,
                    "issue_date": "2025-01-01",
                    "first_coupon_date": "2025-07-01",
                    "maturity_date": "2030-01-01",
                    "settlement_date": "2026-06-01",
                },
            ]
        ),
        encoding="utf-8",
    )
    loaded = load_term_sheets(bonds_file)
    assert [b.bond_id for b in loaded] == ["BOND-001", "BOND-002"]


@pytest.mark.parametrize("bad_num", ["NaN", "Infinity", "-Infinity", "inf", "-inf"])
def test_rejects_non_finite_decimals(bad_num: str) -> None:
    with pytest.raises(ValueError):
        parse_finite_decimal(bad_num, "coupon_rate")


def test_quantize_round_half_even() -> None:
    # 2.005 with quantum 0.01 -> bank's rounding to even (2.00)
    assert quantize_decimal(Decimal("2.005"), Decimal("0.01")) == Decimal("2.00")
    # 2.015 with quantum 0.01 -> even (2.02)
    assert quantize_decimal(Decimal("2.015"), Decimal("0.01")) == Decimal("2.02")


def test_rejects_invalid_dates_and_duplicate_ids(tmp_path: Path) -> None:
    bad_dates = tmp_path / "bad_dates.json"
    bad_dates.write_text(
        json.dumps(
            [
                {
                    "bond_id": "B-BAD",
                    "currency": "INR",
                    "notional": "1000",
                    "coupon_rate": "0.05",
                    "frequency": 2,
                    "issue_date": "2025-06-01",
                    "first_coupon_date": "2025-01-01",
                    "maturity_date": "2028-01-01",
                    "settlement_date": "2026-01-01",
                }
            ]
        ),
        encoding="utf-8",
    )
    with pytest.raises(ValidationError):
        load_term_sheets(bad_dates)

    dup_ids = tmp_path / "dup_ids.json"
    valid_item = {
        "bond_id": "B-DUP",
        "currency": "INR",
        "notional": "1000",
        "coupon_rate": "0.05",
        "frequency": 2,
        "issue_date": "2025-01-01",
        "first_coupon_date": "2025-07-01",
        "maturity_date": "2028-01-01",
        "settlement_date": "2026-01-01",
    }
    dup_ids.write_text(json.dumps([valid_item, valid_item]), encoding="utf-8")
    with pytest.raises(ValueError, match="Duplicate bond_id"):
        load_term_sheets(dup_ids)


def test_term_sheet_immutability() -> None:
    sheet = BondTermSheet(
        bond_id="B-IMMUTABLE",
        currency="INR",
        notional=Decimal("10000"),
        coupon_rate=Decimal("0.06"),
        frequency=2,
        issue_date="2025-01-01",
        first_coupon_date="2025-07-01",
        maturity_date="2028-01-01",
        settlement_date="2026-01-01",
    )
    with pytest.raises(ValidationError):
        sheet.notional = Decimal("20000")  # type: ignore[misc]


def test_cli_writes_output_file(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = _sample_root()
    out_file = tmp_path / "phase0_result.json"
    exit_code = cli_main(
        [
            "--input",
            str(root / "data" / "sample" / "bonds_sample.json"),
            "--market",
            str(root / "data" / "sample" / "market_sample.json"),
            "--output",
            str(out_file),
        ]
    )
    assert exit_code == 0
    assert out_file.exists()

    written = json.loads(out_file.read_text(encoding="utf-8"))
    printed = json.loads(capsys.readouterr().out)
    assert written == printed
    assert written["status"] == "ok"
    assert written["benchmark"]["instrument_count"] == 1
    assert len(written["results"]) == 1