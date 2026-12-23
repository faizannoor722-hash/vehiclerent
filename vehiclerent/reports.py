"""Revenue, expenses, profit or loss, and lists of records (FR-034, FR-041 to FR-045)."""
import csv
import io
from calendar import month_name
from datetime import timedelta

from flask import Blueprint, Response, render_template, request

from . import clock
from .database import many, one
from .security import owner_only

pages = Blueprint("reports", __name__)

# Revenue is rental money received, less rental money given back.
# Deposits are left out, because they are returned to the customer (BRL-08).
REVENUE = ("SELECT CAST(strftime('%m', paid_at) AS INTEGER) AS month,"
           " SUM(CASE kind WHEN 'Rental' THEN amount ELSE -amount END) AS total FROM payments"
           " WHERE status = 'Successful' AND kind IN ('Rental', 'Rental refund') AND strftime('%Y', paid_at) = ?"
           " GROUP BY month")
SPENT = ("SELECT CAST(strftime('%m', spent_on) AS INTEGER) AS month, SUM(amount) AS total FROM expenses"
         " WHERE strftime('%Y', spent_on) = ? GROUP BY month")


def month_totals(year):
    revenue = {r["month"]: r["total"] for r in many(REVENUE, f"{year:04d}")}
    spent = {r["month"]: r["total"] for r in many(SPENT, f"{year:04d}")}
    return [{"number": m, "name": month_name[m], "revenue": revenue.get(m, 0), "expenses": spent.get(m, 0),
             "profit": revenue.get(m, 0) - spent.get(m, 0)} for m in range(1, 13)]


def _years():
    first = one("SELECT MIN(y) FROM (SELECT strftime('%Y', MIN(paid_at)) AS y FROM payments"
                " UNION SELECT strftime('%Y', MIN(spent_on)) FROM expenses)")[0]
    return list(range(clock.today().year, int(first or clock.today().year) - 1, -1))


@pages.get("/reports")
@owner_only
def finance():
    years = _years()
    year = request.args.get("year", type=int)
    year = year if year in years else years[0]
    month = request.args.get("month", type=int)
    month = month if month in range(1, 13) else None
    months = month_totals(year)
    chosen = [m for m in months if month in (None, m["number"])]
    total = {k: sum(m[k] for m in chosen) for k in ("revenue", "expenses", "profit")}
    if request.args.get("as") == "csv":
        return _csv(f"vehiclerent-{year}{f'-{month:02d}' if month else ''}.csv", ["Month", "Revenue", "Expenses", "Profit or loss"],
                    [[f"{m['name']} {year}", m["revenue"], m["expenses"], m["profit"]] for m in chosen]
                    + [["Total", total["revenue"], total["expenses"], total["profit"]]])
    span = f"{year}-{month:02d}%" if month else f"{year}-%"
    return render_template(
        "reports.html", years=years, year=year, month=month, months=months, chosen=chosen, total=total,
        categories=many("SELECT category, SUM(amount) AS total FROM expenses WHERE spent_on LIKE ?"
                        " GROUP BY category ORDER BY total DESC", span),
        vehicles=many("SELECT v.reg_no, v.make, v.model,"
                      " COALESCE((SELECT SUM(CASE p.kind WHEN 'Rental' THEN p.amount ELSE -p.amount END) FROM payments p"
                      "  JOIN bookings b ON b.id = p.booking_id WHERE b.vehicle_id = v.id AND p.status = 'Successful'"
                      "  AND p.kind IN ('Rental', 'Rental refund') AND p.paid_at LIKE ?), 0) AS revenue,"
                      " COALESCE((SELECT SUM(amount) FROM expenses e WHERE e.vehicle_id = v.id AND e.spent_on LIKE ?), 0)"
                      " AS cost FROM vehicles v ORDER BY revenue DESC, v.reg_no", span, span),
        chart=_chart(months, month))


def _chart(months, chosen):
    """Positions for the bar chart. The page draws it as SVG."""
    top = max([1, *(m["revenue"] for m in months), *(m["expenses"] for m in months)])
    step = next(s for s in (n * 10 ** p for p in range(3, 12) for n in (1, 2, 5)) if s * 4 >= top)
    height = lambda amount: round(200 * max(0, amount) / (step * 4), 1)
    return {"lines": [{"y": 220 - 50 * n, "label": f"{step * n // 1000:,}k" if n else "0"} for n in range(5)],
            "bars": [{"x": 62 + 70 * i, "name": m["name"][:3], "revenue": height(m["revenue"]),
                      "expenses": height(m["expenses"]), "faded": chosen not in (None, m["number"]), "m": m}
                     for i, m in enumerate(months)]}


RECORDS = {
    "bookings": ("Bookings by pickup date", ["Reference", "Customer", "Vehicle", "Pickup", "Return", "Rental charge", "Status"],
                 "SELECT b.ref, c.name, v.reg_no, b.pickup_at, b.return_at, b.rental_fee, b.status FROM bookings b"
                 " JOIN customers c ON c.id = b.customer_id JOIN vehicles v ON v.id = b.vehicle_id"
                 " WHERE date(b.pickup_at) BETWEEN ? AND ? ORDER BY b.pickup_at"),
    "rentals": ("Rentals by handover date", ["Agreement", "Customer", "Vehicle", "Handed over", "Returned", "Distance (km)"],
                "SELECT a.ref, c.name, v.reg_no, a.out_at, COALESCE(a.in_at, 'Still out'), a.in_odometer - a.out_odometer"
                " FROM agreements a JOIN bookings b ON b.id = a.booking_id JOIN customers c ON c.id = b.customer_id"
                " JOIN vehicles v ON v.id = b.vehicle_id WHERE date(a.out_at) BETWEEN ? AND ? ORDER BY a.out_at"),
    "vehicles": ("Vehicle use by pickup date", ["Vehicle", "Make and model", "Status now", "Rentals", "Days rented"],
                 "SELECT v.reg_no, v.make || ' ' || v.model, v.status, COUNT(b.id), COALESCE(SUM(b.days), 0) FROM vehicles v"
                 " LEFT JOIN bookings b ON b.vehicle_id = v.id AND b.status IN ('Active', 'Completed')"
                 " AND date(b.pickup_at) BETWEEN ? AND ? GROUP BY v.id ORDER BY 5 DESC, v.reg_no"),
    "payments": ("Payments by date", ["Receipt", "Date", "Booking", "Customer", "For", "Method", "Amount", "Result"],
                 "SELECT COALESCE(p.receipt_no, ''), p.paid_at, b.ref, c.name, p.kind, p.method, p.amount, p.status FROM payments p"
                 " JOIN bookings b ON b.id = p.booking_id JOIN customers c ON c.id = b.customer_id"
                 " WHERE p.status != 'Waiting' AND date(p.paid_at) BETWEEN ? AND ? ORDER BY p.paid_at"),
    "maintenance": ("Maintenance by start date", ["Vehicle", "Type", "Work", "Workshop", "Start", "Status", "Cost"],
                    "SELECT v.reg_no, m.type, m.description, m.provider, m.starts_on, m.status, m.cost FROM maintenance m"
                    " JOIN vehicles v ON v.id = m.vehicle_id WHERE m.starts_on BETWEEN ? AND ? ORDER BY m.starts_on"),
}
MONEY = {"Rental charge", "Amount", "Cost"}
NUMBERS = MONEY | {"Distance (km)", "Rentals", "Days rented"}


@pages.get("/reports/records")
@owner_only
def records():
    kind = request.args.get("kind", "bookings")
    kind = kind if kind in RECORDS else "bookings"
    start = _day(request.args.get("from"), clock.today() - timedelta(days=30))
    end = _day(request.args.get("to"), clock.today() + timedelta(days=14))
    title, columns, sql = RECORDS[kind]
    rows = [tuple(r) for r in many(sql, start, end)]
    if request.args.get("as") == "csv":
        return _csv(f"vehiclerent-{kind}-{start}-to-{end}.csv", columns, rows)
    return render_template("records.html", kind=kind, kinds=RECORDS, title=title, columns=columns, rows=rows,
                           start=start, end=end, money=MONEY, numbers=NUMBERS)


def _day(text, otherwise):
    try:
        return str(clock.date.fromisoformat(text))
    except (TypeError, ValueError):
        return str(otherwise)


def _csv(filename, columns, rows):
    text = io.StringIO()
    writer = csv.writer(text)
    writer.writerow(columns)
    # A cell that starts with = + - or @ could run as a formula in Excel, so text cells get a quote mark first.
    writer.writerows([["'" + c if isinstance(c, str) and c[:1] in "=+-@" and c else c for c in row] for row in rows])
    return Response("\ufeff" + text.getvalue(), mimetype="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})
