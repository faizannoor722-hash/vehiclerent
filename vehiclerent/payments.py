"""Payments, receipts and the online payment provider (FR-028 to FR-031, FR-033)."""
import secrets

from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from . import clock
from .database import give_ref, insert, log, many, one, saving, update
from .forms import Form
from .rules import account, largest_payment
from .security import allow, customer_only, office

pages = Blueprint("payments", __name__)
KINDS = ("Rental", "Deposit", "Rental refund", "Deposit refund")
METHODS = ("Cash", "Bank transfer", "Card")
WITH_NAMES = ("SELECT p.*, b.ref, b.customer_id, c.name, c.phone, v.reg_no, v.make, v.model, u.full_name FROM payments p"
              " JOIN bookings b ON b.id = p.booking_id JOIN customers c ON c.id = b.customer_id"
              " JOIN vehicles v ON v.id = b.vehicle_id LEFT JOIN users u ON u.id = p.taken_by")


def _booking(booking_id):
    return one("SELECT b.*, c.name, v.reg_no, v.make, v.model FROM bookings b"
               " JOIN customers c ON c.id = b.customer_id JOIN vehicles v ON v.id = b.vehicle_id"
               " WHERE b.id = ?", booking_id) or abort(404)


@pages.get("/payments")
@office
def payments():
    words, start, end = (request.args.get(k, "").strip() for k in ("q", "from", "to"))
    rows = many(WITH_NAMES + " WHERE p.status != 'Waiting'"
                " AND instr(lower(COALESCE(p.receipt_no, '') || ' ' || b.ref || ' ' || c.name || ' ' || v.reg_no"
                " || ' ' || COALESCE(p.reference, '')), lower(?)) > 0"
                " AND (? = '' OR date(p.paid_at) >= ?) AND (? = '' OR date(p.paid_at) <= ?)"
                " ORDER BY p.paid_at DESC, p.id DESC LIMIT 300", words, start, start, end, end)
    return render_template("payments.html", payments=rows, q=words, start=start, end=end)


@pages.route("/bookings/<int:booking_id>/pay", methods=["GET", "POST"])
@office
def record(booking_id):
    b = _booking(booking_id)
    limits = {kind: largest_payment(b, kind) for kind in KINDS}
    form = Form(request.form)
    if request.method == "POST":
        kind = form.choice("kind", "what the payment is for", KINDS)
        amount = form.number("amount", "the amount", 1)
        method = form.choice("method", "a method", METHODS)
        reference = form.text("reference", "the reference", 40, required=False)
        if method in ("Bank transfer", "Card") and not reference:
            form.fail("reference", "Enter the bank or card reference.")
        if form.ok:
            with saving() as db:
                # Checked again here, in case someone else has just recorded the same payment.
                most = largest_payment(_booking(booking_id), kind)
                if amount > most:
                    form.fail("amount", f"The most you can record for this is Rs {most:,}." if most
                              else "Nothing is due for this now.")
                else:
                    payment_id = insert(db, "payments", booking_id=booking_id, kind=kind, amount=amount, method=method,
                                        reference=reference, status="Successful", paid_at=clock.stamp(clock.now()),
                                        taken_by=g.user["id"])
                    receipt = give_ref(db, "payments", payment_id, "RC", "receipt_no")
                    log(db, "booking", booking_id, f"{kind} of Rs {amount:,} recorded, {receipt}")
            if form.ok:
                flash("The payment is saved.", "done")
                return redirect(url_for("payments.receipt", payment_id=payment_id))
    else:
        first = next((kind for kind in KINDS if limits[kind]), "Rental")
        form.values = {"kind": first, "amount": limits[first] or "", "method": "Cash"}
    return render_template("payment_form.html", b=b, form=form, limits=limits, money=account(b),
                           methods=METHODS), 200 if form.ok else 422


@pages.get("/receipts/<int:payment_id>")
@allow("owner", "staff", "customer")
def receipt(payment_id):
    p = one(WITH_NAMES + " WHERE p.id = ? AND p.status = 'Successful'", payment_id) or abort(404)
    if g.user["role"] == "customer" and p["customer_id"] != g.user["customer_id"]:
        abort(404)
    return render_template("receipt.html", p=p, money=account(_booking(p["booking_id"])))


# Online payment (FR-030). A test page stands in for the payment provider.
# To connect a real one, send the customer to its page in start_online_payment()
# and call finish_online_payment() from the address that the provider replies to.

def start_online_payment(booking, amount):
    """The payment waits, and counts for nothing, until the provider answers."""
    token = secrets.token_urlsafe(18)
    with saving() as db:
        insert(db, "payments", booking_id=booking["id"], kind="Rental", amount=amount, method="Online",
               status="Waiting", token=token, paid_at=clock.stamp(clock.now()), taken_by=g.user["id"])
    return token


def finish_online_payment(token, approved):
    """Save the provider's answer once. Returns the payment, or None if it was answered before."""
    with saving() as db:
        p = db.execute("SELECT * FROM payments WHERE token = ? AND status = 'Waiting'", (token,)).fetchone()
        if p is None:
            return None
        # Something may have been paid at the office in the meantime.
        approved = approved and p["amount"] <= largest_payment(_booking(p["booking_id"]), "Rental")
        update(db, "payments", p["id"], status="Successful" if approved else "Failed",
               reference="TEST-" + secrets.token_hex(4).upper(), paid_at=clock.stamp(clock.now()))
        if approved:
            give_ref(db, "payments", p["id"], "RC", "receipt_no")
        log(db, "booking", p["booking_id"], f"Online payment of Rs {p['amount']:,} {'approved' if approved else 'failed'}")
        return db.execute("SELECT * FROM payments WHERE id = ?", (p["id"],)).fetchone()


@pages.route("/test-bank/<token>", methods=["GET", "POST"])
@customer_only
def provider(token):
    p = one(WITH_NAMES + " WHERE p.token = ?", token)
    if p is None or p["customer_id"] != g.user["customer_id"]:
        abort(404)
    if request.method == "POST":
        done = finish_online_payment(token, request.form.get("answer") == "approve")
        if done is None:
            flash("This payment was already answered.", "problem")
        elif done["status"] == "Successful":
            flash("Your payment is received.", "done")
            return redirect(url_for("payments.receipt", payment_id=done["id"]))
        else:
            flash("The payment did not go through. No money was taken. You can try again.", "problem")
        return redirect(url_for("website.my_booking", booking_id=p["booking_id"]))
    if p["status"] != "Waiting":
        return redirect(url_for("website.my_booking", booking_id=p["booking_id"]))
    return render_template("test_bank.html", p=p)
