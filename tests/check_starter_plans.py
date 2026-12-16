"""Public plan catalogue acceptance checks in a disposable database."""
import re
import unittest
from flask import g
from check_fitness import app, db, temporary, User, Plan, DietPlan, WorkoutPlanSettings, FoodItem, Exercise, FitnessAssessment, MemberFitnessPlan, FitnessProgramTemplate
from fitness_starters import install_starter_plans, public_programs, public_templates, PROGRAMS
from fitness_service import food_suitable, meal_snapshot

class StarterPlansTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with app.app_context():
            cls.before_monthly=Plan.query.filter_by(name="Monthly").one().price
            cls.added=install_starter_plans()

    def setUp(self):
        self.context=app.app_context();self.context.push()
        self.client=app.test_client()

    def tearDown(self):
        db.session.rollback();db.session.remove();self.context.pop()

    def test_complete_catalogue_and_preferences(self):
        self.assertEqual(self.added["diets"],45)
        self.assertEqual(self.added["workouts"],15)
        self.assertEqual(FitnessProgramTemplate.query.count(),45)
        self.assertEqual(len(public_programs()),5)
        for listing in FitnessProgramTemplate.query.all():
            self.assertEqual(len(listing.diet.days),listing.duration)
            self.assertEqual(len(listing.workout.days),listing.duration)
            for day in listing.diet.days:
                self.assertEqual(len(day.meals),8)
                for meal in day.meals:
                    self.assertTrue(meal.foods)
                    self.assertTrue(all(food_suitable(item.food,listing.preference,False) for item in meal.foods))
            self.assertTrue(all(day.is_rest or day.exercises for day in listing.workout.days))
            self.assertEqual(sum(day.is_rest for day in listing.workout.days),listing.duration//7)
            self.assertAlmostEqual(listing.diet.calories_target,
                sum(meal_snapshot(meal)["calories"] for meal in listing.diet.days[0].meals),places=1)

    def test_home_and_all_public_choices(self):
        response=self.client.get("/")
        self.assertEqual(response.status_code,200)
        self.assertIn(b'id="fitness-plans"',response.data)
        self.assertIn(b'Quarterly',response.data)
        for program in PROGRAMS:
            self.assertIn(("/programs/"+program["slug"]).encode(),response.data)
            for duration in (7,15,30):
                for preference in ("vegetarian","non_vegetarian","vegan"):
                    page=self.client.get(f"/programs/{program['slug']}?duration={duration}&preference={preference}")
                    self.assertEqual(page.status_code,200)
                    self.assertIn(b'Meal schedule',page.data)
                    self.assertIn(b'Workout schedule',page.data)
                    self.assertIn(("/media/diet/" + preference.replace("_","-") + "-plan.webp").encode(), page.data)
                    self.assertIn(b'/media/diet/rolled-oats.webp', page.data)
                    if preference=="vegan":
                        for item in (b'Paneer',b'Chicken breast',b'Fish (cooked)',b'Plain curd'):
                            self.assertNotIn(item,page.data)
                        self.assertIn(b'/media/diet/tofu.webp', page.data)
                        self.assertNotIn(b'/media/diet/paneer.webp', page.data)
                        self.assertNotIn(b'/media/diet/chicken.webp', page.data)
        rest=self.client.get('/programs/general-fitness?day=7&duration=7')
        self.assertIn(b'No exercises scheduled',rest.data)

    def test_invalid_filters_and_private_routes(self):
        for query in ("duration=14","preference=unknown","day=0","day=31","duration=nope","day=nope"):
            self.assertEqual(self.client.get('/programs/general-fitness?'+query).status_code,400)
        self.assertEqual(self.client.get('/programs/unknown').status_code,404)
        self.assertEqual(self.client.get('/fitness/diets').status_code,302)
        self.assertEqual(self.client.get('/member/fitness').status_code,302)
        self.assertEqual(FitnessAssessment.query.count(),0)
        self.assertEqual(MemberFitnessPlan.query.count(),0)

    def test_no_duplicate_or_overwrite_on_rerun(self):
        listing=FitnessProgramTemplate.query.filter_by(goal_slug='general-fitness',duration=7,preference='vegan').one()
        original_name=listing.diet.name
        monthly=Plan.query.filter_by(name='Monthly').one()
        original_price=monthly.price
        counts=(DietPlan.query.count(),WorkoutPlanSettings.query.count(),FoodItem.query.count(),Exercise.query.count())
        listing.diet.name='Trainer edited sample';listing.is_public=False;monthly.price=12345;db.session.commit()
        try:
            self.assertTrue(all(value==0 for value in install_starter_plans().values()))
            self.assertEqual(listing.diet.name,'Trainer edited sample')
            self.assertFalse(listing.is_public)
            self.assertEqual(monthly.price,12345)
            self.assertEqual(counts,(DietPlan.query.count(),WorkoutPlanSettings.query.count(),FoodItem.query.count(),Exercise.query.count()))
        finally:
            listing.diet.name=original_name;listing.is_public=True;monthly.price=original_price;db.session.commit()

    def test_publication_controls_and_custom_plan_privacy(self):
        listing=FitnessProgramTemplate.query.filter_by(goal_slug='general-fitness',duration=30,preference='vegetarian').one()
        diet=listing.diet
        custom=DietPlan(name='PRIVATE MEMBER SCHEDULE',goal_id=diet.goal_id,category_id=diet.category_id,
            created_by=diet.created_by,duration=7,description='PRIVATE HEALTH NOTES',is_active=True)
        db.session.add(custom);db.session.commit()
        self.assertNotIn(b'PRIVATE',self.client.get('/').data)
        self.assertNotIn(b'PRIVATE',self.client.get('/programs/general-fitness').data)
        with self.client.session_transaction() as session:session['_user_id']=str(diet.created_by);session['_fresh']=True
        g.pop('_login_user',None)
        page=self.client.get(f'/fitness/diets/{diet.id}/edit')
        self.assertIn(b'Publish this sample',page.data)
        token=re.search(rb'name="csrf-token" content="([^"]+)"',page.data).group(1).decode()
        data=dict(name=diet.name,goal_id=diet.goal_id,category_id=diet.category_id,duration=diet.duration,
            is_active='1',description=diet.description,csrf_token=token)
        for key in ('calories','protein','carbs','fat','water'):data[key+'_target']=getattr(diet,key+'_target')
        try:
            self.assertEqual(self.client.post(f'/fitness/diets/{diet.id}/edit',data=data).status_code,302)
            self.assertFalse(listing.is_public)
            self.assertEqual(self.client.get('/programs/general-fitness').status_code,404)
            listing.is_public=True;listing.workout.is_active=False;db.session.commit()
            self.assertEqual(self.client.get('/programs/general-fitness').status_code,404)
        finally:
            listing.is_public=True;listing.workout.is_active=True;db.session.commit()

if __name__=='__main__':
    try:
        result=unittest.main(verbosity=2,exit=False).result
        if not result.wasSuccessful():raise SystemExit(1)
    finally:
        with app.app_context():db.session.remove();db.engine.dispose()
        temporary.cleanup()
