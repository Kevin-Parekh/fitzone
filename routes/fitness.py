"""Diet & Fitness staff management, using the existing Flask/SQLAlchemy application."""
import os
import re
from diet_images import food_photo_folder
from datetime import date, timedelta
from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, send_file, url_for
from flask_login import current_user
from sqlalchemy.exc import IntegrityError
from models import (db, User, WorkoutPlan, FitnessCategory, DietCategory, ExerciseCategory, FoodItem,
    TrainerAccess, TrainerMember, DietPlan, DietSchedule, DietMeal, DietMealFood, Exercise,
    WorkoutPlanSettings, ExerciseSchedule, ExerciseScheduleItem, FitnessAssessment, MemberFitnessPlan,
    DailyFitnessLog, FitnessActivityCompletion, MonthlyProgress, FitnessProgramTemplate, FoodPhoto)
from fitness_service import (DURATIONS, PREFERENCES, LEVELS, ACTIVITY_LEVELS, UNITS, MEALS, MEASURES,
    MEASURE_LABELS, staff_required, can, staff_members, member_access, assignment_access, edit_access,
    number, text, choice, active_record, food_suitable, meal_snapshot, snapshot_diet, snapshot_workout,
    assessment_snapshot, assignment_warnings, conflicting_assignments, assignment_state, schedule_for,
    day_progress, progress_report, valid_video_url, save_fitness_image)

bp = Blueprint("fitness", __name__)


@bp.after_request
def private_response(response):
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@bp.before_request
def authenticate():
    if not current_user.is_authenticated:
        return redirect(url_for("auth.login", next=request.path))
    if current_user.status != "active" or current_user.role not in ("admin", "trainer", "member"):
        abort(403)


@bp.context_processor
def context():
    return dict(fitness_can=can, assignment_state=assignment_state, food_preferences=PREFERENCES,
                measure_labels=MEASURE_LABELS)


def field(name, label, kind="text", options=None, required=False, **kwargs):
    return dict(name=name, label=label, type=kind, options=options or [], required=required, **kwargs)


def options(model):
    return [(row.id, row.name) for row in model.query.filter_by(is_active=True).order_by(model.name).all()]


def errors_page(title, fields, values=None, errors=None, back=None, extra=None):
    return render_template("fitness/form.html", title=title, fields=fields, values=values or {},
                           errors=errors or [], back=back or url_for("fitness.dashboard"), extra=extra)


def form_values(record=None):
    return request.form if request.method == "POST" else (record.__dict__ if record else {})


def failure(exc):
    db.session.rollback()
    return [str(exc)]


def catalog_definition(kind):
    definitions = {
        "goals": (FitnessCategory, "Fitness goals", [field("name", "Goal name", required=True)]),
        "diets": (DietCategory, "Diet categories", [field("name", "Category name", required=True),
                 field("preference", "Food preference", "select", list(PREFERENCES.items()), True)]),
        "exercise-categories": (ExerciseCategory, "Exercise categories", [field("name", "Category name", required=True)]),
        "foods": (FoodItem, "Food items", [field("name", "Food name", required=True),
            field("preference", "Food preference", "select", list(PREFERENCES.items()), True),
            field("contains_eggs", "Contains eggs", "checkbox"),
            field("base_quantity", "Nutrition reference quantity", "number", required=True, min=.01, step=".01"),
            field("unit", "Measurement unit", "select", [(x,x.title()) for x in UNITS], True),
            *[field(x, x.title() + (" (kcal)" if x == "calories" else " (g)"), "number", min=0, step=".01")
              for x in ("calories","protein","carbs","fat")],
            field("allergens", "Allergens (comma separated)", "textarea"),
            field("restriction_tags", "Restriction tags, e.g. gluten, dairy, high sodium", "textarea"),
            field("ingredients", "Ingredients", "textarea")])}
    if kind not in definitions:
        abort(404)
    return definitions[kind]


@bp.route("/fitness")
@staff_required
def dashboard():
    members = staff_members()
    ids = [member.id for member in members]
    assignments = MemberFitnessPlan.query.filter(MemberFitnessPlan.member_id.in_(ids)).order_by(MemberFitnessPlan.id.desc()).all()
    return render_template("fitness/dashboard.html", members=members, assignments=assignments,
        diets=DietPlan.query.count(), workouts=WorkoutPlanSettings.query.count(),
        assessments=FitnessAssessment.query.filter(FitnessAssessment.member_id.in_(ids)).count())


@bp.route("/fitness/catalog/<kind>", methods=["GET","POST"])
@staff_required
def catalog(kind):
    model, title, fields = catalog_definition(kind)
    record = db.get_or_404(model, request.args.get("edit", type=int)) if request.args.get("edit") else None
    errors = []
    if request.method == "POST":
        if current_user.role != "admin":
            abort(403)
        record = db.get_or_404(model, request.form.get("record_id", type=int)) if request.form.get("record_id") else model()
        try:
            record.name = text(request.form,"name",True,150)
            record.is_active = "is_active" in request.form
            if kind in ("diets","foods"):
                record.preference = choice(request.form.get("preference"),PREFERENCES,"food preference")
            if kind == "foods":
                record.contains_eggs = "contains_eggs" in request.form
                if record.preference == "vegan" and record.contains_eggs:
                    raise ValueError("Vegan foods cannot contain eggs.")
                record.base_quantity = number(request.form.get("base_quantity"),"Reference quantity",.01,100000)
                record.unit = choice(request.form.get("unit"),UNITS,"unit")
                for key in ("calories","protein","carbs","fat"):
                    setattr(record,key,number(request.form.get(key) or 0,key,0,100000))
                for key in ("allergens","restriction_tags","ingredients"):
                    setattr(record,key,text(request.form,key))
                photo = save_fitness_image(request.files.get("photo"), folder=food_photo_folder())
                if photo:
                    record.photos.insert(0, FoodPhoto(filename=photo))
            db.session.add(record)
            db.session.commit()
            flash("Saved. Existing assigned plans retain their original history.","success")
            return redirect(url_for("fitness.catalog",kind=kind))
        except (ValueError,IntegrityError) as exc:
            errors = failure(ValueError("This name already exists.") if isinstance(exc,IntegrityError) else exc)
    if kind == "foods":
        fields += [field("photo","Food photo shown on diet schedules (JPG or PNG)","file")]
    fields += [field("is_active","Active for new plans","checkbox")]
    values = form_values(record) if request.method == "POST" or record else {"is_active":True,"base_quantity":100}
    return render_template("fitness/catalog.html",title=title,kind=kind,
        records=model.query.order_by(model.name).all(),fields=fields,values=values,record=record,errors=errors)


@bp.route("/fitness/catalog/<kind>/<int:record_id>/archive",methods=["POST"])
@staff_required
def archive_catalog(kind,record_id):
    if current_user.role != "admin":
        abort(403)
    model,_,_ = catalog_definition(kind)
    record=db.get_or_404(model,record_id)
    record.is_active=False
    db.session.commit()
    flash("Archived. Historical assignments remain available.","success")
    return redirect(url_for("fitness.catalog",kind=kind))


@bp.route("/fitness/trainers",methods=["GET","POST"])
@staff_required
def trainers():
    if current_user.role != "admin":
        abort(403)
    trainer = db.get_or_404(User,request.args.get("edit",type=int)) if request.args.get("edit") else None
    if trainer and trainer.role != "trainer":
        abort(404)
    errors=[]
    members=User.query.filter_by(role="member").order_by(User.name).all()
    if request.method=="POST":
        try:
            trainer=db.get_or_404(User,request.form.get("record_id",type=int)) if request.form.get("record_id") else User(role="trainer")
            if trainer.role!="trainer": abort(403)
            trainer.name=text(request.form,"name",True,150)
            trainer.mobile=text(request.form,"mobile",True,10)
            if not re.fullmatch(r"[0-9]{10}",trainer.mobile): raise ValueError("Enter a 10-digit mobile number.")
            password=request.form.get("password","")
            if (not trainer.id or password) and len(password)<8: raise ValueError("Trainer passwords need at least 8 characters.")
            if password: trainer.set_password(password)
            trainer.status="active" if "is_active" in request.form else "inactive"
            db.session.add(trainer); db.session.flush()
            access=db.session.get(TrainerAccess,trainer.id) or TrainerAccess(user_id=trainer.id)
            access.can_manage_diets="can_manage_diets" in request.form
            access.can_assign_plans="can_assign_plans" in request.form
            db.session.add(access)
            chosen=set(request.form.getlist("member_ids",type=int))
            if not chosen.issubset({member.id for member in members}): raise ValueError("Choose valid members.")
            TrainerMember.query.filter_by(trainer_id=trainer.id).delete()
            for member_id in chosen: db.session.add(TrainerMember(trainer_id=trainer.id,member_id=member_id))
            db.session.commit()
            flash("Trainer access and assigned members saved.","success")
            return redirect(url_for("fitness.trainers"))
        except (ValueError,IntegrityError) as exc:
            errors=failure(ValueError("Mobile number is already in use.") if isinstance(exc,IntegrityError) else exc)
    access=db.session.get(TrainerAccess,trainer.id) if trainer and trainer.id else None
    selected=[row.member_id for row in TrainerMember.query.filter_by(trainer_id=trainer.id).all()] if trainer and trainer.id else []
    return render_template("fitness/trainers.html",trainers=User.query.filter_by(role="trainer").all(),
        trainer=trainer,access=access,members=members,selected=selected,errors=errors,values=form_values(trainer))


@bp.route("/fitness/diets")
@staff_required
def diets():
    return render_template("fitness/plans.html",kind="diet",plans=DietPlan.query.order_by(DietPlan.name).all())


def diet_fields():
    return [field("name","Diet plan name",required=True),
        field("goal_id","Fitness goal","select",options(FitnessCategory),True),
        field("category_id","Diet category / food preference","select",options(DietCategory),True),
        field("duration","Duration","select",[(x,f"{x} days") for x in DURATIONS],True),
        field("description","Description","textarea"),field("eggs_allowed","Eggs allowed (never allowed for Vegan)","checkbox"),
        *[field(key+"_target",label,"number",min=0,step=".1") for key,label in
          [("calories","Daily calorie target (kcal)"),("protein","Protein target (g)"),("carbs","Carbohydrate target (g)"),
           ("fat","Fat target (g)"),("water","Water target (litres)")]]]


@bp.route("/fitness/diets/new",methods=["GET","POST"])
@bp.route("/fitness/diets/<int:plan_id>/edit",methods=["GET","POST"])
@staff_required
def diet_form(plan_id=None):
    plan=db.get_or_404(DietPlan,plan_id) if plan_id else None
    edit_access(plan,"can_manage_diets")
    fields=diet_fields()+[field("is_active","Active for new assignments","checkbox")]
    listing=FitnessProgramTemplate.query.filter_by(diet_id=plan_id).first() if plan_id else None
    if listing:
        fields.append(field("show_on_website","Publish this sample on the home page (schedule edits are public)","checkbox"))
    errors=[]
    if request.method=="POST":
        try:
            goal=active_record(FitnessCategory,request.form.get("goal_id"),"fitness goal")
            category=active_record(DietCategory,request.form.get("category_id"),"diet category")
            duration=number(request.form.get("duration"),"Duration",7,30,integer=True)
            if duration not in DURATIONS: raise ValueError("Choose 7, 15 or 30 days.")
            plan=plan or DietPlan(created_by=current_user.id)
            plan.name=text(request.form,"name",True,150)
            plan.goal_id,plan.category_id,plan.duration=goal.id,category.id,duration
            plan.description=text(request.form,"description")
            plan.eggs_allowed="eggs_allowed" in request.form
            if category.preference=="vegan" and plan.eggs_allowed: raise ValueError("Vegan plans cannot allow eggs.")
            for key in ("calories","protein","carbs","fat","water"):
                setattr(plan,key+"_target",number(request.form.get(key+"_target") or 0,key+" target",0,20 if key=="water" else 20000))
            for day in plan.days:
                for meal in day.meals:
                    if any(not food_suitable(item.food,category.preference,plan.eggs_allowed) for item in meal.foods):
                        raise ValueError("Existing schedule has foods incompatible with the new preference. Remove them first.")
            plan.is_active="is_active" in request.form
            if listing: listing.is_public="show_on_website" in request.form
            db.session.add(plan);db.session.flush()
            existing={day.day_number for day in plan.days}
            for day in list(plan.days):
                if day.day_number>duration: db.session.delete(day)
            for day_number in range(1,duration+1):
                if day_number not in existing: db.session.add(DietSchedule(plan_id=plan.id,day_number=day_number))
            db.session.commit()
            return redirect(url_for("fitness.diet_schedule",plan_id=plan.id))
        except ValueError as exc: errors=failure(exc)
    values=form_values(plan) if plan else (request.form if request.method=="POST" else {"duration":30,"is_active":True})
    if listing and request.method=="GET": values=dict(values,show_on_website=listing.is_public)
    return errors_page("Edit diet plan" if plan_id else "Create diet plan",fields,values,
        errors,url_for("fitness.diets"))


@bp.route("/fitness/diets/<int:plan_id>/schedule",methods=["GET","POST"])
@staff_required
def diet_schedule(plan_id):
    plan=db.get_or_404(DietPlan,plan_id)
    if current_user.role=="trainer" and (not can("can_manage_diets") or plan.created_by!=current_user.id):
        if request.method=="POST": abort(403)
    editable=current_user.role=="admin" or (can("can_manage_diets") and plan.created_by==current_user.id)
    day_number=request.args.get("day",1,type=int)
    day=DietSchedule.query.filter_by(plan_id=plan.id,day_number=day_number).first_or_404()
    meal=db.get_or_404(DietMeal,request.args.get("edit",type=int)) if request.args.get("edit") else None
    if meal and meal.schedule_id!=day.id: abort(404)
    errors=[]
    if request.method=="POST":
        if not editable: abort(403)
        try:
            action=request.form.get("action","meal")
            if action=="copy":
                targets=range(1,plan.duration+1) if request.form.get("copy_to")=="all" else [number(request.form.get("copy_to"),"Destination day",1,plan.duration,integer=True)]
                for target_number in targets:
                    if target_number==day_number: continue
                    target=DietSchedule.query.filter_by(plan_id=plan.id,day_number=target_number).one()
                    if target.meals: continue
                    target.instructions=day.instructions
                    for source in day.meals:
                        clone=DietMeal(schedule_id=target.id,name=source.name,category=source.category,
                            meal_time=source.meal_time,instructions=source.instructions)
                        clone.foods=[DietMealFood(food_id=item.food_id,quantity=item.quantity) for item in source.foods]
                        db.session.add(clone)
            elif action=="day":
                day.instructions=text(request.form,"day_instructions")
            elif action=="delete":
                record=db.get_or_404(DietMeal,request.form.get("meal_id",type=int))
                if record.schedule_id!=day.id: abort(404)
                db.session.delete(record)
            else:
                meal=db.get_or_404(DietMeal,request.form.get("meal_id",type=int)) if request.form.get("meal_id") else DietMeal(schedule_id=day.id)
                if meal.schedule_id!=day.id: abort(404)
                meal.name=text(request.form,"name",True,150)
                meal.category=choice(request.form.get("category"),MEALS,"meal category")
                meal.meal_time=text(request.form,"meal_time",True,5)
                if not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]",meal.meal_time): raise ValueError("Enter a valid meal time.")
                meal.instructions=text(request.form,"instructions")
                food_ids=request.form.getlist("food_id"); quantities=request.form.getlist("quantity")
                if len(food_ids)!=len(quantities) or len(food_ids)>40: raise ValueError("Enter valid meal food rows.")
                items=[]
                for food_id,quantity in zip(food_ids,quantities):
                    if not food_id: continue
                    food=active_record(FoodItem,food_id,"food item")
                    if not food_suitable(food,plan.category.preference,plan.eggs_allowed):
                        raise ValueError(food.name+": this food is not permitted by the plan's food or egg preference.")
                    items.append(DietMealFood(food_id=food.id,quantity=number(quantity,"Food quantity",.01,100000)))
                if not items: raise ValueError("Add at least one food item to the meal.")
                meal.foods=items;db.session.add(meal)
            db.session.commit()
            return redirect(url_for("fitness.diet_schedule",plan_id=plan.id,day=day_number))
        except ValueError as exc: errors=failure(exc)
    foods=[food for food in FoodItem.query.filter_by(is_active=True).order_by(FoodItem.name).all()
           if food_suitable(food,plan.category.preference,plan.eggs_allowed)]
    return render_template("fitness/diet_schedule.html",plan=plan,day=day,day_number=day_number,
        meal=meal,foods=foods,meal_categories=MEALS,errors=errors,editable=editable,
        summaries=[meal_snapshot(item) for item in day.meals],values=form_values(meal))


@bp.route("/fitness/exercises",methods=["GET","POST"])
@bp.route("/fitness/exercises/<int:exercise_id>/edit",methods=["GET","POST"])
@staff_required
def exercises(exercise_id=None):
    exercise=db.get_or_404(Exercise,exercise_id) if exercise_id else None
    errors=[]
    fields=[field("name","Exercise name",required=True),field("category_id","Exercise category","select",options(ExerciseCategory),True),
        field("level","Difficulty","select",[(x,x.title()) for x in LEVELS],True),
        field("target_muscle","Target muscle"),field("description","Description","textarea"),
        field("instructions","Instructions","textarea"),field("safety_notes","Safety notes","textarea"),
        field("video_url","Exercise video URL (HTTPS)","url"),field("image","Gym exercise image (JPG/PNG, up to 2 MB)","file"),
        field("is_active","Active for new schedules","checkbox")]
    if request.method=="POST":
        if current_user.role!="admin": abort(403)
        try:
            exercise=exercise or Exercise()
            exercise.name=text(request.form,"name",True,150)
            exercise.category_id=active_record(ExerciseCategory,request.form.get("category_id"),"exercise category").id
            exercise.level=choice(request.form.get("level"),LEVELS,"difficulty level")
            exercise.video_url=valid_video_url(text(request.form,"video_url",limit=1500))
            for key in ("target_muscle","description","instructions","safety_notes"):
                setattr(exercise,key,text(request.form,key))
            exercise.is_active="is_active" in request.form
            photo=save_fitness_image(request.files.get("image"))
            if photo: exercise.image=photo
            db.session.add(exercise);db.session.commit()
            return redirect(url_for("fitness.exercises"))
        except (ValueError,IntegrityError) as exc:
            errors=failure(ValueError("Exercise name already exists.") if isinstance(exc,IntegrityError) else exc)
    return render_template("fitness/exercises.html",exercises=Exercise.query.order_by(Exercise.name).all(),
        fields=fields,values=form_values(exercise) if exercise else (request.form if request.method=="POST" else {"is_active":True}),
        exercise=exercise,errors=errors)


@bp.route("/fitness/workouts")
@staff_required
def workouts():
    return render_template("fitness/plans.html",kind="workout",plans=WorkoutPlanSettings.query.all())


@bp.route("/fitness/workouts/new",methods=["GET","POST"])
@bp.route("/fitness/workouts/<int:plan_id>/edit",methods=["GET","POST"])
@staff_required
def workout_form(plan_id=None):
    settings=db.get_or_404(WorkoutPlanSettings,plan_id) if plan_id else None
    edit_access(settings)
    trainers=User.query.filter_by(role="trainer",status="active").all()
    if current_user.role=="trainer": trainers=[current_user]
    fields=[field("name","Workout plan name",required=True),field("goal_id","Fitness goal","select",options(FitnessCategory),True),
        field("level","Difficulty","select",[(x,x.title()) for x in LEVELS],True),
        field("duration","Duration","select",[(x,f"{x} days") for x in DURATIONS],True),
        field("trainer_id","Assigned trainer","select",[("", "Admin / choose later")]+[(x.id,x.name) for x in trainers]),
        field("description","Description and trainer instructions","textarea"),field("is_active","Active for new assignments","checkbox")]
    errors=[]
    if request.method=="POST":
        try:
            duration=number(request.form.get("duration"),"Duration",7,30,integer=True)
            if duration not in DURATIONS: raise ValueError("Choose 7, 15 or 30 days.")
            goal=active_record(FitnessCategory,request.form.get("goal_id"),"fitness goal")
            trainer_id=request.form.get("trainer_id",type=int)
            if trainer_id and trainer_id not in [trainer.id for trainer in trainers]: raise ValueError("Choose an active trainer.")
            plan=settings.plan if settings else WorkoutPlan()
            plan.name=text(request.form,"name",True,150)
            plan.goal=goal.name
            plan.level=choice(request.form.get("level"),LEVELS,"difficulty level")
            db.session.add(plan);db.session.flush()
            settings=settings or WorkoutPlanSettings(plan_id=plan.id,created_by=current_user.id)
            settings.goal_id=goal.id;settings.duration=duration;settings.trainer_id=trainer_id
            settings.description=text(request.form,"description");settings.is_active="is_active" in request.form
            db.session.add(settings);db.session.flush()
            existing={day.day_number for day in settings.days}
            for day in list(settings.days):
                if day.day_number>duration: db.session.delete(day)
            for day_number in range(1,duration+1):
                if day_number not in existing: db.session.add(ExerciseSchedule(plan_id=plan.id,day_number=day_number))
            db.session.commit()
            return redirect(url_for("fitness.workout_schedule",plan_id=plan.id))
        except ValueError as exc: errors=failure(exc)
    values=request.form if request.method=="POST" else (dict(settings.__dict__,name=settings.plan.name,level=settings.plan.level) if settings else {"duration":30,"is_active":True})
    return errors_page("Edit workout plan" if plan_id else "Create workout plan",fields,values,errors,url_for("fitness.workouts"))


@bp.route("/fitness/workouts/<int:plan_id>/schedule",methods=["GET","POST"])
@staff_required
def workout_schedule(plan_id):
    settings=db.get_or_404(WorkoutPlanSettings,plan_id)
    editable=current_user.role=="admin" or settings.created_by==current_user.id
    day_number=request.args.get("day",1,type=int)
    day=ExerciseSchedule.query.filter_by(plan_id=plan_id,day_number=day_number).first_or_404()
    errors=[]
    if request.method=="POST":
        if not editable: abort(403)
        try:
            action=request.form.get("action","day")
            if action=="delete":
                item=db.get_or_404(ExerciseScheduleItem,request.form.get("item_id",type=int))
                if item.schedule_id!=day.id: abort(404)
                db.session.delete(item)
            elif action=="copy":
                targets=range(1,settings.duration+1) if request.form.get("copy_to")=="all" else [number(request.form.get("copy_to"),"Destination day",1,settings.duration,integer=True)]
                for target_number in targets:
                    if target_number==day_number: continue
                    target=ExerciseSchedule.query.filter_by(plan_id=plan_id,day_number=target_number).one()
                    if target.exercises or target.is_rest or target.title: continue
                    target.title,target.is_rest,target.instructions=day.title,day.is_rest,day.instructions
                    for source in day.exercises:
                        db.session.add(ExerciseScheduleItem(schedule_id=target.id,exercise_id=source.exercise_id,
                            sets=source.sets,reps=source.reps,weight_kg=source.weight_kg,
                            duration_minutes=source.duration_minutes,rest_seconds=source.rest_seconds,instructions=source.instructions))
            elif action=="exercise":
                if day.is_rest: raise ValueError("Turn off Rest day before adding exercises.")
                exercise=active_record(Exercise,request.form.get("exercise_id"),"exercise")
                item=db.get_or_404(ExerciseScheduleItem,request.form.get("item_id",type=int)) if request.form.get("item_id") else ExerciseScheduleItem(schedule_id=day.id)
                if item.schedule_id!=day.id: abort(404)
                item.exercise_id=exercise.id;item.sets=number(request.form.get("sets") or 0,"Sets",0,100,integer=True)
                item.reps=text(request.form,"reps",limit=80);item.weight_kg=number(request.form.get("weight_kg") or 0,"Weight",0,1000)
                item.duration_minutes=number(request.form.get("duration_minutes") or 0,"Duration",0,600)
                item.rest_seconds=number(request.form.get("rest_seconds") or 0,"Rest",0,3600,integer=True)
                item.instructions=text(request.form,"instructions")
                if not item.sets and not item.duration_minutes: raise ValueError("Enter sets or an exercise duration.")
                db.session.add(item)
            else:
                day.title=text(request.form,"title",limit=150);day.instructions=text(request.form,"day_instructions")
                rest="is_rest" in request.form
                if rest and day.exercises: raise ValueError("Remove scheduled exercises before marking a rest day.")
                day.is_rest=rest
            db.session.commit()
            return redirect(url_for("fitness.workout_schedule",plan_id=plan_id,day=day_number))
        except ValueError as exc: errors=failure(exc)
    item=db.get_or_404(ExerciseScheduleItem,request.args.get("edit",type=int)) if request.args.get("edit") else None
    if item and item.schedule_id!=day.id: abort(404)
    return render_template("fitness/workout_schedule.html",settings=settings,day=day,day_number=day_number,
        exercises=Exercise.query.filter_by(is_active=True).all(),errors=errors,editable=editable,item=item,
        values=form_values(item))


@bp.route("/fitness/plans/<kind>/<int:plan_id>/archive",methods=["POST"])
@staff_required
def archive_plan(kind,plan_id):
    if kind=="diet":
        plan=db.get_or_404(DietPlan,plan_id);edit_access(plan,"can_manage_diets")
    elif kind=="workout":
        plan=db.get_or_404(WorkoutPlanSettings,plan_id);edit_access(plan)
    else: abort(404)
    plan.is_active=False;db.session.commit()
    flash("Plan archived. Previous assignments and progress are preserved.","success")
    return redirect(url_for("fitness.diets" if kind=="diet" else "fitness.workouts"))


@bp.route("/fitness/members/<int:member_id>")
@staff_required
def member_detail(member_id):
    member=member_access(member_id)
    return render_template("fitness/member_detail.html",member=member,
        assessments=FitnessAssessment.query.filter_by(member_id=member_id).order_by(FitnessAssessment.assessed_on.desc(),FitnessAssessment.id.desc()).all(),
        assignments=MemberFitnessPlan.query.filter_by(member_id=member_id).order_by(MemberFitnessPlan.id.desc()).all())


@bp.route("/fitness/members/<int:member_id>/assessments/new",methods=["GET","POST"])
@staff_required
def assessment_form(member_id):
    member=member_access(member_id)
    assignments=MemberFitnessPlan.query.filter_by(member_id=member_id).order_by(MemberFitnessPlan.id.desc()).all()
    latest=FitnessAssessment.query.filter_by(member_id=member_id).order_by(FitnessAssessment.assessed_on.desc(),FitnessAssessment.id.desc()).first()
    fields=[field("assessed_on","Assessment date","date",required=True),
        field("kind","Assessment type","select",[("initial","Starting assessment"),("checkin","Progress check"),("final","Final assessment")],True),
        field("assignment_id","Related assignment (required for final)","select",[("","Not assigned yet")]+[(a.id,f"Plan #{a.id}: {a.start_date} to {a.end_date}") for a in assignments]),
        field("age","Age","number",required=True,min=5,max=120,step=1),
        field("gender","Gender","select",[(x,x) for x in ("Male","Female","Other")],True),
        field("joining_date","Joining date","date",required=True),
        *[field(key,MEASURE_LABELS[key],"number",required=key!="body_fat",min=1 if key!="body_fat" else 0,
                max=300 if key=="height_cm" else 100 if key=="body_fat" else 600,step=".1") for key in MEASURES],
        field("goal_id","Fitness goal","select",options(FitnessCategory),True),
        field("food_preference","Food preference","select",list(PREFERENCES.items()),True),
        field("eggs_allowed","Eggs allowed","checkbox"),field("diet_preference","Diet preference / preferred foods","textarea"),
        field("training_level","Training level","select",[(x,x.title()) for x in LEVELS],True),
        field("activity_level","Daily activity","select",[(x,x.replace("_"," ").title()) for x in ACTIVITY_LEVELS],True),
        *[field(key,label,"textarea") for key,label in [("experience","Workout experience"),("injuries","Existing injuries"),
         ("allergies","Food allergies (comma separated)"),("restrictions","Dietary restrictions (comma separated)"),
         ("dislikes","Food dislikes (comma separated)"),("health_limitations","Relevant health limitations"),
         ("trainer_instructions","Trainer instructions"),("remarks","Trainer remarks")]],
        field("photo","Assessment photo (optional, private JPG/PNG up to 2 MB)","file")]
    errors=[]
    if request.method=="POST":
        try:
            assessed_on=date.fromisoformat(text(request.form,"assessed_on",True))
            if assessed_on>date.today(): raise ValueError("An assessment cannot be dated in the future.")
            assignment_id=request.form.get("assignment_id",type=int)
            assignment=assignment_access(assignment_id) if assignment_id else None
            if assignment and assignment.member_id!=member_id: abort(403)
            kind=choice(request.form.get("kind"),("initial","checkin","final"),"assessment type")
            if kind=="final" and not assignment: raise ValueError("Select the assignment for this final assessment.")
            if assignment and not assignment.start_date<=assessed_on<=assignment.end_date:
                raise ValueError("Linked assessments must be dated within the assignment.")
            assessment=FitnessAssessment(member_id=member_id,trainer_id=current_user.id,assessed_on=assessed_on,
                assignment_id=assignment_id,kind=kind,goal_id=active_record(FitnessCategory,request.form.get("goal_id"),"fitness goal").id)
            assessment.age=number(request.form.get("age"),"Age",5,120,integer=True)
            assessment.gender=choice(request.form.get("gender"),("Male","Female","Other"),"gender")
            assessment.joining_date=date.fromisoformat(text(request.form,"joining_date",True))
            if assessment.joining_date>assessed_on: raise ValueError("Joining date cannot be after the assessment.")
            for key in MEASURES:
                setattr(assessment,key,number(request.form.get(key),MEASURE_LABELS[key],0 if key=="body_fat" else 1,
                    300 if key=="height_cm" else 100 if key=="body_fat" else 600,optional=key=="body_fat"))
            assessment.food_preference=choice(request.form.get("food_preference"),PREFERENCES,"food preference")
            assessment.eggs_allowed="eggs_allowed" in request.form
            if assessment.food_preference=="vegan" and assessment.eggs_allowed: raise ValueError("Vegan assessments cannot allow eggs.")
            assessment.training_level=choice(request.form.get("training_level"),LEVELS,"training level")
            assessment.activity_level=choice(request.form.get("activity_level"),ACTIVITY_LEVELS,"activity level")
            for key in ("experience","allergies","restrictions","dislikes","injuries","health_limitations","trainer_instructions","remarks","diet_preference"):
                setattr(assessment,key,text(request.form,key))
            assessment.photo=save_fitness_image(request.files.get("photo"))
            db.session.add(assessment);db.session.commit()
            flash("Assessment recorded as a dated history entry.","success")
            return redirect(url_for("fitness.member_detail",member_id=member_id))
        except ValueError as exc: errors=failure(exc)
    values=dict(latest.__dict__) if latest else {}
    values.update(assessed_on=date.today().isoformat(),kind=request.args.get("kind","initial"),
                  assignment_id=request.args.get("assignment_id",""))
    profile=member.profile
    if not latest:
        values.update(height_cm=profile.height_cm if profile else "",weight_kg=profile.weight_kg if profile else "",
            gender=profile.gender if profile else "",joining_date=member.created_at.date().isoformat(),
            age=(date.today().year-profile.dob.year-((date.today().month,date.today().day)<(profile.dob.month,profile.dob.day))) if profile and profile.dob else "")
    if request.method=="POST": values=request.form
    return errors_page(f"Fitness assessment: {member.name}",fields,values,errors,url_for("fitness.member_detail",member_id=member_id),
        extra=f"Member #{member.id}. Measurements are recorded in cm/kg and inches as labeled. Existing assessments are kept.")


@bp.route("/fitness/members/<int:member_id>/assign",methods=["GET","POST"])
@staff_required
def assign(member_id):
    if not can("can_assign_plans"): abort(403)
    member=member_access(member_id)
    assessments=FitnessAssessment.query.filter_by(member_id=member_id).order_by(FitnessAssessment.assessed_on.desc(),FitnessAssessment.id.desc()).all()
    trainers=User.query.filter_by(role="trainer",status="active").all() if current_user.role=="admin" else [current_user]
    if current_user.role=="admin": trainers=[current_user]+trainers
    diets=DietPlan.query.filter_by(is_active=True).order_by(DietPlan.name).all()
    workouts=WorkoutPlanSettings.query.filter_by(is_active=True).all()
    fields=[field("assessment_id","Starting assessment","select",[(a.id,f"{a.assessed_on}: {a.weight_kg} kg / {a.goal.name}") for a in assessments],True),
        field("diet_plan_id","Diet plan (optional)","select",[("","No diet plan")]+[(p.id,f"{p.name} / {p.duration} days / {PREFERENCES[p.category.preference]}") for p in diets]),
        field("workout_plan_id","Workout plan (optional)","select",[("","No workout plan")]+[(p.plan_id,f"{p.plan.name} / {p.duration} days") for p in workouts]),
        field("trainer_id","Assigned trainer","select",[(t.id,t.name) for t in trainers],True),
        field("start_date","Start date","date",required=True),
        field("duration","Plan duration","select",[(x,f"{x} days") for x in DURATIONS],True),
        field("health_review","Health / injury review and trainer instructions","textarea"),
        field("health_acknowledged","I reviewed the recorded injuries and health limitations","checkbox")]
    if current_user.role=="admin":
        fields += [field("override","Authorize a recorded food preference/restriction override","checkbox"),
                   field("override_reason","Override reason (required when overriding a conflict)","textarea")]
    errors=[];warnings=[]
    if request.method=="POST":
        try:
            if member.status!="active": raise ValueError("Activate the member account before assigning a plan.")
            if not request.form.get("assessment_id",type=int): abort(404)
            assessment=db.get_or_404(FitnessAssessment,request.form.get("assessment_id",type=int))
            if assessment.member_id!=member_id: abort(403)
            latest=assessments[0] if assessments else None
            if latest is None or latest.id!=assessment.id: raise ValueError("Use the latest assessment so current restrictions are checked.")
            duration=number(request.form.get("duration"),"Duration",7,30,integer=True)
            if duration not in DURATIONS: raise ValueError("Choose 7, 15 or 30 days.")
            start=date.fromisoformat(text(request.form,"start_date",True));end=start+timedelta(days=duration-1)
            if start<assessment.assessed_on: raise ValueError("The plan cannot start before its assessment.")
            diet=active_record(DietPlan,request.form.get("diet_plan_id"),"diet plan") if request.form.get("diet_plan_id") else None
            workout=active_record(WorkoutPlanSettings,request.form.get("workout_plan_id"),"workout plan") if request.form.get("workout_plan_id") else None
            if not diet and not workout: raise ValueError("Choose a diet plan, a workout plan, or both.")
            for plan in (diet,workout):
                if plan and plan.duration!=duration: raise ValueError("Each selected plan must match the assignment duration.")
                if plan and not plan.goal.is_active: raise ValueError("The plan's fitness goal is inactive.")
            if diet and not diet.category.is_active: raise ValueError("The diet category is inactive.")
            if diet and (len(diet.days)!=duration or any(not day.meals for day in diet.days)):
                raise ValueError("Complete the meal schedule for every day before assignment.")
            if workout and (len(workout.days)!=duration or any(not day.is_rest and not day.exercises for day in workout.days)):
                raise ValueError("Every workout day needs exercises or an explicit Rest day.")
            trainer_id=request.form.get("trainer_id",type=int)
            if trainer_id not in [trainer.id for trainer in trainers]: raise ValueError("Choose an authorized active trainer.")
            if trainer_id!=current_user.id and not TrainerMember.query.filter_by(trainer_id=trainer_id,member_id=member_id).first():
                raise ValueError("Assign this member to the selected trainer in Trainer access first.")
            if conflicting_assignments(member_id,start,end,bool(diet),bool(workout)):
                raise ValueError("An overlapping assignment already exists. Pause/cancel it first to retain its history.")
            diet_data=snapshot_diet(diet) if diet else None;workout_data=snapshot_workout(workout) if workout else None
            warnings=assignment_warnings(assessment,diet_data,workout_data)
            if any(p and p.goal_id!=assessment.goal_id for p in (diet,workout)):
                warnings.append("The plan fitness goal differs from the recorded assessment.")
            reason=text(request.form,"override_reason")
            if warnings and not (current_user.role=="admin" and "override" in request.form and len(reason)>=10):
                raise ValueError("Resolve the listed conflicts. Only Admin can authorize an override with a detailed reason.")
            health_review=text(request.form,"health_review")
            if (assessment.injuries or assessment.health_limitations) and ("health_acknowledged" not in request.form or not health_review):
                raise ValueError("Review the recorded health limitations and enter trainer instructions before assignment.")
            row=MemberFitnessPlan(member_id=member_id,diet_plan_id=diet.id if diet else None,
                workout_plan_id=workout.plan_id if workout else None,assessment_id=assessment.id,trainer_id=trainer_id,
                start_date=start,end_date=end,duration=duration,status="upcoming" if start>date.today() else "active",
                snapshot=dict(diet=diet_data,workout=workout_data,assessment=assessment_snapshot(assessment),
                              warnings=warnings,member_name=member.name,trainer_name=db.session.get(User,trainer_id).name),
                override_reason=reason if warnings else "",health_review=health_review)
            db.session.add(row);db.session.commit()
            flash("Fitness plan assigned. End date and immutable schedule history saved.","success")
            return redirect(url_for("fitness.assignment",assignment_id=row.id))
        except ValueError as exc: errors=failure(exc)
    return errors_page(f"Assign plans: {member.name}",fields,
        request.form if request.method=="POST" else {"start_date":date.today().isoformat(),"duration":30,"assessment_id":assessments[0].id if assessments else ""},
        errors+warnings,url_for("fitness.member_detail",member_id=member_id),
        extra="A dated fitness assessment is required. End date = start date + duration - 1 day. Plan updates never rewrite assignment history.")


@bp.route("/fitness/assignments/<int:assignment_id>",methods=["GET","POST"])
@staff_required
def assignment(assignment_id):
    row=assignment_access(assignment_id)
    if request.method=="POST":
        if not can("can_assign_plans"): abort(403)
        new_status=request.form.get("status")
        if new_status not in ("active","paused","completed","cancelled"): abort(400)
        if new_status=="active" and conflicting_assignments(row.member_id,row.start_date,row.end_date,
                bool(row.diet_plan_id),bool(row.workout_plan_id),exclude=row.id):
            flash("Another assignment overlaps this plan. Resolve it before resuming.","danger")
        else:
            row.status=new_status;db.session.commit();flash("Assignment status updated; progress history preserved.","success")
        return redirect(url_for("fitness.assignment",assignment_id=row.id))
    selected=request.args.get("date",row.start_date.isoformat())
    try: on=date.fromisoformat(selected)
    except ValueError: abort(400)
    if not row.start_date<=on<=row.end_date: abort(400)
    return render_template("fitness/assignment.html",assignment=row,progress=day_progress(row,on),
        dates=[row.start_date+timedelta(days=i) for i in range(row.duration)],on=on)


@bp.route("/member/fitness")
def my_fitness():
    if current_user.role!="member": abort(403)
    assignments=MemberFitnessPlan.query.filter_by(member_id=current_user.id).order_by(MemberFitnessPlan.start_date.desc(),MemberFitnessPlan.id.desc()).all()
    row=next((item for item in assignments if item.id==request.args.get("assignment_id",type=int)),None)
    if request.args.get("assignment_id") and not row: abort(404)
    row=row or next((item for item in assignments if assignment_state(item)=="active"),None) or (assignments[0] if assignments else None)
    if not row:
        return render_template("fitness/member.html",assignment=None,assignments=assignments)
    selected=request.args.get("date")
    try: on=date.fromisoformat(selected) if selected else min(max(date.today(),row.start_date),row.end_date)
    except ValueError: abort(400)
    if not row.start_date<=on<=row.end_date: abort(400)
    progress=day_progress(row,on)
    logs=DailyFitnessLog.query.filter_by(assignment_id=row.id).filter(DailyFitnessLog.weight_kg.isnot(None)).order_by(DailyFitnessLog.date.desc()).first()
    assessment=FitnessAssessment.query.filter_by(member_id=row.member_id).filter(FitnessAssessment.assessed_on<=date.today()).order_by(FitnessAssessment.assessed_on.desc(),FitnessAssessment.id.desc()).first()
    log_is_latest=logs and (not assessment or logs.date>assessment.assessed_on or
        (logs.date==assessment.assessed_on and logs.updated_at>=assessment.created_at))
    current_weight=logs.weight_kg if log_is_latest else assessment.weight_kg if assessment else row.assessment.weight_kg
    return render_template("fitness/member.html",assignment=row,assignments=assignments,progress=progress,on=on,
        current_weight=current_weight,
        elapsed=min(row.duration,max(0,(date.today()-row.start_date).days+1)),
        remaining=min(row.duration,max(0,(row.end_date-date.today()).days+1)),
        calendar=[day_progress(row,row.start_date+timedelta(days=i)) for i in range(row.duration)])


@bp.route("/member/fitness/<int:assignment_id>/track",methods=["POST"])
def track(assignment_id):
    if current_user.role!="member": abort(403)
    row=assignment_access(assignment_id)
    try:
        on=date.fromisoformat(text(request.form,"date",True))
        if on>date.today() or not row.start_date<=on<=row.end_date:
            raise ValueError("You can record activities only on elapsed dates within your plan.")
        if row.status in ("paused","cancelled","completed"):
            raise ValueError("This assignment is paused or closed. Tracking is unavailable.")
        log=DailyFitnessLog.query.filter_by(member_id=current_user.id,assignment_id=row.id,date=on).first()
        log=log or DailyFitnessLog(member_id=current_user.id,assignment_id=row.id,date=on)
        action=request.form.get("action")
        if action=="activity":
            _,diet,workout=schedule_for(row,on)
            kind=request.form.get("kind");key=request.form.get("activity_key")
            allowed={item["key"] for item in (diet.get("meals",[]) if kind=="meal" else workout.get("exercises",[]) if kind=="exercise" else [])}
            if key not in allowed: abort(400)
            if request.form.get("completed") not in ("0","1"): abort(400)
            db.session.add(log);db.session.flush()
            completion=FitnessActivityCompletion.query.filter_by(log_id=log.id,kind=kind,activity_key=key).first()
            completion=completion or FitnessActivityCompletion(log_id=log.id,kind=kind,activity_key=key)
            completion.completed=request.form["completed"]=="1";db.session.add(completion)
        elif action=="daily":
            log.water_litres=number(request.form.get("water_litres") or 0,"Water intake",0,20)
            log.weight_kg=number(request.form.get("weight_kg"),"Weight",1,600,optional=True)
            log.remarks=text(request.form,"remarks")
            db.session.add(log)
        else: abort(400)
        db.session.commit()
    except (ValueError,IntegrityError) as exc:
        db.session.rollback()
        flash(str(exc) if isinstance(exc,ValueError) else "Activity was updated in another request. Refresh to see the saved result.","warning")
        return redirect(url_for("fitness.my_fitness",assignment_id=row.id))
    return redirect(url_for("fitness.my_fitness",assignment_id=row.id,date=on.isoformat()))


@bp.route("/fitness/reports/<int:assignment_id>",methods=["GET","POST"])
def report(assignment_id):
    row=assignment_access(assignment_id)
    try:
        start=date.fromisoformat(request.args["from"]) if request.args.get("from") else row.start_date
        payload=progress_report(row,start=start)
    except ValueError: abort(400)
    if request.method=="POST":
        if current_user.role not in ("admin","trainer"): abort(403)
        saved=MonthlyProgress(assignment_id=row.id,member_id=row.member_id,created_by=current_user.id,
            period_start=date.fromisoformat(payload["start"]),period_end=date.fromisoformat(payload["end"]),payload=payload)
        db.session.add(saved);db.session.commit()
        flash("Report snapshot saved. Later activity updates will not change this saved report.","success")
        return redirect(url_for("fitness.saved_report",report_id=saved.id))
    return render_template("fitness/report.html",assignment=row,report=payload,saved=None,
        history=MonthlyProgress.query.filter_by(assignment_id=row.id).order_by(MonthlyProgress.id.desc()).all())


@bp.route("/fitness/reports/saved/<int:report_id>")
def saved_report(report_id):
    saved=db.get_or_404(MonthlyProgress,report_id);member_access(saved.member_id)
    row=assignment_access(saved.assignment_id)
    return render_template("fitness/report.html",assignment=row,report=saved.payload,saved=saved,
        history=MonthlyProgress.query.filter_by(assignment_id=row.id).order_by(MonthlyProgress.id.desc()).all())


@bp.route("/fitness/forms")
@staff_required
def forms():
    members=staff_members()
    return render_template("fitness/forms.html",members=members)


@bp.route("/fitness/media/assessment/<int:assessment_id>")
def assessment_photo(assessment_id):
    assessment=db.get_or_404(FitnessAssessment,assessment_id);member_access(assessment.member_id)
    if not assessment.photo: abort(404)
    return private_image(assessment.photo)


@bp.route("/fitness/media/exercise/<int:exercise_id>")
def exercise_photo(exercise_id):
    exercise=db.get_or_404(Exercise,exercise_id)
    if current_user.role=="member":
        assignments=MemberFitnessPlan.query.filter_by(member_id=current_user.id).all()
        if not any(any(item["exercise_id"]==exercise_id for day in (a.snapshot.get("workout") or {}).get("days",[])
                       for item in day["exercises"]) for a in assignments): abort(403)
    if not exercise.image: abort(404)
    return private_image(exercise.image)


def private_image(filename):
    if not re.fullmatch(r"[0-9a-f]{32}\.jpg",filename): abort(404)
    folder=current_app.config.get("FITNESS_UPLOAD_FOLDER",os.path.join(current_app.instance_path,"fitness_uploads"))
    if not os.path.isfile(os.path.join(folder,filename)): abort(404)
    response=send_file(os.path.join(folder,filename),mimetype="image/jpeg")
    response.headers["Cache-Control"]="private, no-store"
    response.headers["X-Content-Type-Options"]="nosniff"
    return response


@bp.route("/fitness/print/assessment/<int:assessment_id>")
def print_assessment(assessment_id):
    assessment=db.get_or_404(FitnessAssessment,assessment_id);member_access(assessment.member_id)
    from fitness_pdf import assessment_document, build_pdf
    document=assessment_document(assessment)
    if request.args.get("format")=="pdf": return pdf_response(build_pdf(document),f"fitzone-assessment-{assessment.id}.pdf")
    return render_template("fitness/print.html",document=document,download=url_for("fitness.print_assessment",assessment_id=assessment.id,format="pdf"))


@bp.route("/fitness/print/<kind>/<int:assignment_id>")
def print_plan(kind,assignment_id):
    if kind not in ("diet","workout","progress"): abort(404)
    row=assignment_access(assignment_id)
    from fitness_pdf import plan_document, report_document, build_pdf
    if kind=="progress":
        saved_id=request.args.get("saved",type=int)
        saved=db.get_or_404(MonthlyProgress,saved_id) if saved_id else None
        if saved and saved.assignment_id!=row.id: abort(403)
        document=report_document(saved.payload if saved else progress_report(row),row)
    else:
        if not row.snapshot.get(kind): abort(404)
        document=plan_document(row,kind)
    if request.args.get("format")=="pdf": return pdf_response(build_pdf(document),f"fitzone-{kind}-plan-{row.id}.pdf")
    return render_template("fitness/print.html",document=document,
        download=url_for("fitness.print_plan",kind=kind,assignment_id=row.id,format="pdf",saved=request.args.get("saved")))


def pdf_response(buffer,name):
    response=send_file(buffer,mimetype="application/pdf",as_attachment=True,download_name=name)
    response.headers["Cache-Control"]="private, no-store"
    return response

