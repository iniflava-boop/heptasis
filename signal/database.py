"""
utils/database.py  — v2
FIX: variable shadowing 'direction' di update_signal_status
     row unpacking now uses sig_direction alias
"""

import hashlib
import aiosqlite
import orjson
from datetime import date, datetime, timedelta
from utils.logger import log

DB_PATH = "data/agent.db"


async def init_db():
    async with aiosqlite.connect(DB_PATH) as db:
        await db.executescript("""
            CREATE TABLE IF NOT EXISTS signals (
                id           INTEGER PRIMARY KEY AUTOINCREMENT,
                symbol       TEXT NOT NULL,
                direction    TEXT NOT NULL,
                entry_price  REAL NOT NULL,
                tp1          REAL NOT NULL,
                tp2          REAL NOT NULL,
                sl           REAL NOT NULL,
                rr_ratio     REAL NOT NULL,
                confidence   REAL NOT NULL,
                payload_hash TEXT UNIQUE,
                sent_at      TEXT NOT NULL,
                date_only    TEXT NOT NULL,
                status       TEXT DEFAULT 'OPEN'
            );
            CREATE TABLE IF NOT EXISTS state (
                key        TEXT PRIMARY KEY,
                value      TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
        """)
        await db.commit()
    log.info("Database initialized")


async def is_duplicate(symbol: str, direction: str, entry: float) -> bool:
    h = hashlib.md5(f"{symbol}:{direction}:{round(entry, -1)}".encode()).hexdigest()
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute(
            "SELECT id FROM signals WHERE payload_hash=? AND sent_at > datetime('now','-6 hours')",
            (h,)
        )
        return await cur.fetchone() is not None


async def save_signal(symbol, direction, entry, tp1, tp2, sl, rr, confidence):
    h     = hashlib.md5(f"{symbol}:{direction}:{round(entry, -1)}".encode()).hexdigest()
    now   = datetime.utcnow().isoformat()
    today = date.today().isoformat()
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            """INSERT OR IGNORE INTO signals
               (symbol,direction,entry_price,tp1,tp2,sl,rr_ratio,confidence,payload_hash,sent_at,date_only)
               VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
            (symbol, direction, entry, tp1, tp2, sl, rr, confidence, h, now, today)
        )
        await db.commit()


async def count_today() -> int:
    today = date.today().isoformat()
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("SELECT COUNT(*) FROM signals WHERE date_only=?", (today,))
        row = await cur.fetchone()
    return row[0] if row else 0


async def get_signals_for_recap(days_back: int = 1) -> list[dict]:
    since = (datetime.utcnow() - timedelta(days=days_back)).isoformat()
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute(
            """SELECT symbol, direction, entry_price, tp1, tp2, sl,
                      rr_ratio, confidence, sent_at, status
               FROM signals WHERE sent_at >= ? ORDER BY sent_at DESC""",
            (since,)
        )
        rows = await cur.fetchall()
    return [
        {"symbol": r[0], "direction": r[1], "entry": r[2],
         "tp1": r[3], "tp2": r[4], "sl": r[5],
         "rr_ratio": r[6], "confidence": r[7],
         "sent_at": r[8], "status": r[9]}
        for r in rows
    ]


async def update_signal_status(symbol: str, current_price: float):
    """
    FIX: renamed param 'direction' → tidak ada dalam signature
    Ambil direction dari DB row, pakai alias 'sig_direction' untuk hindari shadowing.
    """
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute(
            """SELECT id, tp1, tp2, sl, direction
               FROM signals WHERE symbol=? AND status='OPEN'
               ORDER BY sent_at DESC LIMIT 1""",
            (symbol,)
        )
        row = await cur.fetchone()
        if not row:
            return

        # FIX: gunakan alias agar tidak shadow parameter apapun
        sig_id, sig_tp1, sig_tp2, sig_sl, sig_direction = row

        if sig_direction == "LONG":
            if current_price >= sig_tp2:   new_status = "TP2_HIT"
            elif current_price >= sig_tp1: new_status = "TP1_HIT"
            elif current_price <= sig_sl:  new_status = "SL_HIT"
            else:                           return
        else:  # SHORT
            if current_price <= sig_tp2:   new_status = "TP2_HIT"
            elif current_price <= sig_tp1: new_status = "TP1_HIT"
            elif current_price >= sig_sl:  new_status = "SL_HIT"
            else:                           return

        await db.execute("UPDATE signals SET status=? WHERE id=?", (new_status, sig_id))
        await db.commit()
        log.info(f"Signal {symbol} → {new_status}")


async def get_state(key: str, default=None):
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("SELECT value FROM state WHERE key=?", (key,))
        row = await cur.fetchone()
    return orjson.loads(row[0]) if row else default


async def set_state(key: str, value):
    now = datetime.utcnow().isoformat()
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT OR REPLACE INTO state (key,value,updated_at) VALUES (?,?,?)",
            (key, orjson.dumps(value).decode(), now)
        )
        await db.commit()
