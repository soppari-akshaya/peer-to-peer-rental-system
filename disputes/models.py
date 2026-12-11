from datetime import datetime
from extensions import db


class Dispute(db.Model):
    __tablename__ = "disputes"

    id = db.Column(db.Integer, primary_key=True)
    booking_id = db.Column(db.Integer, db.ForeignKey("bookings.id"), nullable=False, index=True)
    reporter_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    against_user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)

    category = db.Column(db.String(80), nullable=False)  # Damaged item, Missing item, Late return, Payment issue, etc.
    description = db.Column(db.Text, nullable=False)
    evidence_image = db.Column(db.String(255), nullable=True)

    owner_response = db.Column(db.Text, nullable=True)
    admin_notes = db.Column(db.Text, nullable=True)

    # Status: Open, Under Review, Resolved, Rejected
    status = db.Column(db.String(30), default="Open", nullable=False, index=True)

    created_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    booking = db.relationship("Booking", backref=db.backref("disputes", lazy="dynamic"))
    reporter = db.relationship("User", foreign_keys=[reporter_id], backref="disputes_reported")
    against_user = db.relationship("User", foreign_keys=[against_user_id], backref="disputes_received")

    @property
    def status_badge_class(self):
        mapping = {
            "Open": "bg-danger-subtle text-danger border-danger-subtle",
            "Under Review": "bg-warning-subtle text-warning-emphasis border-warning-subtle",
            "Resolved": "bg-success-subtle text-success border-success-subtle",
            "Rejected": "bg-secondary-subtle text-secondary border-secondary-subtle"
        }
        return mapping.get(self.status, "bg-light text-dark")
