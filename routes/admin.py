from datetime import timedelta
from decimal import Decimal

from flask import Blueprint, flash, redirect, render_template, request, url_for
from sqlalchemy import func

from decorators import admin_required
from models import Attendance, Payment, db
from utils import add_months, get_settings, member_rows
from datetime import date

bp = Blueprint("admin", __name__, url_prefix="/admin")


def _revenue(start, end_exclusive):
    total = (db.session.query(func.coalesce(func.sum(Payment.amount), 0))
             .filter(Payment.is_void.is_(False), Payment.paid_on >= start, Payment.paid_on < end_exclusive)
             .scalar())
    return Decimal(str(total))


@bp.route("")
@admin_required
def dashboard():
    t = date.today()
    rows = member_rows()
    expiring = sorted([r for r in rows if r["status"] == "expiring"], key=lambda r: r["membership"].end_date)
    expired = sorted([r for r in rows if r["status"] == "expired"], key=lambda r: r["membership"].end_date, reverse=True)
    active = [r for r in rows if r["status"] in ("active", "expiring")]

    month_start = t.replace(day=1)
    this_month = _revenue(month_start, t + timedelta(days=1))

    rev_labels, rev_values = [], []
    for i in range(5, -1, -1):
        m = add_months(month_start, -i)
        rev_labels.append(m.strftime("%b %Y"))
        rev_values.append(float(_revenue(m, add_months(m, 1))))

    start = t - timedelta(days=13)
    counts = {}
    for a in Attendance.query.filter(Attendance.date >= start, Attendance.date <= t).all():
        counts[a.date] = counts.get(a.date, 0) + 1
    days = [start + timedelta(days=i) for i in range(14)]
    att_labels = [d.strftime("%d %b") for d in days]
    att_values = [counts.get(d, 0) for d in days]

    recent = Payment.query.order_by(Payment.id.desc()).limit(8).all()
    return render_template(
        "admin/dashboard.html", total=len(rows), active_count=len(active),
        expiring=expiring, expired=expired,
        checkins_today=Attendance.query.filter_by(date=t).count(), this_month=this_month,
        rev_labels=rev_labels, rev_values=rev_values, att_labels=att_labels, att_values=att_values,
        recent=recent)


@bp.route("/settings", methods=["GET", "POST"])
@admin_required
def settings():
    s = get_settings()
    errors = {}
    if request.method == "POST":
        name = request.form.get("gym_name", "").strip()
        if not name:
            errors["gym_name"] = "Gym name is required."
        else:
            s.gym_name = name
            s.address = request.form.get("address", "").strip()
            s.phone = request.form.get("phone", "").strip()
            s.receipt_footer = request.form.get("receipt_footer", "").strip()
            db.session.commit()
            flash("Gym settings saved.", "success")
            return redirect(url_for("admin.settings"))
    return render_template("admin/settings.html", s=s, errors=errors)
