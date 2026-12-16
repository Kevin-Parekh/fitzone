import re
from datetime import date, timedelta
from decimal import Decimal

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for

from decorators import admin_required
from models import Attendance, Membership, MemberProfile, Payment, Plan, User, db
from utils import (calc_end_date, due_amount, generate_qr_token, latest_membership, member_rows,
                   next_receipt_no, parse_date, save_photo, to_decimal)

bp = Blueprint("members", __name__, url_prefix="/admin/members")


def _member(user_id):
    u = db.get_or_404(User, user_id)
    if u.role != "member":
        abort(404)
    return u


@bp.route("/")
@admin_required
def list_members():
    q = request.args.get("q", "").strip().lower()
    status = request.args.get("status", "")
    rows = member_rows()
    if q:
        rows = [r for r in rows if q in r["user"].name.lower()
                or q in (r["user"].mobile or "") or q in (r["user"].email or "").lower()]
    if status:
        rows = [r for r in rows if r["status"] == status]
    return render_template("admin/members.html", rows=rows, q=q, status=status)


def _values(user):
    if request.method == "POST":
        return request.form
    if user is None:
        return {"status": "active", "gender": "Male"}
    p = user.profile
    return {"name": user.name, "mobile": user.mobile or "", "email": user.email or "", "status": user.status,
            "gender": p.gender or "", "dob": p.dob.isoformat() if p.dob else "",
            "address": p.address or "", "emergency_contact": p.emergency_contact or "",
            "height_cm": p.height_cm or "", "weight_kg": p.weight_kg or ""}


def _save(user):
    """Validate the form and save. Returns an errors dict (empty = saved)."""
    f = request.form
    errors = {}
    name, mobile = f.get("name", "").strip(), f.get("mobile", "").strip()
    if not name:
        errors["name"] = "Name is required."
    if not mobile and user is not None and user.mobile is None:
        mobile = None
    elif not re.fullmatch(r"\d{10}", mobile):
        errors["mobile"] = "Enter a 10 digit mobile number."
    else:
        other = User.query.filter_by(mobile=mobile).first()
        if other and (user is None or other.id != user.id):
            errors["mobile"] = "This mobile number is already registered."
    pw = f.get("password", "")
    if (user is None and len(pw) < 6) or (pw and len(pw) < 6):
        errors["password"] = "Password needs at least 6 characters."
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
    photo_name, photo_err = save_photo(request.files.get("photo"))
    if photo_err:
        errors["photo"] = photo_err
    if errors:
        return errors

    if user is None:
        user = User(role="member")
        db.session.add(user)
    user.name, user.mobile = name, mobile
    user.email = f.get("email", "").strip() or None
    user.status = f.get("status", "active") if f.get("status") in ("pending", "active", "inactive") else "active"
    if pw:
        user.set_password(pw)
    db.session.flush()
    p = user.profile
    if p is None:
        p = MemberProfile(user_id=user.id, qr_token=generate_qr_token())   # QR token for every member
        db.session.add(p)
    p.gender = f.get("gender") or None
    p.dob = dob
    p.address = f.get("address", "").strip() or None
    p.emergency_contact = f.get("emergency_contact", "").strip() or None
    p.height_cm, p.weight_kg = height, weight
    if photo_name:
        p.photo = photo_name
    db.session.commit()
    return {"saved_id": user.id}


@bp.route("/new", methods=["GET", "POST"])
@admin_required
def new_member():
    errors = {}
    if request.method == "POST":
        result = _save(None)
        if "saved_id" in result:
            flash("Member added. You can now assign a membership plan.", "success")
            return redirect(url_for("members.assign_membership", user_id=result["saved_id"]))
        errors = result
    return render_template("admin/member_form.html", user=None, errors=errors, v=_values(None))


@bp.route("/<int:user_id>/edit", methods=["GET", "POST"])
@admin_required
def edit_member(user_id):
    user = _member(user_id)
    errors = {}
    if request.method == "POST":
        result = _save(user)
        if "saved_id" in result:
            flash("Member updated.", "success")
            return redirect(url_for("members.detail", user_id=user.id))
        errors = result
    return render_template("admin/member_form.html", user=user, errors=errors, v=_values(user))


@bp.route("/<int:user_id>/activate", methods=["POST"])
@admin_required
def activate(user_id):
    user = _member(user_id)
    user.status = "active"
    db.session.commit()
    flash(f"{user.name} is now active.", "success")
    return redirect(request.referrer or url_for("members.list_members"))


@bp.route("/<int:user_id>")
@admin_required
def detail(user_id):
    user = _member(user_id)
    attendance = (Attendance.query.filter_by(member_id=user.id)
                  .order_by(Attendance.date.desc()).limit(30).all())
    month_start = date.today().replace(day=1)
    attended_month = Attendance.query.filter(Attendance.member_id == user.id,
                                             Attendance.date >= month_start).count()
    return render_template("admin/member_detail.html", user=user, attendance=attendance,
                           attended_month=attended_month)


@bp.route("/<int:user_id>/membership", methods=["GET", "POST"])
@admin_required
def assign_membership(user_id):
    user = _member(user_id)
    t = date.today()
    plans = Plan.query.filter_by(is_active=True).order_by(Plan.duration_months).all()
    latest = latest_membership(user.id)
    # BR02: renewal starts the day after the current end date if still active, else today
    default_start = latest.end_date + timedelta(days=1) if latest and latest.end_date >= t else t
    errors = {}
    v = {"start_date": default_start.isoformat(), "method": "cash"}
    if request.method == "POST":
        f = request.form
        v = f
        plan = db.session.get(Plan, f.get("plan_id", type=int)) if f.get("plan_id") else None
        start = parse_date(f.get("start_date"))
        amount = to_decimal(f.get("amount", ""))
        paid_now = to_decimal(f.get("paid_now") or "0")
        if plan is None:
            errors["plan_id"] = "Choose a plan."
        if start is None:
            errors["start_date"] = "Enter a valid start date."
        if amount is None or amount < 0:
            errors["amount"] = "Enter a valid amount."
        if paid_now is None or paid_now < 0:
            errors["paid_now"] = "Enter a valid amount."
        elif amount is not None and paid_now > amount:
            errors["paid_now"] = "Cannot pay more than the membership amount."
        if f.get("method") not in ("cash", "upi"):
            errors["method"] = "Choose cash or UPI."
        if not errors:
            end = calc_end_date(start, plan.duration_months)          # BR01
            m = Membership(member_id=user.id, plan_id=plan.id, start_date=start, end_date=end,
                           amount=amount, status="active" if end >= t else "expired")
            db.session.add(m)
            db.session.flush()
            receipt = None
            if paid_now and paid_now > 0:
                receipt = next_receipt_no(t)
                db.session.add(Payment(receipt_no=receipt, membership_id=m.id, amount=paid_now,
                                       method=f["method"], reference=f.get("reference", "").strip() or None,
                                       paid_on=t))
            if user.status == "pending":
                user.status = "active"
            db.session.commit()
            flash(f"Membership saved: {plan.name} from {start:%d %b %Y} to {end:%d %b %Y}.", "success")
            if receipt:
                return redirect(url_for("payments.receipt", receipt_no=receipt))
            return redirect(url_for("members.detail", user_id=user.id))
    return render_template("admin/membership_form.html", user=user, plans=plans, errors=errors, v=v,
                           default_start=default_start, latest=latest)
