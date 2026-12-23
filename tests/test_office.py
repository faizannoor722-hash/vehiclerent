"""The work of the rental office, from the first record to the final report."""
import re

import pytest

from conftest import PERSON, VEHICLE, at, book


# Vehicles: create, read, update, delete

def test_vehicle_crud(owner, value):
    page = owner.send("/vehicles/new", **VEHICLE)
    car = value("SELECT id FROM vehicles WHERE reg_no = 'LEA-9001'")
    assert page.location == f"/vehicles/{car}"
    assert "Rs 7,000" in owner.see(f"/vehicles/{car}")
    owner.send(f"/vehicles/{car}/edit", **{**VEHICLE, "daily_rate": "7500", "out_of_service": "1"})
    assert value("SELECT daily_rate || status FROM vehicles WHERE id = ?", car) == "7500Unavailable"
    owner.send(f"/vehicles/{car}/delete")
    owner.see(f"/vehicles/{car}", 404)


@pytest.mark.parametrize("field, bad, message", [
    ("reg_no", "", "Enter a registration number"), ("reg_no", "12-AB", "like LEA-1234"), ("reg_no", "LEA1042", "already has"),
    ("daily_rate", "-5", "must be 0 or more"), ("daily_rate", "abc", "whole number"), ("year", "1800", "must be 1,990 or more"),
    ("type", "Boat", "Choose a type"), ("seats", "0", "must be 1 or more"), ("make", "", "Enter the make"),
])
def test_vehicle_validation(owner, value, field, bad, message):
    before = value("SELECT COUNT(*) FROM vehicles")
    page = owner.send("/vehicles/new", **{**VEHICLE, field: bad})
    assert page.status_code == 422 and message in page.words
    assert value("SELECT COUNT(*) FROM vehicles") == before


def test_a_vehicle_with_records_is_never_deleted(owner, value):
    assert owner.send("/vehicles/1/delete").status_code == 409
    assert value("SELECT COUNT(*) FROM vehicles WHERE id = 1") == 1


def test_search_and_filter_vehicles(staff):
    page = staff.see("/vehicles?q=honda&type=Sedan")
    assert "Civic" in page and "BR-V" not in page and "Corolla" not in page
    assert "Hilux" in staff.see("/vehicles?status=Unavailable")
    assert "No vehicle matches" in staff.see("/vehicles?q=%25")


# Customers

def test_customer_is_added_found_and_changed(staff, value):
    staff.send("/customers/new", **PERSON)
    person = value("SELECT id FROM customers WHERE phone = '03211234567' AND cnic = '35202-1234567-1'")
    assert "Test Person" in staff.see("/customers?q=0321-1234567")
    assert "Test Person" in staff.see(f"/customers?q=C-{person:04d}")
    staff.send(f"/customers/{person}/edit", **{**PERSON, "name": "New Name"})
    assert "New Name" in staff.see(f"/customers/{person}")


@pytest.mark.parametrize("field, bad, message", [
    ("phone", "12345", "like 03001234567"), ("phone", "03000000001", "already has this number"),
    ("cnic", "123", "like 35202-1234567-1"), ("cnic", "35202-0000001-1", "already has this number"),
    ("email", "wrong", "like name@example.com"), ("name", "", "Enter the full name"), ("licence_no", "", "Enter the driving licence"),
])
def test_customer_validation(staff, field, bad, message):
    page = staff.send("/customers/new", **{**PERSON, field: bad})
    assert page.status_code == 422 and message in page.words


# One rental from booking to refund

def test_whole_rental(staff, owner, value):
    page = staff.send("/bookings/new", customer_id=2, vehicle_id=3, pickup=at(1), back=at(3))
    b = int(re.search(r"\d+", page.location)[0])
    status = lambda: value("SELECT status FROM vehicles WHERE id = 3")
    assert status() == "Reserved"

    # The vehicle cannot go out without an agreement.
    staff.send(f"/bookings/{b}/handover", at=at(0, 0), odometer=999999, fuel="Full", notes="Clean")
    assert value("SELECT status FROM bookings WHERE id = ?", b) == "Confirmed"
    staff.send(f"/bookings/{b}/agreement")
    agreement = value("SELECT id FROM agreements WHERE booking_id = ?", b)
    assert "13,000" in staff.see(f"/agreements/{agreement}")

    staff.send(f"/bookings/{b}/pay", kind="Deposit", amount=15000, method="Cash")
    staff.send(f"/bookings/{b}/pay", kind="Rental", amount=5000, method="Card", reference="AB12")
    assert "Rs 8,000" in staff.see(f"/bookings/{b}")

    last = value("SELECT odometer FROM vehicles WHERE id = 3")
    low = staff.send(f"/bookings/{b}/handover", at=at(0, 0), odometer=last - 1, fuel="Full", notes="Clean")
    assert low.status_code == 422 and "or more" in low.words
    staff.send(f"/bookings/{b}/handover", at=at(0, 0), odometer=last, fuel="Full", notes="Clean")
    assert status() == "Rented"

    page = staff.send(f"/bookings/{b}/return", at=at(0, 0), odometer=last + 90, fuel="1/2", notes="Scratch", damage=4000)
    assert "must be after the handover" in page.words and "Write the reason" in page.words
    page = staff.send(f"/bookings/{b}/return", at=at(0, 0)[:-1] + "1", odometer=last + 90, fuel="1/2", notes="Scratch on door",
                      damage=4000, damage_reason="Scratch on the left door", repair="1")
    assert page.status_code == 302
    assert status() == "Under Maintenance"
    assert value("SELECT odometer FROM vehicles WHERE id = 3") == last + 90
    assert "Rs 12,000" in staff.see(f"/bookings/{b}")  # 13,000 + 4,000 - 5,000

    assert "most you can record" in staff.send(f"/bookings/{b}/pay", kind="Rental", amount=12001, method="Cash").words
    staff.send(f"/bookings/{b}/pay", kind="Rental", amount=12000, method="Cash")
    staff.send(f"/bookings/{b}/pay", kind="Deposit refund", amount=15000, method="Cash")
    receipt = value("SELECT MAX(id) FROM payments")
    assert "Amount given back" in staff.see(f"/receipts/{receipt}")
    assert "Nothing is due" in staff.send(f"/bookings/{b}/pay", kind="Deposit refund", amount=1, method="Cash").words


def test_a_return_is_saved_once(staff, value):
    b = value("SELECT id FROM bookings WHERE vehicle_id = 8 AND status = 'Active'")
    fields = dict(at=at(0, 0), odometer=900000, fuel="Full", notes="Good", late=18000, late_reason="One day late")
    assert re.search(r"Returned \d days? late", staff.see(f"/bookings/{b}/return"))
    staff.send(f"/bookings/{b}/return", **fields)
    staff.send(f"/bookings/{b}/return", **fields)
    assert value("SELECT COUNT(*) FROM charges WHERE booking_id = ?", b) == 1


def test_cancel_needs_a_reason_and_frees_the_vehicle(staff, value):
    b = book(staff)
    assert staff.send(f"/bookings/{b}/cancel", reason="").status_code == 422
    staff.send(f"/bookings/{b}/pay", kind="Rental", amount=13000, method="Cash")
    staff.send(f"/bookings/{b}/cancel", reason="Customer is unwell")
    assert value("SELECT status FROM vehicles WHERE id = 3") == "Available"
    assert "To give back" in staff.see(f"/bookings/{b}")
    staff.send(f"/bookings/{b}/pay", kind="Rental refund", amount=13000, method="Cash")
    assert "Customer is unwell" in staff.see(f"/bookings/{b}")


def test_booking_form_problems(staff):
    assert "must be after the pickup" in book(staff, start=22, end=20).words
    assert "has not passed" in book(staff, start=-3, end=2).words
    assert "90 days or shorter" in book(staff, start=1, end=200).words
    assert "Choose a customer" in book(staff, customer_id="").words


def test_check_price_does_not_save(staff, value):
    before = value("SELECT COUNT(*) FROM bookings")
    page = staff.send("/bookings/new", customer_id=1, vehicle_id=3, pickup=at(20), back=at(22), action="check")
    assert "Rs 13,000" in page.words and "Available for these dates" in page.words
    assert value("SELECT COUNT(*) FROM bookings") == before


def test_a_new_rate_does_not_change_an_agreed_booking(owner, value):
    b = book(owner)
    old = dict(zip(VEHICLE, ("LED-3480", "Toyota", "Vitz", "2019", "Hatchback", "5", "Automatic", "Blue", "9999", "15000", "900000")))
    owner.send("/vehicles/3/edit", **old)
    owner.send(f"/bookings/{b}/edit", customer_id=1, vehicle_id=3, pickup=at(20), back=at(23))
    assert value("SELECT rental_fee FROM bookings WHERE id = ?", b) == 3 * 6500


# Expenses, maintenance and reports

def test_expense_crud(owner, value):
    owner.send("/expenses/new", spent_on=at(0)[:10], category="Fuel", description="Petrol", amount=5000, vehicle_id="")
    e = value("SELECT MAX(id) FROM expenses")
    owner.send(f"/expenses/{e}/edit", spent_on=at(0)[:10], category="Fuel", description="Petrol", amount=6000, vehicle_id="1")
    assert value("SELECT amount FROM expenses WHERE id = ?", e) == 6000
    owner.send(f"/expenses/{e}/delete")
    assert value("SELECT COUNT(*) FROM expenses WHERE id = ?", e) == 0


def test_expense_validation(staff):
    page = staff.send("/expenses/new", spent_on=at(3)[:10], category="", description="", amount=0, vehicle_id="")
    for message in ("cannot be in the future", "Choose a category", "Enter a description", "must be 1 or more"):
        assert message in page.words


def test_maintenance_cost_becomes_one_expense(staff, value):
    today = at(0)[:10]
    work = dict(type="Service", description="Oil", provider="Shop", starts_on=today, expected_end=today, status="Completed",
                completed_on=today, work_done="Oil changed")
    staff.send("/maintenance/new", vehicle_id=3, cost=8000, **work)
    work_id = value("SELECT MAX(id) FROM maintenance")
    staff.send(f"/maintenance/{work_id}", cost=9000, **work)
    assert value("SELECT COUNT(*) || ' ' || SUM(amount) FROM expenses WHERE maintenance_id = ?", work_id) == "1 9000"


def test_maintenance_warns_about_a_booking_in_the_way(staff):
    b = book(staff)
    staff.send("/maintenance/new", vehicle_id=3, type="Service", description="Oil", provider="Shop",
               starts_on=at(21)[:10], expected_end=at(21)[:10], status="Scheduled")
    assert f"BK-{b:04d} needs another vehicle or date" in staff.see("/maintenance")


def test_report_matches_the_records(owner, value):
    year = at(0)[:4]
    revenue = value("SELECT SUM(CASE kind WHEN 'Rental' THEN amount ELSE -amount END) FROM payments WHERE status = 'Successful'"
                    " AND kind IN ('Rental', 'Rental refund') AND paid_at LIKE ?", year + "%")
    spent = value("SELECT COALESCE(SUM(amount), 0) FROM expenses WHERE spent_on LIKE ?", year + "%")
    assert owner.see("/reports?as=csv").strip().splitlines()[-1] == f"Total,{revenue},{spent},{revenue - spent}"


def test_a_deposit_is_not_revenue(owner, staff):
    b = book(staff)
    before = owner.see("/reports?as=csv")
    staff.send(f"/bookings/{b}/pay", kind="Deposit", amount=15000, method="Cash")
    assert owner.see("/reports?as=csv") == before
    staff.send(f"/bookings/{b}/pay", kind="Rental", amount=1000, method="Cash")
    assert owner.see("/reports?as=csv") != before


@pytest.mark.parametrize("kind", ["bookings", "rentals", "vehicles", "payments", "maintenance"])
def test_record_lists_open_and_download(owner, kind):
    owner.see(f"/reports/records?kind={kind}")
    assert owner.web.get(f"/reports/records?kind={kind}&as=csv").mimetype == "text/csv"


def test_dashboard_shows_what_needs_attention(staff, owner):
    page = staff.see("/dashboard")
    for words in ("Late. It was due", "Requests to answer", "Overdue", "Fleet for two weeks"):
        assert words in page
    assert "Rental revenue" not in page and "Rental revenue" in owner.see("/dashboard")
