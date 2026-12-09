from sqlalchemy.orm import Session

from app.errors import NotFound
from app.models import MovementType, Transfer
from app.schemas import TransferCreate
from app.services import inventory


def create_transfer(db: Session, p: TransferCreate) -> Transfer:
    """Move stock between warehouses; both sides commit together or not at all.

    Only *available* stock (on_hand - reserved) can be moved, so a transfer
    can never take stock that is promised to an order.
    """
    inventory.require_product(db, p.product_id)
    inventory.require_warehouse(db, p.from_warehouse_id)
    inventory.require_warehouse(db, p.to_warehouse_id)

    t = Transfer(
        product_id=p.product_id, from_warehouse_id=p.from_warehouse_id,
        to_warehouse_id=p.to_warehouse_id, quantity=p.quantity, note=p.note,
    )
    db.add(t)
    db.flush()
    ref = f"transfer:{t.id}"
    inventory.change_on_hand(
        db, p.product_id, p.from_warehouse_id, -p.quantity,
        MovementType.transfer_out, reason=p.note, reference=ref, transfer_id=t.id,
    )
    inventory.change_on_hand(
        db, p.product_id, p.to_warehouse_id, p.quantity,
        MovementType.transfer_in, reason=p.note, reference=ref, transfer_id=t.id,
    )
    return t


def get_transfer(db: Session, transfer_id: int) -> Transfer:
    t = db.get(Transfer, transfer_id)
    if not t:
        raise NotFound(f"transfer {transfer_id} not found")
    return t
