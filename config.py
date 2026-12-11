import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent

load_dotenv(BASE_DIR / ".env")


def resolve_database_uri(raw_url=None):
    """Return PostgreSQL URI from DATABASE_URL when configured, else local SQLite."""
    db_url = (raw_url if raw_url is not None else os.getenv("DATABASE_URL", "")).strip()
    if db_url:
        if db_url.startswith("postgres://"):
            return db_url.replace("postgres://", "postgresql://", 1)
        return db_url
    return f"sqlite:///{BASE_DIR / 'instance' / 'rental_system.db'}"


class Config:
    SECRET_KEY = os.getenv(
        "SECRET_KEY",
        "dev-secret-key-change-later"
    )

    SQLALCHEMY_DATABASE_URI = resolve_database_uri()

    SQLALCHEMY_ENGINE_OPTIONS = {
        "pool_pre_ping": True,
    }

    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # Secure session & Remember-Me cookies (automatically Secure=True behind Render HTTPS)
    IS_PRODUCTION = bool(os.getenv("RENDER") or os.getenv("FLASK_ENV") == "production")
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = IS_PRODUCTION
    REMEMBER_COOKIE_HTTPONLY = True
    REMEMBER_COOKIE_SAMESITE = "Lax"
    REMEMBER_COOKIE_SECURE = IS_PRODUCTION

    MAX_CONTENT_LENGTH = 16 * 1024 * 1024

    UPLOAD_FOLDER = str(BASE_DIR / "static" / "uploads")
    AVATARS_FOLDER = str(BASE_DIR / "static" / "uploads" / "avatars")
    ITEMS_FOLDER = str(BASE_DIR / "static" / "uploads" / "items")
    CHAT_FOLDER = str(BASE_DIR / "static" / "uploads" / "chat")
    DISPUTES_FOLDER = str(BASE_DIR / "static" / "uploads" / "disputes")

    ALLOWED_IMAGE_EXTENSIONS = {"png", "jpg", "jpeg", "webp"}
    ALLOWED_ATTACHMENT_EXTENSIONS = {"png", "jpg", "jpeg", "webp", "pdf", "txt"}

    # Razorpay Gateway Configuration
    RAZORPAY_KEY_ID = os.getenv("RAZORPAY_KEY_ID", "")
    RAZORPAY_KEY_SECRET = os.getenv("RAZORPAY_KEY_SECRET", "")
    RAZORPAY_LIVE_ENABLED = os.getenv("RAZORPAY_LIVE_ENABLED", "0") == "1"
    PLATFORM_FEE_PERCENT = float(os.getenv("PLATFORM_FEE_PERCENT", "0") or 0)

    # Firebase Authentication & Admin SDK Configuration
    FIREBASE_API_KEY = os.getenv("FIREBASE_API_KEY", "")
    FIREBASE_AUTH_DOMAIN = os.getenv("FIREBASE_AUTH_DOMAIN", "")
    FIREBASE_PROJECT_ID = os.getenv("FIREBASE_PROJECT_ID", "")
    FIREBASE_STORAGE_BUCKET = os.getenv("FIREBASE_STORAGE_BUCKET", "")
    FIREBASE_MESSAGING_SENDER_ID = os.getenv("FIREBASE_MESSAGING_SENDER_ID", "")
    FIREBASE_APP_ID = os.getenv("FIREBASE_APP_ID", "")
    FIREBASE_SERVICE_ACCOUNT_PATH = (
        os.getenv("FIREBASE_SERVICE_ACCOUNT_PATH", "")
        or os.getenv("FIREBASE_CREDENTIALS_PATH", "")
    )
    FIREBASE_CREDENTIALS_PATH = os.getenv("FIREBASE_CREDENTIALS_PATH", "")
    FIREBASE_SERVICE_ACCOUNT_JSON = (
        os.getenv("FIREBASE_SERVICE_ACCOUNT_JSON", "")
        or os.getenv("FIREBASE_CREDENTIALS_JSON", "")
    )
    FIREBASE_CREDENTIALS_JSON = os.getenv("FIREBASE_CREDENTIALS_JSON", "")

    @classmethod
    def is_razorpay_configured(cls):
        key_id = (cls.RAZORPAY_KEY_ID or "").strip()
        key_secret = (cls.RAZORPAY_KEY_SECRET or "").strip()
        if not key_id or not key_secret:
            return False
        if key_id == "your_razorpay_key_id" or key_secret == "your_razorpay_key_secret":
            return False
        # Keep live mode disabled unless explicitly enabled
        if key_id.startswith("rzp_live_") and not cls.RAZORPAY_LIVE_ENABLED:
            return False
        return True

    @classmethod
    def get_firebase_web_config(cls):
        api_key = (cls.FIREBASE_API_KEY or "").strip()
        auth_domain = (cls.FIREBASE_AUTH_DOMAIN or "").strip()
        project_id = (cls.FIREBASE_PROJECT_ID or "").strip()
        if not api_key or not auth_domain or not project_id:
            return None
        if api_key.startswith("your_") or project_id.startswith("your-"):
            return None
        return {
            "apiKey": api_key,
            "authDomain": auth_domain,
            "projectId": project_id,
            "storageBucket": (cls.FIREBASE_STORAGE_BUCKET or "").strip(),
            "messagingSenderId": (cls.FIREBASE_MESSAGING_SENDER_ID or "").strip(),
            "appId": (cls.FIREBASE_APP_ID or "").strip(),
        }
