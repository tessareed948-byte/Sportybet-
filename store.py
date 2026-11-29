"""SQLite log of every ticket: decision, stake, odds, result, P&L."""
import sqlite3

SCHEMA = """
CREATE TABLE IF NOT EXISTS tickets (
    id TEXT PRIMARY KEY,
    created TEXT, mode TEXT, status TEXT,
    offered_odds REAL, stake REAL, win_chance REAL, first_kickoff TEXT,
    result TEXT, pnl REAL DEFAULT 0, settled_at TEXT, settled_day TEXT,
    note TEXT, raw TEXT
);
"""


class Store:
    def __init__(self, path="betbot.db"):
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)

    def seen(self, tid):
        return self.db.execute("SELECT 1 FROM tickets WHERE id=?", (tid,)).fetchone() is not None

    def record(self, t, status, mode, now, odds=None, stake=0.0, note=""):
        first = min(l.kickoff for l in t.legs).isoformat()
        self.db.execute(
            "INSERT OR REPLACE INTO tickets (id, created, mode, status, offered_odds, stake, win_chance,"
            " first_kickoff, note, raw) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (t.ticket_id, now.isoformat(), mode, status, odds, stake, t.win_chance, first, note, t.raw))
        self.db.commit()

    def open_count(self, mode):
        return self.db.execute(
            "SELECT COUNT(*) FROM tickets WHERE mode=? AND status IN ('paper','placed') AND result IS NULL",
            (mode,)).fetchone()[0]

    def total_pnl(self, mode):
        return self.db.execute("SELECT COALESCE(SUM(pnl),0) FROM tickets WHERE mode=?", (mode,)).fetchone()[0]

    def pnl_today(self, mode, today):
        return self.db.execute("SELECT COALESCE(SUM(pnl),0) FROM tickets WHERE mode=? AND settled_day=?",
                               (mode, today)).fetchone()[0]

    def consecutive_losses(self, mode):
        rows = self.db.execute(
            "SELECT result FROM tickets WHERE mode=? AND result IN ('won','lost') ORDER BY settled_at DESC",
            (mode,)).fetchall()
        n = 0
        for r in rows:
            if r["result"] != "lost":
                break
            n += 1
        return n

    def settle(self, tid, result, now):
        row = self.db.execute("SELECT stake, offered_odds, status FROM tickets WHERE id=?", (tid,)).fetchone()
        if not row or row["status"] not in ("paper", "placed"):
            raise ValueError("no open bet with that id")
        pnl = {"won": row["stake"] * (row["offered_odds"] - 1), "lost": -row["stake"], "void": 0.0}[result]
        self.db.execute("UPDATE tickets SET result=?, pnl=?, settled_at=?, settled_day=? WHERE id=?",
                        (result, pnl, now.isoformat(), now.date().isoformat(), tid))
        self.db.commit()
        return pnl

    def stats(self):
        return self.db.execute(
            "SELECT mode, status, COUNT(*) n, COALESCE(SUM(stake),0) staked, COALESCE(SUM(pnl),0) pnl,"
            " SUM(result='won') won, SUM(result='lost') lost FROM tickets GROUP BY mode, status").fetchall()
