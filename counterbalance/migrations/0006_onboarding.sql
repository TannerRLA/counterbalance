-- First-run "Get started" workflow: 0 until the household finishes (or skips) it. A fresh database shows it once.
INSERT OR IGNORE INTO settings(key,value) VALUES ('onboarded','0');
