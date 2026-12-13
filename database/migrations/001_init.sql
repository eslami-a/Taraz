-- 001_init.sql — initial schema for Taraz
-- All money values are integer RIAS (1 toman = 10 rials).
-- Transaction dates are Jalali calendar dates stored as 'YYYY-MM-DD'.

PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS users (
    id                    INTEGER PRIMARY KEY AUTOINCREMENT,
    telegram_user_id      INTEGER NOT NULL UNIQUE,
    username              TEXT,
    first_name            TEXT,
    last_name             TEXT,
    language_code         TEXT,
    theme                 TEXT NOT NULL DEFAULT 'system'
                              CHECK (theme IN ('system', 'light', 'dark')),
    display_currency      TEXT NOT NULL DEFAULT 'toman'
                              CHECK (display_currency IN ('toman', 'rial')),
    timezone              TEXT NOT NULL DEFAULT 'Asia/Tehran',
    last_expense_category_id INTEGER,
    last_income_category_id  INTEGER,
    created_at            TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    updated_at            TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE TABLE IF NOT EXISTS categories (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name        TEXT NOT NULL CHECK (length(trim(name)) BETWEEN 1 AND 40),
    type        TEXT NOT NULL CHECK (type IN ('expense', 'income')),
    color       TEXT NOT NULL DEFAULT '#2F9E8F' CHECK (
                    color GLOB '#[0-9a-fA-F][0-9a-fA-F][0-9a-fA-F][0-9a-fA-F][0-9a-fA-F][0-9a-fA-F]'
                ),
    icon        TEXT NOT NULL DEFAULT 'tag' CHECK (length(icon) <= 32),
    is_default  INTEGER NOT NULL DEFAULT 0 CHECK (is_default IN (0, 1)),
    archived    INTEGER NOT NULL DEFAULT 0 CHECK (archived IN (0, 1)),
    sort_order  INTEGER NOT NULL DEFAULT 100,
    created_at  TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    updated_at  TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

-- Category names are unique per user+type (case-sensitive is fine for Persian).
CREATE UNIQUE INDEX IF NOT EXISTS idx_categories_user_type_name
    ON categories(user_id, type, name);
CREATE INDEX IF NOT EXISTS idx_categories_user ON categories(user_id, archived, type);

CREATE TABLE IF NOT EXISTS transactions (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id         INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    category_id     INTEGER NOT NULL REFERENCES categories(id),
    type            TEXT NOT NULL CHECK (type IN ('expense', 'income')),
    amount_rials    INTEGER NOT NULL CHECK (amount_rials > 0 AND amount_rials <= 100000000000000),
    tx_date         TEXT NOT NULL CHECK (
                        tx_date GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'
                    ),
    note            TEXT CHECK (note IS NULL OR (length(note) >= 1 AND length(note) <= 300)),
    is_demo         INTEGER NOT NULL DEFAULT 0 CHECK (is_demo IN (0, 1)),
    demo_seed       TEXT,
    idempotency_key TEXT,
    created_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    updated_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE INDEX IF NOT EXISTS idx_transactions_user_date
    ON transactions(user_id, tx_date);
CREATE INDEX IF NOT EXISTS idx_transactions_user_cat
    ON transactions(user_id, category_id);
CREATE INDEX IF NOT EXISTS idx_transactions_user_demo
    ON transactions(user_id, is_demo);
CREATE UNIQUE INDEX IF NOT EXISTS idx_transactions_idempotency
    ON transactions(user_id, idempotency_key)
    WHERE idempotency_key IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS idx_transactions_demo_unique
    ON transactions(user_id, demo_seed)
    WHERE demo_seed IS NOT NULL;

CREATE TABLE IF NOT EXISTS demo_seeds (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    seed_key    TEXT NOT NULL,
    anchor_ym   TEXT NOT NULL,
    inserted    INTEGER NOT NULL DEFAULT 0,
    created_at  TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    UNIQUE (user_id, seed_key)
);
