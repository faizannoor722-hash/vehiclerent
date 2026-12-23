"""Servicing and repair (FR-035 to FR-039)."""
from flask import Blueprint, abort, flash, redirect, render_template, request, url_for

from . import clock
from .database import insert, many, one, saving, update
from .forms import Form
from .rules import refresh_status
from .security import office

pages = Blueprint("maintenance", __name__)
TYPES = ("Service", "Repair", "Inspection")
WITH_VEHICLE = "SELECT m.*, v.reg_no, v.make, v.model FROM maintenance m JOIN vehicles v ON v.id = m.vehicle_id"


def alert(work):
    """Say what needs attention, or return nothing (FR-039)."""
    today = str(clock.today())
    if work["status"] == "Scheduled" and work["starts_on"] < today:
        return "Overdue"
    if work["status"] == "In progress" and work["expected_end"] < today:
        return "Taking longer than planned"
    if work["status"] == "Scheduled" and work["starts_on"] == today:
        return "Due today"
    return ""


@pages.get("/maintenance")
@office
def work_list():
    rows = many(WITH_VEHICLE + " ORDER BY CASE m.status WHEN 'In progress' THEN 0 WHEN 'Scheduled' THEN 1 ELSE 2 END,"
                " CASE WHEN m.status = 'Completed' THEN NULL ELSE m.starts_on END, m.completed_on DESC LIMIT 200")
    return render_template("maintenance.html", work=[(w, alert(w)) for w in rows])


@pages.route("/maintenance/new", methods=["GET", "POST"])
@pages.route("/maintenance/<int:work_id>", methods=["GET", "POST"])
@office
def work_form(work_id=None):
    current = None
    if work_id is not None:
        current = one(WITH_VEHICLE + " WHERE m.id = ?", work_id) or abort(404)
    vehicles = many("SELECT id, reg_no, make, model FROM vehicles ORDER BY reg_no")
    form = Form(request.form)
    if request.method == "POST":
        vehicle_id = current["vehicle_id"] if current else form.choice(
            "vehicle_id", "a vehicle", {str(v["id"]) for v in vehicles})
        form.choice("type", "a type", TYPES)
        form.text("description", "what needs to be done", 200, 3)
        form.text("provider", "the workshop", 60, 2)
        starts, ends = form.day("starts_on", "the start date"), form.day("expected_end", "the expected end date")
        cost = form.number("cost", "the cost", 0, required=False)
        status = form.choice("status", "a status", ("Scheduled", "In progress", "Completed"))
        if starts and ends and ends < starts:
            form.fail("expected_end", "The end cannot be before the start.")
        if status == "In progress" and starts and starts > clock.today():
            form.fail("starts_on", "Work in progress cannot start in the future. Choose Scheduled.")
        completed_on, work_done = None, form.text("work_done", "the work done", 200, required=status == "Completed")
        if status == "Completed":
            completed_on = form.day("completed_on", "the completion date")
            if cost is None:
                form.fail("cost", "Enter the final cost. Use 0 if it was free.")
            if completed_on and completed_on > clock.today():
                form.fail("completed_on", "The completion date cannot be in the future.")
            elif completed_on and starts and completed_on < starts:
                form.fail("completed_on", "The work cannot finish before it starts.")
        if form.ok:
            values = {name: form.values[name] for name in ("type", "description", "provider", "status", "work_done")}
            values.update(starts_on=str(starts), expected_end=str(ends), cost=cost,
                          completed_on=str(completed_on) if completed_on else None)
            with saving() as db:
                if current:
                    update(db, "maintenance", work_id, **values)
                else:
                    work_id = insert(db, "maintenance", vehicle_id=int(vehicle_id),
                                     created_at=clock.stamp(clock.now()), **values)
                _save_cost(db, work_id)
                refresh_status(db, int(vehicle_id), f"Maintenance is {status.lower()}.")
            flash("The maintenance record is saved.", "done")
            for b in many("SELECT ref, pickup_at, return_at FROM bookings WHERE vehicle_id = ? AND status = 'Confirmed'"
                          " AND ? != 'Completed' AND date(pickup_at) <= ? AND date(return_at) >= ?",
                          int(vehicle_id), status, str(ends), str(starts)):
                flash(f"{b['ref']} needs another vehicle or date. It is booked"
                      f" from {clock.show_time(b['pickup_at'])}, during this work.", "problem")
            return redirect(url_for("maintenance.work_list"))
    else:
        form.values = dict(current) if current else {
            "vehicle_id": request.args.get("vehicle", ""), "status": "Scheduled", "type": "Service",
            "starts_on": str(clock.today()), "expected_end": str(clock.today())}
    return render_template("maintenance_form.html", form=form, current=current, types=TYPES,
                           vehicles=vehicles, today=str(clock.today())), 200 if form.ok else 422


def _save_cost(db, work_id):
    """Finished work with a cost is also an expense, entered once and kept the same (FR-042, FR-045)."""
    w = db.execute("SELECT * FROM maintenance WHERE id = ?", (work_id,)).fetchone()
    saved = db.execute("SELECT id FROM expenses WHERE maintenance_id = ?", (work_id,)).fetchone()
    if w["status"] == "Completed" and w["cost"]:
        values = dict(spent_on=w["completed_on"], category="Maintenance", amount=w["cost"], vehicle_id=w["vehicle_id"],
                      description=f"{w['type']}: {w['description']}"[:120])
        if saved:
            update(db, "expenses", saved["id"], **values)
        else:
            insert(db, "expenses", maintenance_id=work_id, created_at=clock.stamp(clock.now()), **values)
    elif saved:
        db.execute("DELETE FROM expenses WHERE id = ?", (saved["id"],))
