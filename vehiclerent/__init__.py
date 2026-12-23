"""VehicleRent: a vehicle rental management system."""
import logging
import os
import secrets
from logging.handlers import RotatingFileHandler
from pathlib import Path

from flask import Flask, g, render_template, request
from werkzeug.exceptions import HTTPException

from . import (accounts, bookings, clock, customers, dashboard, database, expenses, fleet, maintenance,
               payments, rentals, reports, sample_data, security, website)

MODULES = (accounts, website, dashboard, fleet, customers, bookings, rentals, payments, expenses,
           maintenance, reports)


def create_app(settings=None):
    app = Flask(__name__, instance_path=str(Path(__file__).parent.parent / "instance"))
    os.makedirs(app.instance_path, exist_ok=True)
    app.config.update(
        DATABASE=str(Path(app.instance_path) / "vehiclerent.db"),
        SAMPLE_DATA=True,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.environ.get("VEHICLERENT_HTTPS") == "1",
        MAX_CONTENT_LENGTH=256 * 1024,
    )
    app.config.update(settings or {})
    app.secret_key = app.config.get("SECRET_KEY") or _saved_key(Path(app.instance_path) / "secret_key")

    app.teardown_appcontext(database.close_db)
    app.before_request(security.load_user)
    app.before_request(security.check_form_key)
    for module in MODULES:
        app.register_blueprint(module.pages)

    app.jinja_env.filters.update(
        rs=lambda amount: f"Rs {amount:,}" if amount >= 0 else f"-Rs {-amount:,}",
        date=lambda value: _together(clock.show_date(value)), time=lambda value: _together(clock.show_time(value)),
        field_time=lambda value: str(value or "").replace(" ", "T")[:16])
    app.jinja_env.globals.update(form_key=security.form_key)
    app.register_error_handler(Exception, _show_error)
    if not app.testing:
        _keep_error_log(app)

    with app.app_context():
        database.create_tables()
        if app.config["SAMPLE_DATA"] and database.one("SELECT COUNT(*) FROM users")[0] == 0:
            sample_data.fill()
    return app


def _together(text):
    """Keep a date on one line. A line may break only after the comma."""
    return text.replace(" ", "\u00a0").replace(",\u00a0", ", ")


def _saved_key(path):
    """Make a random key once and keep it out of the source code."""
    if not path.exists():
        path.write_text(secrets.token_hex(32))
    return path.read_text()


def _keep_error_log(app):
    handler = RotatingFileHandler(Path(app.instance_path) / "errors.log", maxBytes=500_000, backupCount=2)
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    handler.setLevel(logging.ERROR)
    app.logger.addHandler(handler)


def _show_error(error):
    """Explain the problem without showing technical details (NFR-14)."""
    code = error.code if isinstance(error, HTTPException) else 500
    if code < 400:
        return error  # a normal redirect
    message = {
        404: "This page or record was not found. It may have been removed.",
        405: "This page cannot be opened that way.",
        413: "The form was too large to save.",
    }.get(code)
    if code == 500:
        from flask import current_app
        current_app.logger.exception("Error on %s %s", request.method, request.path, exc_info=error)
        message = "Something went wrong and nothing was saved. Try again."
    g.setdefault("user", None)
    return render_template("error.html", message=message or error.description), code
