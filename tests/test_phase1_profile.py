import io
import pytest
from PIL import Image
from app import create_app
from extensions import db
from users.models import User
from config import Config


class TestConfig(Config):
    TESTING = True
    WTF_CSRF_ENABLED = False
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"


@pytest.fixture
def app():
    app = create_app(TestConfig)
    with app.app_context():
        db.create_all()
        yield app
        db.session.remove()
        db.drop_all()


@pytest.fixture
def client(app):
    return app.test_client()


def create_user(role="renter", email="user@example.com"):
    user = User(
        username="Test User",
        email=email,
        phone_number="+15551234567",
        role=role,
        is_active=True
    )
    user.set_password("OldPassword123!")
    db.session.add(user)
    db.session.commit()
    return user


def test_view_profile_requires_login(client):
    """Test unauthenticated user cannot view profile."""
    res = client.get("/users/profile", follow_redirects=True)
    assert b"Please log in" in res.data


def test_view_profile_authenticated(client):
    """Test authenticated user can view their profile."""
    create_user(role="renter", email="renter@test.com")
    client.post("/auth/login", data={"email": "renter@test.com", "password": "OldPassword123!"})

    res = client.get("/users/profile")
    assert res.status_code == 200
    assert b"Test User" in res.data
    assert b"renter@test.com" in res.data
    assert b"Renter" in res.data


def test_edit_profile_info(client):
    """Test updating user profile details."""
    create_user(role="owner", email="owner@test.com")
    client.post("/auth/login", data={"email": "owner@test.com", "password": "OldPassword123!"})

    res = client.post("/users/profile/edit", data={
        "username": "Updated Owner Name",
        "email": "owner_new@test.com",
        "phone_number": "+19998887777",
        "location": "Seattle, WA",
        "bio": "I rent premium photography gear."
    }, follow_redirects=True)

    assert res.status_code == 200
    assert b"Updated Owner Name" in res.data
    assert b"Seattle, WA" in res.data
    assert b"I rent premium photography gear." in res.data

    user = User.query.filter_by(email="owner_new@test.com").first()
    assert user is not None
    assert user.username == "Updated Owner Name"
    assert user.phone_number == "+19998887777"


def test_edit_profile_avatar_upload(client):
    """Test uploading an avatar image with Pillow thumbnailing."""
    create_user(role="renter", email="avatar@test.com")
    client.post("/auth/login", data={"email": "avatar@test.com", "password": "OldPassword123!"})

    # Create dummy in-memory image
    img = Image.new("RGB", (400, 400), color="blue")
    img_bytes = io.BytesIO()
    img.save(img_bytes, format="PNG")
    img_bytes.seek(0)

    res = client.post("/users/profile/edit", data={
        "username": "Avatar Tester",
        "email": "avatar@test.com",
        "phone_number": "+15551234567",
        "location": "Denver, CO",
        "bio": "Nature lover",
        "avatar": (img_bytes, "my_avatar.png")
    }, content_type="multipart/form-data", follow_redirects=True)

    assert res.status_code == 200
    user = User.query.filter_by(email="avatar@test.com").first()
    assert user.profile_image is not None
    assert user.profile_image.startswith("avatar_")
    assert user.profile_image.endswith(".png")


def test_change_password_success(client):
    """Test successfully changing user password."""
    create_user(role="renter", email="pwd@test.com")
    client.post("/auth/login", data={"email": "pwd@test.com", "password": "OldPassword123!"})

    res = client.post("/users/profile/change-password", data={
        "current_password": "OldPassword123!",
        "new_password": "NewSecretPassword99!",
        "confirm_new_password": "NewSecretPassword99!"
    }, follow_redirects=True)

    assert res.status_code == 200
    assert b"password has been changed successfully" in res.data

    user = User.query.filter_by(email="pwd@test.com").first()
    assert user.check_password("NewSecretPassword99!")
    assert not user.check_password("OldPassword123!")


def test_change_password_invalid_current(client):
    """Test changing password fails when current password is wrong."""
    create_user(role="renter", email="pwd2@test.com")
    client.post("/auth/login", data={"email": "pwd2@test.com", "password": "OldPassword123!"})

    res = client.post("/users/profile/change-password", data={
        "current_password": "WrongCurrentPassword",
        "new_password": "NewSecretPassword99!",
        "confirm_new_password": "NewSecretPassword99!"
    }, follow_redirects=True)

    assert b"Current password is incorrect" in res.data
