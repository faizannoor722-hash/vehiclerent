"""Made-up records, so every page has something to show the first time the app starts."""
import random
from datetime import datetime, time, timedelta

from werkzeug.security import generate_password_hash

from . import clock
from .database import give_ref, insert, log, saving
from .rentals import TERMS
from .rules import refresh_status, rental_days

VEHICLES = [
    # number, make, model, year, type, seats, gearbox, colour, rate, deposit, odometer
    ("LEA-1042", "Suzuki", "Alto", 2022, "Hatchback", 4, "Automatic", "White", 5000, 10000, 41200),
    ("LEB-2217", "Suzuki", "Cultus", 2021, "Hatchback", 5, "Manual", "Silver", 5500, 10000, 58350),
    ("LED-3480", "Toyota", "Vitz", 2019, "Hatchback", 5, "Automatic", "Blue", 6500, 15000, 73900),
    ("LEE-4105", "Toyota", "Corolla", 2022, "Sedan", 5, "Automatic", "White", 9000, 20000, 49800),
    ("LEF-5521", "Honda", "City", 2021, "Sedan", 5, "Manual", "Grey", 8500, 20000, 62100),
    ("LEH-6093", "Honda", "Civic", 2023, "Sedan", 5, "Automatic", "Black", 14000, 30000, 28700),
    ("LEA-7316", "Toyota", "Yaris", 2022, "Sedan", 5, "Automatic", "Red", 8000, 20000, 45300),
    ("LEB-8244", "KIA", "Sportage", 2022, "SUV", 5, "Automatic", "Grey", 18000, 40000, 36500),
    ("LED-9150", "Toyota", "Fortuner", 2021, "SUV", 7, "Automatic", "White", 28000, 60000, 54200),
    ("LEF-1367", "Honda", "BR-V", 2020, "SUV", 7, "Automatic", "Silver", 12000, 25000, 69400),
    ("LES-2488", "Toyota", "Hiace", 2019, "Van", 13, "Manual", "White", 16000, 40000, 118600),
    ("LES-3019", "Suzuki", "Every", 2023, "Van", 7, "Manual", "White", 6500, 15000, 22900),
    ("LEJ-4672", "Toyota", "Hilux Revo", 2021, "Pickup", 5, "Automatic", "Black", 22000, 50000, 61700),
]
PEOPLE = ["Hamza Tariq", "Ayesha Siddiqui", "Bilal Hussain", "Sana Iqbal", "Omer Farooq", "Maryam Khalid",
          "Zain Abbas", "Hira Aslam", "Kamran Shah", "Nida Rehman", "Talha Mehmood", "Farah Javed"]
AREAS = ["Johar Town", "Model Town", "Gulberg", "DHA Phase 5", "Wapda Town", "Iqbal Town"]
WORK = [("Service", "Oil and filter change", 9500), ("Service", "Brake pads replaced", 16500),
        ("Repair", "Air conditioner gas and leak fixed", 14000), ("Inspection", "Yearly fitness check", 4500),
        ("Repair", "Front bumper repaired and painted", 27000), ("Service", "Wheel alignment and balancing", 5200)]
SHOPS = ["Ferozepur Road Autos", "Jail Road Motors", "City Car Care"]
ACCOUNTS = [("owner", "Rental Owner", "Owner@123", "owner"), ("staff", "Rental Staff", "Staff@123", "staff")]
CUSTOMER_LOGIN = ("customer", "Customer@123")


def fill():
    pick = random.Random(282)  # the same sample data every time
    now = clock.now()
    today = datetime.combine(now.date(), time())
    with saving() as db:
        start = today - timedelta(days=270)
        for username, name, password, role in ACCOUNTS:
            insert(db, "users", username=username, full_name=name, role=role, created_at=clock.stamp(start),
                   password_hash=generate_password_hash(password))
        people = [insert(db, "customers", name=name, phone=f"0300{n:07d}", email=f"{name.split()[0].lower()}@example.com",
                         cnic=f"35202-{n:07d}-1", licence_no=f"LHR-{2200 + n * 37}", address=f"{AREAS[n % 6]}, Lahore",
                         created_at=clock.stamp(start + timedelta(days=n * 9))) for n, name in enumerate(PEOPLE, 1)]
        insert(db, "users", username=CUSTOMER_LOGIN[0], full_name=PEOPLE[0], role="customer", customer_id=people[0],
               password_hash=generate_password_hash(CUSTOMER_LOGIN[1]), created_at=clock.stamp(start))
        cars = {}
        for reg, make, model, year, kind, seats, gearbox, colour, rate, deposit, odometer in VEHICLES:
            cars[reg] = dict(rate=rate, deposit=deposit, odometer=odometer, id=insert(
                db, "vehicles", reg_no=reg, make=make, model=model, year=year, type=kind, seats=seats, gearbox=gearbox,
                colour=colour, daily_rate=rate, deposit=deposit, odometer=odometer, created_at=clock.stamp(start)))

        _past(db, pick, cars, people, start, today)
        _present(db, cars, people, today, now)
        _running_costs(db, pick, start, today)
        for car in cars.values():
            refresh_status(db, car["id"], "Sample data added.")


def _book(db, car, customer, pickup, back, status, made=None, note=""):
    days = rental_days(pickup, back)
    booking = insert(db, "bookings", customer_id=customer, vehicle_id=car["id"], pickup_at=clock.stamp(pickup),
                     return_at=clock.stamp(back), days=days, daily_rate=car["rate"], rental_fee=days * car["rate"],
                     deposit=car["deposit"], status=status, note=note,
                     created_at=clock.stamp(made or pickup - timedelta(days=2)))
    give_ref(db, "bookings", booking, "BK")
    return booking, days * car["rate"]


def _pay(db, booking, kind, amount, method, when):
    payment = insert(db, "payments", booking_id=booking, kind=kind, amount=amount, method=method, status="Successful",
                     reference="" if method == "Cash" else f"TRX{booking:04d}{amount % 997:03d}",
                     paid_at=clock.stamp(when), taken_by=2)
    give_ref(db, "payments", payment, "RC", "receipt_no")


def _agree(db, booking, car, made, out_at=None):
    agreement = insert(db, "agreements", booking_id=booking, terms=TERMS, created_at=clock.stamp(made),
                       **(dict(out_at=clock.stamp(out_at), out_odometer=car["odometer"], out_fuel="Full",
                               out_notes="Clean, no new marks") if out_at else {}))
    give_ref(db, "agreements", agreement, "RA")
    return agreement


def _past(db, pick, cars, people, start, today):
    """Finished rentals and repairs over the last nine months."""
    jobs = []
    for car in cars.values():
        day = start + timedelta(days=pick.randint(0, 12))
        while day < today - timedelta(days=9):
            length = pick.choice([1, 2, 2, 3, 3, 4, 5, 7])
            pickup = day + timedelta(hours=pick.choice([9, 10, 11, 14]))
            jobs.append((pickup, pickup + timedelta(days=length), car, pick.choice(people)))
            day += timedelta(days=length + pick.randint(2, 13))
    for pickup, back, car, customer in sorted(jobs, key=lambda job: job[0]):
        booking, fee = _book(db, car, customer, pickup, back, "Completed")
        agreement = _agree(db, booking, car, pickup - timedelta(days=1), pickup)
        _pay(db, booking, "Deposit", car["deposit"], "Cash", pickup)
        _pay(db, booking, "Rental", fee, pick.choice(["Cash", "Cash", "Bank transfer", "Card"]), pickup)
        car["odometer"] += pick.randint(60, 220) * rental_days(pickup, back)
        db.execute("UPDATE agreements SET in_at = ?, in_odometer = ?, in_fuel = 'Full', in_notes = 'Returned in good condition'"
                   " WHERE id = ?", (clock.stamp(back), car["odometer"], agreement))
        db.execute("UPDATE vehicles SET odometer = ? WHERE id = ?", (car["odometer"], car["id"]))
        if pick.random() < 0.07:
            amount = pick.choice([2000, 3500, 6000])
            insert(db, "charges", booking_id=booking, kind="Damage", amount=amount, reason="Scratch on the rear door",
                   created_at=clock.stamp(back))
            _pay(db, booking, "Rental", amount, "Cash", back)
        _pay(db, booking, "Deposit refund", car["deposit"], "Cash", back)
        if pick.random() < 0.13:
            kind, words, cost = pick.choice(WORK)
            done = str((back + timedelta(days=1)).date())
            work = insert(db, "maintenance", vehicle_id=car["id"], type=kind, description=words, provider=pick.choice(SHOPS),
                          starts_on=done, expected_end=done, cost=cost, status="Completed", completed_on=done,
                          work_done=words, created_at=clock.stamp(back))
            insert(db, "expenses", spent_on=done, category="Maintenance", description=f"{kind}: {words}", amount=cost,
                   vehicle_id=car["id"], maintenance_id=work, created_at=clock.stamp(back))


def _present(db, cars, people, today, now):
    """What is happening now: vehicles out, one late, one in the workshop, and new requests."""
    day, hour = lambda n: today + timedelta(days=n), lambda h: timedelta(hours=h)
    for reg, who, begins, ends, paid in (("LEE-4105", 1, -3, 1, 1), ("LEB-8244", 4, -4, -1, .5), ("LES-2488", 6, -2, 4, 1)):
        car = cars[reg]
        booking, fee = _book(db, car, people[who], day(begins) + hour(10), day(ends) + hour(10), "Active")
        _agree(db, booking, car, day(begins) + hour(9), day(begins) + hour(10))
        _pay(db, booking, "Deposit", car["deposit"], "Cash", day(begins) + hour(10))
        _pay(db, booking, "Rental", int(fee * paid), "Bank transfer", day(begins) + hour(10))
        log(db, "booking", booking, "Vehicle handed over")
    for reg, who, begins, ends, agreed in (("LEA-1042", 2, 1, 4, True), ("LEF-5521", 7, 4, 7, False), ("LED-9150", 8, 6, 9, False)):
        booking, fee = _book(db, cars[reg], people[who], day(begins) + hour(10), day(ends) + hour(10), "Confirmed", now)
        if agreed:
            _agree(db, booking, cars[reg], now)
            _pay(db, booking, "Rental", fee, "Cash", now)
        log(db, "booking", booking, "Confirmed")
    for reg, who, begins, ends, note in (("LEA-7316", 0, 2, 5, "Need it for a family wedding"), ("LES-3019", 9, 3, 4, ""),
                                         ("LEE-4105", 10, 0, 3, "Pickup in the evening")):
        booking, _ = _book(db, cars[reg], people[who], day(begins) + hour(18 if begins == 0 else 11), day(ends) + hour(11),
                           "Requested", now, note)
        log(db, "booking", booking, "Requested by the customer")

    for reg, kind, words, shop, begins, ends, cost, status in (
            ("LEB-2217", "Repair", "Clutch plate replacement", SHOPS[0], -1, 1, 32000, "In progress"),
            ("LEF-1367", "Service", "Oil and filter change", SHOPS[1], -1, -1, 9500, "Scheduled"),
            ("LEH-6093", "Inspection", "Yearly fitness check", SHOPS[2], 5, 5, None, "Scheduled")):
        insert(db, "maintenance", vehicle_id=cars[reg]["id"], type=kind, description=words, provider=shop, cost=cost,
               starts_on=str(day(begins).date()), expected_end=str(day(ends).date()), status=status, created_at=clock.stamp(now))
    db.execute("UPDATE vehicles SET out_of_service = 1 WHERE id = ?", (cars["LEJ-4672"]["id"],))


def _running_costs(db, pick, start, today):
    """Rent, salaries, fuel and yearly insurance."""
    month = start.replace(day=1)
    while month <= today:
        for day, category, words, amount in ((1, "Office rent", "Office rent", 95000), (1, "Salaries", "Staff salaries", 260000),
                                             (12, "Fuel", "Fuel for pickups and washing", pick.randrange(18000, 42000, 500)),
                                             (20, "Cleaning", "Car wash supplies", pick.randrange(6000, 14000, 500))):
            spent = month.replace(day=day)
            if start <= spent <= today:
                insert(db, "expenses", spent_on=str(spent.date()), category=category, description=words, amount=amount,
                       created_at=clock.stamp(spent))
        month = (month + timedelta(days=32)).replace(day=1)
    renewal = (start + timedelta(days=100)).replace(day=15)
    insert(db, "expenses", spent_on=str(renewal.date()), category="Insurance", description="Fleet insurance for one year",
           amount=1150000, created_at=clock.stamp(renewal))
