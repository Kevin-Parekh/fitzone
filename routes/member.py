from datetime import date, timedelta

from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user

from decorators import member_required
from models import Attendance, Membership, Payment, db
from utils import (current_membership, days_left, latest_membership, membership_state, month_grid,
                   parse_date, save_photo, to_decimal)

bp = Blueprint("member", __name__, url_prefix="/member")

DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]


def _marked(year, month):
    start = date(year, month, 1)
    end = (date(year + (month == 12), month % 12 + 1, 1)) - timedelta(days=1)
    rows = Attendance.query.filter(Attendance.member_id == current_user.id,
                                   Attendance.date >= start, Attendance.date <= end).all()
    return {r.date for r in rows}


@bp.route("")
@member_required
def dashboard():
    t = date.today()
    m = latest_membership(current_user.id)
    state = membership_state(m)
    left = days_left(m)
    pct = 0
    if m and left is not None and left >= 0:
        total = (m.end_date - m.start_date).days + 1
        pct = max(0, min(100, round(left / total * 100)))
    plan = current_user.profile.workout_plan if current_user.profile else None
    todays = [i for i in plan.items if i.day == t.strftime("%a")] if plan else []
    marked = _marked(t.year, t.month)
    payments = (Payment.query.join(Membership).filter(Membership.member_id == current_user.id)
                .order_by(Payment.id.desc()).limit(5).all())
    return render_template("member/dashboard.html", m=m, state=state, left=left, pct=pct, plan=plan,
                           todays=todays, weeks=month_grid(t.year, t.month, marked), attended=len(marked),
                           payments=payments)


@bp.route("/payments")
@member_required
def payments():
    ms = Membership.query.filter_by(member_id=current_user.id).order_by(Membership.start_date.desc()).all()
    return render_template("member/payments.html", memberships=ms)


@bp.route("/attendance")
@member_required
def attendance():
    t = date.today()
    sel = parse_date((request.args.get("month") or "") + "-01", t.replace(day=1))
    year, month = sel.year, sel.month
    prev_m = (sel - timedelta(days=1)).replace(day=1)
    next_m = (sel.replace(day=28) + timedelta(days=4)).replace(day=1)
    marked = _marked(year, month)
    return render_template("member/attendance.html", sel=sel, weeks=month_grid(year, month, marked),
                           count=len(marked), prev_m=prev_m, next_m=next_m, can_next=next_m <= t.replace(day=1))


@bp.route("/workout")
@member_required
def workout():
    plan = current_user.profile.workout_plan if current_user.profile else None
    by_day = {d: [] for d in DAYS}
    if plan:
        for i in plan.items:
            by_day.setdefault(i.day, []).append(i)
    return render_template("member/workout.html", plan=plan, by_day=by_day, days=DAYS,
                           today_day=date.today().strftime("%a"))


@bp.route("/profile", methods=["GET", "POST"])
@member_required
def profile():
    p = current_user.profile
    errors = {}
    if request.method == "POST":
        f = request.form
        name = f.get("name", "").strip()
        if not name:
            errors["name"] = "Name is required."
        dob = parse_date(f.get("dob"))
        if f.get("dob") and dob is None:
            errors["dob"] = "Enter a valid date."
        height = weight = None
        if f.get("height_cm", "").strip():
            height = to_decimal(f["height_cm"])
            if height is None or height <= 0:
                errors["height_cm"] = "Enter a valid height in cm."
        if f.get("weight_kg", "").strip():
            weight = to_decimal(f["weight_kg"])
            if weight is None or weight <= 0:
                errors["weight_kg"] = "Enter a valid weight in kg."
        photo, photo_err = save_photo(request.files.get("photo"))
        if photo_err:
            errors["photo"] = photo_err
        if not errors:
            current_user.name = name
            current_user.email = f.get("email", "").strip() or None
            p.gender = f.get("gender") or None
            p.dob, p.height_cm, p.weight_kg = dob, height, weight
            p.address = f.get("address", "").strip() or None
            p.emergency_contact = f.get("emergency_contact", "").strip() or None
            if photo:
                p.photo = photo
            db.session.commit()
            flash("Profile saved.", "success")
            return redirect(url_for("member.profile"))
        v = f
    else:
        v = {"name": current_user.name, "email": current_user.email or "", "gender": p.gender or "",
             "dob": p.dob.isoformat() if p.dob else "", "address": p.address or "",
             "emergency_contact": p.emergency_contact or "", "height_cm": p.height_cm or "",
             "weight_kg": p.weight_kg or ""}
    return render_template("member/profile.html", errors=errors, v=v, p=p)
