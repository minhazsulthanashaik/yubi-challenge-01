<!-- # High-Precision Bond Pricing Engine

Run tests: make test or pytest
Run CLI: make run -->


# High-Precision Bond Pricing Engine (`yubi-challenge-01`)

Deterministic, high-throughput bond pricing engine handling term-sheet conventions, day-count fractions, cash-flow schedules, valuation/yield/risk metrics, and price elasticity of demand.

## One-Command Execution (Local)

Run the full end-to-end sample pricing workflow from the repository root:

```powershell
& "C:\Program Files\Python315\python.exe" -m bond_engine.cli --input data/sample/bonds_sample.json --market data/sample/market_sample.json --output pricing_output.json