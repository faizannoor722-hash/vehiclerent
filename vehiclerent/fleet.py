"""Vehicle records, rates and status (FR-005 to FR-010)."""
import re
import sqlite3

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for

from . import clock
from .database import insert, many, one, saving, update
from .forms import Form
from .rules import refresh_status
from .security import office, owner_only

pages = Blueprint("fleet", __name__)
TYPES = ("Hatchback", "Sedan", "SUV", "Van", "Pickup")
GEARBOXES = ("Manual", "Automatic")
COLOURS = ("White", "Silver", "Grey", "Black", "Red", "Blue")
STATUSES = ("Available", "Reserved", "Rented", "Under Maintenance", "Unavailable")


def find(vehicle_id):
    return one("SELECT * FROM vehicles WHERE id = ?", vehicle_id) or abort(404)


@pages.get("/vehicles")
@office
def vehicles():
    words = request.args.get("q", "").strip()
    kind, status = request.args.get("type", ""), request.args.get("status", "")
    # instr() finds the exact letters, so % and _ in a search have no special meaning.
    rows = many(
        "SELECT * FROM vehicles WHERE instr(lower(reg_no || ' ' || make || ' ' || model), lower(?)) > 0"
        " AND (? = '' OR type = ?) AND (? = '' OR status = ?) ORDER BY make, model, reg_no",
        words, kind, kind, status, status)
    return render_template("vehicles.html", vehicles=rows, q=words, kind=kind, status=status,
                           types=TYPES, statuses=STATUSES)


@pages.get("/vehicles/<int:vehicle_id>")
@office
def vehicle(vehicle_id):
    return render_template(
        "vehicle.html", v=find(vehicle_id),
        bookings=many("SELECT b.*, c.name FROM bookings b JOIN customers c ON c.id = b.customer_id"
                      " WHERE vehicle_id = ? AND status IN ('Confirmed', 'Active') ORDER BY pickup_at", vehicle_id),
        work=many("SELECT * FROM maintenance WHERE vehicle_id = ? ORDER BY starts_on DESC, id DESC", vehicle_id),
        history=many("SELECT h.*, u.full_name FROM history h LEFT JOIN users u ON u.id = h.user_id"
                     " WHERE subject = 'vehicle' AND record_id = ? ORDER BY h.id DESC LIMIT 12", vehicle_id))


@pages.route("/vehicles/new", methods=["GET", "POST"])
@pages.route("/vehicles/<int:vehicle_id>/edit", methods=["GET", "POST"])
@owner_only
def vehicle_form(vehicle_id=None):
    current = find(vehicle_id) if vehicle_id is not None else None
    form = Form(request.form)
    if request.method == "POST":
        form.matching("reg_no", "a registration number", r"[A-Z]{2,4}-[0-9]{1,4}", "LEA-1234", _plate)
        form.text("make", "the make", 30, 2)
        form.text("model", "the model", 30)
        form.number("year", "the year", 1990, clock.today().year + 1)
        form.choice("type", "a type", TYPES)
        form.number("seats", "the number of seats", 1, 60)
        form.choice("gearbox", "a gearbox", GEARBOXES)
        form.choice("colour", "a colour", COLOURS)
        form.number("daily_rate", "the rate for one day", 0, 500_000)
        form.number("deposit", "the deposit", 0, 1_000_000)
        odometer = form.number("odometer", "the odometer reading", 0, 2_000_000)
        if current and form.ok and odometer < current["odometer"]:
            form.fail("odometer", f"The last reading was {current['odometer']:,} km. Enter that or more.")
        form.values["out_of_service"] = 1 if request.form.get("out_of_service") else 0
        if form.ok:
            try:
                with saving() as db:
                    if current:
                        update(db, "vehicles", vehicle_id, **form.values)
                    else:
                        vehicle_id = insert(db, "vehicles", created_at=clock.stamp(clock.now()), **form.values)
                    refresh_status(db, vehicle_id, "Vehicle record changed.")
            except sqlite3.IntegrityError:
                form.fail("reg_no", "Another vehicle already has this registration number.")
            else:
                flash(f"{form.values['reg_no']} is saved.", "done")
                return redirect(url_for("fleet.vehicle", vehicle_id=vehicle_id))
    else:
        form.values = dict(current) if current else {"gearbox": "Manual", "colour": "White", "seats": 5}
    return render_template("vehicle_form.html", form=form, current=current, types=TYPES,
                           gearboxes=GEARBOXES, colours=COLOURS), 200 if form.ok else 422


def _plate(value):
    """lea 1234 and LEA1234 both become LEA-1234."""
    joined = re.fullmatch(r"([A-Za-z]{2,4})[\s-]*([0-9]{1,4})", value)
    return f"{joined[1].upper()}-{joined[2]}" if joined else value.upper()


@pages.route("/vehicles/<int:vehicle_id>/delete", methods=["GET", "POST"])
@owner_only
def delete(vehicle_id):
    """Only a vehicle with no records can be deleted. The rest must stay for the reports (SYS-06)."""
    current = find(vehicle_id)
    used = one("SELECT EXISTS (SELECT 1 FROM bookings WHERE vehicle_id = ?)"
               " OR EXISTS (SELECT 1 FROM maintenance WHERE vehicle_id = ?)"
               " OR EXISTS (SELECT 1 FROM expenses WHERE vehicle_id = ?)", vehicle_id, vehicle_id, vehicle_id)[0]
    if request.method == "POST" and not used:
        with saving() as db:
            db.execute("DELETE FROM history WHERE subject = 'vehicle' AND record_id = ?", (vehicle_id,))
            db.execute("DELETE FROM vehicles WHERE id = ?", (vehicle_id,))
        flash(f"{current['reg_no']} is deleted.", "done")
        return redirect(url_for("fleet.vehicles"))
    return render_template("vehicle_delete.html", v=current, used=used), 409 if used and request.method == "POST" else 200
