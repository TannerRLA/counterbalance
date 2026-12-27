-- Money coming in, entered by the household. Mirrors bills: a monthly row, optionally generated from a repeating template.
CREATE TABLE income_templates (
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL UNIQUE,
  amount INTEGER NOT NULL,
  pay_day INTEGER NOT NULL,
  active INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE income_items (
  id INTEGER PRIMARY KEY,
  month TEXT NOT NULL,
  pay_date TEXT NOT NULL,
  name TEXT NOT NULL,
  amount INTEGER NOT NULL,
  template_id INTEGER REFERENCES income_templates(id) ON DELETE SET NULL,
  note TEXT NOT NULL DEFAULT '',
  UNIQUE(template_id, month)
);
CREATE INDEX income_items_month ON income_items(month, pay_date);
