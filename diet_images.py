"""Local food photography for starter and custom food records."""
from pathlib import Path
from flask import current_app, url_for

STARTER_FOOD_IMAGES = {
    "Water": "water", "Rolled oats": "rolled-oats", "Banana": "banana", "Apple": "apple",
    "Almonds": "almonds", "Brown rice (cooked)": "brown-rice", "Dal (cooked)": "dal",
    "Chickpeas (cooked)": "chickpeas", "Whole-wheat roti": "roti", "Mixed vegetables": "mixed-vegetables",
    "Tofu": "tofu", "Soy milk (unsweetened)": "soy-milk", "Milk": "milk", "Plain curd": "curd",
    "Paneer": "paneer", "Chicken breast (cooked)": "chicken", "Fish (cooked)": "fish",
}

DIET_COVERS = {
    "vegetarian": ("vegetarian-plan", "Vegetarian plate of paneer, dal, rice and roti"),
    "non_vegetarian": ("non-vegetarian-plan", "Grilled chicken, rice and vegetables"),
    "vegan": ("vegan-plan", "Vegan bowl with tofu, lentils, brown rice and leafy vegetables"),
}

PROGRAM_FOOD = {
    "weight-loss": "dal", "weight-gain": "roti", "muscle-building": "paneer",
    "general-fitness": "brown-rice", "strength-training": "rolled-oats",
}

def food_photo_folder():
    return current_app.config.get("FOOD_PHOTO_FOLDER", Path(current_app.instance_path) / "food_photos")

def food_photo_url(name, photo_id=None):
    if photo_id:
        return url_for("fitness_programs.food_photo", photo_id=photo_id)
    if image := STARTER_FOOD_IMAGES.get(name):
        return url_for("static", filename=f"media/diet/{image}.webp")
    return None


def food_photo_path(name, photo_id=None):
    if photo_id:
        from models import FoodPhoto, db
        photo = db.session.get(FoodPhoto, photo_id)
        if photo:
            return Path(food_photo_folder()) / photo.filename
    if image := STARTER_FOOD_IMAGES.get(name):
        return Path(current_app.static_folder) / "media" / "diet" / f"{image}.webp"
    return None
