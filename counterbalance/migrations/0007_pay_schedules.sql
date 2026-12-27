-- Pay schedules: paychecks differ every time (taxes, 401k), so a schedule produces EXPECTED paychecks that the household
-- confirms or corrects shortly before each payday. confirmed=0 means "expected amount, not yet checked".
CREATE TABLE pay_schedules (
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL,
  freq TEXT NOT NULL CHECK (freq IN ('weekly','biweekly','semimonthly','monthly')),
  amount INTEGER NOT NULL,                 -- expected take-home per paycheck, cents
  anchor TEXT NOT NULL,                    -- first pay date (weekly/biweekly set the weekday and rhythm; others the first month)
  day1 INTEGER,                            -- semimonthly: first day; monthly: the day. 31 = last day of the month
  day2 INTEGER,                            -- semimonthly: second day
  weekend TEXT NOT NULL DEFAULT 'before' CHECK (weekend IN ('same','before','after')),   -- payday on Sat/Sun: pay that day, the Friday before, or the Monday after
  active INTEGER NOT NULL DEFAULT 1
);
ALTER TABLE income_items ADD COLUMN confirmed INTEGER NOT NULL DEFAULT 1;      -- existing rows count as confirmed
ALTER TABLE income_items ADD COLUMN schedule_id INTEGER REFERENCES pay_schedules(id) ON DELETE SET NULL;
ALTER TABLE income_items ADD COLUMN sched_date TEXT;                          -- the schedule's original date, so a moved paycheck is never regenerated
CREATE UNIQUE INDEX income_items_sched ON income_items(schedule_id, sched_date) WHERE schedule_id IS NOT NULL;
CREATE TABLE pay_skips (                                                      -- a paycheck the household removed (skipped pay): do not bring it back
  schedule_id INTEGER NOT NULL REFERENCES pay_schedules(id) ON DELETE CASCADE,
  sched_date TEXT NOT NULL,
  PRIMARY KEY (schedule_id, sched_date)
);
