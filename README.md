# 💰 Personal Expense Tracker

A complete personal finance web app built as a **DBMS mini project**. Users record expenses and income, set monthly budgets per category, and see where their money goes through a dashboard and reports. There's also a built-in **Database Explorer** that shows the live tables, views, triggers and data behind the app.

- **Backend:** Python 3 + Flask, **raw SQL** with the built-in `sqlite3` module (no ORM, so every query is visible)
- **Database:** SQLite (`expense_tracker.db`), created automatically from `schema.sql` on first run, with `PRAGMA foreign_keys = ON` on every connection
- **Frontend:** Jinja2 templates, one CSS file and a small vanilla JS file. **No CDN or internet needed**: the charts are plain CSS
- **Security:** passwords hashed with `werkzeug.security`; every query uses `?` placeholders (no SQL injection); session-based login

---

## ✨ Features

| Page | What it does |
|------|--------------|
| **Register / Login / Logout** | Session-based auth. New users automatically get 12 default categories (via a trigger). |
| **Dashboard** | This month's income, expense and balance; budget progress bars (green / amber / red); spending-by-category bar chart; last 6 months income vs expense chart; 5 most recent transactions. |
| **Expenses** | Table with filters (month, category, search text); add, edit, and delete with confirmation. Validates amount > 0 and a required date. |
| **Income** | Add income, view history, delete. |
| **Categories & Budgets** | Add or delete categories. Deleting a category that still has transactions is **blocked by `ON DELETE RESTRICT`** with a friendly message. Set or update a monthly budget per expense category (SQL **UPSERT**). |
| **Reports** | Monthly summary from the `v_monthly_summary` view, category-wise totals for any month, payment-method breakdown, **CSV export**. |
| **Database Explorer** (`/database`) | Every table and view with row counts; click one to see columns (`PRAGMA table_info`), foreign keys (`PRAGMA foreign_key_list`), indexes, its `CREATE` statement and all rows. **Read-only SQL console** with 8 one-click example queries. Full `schema.sql` text. |

Design: navy blue theme, sidebar navigation, rounded cards, fade/slide animations, ₹ amounts in Indian digit grouping (₹1,23,456.00), flash messages, responsive on laptop screens.

---

## 🗂 ER Diagram

```mermaid
erDiagram
    USERS ||--o{ CATEGORIES : owns
    USERS ||--o{ EXPENSES : records
    USERS ||--o{ INCOMES : earns
    USERS ||--o{ BUDGETS : sets
    CATEGORIES ||--o{ EXPENSES : classifies
    CATEGORIES ||--o{ INCOMES : classifies
    CATEGORIES ||--o| BUDGETS : "limited by"
    PAYMENT_METHODS ||--o{ EXPENSES : "paid with"
    EXPENSES ||..o{ AUDIT_LOG : "trigger logs"
    INCOMES ||..o{ AUDIT_LOG : "trigger logs"

    USERS {
        INTEGER user_id PK
        TEXT name
        TEXT email UK
        TEXT password_hash
        TEXT created_at
    }
    CATEGORIES {
        INTEGER category_id PK
        INTEGER user_id FK
        TEXT name
        TEXT type "expense | income"
        TEXT color
    }
    PAYMENT_METHODS {
        INTEGER method_id PK
        TEXT name UK
    }
    EXPENSES {
        INTEGER expense_id PK
        INTEGER user_id FK
        INTEGER category_id FK
        INTEGER method_id FK
        REAL amount "CHECK > 0"
        TEXT description
        TEXT expense_date "YYYY-MM-DD"
        TEXT created_at
    }
    INCOMES {
        INTEGER income_id PK
        INTEGER user_id FK
        INTEGER category_id FK
        REAL amount "CHECK > 0"
        TEXT source
        TEXT income_date
        TEXT created_at
    }
    BUDGETS {
        INTEGER budget_id PK
        INTEGER user_id FK
        INTEGER category_id FK
        REAL monthly_limit "CHECK > 0"
    }
    AUDIT_LOG {
        INTEGER log_id PK
        TEXT table_name
        TEXT action "INSERT | UPDATE | DELETE"
        INTEGER record_id
        INTEGER user_id
        REAL amount
        TEXT changed_at
    }
```

---

## 🧱 Database design

### Tables

| Table | Purpose | Key constraints |
|-------|---------|-----------------|
| `users` | Registered users | `PK user_id`, `email UNIQUE`, `created_at DEFAULT now` |
| `categories` | Per-user expense/income categories | `FK user_id → users ON DELETE CASCADE`, `CHECK type IN ('expense','income')`, `UNIQUE(user_id, name, type)` |
| `payment_methods` | Lookup table: Cash, UPI, Debit Card, Credit Card, Net Banking | `name UNIQUE` |
| `expenses` | Every expense | `FK user_id CASCADE`, `FK category_id RESTRICT`, `FK method_id RESTRICT`, `CHECK amount > 0`, date format `CHECK` |
| `incomes` | Every income | `FK user_id CASCADE`, `FK category_id RESTRICT`, `CHECK amount > 0` |
| `budgets` | Monthly limit per category | `FK user_id CASCADE`, `FK category_id CASCADE`, `CHECK monthly_limit > 0`, `UNIQUE(user_id, category_id)` |
| `audit_log` | History of changes, filled **only by triggers** | `CHECK action IN ('INSERT','UPDATE','DELETE')` |

Normalisation: the tables are in **3NF**. Category names, colours and payment-method names are stored once and referenced by ID, and every non-key column depends only on its table's primary key.

### Indexes
- `idx_expenses_user_date` on `expenses(user_id, expense_date)`: dashboard, filters and monthly reports
- `idx_expenses_category` on `expenses(category_id)`: category totals and the RESTRICT check
- `idx_incomes_user_date` on `incomes(user_id, income_date)`

### Views
- `v_expense_details`: 4-table **JOIN** (expenses + users + categories + payment_methods)
- `v_monthly_summary`: income, expense and savings per user per month using **UNION ALL + GROUP BY**
- `v_budget_status`: budget vs amount spent this month using a **LEFT JOIN** to an aggregated subquery

### Triggers
- `trg_expenses_insert`, `trg_expenses_update`, `trg_expenses_delete`: write to `audit_log`
- `trg_incomes_insert`, `trg_incomes_delete`: write to `audit_log`
- `trg_users_default_categories`: gives every new user 8 expense and 4 income categories

`queries.sql` has **15 commented sample queries** for the viva: JOINs, aggregates, GROUP BY/HAVING, scalar and correlated subqueries, anti-join, NOT EXISTS, views, CASE, date functions, CTE + window function, triggers, transactions with ROLLBACK, and constraint violations.

---

## 🚀 Setup & run

Requires **Python 3.9+**. Nothing else to install: SQLite comes with Python.

### Windows (PowerShell)

```powershell
git clone https://github.com/vshriwas051-code/personal-expense-tracker.git
cd personal-expense-tracker
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
python seed.py
python app.py
```

> If PowerShell blocks `Activate.ps1`, run this once:
> `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`

### macOS / Linux

```bash
git clone https://github.com/vshriwas051-code/personal-expense-tracker.git
cd personal-expense-tracker
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
python seed.py
python app.py
```

Then open **http://127.0.0.1:5000** and log in with the demo account:

- **Email:** `demo@example.com`
- **Password:** `demo123`

`seed.py` creates about 3 months of realistic Indian student data (canteen, Swiggy, metro, PG rent, pocket money, internship stipend…) plus budgets. You can run it again at any time: it deletes and recreates the demo user, so nothing is duplicated.

### Run the tests

```powershell
python -m unittest -v
```

The 22 tests use a temporary database. They cover register, login, add/edit/delete expense, income, budgets (upsert), the category delete restriction, dashboard, reports and CSV export, the Database Explorer, the SQL console rejecting `DELETE`/`DROP`/etc., the audit-log triggers, DB constraints and the seed script.

---

## 🔍 Opening the database (3 ways)

**1. In the app: `/database` page**
Log in, then click **Database Explorer** in the sidebar. You can browse every table and view, see column details and foreign keys, and run read-only SQL. Only `SELECT`, `WITH` and `PRAGMA` are accepted, and the query runs on a read-only connection.

**2. SQLite command-line shell**
```powershell
sqlite3 expense_tracker.db
```
```sql
.tables
.schema expenses
.headers on
.mode column
SELECT * FROM v_monthly_summary;
.read queries.sql
.quit
```
(On Windows, download `sqlite-tools` from https://sqlite.org/download.html if the `sqlite3` command isn't found. macOS already includes it.)

**3. DB Browser for SQLite (GUI)**
Install it from https://sqlitebrowser.org, then **Open Database**, choose `expense_tracker.db`, and use the **Database Structure**, **Browse Data** and **Execute SQL** tabs. You can paste queries from `queries.sql` into Execute SQL.

---

## 📁 Project structure

```
personal-expense-tracker/
├── app.py              # Flask routes (all SQL is written by hand)
├── db.py               # SQLite connection + schema initialisation
├── schema.sql          # Tables, indexes, views, triggers
├── seed.py             # Demo user + 3 months of data
├── queries.sql         # 15 sample DBMS queries for the viva
├── templates/          # Jinja2 pages
├── static/style.css    # Navy theme, CSS charts, animations
├── static/app.js       # Confirm dialogs, flash dismiss, chart animation, SQL examples
├── tests/test_app.py   # unittest suite (Flask test client)
├── requirements.txt    # Flask, gunicorn
├── Procfile            # web: gunicorn app:app
└── render.yaml         # Render.com blueprint
```

---

## ☁️ Deploying on Render

1. Push this repo to GitHub (already done).
2. On https://render.com choose **New → Blueprint** and select the repo. `render.yaml` sets everything up: it installs the requirements, runs `seed.py`, starts `gunicorn app:app`, and generates `SECRET_KEY`.
   Or create a **Web Service** by hand with build command `pip install -r requirements.txt && python seed.py` and start command `gunicorn app:app`.
3. Environment variables:
   - `SECRET_KEY`: required in production (Render generates one).
   - `DATABASE_PATH` (optional): where the SQLite file lives.

> ⚠️ Render's free tier has an **ephemeral filesystem**. The SQLite file is reset on every redeploy or restart, and the demo data is re-seeded. That's fine for a demo. For permanent data, attach a Render persistent disk and set `DATABASE_PATH` to a file on it (for example `/var/data/expense_tracker.db`).
