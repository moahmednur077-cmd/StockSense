import threading

from fastapi.testclient import TestClient

from app.main import app


def test_reserve_and_cancel_releases_stock(api):
    p, w = api.product(), api.warehouse()
    api.move("incoming", p, w, 10)
    r = api.reserve(w, [(p, 6)])
    assert r.status_code == 201 and r.json()["status"] == "active"
    s = api.stock(p, w)
    assert (s["on_hand"], s["reserved"], s["available"]) == (10, 6, 4)

    rid = r.json()["id"]
    c = api.c.post(f"/reservations/{rid}/cancel")
    assert c.status_code == 200 and c.json()["status"] == "cancelled"
    s = api.stock(p, w)
    assert (s["reserved"], s["available"]) == (0, 10)

    # cancelling twice must not release twice
    assert api.c.post(f"/reservations/{rid}/cancel").status_code == 200
    assert api.stock(p, w)["reserved"] == 0


def test_reserve_more_than_available_rejected(api):
    p, w = api.product(), api.warehouse()
    api.move("incoming", p, w, 5)
    r = api.reserve(w, [(p, 6)])
    assert r.status_code == 409 and r.json()["error"] == "insufficient_stock"
    assert api.reserve(w, [(p, 5)]).status_code == 201
    assert api.reserve(w, [(p, 1)]).status_code == 409


def test_multi_item_reservation_is_all_or_nothing(api):
    p1, p2, w = api.product("A"), api.product("B"), api.warehouse()
    api.move("incoming", p1, w, 10)
    api.move("incoming", p2, w, 1)
    assert api.reserve(w, [(p1, 5), (p2, 2)]).status_code == 409
    assert api.stock(p1, w)["reserved"] == 0  # first item was rolled back
    assert api.c.get("/reservations").json() == []


def test_reserve_unknown_stock_or_ids(api):
    p, w = api.product(), api.warehouse()
    assert api.reserve(w, [(p, 1)]).status_code == 409  # no stock row yet
    assert api.reserve(999, [(p, 1)]).status_code == 404
    assert api.reserve(w, [(999, 1)]).status_code == 404
    assert api.reserve(w, [(p, 1), (p, 2)]).status_code == 422  # duplicate product
    assert api.reserve(w, []).status_code == 422


def test_fulfill_reservation(api):
    p, w = api.product(), api.warehouse()
    api.move("incoming", p, w, 10)
    rid = api.reserve(w, [(p, 4)], ref="ORD-9").json()["id"]
    f = api.c.post(f"/reservations/{rid}/fulfill")
    assert f.status_code == 200 and f.json()["status"] == "fulfilled"
    s = api.stock(p, w)
    assert (s["on_hand"], s["reserved"]) == (6, 0)
    last = api.c.get("/movements", params={"product_id": p}).json()[0]
    assert last["type"] == "reservation_fulfilled" and last["quantity_delta"] == -4
    assert last["reservation_id"] == rid and last["reference"] == "ORD-9"
    assert api.c.post(f"/reservations/{rid}/cancel").status_code == 409


def test_idempotent_reservation(api):
    p, w = api.product(), api.warehouse()
    api.move("incoming", p, w, 10)
    r1 = api.reserve(w, [(p, 4)], key="k-1")
    r2 = api.reserve(w, [(p, 4)], key="k-1")
    assert r1.status_code == 201 and r2.status_code == 200
    assert r2.headers["Idempotent-Replayed"] == "true"
    assert r1.json()["id"] == r2.json()["id"]
    assert api.stock(p, w)["reserved"] == 4  # reserved once only
    # same key, different body
    assert api.reserve(w, [(p, 5)], key="k-1").status_code == 422
    # no key -> independent reservations
    assert api.reserve(w, [(p, 1)]).status_code == 201
    assert api.reserve(w, [(p, 1)]).status_code == 201
    assert api.stock(p, w)["reserved"] == 6


def test_idempotent_replay_after_cancel_does_not_re_reserve(api):
    p, w = api.product(), api.warehouse()
    api.move("incoming", p, w, 10)
    rid = api.reserve(w, [(p, 4)], key="k").json()["id"]
    api.c.post(f"/reservations/{rid}/cancel")
    again = api.reserve(w, [(p, 4)], key="k")
    assert again.status_code == 200 and again.json()["status"] == "cancelled"
    assert api.stock(p, w)["reserved"] == 0


def _run_threads(n, fn):
    barrier = threading.Barrier(n)
    results = [None] * n

    def worker(i):
        barrier.wait()  # release all threads at once
        results[i] = fn(i)

    ts = [threading.Thread(target=worker, args=(i,)) for i in range(n)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    return results


def test_simultaneous_reservations_never_oversell(api):
    """30 concurrent requests of 3 units against 20 available: exactly 6 succeed."""
    p, w = api.product(), api.warehouse()
    api.move("incoming", p, w, 20)

    # Each thread gets its own client (own connection), like separate API callers.
    def attempt(i):
        with TestClient(app) as c:
            r = c.post("/reservations", json={
                "order_ref": f"O-{i}", "warehouse_id": w,
                "items": [{"product_id": p, "quantity": 3}],
            })
            return r.status_code

    codes = _run_threads(30, attempt)
    assert codes.count(201) == 6, codes
    assert codes.count(409) == 24, codes
    s = api.stock(p, w)
    assert (s["on_hand"], s["reserved"], s["available"]) == (20, 18, 2)
    assert len(api.c.get("/reservations", params={"status": "active"}).json()) == 6


def test_simultaneous_idempotent_requests_create_one_reservation(api):
    p, w = api.product(), api.warehouse()
    api.move("incoming", p, w, 10)

    def attempt(_):
        with TestClient(app) as c:
            r = c.post("/reservations", headers={"Idempotency-Key": "same"}, json={
                "order_ref": "O-1", "warehouse_id": w,
                "items": [{"product_id": p, "quantity": 4}],
            })
            return r.status_code, r.json()["id"]

    results = _run_threads(10, attempt)
    assert sorted(c for c, _ in results) == [200] * 9 + [201]
    assert len({i for _, i in results}) == 1
    assert api.stock(p, w)["reserved"] == 4


def test_concurrent_reserve_and_transfer_stay_consistent(api):
    """Reservations and transfers racing for the same stock never break invariants."""
    p, w1, w2 = api.product(), api.warehouse("W1"), api.warehouse("W2")
    api.move("incoming", p, w1, 10)

    def attempt(i):
        with TestClient(app) as c:
            if i % 2:
                r = c.post("/reservations", json={
                    "order_ref": f"O-{i}", "warehouse_id": w1,
                    "items": [{"product_id": p, "quantity": 2}]})
            else:
                r = c.post("/transfers", json={
                    "product_id": p, "from_warehouse_id": w1,
                    "to_warehouse_id": w2, "quantity": 2})
            return r.status_code

    codes = _run_threads(12, attempt)
    assert codes.count(201) == 5 and codes.count(409) == 7  # 10 units / 2 each
    s1, s2 = api.stock(p, w1), api.stock(p, w2)
    assert s1["on_hand"] + (s2["on_hand"] if s2 else 0) == 10  # nothing lost or created
    assert s1["reserved"] <= s1["on_hand"]
