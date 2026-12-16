import os
from dotenv import load_dotenv

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
load_dotenv(os.path.join(BASE_DIR, ".env"))


class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY")
    SESSION_COOKIE_SAMESITE = "Lax"
    GOOGLE_CLIENT_ID = os.environ.get("GOOGLE_CLIENT_ID", "").strip()
    GOOGLE_CLIENT_SECRET = os.environ.get("GOOGLE_CLIENT_SECRET", "").strip()
    GOOGLE_REDIRECT_URI = os.environ.get("GOOGLE_REDIRECT_URI", "").strip()

    # Relative sqlite path is resolved by Flask-SQLAlchemy inside the
    # instance folder, so this creates instance/fitzone.db
    SQLALCHEMY_DATABASE_URI = os.environ.get("DATABASE_URL", "sqlite:///fitzone.db")
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # Member photo upload rules (BR-08): jpg / png, max 2 MB
    UPLOAD_FOLDER = os.path.join(BASE_DIR, "static", "uploads", "members")
    QRCODE_FOLDER = os.path.join(BASE_DIR, "static", "qrcodes")
    MAX_CONTENT_LENGTH = 3 * 1024 * 1024   # request cap; photo rule (2 MB) is checked in utils.save_photo
    ALLOWED_PHOTO_EXTENSIONS = {"jpg", "jpeg", "png"}

    GYM_NAME = "FitZone"
    DEVELOPER_CREDIT_NAME = "Khushal Rathod"
