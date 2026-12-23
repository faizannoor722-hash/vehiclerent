"""The business rules, without any web pages."""
import threading
from datetime import datetime

import pytest

from vehiclerent.rules import rental_days
from conftest import Person, at, book


@pytest.mark.parametrize("pickup, back, days", [
    ("2026-12-01 10:00", "2026-12-01 14:00", 1),
    ("2026-12-01 10:00", "2026-12-02 10:00", 1),
    ("2026-12-01 10:00", "2026-12-02 10:01", 2),
    ("2026-12-01 10:00", "2026-12-04 09:00", 3),
])
def test_each_started_24_hours_is_one_day(pickup, back, days):
    assert rental_days(datetime.fromisoformat(pickup), datetime.fromisoformat(back)) == days


@pytest.mark.parametrize("start, end, allowed", [
    (18, 20, True), (22, 24, True), (18, 21, False), (21, 24, False), (20, 22, False), (19, 25, False),
])
def test_two_bookings_cannot_overlap(staff, start, end, allowed):
    book(staff, start=20, end=22)
    second = book(staff, start=start, end=end, customer_id=2)
    assert isinstance(second, int) == allowed
    if not allowed:
        assert "already booked" in second.words


def test_a_booking_can_be_moved_over_its_own_dates(staff, value):
    b = book(staff, start=20, end=22)
    staff.send(f"/bookings/{b}/edit", customer_id=1, vehicle_id=3, pickup=at(21), back=at(24))
    assert value("SELECT days FROM bookings WHERE id = ?", b) == 3


def test_a_change_is_checked_against_other_bookings(staff, value):
    first, second = book(staff, start=20, end=22), book(staff, start=25, end=27)
    page = staff.send(f"/bookings/{second}/edit", customer_id=1, vehicle_id=3, pickup=at(21), back=at(23))
    assert page.status_code == 422 and "already booked" in page.words
    assert value("SELECT days FROM bookings WHERE id = ?", second) == 2


def test_many_people_confirming_at_once_gives_one_booking(app, db, value):
    """Twenty requests for the same vehicle and dates are confirmed at the same moment."""
    people = [Person(app).sign_in("staff", "Staff@123") for _ in range(20)]
    first = value("SELECT MAX(id) FROM bookings") + 1
    for n in range(20):
        db.execute("INSERT INTO bookings (id, ref, customer_id, vehicle_id, pickup_at, return_at, days, daily_rate, rental_fee,"
                   " deposit, status, created_at) VALUES (?, ?, 1, 3, ?, ?, 2, 6500, 13000, 15000, 'Requested', '2026-01-01 10:00')",
                   (first + n, f"T-{n}", at(40).replace("T", " "), at(42).replace("T", " ")))
    start = threading.Barrier(20)

    def confirm(person, booking_id):
        start.wait()
        person.send(f"/bookings/{booking_id}/confirm")

    threads = [threading.Thread(target=confirm, args=(p, first + n)) for n, p in enumerate(people)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert value("SELECT COUNT(*) FROM bookings WHERE id >= ? AND status = 'Confirmed'", first) == 1


def test_scheduled_maintenance_blocks_only_its_own_dates(staff):
    staff.send("/maintenance/new", vehicle_id=3, type="Service", description="Tyres", provider="Shop", starts_on=at(20)[:10],
               expected_end=at(21)[:10], status="Scheduled")
    assert "has maintenance from" in book(staff, start=19, end=22).words
    assert isinstance(book(staff, start=22, end=24), int)


def test_maintenance_in_progress_blocks_every_date_until_it_is_completed(staff, value):
    today = at(0)[:10]
    work = dict(type="Repair", description="Gearbox", provider="Shop", starts_on=today, expected_end=today)
    staff.send("/maintenance/new", vehicle_id=3, status="In progress", **work)
    work_id = value("SELECT MAX(id) FROM maintenance")
    assert value("SELECT status FROM vehicles WHERE id = 3") == "Under Maintenance"
    assert "under maintenance" in book(staff, start=60, end=62).words
    staff.send(f"/maintenance/{work_id}", status="Completed", cost="12000", completed_on=today, work_done="Repaired", **work)
    assert value("SELECT status FROM vehicles WHERE id = 3") == "Available"
    assert isinstance(book(staff, start=60, end=62), int)


def test_a_late_vehicle_cannot_be_booked(staff, visitor):
    assert "has not come back" in book(staff, vehicle_id=8, start=5, end=6).words
    assert "Sportage" not in visitor.see(f"/?pickup={at(5)}&back={at(6)}&type=SUV")


def test_search_shows_only_vehicles_free_for_the_whole_period(visitor):
    page = visitor.see(f"/?pickup={at(3)}&back={at(5)}")
    assert "Vitz" in page
    for name in ("Alto", "City", "Hiace", "Cultus", "Sportage", "Hilux", "Civic"):
        assert name not in page, name
