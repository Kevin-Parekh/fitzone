from flask import Blueprint, flash, redirect, render_template, request, url_for

from decorators import admin_required
from models import Membership, Plan, db
from utils import to_decimal

bp = Blueprint("plans", __name__, url_prefix="/admin/plans")


@bp.route("/")
@admin_required
def list_plans():
    plans = Plan.query.order_by(Plan.duration_months).all()
    used = {p.id: Membership.query.filter_by(plan_id=p.id).count() for p in plans}
    return render_template("admin/plans.html", plans=plans, used=used)


def _save(plan):
    f = request.form
    errors = {}
    name = f.get("name", "").strip()
    if not name:
        errors["name"] = "Plan name is required."
    try:
        months = int(f.get("duration_months", ""))
        if months < 1:
            raise ValueError
    except ValueError:
        errors["duration_months"] = "Enter duration in whole months (1 or more)."
    price = to_decimal(f.get("price", ""))
    if price is None or price < 0:
        errors["price"] = "Enter a valid price."
    if errors:
        return errors
    if plan is None:
        plan = Plan()
        db.session.add(plan)
    plan.name, plan.duration_months, plan.price = name, months, price
    plan.description = f.get("description", "").strip()
    plan.color = f.get("color", "#F97316")
    plan.is_active = f.get("is_active") == "on"
    db.session.commit()
    return None


@bp.route("/new", methods=["GET", "POST"])
@admin_required
def new_plan():
    errors = {}
    if request.method == "POST":
        errors = _save(None)
        if not errors:
            flash("Plan added.", "success")
            return redirect(url_for("plans.list_plans"))
    return render_template("admin/plan_form.html", plan=None, errors=errors, v=request.form)


@bp.route("/<int:plan_id>/edit", methods=["GET", "POST"])
@admin_required
def edit_plan(plan_id):
    plan = db.get_or_404(Plan, plan_id)
    errors = {}
    if request.method == "POST":
        errors = _save(plan)
        if not errors:
            flash("Plan updated.", "success")
            return redirect(url_for("plans.list_plans"))
    return render_template("admin/plan_form.html", plan=plan, errors=errors, v=request.form)


@bp.route("/<int:plan_id>/delete", methods=["POST"])
@admin_required
def delete_plan(plan_id):
    plan = db.get_or_404(Plan, plan_id)
    if Membership.query.filter_by(plan_id=plan.id).count():
        plan.is_active = False
        db.session.commit()
        flash("This plan has memberships, so it was deactivated instead of deleted.", "warning")
    else:
        db.session.delete(plan)
        db.session.commit()
        flash("Plan deleted.", "success")
    return redirect(url_for("plans.list_plans"))
