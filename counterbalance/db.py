"""SQLite access and numbered migrations (applied on every connect, each in a transaction)."""
import re
import sqlite3
from pathlib import Path

MIGRATIONS = Path(__file__).parent / "migrations"


def connect(path):
    con = sqlite3.connect(path, timeout=10)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    if path != ":memory:":
        con.execute("PRAGMA journal_mode=WAL")
        con.execute("PRAGMA synchronous=NORMAL")
    migrate(con)
    return con


def migrate(con):
    con.execute("CREATE TABLE IF NOT EXISTS schema_migrations (version TEXT PRIMARY KEY)")
    done = {r[0] for r in con.execute("SELECT version FROM schema_migrations")}
    for f in sorted(MIGRATIONS.glob("*.sql")):
        v = re.match(r"(\d+)", f.name).group(1)
        if v in done:
            continue
        con.executescript("BEGIN;\n" + f.read_text() + f"\nINSERT INTO schema_migrations(version) VALUES ('{v}');\nCOMMIT;")
