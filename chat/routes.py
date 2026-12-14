import os
from datetime import datetime
from flask import render_template, redirect, url_for, flash, request, abort, jsonify, send_from_directory, current_app
from flask_login import login_required, current_user
from sqlalchemy import or_

from chat import chat_bp
from chat.models import Conversation, Message
from chat.events import (
    is_user_online,
    format_last_seen,
    _mark_conversation_messages_read,
    broadcast_new_message,
)
from extensions import socketio
from items.models import Item
from bookings.models import Booking
from notifications.models import create_notification
from utils.helpers import save_chat_attachment
from extensions import db


def _build_conversation_rows(user_id):
    convs = Conversation.query.filter(
        Conversation.is_demo.is_(False),
        or_(Conversation.renter_id == user_id, Conversation.owner_id == user_id),
    ).order_by(Conversation.updated_at.desc(), Conversation.id.desc()).all()

    rows = []
    for c in convs:
        other = c.other_user(user_id)
        last_msg = c.last_message()
        rows.append({
            "conv": c,
            "other": other,
            "unread": c.unread_count_for(user_id),
            "last_msg": last_msg,
            "online": is_user_online(other.id) if other else False,
        })
    return rows


@chat_bp.route("/")
@login_required
def inbox():
    conv_rows = _build_conversation_rows(current_user.id)
    mobile_list = request.args.get("list") == "1"

    if conv_rows and not mobile_list:
        return redirect(url_for("chat.conversation", conv_id=conv_rows[0]["conv"].id))

    return render_template(
        "chat/inbox.html",
        conv_rows=conv_rows,
        active_conv=None,
        peer=None,
        peer_online=False,
        peer_status_text="",
        messages=[],
        mobile_view="list",
    )


@chat_bp.route("/start/<int:item_id>")
@login_required
def start_conversation(item_id):
    item = db.session.get(Item, item_id)
    if not item:
        abort(404)

    booking_id = request.args.get("booking_id", type=int)
    booking = db.session.get(Booking, booking_id) if booking_id else None
    if booking and (booking.item_id != item.id or current_user.id not in (booking.renter_id, booking.owner_id)):
        booking = None

    if current_user.id == item.owner_id:
        # Owner starting chat from a booking finds or creates thread with that booking's renter
        if booking:
            conv = Conversation.query.filter_by(
                renter_id=booking.renter_id,
                owner_id=item.owner_id,
                item_id=item.id,
                is_demo=False,
            ).first()
            if not conv:
                conv = Conversation(
                    renter_id=booking.renter_id,
                    owner_id=item.owner_id,
                    item_id=item.id,
                    booking_id=booking.id,
                    is_demo=False,
                )
                db.session.add(conv)
                db.session.commit()
            elif booking and not conv.booking_id:
                conv.booking_id = booking.id
                db.session.commit()
            return redirect(url_for("chat.conversation", conv_id=conv.id))

        conv = Conversation.query.filter_by(
            owner_id=current_user.id,
            item_id=item.id,
            is_demo=False,
        ).order_by(Conversation.updated_at.desc()).first()
        if conv:
            return redirect(url_for("chat.conversation", conv_id=conv.id))
        flash("No renter messages for this listing yet.", "info")
        return redirect(url_for("chat.inbox"))

    conv = Conversation.query.filter_by(
        renter_id=current_user.id,
        owner_id=item.owner_id,
        item_id=item.id,
        is_demo=False,
    ).first()

    if not conv:
        conv = Conversation(
            renter_id=current_user.id,
            owner_id=item.owner_id,
            item_id=item.id,
            booking_id=booking.id if booking else None,
            is_demo=False,
        )
        db.session.add(conv)
        db.session.commit()
    elif booking and not conv.booking_id:
        conv.booking_id = booking.id
        db.session.commit()

    return redirect(url_for("chat.conversation", conv_id=conv.id))


@chat_bp.route("/<int:conv_id>", methods=["GET", "POST"])
@login_required
def conversation(conv_id):
    active_conv = db.session.get(Conversation, conv_id)
    if not active_conv:
        abort(404)

    if active_conv.is_demo or current_user.id not in (active_conv.renter_id, active_conv.owner_id):
        wants_json = request.is_json or request.headers.get("X-Requested-With") == "fetch"
        if wants_json:
            return jsonify({"success": False, "error": "Unauthorized conversation access."}), 403
        abort(403, description="You do not have permission to access this conversation.")

    if request.method == "POST":
        wants_json = request.is_json or request.headers.get("X-Requested-With") == "fetch"
        content = request.form.get("content", "").strip()
        attachment = request.files.get("attachment")
        attach_path, attach_name = None, None

        if len(content) > 2000:
            err_msg = "Message exceeds 2000 character limit."
            if wants_json:
                return jsonify({"success": False, "error": err_msg}), 400
            flash(err_msg, "warning")
            return redirect(url_for("chat.conversation", conv_id=conv_id))

        if attachment and attachment.filename:
            attach_path, attach_name = save_chat_attachment(attachment)
            if not attach_path:
                err_msg = "Invalid attachment or file exceeds 5 MB. Allowed: PNG, JPG, WebP, PDF, TXT."
                if wants_json:
                    return jsonify({"success": False, "error": err_msg}), 400
                flash(err_msg, "warning")
                return redirect(url_for("chat.conversation", conv_id=conv_id))

        if not content and not attach_path:
            if wants_json:
                return jsonify({"success": False, "error": "Message cannot be empty."}), 400
            return redirect(url_for("chat.conversation", conv_id=conv_id))

        recipient_id = active_conv.owner_id if current_user.id == active_conv.renter_id else active_conv.renter_id
        now = datetime.utcnow()
        delivered = is_user_online(recipient_id)

        try:
            msg = Message(
                conversation_id=active_conv.id,
                sender_id=current_user.id,
                content=content or None,
                attachment_path=attach_path,
                attachment_name=attach_name,
                status="delivered" if delivered else "sent",
                delivered_at=now if delivered else None,
            )
            active_conv.updated_at = now
            db.session.add(msg)
            db.session.flush()

            create_notification(
                user_id=recipient_id,
                title=f"New message from {current_user.username}",
                message=(content[:80] + "...") if len(content) > 80 else (content or f"Sent attachment: {attach_name}"),
                category="chat",
                link=url_for("chat.conversation", conv_id=active_conv.id),
            )
            db.session.commit()
        except Exception as exc:
            db.session.rollback()
            current_app.logger.error(f"Database error saving message: {exc}")
            if wants_json:
                return jsonify({"success": False, "error": "Database error saving message."}), 500
            flash("Could not send message right now. Please try again.", "danger")
            return redirect(url_for("chat.conversation", conv_id=conv_id))

        payload = broadcast_new_message(active_conv, msg)
        if wants_json:
            return jsonify({"success": True, "message": payload})
        return redirect(url_for("chat.conversation", conv_id=conv_id))

    # Opening the conversation marks all unread peer messages as read and expires stale live shares
    _mark_conversation_messages_read(active_conv, current_user.id)

    messages = active_conv.messages.all()
    if any(m.expire_if_needed() for m in messages):
        db.session.commit()

    conv_rows = _build_conversation_rows(current_user.id)
    peer = active_conv.other_user(current_user.id)

    return render_template(
        "chat/inbox.html",
        conv_rows=conv_rows,
        active_conv=active_conv,
        peer=peer,
        peer_online=is_user_online(peer.id) if peer else False,
        peer_status_text=format_last_seen(peer),
        messages=messages,
        mobile_view="chat",
    )


@chat_bp.route("/attachment/<int:msg_id>")
@login_required
def download_attachment(msg_id):
    msg = db.session.get(Message, msg_id)
    if not msg or not msg.attachment_path:
        abort(404)

    conv = msg.conversation
    if not conv or conv.is_demo or current_user.id not in (conv.renter_id, conv.owner_id):
        abort(403)

    chat_dir = current_app.config.get(
        "CHAT_FOLDER",
        os.path.join(current_app.root_path, "static", "uploads", "chat"),
    )
    return send_from_directory(chat_dir, msg.attachment_path, download_name=msg.attachment_name or msg.attachment_path)


@chat_bp.route("/<int:conv_id>/location/stop/<int:msg_id>", methods=["POST"])
@login_required
def stop_live_location_http(conv_id, msg_id):
    active_conv = db.session.get(Conversation, conv_id)
    if not active_conv or active_conv.is_demo or current_user.id not in (active_conv.renter_id, active_conv.owner_id):
        return jsonify({"success": False, "error": "Unauthorized conversation."}), 403

    msg = db.session.get(Message, msg_id)
    if not msg or msg.conversation_id != active_conv.id or msg.sender_id != current_user.id or msg.message_type != "live_location":
        return jsonify({"success": False, "error": "Unauthorized live location session."}), 403

    msg.live_active = False
    msg.live_ended_at = datetime.utcnow()
    msg.latitude = None
    msg.longitude = None
    db.session.commit()

    socketio.emit(
        "live_location_stopped",
        {"conversation_id": active_conv.id, "message_id": msg.id, "sender_id": current_user.id},
        room=f"conv_{active_conv.id}",
    )
    return jsonify({"success": True, "message_id": msg.id})
