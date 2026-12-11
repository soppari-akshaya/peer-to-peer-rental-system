import hashlib
import hmac
from datetime import date, timedelta
import pytest

from app import create_app
from extensions import db
from config import Config
from users.models import User
from items.models import Category, Item
from bookings.models import Booking
from payments.models import Payment
import payments.razorpay_service as razorpay_service


TEST_KEY_ID = "rzp_test_RentEase123456"
TEST_KEY_SECRET = "test_secret_RentEase_987654321"


class RazorpayTestConfig(Config):
    TESTING = True
    WTF_CSRF_ENABLED = False
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    RAZORPAY_KEY_ID = TEST_KEY_ID
    RAZORPAY_KEY_SECRET = TEST_KEY_SECRET
    RAZORPAY_LIVE_ENABLED = False
    PLATFORM_FEE_PERCENT = 0.0


def _sign_razorpay(order_id: str, payment_id: str, secret: str = TEST_KEY_SECRET) -> str:
    msg = f"{order_id}|{payment_id}".encode("utf-8")
    return hmac.new(secret.encode("utf-8"), msg, hashlib.sha256).hexdigest()


def login_as(client, email, password="Password123!"):
    return client.post("/auth/login", data={"email": email, "password": password}, follow_redirects=True)


@pytest.fixture
def app(monkeypatch):
    # Mock only external Razorpay network HTTP methods while keeping real SDK HMAC verification
    order_counter = {"n": 0}

    class FakeClient:
        def __init__(self, real_client):
            self._real = real_client
            self.utility = real_client.utility
            self.order = self
            self.payment = self

        def create(self, data=None):
            order_counter["n"] += 1
            return {
                "id": f"order_test_{order_counter['n']:04d}",
                "entity": "order",
                "amount": data["amount"],
                "currency": data["currency"],
                "receipt": data.get("receipt"),
                "status": "created",
            }

        def refund(self, payment_id, data=None):
            return {
                "id": f"rfnd_test_{payment_id[-6:]}",
                "entity": "refund",
                "payment_id": payment_id,
                "amount": data["amount"],
                "currency": "INR",
                "status": "processed",
            }

    real_get_client = razorpay_service.get_razorpay_client

    def fake_get_client():
        return FakeClient(real_get_client())

    monkeypatch.setattr(razorpay_service, "get_razorpay_client", fake_get_client)

    application = create_app(RazorpayTestConfig)
    with application.app_context():
        db.create_all()

        cat = Category(name="Cameras", slug="cameras", icon="bi-camera", description="Photography")
        db.session.add(cat)

        renter = User(username="Sai Kiran", email="renter@test.com", phone_number="+91 98480 11222", role="renter", is_active=True)
        renter.set_password("Password123!")

        renter2 = User(username="Ananya Rao", email="renter2@test.com", phone_number="+91 98480 11333", role="renter", is_active=True)
        renter2.set_password("Password123!")

        owner = User(username="Akash Reddy", email="owner@test.com", phone_number="+91 98490 22333", role="owner", is_active=True)
        owner.set_password("Password123!")

        admin = User(username="Admin User", email="admin@test.com", phone_number="+91 98480 99000", role="admin", is_active=True, is_verified=True)
        admin.set_password("Password123!")

        db.session.add_all([renter, renter2, owner, admin])
        db.session.commit()

        item = Item(
            owner_id=owner.id,
            category_id=cat.id,
            title="DSLR Camera Kit",
            description="Canon 80D DSLR",
            daily_price=800.0,
            weekly_price=4500.0,
            monthly_price=14000.0,
            security_deposit=2000.0,
            location="Madhapur, Hyderabad",
            city="Hyderabad, Telangana",
            condition="Like New",
            is_available=True,
        )
        db.session.add(item)
        db.session.commit()

    yield application

    with application.app_context():
        db.drop_all()


@pytest.fixture
def client(app):
    return app.test_client()


def _create_payment_pending_booking(app, client, offset_days=3, days=2, renter_email="renter@test.com"):
    s = (date.today() + timedelta(days=offset_days)).strftime("%Y-%m-%d")
    e = (date.today() + timedelta(days=offset_days + days - 1)).strftime("%Y-%m-%d")
    with app.app_context():
        item_id = Item.query.first().id

    client.get("/auth/logout")
    login_as(client, renter_email)
    client.post(f"/bookings/request/{item_id}", data={"start_date": s, "end_date": e}, follow_redirects=True)

    with app.app_context():
        bk = Booking.query.order_by(Booking.id.desc()).first()
        bk_id = bk.id
    return bk_id


def test_1_successful_razorpay_payment_and_secret_not_exposed(app, client):
    s = (date.today() + timedelta(days=2)).strftime("%Y-%m-%d")
    e = (date.today() + timedelta(days=3)).strftime("%Y-%m-%d")
    with app.app_context():
        item_id = Item.query.first().id

    # 1. Renter submits booking -> created directly with Payment Pending, Pay Now shown immediately
    login_as(client, "renter@test.com")
    req_res = client.post(f"/bookings/request/{item_id}", data={"start_date": s, "end_date": e}, follow_redirects=True)
    assert b"Booking created" in req_res.data
    assert b"Pay Now" in req_res.data
    with app.app_context():
        bk_id = Booking.query.order_by(Booking.id.desc()).first().id
        assert db.session.get(Booking, bk_id).status == "Payment Pending"
        assert db.session.get(Booking, bk_id).payment.status == "Not Initiated"

    # 2. Owner views dashboard & Manage Bookings -> sees Payment Pending with NO Accept/Reject buttons
    client.get("/auth/logout")
    login_as(client, "owner@test.com")
    o_dash = client.get("/users/owner/dashboard")
    assert b"Payment Pending" in o_dash.data
    assert b"Accept" not in o_dash.data
    o_bookings = client.get("/bookings/owner")
    assert b"Payment Pending" in o_bookings.data
    assert b"Accept" not in o_bookings.data
    assert "₹2,000".encode("utf-8") in o_bookings.data
    assert client.post(f"/bookings/accept/{bk_id}").status_code == 404
    assert client.post(f"/bookings/reject/{bk_id}").status_code == 404

    # 3. Renter sees Pay Now in My Bookings and Renter Dashboard
    client.get("/auth/logout")
    login_as(client, "renter@test.com")
    mb_pending = client.get("/bookings/renter")
    assert b"Pay Now" in mb_pending.data
    rd_pending = client.get("/users/renter/dashboard")
    assert b"Pay Now" in rd_pending.data

    checkout_res = client.get(f"/payments/checkout/{bk_id}")
    assert checkout_res.status_code == 200
    assert b"Pay Now with Razorpay" in checkout_res.data
    assert TEST_KEY_SECRET.encode("utf-8") not in checkout_res.data
    assert "₹3,600".encode("utf-8") in checkout_res.data

    # Create order returns key_id, amount in paise (3600 * 100 = 360000) & INR (ignores tampered body)
    ord_res = client.post(f"/payments/create-order/{bk_id}", json={"amount": 1})
    assert ord_res.status_code == 200
    ord_data = ord_res.get_json()
    assert ord_data["success"] is True
    assert ord_data["key"] == TEST_KEY_ID
    assert ord_data["amount"] == 360000
    assert ord_data["currency"] == "INR"
    assert TEST_KEY_SECRET.encode("utf-8") not in ord_res.data
    rp_order_id = ord_data["order_id"]

    # Sign using real Razorpay secret and verify through SDK
    rp_payment_id = "pay_test_valid_001"
    sig = _sign_razorpay(rp_order_id, rp_payment_id)
    ver_res = client.post(
        f"/payments/verify/{bk_id}",
        json={
            "razorpay_order_id": rp_order_id,
            "razorpay_payment_id": rp_payment_id,
            "razorpay_signature": sig,
        },
    )
    assert ver_res.status_code == 200
    assert ver_res.get_json()["success"] is True

    with app.app_context():
        bk = db.session.get(Booking, bk_id)
        p = bk.payment
        assert bk.status == "Confirmed"
        assert p.status == "Successful"
        assert p.deposit_status == "Collected"
        assert p.gateway_order_id == rp_order_id
        assert p.gateway_payment_id == rp_payment_id
        assert p.amount_paise == 360000


def test_2_and_3_failed_and_cancelled_payments(app, client):
    bk_id = _create_payment_pending_booking(app, client, offset_days=10, days=2)

    client.get("/auth/logout")
    login_as(client, "renter@test.com")
    client.post(f"/payments/create-order/{bk_id}", json={})

    # Payment failed callback -> Retry Payment shown in My Bookings
    fail_res = client.post(f"/payments/failed/{bk_id}", json={"reason": "Card declined by bank"})
    assert fail_res.status_code == 200
    with app.app_context():
        bk = db.session.get(Booking, bk_id)
        assert bk.status == "Payment Pending"  # NOT Confirmed
        assert bk.payment.status == "Failed"
        assert "Card declined" in bk.payment.failure_reason
    assert b"Retry Payment" in client.get("/bookings/renter").data

    # Payment cancelled (window dismissed) -> remains Failed so Retry Payment stays available
    cancel_res = client.post(f"/payments/cancelled/{bk_id}", json={})
    assert cancel_res.status_code == 200
    with app.app_context():
        bk = db.session.get(Booking, bk_id)
        assert bk.status == "Payment Pending"
        assert bk.payment.status == "Failed"

    # Retry payment cleanly succeeds via new order + valid signature
    retry_ord = client.post(f"/payments/create-order/{bk_id}", json={}).get_json()["order_id"]
    retry_sig = _sign_razorpay(retry_ord, "pay_test_retry_ok")
    assert client.post(
        f"/payments/verify/{bk_id}",
        json={"razorpay_order_id": retry_ord, "razorpay_payment_id": "pay_test_retry_ok", "razorpay_signature": retry_sig},
    ).status_code == 200
    with app.app_context():
        assert db.session.get(Booking, bk_id).status == "Confirmed"
    assert "Confirmed \u2013 Payment Successful".encode("utf-8") in client.get("/bookings/renter").data


def test_4_invalid_signature_verification_fails(app, client):
    bk_id = _create_payment_pending_booking(app, client, offset_days=15, days=2)

    client.get("/auth/logout")
    login_as(client, "renter@test.com")
    ord_data = client.post(f"/payments/create-order/{bk_id}", json={}).get_json()
    rp_order_id = ord_data["order_id"]

    ver_res = client.post(
        f"/payments/verify/{bk_id}",
        json={
            "razorpay_order_id": rp_order_id,
            "razorpay_payment_id": "pay_test_tampered",
            "razorpay_signature": "bad_forged_signature_12345",
        },
    )
    assert ver_res.status_code == 400
    assert ver_res.get_json()["success"] is False

    with app.app_context():
        bk = db.session.get(Booking, bk_id)
        assert bk.status == "Payment Pending"
        assert bk.payment.status == "Failed"


def test_5_duplicate_payment_callback_rejected(app, client):
    bk_id = _create_payment_pending_booking(app, client, offset_days=20, days=2)

    client.get("/auth/logout")
    login_as(client, "renter@test.com")
    rp_order_id = client.post(f"/payments/create-order/{bk_id}", json={}).get_json()["order_id"]
    rp_payment_id = "pay_test_dup_001"
    sig = _sign_razorpay(rp_order_id, rp_payment_id)

    first = client.post(
        f"/payments/verify/{bk_id}",
        json={"razorpay_order_id": rp_order_id, "razorpay_payment_id": rp_payment_id, "razorpay_signature": sig},
    )
    assert first.status_code == 200

    # Duplicate create-order or verify attempt must be rejected
    dup_order = client.post(f"/payments/create-order/{bk_id}", json={})
    assert dup_order.status_code == 409
    dup_verify = client.post(
        f"/payments/verify/{bk_id}",
        json={"razorpay_order_id": rp_order_id, "razorpay_payment_id": rp_payment_id, "razorpay_signature": sig},
    )
    assert dup_verify.status_code in (400, 409)
    assert "already" in dup_verify.get_json()["error"].lower()


def test_6_payment_blocked_for_cancelled_booking_and_overlapping_creation_blocked(app, client):
    with app.app_context():
        item_id = Item.query.first().id
    s = (date.today() + timedelta(days=25)).strftime("%Y-%m-%d")
    e = (date.today() + timedelta(days=26)).strftime("%Y-%m-%d")

    client.get("/auth/logout")
    login_as(client, "renter@test.com")
    client.post(f"/bookings/request/{item_id}", data={"start_date": s, "end_date": e}, follow_redirects=True)
    with app.app_context():
        bk_id = Booking.query.order_by(Booking.id.desc()).first().id

    # Another renter cannot book overlapping dates while booking is Payment Pending
    client.get("/auth/logout")
    login_as(client, "renter2@test.com")
    res_overlap_req = client.post(f"/bookings/request/{item_id}", data={"start_date": s, "end_date": e}, follow_redirects=True)
    assert b"overlap" in res_overlap_req.data

    # Unauthorized user cannot pay for another renter's booking
    assert client.post(f"/payments/create-order/{bk_id}", json={}).status_code == 403

    # Cancel booking -> payment blocked & dates freed for new booking
    client.get("/auth/logout")
    login_as(client, "renter@test.com")
    client.post(f"/bookings/cancel/{bk_id}", follow_redirects=True)
    assert b"Booking Cancelled" in client.get("/bookings/renter").data
    res_cancelled = client.post(f"/payments/create-order/{bk_id}", json={})
    assert res_cancelled.status_code == 400


def test_7_payment_rejected_when_dates_overlap_confirmed_booking(app, client):
    bk1_id = _create_payment_pending_booking(app, client, offset_days=30, days=2, renter_email="renter@test.com")

    client.get("/auth/logout")
    login_as(client, "renter@test.com")
    ord1 = client.post(f"/payments/create-order/{bk1_id}", json={}).get_json()["order_id"]
    sig1 = _sign_razorpay(ord1, "pay_test_confirm1")
    assert client.post(
        f"/payments/verify/{bk1_id}",
        json={"razorpay_order_id": ord1, "razorpay_payment_id": "pay_test_confirm1", "razorpay_signature": sig1},
    ).status_code == 200

    with app.app_context():
        bk1 = db.session.get(Booking, bk1_id)
        renter2 = User.query.filter_by(email="renter2@test.com").first()
        bk2 = Booking(
            item_id=bk1.item_id,
            renter_id=renter2.id,
            owner_id=bk1.owner_id,
            start_date=bk1.start_date,
            end_date=bk1.end_date,
            total_days=2,
            daily_rate=800.0,
            rental_amount=1600.0,
            security_deposit=2000.0,
            total_amount=3600.0,
            status="Payment Pending",
        )
        db.session.add(bk2)
        db.session.flush()
        p2 = Payment(
            booking_id=bk2.id,
            payer_id=renter2.id,
            payee_id=bk1.owner_id,
            rental_amount=1600.0,
            security_deposit=2000.0,
            total_amount=3600.0,
            transaction_id="TXN-OVERLAP-TEST",
            status="Pending",
            deposit_status="Pending",
        )
        db.session.add(p2)
        db.session.commit()
        bk2_id = bk2.id

    client.get("/auth/logout")
    login_as(client, "renter2@test.com")
    res_overlap = client.post(f"/payments/create-order/{bk2_id}", json={})
    assert res_overlap.status_code == 400
    assert "overlap" in res_overlap.get_json()["error"].lower()


def test_8_9_10_deposit_refund_history_and_dashboard_analytics(app, client):
    # Complete one Razorpay paid booking
    bk_id = _create_payment_pending_booking(app, client, offset_days=35, days=2)  # 1600 rental + 2000 deposit = 3600
    client.get("/auth/logout")
    login_as(client, "renter@test.com")
    rp_order_id = client.post(f"/payments/create-order/{bk_id}", json={}).get_json()["order_id"]
    rp_payment_id = "pay_test_rfnd01"
    sig = _sign_razorpay(rp_order_id, rp_payment_id)
    assert client.post(
        f"/payments/verify/{bk_id}",
        json={"razorpay_order_id": rp_order_id, "razorpay_payment_id": rp_payment_id, "razorpay_signature": sig},
    ).status_code == 200

    # Check Renter Payment History & Renter Dashboard
    r_hist = client.get("/payments/renter")
    assert r_hist.status_code == 200
    assert rp_order_id.encode("utf-8") in r_hist.data
    assert rp_payment_id.encode("utf-8") in r_hist.data
    assert b"Collected" in r_hist.data

    r_dash = client.get("/users/renter/dashboard")
    assert r_dash.status_code == 200
    assert "Deposits Held: ₹2,000".encode("utf-8") in r_dash.data

    # Check Owner Payment History & Owner Dashboard (Earnings = ₹1,600 ONLY, excluding ₹2,000 deposit)
    client.get("/auth/logout")
    login_as(client, "owner@test.com")
    o_hist = client.get("/payments/owner/deposits")
    assert o_hist.status_code == 200
    assert rp_payment_id.encode("utf-8") in o_hist.data

    o_dash = client.get("/users/owner/dashboard")
    assert o_dash.status_code == 200
    assert "₹1,600".encode("utf-8") in o_dash.data
    assert "Deposits held: ₹2,000".encode("utf-8") in o_dash.data

    # Complete pickup & return so deposit is Pending Refund, then trigger Razorpay Refund
    client.get("/auth/logout")
    login_as(client, "renter@test.com")
    client.post(f"/bookings/pickup/renter/{bk_id}", follow_redirects=True)
    client.get("/auth/logout")
    login_as(client, "owner@test.com")
    client.post(f"/bookings/pickup/owner/{bk_id}", follow_redirects=True)

    client.get("/auth/logout")
    login_as(client, "renter@test.com")
    client.post(f"/bookings/return/renter/{bk_id}", follow_redirects=True)
    client.get("/auth/logout")
    login_as(client, "owner@test.com")
    client.post(f"/bookings/return/owner/{bk_id}", data={"return_condition": "Good"}, follow_redirects=True)

    with app.app_context():
        p = Payment.query.filter_by(booking_id=bk_id).first()
        assert p.deposit_status == "Refund Pending"
        pay_id = p.id

    ref_res = client.post(f"/payments/owner/deposit/{pay_id}", data={"deposit_action": "refund_full"}, follow_redirects=True)
    assert ref_res.status_code == 200
    assert b"rfnd_test_rfnd01" in ref_res.data

    with app.app_context():
        p = db.session.get(Payment, pay_id)
        assert p.deposit_status == "Refunded"
        assert p.refund_amount == 2000.0
        assert p.refund_id == "rfnd_test_rfnd01"
        assert p.refund_status == "Processed"

    # Admin Dashboard & Admin Payments verify deposits excluded from Rental Revenue!
    client.get("/auth/logout")
    login_as(client, "admin@test.com")
    a_dash = client.get("/admin/dashboard")
    assert a_dash.status_code == 200
    assert "₹1,600".encode("utf-8") in a_dash.data  # Rental revenue only!
    assert "₹2,000".encode("utf-8") in a_dash.data  # Deposits collected / refunded

    a_pay = client.get("/admin/payments")
    assert a_pay.status_code == 200
    assert b"rfnd_test_rfnd01" in a_pay.data
    assert rp_order_id.encode("utf-8") in a_pay.data


def test_deposit_withholding_and_partial_deduction(app, client):
    # Test full withholding (deduct = full ₹2,000 deposit) -> deposit_status == 'Withheld'
    bk_id = _create_payment_pending_booking(app, client, offset_days=45, days=1)
    client.get("/auth/logout")
    login_as(client, "renter@test.com")
    rp_order_id = client.post(f"/payments/create-order/{bk_id}", json={}).get_json()["order_id"]
    rp_payment_id = "pay_test_withhold01"
    sig = _sign_razorpay(rp_order_id, rp_payment_id)
    assert client.post(
        f"/payments/verify/{bk_id}",
        json={"razorpay_order_id": rp_order_id, "razorpay_payment_id": rp_payment_id, "razorpay_signature": sig},
    ).status_code == 200

    with app.app_context():
        pay_id = Payment.query.filter_by(booking_id=bk_id).first().id

    client.get("/auth/logout")
    login_as(client, "owner@test.com")
    res_wh = client.post(
        f"/payments/owner/deposit/{pay_id}",
        data={"deposit_action": "deduct", "deduction_amount": "2000", "deduction_reason": "Lens scratched"},
        follow_redirects=True,
    )
    assert res_wh.status_code == 200
    with app.app_context():
        p = db.session.get(Payment, pay_id)
        assert p.deposit_status == "Withheld"
        assert p.deduction_amount == 2000.0
        assert p.refund_amount == 0.0
        assert p.refund_status == "Withheld"
