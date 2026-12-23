"""Pages for customers: find a vehicle, ask for a booking, see it and pay (UR-03)."""
from datetime import timedelta

from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from . import clock
from .database import give_ref, insert, log, many, one, saving, update
from .forms import Form, period_fields
from .payments import start_online_payment
from .rules import account, largest_payment, rental_days, why_not_available
from .security import customer_only
from .fleet import TYPES

pages = Blueprint("website", __name__)


def usual_period():
    """Tomorrow 10 am, for two days."""
    start = clock.now().replace(hour=10, minute=0) + timedelta(days=1)
    return start, start + timedelta(days=2)


def free_vehicles(pickup, back, kind=""):
    """Only vehicles that are free for the whole period (FR-009)."""
    rows = many("SELECT * FROM vehicles WHERE (? = '' OR type = ?) ORDER BY daily_rate, reg_no", kind, kind)
    db = _db()
    return [v for v in rows if why_not_available(db, v, pickup, back) is None]


def _db():
    from .database import get_db
    return get_db()


@pages.get("/")
def home():
    start, end = usual_period()
    searched = "pickup" in request.args
    form = Form(request.args if searched else {"pickup": clock.stamp(start), "back": clock.stamp(end)})
    pickup, back = period_fields(form, clock.now() - timedelta(minutes=10))
    kind = request.args.get("type", "")
    kind = kind if kind in TYPES else ""
    vehicles = free_vehicles(pickup, back, kind) if form.ok else []
    days = rental_days(pickup, back) if form.ok else 0
    return render_template("home.html", form=form, vehicles=vehicles, days=days, kind=kind, types=TYPES)


@pages.route("/request/<int:vehicle_id>", methods=["GET", "POST"])
def ask(vehicle_id):
    """The estimate, and the booking request itself (FR-015, FR-018)."""
    vehicle = one("SELECT * FROM vehicles WHERE id = ?", vehicle_id) or abort(404)
    start, end = usual_period()
    given = request.form if request.method == "POST" else (
        request.args if "pickup" in request.args else {"pickup": clock.stamp(start), "back": clock.stamp(end)})
    form = Form(given)
    pickup, back = period_fields(form, clock.now() - timedelta(minutes=10))
    note = form.text("note", "the note", 200, required=False)
    problem = why_not_available(_db(), vehicle, pickup, back) if form.ok else None
    days = rental_days(pickup, back) if form.ok else 0

    if request.method == "POST" and form.ok and not problem:
        if g.user is None or g.user["role"] != "customer":
            flash("Sign in with a customer account to send a request.", "problem")
            return redirect(url_for("accounts.login", next=url_for(
                "website.ask", vehicle_id=vehicle_id, pickup=clock.stamp(pickup), back=clock.stamp(back))))
        with saving() as db:
            booking_id = insert(
                db, "bookings", customer_id=g.user["customer_id"], vehicle_id=vehicle_id,
                pickup_at=clock.stamp(pickup), return_at=clock.stamp(back), days=days,
                daily_rate=vehicle["daily_rate"], rental_fee=days * vehicle["daily_rate"],
                deposit=vehicle["deposit"], status="Requested", note=note,
                created_at=clock.stamp(clock.now()))
            give_ref(db, "bookings", booking_id, "BK")
            log(db, "booking", booking_id, "Requested by the customer")
        flash("Your request is sent. The office will confirm it.", "done")
        return redirect(url_for("website.my_booking", booking_id=booking_id))
    return render_template("request.html", vehicle=vehicle, form=form, problem=problem, days=days), \
        200 if form.ok and not problem else 422 if request.method == "POST" else 200


def _mine(booking_id):
    """A customer can open only their own bookings (NFR-05)."""
    return one(
        "SELECT b.*, v.make, v.model, v.reg_no, v.type, v.colour, v.seats, v.gearbox, v.year"
        " FROM bookings b JOIN vehicles v ON v.id = b.vehicle_id"
        " WHERE b.id = ? AND b.customer_id = ?", booking_id, g.user["customer_id"]) or abort(404)


@pages.get("/my")
@customer_only
def my_bookings():
    return render_template("my_bookings.html", bookings=many(
        "SELECT b.*, v.make, v.model, v.reg_no, v.type, v.colour"
        " FROM bookings b JOIN vehicles v ON v.id = b.vehicle_id"
        " WHERE b.customer_id = ? ORDER BY b.pickup_at DESC", g.user["customer_id"]))


@pages.get("/my/<int:booking_id>")
@customer_only
def my_booking(booking_id):
    booking = _mine(booking_id)
    return render_template(
        "my_booking.html", b=booking, money=account(booking),
        can_pay=largest_payment(booking, "Rental") if booking["status"] in ("Confirmed", "Active", "Completed") else 0,
        payments=many("SELECT * FROM payments WHERE booking_id = ? AND status != 'Waiting' ORDER BY id", booking_id),
        charges=many("SELECT * FROM charges WHERE booking_id = ?", booking_id))


@pages.post("/my/<int:booking_id>/cancel")
@customer_only
def cancel_request(booking_id):
    booking = _mine(booking_id)
    if booking["status"] != "Requested":
        flash("This booking is already confirmed. Call the office to change or cancel it.", "problem")
    else:
        with saving() as db:
            update(db, "bookings", booking_id, status="Cancelled", cancel_reason="Cancelled by the customer")
            log(db, "booking", booking_id, "Cancelled by the customer")
        flash("Your request is cancelled.", "done")
    return redirect(url_for("website.my_booking", booking_id=booking_id))


@pages.post("/my/<int:booking_id>/pay")
@customer_only
def pay(booking_id):
    booking = _mine(booking_id)
    amount = largest_payment(booking, "Rental")
    if amount == 0:
        flash("There is nothing to pay for this booking now.", "problem")
        return redirect(url_for("website.my_booking", booking_id=booking_id))
    return redirect(url_for("payments.provider", token=start_online_payment(booking, amount)))
