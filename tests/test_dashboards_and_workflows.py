import io
from datetime import date, timedelta
import pytest
from PIL import Image

from app import create_app
from extensions import db
from config import Config
from users.models import User
from items.models import Category, Item, Wishlist, AvailabilityBlock, Review
from bookings.models import Booking
from payments.models import Payment
from chat.models import Conversation, Message
from notifications.models import Notification
from disputes.models import Dispute


class WorkflowTestConfig(Config):
    TESTING = True
    WTF_CSRF_ENABLED = False
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    RAZORPAY_KEY_ID = ""
    RAZORPAY_KEY_SECRET = ""


@pytest.fixture
def app():
    app = create_app(WorkflowTestConfig)
    with app.app_context():
        db.create_all()

        # Seed categories & users
        cat = Category(name="Electronics", slug="electronics", icon="bi-laptop", description="Tech")
        db.session.add(cat)

        renter = User(username="Sai Kiran", email="renter1@test.com", phone_number="+91 98480 11222", role="renter", is_active=True)
        renter.set_password("Password123!")

        renter2 = User(username="Ananya Rao", email="renter2@test.com", phone_number="+91 98480 11333", role="renter", is_active=True)
        renter2.set_password("Password123!")

        owner = User(username="Akash Reddy", email="owner1@test.com", phone_number="+91 98490 22333", role="owner", is_active=True)
        owner.set_password("Password123!")

        owner2 = User(username="Rahul Varma", email="owner2@test.com", phone_number="+91 98490 22444", role="owner", is_active=True)
        owner2.set_password("Password123!")

        admin = User(username="Admin One", email="admin1@test.com", phone_number="+91 98480 99000", role="admin", is_active=True, is_verified=True)
        admin.set_password("AdminPass123!")

        db.session.add_all([renter, renter2, owner, owner2, admin])
        db.session.commit()

        item = Item(
            owner_id=owner.id,
            category_id=cat.id,
            title="DSLR Camera Kit",
            description="Full frame mirrorless kit for rent in Hyderabad.",
            brand="Sony",
            condition="Like New",
            daily_price=800.0,
            weekly_price=4500.0,
            monthly_price=15000.0,
            security_deposit=5000.0,
            location="Madhapur, Hyderabad - 500081",
            city="Hyderabad, Telangana",
            is_available=True
        )
        db.session.add(item)
        db.session.commit()

        yield app
        db.session.remove()
        db.drop_all()


@pytest.fixture
def client(app):
    return app.test_client()


def login_as(client, email, password="Password123!"):
    return client.post("/auth/login", data={"email": email, "password": password}, follow_redirects=True)


def test_landing_page_and_no_cache_after_logout(client):
    """Unauthenticated root redirects to login; logout sets no-cache and protects back navigation."""
    res = client.get("/", follow_redirects=False)
    assert res.status_code == 302
    assert "/auth/login" in res.location

    # Protected URLs redirect unauthenticated users to login
    for url in [
        "/users/renter/dashboard",
        "/users/owner/dashboard",
        "/admin/dashboard",
        "/items/",
        "/bookings/renter",
        "/bookings/owner",
        "/payments/renter",
        "/chat/",
        "/notifications/",
        "/disputes/renter"
    ]:
        r = client.get(url, follow_redirects=False)
        assert r.status_code == 302
        assert "/auth/login" in r.location

    # Login, verify no-cache header, then logout
    login_res = login_as(client, "renter1@test.com")
    assert b"Renter Dashboard" in login_res.data
    assert "no-store" in login_res.headers.get("Cache-Control", "")

    logout_res = client.get("/auth/logout", follow_redirects=False)
    assert logout_res.status_code == 302
    assert "/auth/login" in logout_res.location

    # Direct access after logout must redirect back to login
    after = client.get("/users/renter/dashboard", follow_redirects=False)
    assert after.status_code == 302
    assert "/auth/login" in after.location


def test_strict_role_based_access_control(client):
    """Ensure renters, owners, and admins cannot access unauthorized role routes."""
    login_as(client, "renter1@test.com")
    for owner_url in [
        "/users/owner/dashboard",
        "/items/owner/my-listings",
        "/items/owner/add",
        "/bookings/owner",
        "/bookings/owner/calendar",
        "/payments/owner/earnings",
        "/payments/owner/deposits",
        "/reviews/owner",
        "/disputes/owner",
        "/admin/dashboard",
        "/admin/users"
    ]:
        r = client.get(owner_url, follow_redirects=True)
        assert b"You do not have permission" in r.data
        assert b"Renter Dashboard" in r.data

    client.get("/auth/logout")
    login_as(client, "owner1@test.com")
    for renter_url in [
        "/users/renter/dashboard",
        "/bookings/renter",
        "/bookings/renter/history",
        "/users/wishlist",
        "/payments/renter",
        "/disputes/renter",
        "/admin/dashboard"
    ]:
        r = client.get(renter_url, follow_redirects=True)
        assert b"You do not have permission" in r.data
        assert b"Owner Dashboard" in r.data


def test_owner_item_crud_and_ownership_protection(client, app):
    """Owner creates item with image, edits, toggles, and cannot edit another owner's item."""
    login_as(client, "owner1@test.com")
    with app.app_context():
        cat = Category.query.first()
        cat_id = cat.id

    img = Image.new("RGB", (300, 300), color="navy")
    img_io = io.BytesIO()
    img.save(img_io, format="PNG")
    img_io.seek(0)

    res_create = client.post("/items/owner/add", data={
        "title": "DJI RS3 Gimbal",
        "category_id": cat_id,
        "brand": "DJI",
        "condition": "Brand New",
        "description": "3-axis motorized gimbal stabilizer for mirrorless cameras.",
        "specifications": "Payload 3kg\n12h Battery",
        "daily_price": 25.0,
        "weekly_price": 140.0,
        "monthly_price": 450.0,
        "security_deposit": 100.0,
        "location": "Capitol Hill",
        "city": "Seattle, WA",
        "is_available": "y",
        "images": (img_io, "gimbal.png")
    }, content_type="multipart/form-data", follow_redirects=True)

    assert res_create.status_code == 200
    assert b"DJI RS3 Gimbal" in res_create.data

    with app.app_context():
        new_item = Item.query.filter_by(title="DJI RS3 Gimbal").first()
        assert new_item is not None
        assert new_item.primary_image.startswith("item_")
        new_item_id = new_item.id

    # Owner2 cannot edit or delete Owner1's item
    client.get("/auth/logout")
    login_as(client, "owner2@test.com")
    r_edit = client.get(f"/items/owner/edit/{new_item_id}", follow_redirects=True)
    assert b"do not have permission" in r_edit.data
    r_del = client.post(f"/items/owner/delete/{new_item_id}", follow_redirects=True)
    assert b"do not have permission" in r_del.data

    # Owner1 edits and toggles availability
    client.get("/auth/logout")
    login_as(client, "owner1@test.com")
    r_tog = client.post(f"/items/owner/toggle/{new_item_id}", follow_redirects=True)
    assert b"deactivated" in r_tog.data
    r_del_ok = client.post(f"/items/owner/delete/{new_item_id}", follow_redirects=True)
    assert b"has been deleted" in r_del_ok.data


def test_full_rental_lifecycle_booking_conflict_payment_review_dispute(client, app):
    """End-to-end test: Wishlist, Booking, Overlap Prevention, Payment, Handover, Return, Review, Dispute, Admin."""
    with app.app_context():
        item = Item.query.first()
        item_id = item.id

    start_d = (date.today() + timedelta(days=5)).strftime("%Y-%m-%d")
    end_d = (date.today() + timedelta(days=7)).strftime("%Y-%m-%d")

    # 1. Renter adds & prevents duplicate wishlist
    login_as(client, "renter1@test.com")
    client.post(f"/users/wishlist/toggle/{item_id}", follow_redirects=True)
    res_wl = client.get("/users/wishlist")
    assert b"DSLR Camera Kit" in res_wl.data

    # 2. Renter submits booking -> created directly with Payment Pending, Pay Now shown immediately
    res_req = client.post(f"/bookings/request/{item_id}", data={
        "start_date": start_d,
        "end_date": end_d,
        "notes": "Picking up at 10 AM IST"
    }, follow_redirects=True)
    assert res_req.status_code == 200
    assert b"Booking created" in res_req.data
    assert b"Pay Now" in res_req.data
    assert "₹7,400".encode("utf-8") in res_req.data

    with app.app_context():
        bk = Booking.query.first()
        bk_id = bk.id
        assert bk.status == "Payment Pending"
        assert bk.rental_amount == 2400.0
        assert bk.total_amount == 7400.0
        assert bk.payment is not None
        assert bk.payment.status == "Not Initiated"

    # 3. Owner sees Payment Pending on dashboard & Manage Bookings without Accept/Reject buttons
    client.get("/auth/logout")
    login_as(client, "owner1@test.com")
    res_owner_dash = client.get("/users/owner/dashboard")
    assert b"Payment Pending" in res_owner_dash.data
    assert b"Accept" not in res_owner_dash.data
    res_owner_bk = client.get("/bookings/owner")
    assert b"Payment Pending" in res_owner_bk.data
    assert b"Accept" not in res_owner_bk.data

    # 4. Renter2 tries to book overlapping dates -> Blocked!
    client.get("/auth/logout")
    login_as(client, "renter2@test.com")
    res_conflict = client.post(f"/bookings/request/{item_id}", data={
        "start_date": start_d,
        "end_date": end_d
    }, follow_redirects=True)
    assert b"overlap with an existing booking" in res_conflict.data

    # 5. Renter1 sees Pay Now in My Bookings & completes Test Mode Checkout
    client.get("/auth/logout")
    login_as(client, "renter1@test.com")
    res_mb = client.get("/bookings/renter")
    assert b"Pay Now" in res_mb.data
    res_pay = client.post(f"/payments/test-checkout/{bk_id}", data={"test_action": "success"}, follow_redirects=True)
    assert b"Booking confirmed" in res_pay.data

    with app.app_context():
        p = Payment.query.filter_by(booking_id=bk_id).first()
        assert p.status == "Successful"
        assert p.deposit_status == "Collected"
        assert p.is_test_mode is True

    # 6. Handover (Owner + Renter) -> Active, then Return (Renter + Owner) -> Completed
    client.post(f"/bookings/pickup/renter/{bk_id}", follow_redirects=True)
    client.get("/auth/logout")
    login_as(client, "owner1@test.com")
    client.post(f"/bookings/pickup/owner/{bk_id}", follow_redirects=True)

    with app.app_context():
        assert db.session.get(Booking, bk_id).status == "Active"

    client.get("/auth/logout")
    login_as(client, "renter1@test.com")
    client.post(f"/bookings/return/renter/{bk_id}", follow_redirects=True)

    client.get("/auth/logout")
    login_as(client, "owner1@test.com")
    client.post(f"/bookings/return/owner/{bk_id}", data={"return_condition": "Good"}, follow_redirects=True)

    with app.app_context():
        assert db.session.get(Booking, bk_id).status == "Completed"

    # Owner refunds security deposit
    with app.app_context():
        pay_id = Payment.query.filter_by(booking_id=bk_id).first().id
    res_ref = client.post(f"/payments/owner/deposit/{pay_id}", data={"deposit_action": "refund_full"}, follow_redirects=True)
    assert b"Security deposit refund" in res_ref.data

    # 7. Renter submits review (and duplicate review is blocked)
    client.get("/auth/logout")
    login_as(client, "renter1@test.com")
    res_rev = client.post(f"/reviews/submit/{bk_id}", data={"rating": 4, "comment": "Great camera!"}, follow_redirects=True)
    assert b"Thank you! Your review has been published" in res_rev.data

    res_dup = client.post(f"/reviews/submit/{bk_id}", data={"rating": 5, "comment": "Dup"}, follow_redirects=True)
    assert b"already submitted a review" in res_dup.data

    # 8. Chat permission test
    res_chat = client.get(f"/chat/start/{item_id}", follow_redirects=True)
    assert res_chat.status_code == 200
    with app.app_context():
        conv_id = Conversation.query.first().id

    client.post(f"/chat/{conv_id}", data={"content": "Thanks for the smooth rental!"}, follow_redirects=True)

    # Renter2 cannot access Renter1's conversation
    client.get("/auth/logout")
    login_as(client, "renter2@test.com")
    res_chat_deny = client.get(f"/chat/{conv_id}", follow_redirects=True)
    assert b"do not have permission" in res_chat_deny.data

    # 9. Dispute + Admin Resolution
    client.get("/auth/logout")
    login_as(client, "renter1@test.com")
    res_disp = client.post("/disputes/create", data={
        "booking_id": bk_id,
        "category": "Payment Issue",
        "description": "Testing dispute resolution workflow end to end."
    }, follow_redirects=True)
    assert b"Dispute submitted" in res_disp.data

    client.get("/auth/logout")
    login_as(client, "admin1@test.com", "AdminPass123!")
    res_adm = client.get("/admin/dashboard")
    assert res_adm.status_code == 200
    assert "₹2,400".encode("utf-8") in res_adm.data  # real INR revenue from SQLite!

    with app.app_context():
        disp_id = Dispute.query.first().id
    res_resolve = client.post(f"/admin/disputes/update/{disp_id}", data={
        "status": "Resolved",
        "admin_notes": "Deposit refund verified."
    }, follow_redirects=True)
    assert b"updated to Resolved" in res_resolve.data
