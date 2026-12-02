-- =====================================================================
--  Personal Expense Tracker — Database Schema (SQLite)
--  DBMS concepts shown: PRIMARY KEY, FOREIGN KEY (CASCADE / RESTRICT),
--  UNIQUE, CHECK, DEFAULT, INDEX, VIEW (JOIN, UNION ALL, GROUP BY,
--  LEFT JOIN), TRIGGER (audit log + default data).
--  Every statement uses IF NOT EXISTS / OR IGNORE so the file can be
--  executed safely on every app start.
-- =====================================================================

PRAGMA foreign_keys = ON;

-- ---------------------------------------------------------------------
-- 1. USERS
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS users (
    user_id       INTEGER PRIMARY KEY AUTOINCREMENT,
    name          TEXT    NOT NULL,
    email         TEXT    NOT NULL UNIQUE,
    password_hash TEXT    NOT NULL,
    created_at    TEXT    NOT NULL DEFAULT (datetime('now', 'localtime'))
);

-- ---------------------------------------------------------------------
-- 2. CATEGORIES (each user owns their categories)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS categories (
    category_id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER NOT NULL,
    name        TEXT    NOT NULL,
    type        TEXT    NOT NULL CHECK (type IN ('expense', 'income')),
    color       TEXT    NOT NULL DEFAULT '#4f8cff',
    UNIQUE (user_id, name, type),
    FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE
);

-- ---------------------------------------------------------------------
-- 3. PAYMENT METHODS (shared lookup table)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS payment_methods (
    method_id INTEGER PRIMARY KEY AUTOINCREMENT,
    name      TEXT    NOT NULL UNIQUE
);

INSERT OR IGNORE INTO payment_methods (name) VALUES
    ('Cash'), ('UPI'), ('Debit Card'), ('Credit Card'), ('Net Banking');

-- ---------------------------------------------------------------------
-- 4. EXPENSES
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS expenses (
    expense_id   INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id      INTEGER NOT NULL,
    category_id  INTEGER NOT NULL,
    method_id    INTEGER NOT NULL,
    amount       REAL    NOT NULL CHECK (amount > 0),
    description  TEXT,
    expense_date TEXT    NOT NULL CHECK (expense_date GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
    created_at   TEXT    NOT NULL DEFAULT (datetime('now', 'localtime')),
    FOREIGN KEY (user_id)     REFERENCES users(user_id)               ON DELETE CASCADE,
    FOREIGN KEY (category_id) REFERENCES categories(category_id)      ON DELETE RESTRICT,
    FOREIGN KEY (method_id)   REFERENCES payment_methods(method_id)   ON DELETE RESTRICT
);

-- ---------------------------------------------------------------------
-- 5. INCOMES
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS incomes (
    income_id   INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER NOT NULL,
    category_id INTEGER NOT NULL,
    amount      REAL    NOT NULL CHECK (amount > 0),
    source      TEXT,
    income_date TEXT    NOT NULL CHECK (income_date GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
    created_at  TEXT    NOT NULL DEFAULT (datetime('now', 'localtime')),
    FOREIGN KEY (user_id)     REFERENCES users(user_id)          ON DELETE CASCADE,
    FOREIGN KEY (category_id) REFERENCES categories(category_id) ON DELETE RESTRICT
);

-- ---------------------------------------------------------------------
-- 6. BUDGETS (one monthly limit per user per category)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS budgets (
    budget_id     INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id       INTEGER NOT NULL,
    category_id   INTEGER NOT NULL,
    monthly_limit REAL    NOT NULL CHECK (monthly_limit > 0),
    UNIQUE (user_id, category_id),
    FOREIGN KEY (user_id)     REFERENCES users(user_id)          ON DELETE CASCADE,
    FOREIGN KEY (category_id) REFERENCES categories(category_id) ON DELETE CASCADE
);

-- ---------------------------------------------------------------------
-- 7. AUDIT LOG (filled automatically by triggers)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS audit_log (
    log_id     INTEGER PRIMARY KEY AUTOINCREMENT,
    table_name TEXT    NOT NULL,
    action     TEXT    NOT NULL CHECK (action IN ('INSERT', 'UPDATE', 'DELETE')),
    record_id  INTEGER NOT NULL,
    user_id    INTEGER,
    amount     REAL,
    changed_at TEXT    NOT NULL DEFAULT (datetime('now', 'localtime'))
);

-- =====================================================================
--  INDEXES — speed up the most common lookups (per-user, per-date)
-- =====================================================================
CREATE INDEX IF NOT EXISTS idx_expenses_user_date ON expenses (user_id, expense_date);
CREATE INDEX IF NOT EXISTS idx_expenses_category  ON expenses (category_id);
CREATE INDEX IF NOT EXISTS idx_incomes_user_date  ON incomes  (user_id, income_date);

-- =====================================================================
--  VIEWS
-- =====================================================================

-- Every expense with readable names (4-table JOIN)
CREATE VIEW IF NOT EXISTS v_expense_details AS
SELECT e.expense_id,
       e.user_id,
       u.name         AS user_name,
       e.expense_date,
       c.category_id,
       c.name         AS category,
       c.color        AS category_color,
       pm.method_id,
       pm.name        AS payment_method,
       e.amount,
       e.description,
       e.created_at
FROM expenses e
JOIN users           u  ON u.user_id      = e.user_id
JOIN categories      c  ON c.category_id  = e.category_id
JOIN payment_methods pm ON pm.method_id   = e.method_id;

-- Income, expense and savings per user per month (UNION ALL + GROUP BY)
CREATE VIEW IF NOT EXISTS v_monthly_summary AS
SELECT user_id,
       month,
       ROUND(SUM(income), 2)                AS total_income,
       ROUND(SUM(expense), 2)               AS total_expense,
       ROUND(SUM(income) - SUM(expense), 2) AS savings
FROM (
    SELECT user_id, substr(income_date, 1, 7)  AS month, amount AS income, 0 AS expense FROM incomes
    UNION ALL
    SELECT user_id, substr(expense_date, 1, 7) AS month, 0 AS income, amount AS expense FROM expenses
)
GROUP BY user_id, month;

-- Budget vs amount spent in the current month (LEFT JOIN keeps budgets with zero spending)
CREATE VIEW IF NOT EXISTS v_budget_status AS
SELECT b.budget_id,
       b.user_id,
       c.category_id,
       c.name                         AS category,
       c.color                        AS category_color,
       b.monthly_limit,
       COALESCE(s.spent, 0)           AS spent,
       b.monthly_limit - COALESCE(s.spent, 0) AS remaining,
       ROUND(COALESCE(s.spent, 0) * 100.0 / b.monthly_limit, 1) AS percent_used
FROM budgets b
JOIN categories c ON c.category_id = b.category_id
LEFT JOIN (
    SELECT user_id, category_id, SUM(amount) AS spent
    FROM expenses
    WHERE substr(expense_date, 1, 7) = strftime('%Y-%m', 'now', 'localtime')
    GROUP BY user_id, category_id
) s ON s.user_id = b.user_id AND s.category_id = b.category_id;

-- =====================================================================
--  TRIGGERS
-- =====================================================================

-- Audit trail for expenses
CREATE TRIGGER IF NOT EXISTS trg_expenses_insert AFTER INSERT ON expenses
BEGIN
    INSERT INTO audit_log (table_name, action, record_id, user_id, amount)
    VALUES ('expenses', 'INSERT', NEW.expense_id, NEW.user_id, NEW.amount);
END;

CREATE TRIGGER IF NOT EXISTS trg_expenses_update AFTER UPDATE ON expenses
BEGIN
    INSERT INTO audit_log (table_name, action, record_id, user_id, amount)
    VALUES ('expenses', 'UPDATE', NEW.expense_id, NEW.user_id, NEW.amount);
END;

CREATE TRIGGER IF NOT EXISTS trg_expenses_delete AFTER DELETE ON expenses
BEGIN
    INSERT INTO audit_log (table_name, action, record_id, user_id, amount)
    VALUES ('expenses', 'DELETE', OLD.expense_id, OLD.user_id, OLD.amount);
END;

-- Audit trail for incomes
CREATE TRIGGER IF NOT EXISTS trg_incomes_insert AFTER INSERT ON incomes
BEGIN
    INSERT INTO audit_log (table_name, action, record_id, user_id, amount)
    VALUES ('incomes', 'INSERT', NEW.income_id, NEW.user_id, NEW.amount);
END;

CREATE TRIGGER IF NOT EXISTS trg_incomes_delete AFTER DELETE ON incomes
BEGIN
    INSERT INTO audit_log (table_name, action, record_id, user_id, amount)
    VALUES ('incomes', 'DELETE', OLD.income_id, OLD.user_id, OLD.amount);
END;

-- Every new user automatically gets a set of default categories
CREATE TRIGGER IF NOT EXISTS trg_users_default_categories AFTER INSERT ON users
BEGIN
    INSERT INTO categories (user_id, name, type, color) VALUES
        (NEW.user_id, 'Food',          'expense', '#ff7a59'),
        (NEW.user_id, 'Transport',     'expense', '#4f8cff'),
        (NEW.user_id, 'Shopping',      'expense', '#c86bfa'),
        (NEW.user_id, 'Bills',         'expense', '#ffb020'),
        (NEW.user_id, 'Entertainment', 'expense', '#ff5c8a'),
        (NEW.user_id, 'Health',        'expense', '#2ed3a5'),
        (NEW.user_id, 'Education',     'expense', '#38c6f4'),
        (NEW.user_id, 'Other',         'expense', '#8a9bb8'),
        (NEW.user_id, 'Salary',        'income',  '#2ecc71'),
        (NEW.user_id, 'Pocket Money',  'income',  '#5ad6c8'),
        (NEW.user_id, 'Freelance',     'income',  '#7aa7ff'),
        (NEW.user_id, 'Other',         'income',  '#a3b1c9');
END;
