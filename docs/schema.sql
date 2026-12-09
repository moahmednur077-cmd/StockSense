-- Generated from app/models.py (SQLAlchemy). SQLite dialect.

CREATE TABLE products (
	id INTEGER NOT NULL, 
	sku VARCHAR(64) NOT NULL, 
	name VARCHAR(255) NOT NULL, 
	description TEXT, 
	low_stock_threshold INTEGER NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	CHECK (low_stock_threshold >= 0), 
	UNIQUE (sku)
);

CREATE TABLE warehouses (
	id INTEGER NOT NULL, 
	code VARCHAR(32) NOT NULL, 
	name VARCHAR(255) NOT NULL, 
	location VARCHAR(255), 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (code)
);

CREATE TABLE reservations (
	id INTEGER NOT NULL, 
	order_ref VARCHAR(128) NOT NULL, 
	warehouse_id INTEGER NOT NULL, 
	status VARCHAR(32) NOT NULL, 
	idempotency_key VARCHAR(255), 
	request_hash VARCHAR(64), 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(warehouse_id) REFERENCES warehouses (id), 
	UNIQUE (idempotency_key)
);
CREATE INDEX ix_reservations_order_ref ON reservations (order_ref);

CREATE TABLE stock_levels (
	product_id INTEGER NOT NULL, 
	warehouse_id INTEGER NOT NULL, 
	on_hand INTEGER NOT NULL, 
	reserved INTEGER NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (product_id, warehouse_id), 
	CONSTRAINT ck_stock_on_hand_nonneg CHECK (on_hand >= 0), 
	CONSTRAINT ck_stock_reserved_nonneg CHECK (reserved >= 0), 
	CONSTRAINT ck_stock_reserved_le_on_hand CHECK (reserved <= on_hand), 
	FOREIGN KEY(product_id) REFERENCES products (id), 
	FOREIGN KEY(warehouse_id) REFERENCES warehouses (id)
);

CREATE TABLE transfers (
	id INTEGER NOT NULL, 
	product_id INTEGER NOT NULL, 
	from_warehouse_id INTEGER NOT NULL, 
	to_warehouse_id INTEGER NOT NULL, 
	quantity INTEGER NOT NULL, 
	note TEXT, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	CHECK (quantity > 0), 
	CHECK (from_warehouse_id <> to_warehouse_id), 
	FOREIGN KEY(product_id) REFERENCES products (id), 
	FOREIGN KEY(from_warehouse_id) REFERENCES warehouses (id), 
	FOREIGN KEY(to_warehouse_id) REFERENCES warehouses (id)
);

CREATE TABLE reservation_items (
	id INTEGER NOT NULL, 
	reservation_id INTEGER NOT NULL, 
	product_id INTEGER NOT NULL, 
	quantity INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	CHECK (quantity > 0), 
	UNIQUE (reservation_id, product_id), 
	FOREIGN KEY(reservation_id) REFERENCES reservations (id), 
	FOREIGN KEY(product_id) REFERENCES products (id)
);

CREATE TABLE stock_movements (
	id INTEGER NOT NULL, 
	product_id INTEGER NOT NULL, 
	warehouse_id INTEGER NOT NULL, 
	type VARCHAR(32) NOT NULL, 
	quantity_delta INTEGER NOT NULL, 
	quantity_before INTEGER NOT NULL, 
	quantity_after INTEGER NOT NULL, 
	reason TEXT, 
	reference VARCHAR(128), 
	transfer_id INTEGER, 
	reservation_id INTEGER, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	CHECK (quantity_delta <> 0), 
	FOREIGN KEY(product_id) REFERENCES products (id), 
	FOREIGN KEY(warehouse_id) REFERENCES warehouses (id), 
	FOREIGN KEY(transfer_id) REFERENCES transfers (id), 
	FOREIGN KEY(reservation_id) REFERENCES reservations (id)
);
CREATE INDEX ix_movements_product_wh ON stock_movements (product_id, warehouse_id, created_at);
