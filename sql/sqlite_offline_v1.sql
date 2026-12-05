-- FreshStock — Offline Tablet SQLite Schema (v1)
-- Prioritizes Kilograms (KG) as default UoM, integer grams/milli-units, and integer cents.
-- All records are retained locally forever; syncing only uploads summaries & stock valuations.

PRAGMA foreign_keys = ON;
PRAGMA journal_mode = WAL;

CREATE TABLE IF NOT EXISTS device_config (
    id                      INTEGER PRIMARY KEY CHECK (id = 1),
    company_id              TEXT NOT NULL,
    company_name            TEXT NOT NULL,
    branch_id               TEXT NOT NULL,
    branch_code             TEXT NOT NULL,
    branch_name             TEXT NOT NULL,
    terminal_id             TEXT NOT NULL,
    terminal_code           TEXT NOT NULL,
    currency_code           TEXT NOT NULL DEFAULT 'USD',
    receipt_footer          TEXT NOT NULL DEFAULT 'Thank you for your business!',
    printer_width_mm        INTEGER NOT NULL DEFAULT 58, -- 58 or 80
    next_receipt_seq        INTEGER NOT NULL DEFAULT 1,
    next_batch_seq          INTEGER NOT NULL DEFAULT 1,
    last_summary_sync_at    INTEGER,
    last_catalog_sync_at    INTEGER,
    api_base_url            TEXT NOT NULL DEFAULT '',
    device_token            TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS users (
    id          TEXT PRIMARY KEY,
    company_id  TEXT NOT NULL,
    branch_id   TEXT,
    full_name   TEXT NOT NULL,
    role        TEXT NOT NULL, -- 'OWNER' | 'MANAGER' | 'CASHIER' | 'STOCK_CLERK'
    pin_hash    TEXT NOT NULL,
    is_active   INTEGER NOT NULL DEFAULT 1,
    updated_at  INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS categories (
    id          TEXT PRIMARY KEY,
    company_id  TEXT NOT NULL,
    name        TEXT NOT NULL,
    sort_order  INTEGER NOT NULL DEFAULT 0,
    updated_at  INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS products (
    id                  TEXT PRIMARY KEY,
    company_id          TEXT NOT NULL,
    category_id         TEXT REFERENCES categories(id),
    sku                 TEXT NOT NULL,
    barcode             TEXT,
    name                TEXT NOT NULL,
    description         TEXT NOT NULL DEFAULT '',
    base_uom            TEXT NOT NULL DEFAULT 'KG', -- 'KG' prioritized | 'PIECE'
    sell_price_cents    INTEGER NOT NULL,             -- Cents per KG or per PIECE
    tax_rate_bps        INTEGER NOT NULL DEFAULT 0,   -- Basis points: 1500 = 15.00%
    low_stock_base_qty  INTEGER NOT NULL DEFAULT 0,   -- Grams if KG, milli-units if PIECE
    is_active           INTEGER NOT NULL DEFAULT 1,
    updated_at          INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_products_category ON products(category_id, is_active);
CREATE INDEX IF NOT EXISTS idx_products_sku ON products(sku);
CREATE INDEX IF NOT EXISTS idx_products_barcode ON products(barcode);

CREATE TABLE IF NOT EXISTS product_uoms (
    id                  TEXT PRIMARY KEY,
    product_id          TEXT NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    uom_code            TEXT NOT NULL,    -- 'KG' | 'G' | 'BOX_20KG' | 'PACK_500G' | 'PIECE'
    display_label       TEXT NOT NULL,
    factor_to_base      INTEGER NOT NULL, -- KG=1000g, G=1g, BOX_20KG=20000g; PIECE=1000milli
    is_default_purchase INTEGER NOT NULL DEFAULT 0,
    is_default_sale     INTEGER NOT NULL DEFAULT 0,
    override_price_cents INTEGER
);

CREATE INDEX IF NOT EXISTS idx_product_uoms_product ON product_uoms(product_id);

CREATE TABLE IF NOT EXISTS suppliers (
    id          TEXT PRIMARY KEY,
    company_id  TEXT NOT NULL,
    name        TEXT NOT NULL,
    phone       TEXT NOT NULL DEFAULT '',
    tax_id      TEXT NOT NULL DEFAULT '',
    notes       TEXT NOT NULL DEFAULT '',
    is_active   INTEGER NOT NULL DEFAULT 1,
    updated_at  INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS supplier_invoices (
    id              TEXT PRIMARY KEY,
    company_id      TEXT NOT NULL,
    branch_id       TEXT NOT NULL,
    terminal_id     TEXT NOT NULL,
    supplier_id     TEXT NOT NULL REFERENCES suppliers(id),
    invoice_number  TEXT NOT NULL,
    invoice_date    INTEGER NOT NULL,
    received_at     INTEGER NOT NULL,
    total_cost_cents INTEGER NOT NULL,
    notes           TEXT NOT NULL DEFAULT '',
    status          TEXT NOT NULL DEFAULT 'POSTED', -- 'DRAFT' | 'POSTED' | 'VOIDED'
    created_by      TEXT NOT NULL REFERENCES users(id),
    created_at      INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_supplier_invoices_received ON supplier_invoices(received_at DESC);

CREATE TABLE IF NOT EXISTS supplier_invoice_items (
    id                      TEXT PRIMARY KEY,
    invoice_id              TEXT NOT NULL REFERENCES supplier_invoices(id) ON DELETE CASCADE,
    product_id              TEXT NOT NULL REFERENCES products(id),
    description_snapshot    TEXT NOT NULL,
    input_qty_milli         INTEGER NOT NULL,
    input_uom_code          TEXT NOT NULL,
    base_qty_received       INTEGER NOT NULL, -- Grams (if KG) or milli-units
    unit_cost_per_input_cents INTEGER NOT NULL,
    unit_cost_per_base_cents INTEGER NOT NULL, -- Cents per KG (when base_uom='KG') or per PIECE
    line_total_cost_cents   INTEGER NOT NULL,
    expiry_date             INTEGER
);

CREATE INDEX IF NOT EXISTS idx_invoice_items_invoice ON supplier_invoice_items(invoice_id);

CREATE TABLE IF NOT EXISTS inventory_batches (
    id                  TEXT PRIMARY KEY,
    company_id          TEXT NOT NULL,
    branch_id           TEXT NOT NULL,
    product_id          TEXT NOT NULL REFERENCES products(id),
    source_type         TEXT NOT NULL, -- 'SUPPLIER_INVOICE' | 'OPENING_STOCK' | 'ADJUSTMENT_IN'
    source_item_id      TEXT,
    batch_code          TEXT NOT NULL,
    received_at         INTEGER NOT NULL,
    created_seq         INTEGER NOT NULL,
    expiry_date         INTEGER,
    initial_base_qty    INTEGER NOT NULL,
    remaining_base_qty  INTEGER NOT NULL,
    unit_cost_cents     INTEGER NOT NULL, -- Cents per KG (or per base UoM)
    status              TEXT NOT NULL DEFAULT 'ACTIVE' -- 'ACTIVE' | 'DEPLETED' | 'EXPIRED'
);

CREATE INDEX IF NOT EXISTS idx_batches_fifo ON inventory_batches(product_id, branch_id, status, received_at, created_seq);

CREATE TABLE IF NOT EXISTS shifts (
    id                  TEXT PRIMARY KEY,
    company_id          TEXT NOT NULL,
    branch_id           TEXT NOT NULL,
    terminal_id         TEXT NOT NULL,
    opened_by           TEXT NOT NULL REFERENCES users(id),
    closed_by           TEXT,
    opening_float_cents INTEGER NOT NULL DEFAULT 0,
    expected_cash_cents INTEGER,
    counted_cash_cents  INTEGER,
    opened_at           INTEGER NOT NULL,
    closed_at           INTEGER,
    summary_synced      INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS sales (
    id                  TEXT PRIMARY KEY,
    company_id          TEXT NOT NULL,
    branch_id           TEXT NOT NULL,
    terminal_id         TEXT NOT NULL,
    shift_id            TEXT NOT NULL REFERENCES shifts(id),
    cashier_id          TEXT NOT NULL REFERENCES users(id),
    receipt_number      TEXT NOT NULL UNIQUE,
    subtotal_cents      INTEGER NOT NULL,
    discount_cents      INTEGER NOT NULL DEFAULT 0,
    tax_cents           INTEGER NOT NULL DEFAULT 0,
    total_cents         INTEGER NOT NULL,
    total_fifo_cost_cents INTEGER NOT NULL,
    status              TEXT NOT NULL DEFAULT 'COMPLETED', -- 'COMPLETED' | 'VOIDED'
    void_reason         TEXT,
    sold_at             INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_sales_sold_at ON sales(sold_at DESC);
CREATE INDEX IF NOT EXISTS idx_sales_shift ON sales(shift_id);

CREATE TABLE IF NOT EXISTS sale_items (
    id                      TEXT PRIMARY KEY,
    sale_id                 TEXT NOT NULL REFERENCES sales(id) ON DELETE CASCADE,
    product_id              TEXT NOT NULL REFERENCES products(id),
    product_name            TEXT NOT NULL,
    description_snapshot    TEXT NOT NULL,
    input_qty_milli         INTEGER NOT NULL,
    input_uom_code          TEXT NOT NULL,
    base_qty_sold           INTEGER NOT NULL,
    unit_price_cents        INTEGER NOT NULL,
    tax_cents               INTEGER NOT NULL DEFAULT 0,
    line_total_cents        INTEGER NOT NULL,
    fifo_cost_cents         INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_sale_items_sale ON sale_items(sale_id);
CREATE INDEX IF NOT EXISTS idx_sale_items_product ON sale_items(product_id);

CREATE TABLE IF NOT EXISTS sale_item_batch_allocations (
    id              TEXT PRIMARY KEY,
    sale_item_id    TEXT NOT NULL REFERENCES sale_items(id) ON DELETE CASCADE,
    batch_id        TEXT REFERENCES inventory_batches(id), -- NULL if overdrawn/unbatched deficit
    allocated_qty   INTEGER NOT NULL,
    unit_cost_cents INTEGER NOT NULL,
    cost_total_cents INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_allocations_item ON sale_item_batch_allocations(sale_item_id);
CREATE INDEX IF NOT EXISTS idx_allocations_batch ON sale_item_batch_allocations(batch_id);

CREATE TABLE IF NOT EXISTS payments (
    id                  TEXT PRIMARY KEY,
    sale_id             TEXT NOT NULL REFERENCES sales(id) ON DELETE CASCADE,
    method              TEXT NOT NULL, -- 'CASH' | 'CARD' | 'MOBILE_MONEY' | 'CREDIT_TAB'
    amount_cents        INTEGER NOT NULL,
    tendered_cents      INTEGER,
    change_given_cents  INTEGER,
    reference           TEXT,
    paid_at             INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_payments_sale ON payments(sale_id);

CREATE TABLE IF NOT EXISTS stock_movements (
    id              TEXT PRIMARY KEY,
    branch_id       TEXT NOT NULL,
    product_id      TEXT NOT NULL REFERENCES products(id),
    batch_id        TEXT REFERENCES inventory_batches(id),
    movement_type   TEXT NOT NULL, -- 'INVOICE_IN' | 'SALE_FIFO_OUT' | 'VOID_RETURN' | 'SPOILAGE' | 'ADJUSTMENT'
    qty_delta       INTEGER NOT NULL,
    unit_cost_cents INTEGER NOT NULL,
    reference_id    TEXT,
    notes           TEXT NOT NULL DEFAULT '',
    created_by      TEXT NOT NULL,
    created_at      INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_stock_movements_product ON stock_movements(product_id, created_at DESC);

CREATE TABLE IF NOT EXISTS print_jobs (
    id              TEXT PRIMARY KEY,
    sale_id         TEXT,
    job_type        TEXT NOT NULL, -- 'RECEIPT' | 'SHIFT_Z_REPORT' | 'TEST'
    escpos_payload  BLOB NOT NULL,
    status          TEXT NOT NULL DEFAULT 'QUEUED', -- 'QUEUED' | 'PRINTED' | 'FAILED'
    attempts        INTEGER NOT NULL DEFAULT 0,
    last_error      TEXT,
    created_at      INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS local_backups (
    id              TEXT PRIMARY KEY,
    file_name       TEXT NOT NULL,
    destination_uri TEXT NOT NULL,
    schema_version  INTEGER NOT NULL,
    size_bytes      INTEGER NOT NULL,
    checksum_sha256 TEXT NOT NULL,
    trigger_type    TEXT NOT NULL, -- 'AUTO_SCHEDULED' | 'MANUAL' | 'PRE_UPGRADE'
    created_at      INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS sync_outbox (
    id              TEXT PRIMARY KEY,
    sync_type       TEXT NOT NULL, -- 'DAILY_SUMMARY' | 'STOCK_VALUATION'
    business_date   TEXT NOT NULL,
    payload_json    TEXT NOT NULL,
    status          TEXT NOT NULL DEFAULT 'PENDING', -- 'PENDING' | 'SENT' | 'FAILED'
    attempts        INTEGER NOT NULL DEFAULT 0,
    last_error      TEXT,
    created_at      INTEGER NOT NULL,
    sent_at         INTEGER
);
