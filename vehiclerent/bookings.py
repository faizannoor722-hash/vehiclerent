"""Reservations: make, confirm, change and cancel (FR-015 to FR-021)."""
from datetime import timedelta

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for

from . import clock
from .database import get_db, give_ref, insert, log, many, one, saving, update
from .forms import Form, period_fields
from .rules import account, refresh_status, rental_days, why_not_available
from .security import office
from .website import usual_period

pages = Blueprint("bookings", __name__)
STATUSES = ("Requested", "Confirmed", "Active", "Completed", "Cancelled")
FULL = ("SELECT b.*, c.name, c.phone, c.cnic, c.licence_no, c.address, v.make, v.model, v.reg_no, v.year,"
        " v.type, v.colour, v.gearbox, v.seats, v.odometer, a.id AS agreement_id, a.ref AS agreement_ref"
        " FROM bookings b JOIN customers c ON c.id = b.customer_id JOIN vehicles v ON v.id = b.vehicle_id"
        " LEFT JOIN agreements a ON a.booking_id = b.id")


def find(booking_id):
    return one(FULL + " WHERE b.id = ?", booking_id) or abort(404)


def is_late(booking):
    return booking["status"] == "Active" and booking["return_at"] < clock.stamp(clock.now())


@pages.get("/bookings")
@office
def bookings():
    words, status = request.args.get("q", "").strip(), request.args.get("status", "")
    rows = many(FULL + " WHERE instr(lower(b.ref || ' ' || c.name || ' ' || c.phone || ' ' || v.reg_no), lower(?)) > 0"
                " AND (? = '' OR b.status = ?)"
                " ORDER BY CASE b.status WHEN 'Requested' THEN 0 WHEN 'Active' THEN 1 WHEN 'Confirmed' THEN 2 ELSE 3 END,"
                " CASE WHEN b.status IN ('Completed', 'Cancelled') THEN NULL ELSE b.pickup_at END, b.pickup_at DESC",
                words, status, status)
    return render_template("bookings.html", bookings=rows, q=words, status=status, statuses=STATUSES, is_late=is_late)


@pages.get("/bookings/<int:booking_id>")
@office
def booking(booking_id):
    b = find(booking_id)
    problem = None
    if b["status"] == "Requested":
        problem = why_not_available(get_db(), one("SELECT * FROM vehicles WHERE id = ?", b["vehicle_id"]),
                                    clock.read(b["pickup_at"]), clock.read(b["return_at"]), booking_id)
    return render_template(
        "booking.html", b=b, money=account(b), problem=problem, late=is_late(b),
        a=one("SELECT * FROM agreements WHERE booking_id = ?", booking_id),
        payments=many("SELECT * FROM payments WHERE booking_id = ? AND status != 'Waiting' ORDER BY id", booking_id),
        charges=many("SELECT * FROM charges WHERE booking_id = ?", booking_id),
        history=many("SELECT h.*, u.full_name FROM history h LEFT JOIN users u ON u.id = h.user_id"
                     " WHERE subject = 'booking' AND record_id = ? ORDER BY h.id DESC", booking_id))


@pages.route("/bookings/new", methods=["GET", "POST"])
@pages.route("/bookings/<int:booking_id>/edit", methods=["GET", "POST"])
@office
def new(booking_id=None):
    """Staff make a confirmed booking, or change one before the vehicle goes out."""
    current = find(booking_id) if booking_id is not None else None
    if current and current["status"] not in ("Requested", "Confirmed"):
        flash("A booking can be changed only before the vehicle is handed over.", "problem")
        return redirect(url_for("bookings.booking", booking_id=booking_id))
    people = many("SELECT id, name, phone FROM customers ORDER BY name")
    cars = many("SELECT * FROM vehicles ORDER BY make, model, reg_no")
    form, quote = Form(request.form), None

    if request.method == "POST":
        customer_id = form.choice("customer_id", "a customer", {str(p["id"]) for p in people})
        vehicle_id = form.choice("vehicle_id", "a vehicle", {str(v["id"]) for v in cars})
        earliest = None if current else clock.now() - timedelta(hours=1)
        pickup, back = period_fields(form, earliest)
        note = form.text("note", "the note", 200, required=False)
        if form.ok:
            with saving() as db:
                # Checked inside the saving block, so nobody can take the vehicle in between.
                vehicle = db.execute("SELECT * FROM vehicles WHERE id = ?", (vehicle_id,)).fetchone()
                problem = why_not_available(db, vehicle, pickup, back, booking_id or 0)
                days = rental_days(pickup, back)
                # A booking keeps its agreed rate unless the vehicle is changed.
                same = current and current["vehicle_id"] == vehicle["id"]
                rate = current["daily_rate"] if same else vehicle["daily_rate"]
                quote = {"days": days, "rate": rate, "fee": days * rate, "deposit": vehicle["deposit"]}
                if problem:
                    form.fail("vehicle_id", problem)
                elif request.form.get("action") != "check":
                    values = dict(customer_id=int(customer_id), vehicle_id=vehicle["id"], note=note,
                                  pickup_at=clock.stamp(pickup), return_at=clock.stamp(back), days=days,
                                  daily_rate=rate, rental_fee=days * rate,
                                  deposit=current["deposit"] if same else vehicle["deposit"])
                    if current:
                        update(db, "bookings", booking_id, **values)
                        log(db, "booking", booking_id,
                            f"Changed to {vehicle['reg_no']}, {clock.show_time(pickup)} to {clock.show_time(back)}")
                        refresh_status(db, current["vehicle_id"], f"{current['ref']} changed.")
                    else:
                        booking_id = insert(db, "bookings", status="Confirmed", created_at=clock.stamp(clock.now()), **values)
                        give_ref(db, "bookings", booking_id, "BK")
                        log(db, "booking", booking_id, "Booked and confirmed in the office")
                    refresh_status(db, vehicle["id"], f"BK-{booking_id:04d} saved.")
                    flash("The booking is saved.", "done")
                    return redirect(url_for("bookings.booking", booking_id=booking_id))
    elif current:
        form.values = {**dict(current), "customer_id": str(current["customer_id"]),
                       "vehicle_id": str(current["vehicle_id"]),
                       "pickup": current["pickup_at"], "back": current["return_at"]}
    else:
        start, end = usual_period()
        form.values = {"customer_id": request.args.get("customer", ""), "vehicle_id": request.args.get("vehicle", ""),
                       "pickup": clock.stamp(start), "back": clock.stamp(end)}
    return render_template("booking_form.html", form=form, current=current, people=people, cars=cars,
                           quote=quote), 200 if form.ok else 422


@pages.post("/bookings/<int:booking_id>/confirm")
@office
def confirm(booking_id):
    """Availability is checked again at this moment (FR-016, FR-017)."""
    with saving() as db:
        b = db.execute("SELECT * FROM bookings WHERE id = ?", (booking_id,)).fetchone() or abort(404)
        vehicle = db.execute("SELECT * FROM vehicles WHERE id = ?", (b["vehicle_id"],)).fetchone()
        problem = ("Only a new request can be confirmed." if b["status"] != "Requested" else
                   "The return time of this request has passed." if b["return_at"] <= clock.stamp(clock.now()) else
                   why_not_available(db, vehicle, clock.read(b["pickup_at"]), clock.read(b["return_at"]), booking_id))
        if not problem:
            update(db, "bookings", booking_id, status="Confirmed")
            log(db, "booking", booking_id, "Confirmed")
            refresh_status(db, vehicle["id"], f"{b['ref']} confirmed.")
    flash(problem or f"{b['ref']} is confirmed.", "problem" if problem else "done")
    return redirect(url_for("bookings.booking", booking_id=booking_id))


@pages.route("/bookings/<int:booking_id>/cancel", methods=["GET", "POST"])
@office
def cancel(booking_id):
    b = find(booking_id)
    if b["status"] not in ("Requested", "Confirmed"):
        flash("Only a booking that has not started can be cancelled.", "problem")
        return redirect(url_for("bookings.booking", booking_id=booking_id))
    form = Form(request.form)
    if request.method == "POST":
        reason = form.text("reason", "the reason", 150, 3)
        if form.ok:
            with saving() as db:
                changed = db.execute("UPDATE bookings SET status = 'Cancelled', cancel_reason = ?"
                                     " WHERE id = ? AND status IN ('Requested', 'Confirmed')", (reason, booking_id)).rowcount
                if changed:
                    log(db, "booking", booking_id, f"Cancelled. {reason}")
                    refresh_status(db, b["vehicle_id"], f"{b['ref']} cancelled.")
            flash(f"{b['ref']} is cancelled." if changed else "This booking has already changed. Nothing was saved.",
                  "done" if changed else "problem")
            return redirect(url_for("bookings.booking", booking_id=booking_id))
    return render_template("booking_cancel.html", b=b, form=form, money=account(b)), 200 if form.ok else 422
