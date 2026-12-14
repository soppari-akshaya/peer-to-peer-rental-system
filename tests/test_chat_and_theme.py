import io
from datetime import date, timedelta
import pytest
from PIL import Image

from app import create_app
from extensions import db, socketio
from config import Config
from users.models import User
from items.models import Category, Item
from bookings.models import Booking
from chat.models import Conversation, Message


class ChatThemeTestConfig(Config):
    TESTING = True
    WTF_CSRF_ENABLED = False
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    RAZORPAY_KEY_ID = ""
    RAZORPAY_KEY_SECRET = ""


@pytest.fixture
def app_ctx(tmp_path):
    class TempUploadConfig(ChatThemeTestConfig):
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{tmp_path / 'test_chat.db'}"
        UPLOAD_FOLDER = str(tmp_path / "uploads")
        CHAT_FOLDER = str(tmp_path / "uploads" / "chat")

    flask_app = create_app(TempUploadConfig)
    with flask_app.app_context():
        db.create_all()

        cat = Category(name="Cameras", slug="cameras", icon="bi-camera", description="Cameras")
        db.session.add(cat)

        renter = User(username="Sai Kiran", email="renter@example.com", phone_number="+91 98480 11111", role="renter", is_active=True)
        renter.set_password("Password123!")

        owner = User(username="Akash Reddy", email="owner@example.com", phone_number="+91 98490 22222", role="owner", is_active=True)
        owner.set_password("Password123!")

        outsider = User(username="Rahul Varma", email="outsider@example.com", phone_number="+91 98490 33333", role="renter", is_active=True)
        outsider.set_password("Password123!")

        admin = User(username="Priya Sharma", email="admin@example.com", phone_number="+91 98490 44444", role="admin", is_active=True, is_verified=True)
        admin.set_password("AdminPass123!")

        db.session.add_all([renter, owner, outsider, admin])
        db.session.commit()

        item = Item(
            owner_id=owner.id,
            category_id=cat.id,
            title="Sony Alpha Camera",
            description="Mirrorless camera kit",
            daily_price=800.0,
            security_deposit=2000.0,
            location="Madhapur, Hyderabad",
            condition="Like New",
            is_available=True,
        )
        db.session.add(item)
        db.session.commit()

        booking = Booking(
            item_id=item.id,
            renter_id=renter.id,
            owner_id=owner.id,
            start_date=date.today() + timedelta(days=2),
            end_date=date.today() + timedelta(days=3),
            total_days=2,
            daily_rate=800.0,
            rental_amount=1600.0,
            security_deposit=2000.0,
            total_amount=3600.0,
            status="Confirmed",
        )
        db.session.add(booking)
        db.session.commit()

    yield flask_app


def _login(client, email, password):
    return client.post(
        "/auth/login",
        data={"email": email, "password": password},
        follow_redirects=False,
    )


def test_start_conversation_no_duplicates_and_mobile_list_back(app_ctx):
    renter_client = app_ctx.test_client()
    _login(renter_client, "renter@example.com", "Password123!")

    with app_ctx.app_context():
        item = Item.query.first()
        booking = Booking.query.first()
        item_id = item.id
        booking_id = booking.id

    r1 = renter_client.get(f"/chat/start/{item_id}?booking_id={booking_id}", follow_redirects=False)
    r2 = renter_client.get(f"/chat/start/{item_id}?booking_id={booking_id}", follow_redirects=False)
    assert r1.status_code == 302
    assert r2.status_code == 302
    assert r1.headers["Location"] == r2.headers["Location"]

    with app_ctx.app_context():
        assert Conversation.query.count() == 1
        conv = Conversation.query.first()
        assert conv.booking_id == booking_id

    # Mobile back-to-list query preserves list view instead of auto-opening thread
    inbox_list = renter_client.get("/chat/?list=1")
    assert inbox_list.status_code == 200
    assert b"mobile-mode-list" in inbox_list.data


def test_two_account_realtime_chat_delivery_read_typing_and_presence(app_ctx):
    renter_http = app_ctx.test_client()
    owner_http = app_ctx.test_client()
    _login(renter_http, "renter@example.com", "Password123!")
    _login(owner_http, "owner@example.com", "Password123!")

    with app_ctx.app_context():
        item = Item.query.first()
        booking = Booking.query.first()
        renter_http.get(f"/chat/start/{item.id}?booking_id={booking.id}")
        conv = Conversation.query.first()
        conv_id = conv.id
        renter_id = conv.renter_id
        owner_id = conv.owner_id

    # Renter connects first (owner is offline initially -> status stays 'sent')
    sio_renter = socketio.test_client(app_ctx, flask_test_client=renter_http)
    assert sio_renter.is_connected()
    sio_renter.emit("join_conversation", {"conversation_id": conv_id})
    sio_renter.get_received()  # drain join/connect notifications

    ack = sio_renter.emit(
        "send_chat_message",
        {"conversation_id": conv_id, "content": "Hello, is the camera available on Friday?"},
        callback=True,
    )
    assert ack["ok"] is True
    msg_id = ack["message"]["id"]
    assert ack["message"]["status"] == "sent"

    # Now Owner logs into Socket.IO -> pending message marks as delivered automatically
    sio_owner = socketio.test_client(app_ctx, flask_test_client=owner_http)
    assert sio_owner.is_connected()
    with app_ctx.app_context():
        msg = db.session.get(Message, msg_id)
        assert msg.effective_status == "delivered"
        assert msg.delivered_at is not None

    renter_events_after_owner_connect = sio_renter.get_received()
    event_names = [e["name"] for e in renter_events_after_owner_connect]
    assert "user_status_changed" in event_names
    assert "message_status_updated" in event_names

    # Owner joins conversation -> unread messages automatically mark read and broadcast messages_read
    sio_owner.emit("join_conversation", {"conversation_id": conv_id})
    with app_ctx.app_context():
        msg = db.session.get(Message, msg_id)
        assert msg.effective_status == "read"
        assert msg.is_read is True
        assert msg.read_at is not None

    read_events = [e for e in sio_renter.get_received() if e["name"] == "messages_read"]
    assert len(read_events) >= 1
    assert msg_id in read_events[0]["args"][0]["message_ids"]

    sio_owner.get_received()

    # Owner types and stops typing
    sio_owner.emit("typing", {"conversation_id": conv_id})
    renter_typing = [e for e in sio_renter.get_received() if e["name"] == "user_typing"]
    assert len(renter_typing) == 1
    assert renter_typing[0]["args"][0]["user_id"] == owner_id

    sio_owner.emit("stop_typing", {"conversation_id": conv_id})
    renter_stop = [e for e in sio_renter.get_received() if e["name"] == "user_stop_typing"]
    assert len(renter_stop) == 1

    # Renter sends a second message while Owner is online -> delivered immediately, then explicit mark_messages_read -> read
    ack2 = sio_renter.emit(
        "send_chat_message",
        {"conversation_id": conv_id, "content": "Checking explicit read receipt"},
        callback=True,
    )
    msg2_id = ack2["message"]["id"]
    assert ack2["message"]["status"] == "delivered"
    sio_renter.get_received()
    sio_owner.emit("mark_messages_read", {"conversation_id": conv_id})
    read_events2 = [e for e in sio_renter.get_received() if e["name"] == "messages_read"]
    assert len(read_events2) >= 1
    assert msg2_id in read_events2[0]["args"][0]["message_ids"]

    # Owner replies in real time -> Renter receives without refreshing page
    reply_ack = sio_owner.emit(
        "send_chat_message",
        {"conversation_id": conv_id, "content": "Yes, pickup at 10 AM works great!"},
        callback=True,
    )
    assert reply_ack["ok"] is True
    assert reply_ack["message"]["status"] == "delivered"

    renter_recv = [e for e in sio_renter.get_received() if e["name"] == "receive_message"]
    assert len(renter_recv) == 1
    assert renter_recv[0]["args"][0]["content"] == "Yes, pickup at 10 AM works great!"

    # Owner disconnects -> last_seen recorded & offline status broadcast
    sio_owner.disconnect()
    with app_ctx.app_context():
        owner_user = db.session.get(User, owner_id)
        assert owner_user.last_seen is not None

    offline_events = [e for e in sio_renter.get_received() if e["name"] == "user_status_changed"]
    assert any(e["args"][0]["user_id"] == owner_id and e["args"][0]["online"] is False for e in offline_events)
    sio_renter.disconnect()

    # Logout & re-login -> full chat history remains visible
    renter_http.post("/auth/logout")
    _login(renter_http, "renter@example.com", "Password123!")
    history_page = renter_http.get(f"/chat/{conv_id}")
    assert history_page.status_code == 200
    assert b"Hello, is the camera available on Friday?" in history_page.data
    assert b"Yes, pickup at 10 AM works great!" in history_page.data


def test_chat_security_unauthorized_access_attachments_and_xss(app_ctx):
    renter_http = app_ctx.test_client()
    outsider_http = app_ctx.test_client()
    _login(renter_http, "renter@example.com", "Password123!")
    _login(outsider_http, "outsider@example.com", "Password123!")

    with app_ctx.app_context():
        item = Item.query.first()
        renter_http.get(f"/chat/start/{item.id}")
        conv = Conversation.query.first()
        conv_id = conv.id

    # Outsider cannot view or post to someone else's conversation
    assert outsider_http.get(f"/chat/{conv_id}").status_code == 403
    assert outsider_http.post(f"/chat/{conv_id}", data={"content": "Hi"}).status_code == 403

    # Outsider cannot join room or send socket message via Socket.IO
    sio_outsider = socketio.test_client(app_ctx, flask_test_client=outsider_http)
    sio_outsider.emit("join_conversation", {"conversation_id": conv_id})
    out_events = [e for e in sio_outsider.get_received() if e["name"] == "chat_error"]
    assert len(out_events) >= 1
    out_ack = sio_outsider.emit("send_chat_message", {"conversation_id": conv_id, "content": "Sneaky"}, callback=True)
    assert out_ack["ok"] is False
    sio_outsider.disconnect()

    # Empty message rejected via AJAX
    empty_resp = renter_http.post(
        f"/chat/{conv_id}",
        data={"content": "   "},
        headers={"X-Requested-With": "fetch"},
    )
    assert empty_resp.status_code == 400

    # Invalid file extension rejected
    bad_file_resp = renter_http.post(
        f"/chat/{conv_id}",
        data={"content": "Check file", "attachment": (io.BytesIO(b"MZ..."), "payload.exe")},
        content_type="multipart/form-data",
        headers={"X-Requested-With": "fetch"},
    )
    assert bad_file_resp.status_code == 400

    # Valid PNG attachment uploaded via AJAX and authorized download
    img_buf = io.BytesIO()
    Image.new("RGB", (20, 20), color=(37, 99, 235)).save(img_buf, format="PNG")
    img_buf.seek(0)

    good_resp = renter_http.post(
        f"/chat/{conv_id}",
        data={"content": "<script>alert('xss')</script>", "attachment": (img_buf, "item_check.png")},
        content_type="multipart/form-data",
        headers={"X-Requested-With": "fetch"},
    )
    assert good_resp.status_code == 200
    payload = good_resp.get_json()
    assert payload["success"] is True
    msg_id = payload["message"]["id"]

    # Escaped in HTML output (no raw script tag injection)
    chat_html = renter_http.get(f"/chat/{conv_id}").data.decode("utf-8")
    assert "<script>alert('xss')</script>" not in chat_html
    assert "&lt;script&gt;alert(&#39;xss&#39;)&lt;/script&gt;" in chat_html

    # Authorized attachment download works for participant, 403 for outsider
    assert renter_http.get(f"/chat/attachment/{msg_id}").status_code == 200
    assert outsider_http.get(f"/chat/attachment/{msg_id}").status_code == 403


def test_light_dark_theme_toggle_present_across_all_views(app_ctx):
    client = app_ctx.test_client()

    # Auth pages
    for url in ["/auth/login", "/auth/register", "/auth/forgot-password"]:
        resp = client.get(url)
        assert resp.status_code == 200
        html = resp.data.decode("utf-8")
        assert "data-theme-toggle" in html
        assert "rentease_theme" in html

    # Renter dashboard, browse items, and chat
    _login(client, "renter@example.com", "Password123!")
    for url in ["/users/renter/dashboard", "/items/", "/chat/"]:
        resp = client.get(url, follow_redirects=True)
        assert resp.status_code == 200
        html = resp.data.decode("utf-8")
        assert "data-theme-toggle" in html
        assert "rentease_theme" in html
    client.post("/auth/logout")

    # Owner dashboard
    _login(client, "owner@example.com", "Password123!")
    resp = client.get("/users/owner/dashboard")
    assert resp.status_code == 200
    assert "data-theme-toggle" in resp.data.decode("utf-8")
    client.post("/auth/logout")

    # Admin dashboard
    _login(client, "admin@example.com", "AdminPass123!")
    resp = client.get("/admin/dashboard")
    assert resp.status_code == 200
    assert "data-theme-toggle" in resp.data.decode("utf-8")


def test_demo_chat_seeding_idempotency_and_isolation(app_ctx):
    from seed import seed_demo_chat_in_context

    with app_ctx.app_context():
        seed_demo_chat_in_context()
        first_users = User.query.filter_by(is_demo=True).count()
        first_convs = Conversation.query.filter_by(is_demo=True).count()
        first_msgs = Message.query.filter_by(is_demo=True).count()

        # Re-seeding must be 100% idempotent with zero duplicates
        seed_demo_chat_in_context()
        assert User.query.filter_by(is_demo=True).count() == first_users == 10
        assert Conversation.query.filter_by(is_demo=True).count() == first_convs == 5
        assert Message.query.filter_by(is_demo=True).count() == first_msgs == 17

        demo_names = {u.username for u in User.query.filter_by(is_demo=True).all()}
        assert demo_names == {
            "Ravinder Rao", "Akshaya Sharma", "Srinivas Goud", "Harika Reddy",
            "Maheshwari Devi", "Kiran Kumar", "Kavya Nair", "Rahul Varma",
            "Ananya Patel", "Sneha Iyer",
        }
        demo_conv_id = Conversation.query.filter_by(is_demo=True).first().id

    # Seeded showcase accounts cannot interfere with login
    client = app_ctx.test_client()
    demo_login = client.post(
        "/auth/login",
        data={"email": "ravinder.rao@demo.rentease.in", "password": "RentalPass123!"},
        follow_redirects=True,
    )
    assert b"Demonstration chat accounts cannot be used for login" in demo_login.data

    # Renter sees populated realistic conversations WITHOUT any visible Demo/Sample labels
    _login(client, "renter@example.com", "Password123!")
    inbox_html = client.get("/chat/").data.decode("utf-8")
    for forbidden_label in ["Sample Demo", "Demo Chat", "Test Conversation", "DEMO"]:
        assert forbidden_label not in inbox_html
    assert "Akshaya Sharma" in inbox_html
    assert "Harika Reddy" in inbox_html
    assert "Kiran Kumar" in inbox_html
    assert "Rahul Varma" in inbox_html
    assert "Sneha Iyer" in inbox_html
    assert "chat-avatar-initials" in inbox_html
    assert "presence-dot is-online" in inbox_html

    # Opening a seeded conversation renders natural dialogue without Demo labels
    demo_view = client.get(f"/chat/demo/{demo_conv_id}")
    assert demo_view.status_code == 200
    demo_html = demo_view.data.decode("utf-8")
    for forbidden_label in ["Sample Demo", "Demo Preview", "DEMO"]:
        assert forbidden_label not in demo_html
    assert "Sony Alpha camera" in demo_html
    assert 'id="chat-form"' not in demo_html

    # Real chat endpoint and Socket.IO must reject writes/access to internal demo conversations
    assert client.get(f"/chat/{demo_conv_id}").status_code == 403
    assert client.post(f"/chat/{demo_conv_id}", data={"content": "Tamper"}).status_code == 403

    sio_real = socketio.test_client(app_ctx, flask_test_client=client)
    demo_ack = sio_real.emit("send_chat_message", {"conversation_id": demo_conv_id, "content": "Hello demo"}, callback=True)
    assert demo_ack["ok"] is False

    # Real conversation works normally alongside seeded threads & cannot be opened via /chat/demo/<id>
    with app_ctx.app_context():
        item_id = Item.query.first().id
    client.get(f"/chat/start/{item_id}")
    with app_ctx.app_context():
        real_conv_id = Conversation.query.filter_by(is_demo=False).first().id

    assert client.get(f"/chat/demo/{real_conv_id}").status_code == 404
    real_ack = sio_real.emit("send_chat_message", {"conversation_id": real_conv_id, "content": "Real chat alongside demo"}, callback=True)
    assert real_ack["ok"] is True
    assert real_ack["message"]["is_demo"] is False
    sio_real.disconnect()
    client.post("/auth/logout")

    # Owner view sees counterpart unique names (Ravinder, Srinivas, Maheshwari, Kavya, Ananya)
    _login(client, "owner@example.com", "Password123!")
    owner_inbox = client.get("/chat/", follow_redirects=True).data.decode("utf-8")
    assert "Ravinder Rao" in owner_inbox
    assert "Srinivas Goud" in owner_inbox
    assert "Maheshwari Devi" in owner_inbox
    client.post("/auth/logout")

    # Admin user counts must exclude internal demo chat users
    _login(client, "admin@example.com", "AdminPass123!")
    admin_users_html = client.get("/admin/users").data.decode("utf-8")
    assert "ravinder.rao@demo.rentease.in" not in admin_users_html
    assert "renter@example.com" in admin_users_html


def test_message_bubble_layout_and_alignment(app_ctx):
    renter_client = app_ctx.test_client()
    owner_client = app_ctx.test_client()
    _login(renter_client, "renter@example.com", "Password123!")
    _login(owner_client, "owner@example.com", "Password123!")

    with app_ctx.app_context():
        item_id = Item.query.first().id

    renter_client.get(f"/chat/start/{item_id}")
    with app_ctx.app_context():
        conv_id = Conversation.query.filter_by(is_demo=False).first().id

    long_para = " ".join(["Checking camera pickup availability near Cyber Towers on Saturday morning."] * 4)
    renter_client.post(f"/chat/{conv_id}", data={"content": "hello"}, headers={"X-Requested-With": "fetch"})
    renter_client.post(f"/chat/{conv_id}", data={"content": long_para}, headers={"X-Requested-With": "fetch"})
    owner_client.post(f"/chat/{conv_id}", data={"content": "Sure, available!"}, headers={"X-Requested-With": "fetch"})

    html = renter_client.get(f"/chat/{conv_id}").data.decode("utf-8")
    assert "chat-msg-row chat-msg-row-sent" in html
    assert "chat-msg-row chat-msg-row-received" in html
    assert '<div class="chat-bubble-text">hello</div>' in html
    assert f'<div class="chat-bubble-text">{long_para}</div>' in html
    assert 'class="chat-bubble-meta"' in html
    assert "bi-check2" in html

    # Verify CSS uses fit-content + max-width and keeps pre-wrap on .chat-bubble-text only
    css_resp = renter_client.get("/static/css/style.css").data.decode("utf-8")
    bubble_block = css_resp.split(".chat-bubble {", 1)[1].split("}", 1)[0]
    assert "width: fit-content;" in bubble_block
    assert "max-width: 70%;" in bubble_block
    assert "white-space: normal;" in bubble_block
    assert "white-space: pre-wrap;" not in bubble_block
    assert ".chat-bubble-text {\n    white-space: pre-wrap;" in css_resp or ".chat-bubble-text {\r\n    white-space: pre-wrap;" in css_resp
