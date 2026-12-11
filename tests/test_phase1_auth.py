import pytest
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


def test_renter_registration(client):
    """Test successful renter registration."""
    response = client.post("/auth/register", data={
        "username": "John Doe",
        "email": "john@example.com",
        "phone_number": "+1234567890",
        "password": "Password123!",
        "confirm_password": "Password123!",
        "role": "renter",
        "terms_accepted": "y"
    }, follow_redirects=True)

    assert response.status_code == 200
    assert b"Account created successfully" in response.data

    user = User.query.filter_by(email="john@example.com").first()
    assert user is not None
    assert user.role == "renter"
    assert user.check_password("Password123!")


def test_owner_registration(client):
    """Test successful owner registration."""
    response = client.post("/auth/register", data={
        "username": "Sarah Smith",
        "email": "sarah@example.com",
        "phone_number": "+1987654321",
        "password": "Password123!",
        "confirm_password": "Password123!",
        "role": "owner",
        "terms_accepted": "y"
    }, follow_redirects=True)

    assert response.status_code == 200
    assert b"Account created successfully" in response.data

    user = User.query.filter_by(email="sarah@example.com").first()
    assert user is not None
    assert user.role == "owner"


def test_duplicate_email_registration(client):
    """Test duplicate email rejection."""
    # Register first
    client.post("/auth/register", data={
        "username": "Alice Wonder",
        "email": "alice@example.com",
        "phone_number": "+1122334455",
        "password": "Password123!",
        "confirm_password": "Password123!",
        "role": "renter",
        "terms_accepted": "y"
    }, follow_redirects=True)

    # Try registering again with same email
    response = client.post("/auth/register", data={
        "username": "Alice Clone",
        "email": "alice@example.com",
        "phone_number": "+1122334499",
        "password": "Password123!",
        "confirm_password": "Password123!",
        "role": "renter",
        "terms_accepted": "y"
    }, follow_redirects=True)

    assert b"already exists" in response.data


def test_cannot_register_as_admin(client):
    """Test public registration cannot register as admin."""
    response = client.post("/auth/register", data={
        "username": "Hacker",
        "email": "hacker@example.com",
        "phone_number": "+1122334499",
        "password": "Password123!",
        "confirm_password": "Password123!",
        "role": "admin",
        "terms_accepted": "y"
    }, follow_redirects=True)

    user = User.query.filter_by(email="hacker@example.com").first()
    assert user is None


def test_terms_required_to_register(client):
    """Test terms and conditions acceptance is required."""
    response = client.post("/auth/register", data={
        "username": "No Terms",
        "email": "noterms@example.com",
        "phone_number": "+1122334499",
        "password": "Password123!",
        "confirm_password": "Password123!",
        "role": "renter"
        # terms_accepted missing
    }, follow_redirects=True)

    assert b"You must agree to the Terms" in response.data
    user = User.query.filter_by(email="noterms@example.com").first()
    assert user is None


def test_login_invalid_credentials(client):
    """Test invalid credentials rejection."""
    response = client.post("/auth/login", data={
        "email": "unknown@example.com",
        "password": "WrongPassword"
    }, follow_redirects=True)

    assert b"Invalid email or password" in response.data


def test_renter_login_redirect(client):
    """Test renter login redirects to renter dashboard."""
    # Create renter
    user = User(
        username="Bob Renter",
        email="bob@example.com",
        role="renter",
        is_active=True
    )
    user.set_password("Secret123!")
    db.session.add(user)
    db.session.commit()

    response = client.post("/auth/login", data={
        "email": "bob@example.com",
        "password": "Secret123!"
    }, follow_redirects=True)

    assert response.status_code == 200
    assert b"Renter Dashboard" in response.data
    assert b"Bob Renter" in response.data


def test_owner_login_redirect(client):
    """Test owner login redirects to owner dashboard."""
    # Create owner
    user = User(
        username="Emma Owner",
        email="emma@example.com",
        role="owner",
        is_active=True
    )
    user.set_password("Secret123!")
    db.session.add(user)
    db.session.commit()

    response = client.post("/auth/login", data={
        "email": "emma@example.com",
        "password": "Secret123!"
    }, follow_redirects=True)

    assert response.status_code == 200
    assert b"Owner Dashboard" in response.data
    assert b"Emma Owner" in response.data


def test_admin_login_redirect(client):
    """Test admin login redirects to admin dashboard."""
    # Create admin
    user = User(
        username="Root Admin",
        email="admin@example.com",
        role="admin",
        is_active=True
    )
    user.set_password("AdminPass123!")
    db.session.add(user)
    db.session.commit()

    response = client.post("/auth/login", data={
        "email": "admin@example.com",
        "password": "AdminPass123!"
    }, follow_redirects=True)

    assert response.status_code == 200
    assert b"Admin Dashboard" in response.data
    assert b"Platform Administration" in response.data


def test_role_based_access_protection(client):
    """Test users cannot access restricted dashboards of other roles."""
    # Create renter
    renter = User(username="Test Renter", email="r@example.com", role="renter", is_active=True)
    renter.set_password("pass1234")
    # Create owner
    owner = User(username="Test Owner", email="o@example.com", role="owner", is_active=True)
    owner.set_password("pass1234")
    db.session.add_all([renter, owner])
    db.session.commit()

    # Log in as renter
    client.post("/auth/login", data={"email": "r@example.com", "password": "pass1234"}, follow_redirects=True)

    # Renter tries to access owner dashboard
    res_owner = client.get("/users/owner/dashboard", follow_redirects=True)
    assert b"You do not have permission" in res_owner.data
    assert b"Renter Dashboard" in res_owner.data  # redirected back to own dashboard

    # Renter tries to access admin dashboard
    res_admin = client.get("/admin/dashboard", follow_redirects=True)
    assert b"You do not have permission" in res_admin.data
    assert b"Renter Dashboard" in res_admin.data


def test_logged_in_redirect_from_login_page(client):
    """Test logged in user visiting /auth/login is redirected to their dashboard."""
    user = User(username="Logged In", email="logged@example.com", role="renter", is_active=True)
    user.set_password("pass1234")
    db.session.add(user)
    db.session.commit()

    client.post("/auth/login", data={"email": "logged@example.com", "password": "pass1234"}, follow_redirects=True)

    response = client.get("/auth/login", follow_redirects=True)
    assert b"Renter Dashboard" in response.data


def test_logout(client):
    """Test user logout."""
    user = User(username="Bye User", email="bye@example.com", role="renter", is_active=True)
    user.set_password("pass1234")
    db.session.add(user)
    db.session.commit()

    client.post("/auth/login", data={"email": "bye@example.com", "password": "pass1234"}, follow_redirects=True)

    res_logout = client.get("/auth/logout", follow_redirects=True)
    assert res_logout.status_code == 200
    assert b"logged out successfully" in res_logout.data

    # Should no longer be able to access renter dashboard
    res_dash = client.get("/users/renter/dashboard", follow_redirects=True)
    assert b"Please log in to access this page" in res_dash.data


def test_password_reset_flow(client):
    """Test forgot password and reset password flow."""
    user = User(username="Reset Tester", email="reset@example.com", role="renter", is_active=True)
    user.set_password("OldPassword123!")
    db.session.add(user)
    db.session.commit()

    # Request password reset
    res_forgot = client.post("/auth/forgot-password", data={
        "email": "reset@example.com"
    }, follow_redirects=True)
    assert res_forgot.status_code == 200
    assert b"Password reset instructions have been generated" in res_forgot.data

    # Generate valid token and reset password
    from auth.routes import get_serializer
    s = get_serializer()
    token = s.dumps("reset@example.com", salt="password-reset-salt")

    res_reset = client.post(f"/auth/reset-password/{token}", data={
        "password": "BrandNewPassword123!",
        "confirm_password": "BrandNewPassword123!"
    }, follow_redirects=True)

    assert res_reset.status_code == 200
    assert b"successfully updated" in res_reset.data

    # Verify new password works and old password fails
    user_updated = User.query.filter_by(email="reset@example.com").first()
    assert user_updated.check_password("BrandNewPassword123!")
    assert not user_updated.check_password("OldPassword123!")


def test_logout_post_remember_me_and_all_roles_with_csrf():
    """Verify POST logout with CSRF + remember_me clears remember_token for Renter, Owner, and Admin."""
    import re
    from app import create_app
    from config import Config

    class CsrfProdProxyConfig(Config):
        TESTING = True
        WTF_CSRF_ENABLED = True
        SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
        SESSION_COOKIE_SECURE = True
        REMEMBER_COOKIE_SECURE = True

    prod_app = create_app(CsrfProdProxyConfig)
    with prod_app.app_context():
        db.create_all()
        for uname, email, role in [
            ("Renter One", "r_out@test.com", "renter"),
            ("Owner One", "o_out@test.com", "owner"),
            ("Admin One", "a_out@test.com", "admin"),
        ]:
            u = User(username=uname, email=email, role=role, is_active=True, is_verified=True)
            u.set_password("StrongPass123!")
            db.session.add(u)
        db.session.commit()

        https_url = "https://rentease.onrender.com"
        https_headers = {"X-Forwarded-Proto": "https", "Referer": "https://rentease.onrender.com/"}
        c = prod_app.test_client()

        for email, dash_path in [
            ("r_out@test.com", "/users/renter/dashboard"),
            ("o_out@test.com", "/users/owner/dashboard"),
            ("a_out@test.com", "/admin/dashboard"),
        ]:
            login_page = c.get("/auth/login", base_url=https_url, headers=https_headers)
            csrf_match = re.search(r'name="csrf_token"[^>]*value="([^"]+)"', login_page.data.decode("utf-8"))
            assert csrf_match
            login_csrf = csrf_match.group(1)

            # Login with remember_me=y over simulated Render HTTPS proxy
            login_res = c.post(
                "/auth/login",
                base_url=https_url,
                data={"email": email, "password": "StrongPass123!", "remember_me": "y", "csrf_token": login_csrf},
                headers=https_headers,
                follow_redirects=False,
            )
            assert login_res.status_code == 302
            assert dash_path in login_res.location

            # Protected dashboard renders CSRF-protected POST logout form & no-cache headers
            dash_res = c.get(dash_path, base_url=https_url, headers=https_headers)
            assert dash_res.status_code == 200
            assert "no-store" in dash_res.headers.get("Cache-Control", "")
            dash_html = dash_res.data.decode("utf-8")
            assert 'method="POST" action="/auth/logout"' in dash_html
            dash_csrf = re.search(r'name="csrf_token"[^>]*value="([^"]+)"', dash_html).group(1)

            # POST logout without CSRF must be rejected (400)
            assert c.post("/auth/logout", base_url=https_url, headers=https_headers).status_code == 400

            # POST logout WITH CSRF succeeds, deletes remember_token, redirects to login
            out_res = c.post(
                "/auth/logout",
                base_url=https_url,
                data={"csrf_token": dash_csrf},
                headers=https_headers,
                follow_redirects=False,
            )
            assert out_res.status_code == 302
            assert "/auth/login" in out_res.location

            # Visiting /auth/login after logout MUST NOT auto-relogin via stale remember_token
            after_login_res = c.get("/auth/login", base_url=https_url, headers=https_headers, follow_redirects=False)
            assert after_login_res.status_code == 200
            assert b"Welcome Back" in after_login_res.data

            # Accessing protected dashboard after logout MUST redirect to login
            blocked_res = c.get(dash_path, base_url=https_url, headers=https_headers, follow_redirects=False)
            assert blocked_res.status_code == 302
            assert "/auth/login" in blocked_res.location

            # User can log back in cleanly after logout
            relogin_csrf = re.search(
                r'name="csrf_token"[^>]*value="([^"]+)"',
                c.get("/auth/login", base_url=https_url, headers=https_headers).data.decode("utf-8"),
            ).group(1)
            relogin_res = c.post(
                "/auth/login",
                base_url=https_url,
                data={"email": email, "password": "StrongPass123!", "csrf_token": relogin_csrf},
                headers=https_headers,
                follow_redirects=False,
            )
            assert relogin_res.status_code == 302
            assert dash_path in relogin_res.location

            # Clean logout before next role iteration
            final_csrf = re.search(
                r'name="csrf_token"[^>]*value="([^"]+)"',
                c.get(dash_path, base_url=https_url, headers=https_headers).data.decode("utf-8"),
            ).group(1)
            c.post("/auth/logout", base_url=https_url, data={"csrf_token": final_csrf}, headers=https_headers)

        db.drop_all()
