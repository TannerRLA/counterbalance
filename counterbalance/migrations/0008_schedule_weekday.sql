-- "A weekday each month" pay (e.g. the last Friday): monthly schedules may use nth + weekday instead of a day number.
ALTER TABLE pay_schedules ADD COLUMN nth INTEGER;       -- 1..4 = first..fourth, 5 = last
ALTER TABLE pay_schedules ADD COLUMN weekday INTEGER;   -- 0 = Monday .. 6 = Sunday
