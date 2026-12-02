"""Personal Expense Tracker — Flask application (raw SQL, SQLite)."""
import calendar
import csv
import io
import os
import re
import sqlite3
from datetime import date, datetime, timedelta
from functools import wraps

from flask import (Flask, Response, flash, redirect, render_template, request,
                   session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

import db
from db import execute, get_db, query

# ---------------------------------------------------------------------------
# App setup
# ---------------------------------------------------------------------------
app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "dev-secret-change-me")
app.config["DATABASE"] = os.environ.get("DATABASE_PATH", db.DEFAULT_DB_PATH)
app.teardown_appcontext(db.close_db)

db.init_db(app.config["DATABASE"])  # creates expense_tracker.db on first run

MONTH_NAMES = ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
               "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


# ---------------------------------------------------------------------------
# Template helpers
# ---------------------------------------------------------------------------
@app.template_filter("inr")
def format_inr(value):
    """Format a number in Indian style: ₹1,23,456.00"""
    try:
        value = float(value or 0)
    except (TypeError, ValueError):
        return value
    sign = "-" if value < 0 else ""
    whole, frac = f"{abs(value):.2f}".split(".")
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        whole = ",".join(groups) + "," + tail
    return f"{sign}₹{whole}.{frac}"


@app.template_filter("month_label")
def month_label(ym):
    """'2026-12' -> 'Dec 2026'"""
    try:
        y, m = ym.split("-")
        return f"{MONTH_NAMES[int(m) - 1]} {y}"
    except (ValueError, AttributeError, IndexError):
        return ym


@app.template_filter("nice_date")
def nice_date(d):
    try:
        return datetime.strptime(d, "%Y-%m-%d").strftime("%d %b %Y")
    except (TypeError, ValueError):
        return d


@app.context_processor
def inject_globals():
    ctx = {"current_user_name": session.get("user_name"), "current_user_email": None,
           "budget_alerts": [], "today": date.today().isoformat()}
    if "user_id" in session:
        user = query("SELECT name, email FROM users WHERE user_id = ?", (session["user_id"],), one=True)
        if user:
            ctx["current_user_name"], ctx["current_user_email"] = user["name"], user["email"]
            # Budgets at 75%+ this month feed the bell icon in the top bar
            ctx["budget_alerts"] = query("""SELECT category, percent_used FROM v_budget_status
                                            WHERE user_id = ? AND percent_used >= 75
                                            ORDER BY percent_used DESC""", (session["user_id"],))
    return ctx


def current_month():
    return date.today().strftime("%Y-%m")


def last_n_months(n):
    """List of the last n months as 'YYYY-MM', oldest first."""
    today = date.today()
    y, m = today.year, today.month
    months = []
    for _ in range(n):
        months.append(f"{y:04d}-{m:02d}")
        m -= 1
        if m == 0:
            y, m = y - 1, 12
    return list(reversed(months))


# ---------------------------------------------------------------------------
# Auth
# ---------------------------------------------------------------------------
def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if "user_id" not in session:
            flash("Please log in to continue.", "error")
            return redirect(url_for("login", next=request.path))
        if not query("SELECT 1 FROM users WHERE user_id = ?", (session["user_id"],), one=True):
            # e.g. the demo user was re-created by seed.py while this session was open
            session.clear()
            flash("Your session has expired. Please log in again.", "error")
            return redirect(url_for("login"))
        return view(*args, **kwargs)
    return wrapped


def uid():
    return session["user_id"]


@app.route("/")
def index():
    return redirect(url_for("dashboard" if "user_id" in session else "login"))


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        confirm = request.form.get("confirm", "")

        error = None
        if not name or not email or not password:
            error = "All fields are required."
        elif not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email):
            error = "Please enter a valid email address."
        elif len(password) < 6:
            error = "Password must be at least 6 characters."
        elif password != confirm:
            error = "Passwords do not match."

        if error is None:
            try:
                # trg_users_default_categories creates the default categories
                user_id = execute(
                    "INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)",
                    (name, email, generate_password_hash(password)))
            except sqlite3.IntegrityError:
                error = "An account with this email already exists."
            else:
                session.clear()
                session["user_id"] = user_id
                session["user_name"] = name
                flash(f"Welcome, {name}! Your account is ready.", "success")
                return redirect(url_for("dashboard"))
        flash(error, "error")
    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        user = query("SELECT user_id, name, password_hash FROM users WHERE email = ?",
                     (email,), one=True)
        if user and check_password_hash(user["password_hash"], password):
            session.clear()
            session["user_id"] = user["user_id"]
            session["user_name"] = user["name"]
            flash(f"Welcome back, {user['name']}!", "success")
            nxt = request.args.get("next", "")
            return redirect(nxt if nxt.startswith("/") and not nxt.startswith("//")
                            else url_for("dashboard"))
        flash("Invalid email or password.", "error")
    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    flash("You have been logged out.", "success")
    return redirect(url_for("login"))


# ---------------------------------------------------------------------------
# Dashboard
# ---------------------------------------------------------------------------
@app.route("/dashboard")
@login_required
def dashboard():
    today = date.today()
    month = current_month()
    totals = query("""
        SELECT COALESCE(total_income, 0) AS income, COALESCE(total_expense, 0) AS expense
        FROM v_monthly_summary WHERE user_id = ? AND month = ?""", (uid(), month), one=True)
    income = totals["income"] if totals else 0
    expense = totals["expense"] if totals else 0

    # Budgets: per-category rows + overall totals for the donut
    budgets = query("""SELECT * FROM v_budget_status WHERE user_id = ?
                       ORDER BY percent_used DESC""", (uid(),))
    budget_total = sum(b["monthly_limit"] for b in budgets)
    budget_used = sum(b["spent"] for b in budgets)
    donut = {
        "total": budget_total,
        "used": budget_used,
        "remaining": max(budget_total - budget_used, 0),
        "over": max(budget_used - budget_total, 0),
        "pct": round(budget_used * 100 / budget_total, 1) if budget_total else 0,
    }

    by_category = query("""
        SELECT category, category_color AS color, SUM(amount) AS total
        FROM v_expense_details
        WHERE user_id = ? AND substr(expense_date, 1, 7) = ?
        GROUP BY category_id ORDER BY total DESC""", (uid(), month))
    max_cat = max([r["total"] for r in by_category], default=0)

    # Calendar: days of the current month that have expenses
    day_rows = query("""SELECT CAST(substr(expense_date, 9, 2) AS INTEGER) AS day,
                               SUM(amount) AS total, COUNT(*) AS n
                        FROM expenses WHERE user_id = ? AND substr(expense_date, 1, 7) = ?
                        GROUP BY expense_date""", (uid(), month))
    calendar_data = {
        "label": month_label(month),
        "weeks": calendar.Calendar(firstweekday=0).monthdayscalendar(today.year, today.month),
        "days": {r["day"]: r for r in day_rows},
        "today": today.day,
    }

    recent = query("""
        SELECT 'expense' AS kind, expense_date AS tdate, category, category_color AS color,
               description AS note, amount, created_at
        FROM v_expense_details WHERE user_id = ?
        UNION ALL
        SELECT 'income', i.income_date, c.name, c.color, i.source, i.amount, i.created_at
        FROM incomes i JOIN categories c ON c.category_id = i.category_id
        WHERE i.user_id = ?
        ORDER BY tdate DESC, created_at DESC LIMIT 5""", (uid(), uid()))

    return render_template("dashboard.html", month=month, income=income, expense=expense,
                           balance=income - expense, budgets=budgets, donut=donut,
                           by_category=by_category, max_cat=max_cat,
                           cal=calendar_data, recent=recent, chart=trend_series(today))


def trend_series(today):
    """Income/expense series for the dashboard line chart: W (8 weeks), M (6 months), Y (12 months)."""
    series = {}

    # Monthly buckets come straight from the v_monthly_summary view
    months12 = last_n_months(12)
    rows = query("""SELECT month, total_income, total_expense FROM v_monthly_summary
                    WHERE user_id = ? AND month >= ?""", (uid(), months12[0]))
    lookup = {r["month"]: r for r in rows}
    for key, n in (("M", 6), ("Y", 12)):
        months = months12[-n:]
        series[key] = {
            "title": f"Last {n} months spending",
            "labels": [month_label(m) for m in months],
            "expense": [lookup[m]["total_expense"] if m in lookup else 0 for m in months],
            "income": [lookup[m]["total_income"] if m in lookup else 0 for m in months],
        }

    # Weekly buckets: last 8 weeks ending today, from daily totals
    start = today - timedelta(days=55)
    exp_days = {r["d"]: r["t"] for r in query(
        """SELECT expense_date AS d, SUM(amount) AS t FROM expenses
           WHERE user_id = ? AND expense_date >= ? GROUP BY expense_date""", (uid(), start.isoformat()))}
    inc_days = {r["d"]: r["t"] for r in query(
        """SELECT income_date AS d, SUM(amount) AS t FROM incomes
           WHERE user_id = ? AND income_date >= ? GROUP BY income_date""", (uid(), start.isoformat()))}
    labels, exp, inc = [], [], []
    for w in range(8):
        days = [(start + timedelta(days=w * 7 + i)).isoformat() for i in range(7)]
        labels.append((start + timedelta(days=w * 7)).strftime("%d %b"))
        exp.append(round(sum(exp_days.get(d, 0) for d in days), 2))
        inc.append(round(sum(inc_days.get(d, 0) for d in days), 2))
    series["W"] = {"title": "Last 8 weeks spending", "labels": labels, "expense": exp, "income": inc}
    return series


# ---------------------------------------------------------------------------
# Shared form helpers
# ---------------------------------------------------------------------------
def user_categories(kind):
    return query("""SELECT category_id, name, color FROM categories
                    WHERE user_id = ? AND type = ? ORDER BY name""", (uid(), kind))


def payment_methods():
    return query("SELECT method_id, name FROM payment_methods ORDER BY method_id")


def parse_amount(raw):
    try:
        amount = round(float(raw), 2)
    except (TypeError, ValueError):
        return None
    return amount if amount > 0 else None


def parse_date(raw):
    try:
        return datetime.strptime(raw or "", "%Y-%m-%d").date().isoformat()
    except ValueError:
        return None


def validate_transaction(form, kind):
    """Validate an expense/income form. Returns (data, error)."""
    amount = parse_amount(form.get("amount"))
    tdate = parse_date(form.get("date"))
    try:
        category_id = int(form.get("category_id", ""))
    except ValueError:
        category_id = None

    if amount is None:
        return None, "Amount must be a number greater than 0."
    if tdate is None:
        return None, "Please choose a valid date."
    if category_id is None or not query(
            "SELECT 1 FROM categories WHERE category_id = ? AND user_id = ? AND type = ?",
            (category_id, uid(), kind), one=True):
        return None, "Please choose a valid category."

    data = {"amount": amount, "date": tdate, "category_id": category_id,
            "text": form.get("description" if kind == "expense" else "source", "").strip()}
    if kind == "expense":
        try:
            method_id = int(form.get("method_id", ""))
        except ValueError:
            method_id = None
        if method_id is None or not query("SELECT 1 FROM payment_methods WHERE method_id = ?",
                                          (method_id,), one=True):
            return None, "Please choose a payment method."
        data["method_id"] = method_id
    return data, None


# ---------------------------------------------------------------------------
# Expenses
# ---------------------------------------------------------------------------
@app.route("/expenses")
@login_required
def expenses():
    month = request.args.get("month", "").strip()
    category_id = request.args.get("category_id", "").strip()
    q = request.args.get("q", "").strip()

    sql = "SELECT * FROM v_expense_details WHERE user_id = ?"
    params = [uid()]
    if re.fullmatch(r"\d{4}-\d{2}", month):
        sql += " AND substr(expense_date, 1, 7) = ?"
        params.append(month)
    if category_id.isdigit():
        sql += " AND category_id = ?"
        params.append(int(category_id))
    if q:
        sql += " AND (description LIKE ? OR category LIKE ? OR payment_method LIKE ?)"
        params += [f"%{q}%"] * 3
    sql += " ORDER BY expense_date DESC, expense_id DESC"

    rows = query(sql, params)
    total = sum(r["amount"] for r in rows)
    return render_template("expenses.html", rows=rows, total=total,
                           categories=user_categories("expense"),
                           f={"month": month, "category_id": category_id, "q": q})


@app.route("/expenses/add", methods=["GET", "POST"])
@login_required
def add_expense():
    if request.method == "POST":
        data, error = validate_transaction(request.form, "expense")
        if error:
            flash(error, "error")
        else:
            execute("""INSERT INTO expenses (user_id, category_id, method_id, amount,
                                              description, expense_date)
                       VALUES (?, ?, ?, ?, ?, ?)""",
                    (uid(), data["category_id"], data["method_id"], data["amount"],
                     data["text"], data["date"]))
            flash("Expense added.", "success")
            return redirect(url_for("expenses"))
    return render_template("expense_form.html", expense=None, form=request.form,
                           categories=user_categories("expense"), methods=payment_methods())


@app.route("/expenses/<int:expense_id>/edit", methods=["GET", "POST"])
@login_required
def edit_expense(expense_id):
    expense = query("SELECT * FROM expenses WHERE expense_id = ? AND user_id = ?",
                    (expense_id, uid()), one=True)
    if expense is None:
        flash("Expense not found.", "error")
        return redirect(url_for("expenses"))
    if request.method == "POST":
        data, error = validate_transaction(request.form, "expense")
        if error:
            flash(error, "error")
        else:
            execute("""UPDATE expenses SET category_id = ?, method_id = ?, amount = ?,
                              description = ?, expense_date = ?
                       WHERE expense_id = ? AND user_id = ?""",
                    (data["category_id"], data["method_id"], data["amount"], data["text"],
                     data["date"], expense_id, uid()))
            flash("Expense updated.", "success")
            return redirect(url_for("expenses"))
    return render_template("expense_form.html", expense=expense, form=request.form,
                           categories=user_categories("expense"), methods=payment_methods())


@app.route("/expenses/<int:expense_id>/delete", methods=["POST"])
@login_required
def delete_expense(expense_id):
    cur = get_db().execute("DELETE FROM expenses WHERE expense_id = ? AND user_id = ?",
                           (expense_id, uid()))
    get_db().commit()
    flash("Expense deleted." if cur.rowcount else "Expense not found.",
          "success" if cur.rowcount else "error")
    return redirect(request.referrer or url_for("expenses"))


# ---------------------------------------------------------------------------
# Income
# ---------------------------------------------------------------------------
@app.route("/income", methods=["GET", "POST"])
@login_required
def income():
    if request.method == "POST":
        data, error = validate_transaction(request.form, "income")
        if error:
            flash(error, "error")
        else:
            execute("""INSERT INTO incomes (user_id, category_id, amount, source, income_date)
                       VALUES (?, ?, ?, ?, ?)""",
                    (uid(), data["category_id"], data["amount"], data["text"], data["date"]))
            flash("Income added.", "success")
            return redirect(url_for("income"))

    rows = query("""
        SELECT i.income_id, i.income_date, i.amount, i.source,
               c.name AS category, c.color
        FROM incomes i JOIN categories c ON c.category_id = i.category_id
        WHERE i.user_id = ? ORDER BY i.income_date DESC, i.income_id DESC""", (uid(),))
    total = sum(r["amount"] for r in rows)
    return render_template("income.html", rows=rows, total=total,
                           categories=user_categories("income"), form=request.form)


@app.route("/income/<int:income_id>/delete", methods=["POST"])
@login_required
def delete_income(income_id):
    cur = get_db().execute("DELETE FROM incomes WHERE income_id = ? AND user_id = ?",
                           (income_id, uid()))
    get_db().commit()
    flash("Income deleted." if cur.rowcount else "Income not found.",
          "success" if cur.rowcount else "error")
    return redirect(url_for("income"))


# ---------------------------------------------------------------------------
# Categories & Budgets
# ---------------------------------------------------------------------------
@app.route("/categories")
@login_required
def categories():
    rows = query("""
        SELECT c.category_id, c.name, c.type, c.color,
               (SELECT COUNT(*) FROM expenses e WHERE e.category_id = c.category_id) +
               (SELECT COUNT(*) FROM incomes  i WHERE i.category_id = c.category_id) AS tx_count,
               b.monthly_limit, b.budget_id
        FROM categories c
        LEFT JOIN budgets b ON b.category_id = c.category_id AND b.user_id = c.user_id
        WHERE c.user_id = ?
        ORDER BY c.type, c.name""", (uid(),))
    budgets = query("SELECT * FROM v_budget_status WHERE user_id = ? ORDER BY category",
                    (uid(),))
    return render_template("categories.html",
                           expense_cats=[r for r in rows if r["type"] == "expense"],
                           income_cats=[r for r in rows if r["type"] == "income"],
                           budgets=budgets)


@app.route("/categories/add", methods=["POST"])
@login_required
def add_category():
    name = request.form.get("name", "").strip()
    ctype = request.form.get("type", "")
    color = request.form.get("color", "#4f8cff")
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
        color = "#4f8cff"
    if not name or ctype not in ("expense", "income"):
        flash("Category name and type are required.", "error")
    elif len(name) > 40:
        flash("Category name is too long (max 40 characters).", "error")
    else:
        try:
            execute("INSERT INTO categories (user_id, name, type, color) VALUES (?, ?, ?, ?)",
                    (uid(), name, ctype, color))
            flash(f"Category '{name}' added.", "success")
        except sqlite3.IntegrityError:
            flash(f"You already have an {ctype} category called '{name}'.", "error")
    return redirect(url_for("categories"))


@app.route("/categories/<int:category_id>/delete", methods=["POST"])
@login_required
def delete_category(category_id):
    cat = query("SELECT name FROM categories WHERE category_id = ? AND user_id = ?",
                (category_id, uid()), one=True)
    if cat is None:
        flash("Category not found.", "error")
        return redirect(url_for("categories"))
    try:
        execute("DELETE FROM categories WHERE category_id = ? AND user_id = ?",
                (category_id, uid()))
        flash(f"Category '{cat['name']}' deleted.", "success")
    except sqlite3.IntegrityError:
        # FOREIGN KEY ... ON DELETE RESTRICT on expenses/incomes blocked the delete
        get_db().rollback()
        flash(f"Cannot delete '{cat['name']}' because it still has transactions. "
              "Delete or re-categorise them first (ON DELETE RESTRICT).", "error")
    return redirect(url_for("categories"))


@app.route("/budgets/set", methods=["POST"])
@login_required
def set_budget():
    try:
        category_id = int(request.form.get("category_id", ""))
    except ValueError:
        category_id = None
    limit = parse_amount(request.form.get("monthly_limit"))
    if category_id is None or not query(
            "SELECT 1 FROM categories WHERE category_id = ? AND user_id = ? AND type = 'expense'",
            (category_id, uid()), one=True):
        flash("Please choose a valid expense category.", "error")
    elif limit is None:
        flash("Budget must be a number greater than 0.", "error")
    else:
        # UPSERT: insert, or update the existing row on UNIQUE(user_id, category_id) conflict
        execute("""INSERT INTO budgets (user_id, category_id, monthly_limit) VALUES (?, ?, ?)
                   ON CONFLICT (user_id, category_id)
                   DO UPDATE SET monthly_limit = excluded.monthly_limit""",
                (uid(), category_id, limit))
        flash("Budget saved.", "success")
    return redirect(url_for("categories"))


@app.route("/budgets/<int:budget_id>/delete", methods=["POST"])
@login_required
def delete_budget(budget_id):
    execute("DELETE FROM budgets WHERE budget_id = ? AND user_id = ?", (budget_id, uid()))
    flash("Budget removed.", "success")
    return redirect(url_for("categories"))


# ---------------------------------------------------------------------------
# Reports
# ---------------------------------------------------------------------------
@app.route("/reports")
@login_required
def reports():
    summary = query("""SELECT * FROM v_monthly_summary WHERE user_id = ?
                       ORDER BY month DESC""", (uid(),))
    month = request.args.get("month", "").strip()
    if not re.fullmatch(r"\d{4}-\d{2}", month):
        month = current_month()
    cat_totals = query("""
        SELECT category, category_color AS color, COUNT(*) AS tx_count,
               SUM(amount) AS total, AVG(amount) AS average, MAX(amount) AS largest
        FROM v_expense_details
        WHERE user_id = ? AND substr(expense_date, 1, 7) = ?
        GROUP BY category_id ORDER BY total DESC""", (uid(), month))
    month_total = sum(r["total"] for r in cat_totals)
    method_totals = query("""
        SELECT payment_method, COUNT(*) AS tx_count, SUM(amount) AS total
        FROM v_expense_details
        WHERE user_id = ? AND substr(expense_date, 1, 7) = ?
        GROUP BY method_id ORDER BY total DESC""", (uid(), month))
    return render_template("reports.html", summary=summary, month=month,
                           cat_totals=cat_totals, month_total=month_total,
                           method_totals=method_totals)


@app.route("/reports/export.csv")
@login_required
def export_csv():
    month = request.args.get("month", "").strip()
    sql = """SELECT expense_date, category, payment_method, description, amount
             FROM v_expense_details WHERE user_id = ?"""
    params = [uid()]
    if re.fullmatch(r"\d{4}-\d{2}", month):
        sql += " AND substr(expense_date, 1, 7) = ?"
        params.append(month)
    sql += " ORDER BY expense_date, expense_id"

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Date", "Category", "Payment Method", "Description", "Amount (INR)"])
    for r in query(sql, params):
        writer.writerow([r["expense_date"], r["category"], r["payment_method"],
                         r["description"] or "", f"{r['amount']:.2f}"])
    filename = f"expenses_{month or 'all'}.csv"
    return Response(buf.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": f"attachment; filename={filename}"})


# ---------------------------------------------------------------------------
# Database Explorer
# ---------------------------------------------------------------------------
EXAMPLE_QUERIES = [
    ("JOIN — expenses with names",
     """SELECT e.expense_id, u.name AS user, e.expense_date, c.name AS category,
       pm.name AS method, e.amount, e.description
FROM expenses e
JOIN users u            ON u.user_id = e.user_id
JOIN categories c       ON c.category_id = e.category_id
JOIN payment_methods pm ON pm.method_id = e.method_id
ORDER BY e.expense_date DESC
LIMIT 20;"""),
    ("GROUP BY + HAVING",
     """SELECT c.name AS category, COUNT(*) AS transactions, SUM(e.amount) AS total
FROM expenses e
JOIN categories c ON c.category_id = e.category_id
GROUP BY c.category_id
HAVING SUM(e.amount) > 1000
ORDER BY total DESC;"""),
    ("Subquery — above average",
     """SELECT expense_id, expense_date, amount, description
FROM expenses
WHERE amount > (SELECT AVG(amount) FROM expenses)
ORDER BY amount DESC;"""),
    ("View — monthly summary",
     """SELECT u.name, s.month, s.total_income, s.total_expense, s.savings
FROM v_monthly_summary s
JOIN users u ON u.user_id = s.user_id
ORDER BY u.name, s.month;"""),
    ("Aggregates per user",
     """SELECT u.name, COUNT(e.expense_id) AS expenses,
       ROUND(SUM(e.amount), 2) AS total, ROUND(AVG(e.amount), 2) AS average,
       MIN(e.amount) AS smallest, MAX(e.amount) AS largest
FROM users u
LEFT JOIN expenses e ON e.user_id = u.user_id
GROUP BY u.user_id;"""),
    ("Budget status (LEFT JOIN view)",
     "SELECT category, monthly_limit, spent, remaining, percent_used\n"
     "FROM v_budget_status\nORDER BY percent_used DESC;"),
    ("Audit log (from triggers)",
     "SELECT * FROM audit_log\nORDER BY log_id DESC\nLIMIT 25;"),
    ("PRAGMA — table structure",
     "PRAGMA table_info(expenses);"),
]

FORBIDDEN_SQL = re.compile(
    r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|REPLACE|ATTACH|DETACH|VACUUM|REINDEX|"
    r"TRUNCATE|GRANT|REVOKE|BEGIN|COMMIT|ROLLBACK|SAVEPOINT|RELEASE)\b", re.IGNORECASE)


def check_readonly_sql(sql):
    """Return an error message if the SQL is not a single read-only statement."""
    # Remove comments and string literals before inspecting keywords
    cleaned = re.sub(r"--[^\n]*", " ", sql)
    cleaned = re.sub(r"/\*.*?\*/", " ", cleaned, flags=re.S)
    cleaned = re.sub(r"'(?:[^']|'')*'", "''", cleaned)
    cleaned = cleaned.strip().rstrip(";").strip()
    if not cleaned:
        return "Please enter a query."
    if ";" in cleaned:
        return "Multiple statements are not allowed — run one statement at a time."
    first = cleaned.split(None, 1)[0].upper()
    if first not in ("SELECT", "WITH", "PRAGMA"):
        return (f"'{first}' statements are not allowed. The console is read-only: "
                "only SELECT, WITH and PRAGMA queries can be run.")
    bad = FORBIDDEN_SQL.search(cleaned)
    if bad:
        return f"'{bad.group(1).upper()}' is not allowed in the read-only console."
    if first == "PRAGMA" and "=" in cleaned:
        return "PRAGMA assignments are not allowed — only read PRAGMAs."
    return None


def db_objects():
    objs = query("""SELECT name, type FROM sqlite_master
                    WHERE type IN ('table', 'view') AND name NOT LIKE 'sqlite_%'
                    ORDER BY type, name""")
    result = []
    for o in objs:
        count = get_db().execute(f'SELECT COUNT(*) FROM "{o["name"]}"').fetchone()[0]
        result.append({"name": o["name"], "type": o["type"], "count": count})
    return result


@app.route("/database", methods=["GET", "POST"])
@login_required
def database():
    sql = request.form.get("sql", "") if request.method == "POST" else ""
    result, error = None, None
    if request.method == "POST":
        error = check_readonly_sql(sql)
        if error is None:
            # Second line of defence: the console runs on a READ-ONLY connection
            conn = db.connect(app.config["DATABASE"], read_only=True)
            try:
                cur = conn.execute(sql)
                columns = [d[0] for d in cur.description] if cur.description else []
                rows = cur.fetchmany(1000)
                result = {"columns": columns, "rows": rows}
            except sqlite3.Error as e:
                error = f"SQL error: {e}"
            finally:
                conn.close()

    others = query("""SELECT name, type, tbl_name FROM sqlite_master
                      WHERE type IN ('index', 'trigger') AND name NOT LIKE 'sqlite_%'
                      ORDER BY type, name""")
    return render_template("database.html", objects=db_objects(), others=others,
                           sql=sql, result=result, error=error,
                           examples=EXAMPLE_QUERIES, schema=db.read_schema())


@app.route("/database/<name>")
@login_required
def database_table(name):
    objects = db_objects()
    obj = next((o for o in objects if o["name"] == name), None)
    if obj is None:
        flash(f"No table or view named '{name}'.", "error")
        return redirect(url_for("database"))
    columns = query(f'PRAGMA table_info("{name}")')
    fks = query(f'PRAGMA foreign_key_list("{name}")')
    indexes = query(f'PRAGMA index_list("{name}")')
    cur = get_db().execute(f'SELECT * FROM "{name}" LIMIT 1000')
    col_names = [d[0] for d in cur.description]
    rows = cur.fetchall()
    ddl = query("SELECT sql FROM sqlite_master WHERE name = ?", (name,), one=True)
    return render_template("database_table.html", obj=obj, objects=objects,
                           columns=columns, fks=fks, indexes=indexes,
                           col_names=col_names, rows=rows, ddl=ddl["sql"] if ddl else "")


@app.errorhandler(404)
def not_found(e):
    return render_template("error.html", code=404, message="Page not found."), 404


if __name__ == "__main__":
    app.run(debug=True)
