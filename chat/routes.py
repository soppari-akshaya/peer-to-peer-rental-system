from datetime import datetime
from flask import render_template, redirect, url_for, flash, request, abort
from flask_login import login_required, current_user
from sqlalchemy import or_

from chat import chat_bp
from chat.models import Conversation, Message
from items.models import Item
from notifications.models import create_notification
from utils.helpers import save_chat_attachment
from extensions import db, socketio


@chat_bp.route("/")
@login_required
def inbox():
    conversations = Conversation.query.filter(
        or_(Conversation.renter_id == current_user.id, Conversation.owner_id == current_user.id)
    ).order_by(Conversation.updated_at.desc()).all()

    active_conv = conversations[0] if conversations else None
    if active_conv:
        return redirect(url_for("chat.conversation", conv_id=active_conv.id))
    return render_template("chat/inbox.html", conversations=[], active_conv=None, messages=[])


@chat_bp.route("/start/<int:item_id>")
@login_required
def start_conversation(item_id):
    item = db.session.get(Item, item_id)
    if not item:
        abort(404)

    if current_user.id == item.owner_id:
        # Owner opening chat from booking or item: find latest conversation for item if any
        conv = Conversation.query.filter_by(owner_id=current_user.id, item_id=item.id).order_by(Conversation.updated_at.desc()).first()
        if conv:
            return redirect(url_for("chat.conversation", conv_id=conv.id))
        flash("You are the owner of this listing.", "info")
        return redirect(url_for("chat.inbox"))

    conv = Conversation.query.filter_by(
        renter_id=current_user.id,
        owner_id=item.owner_id,
        item_id=item.id
    ).first()

    if not conv:
        conv = Conversation(
            renter_id=current_user.id,
            owner_id=item.owner_id,
            item_id=item.id
        )
        db.session.add(conv)
        db.session.commit()

    return redirect(url_for("chat.conversation", conv_id=conv.id))


@chat_bp.route("/<int:conv_id>", methods=["GET", "POST"])
@login_required
def conversation(conv_id):
    active_conv = db.session.get(Conversation, conv_id)
    if not active_conv:
        abort(404)

    if current_user.id not in [active_conv.renter_id, active_conv.owner_id]:
        flash("You do not have permission to access this conversation.", "danger")
        return redirect(url_for("chat.inbox"))

    if request.method == "POST":
        content = request.form.get("content", "").strip()
        attachment = request.files.get("attachment")
        attach_path, attach_name = None, None

        if attachment and attachment.filename:
            attach_path, attach_name = save_chat_attachment(attachment)
            if not attach_path:
                flash("Unsupported attachment type. Allowed: PNG, JPG, WebP, PDF, TXT.", "warning")
                return redirect(url_for("chat.conversation", conv_id=conv_id))

        if content or attach_path:
            msg = Message(
                conversation_id=active_conv.id,
                sender_id=current_user.id,
                content=content,
                attachment_path=attach_path,
                attachment_name=attach_name
            )
            active_conv.updated_at = datetime.utcnow()
            db.session.add(msg)

            recipient_id = active_conv.owner_id if current_user.id == active_conv.renter_id else active_conv.renter_id
            create_notification(
                user_id=recipient_id,
                title=f"New message from {current_user.username}",
                message=(content[:80] + "...") if len(content) > 80 else (content or f"Sent attachment: {attach_name}"),
                category="chat",
                link=url_for("chat.conversation", conv_id=active_conv.id)
            )
            db.session.commit()

            socketio.emit(
                "receive_message",
                {
                    "conversation_id": active_conv.id,
                    "sender_id": current_user.id,
                    "sender_name": current_user.username,
                    "content": msg.content or "",
                    "attachment_path": msg.attachment_path,
                    "attachment_name": msg.attachment_name,
                    "created_at": msg.created_at.strftime("%b %d, %I:%M %p")
                },
                room=f"conv_{active_conv.id}"
            )

        return redirect(url_for("chat.conversation", conv_id=conv_id))

    # Mark unread messages from the other party as read
    unread = active_conv.messages.filter(
        Message.sender_id != current_user.id,
        Message.is_read.is_(False)
    ).all()
    if unread:
        for m in unread:
            m.is_read = True
        db.session.commit()

    conversations = Conversation.query.filter(
        or_(Conversation.renter_id == current_user.id, Conversation.owner_id == current_user.id)
    ).order_by(Conversation.updated_at.desc()).all()

    messages = active_conv.messages.all()

    return render_template(
        "chat/inbox.html",
        conversations=conversations,
        active_conv=active_conv,
        messages=messages
    )
