"""Business expenses (FR-032, FR-033)."""
from flask import Blueprint, abort, flash, redirect, render_template, request, url_for

from . import clock
from .database import insert, many, one, saving, update
from .forms import Form
from .security import office, owner_only

pages = Blueprint("expenses", __name__)
CATEGORIES = ("Maintenance", "Fuel", "Insurance", "Token tax", "Tyres", "Cleaning", "Office rent", "Salaries", "Other")


@pages.get("/expenses")
@office
def expenses():
    category, start, end, vehicle = (request.args.get(k, "") for k in ("category", "from", "to", "vehicle"))
    rows = many("SELECT e.*, v.reg_no FROM expenses e LEFT JOIN vehicles v ON v.id = e.vehicle_id"
                " WHERE (? = '' OR category = ?) AND (? = '' OR spent_on >= ?) AND (? = '' OR spent_on <= ?)"
                " AND (? = '' OR CAST(vehicle_id AS TEXT) = ?) ORDER BY spent_on DESC, e.id DESC LIMIT 300",
                category, category, start, start, end, end, vehicle, vehicle)
    return render_template("expenses.html", expenses=rows, categories=CATEGORIES, category=category, start=start,
                           end=end, vehicle=vehicle, vehicles=many("SELECT id, reg_no FROM vehicles ORDER BY reg_no"),
                           total=sum(e["amount"] for e in rows))


@pages.route("/expenses/new", methods=["GET", "POST"])
@pages.route("/expenses/<int:expense_id>/edit", methods=["GET", "POST"])
@office
def expense_form(expense_id=None):
    current = None
    if expense_id is not None:
        current = one("SELECT * FROM expenses WHERE id = ?", expense_id) or abort(404)
        if current["maintenance_id"]:
            flash("This expense comes from a maintenance record. Change the cost there.", "problem")
            return redirect(url_for("maintenance.work_form", work_id=current["maintenance_id"]))
    vehicles = many("SELECT id, reg_no, make, model FROM vehicles ORDER BY reg_no")
    form = Form(request.form)
    if request.method == "POST":
        spent_on = form.day("spent_on", "the date")
        category = form.choice("category", "a category", CATEGORIES)
        description = form.text("description", "a description", 120, 3)
        amount = form.number("amount", "the amount", 1)
        vehicle_id = form.choice("vehicle_id", "a vehicle, or No vehicle", {"", *(str(v["id"]) for v in vehicles)})
        if spent_on and spent_on > clock.today():
            form.fail("spent_on", "The date cannot be in the future.")
        if form.ok:
            values = dict(spent_on=str(spent_on), category=category, description=description, amount=amount,
                          vehicle_id=int(vehicle_id) if vehicle_id else None)
            with saving() as db:
                if current:
                    update(db, "expenses", expense_id, **values)
                else:
                    insert(db, "expenses", created_at=clock.stamp(clock.now()), **values)
            flash("The expense is saved.", "done")
            return redirect(url_for("expenses.expenses"))
    else:
        form.values = {**dict(current), "vehicle_id": str(current["vehicle_id"] or "")} if current else {
            "spent_on": str(clock.today())}
    return render_template("expense_form.html", form=form, current=current, categories=CATEGORIES,
                           vehicles=vehicles), 200 if form.ok else 422


@pages.post("/expenses/<int:expense_id>/delete")
@owner_only
def delete(expense_id):
    current = one("SELECT * FROM expenses WHERE id = ?", expense_id) or abort(404)
    if current["maintenance_id"]:
        flash("This expense comes from a maintenance record, so it cannot be deleted here.", "problem")
    else:
        with saving() as db:
            db.execute("DELETE FROM expenses WHERE id = ?", (expense_id,))
        flash("The expense is deleted.", "done")
    return redirect(url_for("expenses.expenses"))
