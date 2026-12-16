"""Editable sample catalogue; never creates assessments or assigns member plans."""
from sqlalchemy.orm import selectinload
from models import (db, User, Plan, FitnessCategory, DietCategory, ExerciseCategory, FoodItem,
    DietPlan, DietSchedule, DietMeal, DietMealFood, Exercise, WorkoutPlan, WorkoutPlanSettings,
    ExerciseSchedule, ExerciseScheduleItem, FitnessProgramTemplate)
from fitness_service import DURATIONS, PREFERENCES, initialize_fitness, meal_snapshot

PROGRAMS = (
    dict(slug="weight-loss", goal="Weight Loss", title="Move with purpose", icon="bi-fire",
         image="functional-training.jpg", text="Build a consistent routine with balanced meals, cardio and resistance training."),
    dict(slug="weight-gain", goal="Weight Gain", title="Build your foundation", icon="bi-graph-up-arrow",
         image="athlete-training.jpg", text="Bring regular meals and progressive gym sessions into one daily schedule."),
    dict(slug="muscle-building", goal="Muscle Building", title="Make every rep count", icon="bi-lightning-charge",
         image="strength-training.jpg", text="Structured strength sessions, recovery days and a meal-by-meal routine."),
    dict(slug="general-fitness", goal="General Fitness", title="Find your rhythm", icon="bi-heart-pulse",
         image="gym-floor.jpg", text="A practical starting point for strength, movement and everyday consistency."),
    dict(slug="strength-training", goal="Strength Training", title="Train for stronger", icon="bi-trophy",
         image="strength-training.jpg", text="Organized lifting sessions with planned rest and editable training targets."),
)

def diet_name(goal, preference, duration):
    return f"FitZone {goal} | {PREFERENCES[preference]} | {duration} Days"

def workout_name(goal, duration):
    return f"FitZone {goal} | {duration}-Day Workout"

MEMBERSHIPS = (
    dict(name="Monthly", duration_months=1, price=1000, color="#F97316", description="A flexible start to your gym routine."),
    dict(name="Quarterly", duration_months=3, price=2700, color="#FACC15", description="Build consistency over three months."),
    dict(name="Half-yearly", duration_months=6, price=5000, color="#22C55E", description="Keep your training moving for six months."),
    dict(name="Yearly", duration_months=12, price=9000, color="#EF4444", description="A full year of showing up for your goals."),
)

# Illustrative nutrition per listed reference serving, editable in Food Items.
FOODS = (
    ("Water", "vegan", 250, "millilitres", 0, 0, 0, 0, ""),
    ("Rolled oats", "vegan", 50, "grams", 190, 6.5, 32, 3.5, "oats, gluten"),
    ("Banana", "vegan", 1, "pieces", 105, 1.3, 27, .4, ""),
    ("Apple", "vegan", 1, "pieces", 95, .5, 25, .3, ""),
    ("Almonds", "vegan", 15, "grams", 87, 3.2, 3.2, 7.5, "almonds, tree nuts"),
    ("Brown rice (cooked)", "vegan", 150, "grams", 185, 4, 39, 1.5, ""),
    ("Dal (cooked)", "vegan", 150, "grams", 174, 12, 30, 1, "lentils"),
    ("Chickpeas (cooked)", "vegan", 100, "grams", 164, 9, 27, 2.6, "chickpeas"),
    ("Whole-wheat roti", "vegan", 1, "pieces", 110, 3, 22, 1, "wheat, gluten"),
    ("Mixed vegetables", "vegan", 150, "grams", 75, 3, 14, .5, ""),
    ("Tofu", "vegan", 100, "grams", 120, 13, 3, 7, "soy"),
    ("Soy milk (unsweetened)", "vegan", 200, "millilitres", 70, 6, 3, 3.5, "soy"),
    ("Milk", "vegetarian", 200, "millilitres", 120, 6.5, 10, 6, "milk, dairy, lactose"),
    ("Plain curd", "vegetarian", 150, "grams", 92, 5, 7, 5, "milk, dairy, lactose"),
    ("Paneer", "vegetarian", 100, "grams", 265, 18, 3, 21, "milk, dairy, lactose"),
    ("Chicken breast (cooked)", "non_vegetarian", 100, "grams", 165, 31, 0, 3.6, ""),
    ("Fish (cooked)", "non_vegetarian", 100, "grams", 140, 26, 0, 4, "fish"),
)

EXERCISES = (
    ("Treadmill walk", "Cardio", "Full body", "Walk at a comfortable pace with an upright posture."),
    ("Stationary cycle", "Cardio", "Legs", "Adjust the seat with your trainer and pedal smoothly."),
    ("Bodyweight squat", "Legs", "Quadriceps and glutes", "Sit back with feet planted; use a comfortable range."),
    ("Leg press", "Legs", "Quadriceps and glutes", "Keep your back supported and control the movement."),
    ("Dumbbell bench press", "Chest", "Chest and triceps", "Press with a controlled tempo and keep wrists aligned."),
    ("Incline push-up", "Chest", "Chest and triceps", "Keep the body aligned while lowering toward a stable bench."),
    ("Lat pulldown", "Back", "Lats and upper back", "Pull toward the upper chest without leaning or jerking."),
    ("Seated cable row", "Back", "Upper back", "Keep your torso steady and draw elbows back."),
    ("Dumbbell shoulder press", "Shoulder", "Shoulders", "Keep the trunk steady and press through a comfortable range."),
    ("Dumbbell lateral raise", "Shoulder", "Side shoulders", "Raise with soft elbows using a controlled movement."),
    ("Dumbbell biceps curl", "Biceps", "Biceps", "Keep elbows close and avoid swinging the weight."),
    ("Cable triceps pushdown", "Triceps", "Triceps", "Keep upper arms steady while extending the elbows."),
    ("Glute bridge", "Legs", "Glutes", "Keep feet planted and lift the hips without arching the back."),
    ("Calf raise", "Legs", "Calves", "Use support for balance and lower the heels slowly."),
    ("Dead bug", "Abs", "Core", "Move opposite arm and leg slowly while keeping the trunk steady."),
    ("Forearm plank", "Abs", "Core", "Maintain a comfortable straight body position and breathe normally."),
    ("Gentle mobility", "Stretching", "Full body", "Move gently through a comfortable range without bouncing."),
)

def install_starter_plans():
    """Add missing templates only. Preserve edits, archived plans and member history."""
    initialize_fitness()
    admin = User.query.filter_by(role="admin", status="active").order_by(User.id).first()
    if not admin:
        raise ValueError("Create an active Admin account before installing starter plans.")
    counts = dict(memberships=0, foods=0, exercises=0, diets=0, workouts=0)
    for data in MEMBERSHIPS:
        if not Plan.query.filter_by(name=data["name"]).first():
            db.session.add(Plan(**data, is_active=True)); counts["memberships"] += 1
    foods = {}
    for name, preference, amount, unit, kcal, protein, carbs, fat, allergens in FOODS:
        item = FoodItem.query.filter_by(name=name).first()
        if item is None:
            item = FoodItem(name=name, preference=preference, base_quantity=amount, unit=unit,
                calories=kcal, protein=protein, carbs=carbs, fat=fat, allergens=allergens,
                ingredients=name, restriction_tags=allergens, contains_eggs=False, is_active=True)
            db.session.add(item); counts["foods"] += 1
        foods[name] = item
    exercises = {}
    for name, category, muscle, instructions in EXERCISES:
        exercise = Exercise.query.filter_by(name=name).first()
        if exercise is None:
            exercise = Exercise(name=name, category_id=ExerciseCategory.query.filter_by(name=category).one().id,
                level="beginner", target_muscle=muscle, instructions=instructions,
                description="Editable gym exercise for a trainer-led sample schedule.",
                safety_notes="Ask your trainer to confirm technique, load and any recorded limitations.", is_active=True)
            db.session.add(exercise); counts["exercises"] += 1
        exercises[name] = exercise
    db.session.flush()
    new_listings = []
    for program in PROGRAMS:
        goal = FitnessCategory.query.filter_by(name=program["goal"]).one()
        for duration in DURATIONS:
            for preference in PREFERENCES:
                if FitnessProgramTemplate.query.filter_by(goal_slug=program["slug"],duration=duration,preference=preference).first():
                    continue
                name = diet_name(goal.name, preference, duration)
                if DietPlan.query.filter_by(name=name).first():
                    continue
                category = DietCategory.query.filter_by(preference=preference).order_by(DietCategory.id).first()
                plan = DietPlan(name=name, goal_id=goal.id, category_id=category.id, created_by=admin.id,
                    duration=duration, description="Sample template. Trainer to personalize food quantities, timings and nutrition targets after assessment. Nutrition values are illustrative.",
                    eggs_allowed=False, is_active=True, water_target=2.5)
                db.session.add(plan)
                for day_number in range(1, duration + 1):
                    schedule = DietSchedule(day_number=day_number,
                        instructions="Sample day: review portions and food restrictions with your trainer.")
                    plan.days.append(schedule)
                    fruit = "Banana" if day_number % 2 else "Apple"
                    milk = "Soy milk (unsweetened)" if preference == "vegan" else "Milk"
                    protein = "Tofu" if preference == "vegan" else "Paneer" if preference == "vegetarian" else "Chicken breast (cooked)" if day_number % 2 else "Fish (cooked)"
                    entries = (
                        ("Early Morning", "06:30", [("Water",250)]),
                        ("Breakfast", "08:00", [("Rolled oats",50),(milk,200),(fruit,1)]),
                        ("Mid-Morning Snack", "10:30", [("Apple" if fruit=="Banana" else "Banana",1),("Almonds",15)]),
                        ("Lunch", "13:00", [("Brown rice (cooked)",150),("Dal (cooked)",150),("Mixed vegetables",150)]),
                        ("Evening Snack", "16:00", [("Chickpeas (cooked)",100)]),
                        ("Pre-Workout Meal", "17:00", [("Banana",1)]),
                        ("Post-Workout Meal", "19:00", [(milk,200)]),
                        ("Dinner", "20:00", [("Whole-wheat roti",2),(protein,100),("Mixed vegetables",150)]),
                    )
                    for meal_name, meal_time, items in entries:
                        meal = DietMeal(name=meal_name, category=meal_name, meal_time=meal_time,
                            instructions="Sample serving; use the quantities confirmed in your assigned plan.")
                        schedule.meals.append(meal)
                        for food_name, quantity in items:
                            factor={"Weight Loss":.9,"Weight Gain":1.2,"Muscle Building":1.1,"Strength Training":1.1}.get(goal.name,1)
                            if foods[food_name].unit=="grams": quantity=round(quantity*factor)
                            elif food_name=="Whole-wheat roti" and goal.name=="Weight Gain": quantity=3
                            meal.foods.append(DietMealFood(food=foods[food_name], quantity=quantity))
                db.session.flush()
                totals = [meal_snapshot(meal) for meal in plan.days[0].meals]
                for key in ("calories","protein","carbs","fat"):
                    setattr(plan,key+"_target",round(sum(meal[key] for meal in totals),1))
                counts["diets"] += 1
                new_listings.append((program["slug"],duration,preference,plan))
            name = workout_name(goal.name, duration)
            known = FitnessProgramTemplate.query.filter_by(goal_slug=program["slug"],duration=duration).first()
            if known or WorkoutPlan.query.filter_by(name=name).first():
                continue
            plan = WorkoutPlan(name=name, goal=goal.name.lower(), level="beginner")
            settings = WorkoutPlanSettings(plan=plan, goal_id=goal.id, created_by=admin.id,
                duration=duration, description="Sample schedule. Trainer selects suitable loads, repetitions and progression after assessment.", is_active=True)
            db.session.add(settings)
            week = (
                ("Chest & triceps", ["Treadmill walk","Dumbbell bench press","Incline push-up","Cable triceps pushdown"]),
                ("Back & biceps", ["Stationary cycle","Lat pulldown","Seated cable row","Dumbbell biceps curl"]),
                ("Shoulders & core", ["Treadmill walk","Dumbbell shoulder press","Dumbbell lateral raise","Dead bug"]),
                ("Legs & glutes", ["Stationary cycle","Bodyweight squat","Leg press","Glute bridge","Calf raise"]),
                ("Full body", ["Treadmill walk","Bodyweight squat","Incline push-up","Seated cable row"]),
                ("Cardio & mobility", ["Stationary cycle","Dead bug","Forearm plank","Gentle mobility"]),
                ("Rest & recovery", []),
            )
            for day_number in range(1,duration+1):
                title,names = week[(day_number-1)%7]
                day = ExerciseSchedule(day_number=day_number, title=title, is_rest=not names,
                    instructions="Rest day." if not names else "Review the session with your trainer. Warm up before lifting.")
                settings.days.append(day)
                for exercise_name in names:
                    timed = exercise_name in ("Treadmill walk","Stationary cycle","Gentle mobility","Forearm plank")
                    strength=goal.name=="Strength Training"
                    day.exercises.append(ExerciseScheduleItem(exercise=exercises[exercise_name],
                        sets=1 if timed else 4 if strength else 2 if goal.name=="General Fitness" else 3,
                        reps="Timed" if timed else "6-8" if strength else "8-12", weight_kg=0,
                        duration_minutes=(.5 if exercise_name=="Forearm plank" else 15 if goal.name=="Weight Loss" else 10) if timed else 0,
                        rest_seconds=90 if strength else 60, instructions="Trainer to confirm effort, technique and suitable resistance."))
            counts["workouts"] += 1
    db.session.flush()
    for slug,duration,preference,diet in new_listings:
        program=next(p for p in PROGRAMS if p["slug"]==slug)
        known=FitnessProgramTemplate.query.filter_by(goal_slug=slug,duration=duration).first()
        workout=known.workout if known else WorkoutPlanSettings.query.join(WorkoutPlan).filter(
            WorkoutPlan.name==workout_name(program["goal"],duration)).one()
        db.session.add(FitnessProgramTemplate(goal_slug=slug,duration=duration,preference=preference,
            diet=diet,workout=workout,is_public=True))
    db.session.commit()
    return counts

def public_templates():
    records=FitnessProgramTemplate.query.options(
        selectinload(FitnessProgramTemplate.diet).selectinload(DietPlan.goal),
        selectinload(FitnessProgramTemplate.diet).selectinload(DietPlan.category),
        selectinload(FitnessProgramTemplate.workout).selectinload(WorkoutPlanSettings.goal)
    ).filter_by(is_public=True).all()
    goals={p["slug"]:p["goal"] for p in PROGRAMS}
    return [record for record in records if record.diet.is_active and record.workout.is_active
        and record.diet.goal.is_active and record.workout.goal.is_active and record.diet.category.is_active
        and record.diet.category.preference==record.preference and record.diet.duration==record.duration
        and record.workout.duration==record.duration
        and record.diet.goal.name==goals.get(record.goal_slug) and record.workout.goal.name==goals.get(record.goal_slug)]

def public_programs():
    """Only explicitly published templates are public; custom member plans stay private."""
    available=public_templates()
    result=[]
    for program in PROGRAMS:
        selected = [p for p in available if p.goal_slug==program["slug"]]
        if selected:
            result.append(dict(program, durations=sorted({p.duration for p in selected}),
                preferences=[(key,label) for key,label in PREFERENCES.items() if any(p.preference==key for p in selected)]))
    return result
