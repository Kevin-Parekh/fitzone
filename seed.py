"""Demo data for FitZone.   Run:  python seed.py

WARNING: this DROPS and recreates every table in instance/fitzone.db.

Creates: 1 admin, 4 plans, 15 members (9 active, 3 expiring this week,
3 expired), payments with receipts, 30 days of attendance, 3 workout plans.
Everything is relative to today's date, so run it again any time to refresh.
"""
import random
from datetime import date, datetime, timedelta
from decimal import Decimal

from app import app
from models import (Attendance, GymSetting, Membership, MemberProfile, Payment,
                    Plan, User, WorkoutItem, WorkoutPlan, db)
from utils import add_months, calc_end_date, generate_qr_token

random.seed(2026)          # same demo data every time
today = date.today()

# --------------------------------------------------------------------------
# Static demo content
# --------------------------------------------------------------------------
PLANS = [
    ("Monthly", 1, 1000, "Try FitZone with no long commitment.", "#F97316"),
    ("Quarterly", 3, 2700, "The sweet spot for building a routine.", "#FACC15"),
    ("Half-yearly", 6, 5000, "Six months to see real change.", "#22C55E"),
    ("Yearly", 12, 9000, "Best value for the committed.", "#EF4444"),
]

DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]

WORKOUTS = [
    {
        "name": "Fat Burn Starter", "goal": "weight loss", "level": "beginner",
        "diet_notes": ("Eat 4 to 5 small meals. Start the day with warm water and a fruit. "
                       "Choose dal, roti, sabzi and curd for lunch. Avoid fried snacks and sweet drinks. "
                       "Drink 3 to 4 litres of water daily."),
        "items": {
            "Mon": [("Treadmill brisk walk", 1, "20 min"), ("Bodyweight squats", 3, "15"), ("Plank", 3, "30 sec")],
            "Tue": [("Cycling", 1, "25 min"), ("Push-ups", 3, "10"), ("Lunges", 3, "12 each leg")],
            "Wed": [("Rowing machine", 1, "15 min"), ("Dumbbell shoulder press", 3, "12"), ("Crunches", 3, "15")],
            "Thu": [("Cross trainer", 1, "25 min"), ("Leg press", 3, "12"), ("Mountain climbers", 3, "20")],
            "Fri": [("Treadmill intervals", 5, "1 min fast / 1 min slow"), ("Lat pulldown", 3, "12"), ("Russian twists", 3, "20")],
            "Sat": [("Full body circuit", 3, "10 each"), ("Stretching", 1, "15 min")],
        },
    },
    {
        "name": "Muscle Builder Pro", "goal": "muscle gain", "level": "intermediate",
        "diet_notes": ("Eat in a small calorie surplus. Target about 1.6 g protein per kg body weight: "
                       "paneer, eggs, dal, curd, chicken or soya. Have a banana and peanut butter before training "
                       "and a protein meal within one hour after. Sleep 7 to 8 hours."),
        "items": {
            "Mon": [("Bench press", 4, "8-10"), ("Incline dumbbell press", 4, "10"), ("Cable fly", 3, "12"), ("Triceps pushdown", 3, "12")],
            "Tue": [("Deadlift", 4, "6-8"), ("Lat pulldown", 4, "10"), ("Seated cable row", 3, "10"), ("Biceps curl", 3, "12")],
            "Wed": [("Barbell squat", 4, "8-10"), ("Leg press", 4, "10"), ("Leg curl", 3, "12"), ("Calf raises", 4, "15")],
            "Thu": [("Overhead press", 4, "8-10"), ("Lateral raise", 4, "12"), ("Face pull", 3, "15"), ("Shrugs", 3, "12")],
            "Fri": [("Barbell curl", 4, "10"), ("Skull crusher", 4, "10"), ("Hammer curl", 3, "12"), ("Bench dips", 3, "10")],
            "Sat": [("Hanging leg raise", 3, "12"), ("Plank", 3, "45 sec"), ("Cable crunch", 3, "15"), ("Treadmill walk", 1, "15 min")],
        },
    },
    {
        "name": "Total Fitness Routine", "goal": "fitness", "level": "advanced",
        "diet_notes": ("Balanced plate: half vegetables, a quarter protein, a quarter whole grains. "
                       "Have a light snack 60 minutes before hard sessions. Keep one cheat meal a week and "
                       "stay hydrated through the day."),
        "items": {
            "Mon": [("Power cleans", 4, "5"), ("Front squat", 4, "8"), ("Pull-ups", 4, "8"), ("Plank", 3, "60 sec")],
            "Tue": [("HIIT sprints", 8, "30 sec on / 30 sec off"), ("Kettlebell swings", 4, "15"), ("Box jumps", 4, "10")],
            "Wed": [("Deadlift", 4, "5"), ("Overhead press", 4, "8"), ("Barbell row", 4, "8")],
            "Thu": [("Rowing machine", 5, "500 m"), ("Burpees", 4, "12"), ("Walking lunges", 4, "20 steps")],
            "Fri": [("Bench press", 4, "8"), ("Weighted dips", 3, "10"), ("Pull-ups", 3, "10"), ("Farmer's walk", 3, "40 m")],
            "Sat": [("Mobility and yoga flow", 1, "30 min"), ("Light jog", 1, "20 min")],
        },
    },
]

AREAS = ["Kaliyabid", "Nilambag Circle", "Sardarnagar", "Waghawadi Road", "Ghogha Circle",
         "Crescent Circle", "Vidyanagar", "Chitra GIDC", "Kalanala", "Hill Drive"]

# name, gender, mobile, plan, timing, payment mode, workout plan index
#   timing:  ("start_ago", n) | ("ends_in", n) | ("ended_ago", n)
#   payment: full | partial (50% paid, rest due) | split (two instalments) | void (one wrong entry voided)
#   prev:    plan name of an earlier, already expired membership (renewal history)
MEMBERS = [
    # ---- 9 active (end date more than 7 days away) ----
    dict(name="Rahul Mehta",    g="Male",   mobile="9876543210", plan="Quarterly",   t=("start_ago", 20),  pay="full",    wp=1, prev="Monthly"),
    dict(name="Priya Shah",     g="Female", mobile="9825012345", plan="Monthly",     t=("start_ago", 8),   pay="full",    wp=0),
    dict(name="Jay Trivedi",    g="Male",   mobile="9898123456", plan="Half-yearly", t=("start_ago", 45),  pay="full",    wp=2, prev="Quarterly"),
    dict(name="Hetal Pandya",   g="Female", mobile="9979234567", plan="Yearly",      t=("start_ago", 100), pay="full",    wp=0, prev="Half-yearly"),
    dict(name="Nirav Dave",     g="Male",   mobile="9724345678", plan="Quarterly",   t=("start_ago", 35),  pay="partial", wp=None),
    dict(name="Kinjal Bhatt",   g="Female", mobile="9712456789", plan="Monthly",     t=("start_ago", 18),  pay="full",    wp=2),
    dict(name="Mehul Gohil",    g="Male",   mobile="9909567890", plan="Half-yearly", t=("start_ago", 70),  pay="full",    wp=1, prev="Monthly"),
    dict(name="Riddhi Joshi",   g="Female", mobile="9033678901", plan="Quarterly",   t=("start_ago", 50),  pay="split",   wp=0),
    dict(name="Dhaval Parmar",  g="Male",   mobile="9327789012", plan="Yearly",      t=("start_ago", 180), pay="void",    wp=1),
    # ---- 3 expiring this week ----
    dict(name="Sneha Desai",    g="Female", mobile="9426890123", plan="Monthly",     t=("ends_in", 2),     pay="full",    wp=0),
    dict(name="Vivek Solanki",  g="Male",   mobile="9512901234", plan="Quarterly",   t=("ends_in", 4),     pay="partial", wp=1),
    dict(name="Pooja Chauhan",  g="Female", mobile="9638012345", plan="Monthly",     t=("ends_in", 6),     pay="full",    wp=2),
    # ---- 3 expired ----
    dict(name="Amit Raval",     g="Male",   mobile="9054123456", plan="Monthly",     t=("ended_ago", 3),   pay="full",    wp=1),
    dict(name="Bhavna Makwana", g="Female", mobile="9586234567", plan="Quarterly",   t=("ended_ago", 12),  pay="partial", wp=0),
    dict(name="Chirag Vaghela", g="Male",   mobile="9824345670", plan="Monthly",     t=("ended_ago", 30),  pay="full",    wp=None),
]


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------
def start_for_end(end, months):
    """Find the start date whose BR01 end date is closest to `end`.
    (Some month-end dates cannot be hit exactly, e.g. a 1-month plan cannot
    end on 30 Dec, so the result can be 1 day off.)"""
    base = add_months(end + timedelta(days=1), -months)
    candidates = [base + timedelta(days=d) for d in range(-3, 4)]
    return min(candidates, key=lambda s: (abs((calc_end_date(s, months) - end).days),
                                          calc_end_date(s, months) > end))


def make_membership(member, plan, start, end):
    m = Membership(member_id=member.id, plan_id=plan.id, start_date=start, end_date=end,
                   amount=plan.price, status="active" if end >= today else "expired")
    db.session.add(m)
    db.session.flush()
    return m


pending_payments = []   # collected first, receipt numbers are given in date order


def queue_payment(membership, amount, method, paid_on, void_reason=None):
    ref = None
    if method == "upi":
        ref = "UPI" + "".join(random.choice("0123456789") for _ in range(12))
    pending_payments.append(dict(membership=membership, amount=Decimal(amount), method=method,
                                 reference=ref, paid_on=min(paid_on, today), void_reason=void_reason))


def queue_payments_for(membership, mode, flip):
    price = membership.amount
    start = membership.start_date
    method = "upi" if flip else "cash"
    if mode == "full":
        queue_payment(membership, price, method, start)
    elif mode == "partial":                       # half paid, half due
        queue_payment(membership, price / 2, method, start)
    elif mode == "split":                         # two instalments, fully paid
        first = (price * Decimal("0.6")).quantize(Decimal("0.01"))
        queue_payment(membership, first, "cash", start)
        queue_payment(membership, price - first, "upi", start + timedelta(days=7))
    elif mode == "void":                          # wrong entry voided, then correct one
        queue_payment(membership, Decimal("5000.00"), "cash", start, void_reason="Wrong amount entered, re-recorded")
        queue_payment(membership, price, "upi", start)


# --------------------------------------------------------------------------
# Seed
# --------------------------------------------------------------------------
def seed():
    db.drop_all()
    db.create_all()

    # Gym settings (single row)
    db.session.add(GymSetting(
        gym_name="FitZone Gym",
        address="Nilambag Circle, Bhavnagar, Gujarat - 364001",
        phone="94276 90543",
        receipt_footer="Thank you for training with FitZone. Fees once paid are not refundable.",
    ))

    # Admin
    admin = User(name="FitZone Admin", mobile="9999999999", email="admin@fitzone.local",
                 role="admin", status="active")
    admin.set_password("admin123")
    db.session.add(admin)

    # Plans
    plans = {}
    for name, months, price, desc, color in PLANS:
        p = Plan(name=name, duration_months=months, price=Decimal(price), description=desc,
                 color=color, is_active=True)
        db.session.add(p)
        plans[name] = p

    # Workout plans
    workout_plans = []
    for w in WORKOUTS:
        wp = WorkoutPlan(name=w["name"], goal=w["goal"], level=w["level"], diet_notes=w["diet_notes"])
        db.session.add(wp)
        db.session.flush()
        for day in DAYS:
            for exercise, sets, reps in w["items"].get(day, []):
                db.session.add(WorkoutItem(plan_id=wp.id, day=day, exercise=exercise, sets=sets, reps=reps))
        workout_plans.append(wp)
    db.session.flush()

    # Members, memberships, payments
    member_periods = {}     # member id -> list of (start, end) used for attendance
    for i, row in enumerate(MEMBERS):
        user = User(name=row["name"], mobile=row["mobile"],
                    email=row["name"].lower().replace(" ", ".") + "@example.com",
                    role="member", status="active")
        user.set_password("member123")
        db.session.add(user)
        db.session.flush()

        height = Decimal(str(round(random.uniform(150, 185), 1)))
        weight = Decimal(str(round(random.uniform(50, 95), 1)))
        dob = date(random.randint(1985, 2006), random.randint(1, 12), random.randint(1, 28))
        wp = workout_plans[row["wp"]] if row["wp"] is not None else None
        db.session.add(MemberProfile(
            user_id=user.id, gender=row["g"], dob=dob,
            address=f"{random.randint(1, 120)}, {random.choice(AREAS)}, Bhavnagar",
            photo=None, emergency_contact="9" + "".join(random.choice("0123456789") for _ in range(9)),
            height_cm=height, weight_kg=weight, qr_token=generate_qr_token(),
            workout_plan_id=wp.id if wp else None))

        plan = plans[row["plan"]]
        kind, n = row["t"]
        if kind == "start_ago":
            start = today - timedelta(days=n)
            end = calc_end_date(start, plan.duration_months)
        elif kind == "ends_in":
            end = today + timedelta(days=n)
            start = start_for_end(end, plan.duration_months)
        else:                                       # ended_ago
            end = today - timedelta(days=n)
            start = start_for_end(end, plan.duration_months)

        periods = []
        if row.get("prev"):                         # renewal history: earlier membership ends the day before
            prev_plan = plans[row["prev"]]
            prev_end = start - timedelta(days=1)
            prev_start = start_for_end(prev_end, prev_plan.duration_months)
            prev_m = make_membership(user, prev_plan, prev_start, prev_end)
            queue_payments_for(prev_m, "full", i % 2 == 0)
            periods.append((prev_start, prev_end))

        m = make_membership(user, plan, start, end)
        queue_payments_for(m, row["pay"], i % 2 == 1)
        periods.append((start, end))
        member_periods[user.id] = periods
        user.created_at = datetime.combine(min(p[0] for p in periods), datetime.min.time())
        row["id"] = user.id

    # Payments: receipt numbers FZ-<year>-0001 in date order
    counters = {}
    for pay in sorted(pending_payments, key=lambda p: p["paid_on"]):
        year = pay["paid_on"].year
        counters[year] = counters.get(year, 0) + 1
        db.session.add(Payment(
            receipt_no=f"FZ-{year}-{counters[year]:04d}", membership_id=pay["membership"].id,
            amount=pay["amount"], method=pay["method"], reference=pay["reference"],
            paid_on=pay["paid_on"], is_void=pay["void_reason"] is not None,
            void_reason=pay["void_reason"]))

    # Attendance: last 30 days, Mon-Sat only, only while a membership was running
    demo_mobile = "9876543210"
    for row in MEMBERS:
        keenness = 0.85 if row["mobile"] == demo_mobile else random.uniform(0.45, 0.9)
        for back in range(29, -1, -1):
            day = today - timedelta(days=back)
            if day.weekday() == 6:                  # Sunday closed
                continue
            if not any(s <= day <= e for s, e in member_periods[row["id"]]):
                continue
            if day == today:
                if row["mobile"] == demo_mobile or random.random() > 0.5:
                    continue                        # demo member stays free to test today's check-in
            elif random.random() > keenness:
                continue
            check_in = f"{random.randint(6, 20):02d}:{random.choice(range(0, 60, 5)):02d}"
            db.session.add(Attendance(member_id=row["id"], date=day, check_in_time=check_in,
                                      method="qr" if random.random() < 0.8 else "manual"))

    db.session.commit()


def print_summary():
    active = Membership.query.filter(Membership.status == "active").count()
    soon = Membership.query.filter(Membership.status == "active", Membership.end_date <= today + timedelta(days=7)).count()
    expired_now = (db.session.query(User.id).join(Membership, Membership.member_id == User.id)
                   .group_by(User.id).having(db.func.max(Membership.end_date) < today).count())
    print("FitZone demo data created in instance/fitzone.db")
    print(f"  Users: {User.query.count()} (1 admin + {User.query.filter_by(role='member').count()} members)")
    print(f"  Plans: {Plan.query.count()}   Workout plans: {WorkoutPlan.query.count()} ({WorkoutItem.query.count()} exercises)")
    print(f"  Memberships: {Membership.query.count()} (active now: {active}, expiring within 7 days: {soon}, members expired: {expired_now})")
    print(f"  Payments: {Payment.query.count()} (voided: {Payment.query.filter_by(is_void=True).count()})")
    print(f"  Attendance rows: {Attendance.query.count()}")
    print("\nDemo logins:")
    print("  Admin   9999999999 / admin123")
    print("  Member  9876543210 / member123")


if __name__ == "__main__":
    with app.app_context():
        seed()
        print_summary()
