# # from __future__ import annotations

# # import argparse
# # import json
# # from pathlib import Path
# # from bond_engine.phases.phase0_io import load_market_snapshot, load_term_sheets


# # def main(argv: list[str] | None = None) -> int:
# #     parser = argparse.ArgumentParser()
# #     parser.add_argument("--input", required=True)
# #     parser.add_argument("--market", required=True)
# #     parser.add_argument("--output", required=False)
# #     args = parser.parse_args(argv)
# #     sheets = load_term_sheets(args.input)
# #     snap = load_market_snapshot(args.market)
# #     out = json.dumps(
# #         {"status": "phase0_ready", "instruments": len(sheets), "as_of": snap.as_of.isoformat()},
# #         indent=2,
# #     )
# #     if args.output:
# #         p = Path(args.output)
# #         p.parent.mkdir(parents=True, exist_ok=True)
# #         p.write_text(out + "\n", encoding="utf-8")
# #     print(out)
# #     return 0


# # if __name__ == "__main__":
# #     raise SystemExit(main())

# from __future__ import annotations

# import argparse
# import json
# import sys
# import tempfile
# from pathlib import Path

# from bond_engine.phases.phase0_io import load_market_snapshot, load_term_sheets


# def default_output_path() -> Path:
#     return Path(tempfile.gettempdir()) / "yubi_bond_engine" / "phase0_output.json"


# def build_parser() -> argparse.ArgumentParser:
#     parser = argparse.ArgumentParser(
#         prog="bond-engine",
#         description="High-Precision Bond Pricing Engine CLI (Phase 0)",
#     )
#     parser.add_argument(
#         "--input",
#         required=True,
#         help="Path to bond term sheets JSON file",
#     )
#     parser.add_argument(
#         "--market",
#         required=True,
#         help="Path to market snapshot JSON file",
#     )
#     parser.add_argument(
#         "--output",
#         required=False,
#         default=None,
#         help="Optional path to write JSON output",
#     )
#     return parser


# def main(argv: list[str] | None = None) -> int:
#     parser = build_parser()
#     args = parser.parse_args(argv)

#     try:
#         sheets = load_term_sheets(args.input)
#         snapshot = load_market_snapshot(args.market)
#     except Exception as exc:
#         print(f"ERROR: {exc}", file=sys.stderr)
#         return 1

#     matched_quotes = sum(1 for s in sheets if s.bond_id in snapshot.quotes)
#     output_payload = {
#         "phase": "phase0",
#         "status": "ready",
#         "as_of": snapshot.as_of.isoformat(),
#         "instruments_loaded": len(sheets),
#         "quotes_available": len(snapshot.quotes),
#         "matched_instruments": matched_quotes,
#         "bond_ids": [s.bond_id for s in sheets],
#     }

#     serialized = json.dumps(output_payload, indent=2, sort_keys=True)
#     if args.output:
#         out_path = Path(args.output)
#         out_path.parent.mkdir(parents=True, exist_ok=True)
#         out_path.write_text(serialized + "\n", encoding="utf-8")

#     print(serialized)
#     return 0


# if __name__ == "__main__":
#     raise SystemExit(main())

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

from bond_engine.phases.phase0_io import load_market_snapshot, load_term_sheets
from bond_engine.phases.phase4_batch import price_batch


def default_output_path() -> Path:
    return Path(tempfile.gettempdir()) / "yubi_bond_engine" / "pricing_output.json"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="bond-engine",
        description="High-Precision Bond Pricing Engine CLI",
    )
    parser.add_argument(
        "--input",
        required=True,
        help="Path to bond term sheets JSON file",
    )
    parser.add_argument(
        "--market",
        required=True,
        help="Path to market snapshot JSON file",
    )
    parser.add_argument(
        "--output",
        required=False,
        default=None,
        help="Optional path to write JSON output",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=1,
        help="Number of worker threads for batch pricing (default: 1 for strict determinism)",
    )
    parser.add_argument(
        "--quantize",
        action="store_true",
        help="Quantize output numeric fields to standard display quanta",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        sheets = load_term_sheets(args.input)
        snapshot = load_market_snapshot(args.market)
        report = price_batch(
            sheets=sheets,
            snapshot=snapshot,
            workers=args.workers,
            quantize_outputs=args.quantize,
        )
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    serialized = json.dumps(report.model_dump(mode="json"), indent=2, sort_keys=True)
    if args.output:
        out_path = Path(args.output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(serialized + "\n", encoding="utf-8")

    print(serialized)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())