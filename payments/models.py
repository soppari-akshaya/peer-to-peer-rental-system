import uuid
from datetime import datetime
from extensions import db


class Payment(db.Model):
    __tablename__ = "payments"

    id = db.Column(db.Integer, primary_key=True)
    booking_id = db.Column(db.Integer, db.ForeignKey("bookings.id"), nullable=False, unique=True, index=True)
    payer_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    payee_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)

    rental_amount = db.Column(db.Float, nullable=False)
    security_deposit = db.Column(db.Float, default=0.0, nullable=False)
    platform_fee = db.Column(db.Float, default=0.0, nullable=False)
    total_amount = db.Column(db.Float, nullable=False)
    currency = db.Column(db.String(10), default="INR", nullable=False)

    payment_method = db.Column(db.String(60), default="Razorpay")
    transaction_id = db.Column(db.String(100), unique=True, nullable=False, default=lambda: f"TXN-{uuid.uuid4().hex[:10].upper()}")
    gateway_order_id = db.Column(db.String(100), unique=True, nullable=True, index=True)
    gateway_payment_id = db.Column(db.String(100), unique=True, nullable=True, index=True)
    gateway_signature = db.Column(db.String(255), nullable=True)

    # Status: Not Initiated, Pending, Successful, Failed, Cancelled, Refund Pending, Refunded
    status = db.Column(db.String(30), default="Not Initiated", nullable=False, index=True)
    failure_reason = db.Column(db.Text, nullable=True)

    # Security deposit tracking: Pending, Collected, Refund Pending, Refunded, Withheld
    deposit_status = db.Column(db.String(30), default="Pending", nullable=False)
    refund_id = db.Column(db.String(100), unique=True, nullable=True, index=True)
    refund_status = db.Column(db.String(30), default="None", nullable=False)  # None, Processed, Failed, Withheld
    refund_amount = db.Column(db.Float, default=0.0)
    deduction_amount = db.Column(db.Float, default=0.0)
    deduction_reason = db.Column(db.Text, nullable=True)

    is_test_mode = db.Column(db.Boolean, default=True, nullable=False)
    paid_at = db.Column(db.DateTime, nullable=True)
    refunded_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    booking = db.relationship("Booking", backref=db.backref("payment", uselist=False, cascade="all, delete-orphan"))
    payer = db.relationship("User", foreign_keys=[payer_id], backref="payments_made")
    payee = db.relationship("User", foreign_keys=[payee_id], backref="payments_received")

    @property
    def amount_paise(self):
        return int(round((self.total_amount or 0.0) * 100))

    @property
    def status_badge_class(self):
        mapping = {
            "Not Initiated": "bg-light text-secondary border",
            "Pending": "bg-warning-subtle text-warning-emphasis border-warning-subtle",
            "Successful": "bg-success-subtle text-success border-success-subtle",
            "Failed": "bg-danger-subtle text-danger border-danger-subtle",
            "Cancelled": "bg-secondary-subtle text-secondary border-secondary-subtle",
            "Refund Pending": "bg-warning-subtle text-warning-emphasis border-warning-subtle",
            "Refunded": "bg-info-subtle text-info-emphasis border-info-subtle"
        }
        return mapping.get(self.status, "bg-light text-dark")

    @property
    def deposit_badge_class(self):
        mapping = {
            "Pending": "bg-light text-secondary border",
            "Collected": "bg-primary-subtle text-primary border-primary-subtle",
            "Held": "bg-primary-subtle text-primary border-primary-subtle",
            "Pending Refund": "bg-warning-subtle text-warning-emphasis border-warning-subtle",
            "Refund Pending": "bg-warning-subtle text-warning-emphasis border-warning-subtle",
            "Refunded": "bg-success-subtle text-success border-success-subtle",
            "Partially Deducted": "bg-warning-subtle text-warning-emphasis border-warning-subtle",
            "Withheld": "bg-danger-subtle text-danger border-danger-subtle",
            "Forfeited": "bg-danger-subtle text-danger border-danger-subtle",
            "Not Applicable": "bg-light text-muted border"
        }
        return mapping.get(self.deposit_status, "bg-light text-dark")

    def __repr__(self):
        return f"<Payment {self.transaction_id} status={self.status} order={self.gateway_order_id}>"
