"""Populate the database with sample warehouses, products and stock.

Usage:  python seed_data.py            (safe to re-run; skips existing rows)
"""
from sqlalchemy import select

from app import database
from app.models import Base, MovementType, Product, StockLevel, Warehouse
from app.services import inventory

WAREHOUSES = [
    ("WH-EAST", "East Coast Hub", "Newark, NJ"),
    ("WH-WEST", "West Coast Hub", "Los Angeles, CA"),
    ("WH-CENT", "Central Depot", "Dallas, TX"),
]

# sku, name, description, low_stock_threshold
PRODUCTS = [
    ("LAP-001", "Laptop 14\"", "Lightweight 14-inch laptop", 10),
    ("PHN-002", "Smartphone X", "6.1-inch smartphone", 20),
    ("HDP-003", "Wireless Headphones", "Noise-cancelling over-ear", 15),
    ("KBD-004", "Mechanical Keyboard", "Hot-swappable, 75% layout", 8),
    ("MON-005", "27\" 4K Monitor", "IPS panel, USB-C", 5),
    ("CAB-006", "USB-C Cable 2m", "Braided charging cable", 50),
]

# sku -> {warehouse code: initial quantity}
STOCK = {
    "LAP-001": {"WH-EAST": 40, "WH-WEST": 25, "WH-CENT": 8},
    "PHN-002": {"WH-EAST": 120, "WH-WEST": 90},
    "HDP-003": {"WH-EAST": 60, "WH-CENT": 12},
    "KBD-004": {"WH-WEST": 30, "WH-CENT": 6},
    "MON-005": {"WH-EAST": 15, "WH-WEST": 4},
    "CAB-006": {"WH-EAST": 500, "WH-WEST": 300, "WH-CENT": 40},
}


def seed() -> None:
    Base.metadata.create_all(database.engine)
    with database.SessionLocal() as db:
        database.begin_write(db)
        whs = {}
        for code, name, loc in WAREHOUSES:
            w = db.scalar(select(Warehouse).where(Warehouse.code == code))
            if not w:
                w = Warehouse(code=code, name=name, location=loc)
                db.add(w)
                db.flush()
            whs[code] = w
        prods = {}
        for sku, name, desc, thr in PRODUCTS:
            p = db.scalar(select(Product).where(Product.sku == sku))
            if not p:
                p = Product(sku=sku, name=name, description=desc, low_stock_threshold=thr)
                db.add(p)
                db.flush()
            prods[sku] = p
        added = 0
        for sku, per_wh in STOCK.items():
            for code, qty in per_wh.items():
                p, w = prods[sku], whs[code]
                if db.get(StockLevel, (p.id, w.id)) is None:
                    inventory.change_on_hand(
                        db, p.id, w.id, qty, MovementType.incoming,
                        reason="initial seed stock", reference="seed",
                    )
                    added += 1
        db.commit()
    print(f"Seeded {len(WAREHOUSES)} warehouses, {len(PRODUCTS)} products, "
          f"{added} new stock rows.")


if __name__ == "__main__":
    seed()
