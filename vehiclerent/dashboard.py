"""The first page for the office (FR-040, FR-045)."""
from datetime import datetime, time, timedelta

from flask import Blueprint, g, render_template

from . import clock
from .bookings import is_late
from .database import many
from .fleet import STATUSES
from .maintenance import WITH_VEHICLE, alert
from .reports import month_totals
from .security import office

pages = Blueprint("dashboard", __name__)
DAYS = 14


@pages.get("/dashboard")
@office
def show():
    today = clock.today()
    count = {row["status"]: row["n"] for row in many("SELECT status, COUNT(*) AS n FROM vehicles GROUP BY status")}
    out = many("SELECT b.*, c.name, c.phone, v.reg_no FROM bookings b JOIN customers c ON c.id = b.customer_id"
               " JOIN vehicles v ON v.id = b.vehicle_id WHERE b.status = 'Active' ORDER BY return_at")
    return render_template(
        "dashboard.html", today=today, counts=[(s, count.get(s, 0)) for s in STATUSES],
        late=[b for b in out if is_late(b)],
        due=[b for b in out if not is_late(b) and b["return_at"] < str(today + timedelta(days=3))],
        requests=many("SELECT b.*, c.name, v.reg_no, v.make, v.model FROM bookings b"
                      " JOIN customers c ON c.id = b.customer_id JOIN vehicles v ON v.id = b.vehicle_id"
                      " WHERE b.status = 'Requested' ORDER BY pickup_at"),
        pickups=many("SELECT b.*, c.name, v.reg_no FROM bookings b JOIN customers c ON c.id = b.customer_id"
                     " JOIN vehicles v ON v.id = b.vehicle_id WHERE b.status = 'Confirmed' AND date(pickup_at) <= ?"
                     " ORDER BY pickup_at", str(today + timedelta(days=1))),
        work=[(w, alert(w)) for w in many(WITH_VEHICLE + " WHERE m.status != 'Completed' ORDER BY starts_on")],
        month=month_totals(today.year)[today.month - 1] if g.user["role"] == "owner" else None,
        board=fleet_board(today))


def fleet_board(today):
    """Every vehicle against the next two weeks, so a free vehicle can be seen at a glance."""
    first = today - timedelta(days=2)
    start = datetime.combine(first, time())
    whole = timedelta(days=DAYS)

    def bar(kind, begins, ends, label, link):
        left, right = max(begins, start), min(ends, start + whole)
        if right <= left:
            return None
        return {"kind": kind, "label": label, "link": link, "left": round(100 * ((left - start) / whole), 2),
                "width": round(100 * ((right - left) / whole), 2)}

    rows = []
    for v in many("SELECT * FROM vehicles ORDER BY type, reg_no"):
        bars = []
        for b in many("SELECT b.*, c.name FROM bookings b JOIN customers c ON c.id = b.customer_id"
                      " WHERE vehicle_id = ? AND status IN ('Confirmed', 'Active', 'Completed')"
                      " AND return_at > ?", v["id"], clock.stamp(start)):
            late = is_late(b)
            ends = clock.now() if late else clock.read(b["return_at"])
            kind = "late" if late else {"Confirmed": "reserved", "Active": "rented", "Completed": "past"}[b["status"]]
            bars.append(bar(kind, clock.read(b["pickup_at"]), ends, b["name"], ("bookings.booking", {"booking_id": b["id"]})))
        for w in many("SELECT * FROM maintenance WHERE vehicle_id = ? AND status != 'Completed'", v["id"]):
            ends = datetime.fromisoformat(w["expected_end"])
            if w["status"] == "In progress":
                ends = max(ends, datetime.combine(today, time()))
            bars.append(bar("workshop", datetime.fromisoformat(w["starts_on"]), ends + timedelta(days=1), w["type"],
                            ("maintenance.work_form", {"work_id": w["id"]})))
        rows.append({"v": v, "bars": [b for b in bars if b]})
    return {"rows": rows, "days": [first + timedelta(days=n) for n in range(DAYS)],
            "now": round(100 * ((clock.now() - start) / whole), 2)}
