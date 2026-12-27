-- A repeating income line is identified by name AND payday, so one person can have two paychecks a month
-- (e.g. "Sam paycheck" on the 5th and on the 20th). Rebuilt by saving rows, dropping children before parents
-- (so no foreign-key action fires), recreating with the new key, and putting the rows back.
CREATE TABLE _inc_t AS SELECT * FROM income_templates;
CREATE TABLE _inc_i AS SELECT * FROM income_items;
DROP TABLE income_items;
DROP TABLE income_templates;
CREATE TABLE income_templates (
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL,
  amount INTEGER NOT NULL,
  pay_day INTEGER NOT NULL,
  active INTEGER NOT NULL DEFAULT 1,
  UNIQUE(name, pay_day)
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
INSERT INTO income_templates SELECT * FROM _inc_t;
INSERT INTO income_items SELECT * FROM _inc_i;
DROP TABLE _inc_t;
DROP TABLE _inc_i;
