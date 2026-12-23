"""Rental agreement, handover and return (FR-022 to FR-027)."""
import math
from datetime import timedelta

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for

from . import clock
from .bookings import find, is_late
from .database import give_ref, insert, log, many, one, saving, update
from .forms import Form
from .rules import account, refresh_status
from .security import office

pages = Blueprint("rentals", __name__)
FUEL = ("Empty", "1/4", "1/2", "3/4", "Full")
TERMS = ("The customer pays the rental charge and the refundable deposit before the vehicle is handed over. "
         "The vehicle must come back by the agreed time with the same fuel level. "
         "Late return and damage are charged separately, with a written reason. "
         "Only the customer named here may drive the vehicle.")


def _back(booking_id, message, kind="problem"):
    flash(message, kind)
    return redirect(url_for("bookings.booking", booking_id=booking_id))


@pages.get("/rentals")
@office
def active():
    """Vehicles that are out now, with the expected return (FR-024)."""
    rows = many("SELECT b.*, c.name, c.phone, v.make, v.model, v.reg_no, a.out_at FROM bookings b"
                " JOIN customers c ON c.id = b.customer_id JOIN vehicles v ON v.id = b.vehicle_id"
                " JOIN agreements a ON a.booking_id = b.id WHERE b.status = 'Active' ORDER BY b.return_at")
    return render_template("rentals.html", rentals=[(b, is_late(b), account(b)) for b in rows])


@pages.post("/bookings/<int:booking_id>/agreement")
@office
def make_agreement(booking_id):
    b = find(booking_id)
    if b["agreement_id"]:
        return redirect(url_for("rentals.agreement", agreement_id=b["agreement_id"]))
    if b["status"] != "Confirmed":
        return _back(booking_id, "Confirm the booking before making an agreement.")
    with saving() as db:
        agreement_id = insert(db, "agreements", booking_id=booking_id, terms=TERMS, created_at=clock.stamp(clock.now()))
        ref = give_ref(db, "agreements", agreement_id, "RA")
        log(db, "booking", booking_id, f"Agreement {ref} made")
    return redirect(url_for("rentals.agreement", agreement_id=agreement_id))


@pages.get("/agreements/<int:agreement_id>")
@office
def agreement(agreement_id):
    a = one("SELECT * FROM agreements WHERE id = ?", agreement_id) or abort(404)
    b = find(a["booking_id"])
    return render_template("agreement.html", a=a, b=b, money=account(b),
                           charges=many("SELECT * FROM charges WHERE booking_id = ?", b["id"]))


@pages.route("/bookings/<int:booking_id>/handover", methods=["GET", "POST"])
@office
def handover(booking_id):
    b = find(booking_id)
    if b["status"] != "Confirmed" or not b["agreement_id"]:
        return _back(booking_id, "Confirm the booking and make the agreement before the handover.")
    form = Form(request.form)
    if request.method == "POST":
        moment = form.moment("at", "the handover date and time")
        odometer = form.number("odometer", "the odometer reading", b["odometer"], 2_000_000)
        fuel = form.choice("fuel", "the fuel level", FUEL)
        notes = form.text("notes", "the condition of the vehicle", 300, 3)
        if moment and moment > clock.now():
            form.fail("at", "The handover time cannot be in the future.")
        if moment and moment >= clock.read(b["return_at"]):
            form.fail("at", "The handover must be before the agreed return.")
        if form.ok:
            with saving() as db:
                # The vehicle may still be out, or in the workshop.
                state = db.execute(
                    "SELECT (SELECT ref FROM bookings WHERE vehicle_id = ? AND status = 'Active') AS out_on,"
                    " EXISTS (SELECT 1 FROM maintenance WHERE vehicle_id = ? AND status = 'In progress') AS in_repair,"
                    " (SELECT status FROM bookings WHERE id = ?) AS status",
                    (b["vehicle_id"], b["vehicle_id"], booking_id)).fetchone()
                problem = (f"This vehicle is still out on {state['out_on']}." if state["out_on"]
                           else "This vehicle is under maintenance." if state["in_repair"]
                           else "This booking has already changed." if state["status"] != "Confirmed" else None)
                if problem:
                    form.fail("at", problem)
                else:
                    update(db, "agreements", b["agreement_id"], out_at=clock.stamp(moment),
                           out_odometer=odometer, out_fuel=fuel, out_notes=notes)
                    update(db, "bookings", booking_id, status="Active")
                    update(db, "vehicles", b["vehicle_id"], odometer=odometer)
                    log(db, "booking", booking_id, "Vehicle handed over")
                    refresh_status(db, b["vehicle_id"], f"{b['ref']} handed over.")
            if form.ok:
                return _back(booking_id, f"{b['reg_no']} is handed over.", "done")
    else:
        form.values = {"at": clock.stamp(clock.now()), "odometer": b["odometer"], "fuel": "Full"}
    return render_template("handover.html", b=b, form=form, fuel=FUEL, money=account(b)), 200 if form.ok else 422


@pages.route("/bookings/<int:booking_id>/return", methods=["GET", "POST"])
@office
def take_back(booking_id):
    b = find(booking_id)
    if b["status"] != "Active":
        return _back(booking_id, "Only a vehicle that is out can be returned.")
    a = one("SELECT * FROM agreements WHERE booking_id = ?", booking_id)
    form = Form(request.form)
    late_by = clock.now() - clock.read(b["return_at"])
    late_days = max(0, math.ceil(late_by / timedelta(days=1)))
    if request.method == "POST":
        moment = form.moment("at", "the return date and time")
        odometer = form.number("odometer", "the odometer reading", a["out_odometer"], 2_000_000)
        fuel = form.choice("fuel", "the fuel level", FUEL)
        notes = form.text("notes", "the condition of the vehicle", 300, 3)
        repair = bool(request.form.get("repair"))
        form.values["repair"] = repair
        if moment and moment > clock.now():
            form.fail("at", "The return time cannot be in the future.")
        if moment and moment <= clock.read(a["out_at"]):
            form.fail("at", "The return must be after the handover.")
        extra = []
        for kind, name in (("Late return", "late"), ("Damage", "damage"), ("Other", "other")):
            amount = form.number(name, f"the {kind.lower()} charge", 0, 1_000_000, required=False)
            reason = form.text(f"{name}_reason", "the reason", 150, required=False)
            if amount and not reason:
                form.fail(f"{name}_reason", "Write the reason for this charge.")
            if amount and reason:
                extra.append((kind, amount, reason))
        if form.ok:
            with saving() as db:
                if not db.execute("UPDATE bookings SET status = 'Completed' WHERE id = ? AND status = 'Active'",
                                  (booking_id,)).rowcount:
                    form.fail("at", "This return is already saved.")
                else:
                    stamp = clock.stamp(clock.now())
                    update(db, "agreements", a["id"], in_at=clock.stamp(moment), in_odometer=odometer,
                           in_fuel=fuel, in_notes=notes)
                    update(db, "vehicles", b["vehicle_id"], odometer=odometer)
                    for kind, amount, reason in extra:
                        insert(db, "charges", booking_id=booking_id, kind=kind, amount=amount,
                               reason=reason, created_at=stamp)
                    if repair:
                        insert(db, "maintenance", vehicle_id=b["vehicle_id"], type="Repair", description=notes,
                               provider="Not chosen yet", starts_on=str(clock.today()),
                               expected_end=str(clock.today() + timedelta(days=3)), status="In progress", created_at=stamp)
                    log(db, "booking", booking_id, "Vehicle returned")
                    refresh_status(db, b["vehicle_id"], f"{b['ref']} returned.")
            if form.ok:
                return _back(booking_id, f"{b['reg_no']} is returned.", "done")
    else:
        form.values = {"at": clock.stamp(clock.now()), "fuel": a["out_fuel"]}
        if late_days:
            form.values.update(late=late_days * b["daily_rate"],
                               late_reason=f"Returned {late_days} day{'s' if late_days > 1 else ''} late")
    return render_template("return.html", b=b, a=a, form=form, fuel=FUEL, late=is_late(b),
                           money=account(b)), 200 if form.ok else 422
