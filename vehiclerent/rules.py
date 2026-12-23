"""The business rules in section 3.4 of the SRS."""
import math
from datetime import timedelta

from . import clock
from .database import log, one


def rental_days(pickup, back):
    """Each started 24 hours counts as one day (BRL-04)."""
    return max(1, math.ceil((back - pickup) / timedelta(days=1)))


def why_not_available(db, vehicle, pickup, back, ignore_booking=0):
    """Say why a vehicle cannot be booked for a period, or return None (BRL-01 to BRL-03, BRL-05)."""
    if vehicle["out_of_service"]:
        return "This vehicle is not in service."

    work = db.execute(
        "SELECT * FROM maintenance WHERE vehicle_id = ? AND (status = 'In progress'"
        " OR (status = 'Scheduled' AND starts_on <= ? AND expected_end >= ?)) ORDER BY status LIMIT 1",
        (vehicle["id"], str(back.date()), str(pickup.date())),
    ).fetchone()
    if work and work["status"] == "In progress":
        return "This vehicle is under maintenance."
    if work:
        return (f"This vehicle has maintenance from {clock.show_date(work['starts_on'])}"
                f" to {clock.show_date(work['expected_end'])}.")

    # Two periods overlap when each one starts before the other ends.
    # A vehicle that is late has no known return time, so it stays blocked.
    other = db.execute(
        "SELECT * FROM bookings WHERE vehicle_id = ? AND id != ?"
        " AND ((status IN ('Confirmed', 'Active') AND pickup_at < ? AND return_at > ?)"
        "      OR (status = 'Active' AND return_at < ?))"
        " ORDER BY pickup_at LIMIT 1",
        (vehicle["id"], ignore_booking, clock.stamp(back), clock.stamp(pickup), clock.stamp(clock.now())),
    ).fetchone()
    if other and other["status"] == "Active" and other["return_at"] < clock.stamp(clock.now()):
        return "This vehicle has not come back from its last rental yet."
    if other:
        return (f"This vehicle is already booked from {clock.show_time(other['pickup_at'])}"
                f" to {clock.show_time(other['return_at'])}.")
    return None


def refresh_status(db, vehicle_id, reason):
    """Work out a vehicle's status from its records and save it (FR-010, FR-027, SYS-08)."""
    row = db.execute(
        "SELECT status, out_of_service,"
        " EXISTS (SELECT 1 FROM bookings WHERE vehicle_id = v.id AND status = 'Active') AS rented,"
        " EXISTS (SELECT 1 FROM maintenance WHERE vehicle_id = v.id AND status = 'In progress') AS in_repair,"
        " EXISTS (SELECT 1 FROM bookings WHERE vehicle_id = v.id AND status = 'Confirmed') AS reserved"
        " FROM vehicles v WHERE id = ?", (vehicle_id,)).fetchone()
    status = ("Rented" if row["rented"]
              else "Under Maintenance" if row["in_repair"]
              else "Unavailable" if row["out_of_service"]
              else "Reserved" if row["reserved"]
              else "Available")
    if status != row["status"]:
        db.execute("UPDATE vehicles SET status = ? WHERE id = ?", (status, vehicle_id))
        log(db, "vehicle", vehicle_id, f"{row['status']} to {status}. {reason}")
    return status


def account(booking):
    """What a rental costs, what has been paid and what is still due (BRL-07).

    The deposit is refundable, so it is kept apart from the rental money.
    """
    extra = one("SELECT COALESCE(SUM(amount), 0) FROM charges WHERE booking_id = ?", booking["id"])[0]
    sums = one(
        "SELECT COALESCE(SUM(CASE kind WHEN 'Rental' THEN amount WHEN 'Rental refund' THEN -amount END), 0) AS paid,"
        " COALESCE(SUM(CASE kind WHEN 'Deposit' THEN amount WHEN 'Deposit refund' THEN -amount END), 0) AS held"
        " FROM payments WHERE booking_id = ? AND status = 'Successful'", booking["id"])
    rental = 0 if booking["status"] == "Cancelled" else booking["rental_fee"]
    total = rental + extra
    return {
        "rental": rental, "extra": extra, "total": total, "paid": sums["paid"],
        "balance": total - sums["paid"], "deposit": booking["deposit"], "held": sums["held"],
    }


def largest_payment(booking, kind):
    """The most that can be recorded now for each kind of payment."""
    money = account(booking)
    open_booking = booking["status"] in ("Confirmed", "Active")
    return max(0, {
        "Rental": money["balance"] if booking["status"] != "Requested" else 0,
        "Deposit": money["deposit"] - money["held"] if open_booking else 0,
        "Rental refund": -money["balance"],
        "Deposit refund": money["held"] if booking["status"] in ("Completed", "Cancelled") else 0,
    }[kind])
