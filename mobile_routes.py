"""First-run setup and private data access for the on-device Flask app."""
from datetime import date
from pathlib import Path
import re
import sqlite3
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, send_file, send_from_directory, url_for
from flask_login import current_user, login_required, login_user
from sqlalchemy import text

from decorators import admin_required
from diet_images import food_photo_folder
from fitness_starters import install_starter_plans
from models import GymSetting, MemberProfile, User, db
from routes.auth import home_for, normalize_mobile

bp = Blueprint("mobile", __name__, url_prefix="/device")


def admin_exists():
    return db.session.query(User.id).filter_by(role="admin").first() is not None


def require_device_setup():
    if request.endpoint in ("static", "mobile.setup"):
        return
    if not admin_exists():
        return redirect(url_for("mobile.setup"), code=303)


@bp.get("/launch")
def launch():
    if current_user.is_authenticated:
        return redirect(home_for(current_user))
    return redirect(url_for("auth.login"))


@bp.route("/setup", methods=["GET", "POST"])
def setup():
    if admin_exists():
        return redirect(url_for("auth.login"))
    errors = {}
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        gym = request.form.get("gym_name", "").strip()
        mobile = normalize_mobile(request.form.get("mobile", ""))
        password = request.form.get("password", "")
        if not 1 <= len(name) <= 150:
            errors["name"] = "Enter your name."
        if not 1 <= len(gym) <= 150:
            errors["gym_name"] = "Enter a gym name."
        if not re.fullmatch(r"[0-9]{10}", mobile):
            errors["mobile"] = "Enter a 10-digit mobile number."
        if not 8 <= len(password) <= 128:
            errors["password"] = "Use 8 to 128 characters."
        elif password != request.form.get("confirm"):
            errors["confirm"] = "The passwords do not match."
        if not errors:
            db.session.execute(text("BEGIN IMMEDIATE"))
            if admin_exists():
                return redirect(url_for("auth.login"), code=303)
            if User.query.filter_by(mobile=mobile).first():
                errors["mobile"] = "This number already belongs to an account."
            else:
                settings = GymSetting.query.first()
                if settings is None:
                    settings = GymSetting(receipt_footer="Thank you for training with FitZone.")
                    db.session.add(settings)
                settings.gym_name = gym
                admin = User(name=name, mobile=mobile, role="admin", status="active")
                admin.set_password(password)
                db.session.add(admin)
                db.session.commit()
                login_user(admin)
                if request.form.get("starters"):
                    try:
                        install_starter_plans()
                    except Exception:
                        db.session.rollback()
                        current_app.logger.exception("Could not install the starter catalogue")
                        flash("Your account is ready. You can add the starter catalogue from Settings.", "warning")
                return redirect(url_for("admin.dashboard"), code=303)
    return render_template("mobile/setup.html", errors=errors)


@bp.post("/starter-plans")
@admin_required
def starter_plans():
    install_starter_plans()
    flash("Starter plans and fitness templates are available.", "success")
    return redirect(url_for("admin.settings"), code=303)


@bp.get("/member-photo/<filename>")
@login_required
def member_photo(filename):
    profile = MemberProfile.query.filter_by(photo=filename).first_or_404()
    if current_user.role != "admin" and profile.user_id != current_user.id:
        abort(403)
    response = send_from_directory(current_app.config["UPLOAD_FOLDER"], filename, max_age=0)
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@bp.get("/backup")
@admin_required
def backup():
    folders = {
        "members": Path(current_app.config["UPLOAD_FOLDER"]),
        "fitness_uploads": Path(current_app.instance_path) / "fitness_uploads",
        "food_photos": Path(food_photo_folder()),
    }
    with TemporaryDirectory(dir=current_app.instance_path) as work:
        snapshot = Path(work) / "fitzone.db"
        source = sqlite3.connect(db.engine.url.database)
        target = sqlite3.connect(snapshot)
        try:
            source.backup(target)
        finally:
            target.close()
            source.close()
        archive = Path(work) / "fitzone.zip"
        with ZipFile(archive, "w", compression=ZIP_DEFLATED) as bundle:
            bundle.write(snapshot, "fitzone.db")
            for folder, directory in folders.items():
                if directory.exists():
                    for photo in directory.iterdir():
                        if photo.is_file() and not photo.is_symlink():
                            bundle.write(photo, f"{folder}/{photo.name}")
        # The response owns an open descriptor, allowing the temporary files to be removed now.
        response = send_file(archive.open("rb"), mimetype="application/zip", as_attachment=True,
                             download_name=f"FitZone-backup-{date.today()}.zip")
        response.headers["Cache-Control"] = "no-store"
        return response
