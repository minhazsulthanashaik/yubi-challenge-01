from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
import time
from typing import Any, Iterable

from pydantic import BaseModel, ConfigDict

from bond_engine.contracts import BondTermSheet, MarketSnapshot
from bond_engine.phases.phase1_schedule import generate_cash_flow_schedule
from bond_engine.phases.phase2_valuation import price_from_yield
from bond_engine.phases.phase3_elasticity import simulate_price_shock
from bond_engine.precision import (
    DEFAULT_DEMAND_QUANTUM,
    DEFAULT_PRICE_QUANTUM,
    DEFAULT_RATE_QUANTUM,
    FiniteDecimal,
    INTERNAL_PRECISION,
    parse_finite_decimal,
    pricing_precision,
    quantize_decimal,
)


class BondPricingRecord(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    bond_id: str
    currency: str
    settlement_date: str
    quoted_in_market: bool
    clean_price: FiniteDecimal
    accrued_interest: FiniteDecimal
    dirty_price: FiniteDecimal
    yield_to_maturity: FiniteDecimal
    macaulay_duration: FiniteDecimal
    modified_duration: FiniteDecimal
    convexity: FiniteDecimal
    dv01: FiniteDecimal
    shocked_price: FiniteDecimal
    adjusted_demand: FiniteDecimal
    demand_change_pct: FiniteDecimal
    notional_demand_value: FiniteDecimal
    pricing_latency_ms: FiniteDecimal

    def financial_snapshot(self) -> dict[str, Any]:
        """Return all deterministic valuation and elasticity fields excluding runtime timing."""
        return self.model_dump(exclude={"pricing_latency_ms"})


class BatchBenchmarkSummary(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    instrument_count: int
    workers: int
    total_elapsed_ms: FiniteDecimal
    throughput_bonds_per_sec: FiniteDecimal
    latency_p50_ms: FiniteDecimal
    latency_p95_ms: FiniteDecimal
    latency_p99_ms: FiniteDecimal
    latency_max_ms: FiniteDecimal


class BatchPricingReport(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    status: str = "ok"
    as_of: str
    results: list[BondPricingRecord]
    benchmark: BatchBenchmarkSummary


def _percentile_ms(sorted_values: list[Decimal], pct: Decimal) -> Decimal:
    if not sorted_values:
        return Decimal("0")
    if len(sorted_values) == 1:
        return sorted_values[0]
    with pricing_precision(INTERNAL_PRECISION):
        rank = (pct / Decimal("100")) * Decimal(len(sorted_values) - 1)
        lower_idx = int(rank)
        upper_idx = min(lower_idx + 1, len(sorted_values) - 1)
        frac = rank - Decimal(lower_idx)
        return sorted_values[lower_idx] + frac * (
            sorted_values[upper_idx] - sorted_values[lower_idx]
        )


def price_single_bond(
    sheet: BondTermSheet,
    snapshot: MarketSnapshot,
    quantize_outputs: bool = False,
) -> BondPricingRecord:
    """Price a single bond deterministically and compute demand shock metrics."""
    t_start = time.perf_counter()

    quote = snapshot.quotes.get(sheet.bond_id)
    quoted = quote is not None
    ytm = quote.yield_to_maturity if quote is not None else sheet.coupon_rate
    shock_pct = quote.price_shock_pct if quote is not None else Decimal("0")

    schedule = generate_cash_flow_schedule(sheet, include_settled_or_past=True)
    valuation = price_from_yield(sheet, ytm, full_schedule=schedule)

    ref_price = (
        valuation.clean_price
        if valuation.clean_price > Decimal("0")
        else valuation.dirty_price
    )
    shock_res = simulate_price_shock(
        sheet=sheet,
        reference_price=ref_price,
        price_shock_pct=shock_pct,
    )

    elapsed_ms = parse_finite_decimal(
        (time.perf_counter() - t_start) * 1000.0, "pricing_latency_ms"
    )

    if quantize_outputs:
        clean_p = quantize_decimal(valuation.clean_price, DEFAULT_PRICE_QUANTUM)
        accrued = quantize_decimal(valuation.accrued_interest, DEFAULT_PRICE_QUANTUM)
        dirty_p = quantize_decimal(valuation.dirty_price, DEFAULT_PRICE_QUANTUM)
        ytm_out = quantize_decimal(valuation.yield_to_maturity, DEFAULT_RATE_QUANTUM)
        mac_d = quantize_decimal(valuation.macaulay_duration, DEFAULT_RATE_QUANTUM)
        mod_d = quantize_decimal(valuation.modified_duration, DEFAULT_RATE_QUANTUM)
        conv = quantize_decimal(valuation.convexity, DEFAULT_RATE_QUANTUM)
        dv01_out = quantize_decimal(valuation.dv01, DEFAULT_PRICE_QUANTUM)
        shock_p = quantize_decimal(shock_res.shocked_price, DEFAULT_PRICE_QUANTUM)
        adj_dem = quantize_decimal(shock_res.adjusted_demand, DEFAULT_DEMAND_QUANTUM)
        dem_chg = quantize_decimal(shock_res.demand_change_pct, DEFAULT_RATE_QUANTUM)
        not_dem = quantize_decimal(shock_res.notional_demand_value, DEFAULT_PRICE_QUANTUM)
        lat_ms = quantize_decimal(elapsed_ms, DEFAULT_PRICE_QUANTUM)
    else:
        clean_p = valuation.clean_price
        accrued = valuation.accrued_interest
        dirty_p = valuation.dirty_price
        ytm_out = valuation.yield_to_maturity
        mac_d = valuation.macaulay_duration
        mod_d = valuation.modified_duration
        conv = valuation.convexity
        dv01_out = valuation.dv01
        shock_p = shock_res.shocked_price
        adj_dem = shock_res.adjusted_demand
        dem_chg = shock_res.demand_change_pct
        not_dem = shock_res.notional_demand_value
        lat_ms = elapsed_ms

    return BondPricingRecord(
        bond_id=sheet.bond_id,
        currency=sheet.currency,
        settlement_date=sheet.settlement_date.isoformat(),
        quoted_in_market=quoted,
        clean_price=clean_p,
        accrued_interest=accrued,
        dirty_price=dirty_p,
        yield_to_maturity=ytm_out,
        macaulay_duration=mac_d,
        modified_duration=mod_d,
        convexity=conv,
        dv01=dv01_out,
        shocked_price=shock_p,
        adjusted_demand=adj_dem,
        demand_change_pct=dem_chg,
        notional_demand_value=not_dem,
        pricing_latency_ms=lat_ms,
    )


def price_batch(
    sheets: Iterable[BondTermSheet],
    snapshot: MarketSnapshot,
    workers: int = 1,
    quantize_outputs: bool = False,
) -> BatchPricingReport:
    """Price a collection of bond term sheets deterministically and collect throughput metrics."""
    if workers < 1:
        raise ValueError("workers must be at least 1")

    ordered_sheets = sorted(sheets, key=lambda s: s.bond_id)
    count = len(ordered_sheets)

    batch_start = time.perf_counter()
    if count == 0:
        records: list[BondPricingRecord] = []
    elif workers == 1 or count == 1:
        records = [
            price_single_bond(s, snapshot, quantize_outputs=quantize_outputs)
            for s in ordered_sheets
        ]
    else:
        with ThreadPoolExecutor(max_workers=min(workers, count)) as pool:
            futures = [
                pool.submit(price_single_bond, s, snapshot, quantize_outputs)
                for s in ordered_sheets
            ]
            records = [f.result() for f in futures]

    total_elapsed_sec = max(time.perf_counter() - batch_start, 1e-9)
    total_elapsed_ms = parse_finite_decimal(total_elapsed_sec * 1000.0, "total_elapsed_ms")

    sorted_records = sorted(records, key=lambda r: r.bond_id)
    latencies_sorted = sorted(r.pricing_latency_ms for r in sorted_records)

    with pricing_precision(INTERNAL_PRECISION):
        throughput = (
            Decimal(count) / parse_finite_decimal(total_elapsed_sec, "elapsed_sec")
            if count > 0
            else Decimal("0")
        )
        p50 = _percentile_ms(latencies_sorted, Decimal("50"))
        p95 = _percentile_ms(latencies_sorted, Decimal("95"))
        p99 = _percentile_ms(latencies_sorted, Decimal("99"))
        max_lat = latencies_sorted[-1] if latencies_sorted else Decimal("0")

    summary = BatchBenchmarkSummary(
        instrument_count=count,
        workers=workers,
        total_elapsed_ms=total_elapsed_ms,
        throughput_bonds_per_sec=throughput,
        latency_p50_ms=p50,
        latency_p95_ms=p95,
        latency_p99_ms=p99,
        latency_max_ms=max_lat,
    )

    return BatchPricingReport(
        status="ok",
        as_of=snapshot.as_of.isoformat(),
        results=sorted_records,
        benchmark=summary,
    )