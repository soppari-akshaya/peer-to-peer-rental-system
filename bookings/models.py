from datetime import datetime
from extensions import db

STATUS_PAYMENT_PENDING = "Payment Pending"
PAYMENT_PENDING_STATUSES = (
    STATUS_PAYMENT_PENDING,
    "Pending Approval",
    "Approved – Payment Pending",
    "Pending",
    "Approved",
)


class Booking(db.Model):
    __tablename__ = "bookings"

    id = db.Column(db.Integer, primary_key=True)
    item_id = db.Column(db.Integer, db.ForeignKey("items.id"), nullable=False, index=True)
    renter_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    owner_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)

    start_date = db.Column(db.Date, nullable=False, index=True)
    end_date = db.Column(db.Date, nullable=False, index=True)
    total_days = db.Column(db.Integer, nullable=False)

    daily_rate = db.Column(db.Float, nullable=False)
    rental_amount = db.Column(db.Float, nullable=False)
    security_deposit = db.Column(db.Float, default=0.0, nullable=False)
    total_amount = db.Column(db.Float, nullable=False)

    # Statuses: Payment Pending, Confirmed, Cancelled, Active, Completed, Disputed
    status = db.Column(db.String(50), default=STATUS_PAYMENT_PENDING, nullable=False, index=True)

    # Handover & Return tracking
    pickup_confirmed_owner = db.Column(db.Boolean, default=False)
    pickup_confirmed_renter = db.Column(db.Boolean, default=False)
    pickup_at = db.Column(db.DateTime, nullable=True)

    return_confirmed_owner = db.Column(db.Boolean, default=False)
    return_confirmed_renter = db.Column(db.Boolean, default=False)
    returned_at = db.Column(db.DateTime, nullable=True)
    return_condition = db.Column(db.String(50), nullable=True)

    notes = db.Column(db.Text, nullable=True)
    rejection_reason = db.Column(db.String(255), nullable=True)

    created_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relationships
    item = db.relationship("Item", backref=db.backref("bookings", lazy="dynamic"))
    renter = db.relationship("User", foreign_keys=[renter_id], backref=db.backref("renter_bookings", lazy="dynamic"))
    owner = db.relationship("User", foreign_keys=[owner_id], backref=db.backref("owner_bookings", lazy="dynamic"))

    @property
    def is_awaiting_payment(self):
        return self.status in PAYMENT_PENDING_STATUSES

    @property
    def display_status(self):
        if self.status in PAYMENT_PENDING_STATUSES:
            return STATUS_PAYMENT_PENDING
        return self.status

    @property
    def status_badge_class(self):
        mapping = {
            STATUS_PAYMENT_PENDING: "bg-warning-subtle text-warning-emphasis border-warning-subtle",
            "Pending Approval": "bg-warning-subtle text-warning-emphasis border-warning-subtle",
            "Pending": "bg-warning-subtle text-warning-emphasis border-warning-subtle",
            "Approved – Payment Pending": "bg-warning-subtle text-warning-emphasis border-warning-subtle",
            "Approved": "bg-warning-subtle text-warning-emphasis border-warning-subtle",
            "Confirmed": "bg-primary-subtle text-primary border-primary-subtle",
            "Active": "bg-success-subtle text-success border-success-subtle",
            "Completed": "bg-success text-white",
            "Rejected": "bg-danger-subtle text-danger border-danger-subtle",
            "Cancelled": "bg-secondary-subtle text-secondary border-secondary-subtle",
            "Disputed": "bg-danger text-white"
        }
        return mapping.get(self.status, "bg-light text-dark")

    @staticmethod
    def has_date_conflict(item_id, start_date, end_date, exclude_booking_id=None):
        """
        Check if start_date..end_date overlaps with any active/confirmed/payment-pending booking
        or owner AvailabilityBlock for this item.
        """
        from items.models import AvailabilityBlock

        q = Booking.query.filter(
            Booking.item_id == item_id,
            Booking.status.in_([*PAYMENT_PENDING_STATUSES, "Confirmed", "Active"]),
            Booking.start_date <= end_date,
            Booking.end_date >= start_date
        )
        if exclude_booking_id:
            q = q.filter(Booking.id != exclude_booking_id)

        if q.first() is not None:
            return True, "Selected dates overlap with an existing booking for this item."

        block = AvailabilityBlock.query.filter(
            AvailabilityBlock.item_id == item_id,
            AvailabilityBlock.start_date <= end_date,
            AvailabilityBlock.end_date >= start_date
        ).first()
        if block is not None:
            return True, f"Selected dates are blocked by owner ({block.reason or 'Unavailable'})."

        return False, None

    def __repr__(self):
        return f"<Booking id={self.id} item={self.item_id} status={self.status}>"
