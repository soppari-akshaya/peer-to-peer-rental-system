import pytest
import firebase_admin.auth as fb_admin_auth

from app import create_app
from config import Config
from extensions import db
from users.models import User
import auth.firebase_service as fb_service


class FirebaseTestConfig(Config):
    TESTING = True
    WTF_CSRF_ENABLED = False
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    FIREBASE_API_KEY = "AIzaSyDummyWebKeyForTests"
    FIREBASE_AUTH_DOMAIN = "rentease-test.firebaseapp.com"
    FIREBASE_PROJECT_ID = "rentease-test"
    FIREBASE_APP_ID = "1:123456:web:abcdef"


@pytest.fixture
def app(monkeypatch):
    # Provide dummy initialized Firebase app marker so verify_firebase_id_token calls firebase_admin.auth.verify_id_token
    monkeypatch.setattr(fb_service, "get_firebase_admin_app", lambda: object())
    monkeypatch.setattr(fb_service, "is_firebase_admin_configured", lambda: True)

    tokens = {
        "valid_new_renter": {
            "uid": "google-uid-renter-001",
            "email": "priya.google@gmail.com",
            "email_verified": True,
            "name": "Priya Google",
            "firebase": {"sign_in_provider": "google.com"},
        },
        "valid_new_owner": {
            "uid": "google-uid-owner-002",
            "email": "arjun.owner@gmail.com",
            "email_verified": True,
            "name": "Arjun Owner",
            "firebase": {"sign_in_provider": "google.com"},
        },
        "valid_existing_local_owner": {
            "uid": "google-uid-existing-003",
            "email": "existing.owner@test.com",
            "email_verified": True,
            "name": "Spoofed Name Ignored",
            "firebase": {"sign_in_provider": "google.com"},
        },
        "valid_existing_admin": {
            "uid": "google-uid-admin-004",
            "email": "existing.admin@test.com",
            "email_verified": True,
            "name": "Platform Admin",
            "firebase": {"sign_in_provider": "google.com"},
        },
        "unverified_email_token": {
            "uid": "google-uid-unverified",
            "email": "unverified@gmail.com",
            "email_verified": False,
            "name": "Unverified User",
            "firebase": {"sign_in_provider": "google.com"},
        },
    }

    def fake_verify_id_token(id_token, app=None):
        if id_token in tokens:
            return tokens[id_token]
        raise fb_admin_auth.InvalidIdTokenError("Token invalid or expired")

    monkeypatch.setattr(fb_admin_auth, "verify_id_token", fake_verify_id_token)

    application = create_app(FirebaseTestConfig)
    with application.app_context():
        db.create_all()

        existing_owner = User(
            username="Existing Owner",
            email="existing.owner@test.com",
            phone_number="+91 98480 55555",
            role="owner",
            is_active=True,
            is_verified=True,
        )
        existing_owner.set_password("OwnerPass123!")

        existing_admin = User(
            username="Admin Master",
            email="existing.admin@test.com",
            phone_number="+91 98480 99999",
            role="admin",
            is_active=True,
            is_verified=True,
        )
        existing_admin.set_password("AdminPass123!")

        local_renter = User(
            username="Local Renter",
            email="local.renter@test.com",
            phone_number="+91 98480 11111",
            role="renter",
            is_active=True,
            is_verified=True,
        )
        local_renter.set_password("RenterPass123!")

        db.session.add_all([existing_owner, existing_admin, local_renter])
        db.session.commit()

    yield application

    with application.app_context():
        db.drop_all()


@pytest.fixture
def client(app):
    return app.test_client()


def test_login_page_shows_continue_with_google_and_existing_login_works(client):
    res = client.get("/auth/login")
    assert res.status_code == 200
    assert b"Continue with Google" in res.data
    assert b'name="csrf-token"' in res.data
    assert b"Log In to RentEase" in res.data

    # Existing email/password login still redirects properly
    login_res = client.post(
        "/auth/login",
        data={"email": "local.renter@test.com", "password": "RenterPass123!"},
        follow_redirects=False,
    )
    assert login_res.status_code == 302
    assert "/users/renter/dashboard" in login_res.headers["Location"]


def test_google_signin_new_renter_with_role_selection_and_no_password_stored(app, client):
    # Step 1: Verify Google ID token -> backend asks for role selection
    res = client.post("/auth/firebase-login", json={"id_token": "valid_new_renter"})
    assert res.status_code == 200
    data = res.get_json()
    assert data["success"] is True
    assert data["needs_role"] is True
    assert data["email"] == "priya.google@gmail.com"

    # Attempt to escalate role to Admin must fail
    bad_role = client.post("/auth/google-complete-role", json={"role": "admin"})
    assert bad_role.status_code == 400
    assert bad_role.get_json()["success"] is False

    # Step 2: Select Renter (ignoring any tampered email/name in payload)
    comp = client.post(
        "/auth/google-complete-role",
        json={"role": "renter", "email": "hacker@evil.com", "name": "Hacker"},
    )
    assert comp.status_code == 200
    comp_data = comp.get_json()
    assert comp_data["success"] is True
    assert comp_data["role"] == "renter"
    assert "/users/renter/dashboard" in comp_data["redirect_url"]

    with app.app_context():
        u = User.query.filter_by(email="priya.google@gmail.com").first()
        assert u is not None
        assert u.firebase_uid == "google-uid-renter-001"
        assert u.auth_provider == "google"
        assert u.password_hash is None
        assert u.role == "renter"
        assert u.check_password("anything") is False

    # Dashboard accessible after login
    assert client.get("/users/renter/dashboard").status_code == 200


def test_google_signin_new_owner_and_repeat_login_skips_role_prompt(app, client):
    res1 = client.post("/auth/firebase-login", json={"id_token": "valid_new_owner"})
    assert res1.status_code == 200
    assert res1.get_json()["needs_role"] is True

    comp = client.post("/auth/google-complete-role", json={"role": "owner"})
    assert comp.status_code == 200
    assert comp.get_json()["role"] == "owner"
    assert "/users/owner/dashboard" in comp.get_json()["redirect_url"]

    # Logout and verify protected route blocked
    logout_res = client.get("/auth/logout", follow_redirects=False)
    assert logout_res.status_code == 302
    assert "/auth/login" in logout_res.headers["Location"]

    prot_res = client.get("/users/owner/dashboard", follow_redirects=False)
    assert prot_res.status_code == 302
    assert "/auth/login" in prot_res.headers["Location"]

    # Repeat Google Sign-In must NOT ask for role again and prevents duplicate user
    res2 = client.post("/auth/firebase-login", json={"id_token": "valid_new_owner"})
    assert res2.status_code == 200
    d2 = res2.get_json()
    assert d2["needs_role"] is False
    assert d2["role"] == "owner"
    assert "/users/owner/dashboard" in d2["redirect_url"]

    with app.app_context():
        assert User.query.filter_by(email="arjun.owner@gmail.com").count() == 1


def test_google_signin_existing_users_retain_roles(app, client):
    # Existing local Owner retains 'owner' role & links firebase_uid
    res_owner = client.post("/auth/firebase-login", json={"id_token": "valid_existing_local_owner"})
    assert res_owner.status_code == 200
    d_owner = res_owner.get_json()
    assert d_owner["needs_role"] is False
    assert d_owner["role"] == "owner"
    assert "/users/owner/dashboard" in d_owner["redirect_url"]

    with app.app_context():
        u = User.query.filter_by(email="existing.owner@test.com").first()
        assert u.firebase_uid == "google-uid-existing-003"
        assert u.role == "owner"

    client.get("/auth/logout")

    # Existing Admin retains 'admin' role and goes to Admin Dashboard
    res_admin = client.post("/auth/firebase-login", json={"id_token": "valid_existing_admin"})
    assert res_admin.status_code == 200
    d_admin = res_admin.get_json()
    assert d_admin["needs_role"] is False
    assert d_admin["role"] == "admin"
    assert "/admin/dashboard" in d_admin["redirect_url"]
    assert client.get("/admin/dashboard").status_code == 200


def test_invalid_expired_and_unverified_firebase_tokens_rejected(app, client):
    for bad_token in ["", "expired_or_forged_jwt", "unverified_email_token"]:
        res = client.post("/auth/firebase-login", json={"id_token": bad_token})
        assert res.status_code == 401
        assert res.get_json()["success"] is False

    # Session must stay unauthenticated
    assert client.get("/users/renter/dashboard", follow_redirects=False).status_code == 302


def test_firebase_login_enforces_csrf_when_enabled(monkeypatch):
    class CsrfFirebaseConfig(FirebaseTestConfig):
        WTF_CSRF_ENABLED = True

    monkeypatch.setattr(fb_service, "get_firebase_admin_app", lambda: object())
    monkeypatch.setattr(fb_service, "is_firebase_admin_configured", lambda: True)

    app_csrf = create_app(CsrfFirebaseConfig)
    with app_csrf.app_context():
        db.create_all()
        test_client = app_csrf.test_client()
        # Missing X-CSRFToken must fail with 400
        res = test_client.post("/auth/firebase-login", json={"id_token": "valid_new_renter"})
        assert res.status_code == 400
        db.drop_all()


def test_missing_or_invalid_service_account_returns_503_and_never_bypasses_auth():
    class MissingCredsConfig(FirebaseTestConfig):
        FIREBASE_SERVICE_ACCOUNT_PATH = "instance/does-not-exist-service-account.json"
        FIREBASE_CREDENTIALS_PATH = ""
        FIREBASE_SERVICE_ACCOUNT_JSON = ""
        FIREBASE_CREDENTIALS_JSON = ""

    app_missing = create_app(MissingCredsConfig)
    with app_missing.app_context():
        db.create_all()
        c = app_missing.test_client()
        res = c.post("/auth/firebase-login", json={"id_token": "some_token"})
        assert res.status_code == 503
        data = res.get_json()
        assert data["success"] is False
        assert "not found" in data["error"].lower()
        assert c.get("/users/renter/dashboard", follow_redirects=False).status_code == 302
        db.drop_all()

    class MalformedJsonConfig(FirebaseTestConfig):
        FIREBASE_SERVICE_ACCOUNT_JSON = "{not-valid-json"
        FIREBASE_SERVICE_ACCOUNT_PATH = ""

    app_bad_json = create_app(MalformedJsonConfig)
    with app_bad_json.app_context():
        db.create_all()
        c2 = app_bad_json.test_client()
        res2 = c2.post("/auth/firebase-login", json={"id_token": "some_token"})
        assert res2.status_code == 503
        assert "invalid or malformed" in res2.get_json()["error"].lower()
        db.drop_all()


def test_parse_service_account_json_supports_escaped_newlines_and_base64():
    import base64
    import json

    sample = {
        "type": "service_account",
        "project_id": "rental-system-427f7",
        "client_email": "firebase-adminsdk@rental-system-427f7.iam.gserviceaccount.com",
        "private_key": "-----BEGIN PRIVATE KEY-----\\nABC\\n-----END PRIVATE KEY-----\\n",
    }
    raw_str = json.dumps(sample)
    parsed_raw = fb_service._parse_service_account_json(raw_str)
    assert "\nABC\n" in parsed_raw["private_key"]
    assert "\\n" not in parsed_raw["private_key"]

    b64_str = base64.b64encode(raw_str.encode("utf-8")).decode("ascii")
    parsed_b64 = fb_service._parse_service_account_json(b64_str)
    assert parsed_b64["project_id"] == "rental-system-427f7"
    assert "\nABC\n" in parsed_b64["private_key"]


def test_split_env_service_account_generation_and_preserve_existing(tmp_path, monkeypatch):
    import json

    # Missing required split env vars -> refuses to create incomplete file and lists exact names
    class IncompleteSplitEnvConfig(FirebaseTestConfig):
        FIREBASE_SERVICE_ACCOUNT_PATH = ""
        FIREBASE_CREDENTIALS_PATH = ""
        FIREBASE_SERVICE_ACCOUNT_JSON = ""
        FIREBASE_CREDENTIALS_JSON = ""
        FIREBASE_PRIVATE_KEY_ID = ""
        FIREBASE_PRIVATE_KEY = ""
        FIREBASE_CLIENT_EMAIL = ""
        FIREBASE_CLIENT_ID = ""
        FIREBASE_CLIENT_X509_CERT_URL = ""

    app_inc = create_app(IncompleteSplitEnvConfig)
    target = tmp_path / "firebase-service-account.json"
    with app_inc.app_context():
        ok, err = fb_service.ensure_service_account_file_from_env(str(target))
        assert ok is False
        assert not target.exists()
        for req_var in (
            "FIREBASE_PRIVATE_KEY_ID",
            "FIREBASE_PRIVATE_KEY",
            "FIREBASE_CLIENT_EMAIL",
            "FIREBASE_CLIENT_ID",
            "FIREBASE_CLIENT_X509_CERT_URL",
        ):
            assert req_var in err

    # Complete split env vars -> generates valid JSON with normalized private_key newlines
    class CompleteSplitEnvConfig(IncompleteSplitEnvConfig):
        FIREBASE_PROJECT_ID = "rental-system-427f7"
        FIREBASE_PRIVATE_KEY_ID = "keyid123"
        FIREBASE_PRIVATE_KEY = "-----BEGIN PRIVATE KEY-----\\nLINE1\\n-----END PRIVATE KEY-----\\n"
        FIREBASE_CLIENT_EMAIL = "firebase-adminsdk@rental-system-427f7.iam.gserviceaccount.com"
        FIREBASE_CLIENT_ID = "1234567890"
        FIREBASE_CLIENT_X509_CERT_URL = "https://www.googleapis.com/robot/v1/metadata/x509/test"

    app_ok = create_app(CompleteSplitEnvConfig)
    with app_ok.app_context():
        ok2, err2 = fb_service.ensure_service_account_file_from_env(str(target))
        assert ok2 is True
        assert err2 is None
        written = json.loads(target.read_text(encoding="utf-8"))
        assert written["type"] == "service_account"
        assert written["project_id"] == "rental-system-427f7"
        assert written["private_key_id"] == "keyid123"
        assert "\nLINE1\n" in written["private_key"]
        assert written["auth_uri"] == "https://accounts.google.com/o/oauth2/auth"
        assert written["token_uri"] == "https://oauth2.googleapis.com/token"

        # Existing valid credentials file must NOT be overwritten
        monkeypatch.setitem(app_ok.config, "FIREBASE_PRIVATE_KEY_ID", "different_key_should_not_overwrite")
        ok3, _ = fb_service.ensure_service_account_file_from_env(str(target))
        assert ok3 is True
        assert json.loads(target.read_text(encoding="utf-8"))["private_key_id"] == "keyid123"


def test_render_secret_path_local_path_override_and_project_id_validation(tmp_path, monkeypatch):
    import json

    class PathResolutionConfig(FirebaseTestConfig):
        FIREBASE_PROJECT_ID = "rental-system-427f7"
        FIREBASE_SERVICE_ACCOUNT_PATH = ""
        FIREBASE_CREDENTIALS_PATH = ""
        FIREBASE_SERVICE_ACCOUNT_JSON = ""
        FIREBASE_CREDENTIALS_JSON = ""

    def _make_sa(proj_id):
        return json.dumps({
            "type": "service_account",
            "project_id": proj_id,
            "private_key_id": "kid1",
            "private_key": "-----BEGIN PRIVATE KEY-----\nMIIBVQ==\n-----END PRIVATE KEY-----\n",
            "client_email": f"sa@{proj_id}.iam.gserviceaccount.com",
            "client_id": "123",
        })

    render_file = tmp_path / "render_sa.json"
    render_file.write_text(_make_sa("rental-system-427f7"), encoding="utf-8")
    override_file = tmp_path / "override_sa.json"
    override_file.write_text(_make_sa("rental-system-427f7"), encoding="utf-8")

    # 1. Default without explicit override resolves Render Secret File path first
    monkeypatch.setattr(fb_service, "RENDER_DEFAULT_SECRET_PATH", str(render_file))
    app_render = create_app(PathResolutionConfig)
    with app_render.app_context():
        kind, src, err = fb_service._resolve_credentials_source()
        assert err is None
        assert kind == "json"
        assert src["project_id"] == "rental-system-427f7"

    # 2. Explicit FIREBASE_SERVICE_ACCOUNT_PATH overrides default paths
    class OverrideConfig(PathResolutionConfig):
        FIREBASE_SERVICE_ACCOUNT_PATH = str(override_file)

    app_override = create_app(OverrideConfig)
    with app_override.app_context():
        kind, src, err = fb_service._resolve_credentials_source()
        assert err is None
        assert kind == "json"
        assert src["project_id"] == "rental-system-427f7"

    # 3. Project ID mismatch between Admin JSON and Web SDK fails cleanly with 503
    mismatch_file = tmp_path / "mismatch_sa.json"
    mismatch_file.write_text(_make_sa("other-project-999"), encoding="utf-8")

    class MismatchConfig(PathResolutionConfig):
        FIREBASE_SERVICE_ACCOUNT_PATH = str(mismatch_file)

    app_mismatch = create_app(MismatchConfig)
    with app_mismatch.app_context():
        db.create_all()
        res = app_mismatch.test_client().post("/auth/firebase-login", json={"id_token": "tok"})
        assert res.status_code == 503
        assert "does not match" in res.get_json()["error"].lower()
        db.drop_all()


def test_firebase_admin_initialized_only_once(tmp_path, monkeypatch):
    import json
    import firebase_admin

    sa_file = tmp_path / "once_sa.json"
    sa_file.write_text(json.dumps({
        "type": "service_account",
        "project_id": "rental-system-427f7",
        "private_key_id": "kid1",
        "private_key": "-----BEGIN PRIVATE KEY-----\nMIIBVQ==\n-----END PRIVATE KEY-----\n",
        "client_email": "sa@rental-system-427f7.iam.gserviceaccount.com",
    }), encoding="utf-8")

    class OnceConfig(FirebaseTestConfig):
        FIREBASE_PROJECT_ID = "rental-system-427f7"
        FIREBASE_SERVICE_ACCOUNT_PATH = str(sa_file)

    fake_apps = {}
    init_calls = {"count": 0}
    sentinel_app = object()

    monkeypatch.setattr(firebase_admin, "_apps", fake_apps)
    monkeypatch.setattr(firebase_admin, "get_app", lambda name: fake_apps[name])
    monkeypatch.setattr(fb_service.credentials, "Certificate", lambda src: object())

    def fake_init(cred, name=None):
        init_calls["count"] += 1
        fake_apps[name] = sentinel_app
        return sentinel_app

    monkeypatch.setattr(firebase_admin, "initialize_app", fake_init)

    app_once = create_app(OnceConfig)
    with app_once.app_context():
        a1 = fb_service.get_firebase_admin_app()
        a2 = fb_service.get_firebase_admin_app()
        assert a1 is sentinel_app
        assert a2 is sentinel_app
        assert init_calls["count"] == 1



