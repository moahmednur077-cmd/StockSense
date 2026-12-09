from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models import MovementType, ReservationStatus


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ---- products / warehouses -------------------------------------------------
class ProductCreate(BaseModel):
    sku: str = Field(min_length=1, max_length=64, examples=["SKU-1001"])
    name: str = Field(min_length=1, max_length=255)
    description: Optional[str] = None
    low_stock_threshold: int = Field(default=5, ge=0)


class ProductUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=255)
    description: Optional[str] = None
    low_stock_threshold: Optional[int] = Field(default=None, ge=0)


class ProductOut(ORM):
    id: int
    sku: str
    name: str
    description: Optional[str]
    low_stock_threshold: int
    created_at: datetime


class WarehouseCreate(BaseModel):
    code: str = Field(min_length=1, max_length=32, examples=["WH-EAST"])
    name: str = Field(min_length=1, max_length=255)
    location: Optional[str] = None


class WarehouseOut(ORM):
    id: int
    code: str
    name: str
    location: Optional[str]
    created_at: datetime


# ---- stock -----------------------------------------------------------------
class StockOut(BaseModel):
    product_id: int
    sku: str
    warehouse_id: int
    warehouse_code: str
    on_hand: int
    reserved: int
    available: int
    low_stock_threshold: int
    low_stock: bool
    updated_at: datetime


class ProductStockSummary(BaseModel):
    product_id: int
    sku: str
    total_on_hand: int
    total_reserved: int
    total_available: int
    warehouses: list[StockOut]


class LowStockAlert(BaseModel):
    product_id: int
    sku: str
    product_name: str
    warehouse_id: int
    warehouse_code: str
    available: int
    on_hand: int
    reserved: int
    threshold: int


# ---- movements -------------------------------------------------------------
class MovementCreate(BaseModel):
    type: MovementType
    product_id: int
    warehouse_id: int
    quantity: int = Field(
        description="Positive for incoming/outgoing. For adjustment, a signed non-zero delta."
    )
    reason: Optional[str] = None
    reference: Optional[str] = Field(default=None, max_length=128)

    @model_validator(mode="after")
    def _check(self):
        if self.type not in (
            MovementType.incoming, MovementType.outgoing, MovementType.adjustment
        ):
            raise ValueError(
                "type must be incoming, outgoing or adjustment "
                "(use /transfers and /reservations for the other movement types)"
            )
        if self.type == MovementType.adjustment:
            if self.quantity == 0:
                raise ValueError("adjustment quantity must be non-zero")
            if not self.reason:
                raise ValueError("adjustment requires a reason")
        elif self.quantity <= 0:
            raise ValueError("quantity must be positive")
        return self


class MovementOut(ORM):
    id: int
    product_id: int
    warehouse_id: int
    type: MovementType
    quantity_delta: int
    quantity_before: int
    quantity_after: int
    reason: Optional[str]
    reference: Optional[str]
    transfer_id: Optional[int]
    reservation_id: Optional[int]
    created_at: datetime


# ---- reservations ----------------------------------------------------------
class ReservationItemIn(BaseModel):
    product_id: int
    quantity: int = Field(gt=0)


class ReservationCreate(BaseModel):
    order_ref: str = Field(min_length=1, max_length=128, examples=["ORDER-5001"])
    warehouse_id: int
    items: list[ReservationItemIn] = Field(min_length=1)

    @model_validator(mode="after")
    def _unique_products(self):
        ids = [i.product_id for i in self.items]
        if len(ids) != len(set(ids)):
            raise ValueError("each product may appear only once in items")
        return self


class ReservationItemOut(ORM):
    product_id: int
    quantity: int


class ReservationOut(ORM):
    id: int
    order_ref: str
    warehouse_id: int
    status: ReservationStatus
    idempotency_key: Optional[str]
    items: list[ReservationItemOut]
    created_at: datetime
    updated_at: datetime


# ---- transfers -------------------------------------------------------------
class TransferCreate(BaseModel):
    product_id: int
    from_warehouse_id: int
    to_warehouse_id: int
    quantity: int = Field(gt=0)
    note: Optional[str] = None

    @model_validator(mode="after")
    def _different(self):
        if self.from_warehouse_id == self.to_warehouse_id:
            raise ValueError("source and destination warehouses must differ")
        return self


class TransferOut(ORM):
    id: int
    product_id: int
    from_warehouse_id: int
    to_warehouse_id: int
    quantity: int
    note: Optional[str]
    created_at: datetime
