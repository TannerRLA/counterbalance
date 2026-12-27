"""Admin tools, run over SSH:  python -m counterbalance.cli reset-pin | status"""
import os
import sys

from . import service as svc
from .db import connect


def main(argv):
    path = os.environ.get("CB_DB", "counterbalance.db")
    con = connect(path)
    cmd = argv[0] if argv else "status"
    if cmd == "reset-pin":
        for k in ("pin_hash", "fail_count", "locked_until"):
            con.execute("DELETE FROM settings WHERE key=?", (k,))
        con.commit()
        print("PIN cleared. The next person to open the app will be asked to choose a new one.")
    elif cmd == "status":
        print("PIN set:", bool(svc.get_setting(con, "pin_hash")))
        print("Obligations:", con.execute("SELECT COUNT(*) FROM obligations").fetchone()[0])
    else:
        print(__doc__)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
