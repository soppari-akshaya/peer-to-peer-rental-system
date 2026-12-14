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
from items.models import Item
from bookings.models import Booking
from notifications.models import create_notification
from utils.helpers import save_chat_attachment
from extensions import db


DEMO_ONLINE_EMAILS = {
    "ravinder.rao@demo.rentease.in",
    "akshaya.sharma@demo.rentease.in",
    "srinivas.goud@demo.rentease.in",
    "harika.reddy@demo.rentease.in",
}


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
            "is_demo": False,
        })
    return rows


def _demo_peer_for_viewer(conv):
    """Pick the highlighted counterparty in a demo thread based on viewer's role."""
    if current_user.is_authenticated and current_user.role == "owner":
        return conv.renter, conv.owner
    return conv.owner, conv.renter


def _build_demo_rows():
    convs = Conversation.query.filter(
        Conversation.is_demo.is_(True),
    ).order_by(Conversation.updated_at.desc(), Conversation.id.desc()).all()

    rows = []
    for c in convs:
        peer, counterpart = _demo_peer_for_viewer(c)
        last_msg = c.last_message()
        is_online = bool(peer and peer.email in DEMO_ONLINE_EMAILS)
        unread_demo = c.messages.filter(Message.is_read.is_(False)).count()
        rows.append({
            "conv": c,
            "other": peer,
            "counterpart": counterpart,
            "unread": unread_demo,
            "last_msg": last_msg,
            "online": is_online,
            "is_demo": True,
        })
    return rows


@chat_bp.route("/")
@login_required
def inbox():
    conv_rows = _build_conversation_rows(current_user.id)
    demo_rows = _build_demo_rows()
    mobile_list = request.args.get("list") == "1"

    if conv_rows and not mobile_list:
        return redirect(url_for("chat.conversation", conv_id=conv_rows[0]["conv"].id))

    return render_template(
        "chat/inbox.html",
        conv_rows=conv_rows,
        demo_rows=demo_rows,
        active_conv=None,
        peer=None,
        counterpart=None,
        peer_online=False,
        peer_status_text="",
        messages=[],
        mobile_view="list",
        is_demo_preview=False,
    )


@chat_bp.route("/demo/<int:conv_id>")
@login_required
def demo_conversation(conv_id):
    active_conv = db.session.get(Conversation, conv_id)
    if not active_conv or not active_conv.is_demo:
        abort(404)

    conv_rows = _build_conversation_rows(current_user.id)
    demo_rows = _build_demo_rows()
    peer, counterpart = _demo_peer_for_viewer(active_conv)
    peer_online = bool(peer and peer.email in DEMO_ONLINE_EMAILS)
    peer_status = "Online" if peer_online else format_last_seen(peer)
    messages = active_conv.messages.all()

    return render_template(
        "chat/inbox.html",
        conv_rows=conv_rows,
        demo_rows=demo_rows,
        active_conv=active_conv,
        peer=peer,
        counterpart=counterpart,
        peer_online=peer_online,
        peer_status_text=peer_status,
        messages=messages,
        mobile_view="chat",
        is_demo_preview=True,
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

    # Opening the conversation marks all unread peer messages as read and emits live receipts
    _mark_conversation_messages_read(active_conv, current_user.id)

    conv_rows = _build_conversation_rows(current_user.id)
    demo_rows = _build_demo_rows()
    messages = active_conv.messages.all()
    peer = active_conv.other_user(current_user.id)

    return render_template(
        "chat/inbox.html",
        conv_rows=conv_rows,
        demo_rows=demo_rows,
        active_conv=active_conv,
        peer=peer,
        counterpart=current_user,
        peer_online=is_user_online(peer.id) if peer else False,
        peer_status_text=format_last_seen(peer),
        messages=messages,
        mobile_view="chat",
        is_demo_preview=False,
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
