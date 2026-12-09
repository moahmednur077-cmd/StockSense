import hashlib
import json

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.errors import Conflict, InsufficientStock, InvalidRequest, NotFound
from app.models import (
    MovementType, Reservation, ReservationItem, ReservationStatus, StockLevel,
)
from app.schemas import ReservationCreate
from app.services import inventory


def _hash(payload: ReservationCreate) -> str:
    body = payload.model_dump(mode="json")
    body["items"] = sorted(body["items"], key=lambda i: i["product_id"])
    return hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()


def create_reservation(
    db: Session, payload: ReservationCreate, idempotency_key: str | None
) -> tuple[Reservation, bool]:
    """Reserve stock for an order. Returns (reservation, replayed).

    Must run inside a write transaction (begin_write). Because that
    transaction holds the DB write lock, the availability check and the
    reserved-counter update below cannot interleave with another request.
    The UPDATE is also conditional, so correctness does not rely on the lock
    alone.
    """
    req_hash = _hash(payload)
    if idempotency_key:
        existing = db.execute(
            select(Reservation).where(Reservation.idempotency_key == idempotency_key)
        ).scalar_one_or_none()
        if existing:
            if existing.request_hash != req_hash:
                raise InvalidRequest(
                    "Idempotency-Key was already used with a different request body"
                )
            return existing, True

    inventory.require_warehouse(db, payload.warehouse_id)
    # Fixed order keeps behaviour deterministic (and deadlock-free on other DBs).
    for item in sorted(payload.items, key=lambda i: i.product_id):
        inventory.require_product(db, item.product_id)
        res = db.execute(
            update(StockLevel)
            .where(
                StockLevel.product_id == item.product_id,
                StockLevel.warehouse_id == payload.warehouse_id,
                StockLevel.on_hand - StockLevel.reserved >= item.quantity,
            )
            .values(reserved=StockLevel.reserved + item.quantity)
        )
        if res.rowcount != 1:
            stock = inventory.get_stock(db, item.product_id, payload.warehouse_id)
            raise InsufficientStock(
                f"insufficient available stock for product {item.product_id} in "
                f"warehouse {payload.warehouse_id}: requested {item.quantity}, "
                f"available {stock.available if stock else 0}"
            )

    reservation = Reservation(
        order_ref=payload.order_ref,
        warehouse_id=payload.warehouse_id,
        idempotency_key=idempotency_key,
        request_hash=req_hash,
        items=[
            ReservationItem(product_id=i.product_id, quantity=i.quantity)
            for i in payload.items
        ],
    )
    db.add(reservation)
    db.flush()
    return reservation, False


def get_reservation(db: Session, reservation_id: int) -> Reservation:
    r = db.get(Reservation, reservation_id)
    if not r:
        raise NotFound(f"reservation {reservation_id} not found")
    return r


def cancel_reservation(db: Session, reservation_id: int) -> Reservation:
    r = get_reservation(db, reservation_id)
    if r.status == ReservationStatus.cancelled:
        return r  # idempotent
    if r.status == ReservationStatus.fulfilled:
        raise Conflict("reservation is already fulfilled and cannot be cancelled")
    for item in r.items:
        res = db.execute(
            update(StockLevel)
            .where(
                StockLevel.product_id == item.product_id,
                StockLevel.warehouse_id == r.warehouse_id,
                StockLevel.reserved >= item.quantity,
            )
            .values(reserved=StockLevel.reserved - item.quantity)
        )
        if res.rowcount != 1:  # would indicate corrupted data
            raise Conflict(f"reserved counter inconsistent for product {item.product_id}")
    r.status = ReservationStatus.cancelled
    db.flush()
    return r


def fulfill_reservation(db: Session, reservation_id: int) -> Reservation:
    """Ship the reserved goods: removes them from on_hand and from reserved."""
    r = get_reservation(db, reservation_id)
    if r.status == ReservationStatus.fulfilled:
        return r
    if r.status == ReservationStatus.cancelled:
        raise Conflict("reservation is cancelled and cannot be fulfilled")
    for item in r.items:
        inventory.change_on_hand(
            db, item.product_id, r.warehouse_id, -item.quantity,
            MovementType.reservation_fulfilled,
            reference=r.order_ref, reservation_id=r.id,
            consume_reservation=item.quantity,
        )
    r.status = ReservationStatus.fulfilled
    db.flush()
    return r
