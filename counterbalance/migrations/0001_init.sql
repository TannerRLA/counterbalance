-- Money is stored as integer cents. Dates are ISO text (YYYY-MM-DD). Months are 'YYYY-MM'.
CREATE TABLE accounts (
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL UNIQUE,
  kind TEXT NOT NULL CHECK (kind IN ('card','affirm','care','loan')),
  apr REAL NOT NULL DEFAULT 0,              -- 0.2749 = 27.49%
  credit_limit INTEGER,                     -- NULL for installment loans
  payment INTEGER NOT NULL DEFAULT 0,       -- usual monthly payment
  due_day INTEGER,                          -- day of month the lender expects it
  active INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE balance_snapshots (
  id INTEGER PRIMARY KEY,
  account_id INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
  as_of TEXT NOT NULL,
  balance INTEGER NOT NULL,
  source TEXT NOT NULL DEFAULT 'manual'    -- manual | import | payment
);
CREATE INDEX idx_snap_acct ON balance_snapshots(account_id, as_of, id);
CREATE TABLE bill_templates (
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL UNIQUE,
  amount INTEGER NOT NULL,
  due_day INTEGER NOT NULL CHECK (due_day BETWEEN 1 AND 31),   -- when the biller expects it
  pay_day INTEGER CHECK (pay_day BETWEEN 1 AND 31),            -- which payday it is funded from
  active INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE obligations (
  id INTEGER PRIMARY KEY,
  month TEXT NOT NULL,
  pay_date TEXT NOT NULL,                  -- payday group it is funded from (as in the workbook)
  due_date TEXT NOT NULL,                  -- real due date; alerts use this
  name TEXT NOT NULL,
  kind TEXT NOT NULL CHECK (kind IN ('bill','debt','other')),
  account_id INTEGER REFERENCES accounts(id) ON DELETE SET NULL,
  template_id INTEGER REFERENCES bill_templates(id) ON DELETE SET NULL,
  planned_amount INTEGER NOT NULL,
  paid_amount INTEGER,
  paid_at TEXT,
  note TEXT NOT NULL DEFAULT '',
  UNIQUE (template_id, month)
);
CREATE INDEX idx_obl_month ON obligations(month, pay_date, due_date);
CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
INSERT INTO settings(key,value) VALUES
  ('alert_lead_days','3'),('sound_on','1'),('repeat_minutes','30'),
  ('quiet_start','22:00'),('quiet_end','07:00'),('support_access','1');
CREATE TABLE income (
  id INTEGER PRIMARY KEY,
  pay_date TEXT NOT NULL,
  amount INTEGER NOT NULL,
  note TEXT NOT NULL DEFAULT ''
);
