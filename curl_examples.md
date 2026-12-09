# cURL examples

One command per endpoint. They run in order against a freshly seeded database (`python seed_data.py`), where product `1` is the Laptop, and warehouses `1` and `2` are East and West. The first create calls add `SKU-DEMO-1` and `WH-NORTH` as new rows.

```bash
export BASE=http://localhost:8000
```

## Health

### Health check

Liveness probe.

```bash
curl -s -X GET "$BASE/health"
```

## Products

### Create product

Create a product. 409 if the SKU already exists.

```bash
curl -s -X POST "$BASE/products" \
  -H 'Content-Type: application/json' \
  -d '{"sku": "SKU-DEMO-1", "name": "Demo Widget", "description": "A demo product", "low_stock_threshold": 10}'
```

### List products

```bash
curl -s -X GET "$BASE/products?limit=50&offset=0"
```

### Get product

```bash
curl -s -X GET "$BASE/products/1"
```

### Update product

Partial update of name, description or low_stock_threshold.

```bash
curl -s -X PATCH "$BASE/products/1" \
  -H 'Content-Type: application/json' \
  -d '{"name": "Laptop 14\" (2026)", "low_stock_threshold": 12}'
```

## Warehouses

### Create warehouse

Create a warehouse. 409 if the code already exists.

```bash
curl -s -X POST "$BASE/warehouses" \
  -H 'Content-Type: application/json' \
  -d '{"code": "WH-NORTH", "name": "North Depot", "location": "Chicago, IL"}'
```

### List warehouses

```bash
curl -s -X GET "$BASE/warehouses"
```

### Get warehouse

```bash
curl -s -X GET "$BASE/warehouses/1"
```

## Stock

### Stock levels (all)

on_hand, reserved and available for every product/warehouse pair.

```bash
curl -s -X GET "$BASE/stock"
```

### Stock levels (filtered)

```bash
curl -s -X GET "$BASE/stock?product_id=1&warehouse_id=1"
```

### Product stock across warehouses

```bash
curl -s -X GET "$BASE/products/1/stock"
```

## Alerts

### Low-stock alerts

Pairs where available <= the product's low_stock_threshold. Optional ?warehouse_id=.

```bash
curl -s -X GET "$BASE/alerts/low-stock"
```

### Low-stock alerts (one warehouse)

```bash
curl -s -X GET "$BASE/alerts/low-stock?warehouse_id=1"
```

## Movements

### Incoming

Receive stock.

```bash
curl -s -X POST "$BASE/movements" \
  -H 'Content-Type: application/json' \
  -d '{"type": "incoming", "product_id": 1, "warehouse_id": 1, "quantity": 100, "reason": "supplier delivery", "reference": "PO-1001"}'
```

### Outgoing

Remove stock. 409 if it would dip into reserved stock or go negative.

```bash
curl -s -X POST "$BASE/movements" \
  -H 'Content-Type: application/json' \
  -d '{"type": "outgoing", "product_id": 1, "warehouse_id": 1, "quantity": 3, "reason": "manual pick", "reference": "PICK-77"}'
```

### Adjustment

Signed non-zero delta; reason is required.

```bash
curl -s -X POST "$BASE/movements" \
  -H 'Content-Type: application/json' \
  -d '{"type": "adjustment", "product_id": 1, "warehouse_id": 1, "quantity": -2, "reason": "damaged in storage"}'
```

### Movement history

Newest first. Filters: product_id, warehouse_id, type, limit, offset.

```bash
curl -s -X GET "$BASE/movements?product_id=1&warehouse_id=1&limit=50"
```

### Movement history (by type)

```bash
curl -s -X GET "$BASE/movements?type=transfer_out"
```

## Reservations

### Create reservation (idempotent)

All-or-nothing. 409 if any item lacks available stock.

```bash
curl -s -X POST "$BASE/reservations" \
  -H 'Idempotency-Key: order-5001-attempt-1' \
  -H 'Content-Type: application/json' \
  -d '{"order_ref": "ORDER-5001", "warehouse_id": 1, "items": [{"product_id": 1, "quantity": 5}]}'
```

### Replay reservation (same Idempotency-Key)

Returns the original reservation with 200 and header Idempotent-Replayed: true. Reusing the key with a different body returns 422.

```bash
curl -s -X POST "$BASE/reservations" \
  -H 'Idempotency-Key: order-5001-attempt-1' \
  -H 'Content-Type: application/json' \
  -d '{"order_ref": "ORDER-5001", "warehouse_id": 1, "items": [{"product_id": 1, "quantity": 5}]}'
```

### Create reservation (no key)

```bash
curl -s -X POST "$BASE/reservations" \
  -H 'Content-Type: application/json' \
  -d '{"order_ref": "ORDER-5002", "warehouse_id": 1, "items": [{"product_id": 1, "quantity": 2}]}'
```

### List reservations

```bash
curl -s -X GET "$BASE/reservations?status=active"
```

### Get reservation

```bash
curl -s -X GET "$BASE/reservations/1"
```

### Cancel reservation

Releases the reserved stock. Safe to repeat.

```bash
curl -s -X POST "$BASE/reservations/2/cancel"
```

### Fulfill reservation

Ships the order: reduces on_hand and reserved, records outgoing movements.

```bash
curl -s -X POST "$BASE/reservations/1/fulfill"
```

## Transfers

### Create transfer

Moves available stock. 409 if the source lacks available stock.

```bash
curl -s -X POST "$BASE/transfers" \
  -H 'Content-Type: application/json' \
  -d '{"product_id": 1, "from_warehouse_id": 1, "to_warehouse_id": 2, "quantity": 10, "note": "rebalance"}'
```

### List transfers

```bash
curl -s -X GET "$BASE/transfers"
```

### Get transfer

```bash
curl -s -X GET "$BASE/transfers/1"
```

## Swagger / OpenAPI

Interactive docs: <http://localhost:8000/docs> (ReDoc at `/redoc`, raw schema at `/openapi.json`).

```bash
curl -s "$BASE/openapi.json"
```
