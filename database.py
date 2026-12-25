import sqlite3
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import secrets
import string


class DB:
    def __init__(self, path):
        import os
        self.path = path
        parent = os.path.dirname(os.path.abspath(path))
        os.makedirs(parent, exist_ok=True)

    def connect(self):
        c = sqlite3.connect(self.path, timeout=20)
        c.row_factory = sqlite3.Row
        return c

    def init(self):
        with self.connect() as c:
            c.executescript("""
            CREATE TABLE IF NOT EXISTS users (
                telegram_id INTEGER PRIMARY KEY, full_name TEXT, username TEXT
            );
            CREATE TABLE IF NOT EXISTS services (
                id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL,
                price REAL NOT NULL, duration INTEGER NOT NULL, active INTEGER DEFAULT 1
            );
            CREATE TABLE IF NOT EXISTS bookings (
                id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL,
                service_id INTEGER NOT NULL, day TEXT NOT NULL, time TEXT NOT NULL,
                client_name TEXT NOT NULL, phone TEXT NOT NULL, duration INTEGER NOT NULL,
                status TEXT DEFAULT 'active', created_at TEXT DEFAULT CURRENT_TIMESTAMP
            );
            CREATE INDEX IF NOT EXISTS idx_booking_day ON bookings(day, status);
            CREATE TABLE IF NOT EXISTS days_off (
                day TEXT PRIMARY KEY, note TEXT DEFAULT ''
            );
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY, value TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS reminder_log (
                booking_id INTEGER NOT NULL, reminder_type TEXT NOT NULL,
                sent_at TEXT DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (booking_id, reminder_type)
            );
            CREATE TABLE IF NOT EXISTS certificates (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                code TEXT UNIQUE NOT NULL, amount REAL NOT NULL,
                recipient TEXT NOT NULL, created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                redeemed INTEGER DEFAULT 0, redeemed_at TEXT
            );
            """)
            columns = {row["name"] for row in c.execute("PRAGMA table_info(bookings)")}
            if "paid" not in columns:
                c.execute("ALTER TABLE bookings ADD COLUMN paid INTEGER NOT NULL DEFAULT 0")
            if "price" not in columns:
                c.execute("ALTER TABLE bookings ADD COLUMN price REAL")

    def ensure_user(self, uid, name, username):
        with self.connect() as c:
            c.execute("INSERT INTO users VALUES(?,?,?) ON CONFLICT(telegram_id) DO UPDATE SET full_name=excluded.full_name, username=excluded.username",
                      (uid, name, username))

    def services(self, active_only=True):
        with self.connect() as c:
            q = "SELECT * FROM services" + (" WHERE active=1" if active_only else "") + " ORDER BY id"
            return c.execute(q).fetchall()

    def service(self, sid):
        with self.connect() as c:
            return c.execute("SELECT * FROM services WHERE id=?", (sid,)).fetchone()

    def add_service(self, title, price, duration):
        with self.connect() as c:
            c.execute("INSERT INTO services(title,price,duration) VALUES(?,?,?)", (title, price, duration))

    def toggle_service(self, sid):
        with self.connect() as c:
            c.execute("UPDATE services SET active=1-active WHERE id=?", (sid,))

    def is_day_off(self, day):
        with self.connect() as c:
            return c.execute("SELECT 1 FROM days_off WHERE day=?", (day,)).fetchone() is not None

    def toggle_day_off(self, day, note="Выходной"):
        with self.connect() as c:
            if c.execute("SELECT 1 FROM days_off WHERE day=?", (day,)).fetchone():
                c.execute("DELETE FROM days_off WHERE day=?", (day,))
                return False
            c.execute("INSERT INTO days_off(day,note) VALUES(?,?)", (day, note))
            return True

    def set_setting(self, key, value):
        with self.connect() as c:
            c.execute("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                      (key, str(value)))

    def get_setting(self, key, default):
        with self.connect() as c:
            row = c.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
            return row["value"] if row else str(default)

    def schedule(self, defaults):
        return {
            "open": int(self.get_setting("open_hour", defaults[0])),
            "close": int(self.get_setting("close_hour", defaults[1])),
            "step": int(self.get_setting("slot_minutes", defaults[2])),
        }

    def available_slots(self, day, duration, open_hour, close_hour, step, timezone):
        if self.is_day_off(day):
            return []
        tz = ZoneInfo(timezone)
        now = datetime.now(tz)
        start = datetime.fromisoformat(f"{day}T{open_hour:02d}:00").replace(tzinfo=tz)
        end = datetime.fromisoformat(f"{day}T{close_hour:02d}:00").replace(tzinfo=tz)
        slots, cur = [], start
        while cur + timedelta(minutes=duration) <= end:
            if cur > now:
                slots.append(cur.strftime("%H:%M"))
            cur += timedelta(minutes=step)
        with self.connect() as c:
            existing = c.execute(
                "SELECT time,duration FROM bookings WHERE day=? AND status='active'", (day,)
            ).fetchall()
        result = []
        for slot in slots:
            s = datetime.strptime(slot, "%H:%M")
            a0, a1 = s.hour * 60 + s.minute, s.hour * 60 + s.minute + duration
            if not any(a0 < (datetime.strptime(b["time"], "%H:%M").hour * 60 +
                             datetime.strptime(b["time"], "%H:%M").minute + b["duration"]) and
                       (datetime.strptime(b["time"], "%H:%M").hour * 60 +
                        datetime.strptime(b["time"], "%H:%M").minute) < a1 for b in existing):
                result.append(slot)
        return result

    def create_booking(self, uid, sid, day, time, name, phone, duration,
                       open_hour=10, close_hour=20, timezone="Europe/Berlin"):
        try:
            tz = ZoneInfo(timezone)
            selected_start = datetime.fromisoformat(f"{day}T{time}").replace(tzinfo=tz)
            selected_end = selected_start + timedelta(minutes=duration)
            now = datetime.now(tz)
            opening = selected_start.replace(hour=open_hour, minute=0, second=0, microsecond=0)
            closing = selected_start.replace(hour=close_hour, minute=0, second=0, microsecond=0)
            if selected_start <= now or selected_start < opening or selected_end > closing or self.is_day_off(day):
                return None
        except (ValueError, TypeError):
            return None
        with self.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            if c.execute("SELECT 1 FROM days_off WHERE day=?", (day,)).fetchone():
                return None
            service_row = c.execute("SELECT price,active FROM services WHERE id=?", (sid,)).fetchone()
            if not service_row or not service_row["active"]:
                return None
            rows = c.execute("SELECT time,duration FROM bookings WHERE day=? AND status='active'", (day,)).fetchall()
            start = datetime.strptime(time, "%H:%M")
            a0, a1 = start.hour * 60 + start.minute, start.hour * 60 + start.minute + duration
            for b in rows:
                bs = datetime.strptime(b["time"], "%H:%M")
                b0, b1 = bs.hour * 60 + bs.minute, bs.hour * 60 + bs.minute + b["duration"]
                if a0 < b1 and b0 < a1:
                    return None
            cur = c.execute(
                "INSERT INTO bookings(user_id,service_id,day,time,client_name,phone,duration,price) VALUES(?,?,?,?,?,?,?,?)",
                (uid, sid, day, time, name, phone, duration, service_row["price"])
            )
            return cur.lastrowid

    def user_bookings(self, uid):
        with self.connect() as c:
            return c.execute("""
                SELECT b.*,s.title AS service_title FROM bookings b
                JOIN services s ON s.id=b.service_id
                WHERE b.user_id=? ORDER BY b.day,b.time
            """, (uid,)).fetchall()

    def cancel_booking(self, bid, uid):
        with self.connect() as c:
            cur = c.execute("UPDATE bookings SET status='cancelled' WHERE id=? AND user_id=? AND status='active'",
                            (bid, uid))
            return cur.rowcount > 0

    def all_bookings(self):
        with self.connect() as c:
            return c.execute("""
                SELECT b.*,s.title AS service_title FROM bookings b
                JOIN services s ON s.id=b.service_id ORDER BY b.day DESC,b.time DESC
            """).fetchall()

    def upcoming_for_reminders(self, now, horizon_minutes=1445):
        end = now + timedelta(minutes=horizon_minutes)
        with self.connect() as c:
            rows = c.execute("""
                SELECT b.*, s.title AS service_title FROM bookings b
                JOIN services s ON s.id=b.service_id
                WHERE b.status='active'
            """).fetchall()
            result = []
            for row in rows:
                try:
                    start = datetime.fromisoformat(f"{row['day']}T{row['time']}").replace(tzinfo=now.tzinfo)
                except ValueError:
                    continue
                delta = (start - now).total_seconds() / 60
                if 0 < delta <= horizon_minutes:
                    result.append((row, int(delta)))
            return result

    def reminder_was_sent(self, booking_id, reminder_type):
        with self.connect() as c:
            return c.execute("SELECT 1 FROM reminder_log WHERE booking_id=? AND reminder_type=?",
                             (booking_id, reminder_type)).fetchone() is not None

    def mark_reminder_sent(self, booking_id, reminder_type):
        with self.connect() as c:
            cur = c.execute("INSERT OR IGNORE INTO reminder_log(booking_id,reminder_type) VALUES(?,?)",
                            (booking_id, reminder_type))
            return cur.rowcount > 0

    def stats(self):
        with self.connect() as c:
            clients = c.execute("SELECT COUNT(DISTINCT user_id) n FROM bookings").fetchone()["n"]
            visits = c.execute("SELECT COUNT(*) n FROM bookings WHERE status='completed'").fetchone()["n"]
            active = c.execute("SELECT COUNT(*) n FROM bookings WHERE status='active'").fetchone()["n"]
            revenue = c.execute("SELECT COALESCE(SUM(COALESCE(b.price,s.price)),0) total FROM bookings b JOIN services s ON s.id=b.service_id WHERE b.status='completed' AND b.paid=1").fetchone()["total"]
            return {"clients": clients, "visits": visits, "active": active, "revenue": revenue}

    def mark_completed(self, booking_id):
        with self.connect() as c:
            cur = c.execute("UPDATE bookings SET status='completed' WHERE id=? AND status='active'", (booking_id,))
            return cur.rowcount > 0

    def mark_paid(self, booking_id):
        with self.connect() as c:
            cur = c.execute("UPDATE bookings SET paid=1 WHERE id=? AND status='completed'", (booking_id,))
            return cur.rowcount > 0

    def create_certificate(self, amount, recipient):
        alphabet = string.ascii_uppercase + string.digits
        with self.connect() as c:
            for _ in range(10):
                code = "MED-" + "".join(secrets.choice(alphabet) for _ in range(8))
                try:
                    cur = c.execute("INSERT INTO certificates(code,amount,recipient) VALUES(?,?,?)",
                                    (code, amount, recipient))
                    return {"id": cur.lastrowid, "code": code, "amount": amount, "recipient": recipient}
                except sqlite3.IntegrityError:
                    continue
        raise RuntimeError("Не удалось создать уникальный код сертификата")

    def certificates(self, limit=20):
        with self.connect() as c:
            return c.execute("SELECT * FROM certificates ORDER BY id DESC LIMIT ?", (limit,)).fetchall()

    def redeem_certificate(self, code):
        with self.connect() as c:
            cur = c.execute("UPDATE certificates SET redeemed=1,redeemed_at=CURRENT_TIMESTAMP WHERE code=? AND redeemed=0",
                            (code.upper(),))
            return cur.rowcount > 0
