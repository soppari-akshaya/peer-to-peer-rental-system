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


def test_empty_chat_state_no_auto_demo_conversations_and_real_chat_creation(app_ctx):
    from seed import seed_database_in_context

    # Running full database seed must NOT create any sample chat users or conversations
    with app_ctx.app_context():
        seed_database_in_context()
        assert User.query.filter_by(is_demo=True).count() == 0
        assert Conversation.query.count() == 0
        assert Message.query.count() == 0
        item_id = Item.query.first().id

    # Newly logged-in renter sees clean empty chat list with helpful guidance
    renter_client = app_ctx.test_client()
    owner_client = app_ctx.test_client()
    _login(renter_client, "renter@example.com", "Password123!")
    _login(owner_client, "owner@example.com", "Password123!")

    inbox_html = renter_client.get("/chat/").data.decode("utf-8")
    assert "No conversations yet" in inbox_html
    assert "Start a conversation by contacting an item owner." in inbox_html
    assert "/chat/demo/" not in inbox_html

    # Renter initiates real contact with item owner -> genuine conversation created on demand
    renter_client.get(f"/chat/start/{item_id}", follow_redirects=False)
    with app_ctx.app_context():
        assert Conversation.query.count() == 1
        conv = Conversation.query.first()
        assert conv.is_demo is False
        conv_id = conv.id

    # Both users exchange real-time bidirectional Socket.IO messages cleanly
    sio_renter = socketio.test_client(app_ctx, flask_test_client=renter_client)
    sio_owner = socketio.test_client(app_ctx, flask_test_client=owner_client)
    sio_renter.emit("join_conversation", {"conversation_id": conv_id})
    sio_owner.emit("join_conversation", {"conversation_id": conv_id})
    sio_renter.get_received()
    sio_owner.get_received()

    ack_r = sio_renter.emit("send_chat_message", {"conversation_id": conv_id, "content": "Hi, is the camera free tomorrow?"}, callback=True)
    assert ack_r["ok"] is True
    sio_renter.get_received()  # clear own room broadcast
    owner_msgs = [e for e in sio_owner.get_received() if e["name"] == "receive_message"]
    assert len(owner_msgs) == 1
    assert owner_msgs[0]["args"][0]["content"] == "Hi, is the camera free tomorrow?"

    ack_o = sio_owner.emit("send_chat_message", {"conversation_id": conv_id, "content": "Yes, pickup at Madhapur works!"}, callback=True)
    assert ack_o["ok"] is True
    renter_msgs = [e for e in sio_renter.get_received() if e["name"] == "receive_message"]
    assert len(renter_msgs) == 1
    assert renter_msgs[0]["args"][0]["content"] == "Yes, pickup at Madhapur works!"

    sio_renter.disconnect()
    sio_owner.disconnect()

    # Outsider still sees empty chat list (no leakage)
    outsider_client = app_ctx.test_client()
    _login(outsider_client, "outsider@example.com", "Password123!")
    outsider_html = outsider_client.get("/chat/").data.decode("utf-8")
    assert "No conversations yet" in outsider_html
    assert "Hi, is the camera free tomorrow?" not in outsider_html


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

    # Verify WhatsApp-style pill composer HTML, placeholder, controls, and JS handlers
    assert 'placeholder="Type a message..."' in html
    assert "chat-attach-btn" in html
    assert "chat-send-btn" in html
    assert 'e.key === "Enter" && !e.shiftKey' in html
    assert "if (!text && !hasFile) return;" in html

    # Verify composer pill CSS (compact height, rounded borders, circular controls, dark theme, mobile)
    assert "border-radius: 22px;" in css_resp
    assert "min-height: 42px;" in css_resp
    assert "max-height: 120px;" in css_resp
    assert '[data-theme="dark"] .chat-textarea' in css_resp
    assert "min-height: 38px;" in css_resp


def test_logout_and_realtime_chat_security(app_ctx):
    from chat.events import is_user_online

    # 1. Role logout & direct URL protection for Renter, Owner, and Admin
    for email, pwd, protected_urls in [
        ("renter@example.com", "Password123!", ["/users/renter/dashboard", "/chat/", "/bookings/renter", "/payments/renter", "/users/profile"]),
        ("owner@example.com", "Password123!", ["/users/owner/dashboard", "/chat/", "/bookings/owner", "/users/profile"]),
        ("admin@example.com", "AdminPass123!", ["/admin/dashboard", "/admin/users", "/users/profile"]),
    ]:
        c = app_ctx.test_client()
        _login(c, email, pwd)
        status_in = c.get("/auth/session-status").get_json()
        assert status_in["authenticated"] is True

        # Check anti-cache headers & history/focus session revalidation on protected page
        page = c.get(protected_urls[0])
        assert page.status_code == 200
        cc = page.headers.get("Cache-Control", "")
        assert "no-store" in cc
        assert "no-cache" in cc
        assert "private" in cc
        assert page.headers.get("Vary") == "Cookie"
        page_html = page.data.decode("utf-8")
        assert "/auth/session-status" in page_html
        assert "pageshow" in page_html
        assert "visibilitychange" in page_html

        out = c.post("/auth/logout", follow_redirects=False)
        assert out.status_code == 302
        assert "/auth/login" in out.headers["Location"]
        assert c.get("/auth/session-status").get_json()["authenticated"] is False

        for url in protected_urls:
            blocked = c.get(url, follow_redirects=False)
            assert blocked.status_code == 302
            assert "/auth/login" in blocked.headers["Location"]

    # 2. Real-time Socket.IO disconnect + chat security + DB history persistence + re-login
    renter_http = app_ctx.test_client()
    owner_http = app_ctx.test_client()
    _login(renter_http, "renter@example.com", "Password123!")
    _login(owner_http, "owner@example.com", "Password123!")

    with app_ctx.app_context():
        item_id = Item.query.first().id
    renter_http.get(f"/chat/start/{item_id}")
    with app_ctx.app_context():
        conv = Conversation.query.filter_by(is_demo=False).first()
        conv_id = conv.id
        renter_id = conv.renter_id

    sio_renter = socketio.test_client(app_ctx, flask_test_client=renter_http)
    sio_owner = socketio.test_client(app_ctx, flask_test_client=owner_http)
    sio_renter.emit("join_conversation", {"conversation_id": conv_id})
    sio_owner.emit("join_conversation", {"conversation_id": conv_id})
    assert is_user_online(renter_id) is True

    ack_before = sio_renter.emit("send_chat_message", {"conversation_id": conv_id, "content": "Msg before logout"}, callback=True)
    assert ack_before["ok"] is True
    sio_renter.get_received()
    sio_owner.get_received()

    # Renter logs out -> Socket.IO must force disconnect, remove presence, and reject stale events
    logout_resp = renter_http.post("/auth/logout", follow_redirects=False)
    assert logout_resp.status_code == 302
    assert "/auth/login" in logout_resp.headers["Location"]
    assert is_user_online(renter_id) is False
    assert sio_renter.is_connected() is False

    owner_events = [e["name"] for e in sio_owner.get_received()]
    assert "user_status_changed" in owner_events

    # Owner sends a private message while Renter is logged out -> disconnected socket cannot receive it
    sio_owner.emit("send_chat_message", {"conversation_id": conv_id, "content": "Private msg while logged out"}, callback=True)
    assert sio_renter.is_connected() is False

    # Revisit chat URL while logged out -> redirects to Login
    assert "/auth/login" in renter_http.get(f"/chat/{conv_id}", follow_redirects=False).headers["Location"]

    # Logging back in works, preserves DB message history, and restores real-time chat
    _login(renter_http, "renter@example.com", "Password123!")
    reloaded = renter_http.get(f"/chat/{conv_id}")
    assert reloaded.status_code == 200
    assert b"Msg before logout" in reloaded.data

    sio_renter2 = socketio.test_client(app_ctx, flask_test_client=renter_http)
    sio_renter2.emit("join_conversation", {"conversation_id": conv_id})
    ack_after = sio_renter2.emit("send_chat_message", {"conversation_id": conv_id, "content": "Back online again"}, callback=True)
    assert ack_after["ok"] is True
    sio_renter2.disconnect()
    sio_owner.disconnect()


def test_logout_csrf_protection_and_session_cleanup(tmp_path):
    class CsrfTestConfig(ChatThemeTestConfig):
        WTF_CSRF_ENABLED = True
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{tmp_path / 'csrf_logout.db'}"

    csrf_app = create_app(CsrfTestConfig)
    with csrf_app.app_context():
        db.create_all()
        u = User(username="Sai Kiran", email="sai@example.com", phone_number="+91 90000 00001", role="renter", is_active=True)
        u.set_password("Password123!")
        db.session.add(u)
        db.session.commit()

    c = csrf_app.test_client()
    login_html = c.get("/auth/login").data.decode("utf-8")
    token = login_html.split("csrf-token")[1].split('content="')[1].split('"')[0]
    c.post("/auth/login", data={"email": "sai@example.com", "password": "Password123!", "csrf_token": token}, follow_redirects=False)
    assert c.get("/auth/session-status").get_json()["authenticated"] is True

    # Invalid CSRF token on POST /auth/logout must return 400
    assert c.post("/auth/logout", data={"csrf_token": "expired-token"}, follow_redirects=False).status_code == 400

    # Valid CSRF token from chat page logs out cleanly and redirects to login
    chat_html = c.get("/chat/", follow_redirects=True).data.decode("utf-8")
    chat_token = chat_html.split("csrf-token")[1].split('content="')[1].split('"')[0]
    res = c.post("/auth/logout", data={"csrf_token": chat_token}, follow_redirects=False)
    assert res.status_code == 302
    assert "/auth/login" in res.headers["Location"]
    assert c.get("/auth/session-status").get_json()["authenticated"] is False


def test_message_date_grouping_and_booking_chat_entry_points(app_ctx):
    from datetime import datetime, timedelta

    renter_client = app_ctx.test_client()
    owner_client = app_ctx.test_client()
    _login(renter_client, "renter@example.com", "Password123!")
    _login(owner_client, "owner@example.com", "Password123!")

    with app_ctx.app_context():
        item = Item.query.first()
        booking = Booking.query.first()
        item_id = item.id
        booking_id = booking.id

    # Both Renter and Owner bookings pages expose quick chat links
    assert f"/chat/start/{item_id}?booking_id={booking_id}" in renter_client.get("/bookings/renter").data.decode("utf-8")
    assert f"/chat/start/{item_id}?booking_id={booking_id}" in owner_client.get("/bookings/owner").data.decode("utf-8")

    # Seed messages across Today, Yesterday, and an earlier date to verify WhatsApp-style date dividers
    renter_client.get(f"/chat/start/{item_id}?booking_id={booking_id}")
    with app_ctx.app_context():
        conv = Conversation.query.filter_by(is_demo=False).first()
        conv_id = conv.id
        now = datetime.utcnow()
        m_old = Message(conversation_id=conv.id, sender_id=conv.renter_id, content="Earlier inquiry", created_at=now - timedelta(days=5))
        m_yest = Message(conversation_id=conv.id, sender_id=conv.owner_id, content="Yesterday reply", created_at=now - timedelta(days=1))
        m_today = Message(conversation_id=conv.id, sender_id=conv.renter_id, content="Today pickup?", created_at=now)
        db.session.add_all([m_old, m_yest, m_today])
        db.session.commit()
        old_label = m_old.date_group_label
        payload_today = m_today.to_dict()
        assert payload_today["date_label"] == "Today"

    chat_html = renter_client.get(f"/chat/{conv_id}").data.decode("utf-8")
    assert "chat-date-divider" in chat_html
    assert f"<span>{old_label}</span>" in chat_html
    assert "<span>Yesterday</span>" in chat_html
    assert "<span>Today</span>" in chat_html
    assert "isNearBottom" in chat_html


def test_current_and_live_location_sharing_and_privacy(app_ctx):
    from datetime import datetime, timedelta

    renter_http = app_ctx.test_client()
    owner_http = app_ctx.test_client()
    outsider_http = app_ctx.test_client()
    _login(renter_http, "renter@example.com", "Password123!")
    _login(owner_http, "owner@example.com", "Password123!")
    _login(outsider_http, "outsider@example.com", "Password123!")

    with app_ctx.app_context():
        item_id = Item.query.first().id
    renter_http.get(f"/chat/start/{item_id}")
    with app_ctx.app_context():
        conv = Conversation.query.filter_by(is_demo=False).first()
        conv_id = conv.id

    # Verify popup menu, Leaflet/OpenStreetMap, explicit confirmation modal, duration choices & theme styles
    chat_html = renter_http.get(f"/chat/{conv_id}").data.decode("utf-8")
    assert "Share Current Location" in chat_html
    assert "Share Live Location" in chat_html
    assert "15 minutes" in chat_html
    assert "1 hour" in chat_html
    assert "8 hours" in chat_html
    assert "leaflet.css" in chat_html
    assert "leaflet.js" in chat_html
    assert "tile.openstreetmap.org" in chat_html
    assert "Location permission denied." in chat_html
    css_resp = renter_http.get("/static/css/style.css").data.decode("utf-8")
    assert '[data-theme="dark"] .chat-attach-menu' in css_resp
    assert ".chat-location-card" in css_resp

    sio_renter = socketio.test_client(app_ctx, flask_test_client=renter_http)
    sio_owner = socketio.test_client(app_ctx, flask_test_client=owner_http)
    sio_outsider = socketio.test_client(app_ctx, flask_test_client=outsider_http)
    sio_renter.emit("join_conversation", {"conversation_id": conv_id})
    sio_owner.emit("join_conversation", {"conversation_id": conv_id})
    sio_renter.get_received()
    sio_owner.get_received()

    # Invalid coordinates / unauthorized user rejected
    assert sio_renter.emit("share_current_location", {"conversation_id": conv_id, "latitude": 120.0, "longitude": 78.3}, callback=True)["ok"] is False
    assert sio_outsider.emit("share_current_location", {"conversation_id": conv_id, "latitude": 17.44, "longitude": 78.39}, callback=True)["ok"] is False

    # 1. Renter shares Current Location -> Owner receives instant map card
    ack_r_curr = sio_renter.emit("share_current_location", {"conversation_id": conv_id, "latitude": 17.4483, "longitude": 78.3915}, callback=True)
    assert ack_r_curr["ok"] is True
    assert ack_r_curr["message"]["message_type"] == "current_location"
    owner_curr = [e for e in sio_owner.get_received() if e["name"] == "receive_message"]
    assert len(owner_curr) == 1
    assert owner_curr[0]["args"][0]["latitude"] == 17.4483
    assert owner_curr[0]["args"][0]["longitude"] == 78.3915

    # 2. Owner shares Current Location with Renter
    sio_renter.get_received()
    ack_o_curr = sio_owner.emit("share_current_location", {"conversation_id": conv_id, "latitude": 17.4401, "longitude": 78.3489}, callback=True)
    assert ack_o_curr["ok"] is True
    renter_curr = [e for e in sio_renter.get_received() if e["name"] == "receive_message"]
    assert len(renter_curr) == 1
    assert renter_curr[0]["args"][0]["latitude"] == 17.4401

    # 3. Both participants render Current Location label + Google Maps link + Leaflet markers
    for participant_client in (renter_http, owner_http):
        p_html = participant_client.get(f"/chat/{conv_id}").data.decode("utf-8")
        assert "Current Location" in p_html
        assert "https://www.google.com/maps?q=17.4483,78.3915" in p_html
        assert "https://www.google.com/maps?q=17.4401,78.3489" in p_html
    assert outsider_http.get(f"/chat/{conv_id}").status_code == 403

    # 4. Live Location sharing (15/60/480 min validation + real-time moving marker + no history bloat)
    assert sio_renter.emit("start_live_location", {"conversation_id": conv_id, "latitude": 17.45, "longitude": 78.38, "duration_minutes": 999}, callback=True)["ok"] is False
    ack_live = sio_renter.emit("start_live_location", {"conversation_id": conv_id, "latitude": 17.45, "longitude": 78.38, "duration_minutes": 15}, callback=True)
    assert ack_live["ok"] is True
    live_msg_id = ack_live["message"]["id"]
    assert ack_live["message"]["live_active"] is True
    sio_owner.get_received()

    # Update live coordinates in real time -> Owner receives live_location_updated; DB overwrites single row
    upd_ack = sio_renter.emit("update_live_location", {"conversation_id": conv_id, "message_id": live_msg_id, "latitude": 17.4555, "longitude": 78.3888}, callback=True)
    assert upd_ack["ok"] is True
    upd_events = [e for e in sio_owner.get_received() if e["name"] == "live_location_updated"]
    assert len(upd_events) == 1
    assert upd_events[0]["args"][0]["latitude"] == 17.4555
    assert upd_events[0]["args"][0]["longitude"] == 78.3888
    with app_ctx.app_context():
        assert Message.query.filter_by(conversation_id=conv_id, message_type="live_location").count() == 1
        live_db = db.session.get(Message, live_msg_id)
        assert live_db.latitude == 17.4555

    # Outsider & recipient cannot stop or update someone else's live share
    assert sio_owner.emit("stop_live_location", {"conversation_id": conv_id, "message_id": live_msg_id}, callback=True)["ok"] is False
    assert sio_outsider.emit("update_live_location", {"conversation_id": conv_id, "message_id": live_msg_id, "latitude": 17.0, "longitude": 78.0}, callback=True)["ok"] is False

    # 5. Stop Sharing clears temporary coordinates & rejects further updates
    stop_ack = sio_renter.emit("stop_live_location", {"conversation_id": conv_id, "message_id": live_msg_id}, callback=True)
    assert stop_ack["ok"] is True
    stop_events = [e for e in sio_owner.get_received() if e["name"] == "live_location_stopped"]
    assert len(stop_events) == 1
    assert sio_renter.emit("update_live_location", {"conversation_id": conv_id, "message_id": live_msg_id, "latitude": 17.46, "longitude": 78.39}, callback=True)["ok"] is False
    with app_ctx.app_context():
        stopped_msg = db.session.get(Message, live_msg_id)
        assert stopped_msg.live_active is False
        assert stopped_msg.latitude is None and stopped_msg.longitude is None
    assert "Live Location Ended" in owner_http.get(f"/chat/{conv_id}").data.decode("utf-8")

    # 6. Duration expiry automatically stops live sharing and deletes coordinates
    ack_live2 = sio_renter.emit("start_live_location", {"conversation_id": conv_id, "latitude": 17.47, "longitude": 78.40, "duration_minutes": 60}, callback=True)
    live2_id = ack_live2["message"]["id"]
    with app_ctx.app_context():
        m2 = db.session.get(Message, live2_id)
        m2.live_expires_at = datetime.utcnow() - timedelta(seconds=5)
        db.session.commit()
    exp_ack = sio_renter.emit("update_live_location", {"conversation_id": conv_id, "message_id": live2_id, "latitude": 17.471, "longitude": 78.401}, callback=True)
    assert exp_ack["ok"] is False and exp_ack.get("expired") is True
    with app_ctx.app_context():
        m2_after = db.session.get(Message, live2_id)
        assert m2_after.live_active is False
        assert m2_after.latitude is None and m2_after.longitude is None

    # 7. Logout stops active live sharing and revokes access to shared locations
    ack_live3 = sio_renter.emit("start_live_location", {"conversation_id": conv_id, "latitude": 17.48, "longitude": 78.41, "duration_minutes": 480}, callback=True)
    live3_id = ack_live3["message"]["id"]
    sio_owner.get_received()
    renter_http.post("/auth/logout", follow_redirects=False)
    assert sio_renter.is_connected() is False
    logout_stop_events = [e for e in sio_owner.get_received() if e["name"] == "live_location_stopped"]
    assert any(e["args"][0]["message_id"] == live3_id for e in logout_stop_events)
    with app_ctx.app_context():
        m3_after = db.session.get(Message, live3_id)
        assert m3_after.live_active is False
        assert m3_after.latitude is None and m3_after.longitude is None
    assert "/auth/login" in renter_http.get(f"/chat/{conv_id}", follow_redirects=False).headers["Location"]

    sio_owner.disconnect()
    sio_outsider.disconnect()
