import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from database import DB


class BookingAvailabilityTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db = DB(str(Path(self.temp_dir.name) / "test.sqlite3"))
        self.db.init()
        self.db.add_service("Классический массаж", 60, 60)
        self.service_id = self.db.services()[0]["id"]
        self.day = (datetime.now(ZoneInfo("Europe/Berlin")).date() + timedelta(days=1)).isoformat()

    def tearDown(self):
        self.temp_dir.cleanup()

    def book(self, time, duration=60):
        return self.db.create_booking(
            100, self.service_id, self.day, time, "Тест", "+491234567",
            duration, 10, 20, "Europe/Berlin"
        )

    def test_available_slot_is_created(self):
        booking_id = self.book("10:00")
        self.assertIsNotNone(booking_id)
        row = self.db.user_bookings(100)[0]
        self.assertEqual(row["status"], "active")

    def test_overlapping_booking_is_rejected(self):
        self.assertIsNotNone(self.book("10:00"))
        self.assertIsNone(self.book("10:30"))

    def test_booking_outside_working_hours_is_rejected(self):
        self.assertIsNone(self.book("19:30"))

    def test_booking_at_closing_time_is_rejected(self):
        self.assertIsNone(self.book("20:00"))

    def test_non_overlapping_booking_is_allowed(self):
        self.assertIsNotNone(self.book("10:00"))
        self.assertIsNotNone(self.book("11:00"))


if __name__ == "__main__":
    unittest.main()
