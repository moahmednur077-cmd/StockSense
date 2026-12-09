import pytest
from fastapi.testclient import TestClient

from app import database
from app.main import app
from app.models import Base


@pytest.fixture()
def client(tmp_path):
    """Fresh file-based SQLite DB per test (file-based so threads share it)."""
    engine = database.make_engine(f"sqlite:///{tmp_path / 'test.db'}")
    Base.metadata.create_all(engine)
    Session = database.sessionmaker(bind=engine, expire_on_commit=False)

    def override():
        db = Session()
        try:
            yield db
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    app.dependency_overrides[database.get_db] = override
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()
    engine.dispose()


class Api:
    """Small helpers to set up data through the public API."""

    def __init__(self, c):
        self.c = c

    def product(self, sku="P1", threshold=5):
        r = self.c.post("/products", json={"sku": sku, "name": sku, "low_stock_threshold": threshold})
        assert r.status_code == 201, r.text
        return r.json()["id"]

    def warehouse(self, code="W1"):
        r = self.c.post("/warehouses", json={"code": code, "name": code})
        assert r.status_code == 201, r.text
        return r.json()["id"]

    def move(self, type, product, wh, qty, reason=None):
        return self.c.post("/movements", json={
            "type": type, "product_id": product, "warehouse_id": wh,
            "quantity": qty, "reason": reason,
        })

    def stock(self, product, wh):
        rows = self.c.get("/stock", params={"product_id": product, "warehouse_id": wh}).json()
        return rows[0] if rows else None

    def reserve(self, wh, items, ref="O-1", key=None):
        headers = {"Idempotency-Key": key} if key else {}
        return self.c.post("/reservations", headers=headers, json={
            "order_ref": ref, "warehouse_id": wh,
            "items": [{"product_id": p, "quantity": q} for p, q in items],
        })


@pytest.fixture()
def api(client):
    return Api(client)
