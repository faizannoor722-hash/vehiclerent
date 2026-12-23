"""Customer records and rental history (FR-011 to FR-014)."""
import sqlite3

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for

from . import clock
from .database import insert, many, one, saving, update
from .forms import Form, customer_fields
from .rules import account
from .security import office

pages = Blueprint("customers", __name__)
FIELDS = ("name", "phone", "email", "cnic", "licence_no", "address")


@pages.get("/customers")
@office
def customers():
    words = request.args.get("q", "").strip()
    number = words[2:].lstrip("0") if words.upper().startswith("C-") else words
    return render_template("customers.html", q=words, customers=many(
        "SELECT c.*, COUNT(b.id) AS rentals, MAX(b.pickup_at) AS latest"
        " FROM customers c LEFT JOIN bookings b ON b.customer_id = c.id AND b.status != 'Cancelled'"
        " WHERE instr(lower(c.name), lower(?)) > 0 OR instr(c.phone, ?) > 0 OR CAST(c.id AS TEXT) = ?"
        " GROUP BY c.id ORDER BY c.name", words, words.replace("-", "").replace(" ", "") or words, number))


@pages.get("/customers/<int:customer_id>")
@office
def customer(customer_id):
    person = one("SELECT * FROM customers WHERE id = ?", customer_id) or abort(404)
    rows = many("SELECT b.*, v.make, v.model, v.reg_no FROM bookings b JOIN vehicles v ON v.id = b.vehicle_id"
                " WHERE customer_id = ? ORDER BY pickup_at DESC", customer_id)
    return render_template("customer.html", c=person, bookings=[(b, account(b)) for b in rows])


@pages.route("/customers/new", methods=["GET", "POST"])
@pages.route("/customers/<int:customer_id>/edit", methods=["GET", "POST"])
@office
def customer_form(customer_id=None):
    current = None
    if customer_id is not None:
        current = one("SELECT * FROM customers WHERE id = ?", customer_id) or abort(404)
    form = Form(request.form)
    if request.method == "POST":
        values = customer_fields(form)
        if form.ok:
            values = {name: values[name] for name in FIELDS}
            try:
                with saving() as db:
                    if current:
                        update(db, "customers", customer_id, **values)
                    else:
                        customer_id = insert(db, "customers", created_at=clock.stamp(clock.now()), **values)
            except sqlite3.IntegrityError as error:
                form.fail("phone" if "phone" in str(error) else "cnic", "Another customer already has this number.")
            else:
                flash(f"{values['name']} is saved.", "done")
                if request.args.get("then") == "booking":
                    return redirect(url_for("bookings.new", customer=customer_id))
                return redirect(url_for("customers.customer", customer_id=customer_id))
    elif current:
        form.values = dict(current)
    return render_template("customer_form.html", form=form, current=current), 200 if form.ok else 422
