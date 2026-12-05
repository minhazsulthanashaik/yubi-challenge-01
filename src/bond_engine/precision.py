from __future__ import annotations

from contextlib import contextmanager
from decimal import Context, Decimal, InvalidOperation, ROUND_HALF_EVEN, localcontext
from typing import Annotated, Iterator

from pydantic import BeforeValidator

INTERNAL_PRECISION: int = 34
DEFAULT_PRICE_QUANTUM: Decimal = Decimal("0.000001")
DEFAULT_RATE_QUANTUM: Decimal = Decimal("0.00000001")
DEFAULT_DEMAND_QUANTUM: Decimal = Decimal("0.01")


def get_pricing_context(precision: int = INTERNAL_PRECISION) -> Context:
    """Return a deterministic Decimal context configured for financial precision."""
    if precision < 16:
        raise ValueError("Internal pricing precision must be at least 16 digits")
    ctx = Context(prec=precision, rounding=ROUND_HALF_EVEN)
    ctx.traps[InvalidOperation] = True
    return ctx


@contextmanager
def pricing_precision(precision: int = INTERNAL_PRECISION) -> Iterator[Context]:
    """Context manager applying deterministic precision and ROUND_HALF_EVEN."""
    ctx = get_pricing_context(precision=precision)
    with localcontext(ctx) as active_ctx:
        yield active_ctx


def parse_finite_decimal(value: object, field_name: str = "value") -> Decimal:
    """Convert numeric/string input into a finite Decimal without binary-float noise."""
    if isinstance(value, bool):
        raise ValueError(f"{field_name} cannot be a boolean")
    if isinstance(value, Decimal):
        dec = value
    elif isinstance(value, int):
        dec = Decimal(value)
    elif isinstance(value, float):
        # Convert via str() so binary float representation artifacts are explicit
        dec = Decimal(str(value))
    elif isinstance(value, str):
        stripped = value.strip()
        if not stripped:
            raise ValueError(f"{field_name} cannot be empty")
        try:
            dec = Decimal(stripped)
        except InvalidOperation as exc:
            raise ValueError(f"{field_name} is not a valid decimal: {value!r}") from exc
    else:
        raise ValueError(f"{field_name} has unsupported type: {type(value).__name__}")

    if not dec.is_finite():
        raise ValueError(f"{field_name} must be finite (NaN or Infinity is not allowed)")
    return dec


def _finite_decimal_validator(v: object) -> Decimal:
    return parse_finite_decimal(v, "decimal_field")


FiniteDecimal = Annotated[Decimal, BeforeValidator(_finite_decimal_validator)]


def quantize_decimal(
    value: Decimal,
    quantum: Decimal = DEFAULT_PRICE_QUANTUM,
    rounding: str = ROUND_HALF_EVEN,
) -> Decimal:
    """Quantize a finite Decimal to a target scale using deterministic rounding."""
    finite = parse_finite_decimal(value, "value")
    with pricing_precision():
        return finite.quantize(quantum, rounding=rounding)