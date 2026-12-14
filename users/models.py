from datetime import datetime
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash
from extensions import db


class User(UserMixin, db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(150), unique=True, nullable=False, index=True)
    phone_number = db.Column(db.String(30), nullable=True)
    password_hash = db.Column(db.String(255), nullable=True)
    firebase_uid = db.Column(db.String(128), unique=True, nullable=True, index=True)
    auth_provider = db.Column(db.String(30), nullable=False, default="local")

    # Allowed roles: "renter", "owner", "admin"
    role = db.Column(
        db.String(20),
        nullable=False,
        default="renter"
    )

    profile_image = db.Column(db.String(255), nullable=True, default="default_avatar.png")
    bio = db.Column(db.Text, nullable=True)
    location = db.Column(db.String(150), nullable=True)

    is_active = db.Column(db.Boolean, default=True, nullable=False)
    is_verified = db.Column(db.Boolean, default=False, nullable=False)
    last_seen = db.Column(db.DateTime, nullable=True)
    
    created_at = db.Column(
        db.DateTime,
        default=datetime.utcnow,
        server_default=db.func.current_timestamp()
    )
    updated_at = db.Column(
        db.DateTime,
        default=datetime.utcnow,
        onupdate=datetime.utcnow
    )

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        if not self.password_hash:
            return False
        return check_password_hash(self.password_hash, password)

    @property
    def is_renter(self):
        return self.role == "renter"

    @property
    def is_owner(self):
        return self.role == "owner"

    @property
    def is_admin(self):
        return self.role == "admin"

    def get_dashboard_url(self):
        if self.is_admin:
            return "admin.dashboard"
        elif self.is_owner:
            return "users.owner_dashboard"
        return "users.renter_dashboard"

    def __repr__(self):
        return f"<User id={self.id} email='{self.email}' role='{self.role}'>"
