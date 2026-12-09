"""Stock primitives shared by movements, reservations and transfers.

All functions here assume the caller already opened a write transaction with
``begin_write``; they never commit.
"""
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.errors import InsufficientStock, NotFound
from app.models import MovementType, Product, StockLevel, StockMovement, Warehouse


def require_product(db: Session, product_id: int) -> Product:
    p = db.get(Product, product_id)
    if not p:
        raise NotFound(f"product {product_id} not found")
    return p


def require_warehouse(db: Session, warehouse_id: int) -> Warehouse:
    w = db.get(Warehouse, warehouse_id)
    if not w:
        raise NotFound(f"warehouse {warehouse_id} not found")
    return w


def ensure_stock_row(db: Session, product_id: int, warehouse_id: int) -> None:
    db.execute(
        StockLevel.__table__.insert().prefix_with("OR IGNORE").values(
            product_id=product_id, warehouse_id=warehouse_id, on_hand=0, reserved=0
        )
    )


def get_stock(db: Session, product_id: int, warehouse_id: int) -> StockLevel | None:
    row = db.execute(
        select(StockLevel).where(
            StockLevel.product_id == product_id, StockLevel.warehouse_id == warehouse_id
        ).execution_options(populate_existing=True)
    ).scalar_one_or_none()
    return row


def change_on_hand(
    db: Session,
    product_id: int,
    warehouse_id: int,
    delta: int,
    mtype: MovementType,
    *,
    reason: str | None = None,
    reference: str | None = None,
    transfer_id: int | None = None,
    reservation_id: int | None = None,
    consume_reservation: int = 0,
) -> StockMovement:
    """Atomically add ``delta`` to on_hand and write the ledger entry.

    The UPDATE only matches when the result keeps ``on_hand - reserved >= 0``
    after also releasing ``consume_reservation`` units of reserved stock, so a
    decrease can never dip into stock promised to other orders.
    """
    if delta > 0:
        ensure_stock_row(db, product_id, warehouse_id)
    stock = get_stock(db, product_id, warehouse_id)
    before = stock.on_hand if stock else 0

    res = db.execute(
        update(StockLevel)
        .where(
            StockLevel.product_id == product_id,
            StockLevel.warehouse_id == warehouse_id,
            StockLevel.on_hand + delta - (StockLevel.reserved - consume_reservation) >= 0,
            StockLevel.reserved >= consume_reservation,
        )
        .values(
            on_hand=StockLevel.on_hand + delta,
            reserved=StockLevel.reserved - consume_reservation,
        )
    )
    if res.rowcount != 1:
        avail = stock.available if stock else 0
        raise InsufficientStock(
            f"insufficient available stock for product {product_id} in warehouse "
            f"{warehouse_id}: requested {abs(delta)}, available {avail}"
        )
    movement = StockMovement(
        product_id=product_id, warehouse_id=warehouse_id, type=mtype,
        quantity_delta=delta, quantity_before=before, quantity_after=before + delta,
        reason=reason, reference=reference, transfer_id=transfer_id,
        reservation_id=reservation_id,
    )
    db.add(movement)
    db.flush()
    return movement


def record_movement(db: Session, *, type, product_id, warehouse_id, quantity, reason, reference):
    require_product(db, product_id)
    require_warehouse(db, warehouse_id)
    if type == MovementType.outgoing:
        delta = -quantity
    else:  # incoming (positive) or adjustment (signed)
        delta = quantity
    return change_on_hand(
        db, product_id, warehouse_id, delta, type, reason=reason, reference=reference
    )
