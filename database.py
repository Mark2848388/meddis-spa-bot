import sqlite3
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

class DB:
    def __init__(self, path):
        import os
        self.path = path
        parent = os.path.dirname(os.path.abspath(path))
        os.makedirs(parent, exist_ok=True)

    def connect(self):
        c = sqlite3.connect(self.path)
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
            """)

    def ensure_user(self, uid, name, username):
        with self.connect() as c:
            c.execute("INSERT OR REPLACE INTO users VALUES(?,?,?)", (uid, name, username))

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

    def available_slots(self, day, duration, open_hour, close_hour, step, timezone):
        tz = ZoneInfo(timezone)
        now = datetime.now(tz)
        start = datetime.fromisoformat(f"{day}T{open_hour:02d}:00").replace(tzinfo=tz)
        end = datetime.fromisoformat(f"{day}T{close_hour:02d}:00").replace(tzinfo=tz)
        slots = []
        cur = start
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
            a0 = s.hour*60+s.minute
            a1 = a0+duration
            conflict = False
            for b in existing:
                bs = datetime.strptime(b["time"], "%H:%M")
                b0 = bs.hour*60+bs.minute
                b1 = b0+b["duration"]
                if a0 < b1 and b0 < a1:
                    conflict = True
                    break
            if not conflict:
                result.append(slot)
        return result

    def create_booking(self, uid, sid, day, time, name, phone, duration,
                       open_hour=10, close_hour=20, timezone="Europe/Berlin"):
        # Revalidate the selected slot inside the write transaction. This prevents
        # stale buttons and simultaneous requests from creating overlapping bookings.
        try:
            tz = ZoneInfo(timezone)
            selected_start = datetime.fromisoformat(f"{day}T{time}").replace(tzinfo=tz)
            selected_end = selected_start + timedelta(minutes=duration)
            now = datetime.now(tz)
            opening = selected_start.replace(hour=open_hour, minute=0, second=0, microsecond=0)
            closing = selected_start.replace(hour=close_hour, minute=0, second=0, microsecond=0)
            if selected_start <= now or selected_start < opening or selected_end > closing:
                return None
        except (ValueError, TypeError):
            return None
        with self.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            rows = c.execute(
                "SELECT time,duration FROM bookings WHERE day=? AND status='active'", (day,)
            ).fetchall()
            start = datetime.strptime(time, "%H:%M")
            a0 = start.hour*60+start.minute
            a1 = a0+duration
            for b in rows:
                bs = datetime.strptime(b["time"], "%H:%M")
                b0 = bs.hour*60+bs.minute
                b1 = b0+b["duration"]
                if a0 < b1 and b0 < a1:
                    return None
            cur = c.execute(
                "INSERT INTO bookings(user_id,service_id,day,time,client_name,phone,duration) VALUES(?,?,?,?,?,?,?)",
                (uid, sid, day, time, name, phone, duration)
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
            cur = c.execute(
                "UPDATE bookings SET status='cancelled' WHERE id=? AND user_id=? AND status='active'",
                (bid, uid)
            )
            return cur.rowcount > 0

    def all_bookings(self):
        with self.connect() as c:
            return c.execute("""
                SELECT b.*,s.title AS service_title FROM bookings b
                JOIN services s ON s.id=b.service_id ORDER BY b.day DESC,b.time DESC
            """).fetchall()
