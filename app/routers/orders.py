from typing import Optional

from fastapi import APIRouter, Depends, Header, Query, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import begin_write, get_db
from app.models import Reservation, ReservationStatus, Transfer
from app.schemas import ReservationCreate, ReservationOut, TransferCreate, TransferOut
from app.services import reservations as rsvc
from app.services import transfers as tsvc

router = APIRouter()


@router.post(
    "/reservations", response_model=ReservationOut, status_code=201, tags=["Reservations"],
    summary="Reserve stock for an order",
    description=(
        "Reserves stock atomically (all items or none). Send an `Idempotency-Key` "
        "header to make retries safe: repeating the same key with the same body "
        "returns the original reservation (200, `Idempotent-Replayed: true`); the "
        "same key with a different body returns 422. Fails with 409 if any item "
        "lacks available stock."
    ),
)
def create_reservation(
    body: ReservationCreate,
    response: Response,
    idempotency_key: Optional[str] = Header(default=None, max_length=255),
    db: Session = Depends(get_db),
):
    begin_write(db)
    reservation, replayed = rsvc.create_reservation(db, body, idempotency_key)
    db.commit()
    if replayed:
        response.status_code = 200
        response.headers["Idempotent-Replayed"] = "true"
    return reservation


@router.get("/reservations", response_model=list[ReservationOut], tags=["Reservations"])
def list_reservations(
    status: Optional[ReservationStatus] = None,
    order_ref: Optional[str] = None,
    limit: int = Query(100, ge=1, le=1000),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
):
    q = select(Reservation).order_by(Reservation.id.desc()).limit(limit).offset(offset)
    if status is not None:
        q = q.where(Reservation.status == status)
    if order_ref is not None:
        q = q.where(Reservation.order_ref == order_ref)
    return db.scalars(q).all()


@router.get("/reservations/{reservation_id}", response_model=ReservationOut,
            tags=["Reservations"])
def get_reservation(reservation_id: int, db: Session = Depends(get_db)):
    return rsvc.get_reservation(db, reservation_id)


@router.post("/reservations/{reservation_id}/cancel", response_model=ReservationOut,
             tags=["Reservations"], summary="Cancel a reservation and release its stock")
def cancel_reservation(reservation_id: int, db: Session = Depends(get_db)):
    begin_write(db)
    r = rsvc.cancel_reservation(db, reservation_id)
    db.commit()
    return r


@router.post("/reservations/{reservation_id}/fulfill", response_model=ReservationOut,
             tags=["Reservations"],
             summary="Ship a reservation: deduct stock and record outgoing movements")
def fulfill_reservation(reservation_id: int, db: Session = Depends(get_db)):
    begin_write(db)
    r = rsvc.fulfill_reservation(db, reservation_id)
    db.commit()
    return r


@router.post("/transfers", response_model=TransferOut, status_code=201, tags=["Transfers"],
             summary="Transfer available stock between warehouses")
def create_transfer(body: TransferCreate, db: Session = Depends(get_db)):
    begin_write(db)
    t = tsvc.create_transfer(db, body)
    db.commit()
    return t


@router.get("/transfers", response_model=list[TransferOut], tags=["Transfers"])
def list_transfers(
    product_id: Optional[int] = None,
    limit: int = Query(100, ge=1, le=1000),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
):
    q = select(Transfer).order_by(Transfer.id.desc()).limit(limit).offset(offset)
    if product_id is not None:
        q = q.where(Transfer.product_id == product_id)
    return db.scalars(q).all()


@router.get("/transfers/{transfer_id}", response_model=TransferOut, tags=["Transfers"])
def get_transfer(transfer_id: int, db: Session = Depends(get_db)):
    return tsvc.get_transfer(db, transfer_id)
