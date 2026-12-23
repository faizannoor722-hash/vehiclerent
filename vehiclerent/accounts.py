"""Sign in, sign out, customer registration and employee accounts (FR-001 to FR-004)."""
import sqlite3

from flask import Blueprint, flash, g, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from . import clock
from .database import insert, many, one, saving, update
from .forms import Form, customer_fields, password_field, username_field
from .security import owner_only

pages = Blueprint("accounts", __name__)
NOBODY = generate_password_hash("no account has this password")


def _open_session(user_id):
    session.clear()
    session["user_id"] = user_id


def _first_page():
    return url_for("website.my_bookings" if g.user["role"] == "customer" else "dashboard.show")


@pages.route("/login", methods=["GET", "POST"])
def login():
    if g.user:
        return redirect(_first_page())
    form = Form(request.form)
    if request.method == "POST":
        name = form.text("username", "your username", 40).lower()
        password = form.sent.get("password", "")
        if not password:
            form.fail("password", "Enter your password.")
        if form.ok:
            user = one("SELECT * FROM users WHERE username = ?", name)
            # The check runs even with a wrong username, so timing does not reveal which names exist.
            right = check_password_hash(user["password_hash"] if user else NOBODY, password)
            if user and right and user["active"]:
                _open_session(user["id"])
                g.user = user
                return redirect(_safe_next(request.args.get("next")) or _first_page())
            form.fail("password", "This username and password do not match an active account.")
    return render_template("login.html", form=form), 200 if form.ok else 422


def _safe_next(path):
    """Only go back to a page on this website."""
    if path and path.startswith("/") and not path.startswith(("//", "/\\")):
        return path
    return None


@pages.post("/logout")
def logout():
    session.clear()
    flash("You are signed out.", "done")
    return redirect(url_for("accounts.login"))


@pages.route("/register", methods=["GET", "POST"])
def register():
    """A customer makes their own account."""
    if g.user:
        return redirect(_first_page())
    form = Form(request.form)
    if request.method == "POST":
        values = customer_fields(form)
        username = username_field(form)
        password = password_field(form)
        if form.ok:
            moment = clock.stamp(clock.now())
            try:
                with saving() as db:
                    customer_id = insert(db, "customers", created_at=moment, **{
                        k: values[k] for k in ("name", "phone", "email", "cnic", "licence_no", "address")})
                    user_id = insert(db, "users", username=username, full_name=values["name"],
                                     password_hash=generate_password_hash(password), role="customer",
                                     customer_id=customer_id, created_at=moment)
            except sqlite3.IntegrityError as error:
                field = str(error).rsplit(".", 1)[-1]
                form.fail(field, "This username is taken. Choose another." if field == "username" else
                          "This is already registered. Sign in, or ask the rental office for help.")
            else:
                _open_session(user_id)
                flash("Your account is ready.", "done")
                return redirect(_safe_next(request.args.get("next")) or url_for("website.home"))
    return render_template("register.html", form=form), 200 if form.ok else 422


# Employee accounts, for the owner only

@pages.get("/users")
@owner_only
def users():
    return render_template("users.html", users=many(
        "SELECT * FROM users WHERE role != 'customer' ORDER BY active DESC, role, full_name"))


@pages.route("/users/new", methods=["GET", "POST"])
@pages.route("/users/<int:user_id>", methods=["GET", "POST"])
@owner_only
def user_form(user_id=None):
    user = None
    if user_id is not None:
        user = one("SELECT * FROM users WHERE id = ? AND role != 'customer'", user_id)
        if user is None:
            return render_template("error.html", message="This account was not found."), 404
    form = Form(request.form)
    if request.method == "POST":
        full_name = form.text("full_name", "the full name", 60, 3)
        username = username_field(form)
        role = form.choice("role", "a role", ("owner", "staff"))
        active = 1 if request.form.get("active") or user is None else 0
        password = request.form.get("password", "")
        if user is None or password:
            password_field(form)
        if user and user["id"] == g.user["id"] and (role != "owner" or not active):
            form.fail("role", "You cannot remove your own owner access.")
        if form.ok:
            values = {"full_name": full_name, "username": username, "role": role, "active": active}
            if password:
                values["password_hash"] = generate_password_hash(password)
            try:
                with saving() as db:
                    if user:
                        update(db, "users", user["id"], **values)
                    else:
                        insert(db, "users", created_at=clock.stamp(clock.now()), **values)
            except sqlite3.IntegrityError:
                form.fail("username", "This username is taken. Choose another.")
            else:
                flash(f"{full_name}'s account is saved.", "done")
                return redirect(url_for("accounts.users"))
    else:
        form.values = dict(user) if user else {"role": "staff", "active": 1}
    return render_template("user_form.html", form=form, user=user), 200 if form.ok else 422
