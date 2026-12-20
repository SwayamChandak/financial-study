"""Request bodies for the paper-trading API."""

from __future__ import annotations

from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, Field

Price = Annotated[Decimal, Field(gt=0, le=10_000_000, max_digits=12, decimal_places=2)]

Side = Literal["BUY", "SELL"]
OrderType = Literal["MARKET", "LIMIT", "SL", "SL_M"]
Product = Literal["CNC", "MIS"]


class OrderIn(BaseModel):
    client_order_id: str = Field(min_length=8, max_length=64)
    symbol: str = Field(min_length=1, max_length=32)
    side: Side
    order_type: OrderType = "MARKET"
    product: Product = "CNC"
    quantity: int = Field(ge=1, le=1_000_000)
    limit_price: Price | None = None
    trigger_price: Price | None = None
    stop_loss_price: Price | None = None
    target_price: Price | None = None


class OrderChange(BaseModel):
    quantity: int | None = Field(default=None, ge=1, le=1_000_000)
    limit_price: Price | None = None
    trigger_price: Price | None = None
