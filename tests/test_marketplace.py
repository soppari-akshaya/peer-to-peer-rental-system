import html
import pytest
from app import create_app
from extensions import db
from users.models import User
from items.models import Category, Item, Review
from utils.helpers import format_inr, format_date_in
from config import Config
from seed import seed_database


class MarketplaceTestConfig(Config):
    TESTING = True
    WTF_CSRF_ENABLED = False


@pytest.fixture(scope="module")
def app():
    app = create_app(MarketplaceTestConfig)
    with app.app_context():
        if Item.query.count() < 20:
            seed_database()
    yield app


@pytest.fixture
def client(app):
    c = app.test_client()
    # Log in as seeded Indian renter (Sai Kiran)
    c.post("/auth/login", data={"email": "sai.kiran@rentease.in", "password": "RentalPass123!"}, follow_redirects=True)
    return c


def test_inr_currency_formatting():
    """Verify en-IN Indian Rupee grouping (₹1,500, ₹12,000, ₹1,25,000)."""
    assert format_inr(0) == "₹0"
    assert format_inr(500) == "₹500"
    assert format_inr(1500) == "₹1,500"
    assert format_inr(12000) == "₹12,000"
    assert format_inr(125000) == "₹1,25,000"
    assert format_inr(1250000) == "₹12,50,000"
    assert format_inr(1500.5) == "₹1,500.50"


def test_seed_data_and_idempotency(app):
    """Test 20-30 Indian sample items, 11 categories, and idempotent seeding."""
    with app.app_context():
        c1 = Category.query.count()
        i1 = Item.query.count()
        u1 = User.query.count()
        assert c1 >= 11
        assert i1 >= 25

        # Run seed_database again -> counts must not increase
        seed_database()
        assert Category.query.count() == c1
        assert Item.query.count() == i1
        assert User.query.count() == u1


def test_unauthenticated_root_redirects_to_login(app):
    """Test unauthenticated root / redirects to Login page first."""
    guest = app.test_client()
    res = guest.get("/", follow_redirects=False)
    assert res.status_code == 302
    assert "/auth/login" in res.location


def test_authenticated_root_redirects_to_dashboard(client):
    """Test authenticated renter on / redirects to Renter Dashboard."""
    res = client.get("/", follow_redirects=True)
    assert res.status_code == 200
    assert b"Renter Dashboard" in res.data
    assert b"Sai Kiran" in res.data


def test_marketplace_catalog_index_inr_and_hyderabad(client):
    """Test marketplace shows INR pricing and Hyderabad localities."""
    res = client.get("/items/")
    assert res.status_code == 200
    body = res.data.decode("utf-8")
    assert "Peer-to-Peer Rental Catalog" in body
    assert "Daily Price (₹)" in body
    assert "Madhapur, Hyderabad" in body
    assert "Gachibowli, Hyderabad" in body
    assert "₹" in body


def test_search_by_keyword_indian_items(client):
    """Test searching items by keyword."""
    res = client.get("/items/?q=Royal+Enfield")
    assert res.status_code == 200
    body = res.data.decode("utf-8")
    assert "Royal Enfield Classic 350" in body
    assert "₹800" in body


def test_filter_by_category(client):
    """Test filtering by category slug."""
    res = client.get("/items/?category=vehicles")
    assert res.status_code == 200
    body = res.data.decode("utf-8")
    assert "Firefox 21-Speed" in body
    assert "Hyundai Creta" in body
    assert "HP Pavilion" not in body


def test_filter_by_inr_price_range(client):
    """Test filtering by minimum and maximum INR daily price."""
    res = client.get("/items/?min_price=500&max_price=800")
    assert res.status_code == 200
    body = res.data.decode("utf-8")
    assert "HP Pavilion" in body  # ₹500
    assert "DSLR Camera" in body  # ₹800
    assert "GATE CS" not in body  # ₹50 (excluded)


def test_filter_by_hyderabad_locality(client):
    """Test filtering by Hyderabad locality."""
    res = client.get("/items/?location=Madhapur")
    assert res.status_code == 200
    body = res.data.decode("utf-8")
    assert "Madhapur, Hyderabad" in body
    assert "Indiranagar, Bengaluru" not in body


def test_item_details_page_inr_and_demo_reviews(client, app):
    """Test item details page displays ₹ prices, Hyderabad location, and labelled Demo Review."""
    with app.app_context():
        item = Item.query.filter(Item.title.ilike("%HP Pavilion%")).first()
        item_id = item.id
        title = item.title

    res = client.get(f"/items/{item_id}")
    assert res.status_code == 200
    decoded_html = html.unescape(res.data.decode("utf-8"))
    assert title in decoded_html
    assert "₹500" in decoded_html
    assert "₹5,000" in decoded_html
    assert "Demo Review" in decoded_html
    assert "Madhapur" in decoded_html
    assert "Availability Calendar" in decoded_html


def test_item_details_404_for_invalid_id(client):
    """Test invalid item id returns 404."""
    res = client.get("/items/999999")
    assert res.status_code == 404


def test_booking_requires_login(app):
    """Test booking an item redirects unauthenticated guest to login."""
    guest = app.test_client()
    with app.app_context():
        item = Item.query.first()
        item_id = item.id

    res = guest.get(f"/items/book/{item_id}", follow_redirects=False)
    assert res.status_code == 302
    assert "/auth/login" in res.location


def test_owner_cannot_access_renter_booking_preview(app):
    """Test owner cannot access renter booking preview."""
    owner_client = app.test_client()
    with app.app_context():
        item = Item.query.first()
        owner_email = item.owner.email
        item_id = item.id

    owner_client.post("/auth/login", data={"email": owner_email, "password": "RentalPass123!"}, follow_redirects=True)
    res = owner_client.get(f"/items/book/{item_id}?start_date=2027-01-10&end_date=2027-01-12", follow_redirects=True)
    assert b"You do not have permission" in res.data


def test_renter_can_access_booking_preview_inr(client, app):
    """Test authenticated renter sees INR calculations & DD/MM/YYYY date in booking preview."""
    with app.app_context():
        item = Item.query.filter(Item.title.ilike("%HP Pavilion%")).first()
        item_id = item.id

    res = client.get(f"/items/book/{item_id}?start_date=2027-01-10&end_date=2027-01-12", follow_redirects=True)
    assert res.status_code == 200
    body = res.data.decode("utf-8")
    assert "Review Booking Request" in body
    assert "10/01/2027" in body
    assert "₹1,500" in body  # 3 days * ₹500
    assert "₹5,000" in body  # deposit
    assert "₹6,500" in body  # total payable


def test_database_url_normalization_and_sqlite_fallback():
    """Verify DATABASE_URL supports Render postgres:// normalization and local SQLite fallback."""
    from config import resolve_database_uri

    assert resolve_database_uri("postgres://user:pw@host:5432/mydb") == "postgresql://user:pw@host:5432/mydb"
    assert resolve_database_uri("postgresql://user:pw@host:5432/mydb") == "postgresql://user:pw@host:5432/mydb"
    assert resolve_database_uri("").startswith("sqlite:///")


def test_auto_seed_on_empty_non_test_db_preserves_existing_users(tmp_path):
    """Verify empty deployed DB auto-seeds 28 items without overwriting existing users or duplicating."""
    import sqlite3
    from config import Config

    db_path = tmp_path / "deployed_empty.db"

    class TempProdConfig(Config):
        TESTING = False
        WTF_CSRF_ENABLED = False
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{db_path}"

    # Pre-create schema with an existing real registered user and 0 items
    conn = sqlite3.connect(str(db_path))
    conn.execute("""
        CREATE TABLE users (
            id INTEGER PRIMARY KEY,
            username VARCHAR(100) NOT NULL,
            email VARCHAR(150) NOT NULL UNIQUE,
            phone_number VARCHAR(30),
            password_hash VARCHAR(255),
            role VARCHAR(20) NOT NULL DEFAULT 'renter',
            profile_image VARCHAR(255) DEFAULT 'default_avatar.png',
            bio TEXT,
            location VARCHAR(150),
            is_active BOOLEAN NOT NULL DEFAULT 1,
            is_verified BOOLEAN NOT NULL DEFAULT 0,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            updated_at DATETIME
        )
    """)
    conn.execute(
        "INSERT INTO users (username, email, password_hash, role, is_active, is_verified) "
        "VALUES ('Real Renter', 'real.user@example.com', 'scrypt:dummy', 'renter', 1, 1)"
    )
    conn.commit()
    conn.close()

    deployed_app = create_app(TempProdConfig)
    with deployed_app.app_context():
        assert Category.query.count() == 11
        assert Item.query.count() == 28
        real_u = User.query.filter_by(email="real.user@example.com").first()
        assert real_u is not None
        assert real_u.username == "Real Renter"

    # Re-running create_app must be idempotent (zero duplicates)
    deployed_app_2 = create_app(TempProdConfig)
    with deployed_app_2.app_context():
        assert Category.query.count() == 11
        assert Item.query.count() == 28

        c = deployed_app_2.test_client()
        with c.session_transaction() as sess:
            sess["_user_id"] = str(User.query.filter_by(email="real.user@example.com").first().id)
            sess["_fresh"] = True
        browse_res = c.get("/items/")
        assert browse_res.status_code == 200
        assert "28".encode("utf-8") in browse_res.data
        assert "Hyderabad".encode("utf-8") in browse_res.data
        search_res = c.get("/items/?q=HP+Pavilion")
        assert search_res.status_code == 200
        assert "HP Pavilion 15 Laptop".encode("utf-8") in search_res.data

