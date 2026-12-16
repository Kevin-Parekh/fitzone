"""Run an isolated Diet & Fitness browser preview. Never uses the gym's database."""
from check_fitness import app, db, temporary, FitnessTests, User, MemberFitnessPlan
from datetime import date
import sys

case=FitnessTests("test_admin_pages_and_all_forms_render")
case.setUp()
try:
    diet=case.diet(30)
    workout=case.workout(30)
    assessment=case.assessment()
    assignment=case.assign(diet=diet,workout=workout,assessment=assessment)
    case.member.name="Fitness QA Member"
    case.member.mobile="7000000001"
    case.trainer.name="Fitness QA Trainer"
    case.trainer.mobile="7000000002"
    diet.name="30-Day Sample Diet"
    workout.plan.name="30-Day Sample Workout"
    db.session.commit()
    from fitness_starters import install_starter_plans
    print("Starter catalogue:",install_starter_plans(),flush=True)
    case.as_user(case.member)
    case.post(f"/member/fitness/{assignment.id}/track",dict(action="daily",date=case.start.isoformat(),
             water_litres=2,weight_kg=79,remarks="Sample check-in for layout verification."))
    print("Isolated preview: member 7000000001 / member-test-password",flush=True)
    print("Isolated preview: trainer 7000000002 / trainer-test-password",flush=True)
    print(f"Member ID {case.member.id}; assignment {assignment.id}; diet {diet.id}; workout {workout.plan_id}",flush=True)
finally:
    case.tearDown()
try:
    app.config["TESTING"]=False
    app.run(host="127.0.0.1",port=int(sys.argv[1]) if len(sys.argv)>1 else 5055,debug=False,use_reloader=False)
finally:
    with app.app_context(): db.session.remove();db.engine.dispose()
    temporary.cleanup()
