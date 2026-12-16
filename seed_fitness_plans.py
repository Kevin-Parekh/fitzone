"""Add editable starter plans. Safe to rerun; never resets existing gym data."""
from app import app
from fitness_starters import install_starter_plans

if __name__ == "__main__":
    with app.app_context():
        print("Added:", install_starter_plans())
