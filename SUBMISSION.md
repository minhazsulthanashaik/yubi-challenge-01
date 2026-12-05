# Problem 1: High-Precision Bond Pricing Engine

Candidate Name: Shaik Minhaz Sulthana
Institution & Roll Identifier: Vellore Institute of Technology (VIT-AP University) | 23BCE9237
GitHub Repository Link: https://github.com/minhazsulthanashaik/yubi-challenge-01.git
Target Commit Hash: acfd7a40105ad1b6fc7d30ffcd87741121d06314

## 1. Problem Definition
The engine prices fixed-income bonds deterministically and at high throughput across diverse term-sheet conventions, accrual/day-count rules, cash-flow schedules, valuation/risk metrics, and price elasticity of demand without binary floating-point drift or non-deterministic output ordering.

## 2. Solution Approach with Usecase
- Users provide a JSON array of bond term sheets and a JSON market snapshot containing yields and price shocks.
- Phase 0 validates schemas and normalizes inputs; Phase 1 generates schedules and day-count fractions; Phase 2 computes accrued interest, clean/dirty prices, yield-to-maturity (YTM), duration, convexity, and DV01; Phase 3 evaluates constant-elasticity demand shocks and clearing prices; Phase 4 executes deterministic single- or multi-worker batches with latency/throughput telemetry.
- Trade-off: Standard `Decimal` arithmetic (`34`-digit working context) and `ThreadPoolExecutor` over independent instruments were chosen over binary `float` or heavy distributed brokers to preserve exact financial determinism, simple local/container execution, and fast startup within the 3-minute run budget.

## 3. User Interface Design
The primary interface is a deterministic CLI (`python -m bond_engine.cli --input <bonds.json> --market <market.json> [--output <out.json>] [--workers N] [--quantize]`) emitting structured JSON (`status`, `as_of`, `results`, and `benchmark`) to stdout and optionally to disk.

## 4. System Architecture & Technical Approach
- **Domain & Math Formulation:** Day-count fractions $\alpha \in \mathbb{Q}_{\ge 0}$ cover `ACT/360`, `ACT/365F`, `30/360`, `30E/360`, and `ACT/ACT` with `NONE`, `FOLLOWING`, `MODIFIED_FOLLOWING`, and `PRECEDING` weekend rolls. Accrued interest accrues across the active coupon period prior to settlement; future cash flows discount via $DF_k(y) = (1 + y/f)^{-f t_k}$ computed with high-precision `Decimal` `ln`/`exp`, yielding $\text{Dirty} = \text{Clean} + \text{Accrued}$, Macaulay/Modified duration, convexity, and DV01. YTM solves $P(y) - P_{\text{target}} = 0$ via safeguarded Newton-Raphson with bisection fallback. Demand follows $Q(P) = Q_0 (P/P_0)^{\varepsilon_d}$ for shock simulation and bracketed bisection for supply-demand clearing.
- **Data Structures & Runtime:** Immutable Pydantic v2 models (`frozen=True`, `extra="forbid"`), custom `FiniteDecimal` validation rejecting `NaN`/`Inf`, canonical sorting by `bond_id`, and `ThreadPoolExecutor` batching.

## 5. Invariants, Concurrency & Edge Conditions
- **Invariants:** (1) $\text{Dirty} = \text{Clean} + \text{Accrued}$ within precision tolerance; (2) future cash flows occur strictly after `settlement_date` with non-decreasing payment dates; (3) bond price decreases monotonically with yield; (4) demand decreases monotonically with price when $\varepsilon_d < 0$; (5) financial outputs are identical across single-worker and multi-worker runs.
- **Edge Cases:** Settlement on coupon/issue boundaries, zero-coupon bonds, out-of-bracket yields/prices, negative/zero/positive elasticity, `NaN`/`Inf` rejection, duplicate `bond_id` detection, and clamped supply-demand clearing bounds.

## 6. Empirical Benchmarks & Performance Metrics
- **Environment:** Windows 11, Python 3.15.2, `benchmarks/run_benchmarks.py` synthetic batch (`N=500` bonds, `workers=1` vs `workers=4`).
- **Results (replace with measured run output):** `workers=1` elapsed `[X] ms` (`[Y]` bonds/s), p50 `[p50] ms`, p95 `[p95] ms`, p99 `[p99] ms`; `workers=4` elapsed `[X2] ms` (`[Y2]` bonds/s).

## 7. Trade-Off Analysis & Scalability Limits
- High-precision `Decimal` `ln`/`exp` and `34`-digit context prioritize numerical accuracy and zero float drift over raw C/SIMD speed. At 10x scale (`5,000+` bonds or high-frequency ticks), Python `Decimal` transcendental math and GIL/thread contention become bottlenecks; remediation is precomputing static schedules/discount tables, partitioning by `bond_id` shards across processes, or offloading inner loops to vectorized/compiled extensions.

## 8. AI Assistance Audit Log
- **AI Tools Used:** Gemini and Claude for architecture modularization, implementation, and test authoring.
- **Flawed Logic Diagnosed & Fixed:** (1) Initial `pyproject.toml` constrained `requires-python` to `<3.13`, failing on Python 3.15.2—fixed by updating to `>=3.11`; (2) `FiniteDecimal` was initially defined in `contracts.py` instead of `precision.py`—moved to `precision.py` and re-exported; (3) exact equality on `BondPricingRecord` across worker counts initially compared wall-clock `pricing_latency_ms`—added `financial_snapshot()` so determinism asserts on valuation and elasticity fields cleanly.