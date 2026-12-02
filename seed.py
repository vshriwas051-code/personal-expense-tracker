"""Seed the database with a demo user and 6 months of realistic data (the current month + 5 before it).

    python seed.py

Login: demo@example.com / demo123
Safe to run repeatedly: the demo user (and all their data) is removed first.
"""
import calendar
import os
import random
from datetime import date

from werkzeug.security import generate_password_hash

import db

DEMO_EMAIL = "demo@example.com"
DEMO_PASSWORD = "demo123"
DEMO_NAME = "Demo Student"

# (description, min, max, payment method, probability per day)
DAILY = {
    "Food": [
        ("Canteen lunch", 60, 140, "UPI", 0.55),
        ("Chai & samosa", 20, 60, "Cash", 0.45),
        ("Swiggy order", 180, 420, "UPI", 0.12),
        ("Zomato dinner", 200, 480, "UPI", 0.08),
        ("Groceries - D-Mart", 300, 850, "Debit Card", 0.05),
        ("Fruit juice", 40, 90, "Cash", 0.10),
    ],
    "Transport": [
        ("Metro card recharge", 200, 300, "UPI", 0.06),
        ("Auto rickshaw", 40, 120, "Cash", 0.15),
        ("Rapido bike taxi", 50, 110, "UPI", 0.10),
        ("Ola to station", 150, 320, "UPI", 0.03),
    ],
    "Entertainment": [
        ("Movie at PVR", 220, 420, "UPI", 0.04),
        ("Bowling with friends", 300, 500, "UPI", 0.015),
        ("Cafe hangout", 150, 380, "UPI", 0.05),
    ],
    "Education": [
        ("Printouts & photocopy", 20, 90, "Cash", 0.08),
        ("Stationery", 60, 220, "Cash", 0.03),
    ],
    "Health": [
        ("Pharmacy - medicines", 90, 350, "UPI", 0.03),
    ],
    "Shopping": [
        ("Amazon order", 299, 1499, "Credit Card", 0.025),
        ("Clothes - Myntra", 499, 1599, "Credit Card", 0.015),
    ],
    "Other": [
        ("Haircut", 120, 200, "Cash", 0.02),
        ("Laundry", 80, 160, "Cash", 0.04),
    ],
}

# (category, description, amount, method, day of month)
MONTHLY_EXPENSES = [
    ("Bills", "PG rent share", 3500, "Net Banking", 2),
    ("Bills", "Mobile recharge (Jio)", 299, "UPI", 1),
    ("Bills", "WiFi share", 250, "UPI", 5),
    ("Bills", "Electricity share", 380, "UPI", 9),
    ("Health", "Gym membership", 800, "UPI", 1),
    ("Entertainment", "Netflix share", 149, "UPI", 3),
    ("Entertainment", "Spotify Premium", 59, "Debit Card", 6),
]

# (category, source, min, max, day, probability per month)
MONTHLY_INCOME = [
    ("Pocket Money", "Monthly pocket money from parents", 10000, 10000, 1, 1.0),
    ("Salary", "Internship stipend", 6000, 6000, 1, 1.0),
    ("Freelance", "Website project for client", 2500, 6000, 18, 0.7),
    ("Other", "Birthday gift / cashback", 300, 1500, 22, 0.4),
]

ONE_OFF = [  # (months ago, category, description, amount, method, day)
    (3, "Education", "Semester exam fee", 1800, "Net Banking", 12),
    (2, "Education", "Udemy course - Python", 499, "Debit Card", 8),
    (2, "Shopping", "Boat earphones", 999, "UPI", 14),
    (1, "Education", "DBMS reference book", 545, "UPI", 6),
    (1, "Other", "Gift for friend's birthday", 600, "UPI", 20),
    (1, "Shopping", "Diwali shopping", 2200, "Credit Card", 25),
]

BUDGETS = {"Food": 5000, "Transport": 1200, "Bills": 4600, "Entertainment": 900,
           "Shopping": 1500, "Education": 800}


def month_start(today, months_ago):
    y, m = today.year, today.month - months_ago
    while m <= 0:
        y, m = y - 1, m + 12
    return y, m


def seed(db_path=None):
    db_path = db_path or os.environ.get("DATABASE_PATH", db.DEFAULT_DB_PATH)
    db.init_db(db_path)
    conn = db.connect(db_path)
    rng = random.Random(2026)
    today = date.today()

    try:
        # --- 1. Reset the demo user (children first: categories use ON DELETE RESTRICT) ---
        old = conn.execute("SELECT user_id FROM users WHERE email = ?", (DEMO_EMAIL,)).fetchone()
        if old:
            uid = old["user_id"]
            conn.execute("DELETE FROM expenses WHERE user_id = ?", (uid,))
            conn.execute("DELETE FROM incomes  WHERE user_id = ?", (uid,))
            conn.execute("DELETE FROM users    WHERE user_id = ?", (uid,))  # cascades categories, budgets
            conn.execute("DELETE FROM audit_log WHERE user_id = ?", (uid,))

        # --- 2. Create the user (trigger adds default categories) ---
        cur = conn.execute("INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)",
                           (DEMO_NAME, DEMO_EMAIL, generate_password_hash(DEMO_PASSWORD)))
        uid = cur.lastrowid

        cats = {(r["name"], r["type"]): r["category_id"] for r in conn.execute(
            "SELECT category_id, name, type FROM categories WHERE user_id = ?", (uid,))}
        methods = {r["name"]: r["method_id"] for r in conn.execute(
            "SELECT method_id, name FROM payment_methods")}

        expenses, incomes = [], []

        def add_exp(cat, desc, amount, method, d):
            if d <= today:
                expenses.append((uid, cats[(cat, "expense")], methods[method],
                                 round(amount, 2), desc, d.isoformat()))

        # --- 3. Generate 5 full past months + the current month up to today ---
        for months_ago in range(5, -1, -1):
            y, m = month_start(today, months_ago)
            days = calendar.monthrange(y, m)[1]

            for cat, src, lo, hi, day, prob in MONTHLY_INCOME:
                d = date(y, m, min(day, days))
                if d <= today and rng.random() < prob:
                    amt = lo if lo == hi else rng.randrange(lo, hi + 1, 50)
                    incomes.append((uid, cats[(cat, "income")], amt, src, d.isoformat()))

            for cat, desc, amt, method, day in MONTHLY_EXPENSES:
                add_exp(cat, desc, amt, method, date(y, m, min(day, days)))

            for ago, cat, desc, amt, method, day in ONE_OFF:
                if ago == months_ago:
                    add_exp(cat, desc, amt, method, date(y, m, min(day, days)))

            for day in range(1, days + 1):
                d = date(y, m, day)
                for cat, items in DAILY.items():
                    for desc, lo, hi, method, prob in items:
                        if rng.random() < prob:
                            add_exp(cat, desc, rng.randint(lo, hi), method, d)

        # Guarantee a few entries today so the dashboard always has fresh data
        add_exp("Food", "Canteen breakfast", 70, "UPI", today)
        add_exp("Transport", "Auto to college", 60, "Cash", today)

        conn.executemany("""INSERT INTO expenses (user_id, category_id, method_id, amount,
                                                  description, expense_date)
                            VALUES (?, ?, ?, ?, ?, ?)""", sorted(expenses, key=lambda e: e[5]))
        conn.executemany("""INSERT INTO incomes (user_id, category_id, amount, source, income_date)
                            VALUES (?, ?, ?, ?, ?)""", sorted(incomes, key=lambda i: i[4]))

        # --- 4. Budgets ---
        conn.executemany("INSERT INTO budgets (user_id, category_id, monthly_limit) VALUES (?, ?, ?)",
                         [(uid, cats[(c, "expense")], lim) for c, lim in BUDGETS.items()])

        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    print(f"Seeded demo user '{DEMO_EMAIL}' (password: {DEMO_PASSWORD})")
    print(f"  {len(expenses)} expenses, {len(incomes)} incomes, {len(BUDGETS)} budgets")
    print(f"  Database: {db_path}")


if __name__ == "__main__":
    seed()
