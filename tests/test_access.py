"""Sign in, roles, the customer website, online payment and backup."""
import re

import pytest

from vehiclerent.database import backup, restore
from conftest import PERSON, at, book

JOIN = {**PERSON, "username": "new.person", "password": "Secret123"}


def test_wrong_password_and_sign_out(visitor):
    page = visitor.send("/login", username="staff", password="wrong")
    assert page.status_code == 422 and "do not match" in page.words
    visitor.sign_in("staff", "Staff@123").see("/dashboard")
    visitor.send("/logout")
    assert visitor.web.get("/dashboard").status_code == 302


@pytest.mark.parametrize("path", ["/dashboard", "/bookings", "/customers", "/vehicles", "/payments", "/expenses", "/maintenance",
                                  "/reports", "/users", "/my", "/receipts/1", "/agreements/1", "/rentals"])
def test_a_visitor_must_sign_in(visitor, path):
    assert visitor.web.get(path).location.startswith("/login")


@pytest.mark.parametrize("path", ["/dashboard", "/bookings/1", "/customers/2", "/payments", "/reports", "/users", "/vehicles/1"])
def test_a_customer_cannot_open_office_pages(customer, path):
    customer.see(path, 403)


@pytest.mark.parametrize("path", ["/reports", "/reports/records", "/users", "/users/new", "/vehicles/new", "/vehicles/1/edit",
                                  "/vehicles/1/delete"])
def test_staff_cannot_open_owner_pages(staff, path):
    staff.see(path, 403)


def test_owner_deactivates_an_account_at_once(owner, staff, value):
    staff.see("/dashboard")
    owner.send("/users/2", full_name="Rental Staff", username="staff", role="staff")
    assert staff.web.get("/dashboard").status_code == 302
    assert "do not match an active account" in staff.send("/login", username="staff", password="Staff@123").words


def test_owner_cannot_lock_themselves_out(owner):
    assert "cannot remove your own" in owner.send("/users/1", full_name="Rental Owner", username="owner", role="staff", active="1").words


def test_a_form_without_its_key_is_refused(owner, value):
    before = value("SELECT COUNT(*) FROM expenses")
    assert owner.web.post("/expenses/1/delete").status_code == 400
    assert value("SELECT COUNT(*) FROM expenses") == before


def test_text_is_shown_as_text(staff, value):
    staff.send("/customers/new", **{**PERSON, "name": "<script>alert(1)</script>"})
    assert "<script>alert(1)" not in staff.see("/customers")


def test_register_then_request_then_confirm_then_pay(visitor, staff, value):
    visitor.send("/register", **JOIN)
    page = visitor.send("/request/3", pickup=at(20), back=at(22), note="Airport")
    mine = page.location
    b = int(re.search(r"\d+", mine)[0])
    assert "Waiting for the office" in visitor.see(mine)
    assert visitor.send(f"{mine}/pay").location == mine  # nothing to pay before it is confirmed
    staff.send(f"/bookings/{b}/confirm")
    assert "Your booking is confirmed" in visitor.see(mine) and "LED-3480" in visitor.see(mine)

    bank = visitor.send(f"{mine}/pay").location
    assert value("SELECT status FROM payments ORDER BY id DESC LIMIT 1") == "Waiting"
    assert "Rs 13,000 online" in visitor.see(mine)  # still due while the provider has not answered
    visitor.send(bank, answer="decline")
    assert "did not go through" in visitor.see(mine) and "Rs 13,000 online" in visitor.see(mine)

    bank = visitor.send(f"{mine}/pay").location
    receipt = visitor.send(bank, answer="approve").location
    assert "Rs 13,000" in visitor.see(receipt)
    visitor.send(bank, answer="approve")
    assert value("SELECT SUM(amount) FROM payments WHERE booking_id = ? AND status = 'Successful'", b) == 13000


def test_register_problems(visitor):
    assert "At least" in visitor.see("/register")
    page = visitor.send("/register", **{**JOIN, "password": "short", "username": "a b"})
    assert "at least 8 characters" in page.words and "Enter a username like" in page.words
    assert "This username is taken" in visitor.send("/register", **{**JOIN, "username": "owner"}).words
    assert "already registered" in visitor.send("/register", **{**JOIN, "phone": "03000000002"}).words


def test_a_customer_sees_only_their_own_records(customer, visitor, value):
    other = value("SELECT id FROM bookings WHERE customer_id = 2 LIMIT 1")
    customer.see(f"/my/{other}", 404)
    customer.see(f"/receipts/{value('SELECT p.id FROM payments p JOIN bookings b ON b.id = booking_id WHERE customer_id = 2')}", 404)
    assert customer.send(f"/my/{other}/cancel").status_code == 404


def test_a_customer_cancels_only_before_confirmation(customer, staff, value):
    b = value("SELECT id FROM bookings WHERE customer_id = 1 AND status = 'Requested'")
    staff.send(f"/bookings/{b}/confirm")
    customer.send(f"/my/{b}/cancel")
    assert value("SELECT status FROM bookings WHERE id = ?", b) == "Confirmed"


def test_sign_in_does_not_send_people_to_another_website(visitor):
    page = visitor.send("/login?next=//evil.example", username="staff", password="Staff@123")
    assert page.location == "/dashboard"


def test_an_error_hides_the_details(app, staff, monkeypatch):
    app.testing = False
    app.config["PROPAGATE_EXCEPTIONS"] = False
    monkeypatch.setattr("vehiclerent.customers.many", lambda *a: 1 / 0)
    page = staff.see("/customers", 500)
    assert "nothing was saved" in page and "ZeroDivision" not in page


def test_backup_and_restore(app, staff, value, tmp_path):
    saved = backup(app.config["DATABASE"], tmp_path / "backups")
    before = value("SELECT COUNT(*) FROM bookings")
    book(staff)
    restore(app.config["DATABASE"], saved)
    assert value("SELECT COUNT(*) FROM bookings") == before
    (tmp_path / "bad.db").write_text("not a database")
    with pytest.raises(SystemExit):
        restore(app.config["DATABASE"], tmp_path / "bad.db")
