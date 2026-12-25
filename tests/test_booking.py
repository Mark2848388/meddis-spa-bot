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
        self.assertEqual(self.db.user_bookings(100)[0]["status"], "active")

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


class MEDDISFeatureTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db = DB(str(Path(self.temp_dir.name) / "test.sqlite3"))
        self.db.init()
        self.db.add_service("Массаж", 75, 60)
        self.service_id = self.db.services()[0]["id"]
        self.day = (datetime.now(ZoneInfo("Europe/Berlin")).date() + timedelta(days=2)).isoformat()

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_day_off_hides_slots_and_blocks_booking(self):
        self.assertTrue(self.db.toggle_day_off(self.day))
        self.assertEqual(self.db.available_slots(self.day, 60, 10, 20, 30, "Europe/Berlin"), [])
        self.assertIsNone(self.db.create_booking(1, self.service_id, self.day, "10:00",
                                                  "Test", "123456", 60, 10, 20, "Europe/Berlin"))
        self.assertFalse(self.db.toggle_day_off(self.day))

    def test_schedule_settings_are_persisted(self):
        self.db.set_setting("open_hour", 9)
        self.db.set_setting("close_hour", 18)
        self.db.set_setting("slot_minutes", 15)
        self.assertEqual(self.db.schedule((10, 20, 30)), {"open": 9, "close": 18, "step": 15})

    def test_certificate_is_unique_and_one_time_redeemable(self):
        cert = self.db.create_certificate(100, "Анна")
        self.assertTrue(cert["code"].startswith("MED-"))
        self.assertTrue(self.db.redeem_certificate(cert["code"]))
        self.assertFalse(self.db.redeem_certificate(cert["code"]))

    def test_revenue_counts_only_completed_and_paid_visits(self):
        booking_id = self.db.create_booking(10, self.service_id, self.day, "10:00",
                                             "Клиент", "123456", 60, 10, 20, "Europe/Berlin")
        self.assertIsNotNone(booking_id)
        self.db.mark_completed(booking_id)
        before_payment = self.db.stats()
        self.assertEqual(before_payment["visits"], 1)
        self.assertEqual(before_payment["revenue"], 0)
        with self.db.connect() as c:
            c.execute("UPDATE services SET price=120 WHERE id=?", (self.service_id,))
        self.db.mark_paid(booking_id)
        after_payment = self.db.stats()
        self.assertEqual(after_payment["clients"], 1)
        # Revenue uses the price snapshot captured when the booking was made.
        self.assertEqual(after_payment["revenue"], 75)

    def test_reminder_log_prevents_duplicate_delivery(self):
        self.assertTrue(self.db.mark_reminder_sent(123, "24h"))
        self.assertTrue(self.db.reminder_was_sent(123, "24h"))
        self.assertFalse(self.db.mark_reminder_sent(123, "24h"))


if __name__ == "__main__":
    unittest.main()
