import os

from flask import Flask, current_app, render_template, request, url_for
from flask_login import LoginManager
from flask_wtf.csrf import CSRFProtect

from config import Config
from models import Plan, User, db
from utils import due_amount, get_settings, inr, membership_state, paid_total, sync_membership_status

csrf = CSRFProtect()
login_manager = LoginManager()
login_manager.login_view = "auth.login"
login_manager.login_message = "Please log in to continue."
login_manager.login_message_category = "warning"

# Fallback plan cards, used only while the `plans` table is empty (before seed.py is run).
HOME_PLANS = [
    {"name": "Monthly", "duration_months": 1, "price": 1000, "color": "#F97316",
     "description": "Try FitZone with no long commitment.",
     "features": ["Full gym floor access", "Cardio and weight zones", "QR check-in at the desk"],
     "popular": False},
    {"name": "Quarterly", "duration_months": 3, "price": 2700, "color": "#FACC15",
     "description": "The sweet spot for building a routine.",
     "features": ["Everything in Monthly", "Personal workout plan", "Diet notes included", "Save Rs. 300"],
     "popular": True},
    {"name": "Half-yearly", "duration_months": 6, "price": 5000, "color": "#22C55E",
     "description": "Six months to see real change.",
     "features": ["Everything in Quarterly", "Progress check every month", "Save Rs. 1,000"],
     "popular": False},
    {"name": "Yearly", "duration_months": 12, "price": 9000, "color": "#EF4444",
     "description": "Best value for the committed.",
     "features": ["Everything in Half-yearly", "Priority renewal reminder", "Save Rs. 3,000"],
     "popular": False},
]

FACILITIES = [
    {"icon": "bi-lightning-charge-fill", "title": "Strength zone", "text": "Racks, free weights and machines for every level."},
    {"icon": "bi-heart-pulse-fill", "title": "Cardio floor", "text": "Treadmills, cycles and cross trainers."},
    {"icon": "bi-qr-code-scan", "title": "QR check-in", "text": "Show your phone at the desk. Done in a second."},
    {"icon": "bi-clipboard2-pulse-fill", "title": "Workout plans", "text": "Day-wise exercises and diet notes from your trainer."},
]


def create_app(instance_path=None, config=None):
    app = Flask(__name__, instance_path=instance_path, instance_relative_config=True)
    app.config.from_object(Config)
    if config:
        app.config.update(config)
    os.makedirs(app.instance_path, exist_ok=True)
    from instance_secret import load_instance_secret
    if not app.secret_key or app.secret_key == "fitzone-dev-secret-change-me":
        app.secret_key = load_instance_secret(app.instance_path, single_process=app.config.get("DEVICE_MODE", False))

    db.init_app(app)
    csrf.init_app(app)
    login_manager.init_app(app)

    @login_manager.user_loader
    def load_user(user_id):
        return db.session.get(User, int(user_id))

    # ---- blueprints (one per module)
    from routes.admin import bp as admin_bp
    from routes.attendance import bp as attendance_bp
    from routes.demo_payments import bp as demo_payments_bp
    from routes.fitness import bp as fitness_bp
    from routes.fitness_programs import bp as fitness_programs_bp
    from routes.auth import bp as auth_bp
    from google_signin import init_google
    from diet_images import PROGRAM_FOOD, food_photo_url
    init_google(app)
    from routes.member import bp as member_bp
    from routes.members import bp as members_bp
    from routes.payments import bp as payments_bp
    from routes.plans import bp as plans_bp
    from routes.reports import bp as reports_bp
    from routes.workouts import bp as workouts_bp
    for bp in (auth_bp, admin_bp, members_bp, plans_bp, payments_bp, demo_payments_bp, fitness_bp, fitness_programs_bp,
               attendance_bp, workouts_bp, member_bp, reports_bp):
        app.register_blueprint(bp)

    if app.config.get("DEVICE_MODE"):
        from mobile_routes import bp as mobile_bp, require_device_setup
        app.register_blueprint(mobile_bp)
        app.before_request(require_device_setup)

    # ---- template helpers
    from datetime import date
    app.jinja_env.filters["inr"] = inr
    app.jinja_env.globals.update(due_amount=due_amount, paid_total=paid_total,
        membership_state=membership_state, food_photo_url=food_photo_url,
        asset_url=asset_url)
    app.jinja_env.filters["dmy"] = lambda d: d.strftime("%d %b %Y") if d else "-"

    @app.context_processor
    def inject_globals():
        return {"today": date.today(), "gym": get_settings()}

    @app.before_request
    def refresh_statuses():
        if request.endpoint and request.endpoint not in (
            "static", "auth.captcha_image", "fitness_programs.food_photo", "mobile.setup",
            "mobile.member_photo", "mobile.backup",
        ):
            sync_membership_status()

    # ---- error pages
    @app.errorhandler(403)
    def forbidden(e):
        return render_template("errors/403.html"), 403

    @app.errorhandler(404)
    def not_found(e):
        return render_template("errors/404.html"), 404

    @app.errorhandler(413)
    def too_large(e):
        return render_template("errors/403.html", title="File too large",
                               message="The uploaded file is too large. Photos must be 2 MB or smaller."), 413

    # ---- home page
    @app.route("/")
    def home():
        from fitness_starters import public_programs
        db_plans = Plan.query.filter_by(is_active=True).order_by(Plan.duration_months).all()
        if db_plans:
            extras = {p["name"]: p["features"] for p in HOME_PLANS}
            plans = [{
                "name": p.name, "duration_months": p.duration_months, "price": int(p.price),
                "color": p.color or "#F97316", "description": p.description or "",
                "features": [feature for feature in extras.get(p.name, ["Full gym floor access", "QR check-in at the desk"])
                             if not feature.startswith("Save Rs.")],
                "popular": p.name == "Quarterly",
            } for p in db_plans]
        else:
            plans = HOME_PLANS
        return render_template("home.html", plans=plans, facilities=FACILITIES,
            fitness_programs=public_programs(), program_food=PROGRAM_FOOD)

    # Creates instance/fitzone.db (run seed.py to fill it with demo data).
    with app.app_context():
        db.create_all()
        from db_migrations import allow_members_without_mobile
        allow_members_without_mobile(db.engine)
        from fitness_service import initialize_fitness
        initialize_fitness()

    return app


def asset_url(path, cdn):
    if current_app.config.get("DEVICE_MODE"):
        return url_for("static", filename="vendor/" + path)
    return cdn
