-- FreshStock — Cloud Portal PostgreSQL Schema (Multi-Company / Multi-Branch)
-- Enforces strict multi-company tenant isolation via Row-Level Security (RLS).
-- Stores catalog definitions, synced periodic summaries, and branch stock valuations.

CREATE EXTENSION IF NOT EXISTS "pgcrypto";

CREATE TABLE companies (
    id              UUID PRIMARY KEY,
    name            TEXT NOT NULL,
    tax_number      TEXT,
    currency_code   TEXT NOT NULL DEFAULT 'USD',
    receipt_footer  TEXT NOT NULL DEFAULT 'Thank you for your business!',
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE branches (
    id              UUID PRIMARY KEY,
    company_id      UUID NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    code            TEXT NOT NULL,
    name            TEXT NOT NULL,
    address         TEXT NOT NULL DEFAULT '',
    phone           TEXT NOT NULL DEFAULT '',
    is_active       BOOLEAN NOT NULL DEFAULT TRUE,
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(company_id, code)
);

CREATE TABLE terminals (
    id              UUID PRIMARY KEY,
    company_id      UUID NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    branch_id       UUID NOT NULL REFERENCES branches(id) ON DELETE CASCADE,
    code            TEXT NOT NULL,
    device_name     TEXT NOT NULL,
    api_token_hash  TEXT NOT NULL,
    last_seen_at    TIMESTAMPTZ,
    UNIQUE(branch_id, code)
);

CREATE TABLE portal_users (
    id              UUID PRIMARY KEY,
    company_id      UUID NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    branch_id       UUID REFERENCES branches(id),
    email           TEXT NOT NULL UNIQUE,
    password_hash   TEXT NOT NULL,
    full_name       TEXT NOT NULL,
    role            TEXT NOT NULL, -- 'OWNER' | 'MANAGER' | 'CASHIER'
    pin_hash        TEXT NOT NULL,
    is_active       BOOLEAN NOT NULL DEFAULT TRUE,
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE categories (
    id              UUID PRIMARY KEY,
    company_id      UUID NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    name            TEXT NOT NULL,
    sort_order      INTEGER NOT NULL DEFAULT 0,
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE products (
    id                  UUID PRIMARY KEY,
    company_id          UUID NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    category_id         UUID REFERENCES categories(id),
    sku                 TEXT NOT NULL,
    barcode             TEXT,
    name                TEXT NOT NULL,
    description         TEXT NOT NULL DEFAULT '',
    base_uom            TEXT NOT NULL DEFAULT 'KG',
    sell_price_cents    BIGINT NOT NULL,
    tax_rate_bps        INTEGER NOT NULL DEFAULT 0,
    low_stock_base_qty  BIGINT NOT NULL DEFAULT 0,
    is_active           BOOLEAN NOT NULL DEFAULT TRUE,
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(company_id, sku)
);

-- Uploaded periodically from tablets: daily & shift summaries (NOT raw line-by-line receipts)
CREATE TABLE daily_sales_summaries (
    id                  UUID PRIMARY KEY,
    company_id          UUID NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    branch_id           UUID NOT NULL REFERENCES branches(id) ON DELETE CASCADE,
    terminal_id         UUID NOT NULL REFERENCES terminals(id) ON DELETE CASCADE,
    business_date       DATE NOT NULL,
    transaction_count   INTEGER NOT NULL,
    void_count          INTEGER NOT NULL DEFAULT 0,
    gross_sales_cents   BIGINT NOT NULL,
    discount_cents      BIGINT NOT NULL DEFAULT 0,
    tax_cents           BIGINT NOT NULL DEFAULT 0,
    net_sales_cents     BIGINT NOT NULL,
    fifo_cogs_cents     BIGINT NOT NULL,
    gross_profit_cents  BIGINT NOT NULL,
    payment_breakdown   JSONB NOT NULL DEFAULT '{}'::jsonb,
    category_breakdown  JSONB NOT NULL DEFAULT '[]'::jsonb,
    synced_at           TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(branch_id, terminal_id, business_date)
);

-- Uploaded periodically from tablets: live stock quantities & FIFO stock valuation
CREATE TABLE branch_stock_valuations (
    id                  UUID PRIMARY KEY,
    company_id          UUID NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    branch_id           UUID NOT NULL REFERENCES branches(id) ON DELETE CASCADE,
    product_id          UUID NOT NULL,
    product_name        TEXT NOT NULL,
    product_description TEXT NOT NULL DEFAULT '',
    base_uom            TEXT NOT NULL DEFAULT 'KG',
    qty_on_hand_milli   BIGINT NOT NULL,
    stock_cost_value    BIGINT NOT NULL,
    stock_retail_value  BIGINT NOT NULL,
    active_batch_count  INTEGER NOT NULL DEFAULT 0,
    as_of_timestamp     TIMESTAMPTZ NOT NULL,
    synced_at           TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(branch_id, product_id)
);

-- Row-Level Security (RLS) policy helper: app sets `SET LOCAL app.current_company_id = '<uuid>';`
ALTER TABLE branches ENABLE ROW LEVEL SECURITY;
ALTER TABLE terminals ENABLE ROW LEVEL SECURITY;
ALTER TABLE portal_users ENABLE ROW LEVEL SECURITY;
ALTER TABLE categories ENABLE ROW LEVEL SECURITY;
ALTER TABLE products ENABLE ROW LEVEL SECURITY;
ALTER TABLE daily_sales_summaries ENABLE ROW LEVEL SECURITY;
ALTER TABLE branch_stock_valuations ENABLE ROW LEVEL SECURITY;

CREATE POLICY tenant_branches ON branches USING (company_id = current_setting('app.current_company_id', true)::uuid);
CREATE POLICY tenant_terminals ON terminals USING (company_id = current_setting('app.current_company_id', true)::uuid);
CREATE POLICY tenant_users ON portal_users USING (company_id = current_setting('app.current_company_id', true)::uuid);
CREATE POLICY tenant_categories ON categories USING (company_id = current_setting('app.current_company_id', true)::uuid);
CREATE POLICY tenant_products ON products USING (company_id = current_setting('app.current_company_id', true)::uuid);
CREATE POLICY tenant_summaries ON daily_sales_summaries USING (company_id = current_setting('app.current_company_id', true)::uuid);
CREATE POLICY tenant_valuations ON branch_stock_valuations USING (company_id = current_setting('app.current_company_id', true)::uuid);
