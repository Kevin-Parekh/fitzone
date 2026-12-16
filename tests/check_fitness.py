"""Diet & Fitness acceptance/regression checks, with an isolated SQLite database."""
import io
import os
import re
import sys
import tempfile
import unittest
import uuid
import shutil
import subprocess
from datetime import date, timedelta
from pathlib import Path
from PIL import Image
from flask import g

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
temporary=tempfile.TemporaryDirectory(prefix="fitzone-fitness-check-",dir=ROOT)
os.environ["DATABASE_URL"]="sqlite:///"+(Path(temporary.name)/"checks.db").as_posix()
from app import app
from models import *
from fitness_service import initialize_fitness,progress_report,assignment_state
from seed import seed
app.config.update(TESTING=True,FITNESS_UPLOAD_FOLDER=str(Path(temporary.name)/"private"),
                  FOOD_PHOTO_FOLDER=str(Path(temporary.name)/"food-photos"),
                  QRCODE_FOLDER=str(Path(temporary.name)/"qr"))
with app.app_context():
    assert Path(db.engine.url.database).resolve().is_relative_to(Path(temporary.name))
    seed()
    initialize_fitness()

class FitnessTests(unittest.TestCase):
    def setUp(self):
        self.context=app.app_context();self.context.push()
        self.client=app.test_client()
        self.admin=User.query.filter_by(role="admin").first()
        self.suffix=uuid.uuid4().hex[:10]
        next_id=(db.session.query(db.func.max(User.id)).scalar() or 0)+1
        self.member=User(name="Fitness Member "+self.suffix,mobile=str(7000000000+next_id),role="member",status="active")
        self.other=User(name="Other Member "+self.suffix,mobile=str(7000000001+next_id),role="member",status="active")
        for user in (self.member,self.other):
            user.set_password("member-test-password")
            db.session.add(user)
        db.session.flush()
        db.session.add_all([MemberProfile(user_id=self.member.id),MemberProfile(user_id=self.other.id)])
        self.goal=FitnessCategory.query.filter_by(name="General Fitness").one()
        self.category=DietCategory.query.filter_by(preference="vegan").first()
        self.exercise_category=ExerciseCategory.query.filter_by(name="Full Body").one()
        self.food=FoodItem(name="Oats "+self.suffix,preference="vegan",base_quantity=100,unit="grams",
                           calories=100,protein=10,carbs=15,fat=2,allergens="oats",is_active=True)
        self.exercise=Exercise(name="Squat "+self.suffix,category_id=self.exercise_category.id,level="beginner",
                               target_muscle="Legs",instructions="Use trainer guidance.",safety_notes="Follow the recorded limitations.",is_active=True)
        self.trainer=User(name="Trainer "+self.suffix,mobile="8"+str(int(self.suffix,16))[-9:].zfill(9),role="trainer",status="active")
        self.trainer.set_password("trainer-test-password")
        db.session.add_all([self.food,self.exercise,self.trainer]);db.session.flush()
        self.access=TrainerAccess(user_id=self.trainer.id,can_manage_diets=True,can_assign_plans=True)
        db.session.add_all([self.access,TrainerMember(trainer_id=self.trainer.id,member_id=self.member.id)])
        # Close preceding fixtures for this member without dropping any history.
        for old in MemberFitnessPlan.query.filter_by(member_id=self.member.id).all(): old.status="cancelled"
        db.session.commit()
        self.as_user(self.admin)
        self.start=date.today()-timedelta(days=6)

    def tearDown(self):
        db.session.rollback();db.session.remove();self.context.pop()

    def as_user(self,user):
        with self.client.session_transaction() as session:
            session["_user_id"]=str(user.id);session["_fresh"]=True
        g.pop("_login_user",None)

    def csrf(self):
        page=self.client.get("/")
        return re.search(rb'name="csrf-token" content="([^"]+)"',page.data).group(1).decode()

    def post(self,path,data=None,expected=302):
        data=dict(data or {});data["csrf_token"]=self.csrf()
        response=self.client.post(path,data=data)
        self.assertEqual(response.status_code,expected,(path,response.status_code,response.get_data(as_text=True)[-500:]))
        return response

    def assessment(self,**updates):
        data=dict(assessed_on=self.start.isoformat(),kind="initial",height_cm=175,weight_kg=80,target_weight=75,
            chest=40,waist=36,hip=38,arm=13,age=26,gender="Male",joining_date=(self.start-timedelta(days=100)).isoformat(),
            goal_id=self.goal.id,food_preference="vegan",training_level="beginner",activity_level="moderate")
        data.update(updates)
        self.post(f"/fitness/members/{self.member.id}/assessments/new",data)
        return FitnessAssessment.query.filter_by(member_id=self.member.id).order_by(FitnessAssessment.id.desc()).first()

    def diet(self,duration=7,food=None):
        response=self.post("/fitness/diets/new",dict(name="Diet "+self.suffix,goal_id=self.goal.id,
            category_id=self.category.id,duration=duration,is_active="1",calories_target=2000,
            protein_target=100,carbs_target=200,fat_target=60,water_target=2.5))
        plan_id=int(re.search(r"/diets/(\d+)/schedule",response.location).group(1))
        plan=db.session.get(DietPlan,plan_id)
        self.post(f"/fitness/diets/{plan.id}/schedule?day=1",dict(action="meal",name="Breakfast",category="Breakfast",
            meal_time="08:00",food_id=str((food or self.food).id),quantity="100",instructions="Follow the assigned quantity."))
        self.post(f"/fitness/diets/{plan.id}/schedule?day=1",dict(action="copy",copy_to="all"))
        return plan

    def workout(self,duration=7):
        response=self.post("/fitness/workouts/new",dict(name="Workout "+self.suffix,goal_id=self.goal.id,
            level="beginner",duration=duration,is_active="1",trainer_id=self.trainer.id,description="A scheduled training plan."))
        plan_id=int(re.search(r"/workouts/(\d+)/schedule",response.location).group(1))
        for day in range(7,duration+1,7):
            self.post(f"/fitness/workouts/{plan_id}/schedule?day={day}",dict(action="day",title="Recovery",is_rest="1"))
        self.post(f"/fitness/workouts/{plan_id}/schedule?day=1",dict(action="exercise",exercise_id=self.exercise.id,
            sets=3,reps="12",weight_kg=5,duration_minutes=0,rest_seconds=60,instructions="Controlled repetitions."))
        self.post(f"/fitness/workouts/{plan_id}/schedule?day=1",dict(action="copy",copy_to="all"))
        return db.session.get(WorkoutPlanSettings,plan_id)

    def assign(self,diet=None,workout=None,assessment=None,**updates):
        assessment=assessment or self.assessment()
        data=dict(assessment_id=assessment.id,diet_plan_id=diet.id if diet else "",
            workout_plan_id=workout.plan_id if workout else "",trainer_id=self.trainer.id,
            start_date=self.start.isoformat(),duration=diet.duration if diet else workout.duration)
        data.update(updates)
        response=self.post(f"/fitness/members/{self.member.id}/assign",data)
        return db.session.get(MemberFitnessPlan,int(response.location.rsplit("/",1)[1]))

    def test_category_defaults_and_add_edit_archive(self):
        self.assertEqual(FitnessCategory.query.filter(FitnessCategory.name.in_(["Weight Loss","Weight Gain","Muscle Building","General Fitness","Strength Training"])).count(),5)
        self.assertEqual(len(set(c.preference for c in DietCategory.query.all())),3)
        self.post("/fitness/catalog/goals",dict(name="Mobility "+self.suffix,is_active="1"))
        category=FitnessCategory.query.filter_by(name="Mobility "+self.suffix).one()
        self.post(f"/fitness/catalog/goals/{category.id}/archive")
        self.assertFalse(category.is_active)

    def test_admin_pages_and_all_forms_render(self):
        for path in ["/fitness","/fitness/catalog/goals","/fitness/catalog/diets","/fitness/catalog/foods",
            "/fitness/catalog/exercise-categories","/fitness/trainers","/fitness/diets","/fitness/diets/new",
            "/fitness/exercises","/fitness/workouts","/fitness/workouts/new","/fitness/forms",
            f"/fitness/members/{self.member.id}",f"/fitness/members/{self.member.id}/assessments/new",
            f"/fitness/members/{self.member.id}/assign"]:
            response=self.client.get(path)
            self.assertEqual(response.status_code,200,path)

    def test_7_15_and_30_day_diet_and_workout_schedules(self):
        for duration in (7,15,30):
            diet=self.diet(duration);workout=self.workout(duration)
            db.session.expire_all()
            self.assertEqual(len(diet.days),duration)
            self.assertTrue(all(day.meals for day in diet.days))
            self.assertEqual(len(workout.days),duration)
            self.assertTrue(all(day.is_rest or day.exercises for day in workout.days))
            self.assertEqual(sum(day.is_rest for day in workout.days),duration//7)

    def test_food_preference_and_egg_validation(self):
        diet=self.diet()
        chicken=FoodItem(name="Chicken "+self.suffix,preference="non_vegetarian",base_quantity=100,unit="grams",
                          calories=100,protein=20,carbs=0,fat=2,is_active=True)
        egg=FoodItem(name="Egg "+self.suffix,preference="vegetarian",contains_eggs=True,base_quantity=1,
                      unit="pieces",calories=70,protein=6,carbs=0,fat=5,is_active=True)
        db.session.add_all([chicken,egg]);db.session.commit()
        for food in (chicken,egg):
            response=self.post(f"/fitness/diets/{diet.id}/schedule?day=2",
                dict(action="meal",name="Restricted meal",category="Lunch",meal_time="12:00",
                     food_id=str(food.id),quantity=1),expected=200)
            self.assertIn(b"not permitted",response.data)
        response=self.post("/fitness/catalog/foods",dict(name="Bad vegan "+self.suffix,preference="vegan",
            contains_eggs="1",base_quantity=1,unit="pieces",is_active="1"),expected=200)
        self.assertIn(b"cannot contain eggs",response.data)

    def test_multiple_foods_and_nutrition_scaling(self):
        diet=self.diet()
        self.post(f"/fitness/diets/{diet.id}/schedule?day=1",dict(action="meal",name="Lunch",category="Lunch",
            meal_time="13:00",food_id=[str(self.food.id),str(self.food.id)],quantity=["50","200"]))
        from fitness_service import meal_snapshot
        meal=DietMeal.query.join(DietSchedule).filter(DietSchedule.plan_id==diet.id,DietMeal.name=="Lunch").one()
        summary=meal_snapshot(meal)
        self.assertEqual(len(summary["foods"]),2)
        self.assertEqual(summary["calories"],250)
        self.assertEqual(summary["protein"],25)

    def test_assessment_required_and_invalid_duration_rejected(self):
        diet=self.diet()
        response=self.post(f"/fitness/members/{self.other.id}/assign",dict(diet_plan_id=diet.id,duration=7,
            start_date=self.start.isoformat(),trainer_id=self.admin.id),expected=404)
        self.post("/fitness/diets/new",dict(name="Invalid",goal_id=self.goal.id,category_id=self.category.id,
            duration=14,is_active="1"),expected=200)
        self.assertFalse(DietPlan.query.filter_by(name="Invalid").first())

    def test_allergy_restriction_override_admin_only(self):
        diet=self.diet();assessment=self.assessment(allergies="oats")
        data=dict(assessment_id=assessment.id,diet_plan_id=diet.id,trainer_id=self.trainer.id,
                  duration=7,start_date=self.start.isoformat(),override="1",override_reason="Reviewed specific food restriction with member.")
        self.as_user(self.trainer)
        denied=self.post(f"/fitness/members/{self.member.id}/assign",data,expected=200)
        self.assertIn(b"Only Admin",denied.data)
        self.as_user(self.admin)
        assignment=self.assign(diet=diet,assessment=assessment,override="1",override_reason=data["override_reason"])
        self.assertTrue(assignment.override_reason)
        self.assertTrue(assignment.snapshot["warnings"])

    def test_health_review_required(self):
        diet=self.diet();assessment=self.assessment(injuries="Knee discomfort")
        denied=self.post(f"/fitness/members/{self.member.id}/assign",dict(assessment_id=assessment.id,diet_plan_id=diet.id,
            trainer_id=self.trainer.id,duration=7,start_date=self.start.isoformat()),expected=200)
        self.assertIn(b"health limitations",denied.data)
        assignment=self.assign(diet=diet,assessment=assessment,health_acknowledged="1",health_review="Trainer reviewed the recorded limitations.")
        self.assertTrue(assignment.health_review)

    def test_assignment_end_date_and_separate_plans(self):
        diet=self.diet();workout=self.workout();assessment=self.assessment()
        diet_assignment=self.assign(diet=diet,assessment=assessment)
        workout_assignment=self.assign(workout=workout,assessment=assessment)
        self.assertEqual(diet_assignment.end_date,self.start+timedelta(days=6))
        self.assertNotEqual(diet_assignment.id,workout_assignment.id)

    def test_inactive_and_incomplete_plans_not_assignable(self):
        diet=self.diet();assessment=self.assessment()
        self.post(f"/fitness/plans/diet/{diet.id}/archive")
        response=self.post(f"/fitness/members/{self.member.id}/assign",dict(assessment_id=assessment.id,diet_plan_id=diet.id,
            trainer_id=self.trainer.id,duration=7,start_date=self.start.isoformat()),expected=200)
        self.assertIn(b"active diet plan",response.data)
        diet.is_active=True
        db.session.delete(diet.days[-1].meals[0]);db.session.commit()
        response=self.post(f"/fitness/members/{self.member.id}/assign",dict(assessment_id=assessment.id,diet_plan_id=diet.id,
            trainer_id=self.trainer.id,duration=7,start_date=self.start.isoformat()),expected=200)
        self.assertIn(b"every day before assignment",response.data)

    def test_overlapping_assignments_and_resume_preserve_history(self):
        diet=self.diet();assessment=self.assessment()
        original=self.assign(diet=diet,assessment=assessment)
        response=self.post(f"/fitness/members/{self.member.id}/assign",dict(assessment_id=assessment.id,diet_plan_id=diet.id,
            trainer_id=self.trainer.id,duration=7,start_date=self.start.isoformat()),expected=200)
        self.assertIn(b"overlapping assignment",response.data)
        self.post(f"/fitness/assignments/{original.id}",dict(status="paused"))
        replacement=self.assign(diet=diet,assessment=assessment)
        self.post(f"/fitness/assignments/{original.id}",dict(status="active"))
        self.assertEqual(original.status,"paused")
        self.assertEqual(replacement.status,"active")
        self.assertEqual(MemberFitnessPlan.query.filter_by(member_id=self.member.id).count(),2)

    def test_javascript_and_report_data(self):
        assignment=self.assign(diet=self.diet())
        response=self.client.get(f"/fitness/reports/{assignment.id}")
        self.assertIn(b'id="fitnessReportData"',response.data)
        self.assertIn(b'fitness-report.js',response.data)
        node=shutil.which("node")
        if node:
            for filename in ("fitness.js","fitness-report.js"):
                result=subprocess.run([node,"--check",str(ROOT/"static"/"js"/filename)],capture_output=True,text=True)
                self.assertEqual(result.returncode,0,result.stderr)

    def test_member_ownership_and_read_only_plans(self):
        assignment=self.assign(diet=self.diet(),workout=self.workout())
        self.as_user(self.member)
        for path in ["/fitness","/fitness/diets/new",f"/fitness/assignments/{assignment.id}"]:
            self.assertEqual(self.client.get(path).status_code,403,path)
        self.assertEqual(self.client.get("/member/fitness").status_code,200)
        self.as_user(self.other)
        for path in [f"/fitness/reports/{assignment.id}",f"/fitness/print/diet/{assignment.id}",
                     f"/fitness/print/assessment/{assignment.assessment_id}"]:
            self.assertEqual(self.client.get(path).status_code,403,path)
        self.post(f"/member/fitness/{assignment.id}/track",dict(action="daily",date=self.start.isoformat()),expected=403)

    def test_trainer_permissions_and_member_scope(self):
        self.as_user(self.trainer)
        self.assertEqual(self.client.get("/fitness").status_code,200)
        self.assertEqual(self.client.get(f"/fitness/members/{self.other.id}").status_code,403)
        self.post("/fitness/catalog/goals",dict(name="Unauthorized"),expected=403)
        self.post("/fitness/exercises",dict(name="Unauthorized"),expected=403)
        self.access.can_manage_diets=False;self.access.can_assign_plans=False;db.session.commit()
        self.assertEqual(self.client.get("/fitness/diets/new").status_code,403)
        self.assertEqual(self.client.get(f"/fitness/members/{self.member.id}/assign").status_code,403)

    def test_daily_completions_idempotent_and_report_totals(self):
        assignment=self.assign(diet=self.diet(),workout=self.workout())
        self.as_user(self.member)
        meal=assignment.snapshot["diet"]["days"][0]["meals"][0]["key"]
        exercise=assignment.snapshot["workout"]["days"][0]["exercises"][0]["key"]
        for _ in range(2):
            self.post(f"/member/fitness/{assignment.id}/track",dict(action="activity",date=self.start.isoformat(),
                kind="meal",activity_key=meal,completed="1"))
        self.post(f"/member/fitness/{assignment.id}/track",dict(action="activity",date=self.start.isoformat(),
            kind="exercise",activity_key=exercise,completed="1"))
        self.post(f"/member/fitness/{assignment.id}/track",dict(action="daily",date=self.start.isoformat(),
            water_litres=2.5,weight_kg=79,remarks="Completed scheduled activities."))
        self.assertEqual(DailyFitnessLog.query.filter_by(assignment_id=assignment.id,date=self.start).count(),1)
        log=DailyFitnessLog.query.filter_by(assignment_id=assignment.id,date=self.start).one()
        self.assertEqual(len(log.completions),2)
        self.assertEqual(log.water_litres,2.5)
        report=progress_report(assignment)
        self.assertEqual((report["meals_done"],report["meals"],report["diet_pct"]),(1,7,14.3))
        self.assertEqual((report["exercises_done"],report["exercises"],report["workout_pct"]),(1,6,16.7))
        db.session.add(Attendance(member_id=self.member.id,date=self.start,method="manual"));db.session.commit()
        report=progress_report(assignment)
        self.assertEqual((report["attendance"],report["elapsed_days"],report["attendance_pct"]),(1,7,14.3))
        self.assertIsNone(report["final"])
        self.assertTrue(all(row["final"] is None for row in report["measurements"]))

    def test_future_dates_and_forged_activity_rejected(self):
        assignment=self.assign(diet=self.diet())
        self.as_user(self.member)
        self.post(f"/member/fitness/{assignment.id}/track",dict(action="activity",date=self.start.isoformat(),
            kind="meal",activity_key="meal-unknown",completed="1"),expected=400)
        self.post(f"/member/fitness/{assignment.id}/track",dict(action="daily",date=(date.today()+timedelta(days=1)).isoformat(),
            water_litres=2))
        self.assertEqual(DailyFitnessLog.query.filter_by(assignment_id=assignment.id).count(),0)

    def test_plan_edits_preserve_snapshot_and_previous_assignment(self):
        diet=self.diet();assignment=self.assign(diet=diet)
        original_name=assignment.snapshot["diet"]["name"]
        original_calories=assignment.snapshot["diet"]["days"][0]["meals"][0]["calories"]
        diet.name="Changed library plan";self.food.calories=9999;db.session.commit()
        db.session.expire_all()
        self.assertEqual(assignment.snapshot["diet"]["name"],original_name)
        self.assertEqual(assignment.snapshot["diet"]["days"][0]["meals"][0]["calories"],original_calories)
        self.post(f"/fitness/assignments/{assignment.id}",dict(status="paused"))
        self.as_user(self.member)
        self.post(f"/member/fitness/{assignment.id}/track",dict(action="daily",date=self.start.isoformat(),water_litres=1))
        self.assertEqual(DailyFitnessLog.query.filter_by(assignment_id=assignment.id).count(),0)

    def test_final_assessment_and_saved_report_immutable(self):
        assignment=self.assign(diet=self.diet())
        final=self.assessment(kind="final",assessed_on=date.today().isoformat(),assignment_id=assignment.id,weight_kg=77,waist=34,remarks="Recorded follow-up.")
        report=progress_report(assignment)
        self.assertEqual(next(row for row in report["measurements"] if row["key"]=="weight_kg")["difference"],-3)
        response=self.post(f"/fitness/reports/{assignment.id}")
        saved_id=int(response.location.rsplit("/",1)[1]);saved=db.session.get(MonthlyProgress,saved_id)
        final.remarks="Changed later";db.session.commit()
        self.assertEqual(saved.payload["trainer_remarks"],"Recorded follow-up.")
        self.assertEqual(self.client.get(response.location).status_code,200)
        self.assertEqual(self.client.get(f"/fitness/print/progress/{assignment.id}?format=pdf&saved={saved_id}").status_code,200)

    def test_all_four_pdf_exports_and_print_views(self):
        self.food.name = "Rolled oats"
        db.session.commit()
        assignment=self.assign(diet=self.diet(30),workout=self.workout(30))
        output=ROOT/"tmp"/"fitness-qa";output.mkdir(parents=True,exist_ok=True)
        for kind,path in [("assessment",f"/fitness/print/assessment/{assignment.assessment_id}"),
                ("diet",f"/fitness/print/diet/{assignment.id}"),("workout",f"/fitness/print/workout/{assignment.id}"),
                ("progress",f"/fitness/print/progress/{assignment.id}")]:
            print_view = self.client.get(path)
            self.assertEqual(print_view.status_code,200)
            response=self.client.get(path+"?format=pdf")
            self.assertEqual(response.status_code,200,kind)
            self.assertTrue(response.data.startswith(b"%PDF"))
            self.assertIn("no-store",response.headers["Cache-Control"])
            if kind == "diet":
                self.assertIn(b'/media/diet/rolled-oats.webp', print_view.data)
                self.assertIn(b'/Subtype /Image', response.data)
            (output/(kind+".pdf")).write_bytes(response.data)

    def test_food_photo_upload_appears_in_assigned_plan(self):
        image=io.BytesIO()
        Image.new("RGB",(100,100),"orange").save(image,format="PNG")
        image.seek(0)
        fields=dict(record_id=self.food.id,name=self.food.name,preference="vegan",base_quantity=100,
            unit="grams",is_active="1",photo=(image,"food.png"))
        self.post("/fitness/catalog/foods",fields)
        photo=FoodPhoto.query.filter_by(food_id=self.food.id).one()
        assignment=self.assign(diet=self.diet())
        self.as_user(self.member)
        page=self.client.get(f"/member/fitness?assignment={assignment.id}&date={self.start.isoformat()}")
        self.assertIn(f"/food-photos/{photo.id}.jpg".encode(),page.data)
        response=self.client.get(f"/food-photos/{photo.id}.jpg")
        self.assertEqual(response.status_code,200)
        self.assertTrue(response.data.startswith(bytes.fromhex("ffd8")))
        response.close()

    def test_upload_validation_and_private_assessment_photo(self):
        assessment=self.assessment()
        image=io.BytesIO();Image.new("RGB",(80,100),"orange").save(image,format="PNG");image.seek(0)
        from fitness_service import save_fitness_image
        from werkzeug.datastructures import FileStorage
        assessment.photo=save_fitness_image(FileStorage(stream=image,filename="before.png"))
        db.session.commit()
        response=self.client.get(f"/fitness/media/assessment/{assessment.id}")
        self.assertEqual(response.status_code,200)
        self.assertIn("no-store",response.headers["Cache-Control"])
        response.get_data();response.close()
        self.as_user(self.other)
        self.assertEqual(self.client.get(f"/fitness/media/assessment/{assessment.id}").status_code,403)
        with self.assertRaises(ValueError):
            save_fitness_image(FileStorage(stream=io.BytesIO(b"<script>alert(1)</script>"),filename="fake.jpg"))

    def test_csrf_foreign_keys_and_legacy_workout_guard(self):
        self.assertEqual(db.session.execute(db.text("PRAGMA foreign_keys")).scalar(),1)
        self.assertEqual(self.client.post("/fitness/catalog/goals",data={"name":"No CSRF"}).status_code,400)
        settings=self.workout()
        self.assertEqual(self.client.get(f"/admin/workouts/{settings.plan_id}/edit").location,
                         f"/fitness/workouts/{settings.plan_id}/edit")
        self.assertEqual(self.client.get(f"/admin/workouts/{settings.plan_id}/assign").location,"/fitness")
        self.post(f"/admin/workouts/{settings.plan_id}/delete")
        self.assertIsNotNone(db.session.get(WorkoutPlan,settings.plan_id))
        self.assertEqual(self.client.get("/admin").status_code,200)
        self.assertEqual(self.client.get("/admin/payments/new").status_code,200)
        self.assertEqual(self.client.get("/payments/demo").status_code,200)

if __name__=="__main__":
    try:
        result=unittest.main(verbosity=2,exit=False).result
        if not result.wasSuccessful(): raise SystemExit(1)
    finally:
        with app.app_context(): db.session.remove();db.engine.dispose()
        temporary.cleanup()
