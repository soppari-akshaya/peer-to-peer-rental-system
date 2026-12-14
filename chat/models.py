from datetime import datetime, timedelta
import math
from flask import url_for
from extensions import db
from utils.helpers import format_datetime_ist, to_ist


class Conversation(db.Model):
    __tablename__ = "conversations"

    id = db.Column(db.Integer, primary_key=True)
    renter_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    owner_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    item_id = db.Column(db.Integer, db.ForeignKey("items.id"), nullable=True, index=True)
    booking_id = db.Column(db.Integer, db.ForeignKey("bookings.id"), nullable=True, index=True)
    is_demo = db.Column(db.Boolean, default=False, nullable=False, index=True)

    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, index=True)

    renter = db.relationship("User", foreign_keys=[renter_id], backref="conversations_as_renter")
    owner = db.relationship("User", foreign_keys=[owner_id], backref="conversations_as_owner")
    item = db.relationship("Item", backref="conversations")
    booking = db.relationship("Booking", backref="conversations")
    messages = db.relationship(
        "Message",
        backref="conversation",
        cascade="all, delete-orphan",
        lazy="dynamic",
        order_by="Message.created_at.asc(), Message.id.asc()",
    )

    def other_user(self, current_user_id):
        return self.owner if current_user_id == self.renter_id else self.renter

    def unread_count_for(self, user_id):
        return self.messages.filter(Message.sender_id != user_id, Message.is_read.is_(False)).count()

    def last_message(self):
        return self.messages.order_by(Message.created_at.desc(), Message.id.desc()).first()


class Message(db.Model):
    __tablename__ = "messages"

    id = db.Column(db.Integer, primary_key=True)
    conversation_id = db.Column(db.Integer, db.ForeignKey("conversations.id"), nullable=False, index=True)
    sender_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    content = db.Column(db.Text, nullable=True)
    attachment_path = db.Column(db.String(255), nullable=True)
    attachment_name = db.Column(db.String(255), nullable=True)

    # Location sharing fields ('text', 'attachment', 'current_location', 'live_location')
    message_type = db.Column(db.String(30), default="text", nullable=False)
    latitude = db.Column(db.Float, nullable=True)
    longitude = db.Column(db.Float, nullable=True)
    live_expires_at = db.Column(db.DateTime, nullable=True)
    live_active = db.Column(db.Boolean, default=False, nullable=False)
    live_ended_at = db.Column(db.DateTime, nullable=True)

    # Receipt lifecycle: 'sent', 'delivered', 'read'
    status = db.Column(db.String(20), default="sent", nullable=False)
    is_read = db.Column(db.Boolean, default=False, nullable=False)
    is_demo = db.Column(db.Boolean, default=False, nullable=False)
    delivered_at = db.Column(db.DateTime, nullable=True)
    read_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)

    sender = db.relationship("User", backref="messages_sent")

    @property
    def effective_status(self):
        if self.is_read or self.status == "read":
            return "read"
        if self.status == "delivered" or self.delivered_at is not None:
            return "delivered"
        return "sent"

    @property
    def is_image_attachment(self):
        if not self.attachment_path:
            return False
        ext = self.attachment_path.rsplit(".", 1)[-1].lower()
        return ext in {"png", "jpg", "jpeg", "webp"}

    @property
    def time_label_ist(self):
        if not self.created_at:
            return ""
        return to_ist(self.created_at).strftime("%I:%M %p")

    @property
    def date_group_key(self):
        if not self.created_at:
            return ""
        return to_ist(self.created_at).strftime("%Y-%m-%d")

    @property
    def date_group_label(self):
        if not self.created_at:
            return ""
        msg_date = to_ist(self.created_at).date()
        today_ist = to_ist(datetime.utcnow()).date()
        if msg_date == today_ist:
            return "Today"
        if msg_date == (today_ist - timedelta(days=1)):
            return "Yesterday"
        return msg_date.strftime("%d %b %Y")

    @property
    def is_live_currently_active(self):
        if self.message_type != "live_location" or not self.live_active or not self.live_expires_at:
            return False
        return self.live_expires_at > datetime.utcnow()

    def expire_if_needed(self):
        """Clear temporary live coordinates automatically once duration expires."""
        if self.message_type == "live_location" and self.live_active and self.live_expires_at:
            if self.live_expires_at <= datetime.utcnow():
                self.live_active = False
                self.live_ended_at = self.live_ended_at or self.live_expires_at
                self.latitude = None
                self.longitude = None
                return True
        return False

    def to_dict(self):
        attach_url = url_for("chat.download_attachment", msg_id=self.id) if self.attachment_path else None
        is_live_now = self.is_live_currently_active
        lat_val = self.latitude if (self.message_type == "current_location" or is_live_now) else None
        lng_val = self.longitude if (self.message_type == "current_location" or is_live_now) else None
        expires_iso = (self.live_expires_at.isoformat() + "Z") if (self.live_expires_at and self.message_type == "live_location") else None
        remaining_sec = 0
        if is_live_now and self.live_expires_at:
            remaining_sec = max(0, int((self.live_expires_at - datetime.utcnow()).total_seconds()))

        return {
            "id": self.id,
            "conversation_id": self.conversation_id,
            "sender_id": self.sender_id,
            "sender_name": self.sender.username if self.sender else "User",
            "content": self.content or "",
            "message_type": self.message_type or "text",
            "latitude": lat_val,
            "longitude": lng_val,
            "live_active": bool(is_live_now),
            "live_expires_at": expires_iso,
            "remaining_seconds": remaining_sec,
            "attachment_path": self.attachment_path,
            "attachment_url": attach_url,
            "attachment_name": self.attachment_name,
            "is_image_attachment": self.is_image_attachment,
            "status": self.effective_status,
            "is_read": bool(self.is_read),
            "is_demo": bool(self.is_demo),
            "created_at": format_datetime_ist(self.created_at),
            "time_label": self.time_label_ist,
            "date_key": self.date_group_key,
            "date_label": self.date_group_label,
        }
