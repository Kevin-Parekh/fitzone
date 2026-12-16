from datetime import date, datetime

from flask import Blueprint, abort, flash, redirect, render_template, request, send_file, url_for
from flask_login import current_user, login_required
from sqlalchemy.exc import IntegrityError

from decorators import admin_required
from models import Attendance, MemberProfile, User, db
from utils import current_membership, days_left, qr_file

bp = Blueprint("attendance", __name__)


def do_checkin(user, method):
    """Apply BR04 and BR05. Returns (flash category, message)."""
    t = date.today()
    if user.status != "active":
        return "danger", f"{user.name}: account is {user.status}. Ask the admin to activate it."
    m = current_membership(user.id)
    if m is None:                                                          # BR04
        return "danger", f"Membership expired: {user.name}. Please renew at the desk."
    if Attendance.query.filter_by(member_id=user.id, date=t).first():     # BR05
        return "warning", f"Already checked in today: {user.name}."
    db.session.add(Attendance(member_id=user.id, date=t,
                              check_in_time=datetime.now().strftime("%H:%M"), method=method))
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return "warning", f"Already checked in today: {user.name}."
    return "success", f"Welcome {user.name}! Check-in saved. {days_left(m)} days left on the plan."


@bp.route("/admin/checkin", methods=["GET", "POST"])
@admin_required
def checkin():
    if request.method == "POST":
        token = request.form.get("token", "").strip()
        member_id = request.form.get("member_id", type=int)
        if token:
            profile = MemberProfile.query.filter_by(qr_token=token).first()
            if profile is None:
                flash("Invalid QR token. Nobody has this code.", "danger")
            else:
                category, message = do_checkin(profile.user, "qr")
                flash(message, category)
        elif member_id:
            user = db.session.get(User, member_id)
            if user is None or user.role != "member":
                flash("Choose a member.", "danger")
            else:
                category, message = do_checkin(user, "manual")
                flash(message, category)
        else:
            flash("Enter or scan a QR token, or choose a member.", "danger")
        return redirect(url_for("attendance.checkin"))
    today_list = (Attendance.query.filter_by(date=date.today()).order_by(Attendance.id.desc()).all())
    members = User.query.filter_by(role="member", status="active").order_by(User.name).all()
    return render_template("admin/checkin.html", today_list=today_list, members=members)


@bp.route("/qr/<int:user_id>.png")
@login_required
def qr_image(user_id):
    if current_user.role != "admin" and current_user.id != user_id:
        abort(403)
    user = db.get_or_404(User, user_id)
    if user.profile is None or not user.profile.qr_token:
        abort(404)
    return send_file(qr_file(user.profile.qr_token), mimetype="image/png")
