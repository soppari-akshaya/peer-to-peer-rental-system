import os
import click
from flask import Flask, redirect, url_for, request, session, flash
from flask_login import current_user, logout_user
from sqlalchemy import text, or_, inspect
from werkzeug.middleware.proxy_fix import ProxyFix

from config import Config
from extensions import db, login_manager, socketio, csrf
from users.models import User

# Import models so SQLAlchemy registers all tables
import items.models
import bookings.models
import payments.models
import chat.models
import notifications.models
import disputes.models

from auth import auth_bp
from users import users_bp
from admin import admin_bp
from items import items_bp
from bookings import bookings_bp
from payments import payments_bp
from chat import chat_bp
from reviews import reviews_bp
from notifications import notifications_bp
from disputes import disputes_bp
from utils.helpers import format_inr, format_date_in, format_datetime_ist


def run_safe_migrations():
    """Safely add any missing columns to existing SQLite or PostgreSQL tables without dropping data."""
    dialect = db.engine.dialect.name
    conn = db.engine.connect()
    try:
        if dialect == "postgresql":
            insp = inspect(db.engine)
            tables = set(insp.get_table_names())
            if "users" in tables:
                ucols = {c["name"]: c for c in insp.get_columns("users")}
                if "firebase_uid" not in ucols:
                    conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS firebase_uid VARCHAR(128)"))
                if "auth_provider" not in ucols:
                    conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS auth_provider VARCHAR(30) NOT NULL DEFAULT 'local'"))
                if "last_seen" not in ucols:
                    conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS last_seen TIMESTAMP"))
                if "is_demo" not in ucols:
                    conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS is_demo BOOLEAN NOT NULL DEFAULT FALSE"))
                if ucols.get("password_hash") and not ucols["password_hash"].get("nullable", True):
                    conn.execute(text("ALTER TABLE users ALTER COLUMN password_hash DROP NOT NULL"))
                conn.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS ix_users_firebase_uid ON users (firebase_uid)"))
            if "conversations" in tables:
                conn.execute(text("ALTER TABLE conversations ADD COLUMN IF NOT EXISTS booking_id INTEGER"))
                conn.execute(text("ALTER TABLE conversations ADD COLUMN IF NOT EXISTS is_demo BOOLEAN NOT NULL DEFAULT FALSE"))
            if "messages" in tables:
                conn.execute(text("ALTER TABLE messages ADD COLUMN IF NOT EXISTS status VARCHAR(20) NOT NULL DEFAULT 'sent'"))
                conn.execute(text("ALTER TABLE messages ADD COLUMN IF NOT EXISTS is_demo BOOLEAN NOT NULL DEFAULT FALSE"))
                conn.execute(text("ALTER TABLE messages ADD COLUMN IF NOT EXISTS delivered_at TIMESTAMP"))
                conn.execute(text("ALTER TABLE messages ADD COLUMN IF NOT EXISTS read_at TIMESTAMP"))
                conn.execute(text("ALTER TABLE messages ADD COLUMN IF NOT EXISTS message_type VARCHAR(30) NOT NULL DEFAULT 'text'"))
                conn.execute(text("ALTER TABLE messages ADD COLUMN IF NOT EXISTS latitude DOUBLE PRECISION"))
                conn.execute(text("ALTER TABLE messages ADD COLUMN IF NOT EXISTS longitude DOUBLE PRECISION"))
                conn.execute(text("ALTER TABLE messages ADD COLUMN IF NOT EXISTS live_expires_at TIMESTAMP"))
                conn.execute(text("ALTER TABLE messages ADD COLUMN IF NOT EXISTS live_active BOOLEAN NOT NULL DEFAULT FALSE"))
                conn.execute(text("ALTER TABLE messages ADD COLUMN IF NOT EXISTS live_ended_at TIMESTAMP"))
                conn.execute(text("UPDATE messages SET status = 'read' WHERE is_read = TRUE AND status = 'sent'"))
            if "reviews" in tables:
                conn.execute(text("ALTER TABLE reviews ADD COLUMN IF NOT EXISTS booking_id INTEGER"))
                conn.execute(text("ALTER TABLE reviews ADD COLUMN IF NOT EXISTS reviewee_id INTEGER"))
                conn.execute(text("ALTER TABLE reviews ADD COLUMN IF NOT EXISTS review_type VARCHAR(20) DEFAULT 'item'"))
                conn.execute(text("ALTER TABLE reviews ADD COLUMN IF NOT EXISTS is_demo BOOLEAN DEFAULT FALSE"))
                conn.execute(text("ALTER TABLE reviews ADD COLUMN IF NOT EXISTS reviewer_location VARCHAR(100)"))
            if "payments" in tables:
                conn.execute(text("ALTER TABLE payments ADD COLUMN IF NOT EXISTS platform_fee DOUBLE PRECISION DEFAULT 0.0"))
                conn.execute(text("ALTER TABLE payments ADD COLUMN IF NOT EXISTS currency VARCHAR(10) DEFAULT 'INR'"))
                conn.execute(text("ALTER TABLE payments ADD COLUMN IF NOT EXISTS gateway_signature VARCHAR(255)"))
                conn.execute(text("ALTER TABLE payments ADD COLUMN IF NOT EXISTS failure_reason TEXT"))
                conn.execute(text("ALTER TABLE payments ADD COLUMN IF NOT EXISTS refund_id VARCHAR(100)"))
                conn.execute(text("ALTER TABLE payments ADD COLUMN IF NOT EXISTS refund_status VARCHAR(30) DEFAULT 'None'"))
                conn.execute(text("ALTER TABLE payments ADD COLUMN IF NOT EXISTS updated_at TIMESTAMP"))
            if "bookings" in tables:
                conn.execute(text(
                    "UPDATE bookings SET status = 'Payment Pending' "
                    "WHERE status IN ('Pending', 'Pending Approval', 'Approved', 'Approved – Payment Pending')"
                ))
            conn.commit()
            return

        if dialect != "sqlite":
            return

        uinfo = conn.execute(text("PRAGMA table_info(users)")).fetchall()
        if uinfo:
            ucols = {row[1]: row for row in uinfo}
            pwd_notnull = ucols.get("password_hash") and ucols["password_hash"][3] == 1
            if "firebase_uid" not in ucols or "auth_provider" not in ucols or pwd_notnull:
                # Rebuild users table cleanly once so password_hash is nullable and Google fields exist
                has_uid = "firebase_uid" in ucols
                has_prov = "auth_provider" in ucols
                has_seen = "last_seen" in ucols
                has_demo = "is_demo" in ucols
                uid_expr = "firebase_uid" if has_uid else "NULL"
                prov_expr = "COALESCE(auth_provider, 'local')" if has_prov else "'local'"
                seen_expr = "last_seen" if has_seen else "NULL"
                demo_expr = "COALESCE(is_demo, 0)" if has_demo else "0"
                conn.execute(text("PRAGMA foreign_keys=OFF"))
                conn.execute(text("DROP TABLE IF EXISTS users_new"))
                conn.execute(text("""
                    CREATE TABLE users_new (
                        id INTEGER PRIMARY KEY,
                        username VARCHAR(100) NOT NULL,
                        email VARCHAR(150) NOT NULL UNIQUE,
                        phone_number VARCHAR(30),
                        password_hash VARCHAR(255),
                        firebase_uid VARCHAR(128) UNIQUE,
                        auth_provider VARCHAR(30) NOT NULL DEFAULT 'local',
                        role VARCHAR(20) NOT NULL DEFAULT 'renter',
                        profile_image VARCHAR(255) DEFAULT 'default_avatar.png',
                        bio TEXT,
                        location VARCHAR(150),
                        is_active BOOLEAN NOT NULL DEFAULT 1,
                        is_verified BOOLEAN NOT NULL DEFAULT 0,
                        is_demo BOOLEAN NOT NULL DEFAULT 0,
                        last_seen DATETIME,
                        created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                        updated_at DATETIME
                    )
                """))
                conn.execute(text(f"""
                    INSERT INTO users_new (
                        id, username, email, phone_number, password_hash, firebase_uid, auth_provider,
                        role, profile_image, bio, location, is_active, is_verified, is_demo, last_seen, created_at, updated_at
                    )
                    SELECT
                        id, username, email, phone_number, password_hash, {uid_expr}, {prov_expr},
                        role, profile_image, bio, location, is_active, is_verified, {demo_expr}, {seen_expr}, created_at, updated_at
                    FROM users
                """))
                conn.execute(text("DROP TABLE users"))
                conn.execute(text("ALTER TABLE users_new RENAME TO users"))
                conn.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS ix_users_email ON users (email)"))
                conn.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS ix_users_firebase_uid ON users (firebase_uid)"))
                conn.commit()
                conn.execute(text("PRAGMA foreign_keys=ON"))
            else:
                if "last_seen" not in ucols:
                    conn.execute(text("ALTER TABLE users ADD COLUMN last_seen DATETIME"))
                if "is_demo" not in ucols:
                    conn.execute(text("ALTER TABLE users ADD COLUMN is_demo BOOLEAN NOT NULL DEFAULT 0"))
                conn.commit()

        cols = [row[1] for row in conn.execute(text("PRAGMA table_info(reviews)")).fetchall()]
        if cols:
            if "booking_id" not in cols:
                conn.execute(text("ALTER TABLE reviews ADD COLUMN booking_id INTEGER"))
            if "reviewee_id" not in cols:
                conn.execute(text("ALTER TABLE reviews ADD COLUMN reviewee_id INTEGER"))
            if "review_type" not in cols:
                conn.execute(text("ALTER TABLE reviews ADD COLUMN review_type VARCHAR(20) DEFAULT 'item'"))
            if "is_demo" not in cols:
                conn.execute(text("ALTER TABLE reviews ADD COLUMN is_demo BOOLEAN DEFAULT 0"))
            if "reviewer_location" not in cols:
                conn.execute(text("ALTER TABLE reviews ADD COLUMN reviewer_location VARCHAR(100)"))
            conn.commit()

        pcols = [row[1] for row in conn.execute(text("PRAGMA table_info(payments)")).fetchall()]
        if pcols:
            if "platform_fee" not in pcols:
                conn.execute(text("ALTER TABLE payments ADD COLUMN platform_fee FLOAT DEFAULT 0.0"))
            if "currency" not in pcols:
                conn.execute(text("ALTER TABLE payments ADD COLUMN currency VARCHAR(10) DEFAULT 'INR'"))
            if "gateway_signature" not in pcols:
                conn.execute(text("ALTER TABLE payments ADD COLUMN gateway_signature VARCHAR(255)"))
            if "failure_reason" not in pcols:
                conn.execute(text("ALTER TABLE payments ADD COLUMN failure_reason TEXT"))
            if "refund_id" not in pcols:
                conn.execute(text("ALTER TABLE payments ADD COLUMN refund_id VARCHAR(100)"))
            if "refund_status" not in pcols:
                conn.execute(text("ALTER TABLE payments ADD COLUMN refund_status VARCHAR(30) DEFAULT 'None'"))
            if "updated_at" not in pcols:
                conn.execute(text("ALTER TABLE payments ADD COLUMN updated_at DATETIME"))
            conn.commit()

        # Normalize legacy booking approval labels safely without deleting rows
        bcols = [row[1] for row in conn.execute(text("PRAGMA table_info(bookings)")).fetchall()]
        if bcols:
            conn.execute(text(
                "UPDATE bookings SET status = 'Payment Pending' "
                "WHERE status IN ('Pending', 'Pending Approval', 'Approved', 'Approved – Payment Pending')"
            ))
            conn.commit()

        # Chat schema additions (booking_id, delivery/read receipts, is_demo separation)
        ccols = [row[1] for row in conn.execute(text("PRAGMA table_info(conversations)")).fetchall()]
        if ccols:
            if "booking_id" not in ccols:
                conn.execute(text("ALTER TABLE conversations ADD COLUMN booking_id INTEGER"))
            if "is_demo" not in ccols:
                conn.execute(text("ALTER TABLE conversations ADD COLUMN is_demo BOOLEAN NOT NULL DEFAULT 0"))
            conn.commit()

        mcols = [row[1] for row in conn.execute(text("PRAGMA table_info(messages)")).fetchall()]
        if mcols:
            if "status" not in mcols:
                conn.execute(text("ALTER TABLE messages ADD COLUMN status VARCHAR(20) NOT NULL DEFAULT 'sent'"))
                conn.execute(text("UPDATE messages SET status = 'read' WHERE is_read = 1"))
            if "is_demo" not in mcols:
                conn.execute(text("ALTER TABLE messages ADD COLUMN is_demo BOOLEAN NOT NULL DEFAULT 0"))
            if "delivered_at" not in mcols:
                conn.execute(text("ALTER TABLE messages ADD COLUMN delivered_at DATETIME"))
            if "read_at" not in mcols:
                conn.execute(text("ALTER TABLE messages ADD COLUMN read_at DATETIME"))
            if "message_type" not in mcols:
                conn.execute(text("ALTER TABLE messages ADD COLUMN message_type VARCHAR(30) NOT NULL DEFAULT 'text'"))
            if "latitude" not in mcols:
                conn.execute(text("ALTER TABLE messages ADD COLUMN latitude FLOAT"))
            if "longitude" not in mcols:
                conn.execute(text("ALTER TABLE messages ADD COLUMN longitude FLOAT"))
            if "live_expires_at" not in mcols:
                conn.execute(text("ALTER TABLE messages ADD COLUMN live_expires_at DATETIME"))
            if "live_active" not in mcols:
                conn.execute(text("ALTER TABLE messages ADD COLUMN live_active BOOLEAN NOT NULL DEFAULT 0"))
            if "live_ended_at" not in mcols:
                conn.execute(text("ALTER TABLE messages ADD COLUMN live_ended_at DATETIME"))
            conn.commit()
    finally:
        conn.close()


def create_app(config_class=Config):
    app = Flask(__name__)
    app.config.from_object(config_class)
    # Respect Render reverse-proxy HTTPS headers (X-Forwarded-Proto / Host)
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_prefix=1)

    for folder in ["instance", "static/uploads/avatars", "static/uploads/items", "static/uploads/chat", "static/uploads/disputes"]:
        os.makedirs(os.path.join(app.root_path, folder), exist_ok=True)

    # Initialize extensions
    db.init_app(app)
    csrf.init_app(app)
    socketio.init_app(app)

    # Register Jinja currency & IST date filters
    app.jinja_env.filters["inr"] = format_inr
    app.jinja_env.filters["date_in"] = format_date_in
    app.jinja_env.filters["datetime_ist"] = format_datetime_ist

    login_manager.init_app(app)
    login_manager.login_view = "auth.login"
    login_manager.login_message = "Please log in to access this page."
    login_manager.login_message_category = "info"

    @login_manager.user_loader
    def load_user(user_id):
        return db.session.get(User, int(user_id))

    # Prevent browser back-button and proxies from caching authenticated pages after logout
    @app.after_request
    def add_no_cache_headers(response):
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, private, max-age=0"
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
        response.headers["Vary"] = "Cookie"
        return response

    # Context processor for live notification & message badges
    @app.context_processor
    def inject_unread_counts():
        if not current_user.is_authenticated:
            return {"unread_notifications_count": 0, "unread_messages_count": 0}
        from notifications.models import Notification
        from chat.models import Conversation, Message

        notif_count = Notification.query.filter_by(user_id=current_user.id, is_read=False).count()
        conv_ids = [
            c.id for c in Conversation.query.filter(
                Conversation.is_demo.is_(False),
                or_(Conversation.renter_id == current_user.id, Conversation.owner_id == current_user.id)
            ).all()
        ]
        msg_count = 0
        if conv_ids:
            msg_count = Message.query.filter(
                Message.conversation_id.in_(conv_ids),
                Message.sender_id != current_user.id,
                Message.is_read.is_(False)
            ).count()
        return {
            "unread_notifications_count": notif_count,
            "unread_messages_count": msg_count
        }

    # Register blueprints
    app.register_blueprint(auth_bp, url_prefix="/auth")
    app.register_blueprint(users_bp, url_prefix="/users")
    app.register_blueprint(admin_bp, url_prefix="/admin")
    app.register_blueprint(items_bp, url_prefix="/items")
    app.register_blueprint(bookings_bp, url_prefix="/bookings")
    app.register_blueprint(payments_bp, url_prefix="/payments")
    app.register_blueprint(chat_bp, url_prefix="/chat")
    app.register_blueprint(reviews_bp, url_prefix="/reviews")
    app.register_blueprint(notifications_bp, url_prefix="/notifications")
    app.register_blueprint(disputes_bp, url_prefix="/disputes")

    @app.route("/")
    def home():
        if current_user.is_authenticated:
            return redirect(url_for(current_user.get_dashboard_url()))
        return redirect(url_for("auth.login"))

    # CLI command to create admin account
    @app.cli.command("create-admin")
    @click.option("--username", prompt="Admin Full Name", default="Admin User")
    @click.option("--email", prompt="Admin Email")
    @click.option("--password", prompt="Admin Password", hide_input=True, confirmation_prompt=True)
    @click.option("--phone", default="+91 98480 00001", help="Admin Phone")
    def create_admin(username, email, password, phone):
        """Create a new administrator account securely."""
        email_clean = email.strip().lower()
        existing = User.query.filter_by(email=email_clean).first()
        if existing:
            click.echo(f"Error: User with email {email_clean} already exists.")
            return

        admin = User(
            username=username.strip(),
            email=email_clean,
            phone_number=phone.strip(),
            role="admin",
            is_active=True,
            is_verified=True
        )
        admin.set_password(password)
        db.session.add(admin)
        db.session.commit()
        click.echo(f"Success: Admin account '{email_clean}' created successfully.")

    with app.app_context():
        db.create_all()
        run_safe_migrations()

        if not app.config.get("TESTING"):
            from items.models import Category, Item
            if Category.query.count() == 0 or Item.query.count() == 0:
                try:
                    from seed import seed_database_in_context
                    seed_database_in_context()
                except Exception as exc:
                    db.session.rollback()
                    app.logger.error(f"Startup demo seeding failed: {exc}")

    @app.cli.command("seed")
    def seed_command():
        """Idempotently populate demo categories and Indian rental items without deleting existing data."""
        from seed import seed_database_in_context
        seed_database_in_context()
        click.echo("Database seeding completed.")

    return app


app = create_app()


def find_available_port(preferred=5000):
    import socket
    preferred = int(os.getenv("PORT", preferred))
    for p in [preferred, 5001, 5050, 8000, 8080]:
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            s.bind(("127.0.0.1", p))
            s.close()
            return p
        except OSError:
            continue
    return preferred


if __name__ == "__main__":
    port = find_available_port(5000)
    debug = os.getenv("FLASK_DEBUG", "0").lower() in ["1", "true"]
    print(f"Starting RentEase server on http://127.0.0.1:{port}")
    socketio.run(
        app,
        host="127.0.0.1",
        port=port,
        debug=debug,
        use_reloader=False,
        allow_unsafe_werkzeug=True
    )
