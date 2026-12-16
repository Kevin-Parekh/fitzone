"""Shared rules for the Diet & Fitness module; no generated medical prescriptions."""
import io
import math
import os
import re
import uuid
from datetime import date, timedelta
from functools import wraps
from urllib.parse import urlparse

from flask import abort, current_app
from flask_login import current_user, login_required
from PIL import Image, UnidentifiedImageError
from models import (db, User, Attendance, FitnessCategory, DietCategory, ExerciseCategory,
    TrainerAccess, TrainerMember, FoodItem, DietPlan, Exercise, WorkoutPlanSettings,
    FitnessAssessment, MemberFitnessPlan, DailyFitnessLog, MonthlyProgress)

DURATIONS = (7, 15, 30)
PREFERENCES = {"vegetarian": "Vegetarian", "non_vegetarian": "Non-Vegetarian", "vegan": "Vegan"}
LEVELS = ("beginner", "intermediate", "advanced")
ACTIVITY_LEVELS = ("sedentary", "light", "moderate", "very_active")
UNITS = ("grams", "millilitres", "pieces", "cups", "tablespoons", "teaspoons")
MEALS = ("Early Morning", "Breakfast", "Mid-Morning Snack", "Lunch", "Evening Snack",
         "Pre-Workout Meal", "Post-Workout Meal", "Dinner")
MEASURES = ("height_cm", "weight_kg", "target_weight", "chest", "waist", "hip", "arm", "body_fat")
MEASURE_LABELS = {"height_cm": "Height (cm)", "weight_kg": "Weight (kg)", "target_weight": "Target weight (kg)",
                  "chest": "Chest (in)", "waist": "Waist (in)", "hip": "Hip (in)", "arm": "Arm (in)",
                  "body_fat": "Body fat (%)", "bmi": "BMI"}
DEFAULT_GOALS = ("Weight Loss", "Weight Gain", "Muscle Building", "General Fitness", "Strength Training")
DEFAULT_EXERCISE_CATEGORIES = ("Chest", "Back", "Shoulder", "Biceps", "Triceps", "Legs", "Abs",
                               "Cardio", "Full Body", "Stretching", "Recovery")


def initialize_fitness():
    for model, names in ((FitnessCategory, DEFAULT_GOALS), (ExerciseCategory, DEFAULT_EXERCISE_CATEGORIES)):
        for name in names:
            if not model.query.filter_by(name=name).first():
                db.session.add(model(name=name))
    for key, name in PREFERENCES.items():
        if not DietCategory.query.filter_by(name=name).first():
            db.session.add(DietCategory(name=name, preference=key))
    db.session.commit()


def staff_required(function):
    @wraps(function)
    @login_required
    def wrapper(*args, **kwargs):
        if current_user.role not in ("admin", "trainer") or current_user.status != "active":
            abort(403)
        return function(*args, **kwargs)
    return wrapper


def can(permission):
    if current_user.role == "admin":
        return True
    access = db.session.get(TrainerAccess, current_user.id) if current_user.role == "trainer" else None
    return bool(access and getattr(access, permission, False))


def staff_members():
    query = User.query.filter_by(role="member")
    if current_user.role == "trainer":
        query = query.join(TrainerMember, TrainerMember.member_id == User.id).filter(TrainerMember.trainer_id == current_user.id)
    return query.order_by(User.name).all()


def member_access(member_id):
    member = db.get_or_404(User, member_id)
    if member.role != "member":
        abort(404)
    if current_user.role == "admin":
        return member
    if current_user.role == "member" and current_user.id == member.id:
        return member
    if (current_user.role == "trainer" and current_user.status == "active" and
            TrainerMember.query.filter_by(trainer_id=current_user.id, member_id=member_id).first()):
        return member
    abort(403)


def assignment_access(assignment_id):
    assignment = db.get_or_404(MemberFitnessPlan, assignment_id)
    member_access(assignment.member_id)
    return assignment


def edit_access(record, permission=None):
    if current_user.role == "admin":
        return
    if permission and not can(permission):
        abort(403)
    if record is not None and record.created_by != current_user.id:
        abort(403)


def number(value, label, minimum=0, maximum=100000, optional=False, integer=False):
    if optional and not str(value or "").strip():
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{label}: enter a valid number.")
    if not math.isfinite(result) or not minimum <= result <= maximum or (integer and result != int(result)):
        raise ValueError(f"{label}: enter a number from {minimum} to {maximum}.")
    return int(result) if integer else result


def text(form, field, required=False, limit=4000):
    value = str(form.get(field, "")).strip()
    if required and not value:
        raise ValueError(field.replace("_", " ").title() + " is required.")
    if len(value) > limit:
        raise ValueError(field.replace("_", " ").title() + " is too long.")
    return value


def choice(value, allowed, label):
    if value not in allowed:
        raise ValueError("Choose a valid " + label + ".")
    return value


def active_record(model, value, label):
    try:
        record = db.session.get(model, int(value))
    except (ValueError, TypeError):
        record = None
    if record is None or not record.is_active:
        raise ValueError("Choose an active " + label + ".")
    return record


def tokens(value):
    return [part.strip().casefold() for part in re.split(r"[,;\n]+", value or "") if part.strip()]


def food_suitable(food, preference, eggs_allowed=False):
    if preference == "vegan":
        return food.preference == "vegan" and not food.contains_eggs
    if food.contains_eggs:
        return eggs_allowed
    return preference == "non_vegetarian" or food.preference in ("vegetarian", "vegan")


def meal_snapshot(meal):
    foods = []
    totals = {key: 0.0 for key in ("calories", "protein", "carbs", "fat")}
    for item in meal.foods:
        food = item.food
        ratio = item.quantity / food.base_quantity
        nutrition = {key: round(getattr(food, key) * ratio, 2) for key in totals}
        for key in totals:
            totals[key] += nutrition[key]
        foods.append(dict(id=food.id, name=food.name, quantity=item.quantity, unit=food.unit,
                          photo_id=food.photos[0].id if food.photos else None,
                          preference=food.preference, eggs=food.contains_eggs,
                          allergens=food.allergens or "", restrictions=food.restriction_tags or "",
                          ingredients=food.ingredients or "", active=food.is_active, **nutrition))
    return dict(key=f"meal-{meal.id}", name=meal.name, category=meal.category, time=meal.meal_time,
                instructions=meal.instructions or "", foods=foods, **{k: round(v, 2) for k, v in totals.items()})


def snapshot_diet(plan):
    return dict(id=plan.id, name=plan.name, goal=plan.goal.name, preference=plan.category.preference,
                category=plan.category.name, eggs_allowed=plan.eggs_allowed, duration=plan.duration,
                description=plan.description or "", water_target=plan.water_target or 0,
                targets={key: getattr(plan, key + "_target") or 0 for key in ("calories", "protein", "carbs", "fat")},
                days=[dict(day=day.day_number, instructions=day.instructions or "",
                           meals=[meal_snapshot(meal) for meal in day.meals]) for day in plan.days])


def snapshot_workout(settings):
    days = []
    for day in settings.days:
        exercises = []
        for item in day.exercises:
            exercise = item.exercise
            exercises.append(dict(key=f"exercise-{item.id}", name=exercise.name, exercise_id=exercise.id,
                category=exercise.category.name, level=exercise.level, target_muscle=exercise.target_muscle or "",
                image=exercise.image, video_url=exercise.video_url or "", description=exercise.description or "",
                safety_notes=exercise.safety_notes or "", instructions=item.instructions or exercise.instructions or "",
                sets=item.sets or 0, reps=item.reps or "", weight_kg=item.weight_kg or 0,
                duration_minutes=item.duration_minutes or 0, rest_seconds=item.rest_seconds or 0,
                active=exercise.is_active))
        days.append(dict(day=day.day_number, title=day.title or "", rest=day.is_rest,
                         instructions=day.instructions or "", exercises=exercises))
    return dict(id=settings.plan_id, name=settings.plan.name, goal=settings.goal.name,
                level=settings.plan.level, description=settings.description or "", duration=settings.duration, days=days)


def assessment_snapshot(assessment):
    result = {key: getattr(assessment, key) for key in MEASURES}
    result.update(id=assessment.id, date=assessment.assessed_on.isoformat(), bmi=assessment.bmi,
        age=assessment.age,gender=assessment.gender,joining_date=assessment.joining_date.isoformat(),
        goal=assessment.goal.name, preference=assessment.food_preference, eggs_allowed=assessment.eggs_allowed,
        allergies=assessment.allergies or "", restrictions=assessment.restrictions or "",
        dislikes=assessment.dislikes or "", injuries=assessment.injuries or "",
        health_limitations=assessment.health_limitations or "", instructions=assessment.trainer_instructions or "",
        training_level=assessment.training_level, activity_level=assessment.activity_level,
        experience=assessment.experience or "", diet_preference=assessment.diet_preference or "",
        remarks=assessment.remarks or "", photo=assessment.photo)
    return result


def assignment_warnings(assessment, diet, workout):
    warnings = set()
    if diet:
        if diet["preference"] != assessment.food_preference:
            warnings.add("The diet plan does not match the assessed food preference.")
        for day in diet["days"]:
            if not day["meals"]:
                warnings.add(f"Diet day {day['day']} has no meals.")
            for meal in day["meals"]:
                for food in meal["foods"]:
                    if not food_suitable_snapshot(food, assessment.food_preference, assessment.eggs_allowed):
                        warnings.add(food["name"] + ": incompatible food or egg preference.")
                    haystack = " ".join((food["name"], food["allergens"], food["restrictions"], food["ingredients"])).casefold()
                    for field in ("allergies", "restrictions", "dislikes"):
                        for token in tokens(getattr(assessment, field)):
                            if token in haystack:
                                warnings.add(food["name"] + ": matches recorded " + field + " (" + token + ").")
                    if not food["active"]:
                        warnings.add(food["name"] + ": food item is inactive.")
    if workout:
        for day in workout["days"]:
            for exercise in day["exercises"]:
                if not exercise["active"]:
                    warnings.add(exercise["name"] + ": exercise is inactive.")
    return sorted(warnings)


def food_suitable_snapshot(food, preference, eggs_allowed):
    if preference == "vegan":
        return food["preference"] == "vegan" and not food["eggs"]
    if food["eggs"]:
        return eggs_allowed
    return preference == "non_vegetarian" or food["preference"] in ("vegetarian", "vegan")


def assignment_state(assignment, on=None):
    on = on or date.today()
    if assignment.status in ("paused", "cancelled", "completed"):
        return assignment.status
    if on < assignment.start_date:
        return "upcoming"
    return "completed" if on > assignment.end_date else "active"


def conflicting_assignments(member_id, start, end, diet, workout, exclude=None):
    records = MemberFitnessPlan.query.filter(MemberFitnessPlan.member_id == member_id,
        MemberFitnessPlan.start_date <= end, MemberFitnessPlan.end_date >= start,
        MemberFitnessPlan.status.notin_(("cancelled", "completed", "paused"))).all()
    return [record for record in records if record.id != exclude and
            ((diet and record.diet_plan_id) or (workout and record.workout_plan_id))]


def schedule_for(assignment, on):
    day_number = (on - assignment.start_date).days + 1
    diet = assignment.snapshot.get("diet")
    workout = assignment.snapshot.get("workout")
    diet_day = next((day for day in diet["days"] if day["day"] == day_number), {}) if diet else {}
    workout_day = next((day for day in workout["days"] if day["day"] == day_number), {}) if workout else {}
    return day_number, diet_day, workout_day


def day_progress(assignment, on):
    day_number, diet, workout = schedule_for(assignment, on)
    log = DailyFitnessLog.query.filter_by(assignment_id=assignment.id, member_id=assignment.member_id, date=on).first()
    done = {(item.kind, item.activity_key) for item in log.completions if item.completed} if log else set()
    meals = diet.get("meals", [])
    exercises = workout.get("exercises", [])
    diet_done = sum(("meal", item["key"]) in done for item in meals)
    workout_done = sum(("exercise", item["key"]) in done for item in exercises)
    rest = bool(workout.get("rest"))
    all_done = (len(meals) + len(exercises) > 0 and diet_done + workout_done == len(meals) + len(exercises))
    status = "completed" if all_done else "rest_day" if rest and not meals else "missed" if on < date.today() else "pending"
    return dict(day=day_number, date=on, diet=diet, workout=workout, log=log, done=done,
                meals=len(meals), meals_done=diet_done, exercises=len(exercises), exercises_done=workout_done,
                diet_pct=round(100 * diet_done / len(meals), 1) if meals else None,
                workout_pct=round(100 * workout_done / len(exercises), 1) if exercises else None, status=status)


def progress_report(assignment, start=None, end=None):
    start = max(start or assignment.start_date, assignment.start_date)
    end = min(end or (start + timedelta(days=29)), assignment.end_date, start + timedelta(days=29))
    if start > end:
        raise ValueError("Choose a report period within the assigned plan.")
    dates = [start + timedelta(days=i) for i in range((end - start).days + 1)]
    elapsed = [on for on in dates if on <= date.today()]
    rows = [day_progress(assignment, on) for on in dates]
    actual_rows = [row for row in rows if row["date"] <= date.today()]
    meals = sum(row["meals"] for row in actual_rows)
    exercises = sum(row["exercises"] for row in actual_rows)
    meals_done = sum(row["meals_done"] for row in actual_rows)
    exercises_done = sum(row["exercises_done"] for row in actual_rows)
    attendance_dates = {item.date for item in Attendance.query.filter(
        Attendance.member_id == assignment.member_id, Attendance.date >= start,
        Attendance.date <= min(end, date.today())).all()}
    final = FitnessAssessment.query.filter_by(member_id=assignment.member_id, assignment_id=assignment.id, kind="final").filter(
        FitnessAssessment.assessed_on >= start, FitnessAssessment.assessed_on <= min(end, date.today())
    ).order_by(FitnessAssessment.assessed_on.desc(), FitnessAssessment.id.desc()).first()
    initial = assignment.snapshot["assessment"]
    ending = assessment_snapshot(final) if final else None
    measurements = []
    for key in ("weight_kg", "bmi", "chest", "waist", "hip", "arm", "body_fat"):
        before = initial.get(key)
        after = ending.get(key) if ending else None
        measurements.append(dict(key=key, label=MEASURE_LABELS[key], start=before, final=after,
                                 difference=round(after - before, 2) if before is not None and after is not None else None))
    return dict(assignment_id=assignment.id, member_id=assignment.member_id, member=assignment.member.name,
        mobile=assignment.member.mobile, trainer=assignment.trainer.name, start=start.isoformat(), end=end.isoformat(),
        starting=initial, final=ending, measurements=measurements, meals=meals, meals_done=meals_done,
        exercises=exercises, exercises_done=exercises_done, elapsed_days=len(elapsed), attendance=len(attendance_dates),
        diet_pct=round(100 * meals_done / meals, 1) if meals else None,
        workout_pct=round(100 * exercises_done / exercises, 1) if exercises else None,
        attendance_pct=round(100 * len(attendance_dates) / len(elapsed), 1) if elapsed else None,
        trainer_remarks=final.remarks if final else "", days=[dict(date=row["date"].isoformat(), day=row["day"],
        meals=row["meals"], meals_done=row["meals_done"], exercises=row["exercises"], exercises_done=row["exercises_done"],
        water=row["log"].water_litres if row["log"] else 0, weight=row["log"].weight_kg if row["log"] else None,
        remarks=row["log"].remarks if row["log"] else "", attended=row["date"] in attendance_dates,
        status=row["status"]) for row in rows])


def valid_video_url(value):
    if not value:
        return ""
    parsed = urlparse(value)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("Exercise video URL must be a valid HTTPS address.")
    return value


def save_fitness_image(upload, *, folder=None):
    if not upload or not upload.filename:
        return None
    raw = upload.stream.read(2 * 1024 * 1024 + 1)
    if len(raw) > 2 * 1024 * 1024:
        raise ValueError("Images must be 2 MB or smaller.")
    extension = os.path.splitext(upload.filename)[1].lower()
    if extension not in (".jpg", ".jpeg", ".png"):
        raise ValueError("Upload a JPG or PNG image.")
    try:
        with Image.open(io.BytesIO(raw)) as image:
            if image.format not in ("JPEG", "PNG") or image.width * image.height > 25000000:
                raise ValueError("Upload a valid image smaller than 25 megapixels.")
            image.load()
            clean = image.convert("RGB")
            clean.thumbnail((1600, 1600))
            name = uuid.uuid4().hex + ".jpg"
            folder = folder or current_app.config.get("FITNESS_UPLOAD_FOLDER", os.path.join(current_app.instance_path, "fitness_uploads"))
            os.makedirs(folder, exist_ok=True)
            clean.save(os.path.join(folder, name), format="JPEG", quality=88)
            return name
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
        raise ValueError("The uploaded file is not a valid JPG or PNG image.")
