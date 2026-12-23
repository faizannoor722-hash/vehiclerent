"""Checks on everything a person types (SYS-05, NFR-14)."""
import re
from datetime import date, datetime


class Form:
    """Reads fields one by one and keeps a clear message for each problem."""

    def __init__(self, sent):
        self.sent = sent
        self.values = {}
        self.errors = {}

    @property
    def ok(self):
        return not self.errors

    def fail(self, name, message):
        self.errors.setdefault(name, message)

    def text(self, name, label, longest=80, shortest=1, required=True):
        value = " ".join(self.sent.get(name, "").split())
        self.values[name] = value
        if not value:
            if required:
                self.fail(name, f"Enter {label}.")
        elif len(value) < shortest:
            self.fail(name, f"Use at least {shortest} letters for {label}.")
        elif len(value) > longest:
            self.fail(name, f"Use {longest} letters or fewer for {label}.")
        return value

    def number(self, name, label, lowest=0, highest=10_000_000, required=True):
        raw = self.sent.get(name, "").strip().replace(",", "")
        self.values[name] = raw
        if not raw:
            if required:
                self.fail(name, f"Enter {label}.")
            return None
        if not re.fullmatch(r"-?[0-9]{1,12}", raw):
            self.fail(name, f"Enter {label} as a whole number.")
            return None
        value = int(raw)
        if value < lowest:
            self.fail(name, f"{label[0].upper()}{label[1:]} must be {lowest:,} or more.")
        elif value > highest:
            self.fail(name, f"{label[0].upper()}{label[1:]} must be {highest:,} or less.")
        self.values[name] = value
        return value

    def choice(self, name, label, options):
        value = self.sent.get(name, "")
        self.values[name] = value
        if value not in options:
            self.fail(name, f"Choose {label}.")
        return value

    def day(self, name, label):
        raw = self.sent.get(name, "").strip()
        self.values[name] = raw
        try:
            return date.fromisoformat(raw)
        except ValueError:
            self.fail(name, f"Enter {label}.")

    def moment(self, name, label):
        raw = self.sent.get(name, "").strip()
        self.values[name] = raw
        try:
            return datetime.strptime(raw[:16].replace(" ", "T"), "%Y-%m-%dT%H:%M")
        except ValueError:
            self.fail(name, f"Enter {label}.")

    def matching(self, name, label, pattern, example, clean=str, required=True):
        value = clean(self.sent.get(name, "").strip())
        self.values[name] = value
        if not value:
            if required:
                self.fail(name, f"Enter {label}.")
        elif not re.fullmatch(pattern, value):
            self.fail(name, f"Enter {label} like {example}.")
        return value


def customer_fields(form):
    """The same customer details are asked for in the office and on the website (FR-011)."""
    form.text("name", "the full name", 60, 3)
    form.matching("phone", "a mobile number", r"03[0-9]{9}", "03001234567",
                  lambda v: re.sub(r"[\s-]", "", v))
    form.matching("email", "an email address", r"[^@\s]+@[^@\s]+\.[^@\s]+", "name@example.com",
                  required=False)
    form.matching("cnic", "the CNIC", r"[0-9]{5}-[0-9]{7}-[0-9]", "35202-1234567-1", _cnic)
    form.text("licence_no", "the driving licence number", 25, 4)
    form.text("address", "the address", 120, required=False)
    return form.values


def _cnic(value):
    digits = re.sub(r"[\s-]", "", value)
    if re.fullmatch(r"[0-9]{13}", digits):
        return f"{digits[:5]}-{digits[5:12]}-{digits[12]}"
    return value


def password_field(form):
    value = form.sent.get("password", "")
    if len(value) < 8 or not re.search(r"[A-Za-z]", value) or not re.search(r"[0-9]", value):
        form.fail("password", "Use at least 8 characters with a letter and a number.")
    return value


def username_field(form):
    return form.matching("username", "a username", r"[a-z0-9._]{4,20}", "ali.khan (4 to 20 letters or numbers)",
                         str.lower)


def period_fields(form, start_from):
    """Pickup and return, checked together (FR-015)."""
    pickup = form.moment("pickup", "the pickup date and time")
    back = form.moment("back", "the return date and time")
    if pickup and start_from and pickup < start_from:
        form.fail("pickup", "Choose a pickup time that has not passed.")
    if pickup and back:
        if back <= pickup:
            form.fail("back", "The return must be after the pickup.")
        elif (back - pickup).days > 90:
            form.fail("back", "A booking can be 90 days or shorter.")
    return pickup, back
