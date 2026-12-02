"""End-to-end tests using Flask's test client.

    python -m unittest -v

Uses a temporary database file, so expense_tracker.db is never touched.
"""
import os
import sqlite3
import sys
import tempfile
import unittest
from contextlib import contextmanager
from datetime import date

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

_tmpdir = tempfile.mkdtemp()
TEST_DB = os.path.join(_tmpdir, "test_expense_tracker.db")
os.environ["DATABASE_PATH"] = TEST_DB  # must be set before importing app

import app as app_module  # noqa: E402
import seed  # noqa: E402

app = app_module.app
TODAY = date.today().isoformat()
MONTH = TODAY[:7]


@contextmanager
def raw_db():
    """Direct connection to the test DB, always closed afterwards."""
    conn = sqlite3.connect(TEST_DB)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
    finally:
        conn.close()


class ExpenseTrackerTests(unittest.TestCase):
    counter = 0

    def setUp(self):
        app.config["TESTING"] = True
        self.client = app.test_client()
        ExpenseTrackerTests.counter += 1
        self.email = f"student{self.counter}@test.com"
        self.register(self.email)

    # ---------- helpers ----------
    def register(self, email, password="secret123", name="Test Student"):
        return self.client.post("/register", data={
            "name": name, "email": email, "password": password, "confirm": password,
        }, follow_redirects=True)

    def login(self, email, password="secret123"):
        return self.client.post("/login", data={"email": email, "password": password},
                                follow_redirects=True)

    def user_id(self):
        with raw_db() as c:
            return c.execute("SELECT user_id FROM users WHERE email = ?", (self.email,)).fetchone()[0]

    def category_id(self, name, ctype="expense"):
        with raw_db() as c:
            return c.execute("SELECT category_id FROM categories WHERE user_id = ? AND name = ? AND type = ?",
                             (self.user_id(), name, ctype)).fetchone()[0]

    def add_expense(self, amount="250", desc="Lunch", category="Food", d=TODAY):
        return self.client.post("/expenses/add", data={
            "amount": amount, "date": d, "category_id": self.category_id(category),
            "method_id": 2, "description": desc,
        }, follow_redirects=True)

    def expenses(self):
        with raw_db() as c:
            return c.execute("SELECT * FROM expenses WHERE user_id = ? ORDER BY expense_id",
                             (self.user_id(),)).fetchall()

    # ---------- auth ----------
    def test_register_creates_user_and_default_categories(self):
        with raw_db() as c:
            n = c.execute("SELECT COUNT(*) FROM categories WHERE user_id = ?", (self.user_id(),)).fetchone()[0]
        self.assertEqual(n, 12)  # 8 expense + 4 income from trigger

    def test_register_duplicate_email_rejected(self):
        self.client.get("/logout")
        r = self.register(self.email)
        self.assertIn(b"already exists", r.data)

    def test_login_logout(self):
        self.client.get("/logout")
        r = self.client.get("/dashboard", follow_redirects=True)
        self.assertIn(b"Please log in", r.data)
        r = self.login(self.email, "wrong-password")
        self.assertIn(b"Invalid email or password", r.data)
        r = self.login(self.email)
        self.assertIn(b"Welcome back", r.data)
        self.assertIn(b"Dashboard", r.data)

    # ---------- expenses ----------
    def test_add_edit_delete_expense(self):
        r = self.add_expense("250.50", "Canteen lunch")
        self.assertIn(b"Expense added", r.data)
        self.assertIn(b"Canteen lunch", r.data)
        exp = self.expenses()[0]
        self.assertEqual(exp["amount"], 250.5)

        r = self.client.get(f"/expenses/{exp['expense_id']}/edit")
        self.assertEqual(r.status_code, 200)
        self.assertIn(b"Canteen lunch", r.data)

        r = self.client.post(f"/expenses/{exp['expense_id']}/edit", data={
            "amount": "300", "date": TODAY, "category_id": self.category_id("Transport"),
            "method_id": 1, "description": "Auto ride",
        }, follow_redirects=True)
        self.assertIn(b"Expense updated", r.data)
        exp = self.expenses()[0]
        self.assertEqual((exp["amount"], exp["description"]), (300, "Auto ride"))

        r = self.client.post(f"/expenses/{exp['expense_id']}/delete", follow_redirects=True)
        self.assertIn(b"Expense deleted", r.data)
        self.assertEqual(len(self.expenses()), 0)

    def test_expense_validation(self):
        r = self.add_expense(amount="0")
        self.assertIn(b"greater than 0", r.data)
        r = self.add_expense(amount="-5")
        self.assertIn(b"greater than 0", r.data)
        r = self.add_expense(d="")
        self.assertIn(b"valid date", r.data)
        self.assertEqual(len(self.expenses()), 0)

    def test_expense_filters(self):
        self.add_expense("100", "Pizza night", "Food")
        self.add_expense("50", "Metro ride", "Transport")
        r = self.client.get("/expenses?q=pizza")
        self.assertIn(b"Pizza night", r.data)
        self.assertNotIn(b"Metro ride", r.data)
        r = self.client.get(f"/expenses?category_id={self.category_id('Transport')}&month={MONTH}")
        self.assertIn(b"Metro ride", r.data)
        self.assertNotIn(b"Pizza night", r.data)

    def test_cannot_touch_other_users_expense(self):
        self.add_expense("100", "Mine")
        exp_id = self.expenses()[0]["expense_id"]
        self.client.get("/logout")
        self.register("intruder@test.com")
        self.client.post(f"/expenses/{exp_id}/delete")
        r = self.client.get(f"/expenses/{exp_id}/edit", follow_redirects=True)
        self.assertIn(b"Expense not found", r.data)
        self.client.get("/logout")
        self.login(self.email)
        self.assertEqual(len(self.expenses()), 1)

    # ---------- income ----------
    def test_add_and_delete_income(self):
        r = self.client.post("/income", data={
            "amount": "8000", "date": TODAY, "category_id": self.category_id("Pocket Money", "income"),
            "source": "From parents",
        }, follow_redirects=True)
        self.assertIn(b"Income added", r.data)
        self.assertIn(b"From parents", r.data)
        with raw_db() as c:
            inc = c.execute("SELECT income_id FROM incomes WHERE user_id = ?", (self.user_id(),)).fetchone()
        r = self.client.post(f"/income/{inc[0]}/delete", follow_redirects=True)
        self.assertIn(b"Income deleted", r.data)

    # ---------- categories & budgets ----------
    def test_add_category_and_duplicate(self):
        r = self.client.post("/categories/add", data={"name": "Hostel Mess", "type": "expense", "color": "#123456"},
                             follow_redirects=True)
        self.assertIn(b"Category &#39;Hostel Mess&#39; added", r.data)
        r = self.client.post("/categories/add", data={"name": "Hostel Mess", "type": "expense"},
                             follow_redirects=True)
        self.assertIn(b"already have", r.data)

    def test_delete_unused_category(self):
        cid = self.category_id("Health")
        r = self.client.post(f"/categories/{cid}/delete", follow_redirects=True)
        self.assertIn(b"deleted", r.data)

    def test_category_delete_restricted_when_used(self):
        self.add_expense("120", "Pizza", "Food")
        cid = self.category_id("Food")
        r = self.client.post(f"/categories/{cid}/delete", follow_redirects=True)
        self.assertIn(b"Cannot delete", r.data)
        self.assertIn(b"ON DELETE RESTRICT", r.data)
        self.assertEqual(self.category_id("Food"), cid)  # still exists

    def test_set_and_update_budget(self):
        cid = self.category_id("Food")
        r = self.client.post("/budgets/set", data={"category_id": cid, "monthly_limit": "3000"},
                             follow_redirects=True)
        self.assertIn(b"Budget saved", r.data)
        self.client.post("/budgets/set", data={"category_id": cid, "monthly_limit": "4000"})
        with raw_db() as c:
            rows = c.execute("SELECT monthly_limit FROM budgets WHERE user_id = ?", (self.user_id(),)).fetchall()
        self.assertEqual([r[0] for r in rows], [4000])  # upsert, no duplicate
        self.add_expense("1000", "Groceries", "Food")
        with raw_db() as c:
            status = c.execute("SELECT spent, percent_used FROM v_budget_status WHERE user_id = ?",
                               (self.user_id(),)).fetchone()
        self.assertEqual((status[0], status[1]), (1000, 25.0))
        r = self.client.post("/budgets/set", data={"category_id": cid, "monthly_limit": "-1"},
                             follow_redirects=True)
        self.assertIn(b"greater than 0", r.data)

    # ---------- pages ----------
    def test_dashboard_loads(self):
        self.add_expense("500", "Books", "Education")
        r = self.client.get("/dashboard")
        self.assertEqual(r.status_code, 200)
        self.assertIn(b"Income this month", r.data)
        self.assertIn("₹500.00".encode(), r.data)
        self.assertIn(b"Books", r.data)

    def test_reports_and_csv_export(self):
        self.add_expense("1234.5", "Laptop bag, black", "Shopping")
        r = self.client.get(f"/reports?month={MONTH}")
        self.assertEqual(r.status_code, 200)
        self.assertIn(b"Monthly summary", r.data)
        r = self.client.get(f"/reports/export.csv?month={MONTH}")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.mimetype, "text/csv")
        self.assertIn("attachment", r.headers["Content-Disposition"])
        text = r.data.decode()
        self.assertTrue(text.startswith("Date,Category,Payment Method,Description,Amount"))
        self.assertIn('"Laptop bag, black",1234.50', text)

    def test_inr_formatting(self):
        f = app_module.format_inr
        self.assertEqual(f(1234567.5), "₹12,34,567.50")
        self.assertEqual(f(999), "₹999.00")
        self.assertEqual(f(-1500), "-₹1,500.00")

    # ---------- database explorer ----------
    def test_database_page_loads(self):
        r = self.client.get("/database")
        self.assertEqual(r.status_code, 200)
        for name in (b"expenses", b"v_monthly_summary", b"trg_expenses_insert", b"CREATE TABLE"):
            self.assertIn(name, r.data)
        r = self.client.get("/database/expenses")
        self.assertEqual(r.status_code, 200)
        self.assertIn(b"PRAGMA foreign_key_list", r.data)
        self.assertIn(b"RESTRICT", r.data)
        r = self.client.get("/database/not_a_table", follow_redirects=True)
        self.assertIn(b"No table or view", r.data)

    def test_sql_console_runs_select(self):
        r = self.client.post("/database", data={"sql": "SELECT name FROM payment_methods ORDER BY method_id"})
        self.assertIn(b"Net Banking", r.data)
        self.assertIn(b"5 rows returned", r.data)
        for label, q in app_module.EXAMPLE_QUERIES:
            r = self.client.post("/database", data={"sql": q})
            self.assertNotIn(b"error-box", r.data, label)

    def test_sql_console_rejects_writes(self):
        self.add_expense("100", "Keep me")
        bad = [
            "DELETE FROM expenses",
            "DROP TABLE expenses",
            "  delete from users;",
            "UPDATE expenses SET amount = 1",
            "INSERT INTO payment_methods(name) VALUES ('Hack')",
            "SELECT 1; DROP TABLE users",
            "WITH x AS (SELECT 1) DELETE FROM expenses",
            "PRAGMA foreign_keys = OFF",
            "/* sneaky */ DROP TABLE users",
        ]
        for sql in bad:
            r = self.client.post("/database", data={"sql": sql})
            self.assertIn(b"error-box", r.data, sql)
            self.assertIn(b"not allowed", r.data, sql)
        self.assertEqual(len(self.expenses()), 1)
        with raw_db() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM payment_methods").fetchone()[0], 5)

    def test_sql_console_allows_keywords_in_strings(self):
        r = self.client.post("/database", data={"sql": "SELECT 'delete me' AS note"})
        self.assertNotIn(b"error-box", r.data)
        self.assertIn(b"delete me", r.data)

    # ---------- triggers ----------
    def test_audit_log_triggers(self):
        uid = self.user_id()
        self.add_expense("100", "Tea")
        exp_id = self.expenses()[0]["expense_id"]
        self.client.post(f"/expenses/{exp_id}/edit", data={
            "amount": "150", "date": TODAY, "category_id": self.category_id("Food"),
            "method_id": 1, "description": "Tea + biscuit"})
        self.client.post(f"/expenses/{exp_id}/delete")
        self.client.post("/income", data={"amount": "500", "date": TODAY,
                                          "category_id": self.category_id("Freelance", "income")})
        with raw_db() as c:
            inc_id = c.execute("SELECT income_id FROM incomes WHERE user_id = ?", (uid,)).fetchone()[0]
        self.client.post(f"/income/{inc_id}/delete")
        with raw_db() as c:
            log = [tuple(r) for r in c.execute(
                "SELECT table_name, action, amount FROM audit_log WHERE user_id = ? ORDER BY log_id", (uid,))]
        self.assertEqual(log, [("expenses", "INSERT", 100), ("expenses", "UPDATE", 150),
                               ("expenses", "DELETE", 150), ("incomes", "INSERT", 500),
                               ("incomes", "DELETE", 500)])

    def test_db_constraints(self):
        uid = self.user_id()
        with raw_db() as c:
            with self.assertRaises(sqlite3.IntegrityError):  # CHECK amount > 0
                c.execute("INSERT INTO expenses (user_id, category_id, method_id, amount, expense_date) "
                          "VALUES (?, ?, 1, -5, ?)", (uid, self.category_id("Food"), TODAY))
            with self.assertRaises(sqlite3.IntegrityError):  # CHECK type IN (...)
                c.execute("INSERT INTO categories (user_id, name, type) VALUES (?, 'X', 'other')", (uid,))
            with self.assertRaises(sqlite3.IntegrityError):  # FK to missing user
                c.execute("INSERT INTO incomes (user_id, category_id, amount, income_date) "
                          "VALUES (99999, 1, 10, ?)", (TODAY,))


class SeedTests(unittest.TestCase):
    def test_seed_is_idempotent_and_demo_login_works(self):
        seed.seed(TEST_DB)
        seed.seed(TEST_DB)
        with raw_db() as c:
            users = c.execute("SELECT user_id FROM users WHERE email = 'demo@example.com'").fetchall()
            self.assertEqual(len(users), 1)
            uid = users[0][0]
            n_exp = c.execute("SELECT COUNT(*) FROM expenses WHERE user_id = ?", (uid,)).fetchone()[0]
            n_bud = c.execute("SELECT COUNT(*) FROM budgets WHERE user_id = ?", (uid,)).fetchone()[0]
            months = c.execute("SELECT COUNT(*) FROM v_monthly_summary WHERE user_id = ?", (uid,)).fetchone()[0]
        self.assertGreater(n_exp, 100)
        self.assertGreater(n_bud, 0)
        self.assertGreaterEqual(months, 3)

        client = app.test_client()
        r = client.post("/login", data={"email": "demo@example.com", "password": "demo123"},
                        follow_redirects=True)
        self.assertIn(b"Welcome back, Demo Student", r.data)
        for url in ("/dashboard", "/expenses", "/income", "/categories", "/reports", "/database",
                    "/database/v_expense_details", "/reports/export.csv"):
            self.assertEqual(client.get(url).status_code, 200, url)


if __name__ == "__main__":
    unittest.main()
