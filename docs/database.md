# Database and business rules

The app uses SQLite. All data is in one file, `instance/vehiclerent.db`. The tables are defined in `vehiclerent/schema.sql`.

| Table | One row is | Linked to |
| --- | --- | --- |
| users | A person who can sign in | customers, for a customer account |
| vehicles | A vehicle with its rate, deposit, odometer and status | |
| customers | A person who rents | |
| bookings | A request or booking for one vehicle and one customer | customers, vehicles |
| agreements | The agreement of one booking, with handover and return | bookings |
| charges | A late, damage or other charge | bookings |
| payments | A payment, deposit or refund | bookings, users |
| maintenance | One service, repair or inspection | vehicles |
| expenses | A business cost | vehicles, maintenance |
| history | A dated note of a change to a vehicle or booking | users |

## Is a vehicle free?

`why_not_available()` in `rules.py` answers this for the customer search, new bookings, changes and confirmations.

1. A vehicle that is not in service is never free.
2. Maintenance in progress blocks every date until it is completed. Scheduled maintenance blocks only its own dates.
3. Two bookings overlap when each one starts before the other ends: `pickup_at < other return` and `return_at > other pickup`.
4. A vehicle that is late has no known return time, so it is not free.

The check and the save happen inside `BEGIN IMMEDIATE`, so only one person can confirm at a time. A test confirms 20 requests for the same vehicle at the same moment, and only one is accepted.

## Money

- Rental days: each 24 hours that starts counts as one day.
- Rental charge: days × the daily rate. A booking keeps its agreed rate if the vehicle's rate changes later.
- Balance: rental charge + extra charges − rental payments.
- The deposit is refundable, so it is kept apart from the balance and is not revenue.
- Profit or loss: rental revenue received − expenses, in the chosen period.
- The cost of completed maintenance becomes an expense automatically, once.

## Booking and vehicle status

| Event | Booking | Vehicle |
| --- | --- | --- |
| Customer sends a request | Requested | No change |
| Staff confirm | Confirmed | Reserved |
| Handover | Active | Rented |
| Return, vehicle is fine | Completed | Available, or Reserved if it has another booking |
| Return, needs repair | Completed | Under Maintenance |
| Cancel | Cancelled | Available, if nothing else blocks it |

## Checks on forms

| Field | Rule |
| --- | --- |
| Registration number | Required, unique, like LEA-1234 |
| Daily rate and deposit | Whole rupees, 0 or more |
| Mobile number | 11 digits starting with 03, unique |
| CNIC | 13 digits, unique |
| Pickup and return | Return after pickup, pickup not in the past, 90 days or shorter |
| Odometer | Never lower than the last reading |
| Payment | Not more than what is due |
| Extra charge | Needs a reason |
| Password | At least 8 characters with a letter and a number, saved only as a hash |
