-- =====================================================================
--  queries.sql — 15 sample DBMS queries for the viva
--  Run them in the app's Database Explorer (/database), in the
--  sqlite3 CLI (sqlite3 expense_tracker.db < queries.sql) or in
--  DB Browser for SQLite → "Execute SQL".
--  Queries 1–13 are read-only. 14–15 show DML/transactions — run them
--  in the CLI or DB Browser (the web console is read-only by design).
-- =====================================================================


-- ---------------------------------------------------------------------
-- Q1. Simple SELECT with WHERE + ORDER BY
--     All expenses of the demo user, most recent first.
-- ---------------------------------------------------------------------
SELECT expense_id, expense_date, amount, description
FROM expenses
WHERE user_id = (SELECT user_id FROM users WHERE email = 'demo@example.com')
ORDER BY expense_date DESC
LIMIT 10;


-- ---------------------------------------------------------------------
-- Q2. INNER JOIN across 4 tables
--     Show each expense with the user, category and payment method names
--     instead of raw foreign-key numbers.
-- ---------------------------------------------------------------------
SELECT e.expense_id, u.name AS user_name, e.expense_date,
       c.name AS category, pm.name AS payment_method, e.amount
FROM expenses e
INNER JOIN users           u  ON u.user_id     = e.user_id
INNER JOIN categories      c  ON c.category_id = e.category_id
INNER JOIN payment_methods pm ON pm.method_id  = e.method_id
ORDER BY e.expense_date DESC
LIMIT 10;


-- ---------------------------------------------------------------------
-- Q3. Aggregate functions: COUNT, SUM, AVG, MIN, MAX
--     Overall spending statistics per user.
-- ---------------------------------------------------------------------
SELECT u.name,
       COUNT(e.expense_id)     AS num_expenses,
       ROUND(SUM(e.amount), 2) AS total_spent,
       ROUND(AVG(e.amount), 2) AS avg_expense,
       MIN(e.amount)           AS smallest,
       MAX(e.amount)           AS largest
FROM users u
JOIN expenses e ON e.user_id = u.user_id
GROUP BY u.user_id, u.name;


-- ---------------------------------------------------------------------
-- Q4. GROUP BY + HAVING
--     Categories on which more than ₹2,000 has been spent in total.
--     (WHERE filters rows BEFORE grouping, HAVING filters groups AFTER.)
-- ---------------------------------------------------------------------
SELECT c.name AS category, COUNT(*) AS transactions, SUM(e.amount) AS total
FROM expenses e
JOIN categories c ON c.category_id = e.category_id
GROUP BY c.category_id, c.name
HAVING SUM(e.amount) > 2000
ORDER BY total DESC;


-- ---------------------------------------------------------------------
-- Q5. Scalar subquery
--     Expenses larger than the average expense.
-- ---------------------------------------------------------------------
SELECT expense_id, expense_date, amount, description
FROM expenses
WHERE amount > (SELECT AVG(amount) FROM expenses)
ORDER BY amount DESC;


-- ---------------------------------------------------------------------
-- Q6. Correlated subquery
--     For each category, the single most expensive purchase in it.
--     The inner query is re-evaluated for every outer row (e1).
-- ---------------------------------------------------------------------
SELECT c.name AS category, e1.expense_date, e1.description, e1.amount
FROM expenses e1
JOIN categories c ON c.category_id = e1.category_id
WHERE e1.amount = (SELECT MAX(e2.amount)
                   FROM expenses e2
                   WHERE e2.category_id = e1.category_id)
ORDER BY e1.amount DESC;


-- ---------------------------------------------------------------------
-- Q7. LEFT JOIN + IS NULL (anti-join)
--     Categories that have never been used for any expense.
-- ---------------------------------------------------------------------
SELECT c.category_id, c.name
FROM categories c
LEFT JOIN expenses e ON e.category_id = c.category_id
WHERE c.type = 'expense' AND e.expense_id IS NULL;


-- ---------------------------------------------------------------------
-- Q8. NOT EXISTS / IN subquery
--     Users who have not recorded any income yet.
-- ---------------------------------------------------------------------
SELECT user_id, name, email
FROM users u
WHERE NOT EXISTS (SELECT 1 FROM incomes i WHERE i.user_id = u.user_id);


-- ---------------------------------------------------------------------
-- Q9. Using a VIEW (v_monthly_summary uses UNION ALL + GROUP BY)
--     Income, expense and savings per month.
-- ---------------------------------------------------------------------
SELECT u.name, s.month, s.total_income, s.total_expense, s.savings
FROM v_monthly_summary s
JOIN users u ON u.user_id = s.user_id
ORDER BY s.month;


-- ---------------------------------------------------------------------
-- Q10. CASE expression on a view
--      Classify every budget as OK / WARNING / EXCEEDED this month.
-- ---------------------------------------------------------------------
SELECT category, monthly_limit, spent, percent_used,
       CASE
           WHEN percent_used >= 100 THEN 'EXCEEDED'
           WHEN percent_used >= 75  THEN 'WARNING'
           ELSE 'OK'
       END AS status
FROM v_budget_status
ORDER BY percent_used DESC;


-- ---------------------------------------------------------------------
-- Q11. Date functions + GROUP BY
--      Spending by day of the week (0 = Sunday … 6 = Saturday).
-- ---------------------------------------------------------------------
SELECT strftime('%w', expense_date) AS weekday_no,
       CASE strftime('%w', expense_date)
            WHEN '0' THEN 'Sunday' WHEN '1' THEN 'Monday' WHEN '2' THEN 'Tuesday'
            WHEN '3' THEN 'Wednesday' WHEN '4' THEN 'Thursday'
            WHEN '5' THEN 'Friday' ELSE 'Saturday' END AS weekday,
       COUNT(*) AS transactions,
       ROUND(SUM(amount), 2) AS total
FROM expenses
GROUP BY weekday_no
ORDER BY weekday_no;


-- ---------------------------------------------------------------------
-- Q12. Common Table Expression (WITH) + window function
--      Running total of spending through the current month.
-- ---------------------------------------------------------------------
WITH daily AS (
    SELECT expense_date, SUM(amount) AS day_total
    FROM expenses
    WHERE substr(expense_date, 1, 7) = strftime('%Y-%m', 'now', 'localtime')
    GROUP BY expense_date
)
SELECT expense_date, day_total,
       SUM(day_total) OVER (ORDER BY expense_date) AS running_total
FROM daily
ORDER BY expense_date;


-- ---------------------------------------------------------------------
-- Q13. Audit log written by TRIGGERS
--      Every INSERT/UPDATE/DELETE on expenses and incomes is recorded
--      automatically — no application code is involved.
-- ---------------------------------------------------------------------
SELECT table_name, action, COUNT(*) AS events, ROUND(SUM(amount), 2) AS amount_total
FROM audit_log
GROUP BY table_name, action
ORDER BY table_name, action;


-- ---------------------------------------------------------------------
-- Q14. DML inside a TRANSACTION + trigger in action  (CLI / DB Browser)
--      Insert, update and delete an expense, watch audit_log grow,
--      then ROLLBACK so nothing is actually saved (atomicity).
-- ---------------------------------------------------------------------
BEGIN TRANSACTION;
INSERT INTO expenses (user_id, category_id, method_id, amount, description, expense_date)
VALUES ((SELECT user_id FROM users WHERE email = 'demo@example.com'),
        (SELECT category_id FROM categories
          WHERE name = 'Food' AND type = 'expense'
            AND user_id = (SELECT user_id FROM users WHERE email = 'demo@example.com')),
        (SELECT method_id FROM payment_methods WHERE name = 'UPI'),
        99, 'Viva demo samosa', date('now'));
UPDATE expenses SET amount = 120 WHERE expense_id = last_insert_rowid();
SELECT * FROM audit_log ORDER BY log_id DESC LIMIT 3;   -- shows INSERT + UPDATE rows
ROLLBACK;                                               -- undo everything


-- ---------------------------------------------------------------------
-- Q15. Constraints in action  (CLI / DB Browser) — each statement FAILS
--      Run them one at a time with PRAGMA foreign_keys = ON.
-- ---------------------------------------------------------------------
PRAGMA foreign_keys = ON;
-- CHECK (amount > 0)  →  "CHECK constraint failed"
-- INSERT INTO expenses (user_id, category_id, method_id, amount, expense_date) VALUES (1, 1, 1, -50, '2026-01-01');
-- UNIQUE (email)      →  "UNIQUE constraint failed: users.email"
-- INSERT INTO users (name, email, password_hash) VALUES ('Copy', 'demo@example.com', 'x');
-- FOREIGN KEY ... ON DELETE RESTRICT  →  "FOREIGN KEY constraint failed"
-- DELETE FROM categories WHERE category_id = (SELECT category_id FROM expenses LIMIT 1);
