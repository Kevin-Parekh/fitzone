"""FitZone database models - exactly as per PRD section 07 (SQLite)."""
import warnings
from datetime import datetime

from flask_login import UserMixin
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import event
from sqlalchemy.engine import Engine
from werkzeug.security import check_password_hash, generate_password_hash

# SQLite stores NUMERIC as float internally; the warning is harmless for this project.
warnings.filterwarnings("ignore", message=".*Decimal objects natively.*")

db = SQLAlchemy()


@event.listens_for(Engine, "connect")
def enforce_sqlite_foreign_keys(connection, _record):
    if connection.__class__.__module__.startswith("sqlite3"):
        cursor = connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


class User(UserMixin, db.Model):
    """Admin and member logins."""
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.Text, nullable=False)
    mobile = db.Column(db.Text, unique=True)
    email = db.Column(db.Text)
    password_hash = db.Column(db.Text, nullable=False)
    role = db.Column(db.Text, nullable=False, default="member")      # admin / member
    status = db.Column(db.Text, nullable=False, default="pending")   # pending / active / inactive
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    profile = db.relationship("MemberProfile", back_populates="user", uselist=False,
                              cascade="all, delete-orphan")
    memberships = db.relationship("Membership", back_populates="member",
                                  order_by="Membership.start_date.desc()")
    attendance = db.relationship("Attendance", back_populates="member")

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

    @property
    def is_admin(self):
        return self.role == "admin"

    def __repr__(self):
        return f"<User {self.mobile} {self.role}>"


class MemberProfile(db.Model):
    """Member details (one row per member, PK = users.id)."""
    __tablename__ = "member_profiles"

    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), primary_key=True)
    gender = db.Column(db.Text)
    dob = db.Column(db.Date)
    address = db.Column(db.Text)
    photo = db.Column(db.Text)
    emergency_contact = db.Column(db.Text)
    height_cm = db.Column(db.Numeric(5, 1))
    weight_kg = db.Column(db.Numeric(5, 1))
    qr_token = db.Column(db.Text, unique=True)
    workout_plan_id = db.Column(db.Integer, db.ForeignKey("workout_plans.id"), nullable=True)

    user = db.relationship("User", back_populates="profile")
    workout_plan = db.relationship("WorkoutPlan")


class Plan(db.Model):
    """Membership plans."""
    __tablename__ = "plans"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.Text, nullable=False)
    duration_months = db.Column(db.Integer, nullable=False)
    price = db.Column(db.Numeric(10, 2), nullable=False)
    description = db.Column(db.Text)
    color = db.Column(db.Text)
    is_active = db.Column(db.Boolean, nullable=False, default=True)


class Membership(db.Model):
    """Plan assigned to a member."""
    __tablename__ = "memberships"

    id = db.Column(db.Integer, primary_key=True)
    member_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    plan_id = db.Column(db.Integer, db.ForeignKey("plans.id"), nullable=False)
    start_date = db.Column(db.Date, nullable=False)
    end_date = db.Column(db.Date, nullable=False)
    amount = db.Column(db.Numeric(10, 2), nullable=False)
    status = db.Column(db.Text, nullable=False, default="active")    # active / expired / cancelled

    member = db.relationship("User", back_populates="memberships")
    plan = db.relationship("Plan")
    payments = db.relationship("Payment", back_populates="membership",
                               order_by="Payment.paid_on")


class Payment(db.Model):
    """Fee payments (never deleted, only voided with a reason)."""
    __tablename__ = "payments"

    id = db.Column(db.Integer, primary_key=True)
    receipt_no = db.Column(db.Text, unique=True, nullable=False)      # FZ-2026-0001
    membership_id = db.Column(db.Integer, db.ForeignKey("memberships.id"), nullable=False)
    amount = db.Column(db.Numeric(10, 2), nullable=False)
    method = db.Column(db.Text, nullable=False)                       # cash / upi
    reference = db.Column(db.Text)
    paid_on = db.Column(db.Date, nullable=False)
    is_void = db.Column(db.Boolean, nullable=False, default=False)
    void_reason = db.Column(db.Text)

    membership = db.relationship("Membership", back_populates="payments")


class Attendance(db.Model):
    """Daily check-ins. One per member per date (BR05)."""
    __tablename__ = "attendance"
    __table_args__ = (db.UniqueConstraint("member_id", "date", name="uq_attendance_member_date"),)

    id = db.Column(db.Integer, primary_key=True)
    member_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    date = db.Column(db.Date, nullable=False)
    check_in_time = db.Column(db.Text)                                # "HH:MM"
    method = db.Column(db.Text, nullable=False, default="qr")         # qr / manual

    member = db.relationship("User", back_populates="attendance")


class WorkoutPlan(db.Model):
    """Workout plan header."""
    __tablename__ = "workout_plans"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.Text, nullable=False)
    goal = db.Column(db.Text)          # weight loss / muscle gain / fitness
    level = db.Column(db.Text)         # beginner / intermediate / advanced
    diet_notes = db.Column(db.Text)

    items = db.relationship("WorkoutItem", back_populates="plan",
                            cascade="all, delete-orphan", order_by="WorkoutItem.id")


class WorkoutItem(db.Model):
    """Exercises per day."""
    __tablename__ = "workout_items"

    id = db.Column(db.Integer, primary_key=True)
    plan_id = db.Column(db.Integer, db.ForeignKey("workout_plans.id"), nullable=False)
    day = db.Column(db.Text, nullable=False)                          # Mon ... Sat
    exercise = db.Column(db.Text, nullable=False)
    sets = db.Column(db.Integer)
    reps = db.Column(db.Text)

    plan = db.relationship("WorkoutPlan", back_populates="items")


class GymSetting(db.Model):
    """Single row of gym details."""
    __tablename__ = "gym_settings"

    id = db.Column(db.Integer, primary_key=True)
    gym_name = db.Column(db.Text)
    address = db.Column(db.Text)
    phone = db.Column(db.Text)
    receipt_footer = db.Column(db.Text)


# Diet & Fitness extension: existing User, MemberProfile and WorkoutPlan are reused.
class FitnessTimestamp:
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)


class FitnessCategory(FitnessTimestamp, db.Model):
    __tablename__ = "fitness_categories"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False, unique=True)
    is_active = db.Column(db.Boolean, nullable=False, default=True)


class DietCategory(FitnessTimestamp, db.Model):
    __tablename__ = "diet_categories"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False, unique=True)
    preference = db.Column(db.String(30), nullable=False)
    is_active = db.Column(db.Boolean, nullable=False, default=True)


class ExerciseCategory(FitnessTimestamp, db.Model):
    __tablename__ = "exercise_categories"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False, unique=True)
    is_active = db.Column(db.Boolean, nullable=False, default=True)


class TrainerAccess(FitnessTimestamp, db.Model):
    __tablename__ = "trainer_access"
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), primary_key=True)
    can_manage_diets = db.Column(db.Boolean, nullable=False, default=False)
    can_assign_plans = db.Column(db.Boolean, nullable=False, default=False)
    user = db.relationship("User")


class TrainerMember(FitnessTimestamp, db.Model):
    __tablename__ = "trainer_members"
    id = db.Column(db.Integer, primary_key=True)
    trainer_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    member_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    __table_args__ = (db.UniqueConstraint("trainer_id", "member_id"),)


class FoodItem(FitnessTimestamp, db.Model):
    __tablename__ = "food_items"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(150), nullable=False, unique=True)
    preference = db.Column(db.String(30), nullable=False)
    contains_eggs = db.Column(db.Boolean, nullable=False, default=False)
    base_quantity = db.Column(db.Float, nullable=False, default=100)
    unit = db.Column(db.String(30), nullable=False, default="grams")
    calories = db.Column(db.Float, nullable=False, default=0)
    protein = db.Column(db.Float, nullable=False, default=0)
    carbs = db.Column(db.Float, nullable=False, default=0)
    fat = db.Column(db.Float, nullable=False, default=0)
    allergens = db.Column(db.Text, default="")
    restriction_tags = db.Column(db.Text, default="")
    ingredients = db.Column(db.Text, default="")
    is_active = db.Column(db.Boolean, nullable=False, default=True)


class FoodPhoto(db.Model):
    __tablename__ = "food_photos"
    id = db.Column(db.Integer, primary_key=True)
    food_id = db.Column(db.Integer, db.ForeignKey("food_items.id"), nullable=False, index=True)
    filename = db.Column(db.String(80), nullable=False, unique=True)
    food = db.relationship("FoodItem", backref=db.backref("photos", order_by="FoodPhoto.id.desc()"))


class GoogleIdentity(db.Model):
    __tablename__ = "google_identities"
    subject = db.Column(db.String(255), primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True)
    user = db.relationship("User")


class LoginChallenge(db.Model):
    __tablename__ = "login_challenges"
    id = db.Column(db.String(64), primary_key=True)
    binding = db.Column(db.String(64), nullable=False)
    purpose = db.Column(db.String(20), nullable=False)
    expires_at = db.Column(db.Integer, nullable=False, index=True)
    answer_digest = db.Column(db.String(64), nullable=False)
    image = db.Column(db.LargeBinary, nullable=False)
    used = db.Column(db.Boolean, nullable=False, default=False)


class DietPlan(FitnessTimestamp, db.Model):
    __tablename__ = "diet_plans"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(150), nullable=False)
    goal_id = db.Column(db.Integer, db.ForeignKey("fitness_categories.id"), nullable=False)
    category_id = db.Column(db.Integer, db.ForeignKey("diet_categories.id"), nullable=False)
    created_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    duration = db.Column(db.Integer, nullable=False)
    description = db.Column(db.Text, default="")
    calories_target = db.Column(db.Float, default=0)
    protein_target = db.Column(db.Float, default=0)
    carbs_target = db.Column(db.Float, default=0)
    fat_target = db.Column(db.Float, default=0)
    water_target = db.Column(db.Float, default=0)
    eggs_allowed = db.Column(db.Boolean, nullable=False, default=False)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    goal = db.relationship("FitnessCategory")
    category = db.relationship("DietCategory")
    days = db.relationship("DietSchedule", cascade="all, delete-orphan", order_by="DietSchedule.day_number")
    __table_args__ = (db.CheckConstraint("duration IN (7,15,30)"),)


class DietSchedule(FitnessTimestamp, db.Model):
    __tablename__ = "diet_schedule"
    id = db.Column(db.Integer, primary_key=True)
    plan_id = db.Column(db.Integer, db.ForeignKey("diet_plans.id"), nullable=False)
    day_number = db.Column(db.Integer, nullable=False)
    instructions = db.Column(db.Text, default="")
    meals = db.relationship("DietMeal", cascade="all, delete-orphan", order_by="DietMeal.meal_time")
    __table_args__ = (db.UniqueConstraint("plan_id", "day_number"), db.CheckConstraint("day_number BETWEEN 1 AND 30"))


class DietMeal(FitnessTimestamp, db.Model):
    __tablename__ = "diet_meals"
    id = db.Column(db.Integer, primary_key=True)
    schedule_id = db.Column(db.Integer, db.ForeignKey("diet_schedule.id"), nullable=False)
    name = db.Column(db.String(150), nullable=False)
    category = db.Column(db.String(40), nullable=False)
    meal_time = db.Column(db.String(5), nullable=False)
    instructions = db.Column(db.Text, default="")
    foods = db.relationship("DietMealFood", cascade="all, delete-orphan", order_by="DietMealFood.id")


class DietMealFood(db.Model):
    __tablename__ = "diet_meal_foods"
    id = db.Column(db.Integer, primary_key=True)
    meal_id = db.Column(db.Integer, db.ForeignKey("diet_meals.id"), nullable=False)
    food_id = db.Column(db.Integer, db.ForeignKey("food_items.id"), nullable=False)
    quantity = db.Column(db.Float, nullable=False)
    food = db.relationship("FoodItem")
    __table_args__ = (db.CheckConstraint("quantity > 0"),)


class Exercise(FitnessTimestamp, db.Model):
    __tablename__ = "exercises"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(150), nullable=False, unique=True)
    category_id = db.Column(db.Integer, db.ForeignKey("exercise_categories.id"), nullable=False)
    description = db.Column(db.Text, default="")
    level = db.Column(db.String(20), nullable=False)
    target_muscle = db.Column(db.String(150), default="")
    instructions = db.Column(db.Text, default="")
    safety_notes = db.Column(db.Text, default="")
    video_url = db.Column(db.Text, default="")
    image = db.Column(db.String(80))
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    category = db.relationship("ExerciseCategory")


class WorkoutPlanSettings(FitnessTimestamp, db.Model):
    """One-to-one extension of the original workout_plans, not a second plan table."""
    __tablename__ = "workout_plan_settings"
    plan_id = db.Column(db.Integer, db.ForeignKey("workout_plans.id"), primary_key=True)
    goal_id = db.Column(db.Integer, db.ForeignKey("fitness_categories.id"), nullable=False)
    created_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    trainer_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    duration = db.Column(db.Integer, nullable=False)
    description = db.Column(db.Text, default="")
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    plan = db.relationship("WorkoutPlan", backref=db.backref("fitness_settings", uselist=False))
    goal = db.relationship("FitnessCategory")
    trainer = db.relationship("User", foreign_keys=[trainer_id])
    days = db.relationship("ExerciseSchedule", cascade="all, delete-orphan", order_by="ExerciseSchedule.day_number")
    __table_args__ = (db.CheckConstraint("duration IN (7,15,30)"),)


class ExerciseSchedule(FitnessTimestamp, db.Model):
    __tablename__ = "exercise_schedule"
    id = db.Column(db.Integer, primary_key=True)
    plan_id = db.Column(db.Integer, db.ForeignKey("workout_plan_settings.plan_id"), nullable=False)
    day_number = db.Column(db.Integer, nullable=False)
    title = db.Column(db.String(150), default="")
    is_rest = db.Column(db.Boolean, nullable=False, default=False)
    instructions = db.Column(db.Text, default="")
    exercises = db.relationship("ExerciseScheduleItem", cascade="all, delete-orphan", order_by="ExerciseScheduleItem.id")
    __table_args__ = (db.UniqueConstraint("plan_id", "day_number"), db.CheckConstraint("day_number BETWEEN 1 AND 30"))


class ExerciseScheduleItem(db.Model):
    __tablename__ = "exercise_schedule_items"
    id = db.Column(db.Integer, primary_key=True)
    schedule_id = db.Column(db.Integer, db.ForeignKey("exercise_schedule.id"), nullable=False)
    exercise_id = db.Column(db.Integer, db.ForeignKey("exercises.id"), nullable=False)
    sets = db.Column(db.Integer, default=0)
    reps = db.Column(db.String(80), default="")
    weight_kg = db.Column(db.Float, default=0)
    duration_minutes = db.Column(db.Float, default=0)
    rest_seconds = db.Column(db.Integer, default=0)
    instructions = db.Column(db.Text, default="")
    exercise = db.relationship("Exercise")


class FitnessProgramTemplate(FitnessTimestamp, db.Model):
    """Explicit public samples. Custom member/staff plans are private by default."""
    __tablename__ = "fitness_program_templates"
    id = db.Column(db.Integer, primary_key=True)
    goal_slug = db.Column(db.String(40), nullable=False)
    duration = db.Column(db.Integer, nullable=False)
    preference = db.Column(db.String(30), nullable=False)
    diet_id = db.Column(db.Integer, db.ForeignKey("diet_plans.id"), nullable=False)
    workout_id = db.Column(db.Integer, db.ForeignKey("workout_plan_settings.plan_id"), nullable=False)
    is_public = db.Column(db.Boolean, nullable=False, default=True)
    diet = db.relationship("DietPlan")
    workout = db.relationship("WorkoutPlanSettings")
    __table_args__ = (db.UniqueConstraint("goal_slug", "duration", "preference"),)


class FitnessAssessment(FitnessTimestamp, db.Model):
    __tablename__ = "fitness_assessments"
    id = db.Column(db.Integer, primary_key=True)
    member_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    trainer_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    assignment_id = db.Column(db.Integer, db.ForeignKey("member_fitness_plans.id", use_alter=True, name="fk_assessment_assignment"))
    assessed_on = db.Column(db.Date, nullable=False)
    kind = db.Column(db.String(20), nullable=False, default="initial")
    age = db.Column(db.Integer, nullable=False)
    gender = db.Column(db.String(20), nullable=False)
    joining_date = db.Column(db.Date, nullable=False)
    height_cm = db.Column(db.Float, nullable=False)
    weight_kg = db.Column(db.Float, nullable=False)
    target_weight = db.Column(db.Float, nullable=False)
    chest = db.Column(db.Float)
    waist = db.Column(db.Float)
    hip = db.Column(db.Float)
    arm = db.Column(db.Float)
    body_fat = db.Column(db.Float)
    goal_id = db.Column(db.Integer, db.ForeignKey("fitness_categories.id"), nullable=False)
    food_preference = db.Column(db.String(30), nullable=False)
    eggs_allowed = db.Column(db.Boolean, nullable=False, default=False)
    diet_preference = db.Column(db.Text, default="")
    training_level = db.Column(db.String(20), nullable=False)
    activity_level = db.Column(db.String(30), nullable=False)
    experience = db.Column(db.Text, default="")
    injuries = db.Column(db.Text, default="")
    allergies = db.Column(db.Text, default="")
    restrictions = db.Column(db.Text, default="")
    dislikes = db.Column(db.Text, default="")
    health_limitations = db.Column(db.Text, default="")
    trainer_instructions = db.Column(db.Text, default="")
    remarks = db.Column(db.Text, default="")
    photo = db.Column(db.String(80))
    member = db.relationship("User", foreign_keys=[member_id])
    trainer = db.relationship("User", foreign_keys=[trainer_id])
    goal = db.relationship("FitnessCategory")

    @property
    def bmi(self):
        return round(self.weight_kg / (self.height_cm / 100) ** 2, 1)


class MemberFitnessPlan(FitnessTimestamp, db.Model):
    __tablename__ = "member_fitness_plans"
    id = db.Column(db.Integer, primary_key=True)
    member_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    diet_plan_id = db.Column(db.Integer, db.ForeignKey("diet_plans.id"))
    workout_plan_id = db.Column(db.Integer, db.ForeignKey("workout_plans.id"))
    assessment_id = db.Column(db.Integer, db.ForeignKey("fitness_assessments.id"), nullable=False)
    trainer_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    start_date = db.Column(db.Date, nullable=False)
    end_date = db.Column(db.Date, nullable=False)
    duration = db.Column(db.Integer, nullable=False)
    status = db.Column(db.String(20), nullable=False, default="active")
    snapshot = db.Column(db.JSON, nullable=False)
    override_reason = db.Column(db.Text, default="")
    health_review = db.Column(db.Text, default="")
    member = db.relationship("User", foreign_keys=[member_id])
    trainer = db.relationship("User", foreign_keys=[trainer_id])
    assessment = db.relationship("FitnessAssessment", foreign_keys=[assessment_id])
    __table_args__ = (db.CheckConstraint("duration IN (7,15,30)"), db.CheckConstraint("end_date >= start_date"))


class DailyFitnessLog(FitnessTimestamp, db.Model):
    __tablename__ = "daily_fitness_logs"
    id = db.Column(db.Integer, primary_key=True)
    member_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    assignment_id = db.Column(db.Integer, db.ForeignKey("member_fitness_plans.id"), nullable=False)
    date = db.Column(db.Date, nullable=False)
    water_litres = db.Column(db.Float, nullable=False, default=0)
    weight_kg = db.Column(db.Float)
    remarks = db.Column(db.Text, default="")
    completions = db.relationship("FitnessActivityCompletion", cascade="all, delete-orphan")
    __table_args__ = (db.UniqueConstraint("member_id", "assignment_id", "date"),)


class FitnessActivityCompletion(FitnessTimestamp, db.Model):
    __tablename__ = "fitness_activity_completions"
    id = db.Column(db.Integer, primary_key=True)
    log_id = db.Column(db.Integer, db.ForeignKey("daily_fitness_logs.id"), nullable=False)
    kind = db.Column(db.String(10), nullable=False)
    activity_key = db.Column(db.String(80), nullable=False)
    completed = db.Column(db.Boolean, nullable=False, default=False)
    __table_args__ = (db.UniqueConstraint("log_id", "kind", "activity_key"),)


class MonthlyProgress(FitnessTimestamp, db.Model):
    __tablename__ = "monthly_progress"
    id = db.Column(db.Integer, primary_key=True)
    assignment_id = db.Column(db.Integer, db.ForeignKey("member_fitness_plans.id"), nullable=False)
    member_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    created_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    period_start = db.Column(db.Date, nullable=False)
    period_end = db.Column(db.Date, nullable=False)
    payload = db.Column(db.JSON, nullable=False)
