from flask_login import current_user
from flask_socketio import join_room, emit
from extensions import socketio, db
from chat.models import Conversation, Message
from notifications.models import create_notification
from datetime import datetime


@socketio.on("join_conversation")
def handle_join(data):
    if not current_user.is_authenticated:
        return
    conv_id = data.get("conversation_id")
    conv = db.session.get(Conversation, conv_id) if conv_id else None
    if conv and current_user.id in [conv.renter_id, conv.owner_id]:
        join_room(f"conv_{conv_id}")


@socketio.on("typing")
def handle_typing(data):
    if not current_user.is_authenticated:
        return
    conv_id = data.get("conversation_id")
    conv = db.session.get(Conversation, conv_id) if conv_id else None
    if conv and current_user.id in [conv.renter_id, conv.owner_id]:
        emit(
            "user_typing",
            {"user_id": current_user.id, "username": current_user.username},
            room=f"conv_{conv_id}",
            include_self=False
        )


@socketio.on("send_chat_message")
def handle_send_message(data):
    if not current_user.is_authenticated:
        return
    conv_id = data.get("conversation_id")
    content = (data.get("content") or "").strip()
    if not conv_id or not content:
        return

    conv = db.session.get(Conversation, conv_id)
    if not conv or current_user.id not in [conv.renter_id, conv.owner_id]:
        return

    msg = Message(
        conversation_id=conv.id,
        sender_id=current_user.id,
        content=content
    )
    conv.updated_at = datetime.utcnow()
    db.session.add(msg)

    recipient_id = conv.owner_id if current_user.id == conv.renter_id else conv.renter_id
    create_notification(
        user_id=recipient_id,
        title=f"New message from {current_user.username}",
        message=(content[:80] + "...") if len(content) > 80 else content,
        category="chat",
        link=f"/chat/{conv.id}"
    )
    db.session.commit()

    emit(
        "receive_message",
        {
            "conversation_id": conv.id,
            "sender_id": current_user.id,
            "sender_name": current_user.username,
            "content": msg.content,
            "attachment_path": None,
            "attachment_name": None,
            "created_at": msg.created_at.strftime("%b %d, %I:%M %p")
        },
        room=f"conv_{conv.id}"
    )
