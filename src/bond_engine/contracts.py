# from __future__ import annotations

# from datetime import date, datetime
# from decimal import Decimal
# from enum import Enum
# from pydantic import BaseModel, ConfigDict, Field, model_validator


# class DayCountConvention(str, Enum):
#     ACT_360 = "ACT/360"
#     ACT_365F = "ACT/365F"
#     THIRTY_360 = "30/360"
#     THIRTY_E_360 = "30E/360"
#     ACT_ACT = "ACT/ACT"


# class BusinessDayConvention(str, Enum):
#     NONE = "NONE"
#     FOLLOWING = "FOLLOWING"
#     MODIFIED_FOLLOWING = "MODIFIED_FOLLOWING"
#     PRECEDING = "PRECEDING"


# class BondTermSheet(BaseModel):
#     model_config = ConfigDict(frozen=True, extra="forbid")

#     bond_id: str = Field(min_length=1)
#     currency: str = Field(min_length=3, max_length=3)
#     notional: Decimal = Field(gt=Decimal("0"))
#     coupon_rate: Decimal = Field(ge=Decimal("0"))
#     frequency: int = Field(ge=1, le=12)
#     issue_date: date
#     first_coupon_date: date
#     maturity_date: date
#     settlement_date: date
#     day_count: DayCountConvention = DayCountConvention.ACT_365F
#     business_day_convention: BusinessDayConvention = BusinessDayConvention.FOLLOWING
#     elasticity: Decimal = Field(default=Decimal("-0.50"))
#     baseline_demand: Decimal = Field(default=Decimal("100.00"), ge=Decimal("0"))

#     @model_validator(mode="after")
#     def validate_dates(self) -> "BondTermSheet":
#         if self.issue_date > self.first_coupon_date:
#             raise ValueError("issue_date cannot be after first_coupon_date")
#         if self.first_coupon_date > self.maturity_date:
#             raise ValueError("first_coupon_date cannot be after maturity_date")
#         if self.settlement_date >= self.maturity_date:
#             raise ValueError("settlement_date must be strictly before maturity_date")
#         return self


# class InstrumentMarketData(BaseModel):
#     model_config = ConfigDict(frozen=True, extra="forbid")

#     yield_to_maturity: Decimal = Field(gt=Decimal("-0.99"))
#     price_shock_pct: Decimal = Field(default=Decimal("0.0000"))


# class MarketSnapshot(BaseModel):
#     model_config = ConfigDict(frozen=True, extra="forbid")

#     as_of: datetime
#     quotes: dict[str, InstrumentMarketData] = Field(default_factory=dict)


# class PricedBondResult(BaseModel):
#     model_config = ConfigDict(frozen=True)

#     bond_id: str
#     clean_price: Decimal
#     accrued_interest: Decimal
#     dirty_price: Decimal
#     implied_yield: Decimal
#     adjusted_demand: Decimal


from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from enum import Enum
from typing import Annotated

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, model_validator

from bond_engine.precision import parse_finite_decimal


def _finite_decimal_validator(v: object) -> Decimal:
    return parse_finite_decimal(v, "decimal_field")


FiniteDecimal = Annotated[Decimal, BeforeValidator(_finite_decimal_validator)]


class DayCountConvention(str, Enum):
    ACT_360 = "ACT/360"
    ACT_365F = "ACT/365F"
    THIRTY_360 = "30/360"
    THIRTY_E_360 = "30E/360"
    ACT_ACT = "ACT/ACT"


class BusinessDayConvention(str, Enum):
    NONE = "NONE"
    FOLLOWING = "FOLLOWING"
    MODIFIED_FOLLOWING = "MODIFIED_FOLLOWING"
    PRECEDING = "PRECEDING"


class BondTermSheet(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", str_strip_whitespace=True)

    bond_id: str = Field(min_length=1, max_length=64)
    currency: str = Field(min_length=3, max_length=3, pattern=r"^[A-Z]{3}$")
    notional: FiniteDecimal = Field(gt=Decimal("0"))
    coupon_rate: FiniteDecimal = Field(ge=Decimal("0"), le=Decimal("10"))
    frequency: int = Field(ge=1, le=12)
    issue_date: date
    first_coupon_date: date
    maturity_date: date
    settlement_date: date
    day_count: DayCountConvention = DayCountConvention.ACT_365F
    business_day_convention: BusinessDayConvention = BusinessDayConvention.FOLLOWING
    elasticity: FiniteDecimal = Field(default=Decimal("-0.50"))
    baseline_demand: FiniteDecimal = Field(default=Decimal("100.00"), ge=Decimal("0"))

    @model_validator(mode="after")
    def validate_schedule_dates(self) -> "BondTermSheet":
        if self.issue_date > self.first_coupon_date:
            raise ValueError("issue_date cannot be after first_coupon_date")
        if self.first_coupon_date > self.maturity_date:
            raise ValueError("first_coupon_date cannot be after maturity_date")
        if self.settlement_date >= self.maturity_date:
            raise ValueError("settlement_date must be strictly before maturity_date")
        return self


class InstrumentMarketData(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    yield_to_maturity: FiniteDecimal = Field(gt=Decimal("-0.99"), lt=Decimal("10"))
    price_shock_pct: FiniteDecimal = Field(default=Decimal("0.0000"), gt=Decimal("-1.0"))


class MarketSnapshot(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    as_of: datetime
    quotes: dict[str, InstrumentMarketData] = Field(default_factory=dict)

    @model_validator(mode="after")
    def normalize_quotes_order(self) -> "MarketSnapshot":
        # Normalize timezone-aware or naive consistently and sort quote keys for determinism
        if self.as_of.tzinfo is None:
            normalized_ts = self.as_of.replace(tzinfo=timezone.utc)
        else:
            normalized_ts = self.as_of.astimezone(timezone.utc)
        object.__setattr__(self, "as_of", normalized_ts)
        object.__setattr__(self, "quotes", dict(sorted(self.quotes.items())))
        return self


class PricedBondResult(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    bond_id: str
    clean_price: FiniteDecimal
    accrued_interest: FiniteDecimal
    dirty_price: FiniteDecimal
    implied_yield: FiniteDecimal
    adjusted_demand: FiniteDecimal