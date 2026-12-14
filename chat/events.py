from datetime import datetime, timedelta
import math
import threading
from flask import request, current_app
from flask_login import current_user
from flask_socketio import join_room, leave_room, emit
from sqlalchemy import or_

from extensions import socketio, db
from chat.models import Conversation, Message
from notifications.models import create_notification
from utils.helpers import format_datetime_ist, to_ist


_presence_lock = threading.Lock()
_user_sids = {}  # user_id -> set(sid)


def _is_active_sid(user_id, sid):
    with _presence_lock:
        sids = _user_sids.get(user_id)
        if not sids:
            return False
        return True if not sid else sid in sids


def is_user_online(user_id):
    with _presence_lock:
        return bool(_user_sids.get(user_id))


def _validate_coordinates(lat, lng):
    """Validate latitude and longitude as finite WGS84 coordinates."""
    try:
        lat_f = float(lat)
        lng_f = float(lng)
    except (TypeError, ValueError):
        return None, None
    if not (math.isfinite(lat_f) and math.isfinite(lng_f)):
        return None, None
    if not (-90.0 <= lat_f <= 90.0 and -180.0 <= lng_f <= 180.0):
        return None, None
    return round(lat_f, 7), round(lng_f, 7)


def _stop_active_live_locations_for_user(user_id, conv_id=None):
    """Stop active live location shares for user_id, delete temporary coords, and notify rooms."""
    q = Message.query.filter(
        Message.sender_id == user_id,
        Message.message_type == "live_location",
        Message.live_active.is_(True),
    )
    if conv_id is not None:
        q = q.filter(Message.conversation_id == conv_id)

    active_msgs = q.all()
    if not active_msgs:
        return []

    now = datetime.utcnow()
    stopped = []
    for m in active_msgs:
        m.live_active = False
        m.live_ended_at = now
        m.latitude = None
        m.longitude = None
        stopped.append((m.conversation_id, m.id))

    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
        return []

    for cid, mid in stopped:
        socketio.emit(
            "live_location_stopped",
            {"conversation_id": cid, "message_id": mid, "sender_id": user_id},
            room=f"conv_{cid}",
        )
    return stopped


def disconnect_user_sockets(user_id):
    """Forcefully close all active Socket.IO connections and rooms for a logged-out user."""
    if not user_id:
        return

    _stop_active_live_locations_for_user(user_id)

    with _presence_lock:
        sids = list(_user_sids.pop(user_id, set()))

    try:
        from users.models import User
        u = db.session.get(User, user_id)
        if u:
            u.last_seen = datetime.utcnow()
            db.session.commit()
            status_text = format_last_seen(u)
        else:
            status_text = "Offline"
    except Exception:
        db.session.rollback()
        status_text = "Offline"

    for peer_id in _get_peer_ids(user_id):
        socketio.emit(
            "user_status_changed",
            {"user_id": user_id, "online": False, "status_text": status_text},
            room=f"user_{peer_id}",
        )
        socketio.emit("user_stop_typing", {"user_id": user_id}, room=f"user_{peer_id}")

    for sid in sids:
        try:
            socketio.emit("force_logout", {"redirect_url": "/auth/login"}, room=sid)
        except Exception:
            pass
        try:
            socketio.server.leave_room(sid, f"user_{user_id}", namespace="/")
            for conv in Conversation.query.filter(
                Conversation.is_demo.is_(False),
                or_(Conversation.renter_id == user_id, Conversation.owner_id == user_id),
            ).all():
                socketio.server.leave_room(sid, f"conv_{conv.id}", namespace="/")
            socketio.server.disconnect(sid, namespace="/")
        except Exception:
            pass


def format_last_seen(user):
    if not user:
        return "Offline"
    if is_user_online(user.id):
        return "Online"
    if not user.last_seen:
        return "Offline"
    ist_dt = to_ist(user.last_seen)
    return f"Last seen {ist_dt.strftime('%d/%m/%Y, %I:%M %p IST')}"


def _get_peer_ids(user_id):
    convs = Conversation.query.filter(
        Conversation.is_demo.is_(False),
        or_(Conversation.renter_id == user_id, Conversation.owner_id == user_id),
    ).all()
    peers = set()
    for c in convs:
        peers.add(c.owner_id if c.renter_id == user_id else c.renter_id)
    return list(peers)


def _mark_conversation_messages_read(conv, reader_id):
    """Mark all unread messages from the peer in conv as read and emit read receipts."""
    unread = conv.messages.filter(
        Message.sender_id != reader_id,
        or_(Message.is_read.is_(False), Message.status != "read"),
    ).all()
    if not unread:
        return []

    now = datetime.utcnow()
    ids = []
    peer_id = conv.owner_id if reader_id == conv.renter_id else conv.renter_id
    for m in unread:
        m.is_read = True
        m.status = "read"
        if not m.delivered_at:
            m.delivered_at = now
        m.read_at = now
        ids.append(m.id)
    db.session.commit()

    payload = {
        "conversation_id": conv.id,
        "message_ids": ids,
        "status": "read",
        "reader_id": reader_id,
    }
    socketio.emit("messages_read", payload, room=f"conv_{conv.id}")
    socketio.emit("messages_read", payload, room=f"user_{peer_id}")
    return ids


def _mark_undelivered_for_user(user_id):
    """Upgrade 'sent' messages addressed to user_id to 'delivered' on Socket.IO connect."""
    convs = Conversation.query.filter(
        Conversation.is_demo.is_(False),
        or_(Conversation.renter_id == user_id, Conversation.owner_id == user_id),
    ).all()
    if not convs:
        return

    now = datetime.utcnow()
    updated_by_conv = {}
    for c in convs:
        pending = c.messages.filter(
            Message.sender_id != user_id,
            Message.status == "sent",
            Message.is_read.is_(False),
        ).all()
        if pending:
            ids = []
            for m in pending:
                m.status = "delivered"
                m.delivered_at = now
                ids.append(m.id)
            peer_id = c.owner_id if user_id == c.renter_id else c.renter_id
            updated_by_conv[c.id] = (peer_id, ids)

    if updated_by_conv:
        db.session.commit()
        for conv_id, (peer_id, ids) in updated_by_conv.items():
            payload = {
                "conversation_id": conv_id,
                "message_ids": ids,
                "status": "delivered",
            }
            socketio.emit("message_status_updated", payload, room=f"conv_{conv_id}")
            socketio.emit("message_status_updated", payload, room=f"user_{peer_id}")


def broadcast_new_message(conv, msg):
    """Emit real-time receive_message and sidebar conversation_updated events."""
    payload = msg.to_dict()
    recipient_id = conv.owner_id if msg.sender_id == conv.renter_id else conv.renter_id

    socketio.emit("receive_message", payload, room=f"conv_{conv.id}")

    if msg.message_type == "current_location":
        preview = "Current Location"
    elif msg.message_type == "live_location":
        preview = "Live Location" if msg.is_live_currently_active else "Live Location Ended"
    else:
        preview = msg.content or (f"Attachment: {msg.attachment_name}" if msg.attachment_name else "Message")
    summary_base = {
        "conversation_id": conv.id,
        "preview": preview,
        "last_message": preview,
        "time_label": payload["time_label"],
        "sender_id": msg.sender_id,
        "sender_name": payload["sender_name"],
        "item_title": conv.item.title if conv.item else None,
        "last_status": payload["status"],
    }
    socketio.emit(
        "conversation_updated",
        {**summary_base, "unread_count": conv.unread_count_for(recipient_id)},
        room=f"user_{recipient_id}",
    )
    socketio.emit(
        "conversation_updated",
        {**summary_base, "unread_count": conv.unread_count_for(msg.sender_id)},
        room=f"user_{msg.sender_id}",
    )
    return payload


@socketio.on("connect")
def handle_connect():
    if not current_user.is_authenticated:
        return False

    uid = current_user.id
    sid = getattr(request, "sid", None)
    with _presence_lock:
        _user_sids.setdefault(uid, set())
        if sid:
            _user_sids[uid].add(sid)

    join_room(f"user_{uid}")

    try:
        current_user.last_seen = datetime.utcnow()
        db.session.commit()
    except Exception:
        db.session.rollback()

    _mark_undelivered_for_user(uid)

    for peer_id in _get_peer_ids(uid):
        emit(
            "user_status_changed",
            {"user_id": uid, "online": True, "status_text": "Online"},
            room=f"user_{peer_id}",
        )


@socketio.on("disconnect")
def handle_disconnect():
    if not current_user.is_authenticated:
        return

    uid = current_user.id
    sid = getattr(request, "sid", None)
    became_offline = False
    with _presence_lock:
        sids = _user_sids.get(uid)
        if sids is not None:
            if sid:
                sids.discard(sid)
            if not sids:
                _user_sids.pop(uid, None)
                became_offline = True

    if became_offline:
        _stop_active_live_locations_for_user(uid)
        try:
            current_user.last_seen = datetime.utcnow()
            db.session.commit()
        except Exception:
            db.session.rollback()

        status_text = format_last_seen(current_user)
        for peer_id in _get_peer_ids(uid):
            emit(
                "user_status_changed",
                {"user_id": uid, "online": False, "status_text": status_text},
                room=f"user_{peer_id}",
            )
            emit("user_stop_typing", {"user_id": uid}, room=f"user_{peer_id}")


@socketio.on("join_conversation")
def handle_join(data):
    sid = getattr(request, "sid", None)
    if not current_user.is_authenticated or not _is_active_sid(current_user.id, sid):
        return {"ok": False, "error": "Unauthorized"}

    conv_id = (data or {}).get("conversation_id")
    conv = db.session.get(Conversation, conv_id) if conv_id else None
    if not conv or conv.is_demo or current_user.id not in (conv.renter_id, conv.owner_id):
        emit("chat_error", {"error": "Unauthorized conversation"})
        return {"ok": False, "error": "Unauthorized conversation"}

    join_room(f"conv_{conv.id}")
    _mark_conversation_messages_read(conv, current_user.id)
    return {"ok": True}


@socketio.on("leave_conversation")
def handle_leave(data):
    if not current_user.is_authenticated:
        return
    conv_id = (data or {}).get("conversation_id")
    if conv_id:
        leave_room(f"conv_{conv_id}")
        emit(
            "user_stop_typing",
            {"conversation_id": conv_id, "user_id": current_user.id},
            room=f"conv_{conv_id}",
            include_self=False,
        )


@socketio.on("mark_messages_read")
def handle_mark_read(data):
    sid = getattr(request, "sid", None)
    if not current_user.is_authenticated or not _is_active_sid(current_user.id, sid):
        return
    conv_id = (data or {}).get("conversation_id")
    conv = db.session.get(Conversation, conv_id) if conv_id else None
    if conv and not conv.is_demo and current_user.id in (conv.renter_id, conv.owner_id):
        read_ids = _mark_conversation_messages_read(conv, current_user.id)
        if read_ids:
            emit(
                "conversation_updated",
                {"conversation_id": conv.id, "unread_count": 0},
                room=f"user_{current_user.id}",
            )


@socketio.on("typing")
def handle_typing(data):
    sid = getattr(request, "sid", None)
    if not current_user.is_authenticated or not _is_active_sid(current_user.id, sid):
        return
    conv_id = (data or {}).get("conversation_id")
    conv = db.session.get(Conversation, conv_id) if conv_id else None
    if conv and not conv.is_demo and current_user.id in (conv.renter_id, conv.owner_id):
        emit(
            "user_typing",
            {
                "conversation_id": conv.id,
                "user_id": current_user.id,
                "username": current_user.username,
            },
            room=f"conv_{conv.id}",
            include_self=False,
        )


@socketio.on("stop_typing")
def handle_stop_typing(data):
    sid = getattr(request, "sid", None)
    if not current_user.is_authenticated or not _is_active_sid(current_user.id, sid):
        return
    conv_id = (data or {}).get("conversation_id")
    conv = db.session.get(Conversation, conv_id) if conv_id else None
    if conv and not conv.is_demo and current_user.id in (conv.renter_id, conv.owner_id):
        emit(
            "user_stop_typing",
            {"conversation_id": conv.id, "user_id": current_user.id},
            room=f"conv_{conv.id}",
            include_self=False,
        )


@socketio.on("send_chat_message")
def handle_send_message(data):
    sid = getattr(request, "sid", None)
    if not current_user.is_authenticated or not _is_active_sid(current_user.id, sid):
        return {"ok": False, "error": "Authentication required."}

    conv_id = (data or {}).get("conversation_id")
    content = ((data or {}).get("content") or "").strip()
    if not conv_id or not content:
        return {"ok": False, "error": "Message cannot be empty."}
    if len(content) > 2000:
        return {"ok": False, "error": "Message exceeds 2000 character limit."}

    conv = db.session.get(Conversation, conv_id)
    if not conv or conv.is_demo or current_user.id not in (conv.renter_id, conv.owner_id):
        return {"ok": False, "error": "Unauthorized conversation."}

    recipient_id = conv.owner_id if current_user.id == conv.renter_id else conv.renter_id
    now = datetime.utcnow()
    delivered = is_user_online(recipient_id)

    try:
        msg = Message(
            conversation_id=conv.id,
            sender_id=current_user.id,
            content=content,
            status="delivered" if delivered else "sent",
            delivered_at=now if delivered else None,
        )
        conv.updated_at = now
        db.session.add(msg)
        db.session.flush()

        create_notification(
            user_id=recipient_id,
            title=f"New message from {current_user.username}",
            message=(content[:80] + "...") if len(content) > 80 else content,
            category="chat",
            link=f"/chat/{conv.id}",
        )
        db.session.commit()
    except Exception as exc:
        db.session.rollback()
        current_app.logger.error(f"Error saving chat message: {exc}")
        return {"ok": False, "error": "Database error while sending message."}

    # Stop typing indicator cleanly when message sends
    emit(
        "user_stop_typing",
        {"conversation_id": conv.id, "user_id": current_user.id},
        room=f"conv_{conv.id}",
        include_self=False,
    )
    payload = broadcast_new_message(conv, msg)
    return {"ok": True, "message": payload}


@socketio.on("share_current_location")
def handle_share_current_location(data):
    sid = getattr(request, "sid", None)
    if not current_user.is_authenticated or not _is_active_sid(current_user.id, sid):
        return {"ok": False, "error": "Authentication required."}

    data = data or {}
    conv_id = data.get("conversation_id")
    lat, lng = _validate_coordinates(data.get("latitude"), data.get("longitude"))
    if not conv_id or lat is None or lng is None:
        return {"ok": False, "error": "Invalid location coordinates."}

    conv = db.session.get(Conversation, conv_id)
    if not conv or conv.is_demo or current_user.id not in (conv.renter_id, conv.owner_id):
        return {"ok": False, "error": "Unauthorized conversation."}

    recipient_id = conv.owner_id if current_user.id == conv.renter_id else conv.renter_id
    now = datetime.utcnow()
    delivered = is_user_online(recipient_id)

    try:
        msg = Message(
            conversation_id=conv.id,
            sender_id=current_user.id,
            content="Shared Current Location",
            message_type="current_location",
            latitude=lat,
            longitude=lng,
            status="delivered" if delivered else "sent",
            delivered_at=now if delivered else None,
        )
        conv.updated_at = now
        db.session.add(msg)
        db.session.flush()

        create_notification(
            user_id=recipient_id,
            title=f"Location shared by {current_user.username}",
            message="Shared Current Location in chat",
            category="chat",
            link=f"/chat/{conv.id}",
        )
        db.session.commit()
    except Exception as exc:
        db.session.rollback()
        current_app.logger.error(f"Error saving current location message: {exc}")
        return {"ok": False, "error": "Database error saving location."}

    payload = broadcast_new_message(conv, msg)
    return {"ok": True, "message": payload}


@socketio.on("start_live_location")
def handle_start_live_location(data):
    sid = getattr(request, "sid", None)
    if not current_user.is_authenticated or not _is_active_sid(current_user.id, sid):
        return {"ok": False, "error": "Authentication required."}

    data = data or {}
    conv_id = data.get("conversation_id")
    lat, lng = _validate_coordinates(data.get("latitude"), data.get("longitude"))
    try:
        duration_minutes = int(data.get("duration_minutes", 15))
    except (TypeError, ValueError):
        duration_minutes = 0

    if not conv_id or lat is None or lng is None or duration_minutes not in (15, 60, 480):
        return {"ok": False, "error": "Invalid live location parameters."}

    conv = db.session.get(Conversation, conv_id)
    if not conv or conv.is_demo or current_user.id not in (conv.renter_id, conv.owner_id):
        return {"ok": False, "error": "Unauthorized conversation."}

    _stop_active_live_locations_for_user(current_user.id, conv.id)

    recipient_id = conv.owner_id if current_user.id == conv.renter_id else conv.renter_id
    now = datetime.utcnow()
    delivered = is_user_online(recipient_id)

    try:
        msg = Message(
            conversation_id=conv.id,
            sender_id=current_user.id,
            content="Sharing Live Location",
            message_type="live_location",
            latitude=lat,
            longitude=lng,
            live_active=True,
            live_expires_at=now + timedelta(minutes=duration_minutes),
            status="delivered" if delivered else "sent",
            delivered_at=now if delivered else None,
        )
        conv.updated_at = now
        db.session.add(msg)
        db.session.flush()

        create_notification(
            user_id=recipient_id,
            title=f"Live location from {current_user.username}",
            message=f"Sharing live location for {duration_minutes} minutes",
            category="chat",
            link=f"/chat/{conv.id}",
        )
        db.session.commit()
    except Exception as exc:
        db.session.rollback()
        current_app.logger.error(f"Error starting live location: {exc}")
        return {"ok": False, "error": "Database error starting live location."}

    payload = broadcast_new_message(conv, msg)
    return {"ok": True, "message": payload}


@socketio.on("update_live_location")
def handle_update_live_location(data):
    sid = getattr(request, "sid", None)
    if not current_user.is_authenticated or not _is_active_sid(current_user.id, sid):
        return {"ok": False, "error": "Authentication required."}

    data = data or {}
    conv_id = data.get("conversation_id")
    msg_id = data.get("message_id")
    lat, lng = _validate_coordinates(data.get("latitude"), data.get("longitude"))
    if not conv_id or not msg_id or lat is None or lng is None:
        return {"ok": False, "error": "Invalid live location update."}

    conv = db.session.get(Conversation, conv_id)
    if not conv or conv.is_demo or current_user.id not in (conv.renter_id, conv.owner_id):
        return {"ok": False, "error": "Unauthorized conversation."}

    msg = db.session.get(Message, msg_id)
    if (
        not msg
        or msg.conversation_id != conv.id
        or msg.sender_id != current_user.id
        or msg.message_type != "live_location"
    ):
        return {"ok": False, "error": "Unauthorized live location session."}

    if msg.expire_if_needed() or not msg.live_active:
        db.session.commit()
        emit(
            "live_location_stopped",
            {"conversation_id": conv.id, "message_id": msg.id, "sender_id": current_user.id},
            room=f"conv_{conv.id}",
        )
        return {"ok": False, "expired": True, "error": "Live location sharing has ended."}

    now = datetime.utcnow()
    msg.latitude = lat
    msg.longitude = lng
    conv.updated_at = now
    db.session.commit()

    remaining_seconds = max(0, int((msg.live_expires_at - now).total_seconds())) if msg.live_expires_at else 0
    update_payload = {
        "conversation_id": conv.id,
        "message_id": msg.id,
        "sender_id": current_user.id,
        "latitude": lat,
        "longitude": lng,
        "live_expires_at": (msg.live_expires_at.isoformat() + "Z") if msg.live_expires_at else None,
        "remaining_seconds": remaining_seconds,
    }
    emit("live_location_updated", update_payload, room=f"conv_{conv.id}")
    return {"ok": True, **update_payload}


@socketio.on("stop_live_location")
def handle_stop_live_location(data):
    sid = getattr(request, "sid", None)
    if not current_user.is_authenticated or not _is_active_sid(current_user.id, sid):
        return {"ok": False, "error": "Authentication required."}

    data = data or {}
    conv_id = data.get("conversation_id")
    msg_id = data.get("message_id")
    conv = db.session.get(Conversation, conv_id) if conv_id else None
    if not conv or conv.is_demo or current_user.id not in (conv.renter_id, conv.owner_id):
        return {"ok": False, "error": "Unauthorized conversation."}

    msg = db.session.get(Message, msg_id) if msg_id else None
    if (
        not msg
        or msg.conversation_id != conv.id
        or msg.sender_id != current_user.id
        or msg.message_type != "live_location"
    ):
        return {"ok": False, "error": "Unauthorized live location session."}

    msg.live_active = False
    msg.live_ended_at = datetime.utcnow()
    msg.latitude = None
    msg.longitude = None
    db.session.commit()

    emit(
        "live_location_stopped",
        {"conversation_id": conv.id, "message_id": msg.id, "sender_id": current_user.id},
        room=f"conv_{conv.id}",
    )
    return {"ok": True, "message_id": msg.id}
