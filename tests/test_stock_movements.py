def test_incoming_outgoing_adjustment_and_history(api):
    p, w = api.product(), api.warehouse()
    assert api.move("incoming", p, w, 50).status_code == 201
    assert api.move("outgoing", p, w, 20).status_code == 201
    assert api.move("adjustment", p, w, -3, reason="damaged").status_code == 201
    assert api.move("adjustment", p, w, 1, reason="recount").status_code == 201

    s = api.stock(p, w)
    assert (s["on_hand"], s["reserved"], s["available"]) == (28, 0, 28)

    hist = api.c.get("/movements", params={"product_id": p}).json()
    assert [m["type"] for m in hist] == ["adjustment", "adjustment", "outgoing", "incoming"]
    assert [m["quantity_delta"] for m in hist] == [1, -3, -20, 50]
    assert hist[0]["quantity_before"] == 27 and hist[0]["quantity_after"] == 28


def test_cannot_go_negative(api):
    p, w = api.product(), api.warehouse()
    api.move("incoming", p, w, 5)
    r = api.move("outgoing", p, w, 6)
    assert r.status_code == 409 and r.json()["error"] == "insufficient_stock"
    assert api.move("adjustment", p, w, -6, reason="x").status_code == 409
    assert api.stock(p, w)["on_hand"] == 5
    assert len(api.c.get("/movements").json()) == 1  # failed attempts leave no history


def test_outgoing_cannot_consume_reserved_stock(api):
    p, w = api.product(), api.warehouse()
    api.move("incoming", p, w, 10)
    assert api.reserve(w, [(p, 8)]).status_code == 201
    assert api.move("outgoing", p, w, 3).status_code == 409
    assert api.move("outgoing", p, w, 2).status_code == 201


def test_validation_and_unknown_ids(api):
    p, w = api.product(), api.warehouse()
    assert api.move("incoming", p, w, 0).status_code == 422
    assert api.move("adjustment", p, w, 5).status_code == 422  # reason required
    assert api.move("transfer_in", p, w, 5).status_code == 422
    assert api.move("incoming", 999, w, 5).status_code == 404
    assert api.move("incoming", p, 999, 5).status_code == 404


def test_duplicate_sku_and_warehouse_code(api):
    api.product("A")
    api.warehouse("W")
    assert api.c.post("/products", json={"sku": "A", "name": "x"}).status_code == 409
    assert api.c.post("/warehouses", json={"code": "W", "name": "x"}).status_code == 409


def test_low_stock_alerts(api):
    p, w1, w2 = api.product(threshold=10), api.warehouse("W1"), api.warehouse("W2")
    api.move("incoming", p, w1, 50)
    api.move("incoming", p, w2, 12)
    assert api.c.get("/alerts/low-stock").json() == []
    api.reserve(w2, [(p, 3)])  # available 9 <= 10
    alerts = api.c.get("/alerts/low-stock").json()
    assert len(alerts) == 1
    assert alerts[0]["warehouse_id"] == w2 and alerts[0]["available"] == 9
    assert api.stock(p, w2)["low_stock"] is True
    assert api.stock(p, w1)["low_stock"] is False


def test_product_stock_summary(api):
    p, w1, w2 = api.product(), api.warehouse("W1"), api.warehouse("W2")
    api.move("incoming", p, w1, 10)
    api.move("incoming", p, w2, 5)
    api.reserve(w1, [(p, 4)])
    s = api.c.get(f"/products/{p}/stock").json()
    assert (s["total_on_hand"], s["total_reserved"], s["total_available"]) == (15, 4, 11)
    assert len(s["warehouses"]) == 2
