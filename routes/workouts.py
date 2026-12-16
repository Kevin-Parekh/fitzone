from flask import Blueprint, flash, redirect, render_template, request, url_for

from decorators import admin_required
from models import MemberProfile, User, WorkoutItem, WorkoutPlan, db

bp = Blueprint("workouts", __name__, url_prefix="/admin/workouts")

DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]
GOALS = ["weight loss", "muscle gain", "fitness"]
LEVELS = ["beginner", "intermediate", "advanced"]


@bp.route("/")
@admin_required
def list_workouts():
    plans = WorkoutPlan.query.order_by(WorkoutPlan.name).all()
    counts = {p.id: MemberProfile.query.filter_by(workout_plan_id=p.id).count() for p in plans}
    return render_template("admin/workouts.html", plans=plans, counts=counts)


def _save(plan):
    f = request.form
    errors = {}
    name = f.get("name", "").strip()
    if not name:
        errors["name"] = "Plan name is required."
    if f.get("goal") not in GOALS:
        errors["goal"] = "Choose a goal."
    if f.get("level") not in LEVELS:
        errors["level"] = "Choose a level."
    rows = []
    for day, ex, sets, reps in zip(f.getlist("day"), f.getlist("exercise"), f.getlist("sets"), f.getlist("reps")):
        ex = ex.strip()
        if not ex:
            continue                                   # blank rows are ignored
        if day not in DAYS:
            continue
        try:
            n_sets = int(sets) if sets.strip() else None
        except ValueError:
            errors["items"] = "Sets must be a whole number."
            n_sets = None
        rows.append((day, ex, n_sets, reps.strip()))
    if not rows and "items" not in errors:
        errors["items"] = "Add at least one exercise."
    if errors:
        return errors
    if plan is None:
        plan = WorkoutPlan()
        db.session.add(plan)
    plan.name, plan.goal, plan.level = name, f["goal"], f["level"]
    plan.diet_notes = f.get("diet_notes", "").strip()
    plan.items = [WorkoutItem(day=d, exercise=e, sets=s, reps=r) for d, e, s, r in rows]
    db.session.commit()
    return {}


def _form_rows(plan):
    if request.method == "POST":
        f = request.form
        return [{"day": d, "exercise": e, "sets": s, "reps": r}
                for d, e, s, r in zip(f.getlist("day"), f.getlist("exercise"), f.getlist("sets"), f.getlist("reps"))]
    if plan:
        return [{"day": i.day, "exercise": i.exercise, "sets": i.sets or "", "reps": i.reps or ""}
                for i in sorted(plan.items, key=lambda i: (DAYS.index(i.day) if i.day in DAYS else 9, i.id))]
    return [{"day": "Mon", "exercise": "", "sets": "", "reps": ""}]


@bp.route("/new", methods=["GET", "POST"])
@admin_required
def new_workout():
    errors = {}
    if request.method == "POST":
        errors = _save(None)
        if not errors:
            flash("Workout plan created.", "success")
            return redirect(url_for("workouts.list_workouts"))
    return render_template("admin/workout_form.html", plan=None, errors=errors, v=request.form,
                           rows=_form_rows(None), days=DAYS, goals=GOALS, levels=LEVELS)


@bp.route("/<int:plan_id>/edit", methods=["GET", "POST"])
@admin_required
def edit_workout(plan_id):
    plan = db.get_or_404(WorkoutPlan, plan_id)
    if plan.fitness_settings:
        return redirect(url_for("fitness.workout_form", plan_id=plan.id))
    errors = {}
    if request.method == "POST":
        errors = _save(plan)
        if not errors:
            flash("Workout plan updated.", "success")
            return redirect(url_for("workouts.list_workouts"))
    v = request.form if request.method == "POST" else {
        "name": plan.name, "goal": plan.goal, "level": plan.level, "diet_notes": plan.diet_notes or ""}
    return render_template("admin/workout_form.html", plan=plan, errors=errors, v=v,
                           rows=_form_rows(plan), days=DAYS, goals=GOALS, levels=LEVELS)


@bp.route("/<int:plan_id>/assign", methods=["GET", "POST"])
@admin_required
def assign_workout(plan_id):
    plan = db.get_or_404(WorkoutPlan, plan_id)
    if plan.fitness_settings:
        flash("Assign this day-wise plan from the member's Fitness workspace after recording an assessment.", "info")
        return redirect(url_for("fitness.dashboard"))
    members = User.query.filter_by(role="member").order_by(User.name).all()
    if request.method == "POST":
        chosen = set(request.form.getlist("member_ids", type=int))
        for u in members:
            if u.profile is None:
                continue
            if u.id in chosen:
                u.profile.workout_plan_id = plan.id
            elif u.profile.workout_plan_id == plan.id:
                u.profile.workout_plan_id = None
        db.session.commit()
        flash(f"'{plan.name}' assigned to {len(chosen)} member(s).", "success")
        return redirect(url_for("workouts.list_workouts"))
    return render_template("admin/workout_assign.html", plan=plan, members=members)


@bp.route("/<int:plan_id>/delete", methods=["POST"])
@admin_required
def delete_workout(plan_id):
    plan = db.get_or_404(WorkoutPlan, plan_id)
    if plan.fitness_settings:
        flash("This plan has a day-wise fitness schedule. Archive it from Fitness management to preserve its history.", "warning")
        return redirect(url_for("fitness.workouts"))
    MemberProfile.query.filter_by(workout_plan_id=plan.id).update({"workout_plan_id": None})
    db.session.delete(plan)
    db.session.commit()
    flash("Workout plan deleted.", "success")
    return redirect(url_for("workouts.list_workouts"))
