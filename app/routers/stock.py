from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import begin_write, get_db
from app.models import MovementType, Product, StockLevel, StockMovement, Warehouse
from app.schemas import (
    LowStockAlert, MovementCreate, MovementOut, ProductStockSummary, StockOut,
)
from app.services import inventory

router = APIRouter()


def _stock_query():
    return (
        select(StockLevel, Product, Warehouse)
        .join(Product, Product.id == StockLevel.product_id)
        .join(Warehouse, Warehouse.id == StockLevel.warehouse_id)
        .order_by(StockLevel.product_id, StockLevel.warehouse_id)
    )


def _to_out(s: StockLevel, p: Product, w: Warehouse) -> StockOut:
    return StockOut(
        product_id=p.id, sku=p.sku, warehouse_id=w.id, warehouse_code=w.code,
        on_hand=s.on_hand, reserved=s.reserved, available=s.available,
        low_stock_threshold=p.low_stock_threshold,
        low_stock=s.available <= p.low_stock_threshold,
        updated_at=s.updated_at,
    )


@router.get("/stock", response_model=list[StockOut], tags=["Stock"],
            summary="Stock levels per product per warehouse")
def list_stock(
    product_id: Optional[int] = None,
    warehouse_id: Optional[int] = None,
    db: Session = Depends(get_db),
):
    q = _stock_query()
    if product_id is not None:
        q = q.where(StockLevel.product_id == product_id)
    if warehouse_id is not None:
        q = q.where(StockLevel.warehouse_id == warehouse_id)
    return [_to_out(*row) for row in db.execute(q).all()]


@router.get("/products/{product_id}/stock", response_model=ProductStockSummary,
            tags=["Stock"], summary="Stock of one product across all warehouses")
def product_stock(product_id: int, db: Session = Depends(get_db)):
    p = inventory.require_product(db, product_id)
    rows = [
        _to_out(*r)
        for r in db.execute(_stock_query().where(StockLevel.product_id == product_id)).all()
    ]
    return ProductStockSummary(
        product_id=p.id, sku=p.sku,
        total_on_hand=sum(r.on_hand for r in rows),
        total_reserved=sum(r.reserved for r in rows),
        total_available=sum(r.available for r in rows),
        warehouses=rows,
    )


@router.get("/alerts/low-stock", response_model=list[LowStockAlert], tags=["Alerts"],
            summary="Product/warehouse pairs at or below the product's low-stock threshold")
def low_stock_alerts(warehouse_id: Optional[int] = None, db: Session = Depends(get_db)):
    q = _stock_query().where(
        (StockLevel.on_hand - StockLevel.reserved) <= Product.low_stock_threshold
    )
    if warehouse_id is not None:
        q = q.where(StockLevel.warehouse_id == warehouse_id)
    return [
        LowStockAlert(
            product_id=p.id, sku=p.sku, product_name=p.name, warehouse_id=w.id,
            warehouse_code=w.code, available=s.available, on_hand=s.on_hand,
            reserved=s.reserved, threshold=p.low_stock_threshold,
        )
        for s, p, w in db.execute(q).all()
    ]


@router.post("/movements", response_model=MovementOut, status_code=201, tags=["Movements"],
             summary="Record an incoming, outgoing or adjustment movement")
def create_movement(body: MovementCreate, db: Session = Depends(get_db)):
    begin_write(db)
    m = inventory.record_movement(
        db, type=body.type, product_id=body.product_id, warehouse_id=body.warehouse_id,
        quantity=body.quantity, reason=body.reason, reference=body.reference,
    )
    db.commit()
    return m


@router.get("/movements", response_model=list[MovementOut], tags=["Movements"],
            summary="Movement history (newest first)")
def list_movements(
    product_id: Optional[int] = None,
    warehouse_id: Optional[int] = None,
    type: Optional[MovementType] = None,
    limit: int = Query(100, ge=1, le=1000),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
):
    q = select(StockMovement).order_by(StockMovement.id.desc()).limit(limit).offset(offset)
    if product_id is not None:
        q = q.where(StockMovement.product_id == product_id)
    if warehouse_id is not None:
        q = q.where(StockMovement.warehouse_id == warehouse_id)
    if type is not None:
        q = q.where(StockMovement.type == type)
    return db.scalars(q).all()
