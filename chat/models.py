from datetime import datetime
from extensions import db


class Conversation(db.Model):
    __tablename__ = "conversations"

    id = db.Column(db.Integer, primary_key=True)
    renter_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    owner_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    item_id = db.Column(db.Integer, db.ForeignKey("items.id"), nullable=True, index=True)

    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, index=True)

    renter = db.relationship("User", foreign_keys=[renter_id], backref="conversations_as_renter")
    owner = db.relationship("User", foreign_keys=[owner_id], backref="conversations_as_owner")
    item = db.relationship("Item", backref="conversations")
    messages = db.relationship("Message", backref="conversation", cascade="all, delete-orphan", lazy="dynamic", order_by="Message.created_at.asc()")

    def unread_count_for(self, user_id):
        return self.messages.filter(Message.sender_id != user_id, Message.is_read.is_(False)).count()

    def last_message(self):
        return self.messages.order_by(Message.created_at.desc()).first()


class Message(db.Model):
    __tablename__ = "messages"

    id = db.Column(db.Integer, primary_key=True)
    conversation_id = db.Column(db.Integer, db.ForeignKey("conversations.id"), nullable=False, index=True)
    sender_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    content = db.Column(db.Text, nullable=True)
    attachment_path = db.Column(db.String(255), nullable=True)
    attachment_name = db.Column(db.String(255), nullable=True)
    is_read = db.Column(db.Boolean, default=False, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)

    sender = db.relationship("User", backref="messages_sent")
