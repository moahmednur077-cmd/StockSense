from fastapi import APIRouter, Depends, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import begin_write, get_db
from app.errors import Conflict, NotFound
from app.models import Product, Warehouse
from app.schemas import (
    ProductCreate, ProductOut, ProductUpdate, WarehouseCreate, WarehouseOut,
)

router = APIRouter()


@router.post("/products", response_model=ProductOut, status_code=201, tags=["Products"])
def create_product(body: ProductCreate, db: Session = Depends(get_db)):
    begin_write(db)
    product = Product(**body.model_dump())
    db.add(product)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise Conflict(f"product with sku '{body.sku}' already exists")
    return product


@router.get("/products", response_model=list[ProductOut], tags=["Products"])
def list_products(limit: int = 100, offset: int = 0, db: Session = Depends(get_db)):
    q = select(Product).order_by(Product.id).limit(min(limit, 500)).offset(offset)
    return db.scalars(q).all()


@router.get("/products/{product_id}", response_model=ProductOut, tags=["Products"])
def get_product(product_id: int, db: Session = Depends(get_db)):
    p = db.get(Product, product_id)
    if not p:
        raise NotFound(f"product {product_id} not found")
    return p


@router.patch("/products/{product_id}", response_model=ProductOut, tags=["Products"])
def update_product(product_id: int, body: ProductUpdate, db: Session = Depends(get_db)):
    begin_write(db)
    p = db.get(Product, product_id)
    if not p:
        raise NotFound(f"product {product_id} not found")
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(p, k, v)
    db.commit()
    return p


@router.post("/warehouses", response_model=WarehouseOut, status_code=201, tags=["Warehouses"])
def create_warehouse(body: WarehouseCreate, db: Session = Depends(get_db)):
    begin_write(db)
    w = Warehouse(**body.model_dump())
    db.add(w)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise Conflict(f"warehouse with code '{body.code}' already exists")
    return w


@router.get("/warehouses", response_model=list[WarehouseOut], tags=["Warehouses"])
def list_warehouses(db: Session = Depends(get_db)):
    return db.scalars(select(Warehouse).order_by(Warehouse.id)).all()


@router.get("/warehouses/{warehouse_id}", response_model=WarehouseOut, tags=["Warehouses"])
def get_warehouse(warehouse_id: int, db: Session = Depends(get_db)):
    w = db.get(Warehouse, warehouse_id)
    if not w:
        raise NotFound(f"warehouse {warehouse_id} not found")
    return w
