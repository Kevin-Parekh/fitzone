"""Helper functions shared by routes and seed.py."""
import calendar
import os
import secrets
import uuid
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

from flask import current_app

from models import GymSetting, Membership, Payment, User, db


# ---------------------------------------------------------------- dates
def add_months(d, months):
    """Add (or subtract) whole months; clamps the day (31 Jan + 1 month = 28/29 Feb)."""
    total = d.year * 12 + (d.month - 1) + months
    year, month = divmod(total, 12)
    month += 1
    return date(year, month, min(d.day, calendar.monthrange(year, month)[1]))


def calc_end_date(start_date, duration_months):
    """BR01: end_date = start_date + duration_months - 1 day."""
    return add_months(start_date, duration_months) - timedelta(days=1)


def parse_date(value, default=None):
    try:
        return date.fromisoformat((value or "").strip())
    except ValueError:
        return default


def to_decimal(value):
    """Form text -> Decimal with 2 places, or None if invalid."""
    try:
        d = Decimal(str(value).strip())
    except InvalidOperation:
        return None
    return d.quantize(Decimal("0.01")) if d.is_finite() else None


def inr(value):
    if value is None:
        return "\u20b90"
    v = Decimal(str(value))
    return f"\u20b9{v:,.0f}" if v == v.to_integral_value() else f"\u20b9{v:,.2f}"


def generate_qr_token():
    return secrets.token_urlsafe(16)


# ---------------------------------------------------------- memberships
def sync_membership_status():
    """BR03: a membership whose end_date is in the past becomes 'expired'."""
    n = (Membership.query.filter(Membership.status == "active", Membership.end_date < date.today())
         .update({"status": "expired"}))
    if n:
        db.session.commit()


def current_membership(member_id, on=None):
    """Membership running today (BR04). None if the member cannot check in."""
    on = on or date.today()
    return (Membership.query
            .filter(Membership.member_id == member_id, Membership.status != "cancelled",
                    Membership.start_date <= on, Membership.end_date >= on)
            .order_by(Membership.end_date.desc()).first())


def latest_membership(member_id):
    return (Membership.query.filter(Membership.member_id == member_id, Membership.status != "cancelled")
            .order_by(Membership.end_date.desc()).first())


def membership_state(m, on=None):
    """none / active / expiring (BR07: end within 7 days) / expired."""
    on = on or date.today()
    if m is None:
        return "none"
    if m.end_date < on:
        return "expired"
    if m.end_date <= on + timedelta(days=7):
        return "expiring"
    return "active"


def days_left(m, on=None):
    on = on or date.today()
    return None if m is None else (m.end_date - on).days


def paid_total(m):
    return sum((p.amount for p in m.payments if not p.is_void), Decimal("0"))


def due_amount(m):
    """BR06: due = membership amount - sum of non-void payments."""
    return Decimal(m.amount) - paid_total(m)


def display_status(user, state):
    return user.status if user.status in ("pending", "inactive") else state


def member_rows():
    """One dict per member with latest membership, state and total due."""
    rows = []
    for u in User.query.filter_by(role="member").order_by(User.name).all():
        ms = [m for m in u.memberships if m.status != "cancelled"]
        m = max(ms, key=lambda x: x.end_date) if ms else None
        state = membership_state(m)
        rows.append({"user": u, "membership": m, "state": state,
                     "status": display_status(u, state), "days_left": days_left(m),
                     "due": sum((due_amount(x) for x in ms), Decimal("0"))})
    return rows


# ------------------------------------------------------------- payments
def next_receipt_no(paid_on):
    prefix = f"FZ-{paid_on.year}-"
    last = (Payment.query.filter(Payment.receipt_no.like(prefix + "%"))
            .order_by(Payment.receipt_no.desc()).first())
    n = int(last.receipt_no.rsplit("-", 1)[1]) + 1 if last else 1
    return f"{prefix}{n:04d}"


# ------------------------------------------------------------- settings
def get_settings():
    s = GymSetting.query.first()
    if not s:
        s = GymSetting(gym_name="FitZone Gym", address="", phone="",
                       receipt_footer="Thank you for training with FitZone.")
        db.session.add(s)
        db.session.commit()
    return s


# ---------------------------------------------------------- files / QR
def save_photo(file):
    """BR08: jpg / png up to 2 MB. Returns (filename, error_message)."""
    if not file or not file.filename:
        return None, None
    ext = file.filename.rsplit(".", 1)[-1].lower() if "." in file.filename else ""
    if ext not in current_app.config["ALLOWED_PHOTO_EXTENSIONS"]:
        return None, "Photo must be a JPG or PNG file."
    file.stream.seek(0, os.SEEK_END)
    size = file.stream.tell()
    file.stream.seek(0)
    if size > 2 * 1024 * 1024:
        return None, "Photo must be 2 MB or smaller."
    name = f"{uuid.uuid4().hex}.{'jpg' if ext == 'jpeg' else ext}"
    os.makedirs(current_app.config["UPLOAD_FOLDER"], exist_ok=True)
    file.save(os.path.join(current_app.config["UPLOAD_FOLDER"], name))
    return name, None


def qr_file(token):
    """Create static/qrcodes/<token>.png if missing and return its path."""
    import qrcode
    folder = current_app.config["QRCODE_FOLDER"]
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, f"{token}.png")
    if not os.path.exists(path):
        qrcode.make(token).save(path)
    return path


# ------------------------------------------------------------- calendar
def month_grid(year, month, marked):
    """Weeks (Mon first) of day dicts for the attendance calendar."""
    t = date.today()
    return [[{"date": d, "in_month": d.month == month, "present": d in marked,
              "future": d > t, "today": d == t}
             for d in week]
            for week in calendar.Calendar(firstweekday=0).monthdatescalendar(year, month)]
