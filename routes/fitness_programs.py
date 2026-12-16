"""Public previews of the curated starter library; no member records are exposed."""
from flask import Blueprint, abort, render_template, request, send_from_directory
from diet_images import DIET_COVERS, food_photo_folder
from fitness_service import DURATIONS, PREFERENCES, meal_snapshot
from fitness_starters import public_programs, public_templates
from models import FoodPhoto, db

bp = Blueprint("fitness_programs", __name__)

@bp.get("/programs/<slug>")
def detail(slug):
    program = next((p for p in public_programs() if p["slug"]==slug),None)
    if not program:
        abort(404)
    try:
        duration = int(request.args.get("duration",30))
        day_number = int(request.args.get("day",1))
    except (TypeError,ValueError):
        abort(400)
    preference = request.args.get("preference","vegetarian")
    if duration not in DURATIONS or preference not in PREFERENCES or not 1<=day_number<=duration:
        abort(400)
    listing=next((record for record in public_templates() if record.goal_slug==slug and
        record.duration==duration and record.preference==preference),None)
    if not listing:
        abort(404)
    diet,workout=listing.diet,listing.workout
    diet_day = next((day for day in diet.days if day.day_number==day_number),None)
    workout_day = next((day for day in workout.days if day.day_number==day_number),None) if workout else None
    return render_template("fitness/program.html",program=program,diet=diet,workout=workout,
        meals=[meal_snapshot(meal) for meal in diet_day.meals] if diet_day else [],
        workout_day=workout_day,duration=duration,preference=preference,day_number=day_number,
        preferences=PREFERENCES,durations=DURATIONS,diet_cover=DIET_COVERS[preference])


@bp.get("/food-photos/<int:photo_id>.jpg")
def food_photo(photo_id):
    photo = db.get_or_404(FoodPhoto, photo_id)
    return send_from_directory(food_photo_folder(), photo.filename, mimetype="image/jpeg")
