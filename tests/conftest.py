import re
from datetime import timedelta

import pytest

from vehiclerent import create_app
from vehiclerent import clock
from vehiclerent.database import connect


class Person:
    """A browser that can sign in, fill in forms and read pages."""

    def __init__(self, app):
        self.web = app.test_client()

    def sign_in(self, username, password):
        self.send("/login", username=username, password=password)
        return self

    def see(self, path, code=200):
        page = self.web.get(path)
        assert page.status_code == code, f"{path} gave {page.status_code}"
        return page.text.replace("\u00a0", " ")

    def send(self, path, **fields):
        """Fetch a page for the form key, then post the form."""
        self.web.get("/login")
        with self.web.session_transaction() as session:
            session.setdefault("form_key", "test-key")
            fields["form_key"] = session["form_key"]
        page = self.web.post(path, data=fields)
        page.words = page.text.replace("\u00a0", " ")
        return page


@pytest.fixture
def app(tmp_path):
    return create_app({"TESTING": True, "SECRET_KEY": "test", "DATABASE": str(tmp_path / "test.db")})


@pytest.fixture
def owner(app):
    return Person(app).sign_in("owner", "Owner@123")


@pytest.fixture
def staff(app):
    return Person(app).sign_in("staff", "Staff@123")


@pytest.fixture
def customer(app):
    return Person(app).sign_in("customer", "Customer@123")


@pytest.fixture
def visitor(app):
    return Person(app)


@pytest.fixture
def db(app):
    connection = connect(app.config["DATABASE"])
    yield connection
    connection.close()


@pytest.fixture
def value(db):
    """Read one value from the database."""
    return lambda sql, *args: db.execute(sql, args).fetchone()[0]


def at(days, hour=10):
    """A pickup or return time, counted in days from today."""
    return (clock.now().replace(hour=hour, minute=0) + timedelta(days=days)).strftime("%Y-%m-%dT%H:%M")


VEHICLE = dict(reg_no="lea 9001", make="Suzuki", model="Swift", year="2024", type="Hatchback", seats="5", gearbox="Manual",
               colour="Red", daily_rate="7,000", deposit="15000", odometer="1200")
PERSON = dict(name="Test Person", phone="0321-1234567", email="", cnic="3520212345671", licence_no="LHR-9999", address="")


def book(staff, vehicle_id=3, start=20, end=22, customer_id=1, **more):
    """Make a booking far enough ahead that the sample data is not in the way."""
    page = staff.send("/bookings/new", customer_id=customer_id, vehicle_id=vehicle_id, pickup=at(start), back=at(end), **more)
    return int(re.search(r"/bookings/(\d+)", page.location)[1]) if page.status_code == 302 else page
