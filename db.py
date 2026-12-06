"""Queue tugas pakai SQLite. Railway: mount volume di /data biar persist."""
import os
import sqlite3
import time

DB_PATH = os.environ.get("DB_PATH", "/data/queue.db")
if not os.path.isdir(os.path.dirname(DB_PATH)):
    DB_PATH = os.path.join(os.path.dirname(__file__), "queue.db")


def conn() -> sqlite3.Connection:
    c = sqlite3.connect(DB_PATH, timeout=30)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA journal_mode=WAL")
    return c


def init() -> None:
    with conn() as c:
        c.execute(
            """CREATE TABLE IF NOT EXISTS tasks (
                id        INTEGER PRIMARY KEY AUTOINCREMENT,
                chat_id   INTEGER NOT NULL,
                user_id   INTEGER,
                prompt    TEXT    NOT NULL,
                status    TEXT    NOT NULL DEFAULT 'pending',
                result    TEXT,
                error     TEXT,
                created   REAL    NOT NULL,
                claimed   REAL,
                done      REAL,
                worker    TEXT
            )"""
        )
        c.execute("CREATE INDEX IF NOT EXISTS idx_status ON tasks(status)")


def add(chat_id: int, user_id: int, prompt: str) -> int:
    with conn() as c:
        cur = c.execute(
            "INSERT INTO tasks (chat_id, user_id, prompt, created) VALUES (?,?,?,?)",
            (chat_id, user_id, prompt, time.time()),
        )
        return cur.lastrowid


def claim(worker: str, limit: int = 1) -> list[dict]:
    """Ambil tugas pending, tandai running. Atomik biar nggak dobel."""
    out = []
    with conn() as c:
        rows = c.execute(
            "SELECT id FROM tasks WHERE status='pending' ORDER BY id LIMIT ?", (limit,)
        ).fetchall()
        for r in rows:
            cur = c.execute(
                "UPDATE tasks SET status='running', claimed=?, worker=? "
                "WHERE id=? AND status='pending'",
                (time.time(), worker, r["id"]),
            )
            if cur.rowcount == 1:
                row = c.execute("SELECT * FROM tasks WHERE id=?", (r["id"],)).fetchone()
                out.append(dict(row))
    return out


def finish(task_id: int, result: str | None = None, error: str | None = None) -> None:
    with conn() as c:
        c.execute(
            "UPDATE tasks SET status=?, result=?, error=?, done=? WHERE id=?",
            ("error" if error else "done", result, error, time.time(), task_id),
        )


def get(task_id: int) -> dict | None:
    with conn() as c:
        row = c.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
        return dict(row) if row else None


def list_tasks(status: str | None = None, chat_id: int | None = None, limit: int = 20) -> list[dict]:
    q = "SELECT * FROM tasks WHERE 1=1"
    p: list = []
    if status:
        q += " AND status=?"
        p.append(status)
    if chat_id:
        q += " AND chat_id=?"
        p.append(chat_id)
    q += " ORDER BY id DESC LIMIT ?"
    p.append(limit)
    with conn() as c:
        return [dict(r) for r in c.execute(q, p).fetchall()]


def stats() -> dict:
    with conn() as c:
        rows = c.execute("SELECT status, COUNT(*) n FROM tasks GROUP BY status").fetchall()
        return {r["status"]: r["n"] for r in rows}


def requeue_stale(minutes: int = 30) -> int:
    """Tugas running yang kelamaan (worker mati) balikin ke pending."""
    cutoff = time.time() - minutes * 60
    with conn() as c:
        cur = c.execute(
            "UPDATE tasks SET status='pending', claimed=NULL, worker=NULL "
            "WHERE status='running' AND claimed < ?",
            (cutoff,),
        )
        return cur.rowcount


if __name__ == "__main__":
    init()
    print("DB:", DB_PATH)
    print("stats:", stats())
