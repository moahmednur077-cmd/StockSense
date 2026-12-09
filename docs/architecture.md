# StockSense architecture

## Overview

```mermaid
flowchart LR
    Client[API client / curl / Postman] --> API
    subgraph API[FastAPI app]
        R[routers<br/>catalog, stock, orders] --> S[services<br/>inventory, reservations, transfers]
        S --> M[SQLAlchemy models]
    end
    M --> DB[(SQLite file<br/>WAL mode)]
```

| Layer | Path | Responsibility |
|---|---|---|
| Routers | `app/routers/` | HTTP, validation (Pydantic), opens the write transaction and commits |
| Services | `app/services/` | Business rules. Never commit; they run inside the caller's transaction |
| Models | `app/models.py` | Tables, constraints |
| Database | `app/database.py` | Engine, PRAGMAs, `begin_write` |

## Schema

The full DDL is in [`schema.sql`](schema.sql), generated from the models.

```mermaid
erDiagram
    products ||--o{ stock_levels : "stocked as"
    warehouses ||--o{ stock_levels : holds
    products ||--o{ stock_movements : "ledger of"
    warehouses ||--o{ stock_movements : "ledger of"
    products ||--o{ transfers : moved
    warehouses ||--o{ transfers : "from / to"
    transfers ||--o{ stock_movements : "produces 2"
    warehouses ||--o{ reservations : "reserved from"
    reservations ||--|{ reservation_items : contains
    products ||--o{ reservation_items : for
    reservations ||--o{ stock_movements : "fulfilment produces"

    products {
        int id PK
        string sku UK
        string name
        text description
        int low_stock_threshold "alert when available <= this"
        datetime created_at
    }
    warehouses {
        int id PK
        string code UK
        string name
        string location
        datetime created_at
    }
    stock_levels {
        int product_id PK,FK
        int warehouse_id PK,FK
        int on_hand "CHECK >= 0"
        int reserved "CHECK >= 0 and <= on_hand"
        datetime updated_at
    }
    stock_movements {
        int id PK
        int product_id FK
        int warehouse_id FK
        string type "incoming, outgoing, adjustment, transfer_in, transfer_out, reservation_fulfilled"
        int quantity_delta "signed, non-zero"
        int quantity_before
        int quantity_after
        text reason
        string reference
        int transfer_id FK
        int reservation_id FK
        datetime created_at
    }
    transfers {
        int id PK
        int product_id FK
        int from_warehouse_id FK
        int to_warehouse_id FK
        int quantity "CHECK > 0"
        text note
        datetime created_at
    }
    reservations {
        int id PK
        string order_ref
        int warehouse_id FK
        string status "active, cancelled, fulfilled"
        string idempotency_key UK "nullable"
        string request_hash
        datetime created_at
        datetime updated_at
    }
    reservation_items {
        int id PK
        int reservation_id FK
        int product_id FK
        int quantity "CHECK > 0"
    }
```

### Design notes

- **`available = on_hand - reserved`.** Only `on_hand` and `reserved` are stored. `available` is derived, so it cannot drift.
- **`stock_levels` has a composite key** `(product_id, warehouse_id)`. A row is created on the first incoming movement or transfer into that warehouse.
- **`stock_movements` is an append-only ledger** with before/after quantities. Every change to `on_hand` writes exactly one row, in the same transaction as the change. Reservations change only `reserved`, so they do not appear in the ledger. A reservation's own history is its `status` and timestamps. Shipping it writes a `reservation_fulfilled` movement.
- **Transfers** write one `transfers` row and two movements (`transfer_out`, `transfer_in`) that share `transfer_id`.
- **CHECK constraints** (`on_hand >= 0`, `reserved >= 0`, `reserved <= on_hand`) make overselling impossible at the database level, even if application code has a bug.
- **Low-stock alerts** are computed at query time from `available` and `products.low_stock_threshold`, so they are always current and need no extra table.

## Concurrency and overselling prevention

Three layers, each sufficient on its own for the "never reserve more than available" rule:

1. **Serialized writers.** Every write endpoint starts with `BEGIN IMMEDIATE`, which takes SQLite's write lock before any read. Two concurrent reservations therefore run one after the other. The second sees the first one's `reserved` count. Waiting requests block for up to 30 s (`busy_timeout`) rather than failing.
2. **Atomic conditional update.** Reserving is a single statement:
   ```sql
   UPDATE stock_levels SET reserved = reserved + :qty
   WHERE product_id = :p AND warehouse_id = :w AND on_hand - reserved >= :qty
   ```
   `rowcount == 0` means insufficient stock, and the request fails with 409. There is no read-then-write gap.
3. **CHECK constraint** `reserved <= on_hand` rejects any write that would still oversell.

Multi-item reservations and transfers are all-or-nothing. Any failure raises, the session is rolled back, and no partial change is visible.

`tests/test_reservations.py` fires 30 simultaneous reservation requests, each on its own database connection, at 20 units of stock. Exactly 6 requests of 3 units succeed.

**Porting to PostgreSQL/MySQL:** replace `begin_write` with row locks (`SELECT ... FOR UPDATE` on the `stock_levels` rows, taken in a fixed `product_id` order to avoid deadlocks). The conditional `UPDATE` and the CHECK constraints work unchanged.

## Reservation lifecycle

```mermaid
stateDiagram-v2
    [*] --> active: POST /reservations<br/>reserved += qty
    active --> cancelled: POST /cancel<br/>reserved -= qty
    active --> fulfilled: POST /fulfill<br/>on_hand -= qty, reserved -= qty
    cancelled --> cancelled: cancel again (no-op)
    fulfilled --> fulfilled: fulfill again (no-op)
```

Cancelling a fulfilled reservation, or fulfilling a cancelled one, returns 409.

## Idempotency

`POST /reservations` accepts an optional `Idempotency-Key` header. The key is stored on the reservation (unique column) together with a SHA-256 hash of the request body (items sorted by product).

| Situation | Result |
|---|---|
| New key | Reservation created, `201` |
| Same key, same body | Original reservation returned, `200`, `Idempotent-Replayed: true`. No stock is reserved again, even if the reservation was cancelled since. |
| Same key, different body | `422` |
| Failed request (for example 409 insufficient stock) | Nothing is stored, so a retry with the same key is evaluated again |

The key lookup runs inside the write transaction, so simultaneous requests with the same key produce one reservation. This is covered by a test.

## Error format

```json
{"error": "insufficient_stock", "detail": "insufficient available stock for product 1 in warehouse 1: requested 5, available 2"}
```

| Status | `error` | Meaning |
|---|---|---|
| 404 | `not_found` | Unknown product, warehouse, reservation or transfer |
| 409 | `insufficient_stock` | Not enough available stock |
| 409 | `conflict` | Duplicate SKU/code, or invalid state change |
| 422 | `invalid_request` / FastAPI validation | Bad input, or Idempotency-Key reused with a different body |
