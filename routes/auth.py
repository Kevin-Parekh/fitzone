import re
from secrets import token_urlsafe
from time import time
from urllib.parse import urlsplit, urlunsplit

from flask import Blueprint, Response, current_app, flash, redirect, render_template, request, session, url_for
from flask_login import current_user, login_required, login_user, logout_user
from sqlalchemy.exc import IntegrityError

from auth_captcha import challenge_image, issue_challenge, verify_challenge
from google_signin import google_client
from models import GoogleIdentity, MemberProfile, User, db
from utils import generate_qr_token

bp = Blueprint("auth", __name__)


@bp.after_request
def private_account_pages(response):
    response.headers["Cache-Control"] = "no-store"
    return response


def home_for(user):
    if user.role == "trainer":
        return url_for("fitness.dashboard")
    return url_for("admin.dashboard") if user.role == "admin" else url_for("member.dashboard")


def normalize_mobile(value):
    """Accept a local Indian mobile with common spacing/country-code formats."""
    digits = re.sub(r"\D", "", value or "")
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    return digits if len(digits) == 10 else ""


def account_response(user):
    if user.status == "active":
        session.pop("google_profile", None)
        session.pop("captcha_binding", None)
        login_user(user)
        return redirect(home_for(user))
    if user.status == "pending":
        flash("Your registration is waiting for the gym admin to activate it.", "warning")
    else:
        flash("Your account is inactive. Please contact the gym desk.", "danger")
    return redirect(url_for("auth.login"))


def account_form(template, purpose, **values):
    return render_template(template, captcha_id=issue_challenge(purpose),
                           google_enabled=google_client() is not None, **values)


@bp.get("/auth/captcha/<challenge_id>.png")
def captcha_image(challenge_id):
    return Response(challenge_image(challenge_id), mimetype="image/png", headers={
        "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
    })


def canonical_google_start():
    callback = urlsplit(current_app.config["GOOGLE_REDIRECT_URI"])
    if request.host.lower() == callback.netloc.lower():
        return None
    return urlunsplit((callback.scheme, callback.netloc, url_for("auth.google_start"), "", ""))


@bp.route("/auth/google", methods=["GET", "POST"])
def google_start():
    if current_user.is_authenticated:
        return redirect(home_for(current_user))
    client = google_client()
    if client is None:
        flash("Google sign-in needs to be configured by the gym administrator.", "warning")
        return redirect(url_for("auth.login"))
    # Store OAuth state on the same host Google will return to.
    if target := canonical_google_start():
        return redirect(target)
    from authlib.integrations.base_client import OAuthError
    from requests import RequestException

    session.pop("google_profile", None)
    try:
        return client.authorize_redirect(current_app.config["GOOGLE_REDIRECT_URI"], prompt="select_account")
    except (OAuthError, RequestException, ValueError):
        flash("Google sign-in is temporarily unavailable. Please try again.", "danger")
        return redirect(url_for("auth.login"))


@bp.get("/auth/google/callback")
def google_callback():
    if current_user.is_authenticated:
        return redirect(home_for(current_user))
    client = google_client()
    if client is None:
        return redirect(url_for("auth.login"))
    from authlib.integrations.base_client import OAuthError
    from joserfc.errors import JoseError
    from requests import RequestException

    session.pop("google_profile", None)
    try:
        # Authlib verifies the callback state, PKCE flow and ID token claims.
        claims = client.authorize_access_token().get("userinfo")
        if not claims or claims.get("email_verified") is not True:
            raise ValueError("Verified email required")
        subject = claims.get("sub")
        email = claims.get("email")
        if not isinstance(subject, str) or not 0 < len(subject) <= 255:
            raise ValueError("Missing Google subject")
        if not isinstance(email, str) or "@" not in email or len(email) > 254:
            raise ValueError("Missing Google email")
    except (OAuthError, JoseError, RequestException, ValueError):
        flash("Google sign-in could not be verified. Please start again.", "danger")
        return redirect(url_for("auth.login"))
    return sign_in_google_member(subject, email, claims.get("name"))


def sign_in_google_member(subject, email, name):
    identity = db.session.get(GoogleIdentity, subject)
    if identity:
        return account_response(identity.user)

    # The verified Google subject, rather than a contact email, identifies the account.
    name = str(name or "").strip()[:150] or "FitZone member"
    user = User(name=name, email=email.lower(), mobile=None, role="member", status="active")
    user.set_password(token_urlsafe(48))
    user.profile = MemberProfile(qr_token=generate_qr_token())
    db.session.add(GoogleIdentity(subject=subject, user=user))
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        identity = db.session.get(GoogleIdentity, subject)
        if identity:
            return account_response(identity.user)
        flash("Your member account could not be created. Please try Google sign-in again.", "danger")
        return redirect(url_for("auth.login"))
    return account_response(user)


@bp.route("/auth/google/finish", methods=["GET", "POST"])
def google_finish():
    """Resume a Google session verified just before this upgrade."""
    if current_user.is_authenticated:
        return redirect(home_for(current_user))
    profile = session.pop("google_profile", None) if google_client() is not None else None
    if not profile or profile["expires"] <= time():
        return redirect(url_for("auth.google_start"))
    return sign_in_google_member(profile["subject"], profile["email"], profile.get("name"))


@bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(home_for(current_user))
    mobile = ""
    errors = {}
    if request.method == "POST":
        mobile = request.form.get("mobile", "").strip()
        if request.form.get("action") == "google":
            return redirect(url_for("auth.google_start"))
        if not current_app.config.get("DEVICE_MODE") and not verify_challenge("login"):
            errors["captcha"] = "Enter the new verification code and try again."
        else:
            normalized_mobile = normalize_mobile(mobile)
            user = User.query.filter_by(mobile=normalized_mobile).first() if normalized_mobile else None
            if user and user.check_password(request.form.get("password", "")):
                return account_response(user)
            flash("Wrong mobile number or password.", "danger")
    if current_app.config.get("DEVICE_MODE"):
        return render_template("auth/login.html", mobile=mobile, errors=errors)
    return account_form("auth/login.html", "login", mobile=mobile, errors=errors)


@bp.route("/logout")
@login_required
def logout():
    logout_user()
    flash("You are logged out.", "info")
    return redirect(url_for("home"))


@bp.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect(home_for(current_user))
    errors, v = {}, {}
    if request.method == "POST":
        v = {k: request.form.get(k, "").strip() for k in ("name", "mobile", "email")}
        if request.form.get("action") == "google":
            return redirect(url_for("auth.google_start"))
        if not current_app.config.get("DEVICE_MODE") and not verify_challenge("register"):
            errors["captcha"] = "Enter the new verification code and try again."
            return account_form("auth/register.html", "register", errors=errors, v=v)
        pw, pw2 = request.form.get("password", ""), request.form.get("confirm", "")
        if not v["name"] or len(v["name"]) > 150:
            errors["name"] = "Please enter your name."
        if not re.fullmatch(r"\d{10}", v["mobile"]):
            errors["mobile"] = "Enter a 10 digit mobile number."
        elif User.query.filter_by(mobile=v["mobile"]).first():
            errors["mobile"] = "This mobile number is already registered."
        if len(pw) < 6:
            errors["password"] = "Password needs at least 6 characters."
        elif pw != pw2:
            errors["confirm"] = "Passwords do not match."
        if not errors:
            user = User(name=v["name"], mobile=v["mobile"], email=v["email"] or None,
                        role="member", status="pending")
            user.set_password(pw)
            user.profile = MemberProfile(qr_token=generate_qr_token())
            db.session.add(user)
            try:
                db.session.commit()
            except IntegrityError:
                db.session.rollback()
                errors["mobile"] = "This mobile number is already registered."
            else:
                flash("Registration received. The gym admin will activate your account soon.", "success")
                return redirect(url_for("auth.login"))
    if current_app.config.get("DEVICE_MODE"):
        return render_template("auth/register.html", errors=errors, v=v)
    return account_form("auth/register.html", "register", errors=errors, v=v)


@bp.route("/change-password", methods=["GET", "POST"])
@login_required
def change_password():
    errors = {}
    if request.method == "POST":
        old, new, confirm = (request.form.get(k, "") for k in ("old", "new", "confirm"))
        if not current_user.check_password(old):
            errors["old"] = "Current password is wrong."
        if len(new) < 6:
            errors["new"] = "New password needs at least 6 characters."
        elif new != confirm:
            errors["confirm"] = "Passwords do not match."
        if not errors:
            current_user.set_password(new)
            db.session.commit()
            flash("Password changed.", "success")
            return redirect(home_for(current_user))
    return render_template("auth/change_password.html", errors=errors)
