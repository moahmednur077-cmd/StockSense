def test_transfer_moves_stock_and_records_both_movements(api):
    p, w1, w2 = api.product(), api.warehouse("W1"), api.warehouse("W2")
    api.move("incoming", p, w1, 10)
    r = api.c.post("/transfers", json={
        "product_id": p, "from_warehouse_id": w1, "to_warehouse_id": w2,
        "quantity": 4, "note": "rebalance"})
    assert r.status_code == 201
    tid = r.json()["id"]
    assert api.stock(p, w1)["on_hand"] == 6
    assert api.stock(p, w2)["on_hand"] == 4

    moves = api.c.get("/movements", params={"type": "transfer_out"}).json()
    assert moves[0]["transfer_id"] == tid and moves[0]["quantity_delta"] == -4
    moves = api.c.get("/movements", params={"type": "transfer_in"}).json()
    assert moves[0]["transfer_id"] == tid and moves[0]["quantity_delta"] == 4
    assert api.c.get(f"/transfers/{tid}").json()["quantity"] == 4
    assert len(api.c.get("/transfers").json()) == 1


def test_transfer_limited_to_available_stock(api):
    p, w1, w2 = api.product(), api.warehouse("W1"), api.warehouse("W2")
    api.move("incoming", p, w1, 10)
    api.reserve(w1, [(p, 7)])
    r = api.c.post("/transfers", json={
        "product_id": p, "from_warehouse_id": w1, "to_warehouse_id": w2, "quantity": 4})
    assert r.status_code == 409
    # failed transfer leaves no trace anywhere
    assert api.stock(p, w1)["on_hand"] == 10
    assert api.stock(p, w2) is None
    assert api.c.get("/transfers").json() == []
    assert len(api.c.get("/movements").json()) == 1


def test_transfer_validation(api):
    p, w1, w2 = api.product(), api.warehouse("W1"), api.warehouse("W2")
    api.move("incoming", p, w1, 10)
    base = {"product_id": p, "from_warehouse_id": w1, "to_warehouse_id": w2, "quantity": 1}
    assert api.c.post("/transfers", json={**base, "to_warehouse_id": w1}).status_code == 422
    assert api.c.post("/transfers", json={**base, "quantity": 0}).status_code == 422
    assert api.c.post("/transfers", json={**base, "to_warehouse_id": 999}).status_code == 404
    assert api.c.get("/transfers/999").status_code == 404
