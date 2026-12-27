CREATE TABLE photos (
  id INTEGER PRIMARY KEY,
  filename TEXT NOT NULL UNIQUE,        -- random name on disk; the original name is never used for a path
  original_name TEXT NOT NULL DEFAULT '',
  width INTEGER NOT NULL,
  height INTEGER NOT NULL,
  bytes INTEGER NOT NULL,
  added_at TEXT NOT NULL
);
INSERT INTO settings(key,value) VALUES ('company_mode','0'),('company_seconds','10'),('company_shuffle','1');
