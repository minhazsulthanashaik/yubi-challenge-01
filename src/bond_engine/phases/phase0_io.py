# from __future__ import annotations

# import json
# from pathlib import Path
# from bond_engine.contracts import BondTermSheet, MarketSnapshot


# def load_term_sheets(path: str | Path) -> list[BondTermSheet]:
#     raw = json.loads(Path(path).read_text(encoding="utf-8"))
#     if not isinstance(raw, list):
#         raise ValueError("Term sheets file must contain a JSON list")
#     return sorted([BondTermSheet.model_validate(x) for x in raw], key=lambda s: s.bond_id)


# def load_market_snapshot(path: str | Path) -> MarketSnapshot:
#     return MarketSnapshot.model_validate(json.loads(Path(path).read_text(encoding="utf-8")))


from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from bond_engine.contracts import BondTermSheet, MarketSnapshot


def _read_json_file(path: str | Path, label: str) -> Any:
    file_path = Path(path)
    if not file_path.exists():
        raise FileNotFoundError(f"{label} file not found: {file_path}")
    if not file_path.is_file():
        raise ValueError(f"{label} path is not a file: {file_path}")
    try:
        raw_text = file_path.read_text(encoding="utf-8")
        return json.loads(raw_text)
    except UnicodeDecodeError as exc:
        raise ValueError(f"{label} file is not valid UTF-8: {file_path}") from exc
    except json.JSONDecodeError as exc:
        raise ValueError(
            f"Malformed JSON in {label} file {file_path} at line {exc.lineno}, col {exc.colno}: {exc.msg}"
        ) from exc


def load_term_sheets(path: str | Path) -> list[BondTermSheet]:
    """Load, validate, and deterministically sort bond term sheets by bond_id."""
    payload = _read_json_file(path, "Term sheets")
    if not isinstance(payload, list):
        raise ValueError("Term sheets JSON root must be a list of term-sheet objects")

    sheets: list[BondTermSheet] = []
    seen_ids: set[str] = set()
    for idx, item in enumerate(payload):
        sheet = BondTermSheet.model_validate(item)
        if sheet.bond_id in seen_ids:
            raise ValueError(f"Duplicate bond_id {sheet.bond_id!r} at index {idx}")
        seen_ids.add(sheet.bond_id)
        sheets.append(sheet)

    return sorted(sheets, key=lambda s: s.bond_id)


def load_market_snapshot(path: str | Path) -> MarketSnapshot:
    """Load and validate a market data snapshot."""
    payload = _read_json_file(path, "Market snapshot")
    return MarketSnapshot.model_validate(payload)