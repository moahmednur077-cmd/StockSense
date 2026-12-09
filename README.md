# StockSense

Backend inventory system for multiple warehouses, built with FastAPI and SQLite.

- Products, warehouses, and per-warehouse stock (`on_hand`, `reserved`, `available`)
- Stock movements (incoming, outgoing, adjustment) with full history
- Order reservations: reserve on order, release on cancel, deduct on fulfil
- Overselling prevention under concurrent requests (database write locking, atomic conditional updates, CHECK constraints)
- Warehouse transfers that keep quantities consistent
- Low-stock alerts, idempotent reservations (`Idempotency-Key`), Swagger docs
- Web dashboard at `/dashboard` (plain HTML/CSS/JS, no build step)

## Requirements

Python 3.10 or newer.

## Install

```bash
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt    # for tests, use requirements-dev.txt
```

## Run

```bash
python seed_data.py                # optional: sample warehouses, products and stock
uvicorn app.main:app --reload
```

The API listens on <http://localhost:8000>. Tables are created automatically on startup.

| URL | |
|---|---|
| <http://localhost:8000/dashboard> | Web dashboard |
| <http://localhost:8000/docs> | Swagger UI |
| <http://localhost:8000/redoc> | ReDoc |
| <http://localhost:8000/openapi.json> | OpenAPI schema |

The database is the file `stocksense.db` in the working directory. Set `STOCKSENSE_DB=/path/to/file.db` to change it. Delete the file to start over.

## Dashboard

Open <http://localhost:8000/dashboard> after starting the server. It is a simple, one-task-per-page view of the same API. Use the sidebar (bottom bar on phones) to switch pages:

| Page | What you can do |
|---|---|
| Overview | Summary cards (products, warehouses, units in stock, low-stock items), what is running low, quick actions, latest activity |
| Stock | Stock per product and warehouse (in stock, reserved, available) with a level bar. Search by product and filter by warehouse |
| Reserve | Reserve stock for an order (several items, optional idempotency key under "Advanced"), and cancel active reservations |
| Transfer | Move stock between warehouses. Shows how much can be moved |
| Movements | Record stock in, stock out or a correction, and read the history |
| Add New | Create a product or a warehouse |

Success and error messages from the API (for example "insufficient available stock ...") appear as notices in the top-right corner. Run `python seed_data.py` first to have sample data to look at.

The files are plain HTML, CSS and JavaScript in `app/static/dashboard/` (`index.html`, `style.css`, `app.js`). There is no build step.

## Test

```bash
pip install -r requirements-dev.txt
pytest
```

The suite covers movements, reservations, idempotency, transfers and low-stock alerts. It includes tests that fire dozens of simultaneous requests at limited stock and check that nothing is oversold. Each test uses its own temporary database.

## API summary

| Method | Path | Purpose |
|---|---|---|
| POST, GET | `/products`, `/products/{id}` | Create, list, get. `PATCH /products/{id}` updates. |
| POST, GET | `/warehouses`, `/warehouses/{id}` | Create, list, get |
| GET | `/stock` | Stock per product per warehouse (`?product_id=&warehouse_id=`) |
| GET | `/products/{id}/stock` | One product across warehouses, with totals |
| GET | `/alerts/low-stock` | Pairs with available stock at or below the product's threshold |
| POST, GET | `/movements` | Record incoming/outgoing/adjustment, and read the history |
| POST, GET | `/reservations`, `/reservations/{id}` | Reserve (supports `Idempotency-Key`), list, get |
| POST | `/reservations/{id}/cancel` | Release reserved stock |
| POST | `/reservations/{id}/fulfill` | Ship: deduct stock |
| POST, GET | `/transfers`, `/transfers/{id}` | Move stock between warehouses |
| GET | `/health` | Liveness |

Quick example:

```bash
curl -s -X POST localhost:8000/reservations \
  -H 'Content-Type: application/json' -H 'Idempotency-Key: order-1' \
  -d '{"order_ref":"ORDER-1","warehouse_id":1,"items":[{"product_id":1,"quantity":2}]}'
```

## More documentation

- [`curl_examples.md`](curl_examples.md): a cURL command for every endpoint
- [`postman/StockSense.postman_collection.json`](postman/StockSense.postman_collection.json): import into Postman. Run the folders top to bottom after seeding.
- [`docs/architecture.md`](docs/architecture.md): schema, ER diagram, concurrency design, idempotency
- [`docs/schema.sql`](docs/schema.sql): the DDL

## Project layout

```
app/
  main.py  config.py  database.py  models.py  schemas.py  errors.py
  routers/   catalog.py  stock.py  orders.py  dashboard.py
  static/dashboard/   index.html  style.css  app.js
  services/  inventory.py  reservations.py  transfers.py
tests/
docs/
postman/
seed_data.py
```

## Notes and limits

- SQLite permits one writer at a time, so write throughput is bounded by a single writer. That is what makes reservations safe, and it suits a single-node deployment. For a multi-node deployment, move to PostgreSQL (see the porting note in `docs/architecture.md`).
- Run a single uvicorn process or several workers on the same machine; all of them share the SQLite file safely. Do not put the database file on a network filesystem.
- There is no authentication. Put the service behind a gateway or add auth before exposing it.
