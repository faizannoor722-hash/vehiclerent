"""Who can open which page, and protection for forms (FR-001, FR-002, NFR-04)."""
import functools
import hmac
import secrets

from flask import abort, flash, g, redirect, request, session, url_for

from .database import one


def load_user():
    """Look up the account on every request, so a deactivated account stops working at once."""
    g.user = None
    if "user_id" in session:
        g.user = one("SELECT * FROM users WHERE id = ? AND active = 1", session["user_id"])
        if g.user is None:
            session.clear()


def form_key():
    """A secret in each form. Another website cannot know it, so it cannot submit our forms."""
    if "form_key" not in session:
        session["form_key"] = secrets.token_urlsafe(24)
    return session["form_key"]


def check_form_key():
    if request.method == "POST":
        sent, known = request.form.get("form_key", ""), session.get("form_key", "")
        if not known or not hmac.compare_digest(sent.encode(), known.encode()):
            abort(400, "This form is out of date. Go back, refresh the page and try again.")


def allow(*roles):
    """Open a page only for these roles: @allow("owner", "staff")"""
    def wrap(page):
        @functools.wraps(page)
        def checked(*args, **kwargs):
            if g.user is None:
                flash("Sign in to open that page.", "problem")
                return redirect(url_for("accounts.login", next=request.path if request.method == "GET" else None))
            if g.user["role"] not in roles:
                abort(403, "Your account does not have permission to open this page.")
            return page(*args, **kwargs)
        return checked
    return wrap


office = allow("owner", "staff")
owner_only = allow("owner")
customer_only = allow("customer")
