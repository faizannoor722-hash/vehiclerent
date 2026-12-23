# VehicleRent

A web-based system for a vehicle rental business: vehicles, bookings, agreements, payments, maintenance and reports. It is our project for Software Requirements Engineering (SE282), University of Management and Technology.

![Dashboard](docs/mock-screens/09-dashboard.png)

## What it does

| Who | What they can do | User stories |
| --- | --- | --- |
| Customer | Search free vehicles for their dates, ask for a booking, see it, pay and get a receipt | VF-05, RB-01, RB-04, RB-07, PE-03, PE-04 |
| Rental staff | Customers, bookings, agreements, handover, return, payments, expenses, maintenance | CM, RB, RR, PE, VM |
| Business owner | Everything staff can do, and vehicles, rates, staff accounts and reports | UA, VF, DR |

A test page takes the place of the payment provider, so no card is needed and no money moves (`payments.py`). Email and SMS are not used in this version.

## Run it

You need Python 3.9 or newer.

```
python -m venv .venv
.venv\Scripts\activate          (Windows)
source .venv/bin/activate       (Mac or Linux)
pip install -r requirements.txt
python run.py
```

Open http://127.0.0.1:5050. Sample records are made the first time.

| Demo account | Username | Password |
| --- | --- | --- |
| Business owner | owner | Owner@123 |
| Rental staff | staff | Staff@123 |
| Customer | customer | Customer@123 |

The people, vehicles, prices and accounts are made up, for a copy on your own computer only. To start again, stop the app and delete the `instance` folder.

| Task | Command |
| --- | --- |
| Run the 94 tests | `python -m pytest` |
| Back up the database | `python manage.py backup` |
| Restore a backup | `python manage.py restore backups/<file>` |

## Where things are

```
run.py                 starts the app
manage.py              backup and restore
vehiclerent/
  rules.py             the business rules: free dates, rental days, balance, status
  website.py           customer pages
  dashboard.py         the first office page and the fleet board
  fleet.py             vehicles
  customers.py         customers and rental history
  bookings.py          make, confirm, change and cancel
  rentals.py           agreement, handover and return
  payments.py          payments, receipts and online payment
  expenses.py          business expenses
  maintenance.py       servicing and repair
  reports.py           revenue, profit and lists of records
  accounts.py          sign in, registration and staff accounts
  forms.py             checks on everything that is typed
  security.py          roles and form protection
  database.py          connection, saving, backup
  schema.sql           the tables
  sample_data.py       made-up records
  templates/, static/  pages, style and font
tests/                 test_rules.py, test_office.py, test_access.py
docs/                  SRS, mock screens, database notes, Jira backlog, how we work
```

## Project links

| Tool | Link |
| --- | --- |
| Figma mock screens | [VehicleRent mock screens](https://www.figma.com/design/j3k3NNfmnBc0Omgoho5QuU/VehicleRent-mock-screens) |
| Figma prototype to click through | [Start from Find a vehicle](https://www.figma.com/proto/j3k3NNfmnBc0Omgoho5QuU/VehicleRent-mock-screens?node-id=1-48&starting-point-node-id=1%3A48&scaling=scale-down-width&content-scaling=fixed&page-id=0%3A1&hide-ui=1) |
| Jira board | [VehicleRent (VR)](https://faizannoor.atlassian.net/jira/software/projects/VR/boards/1) |
| Slack workspace | [vehiclerentworkspace.slack.com](https://vehiclerentworkspace.slack.com) |

## Documents

- [Software requirements specification, version 1.1](docs/VehicleRent_SRS_v1.1.docx)
- [Mock screens](docs/mock-screens/README.md)
- [Database and business rules](docs/database.md)
- [Backlog for Jira](docs/jira-backlog.csv)
- [How we work](docs/how-we-work.md)

## Team

| Name | Student ID |
| --- | --- |
| Faizan Noor | S2025065060 |
| Faheem Ali | S2025065070 |
| Usman Ahmad | S2025065058 |

Instructor: Ateeqa Naseer

The Overpass font is used under the SIL Open Font License.
