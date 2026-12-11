import uuid
from datetime import datetime, date
from flask import render_template, redirect, url_for, flash, request, abort, current_app, jsonify
from flask_login import login_required, current_user

from payments import payments_bp
from payments.models import Payment
from payments.razorpay_service import (
    is_razorpay_enabled,
    is_test_key,
    create_razorpay_order,
    verify_razorpay_signature,
    refund_razorpay_payment,
)
from bookings.models import Booking
from notifications.models import create_notification
from utils.decorators import renter_required, owner_required
from utils.helpers import format_inr
from extensions import db


def _validate_booking_payable(booking):
    """Validate booking eligibility for payment. Returns (ok, error_message)."""
    if not booking.is_awaiting_payment:
        return False, f"Payment is only allowed for bookings in Payment Pending status (current status: {booking.display_status})."
    if not booking.item or not booking.item.is_available:
        return False, "This item is no longer available for booking."
    if booking.start_date < date.today():
        return False, "This booking has expired because the rental start date has already passed."
    has_conflict, reason = Booking.has_date_conflict(
        booking.item_id, booking.start_date, booking.end_date, exclude_booking_id=booking.id
    )
    if has_conflict:
        return False, reason
    return True, None


def _sync_backend_amounts(booking, payment):
    """Recompute rental, security deposit, platform fee, and total strictly on backend."""
    rental_amount, _ = booking.item.calculate_rental_price(booking.total_days)
    deposit = float(booking.item.security_deposit or 0.0)
    fee_pct = float(current_app.config.get("PLATFORM_FEE_PERCENT", 0) or 0)
    platform_fee = round(rental_amount * (fee_pct / 100.0), 2)
    total_amount = round(rental_amount + deposit + platform_fee, 2)

    booking.rental_amount = rental_amount
    booking.security_deposit = deposit
    booking.total_amount = total_amount

    payment.rental_amount = rental_amount
    payment.security_deposit = deposit
    payment.platform_fee = platform_fee
    payment.total_amount = total_amount
    payment.currency = "INR"


@payments_bp.route("/renter")
@login_required
@renter_required
def renter_payments():
    payments = Payment.query.filter_by(payer_id=current_user.id).order_by(Payment.created_at.desc()).all()
    total_paid = sum(p.total_amount for p in payments if p.status == "Successful")
    held_deposits = sum(p.security_deposit for p in payments if p.deposit_status in ["Collected", "Held", "Pending Refund", "Refund Pending"])
    refunded_total = sum(p.refund_amount or 0.0 for p in payments)

    return render_template(
        "payments/renter_payments.html",
        payments=payments,
        total_paid=total_paid,
        held_deposits=held_deposits,
        refunded_total=refunded_total
    )


@payments_bp.route("/checkout/<int:booking_id>", methods=["GET"])
@login_required
@renter_required
def checkout(booking_id):
    booking = db.session.get(Booking, booking_id)
    if not booking or booking.renter_id != current_user.id:
        abort(403)

    if booking.payment and booking.payment.status == "Successful":
        flash("Payment has already been verified and completed for this booking.", "info")
        return redirect(url_for("bookings.detail", booking_id=booking.id))

    ok, err = _validate_booking_payable(booking)
    if not ok:
        flash(err, "warning")
        return redirect(url_for("bookings.detail", booking_id=booking.id))

    rp_enabled = is_razorpay_enabled()
    payment = booking.payment
    if not payment:
        payment = Payment(
            booking_id=booking.id,
            payer_id=current_user.id,
            payee_id=booking.owner_id,
            rental_amount=booking.rental_amount,
            security_deposit=booking.security_deposit,
            total_amount=booking.total_amount,
            currency="INR",
            payment_method="Razorpay" if rp_enabled else "Local Simulation Mode",
            is_test_mode=is_test_key() if rp_enabled else True
        )
        db.session.add(payment)

    _sync_backend_amounts(booking, payment)
    db.session.commit()

    return render_template(
        "payments/checkout.html",
        booking=booking,
        payment=payment,
        razorpay_enabled=rp_enabled,
        is_test_mode=is_test_key() if rp_enabled else True,
        razorpay_key_id=current_app.config.get("RAZORPAY_KEY_ID", "") if rp_enabled else ""
    )


@payments_bp.route("/create-order/<int:booking_id>", methods=["POST"])
@login_required
@renter_required
def create_order(booking_id):
    booking = db.session.get(Booking, booking_id)
    if not booking or booking.renter_id != current_user.id:
        return jsonify({"success": False, "error": "Unauthorized booking access."}), 403

    if not is_razorpay_enabled():
        return jsonify({"success": False, "error": "Razorpay credentials are not configured in .env."}), 400

    payment = booking.payment
    if payment and payment.status == "Successful":
        return jsonify({"success": False, "error": "Payment has already been completed for this booking."}), 409

    ok, err = _validate_booking_payable(booking)
    if not ok:
        return jsonify({"success": False, "error": err}), 400

    if not payment:
        payment = Payment(
            booking_id=booking.id,
            payer_id=current_user.id,
            payee_id=booking.owner_id,
            rental_amount=booking.rental_amount,
            security_deposit=booking.security_deposit,
            total_amount=booking.total_amount,
            currency="INR",
            payment_method="Razorpay",
            is_test_mode=is_test_key()
        )
        db.session.add(payment)

    _sync_backend_amounts(booking, payment)
    amount_paise = payment.amount_paise
    if amount_paise < 100:
        return jsonify({"success": False, "error": "Minimum payable amount is ₹1."}), 400

    try:
        order = create_razorpay_order(
            amount_paise=amount_paise,
            receipt=payment.transaction_id,
            notes={
                "booking_id": str(booking.id),
                "renter_id": str(current_user.id),
                "item_title": booking.item.title[:60]
            }
        )
        payment.gateway_order_id = order["id"]
        payment.status = "Pending"
        payment.failure_reason = None
        payment.is_test_mode = is_test_key()
        db.session.commit()
    except Exception as exc:
        db.session.rollback()
        current_app.logger.error(f"Razorpay order creation failed: {exc}")
        return jsonify({"success": False, "error": f"Failed to create Razorpay order: {exc}"}), 502

    return jsonify({
        "success": True,
        "key": current_app.config.get("RAZORPAY_KEY_ID"),
        "order_id": order["id"],
        "amount": order["amount"],
        "currency": order.get("currency", "INR"),
        "name": "RentEase India",
        "description": f"Booking #BK-{booking.id}: {booking.item.title}",
        "prefill": {
            "name": current_user.username,
            "email": current_user.email,
            "contact": current_user.phone_number or ""
        },
        "verify_url": url_for("payments.verify_payment", booking_id=booking.id),
        "failed_url": url_for("payments.payment_failed", booking_id=booking.id),
        "cancelled_url": url_for("payments.payment_cancelled", booking_id=booking.id)
    })


@payments_bp.route("/verify/<int:booking_id>", methods=["POST"])
@login_required
@renter_required
def verify_payment(booking_id):
    booking = db.session.get(Booking, booking_id)
    if not booking or booking.renter_id != current_user.id:
        return jsonify({"success": False, "error": "Unauthorized booking access."}), 403

    if not is_razorpay_enabled():
        return jsonify({"success": False, "error": "Razorpay gateway is not configured."}), 400

    data = request.get_json(silent=True) or request.form
    rp_order_id = (data.get("razorpay_order_id") or "").strip()
    rp_payment_id = (data.get("razorpay_payment_id") or "").strip()
    rp_signature = (data.get("razorpay_signature") or "").strip()

    payment = booking.payment
    if not payment:
        return jsonify({"success": False, "error": "Payment record not found."}), 404

    # Prevent duplicate processing
    if payment.status == "Successful":
        return jsonify({"success": False, "error": "Payment has already been verified for this booking."}), 409

    if rp_payment_id:
        existing_pay = Payment.query.filter(
            Payment.gateway_payment_id == rp_payment_id,
            Payment.id != payment.id
        ).first()
        if existing_pay:
            return jsonify({"success": False, "error": "Duplicate payment transaction detected."}), 409

    # Validate booking is still eligible (not cancelled/rejected/expired/conflicted)
    ok, err = _validate_booking_payable(booking)
    if not ok:
        payment.status = "Failed"
        payment.failure_reason = err
        db.session.commit()
        return jsonify({"success": False, "error": err}), 400

    if not rp_order_id or not rp_payment_id or not rp_signature:
        payment.status = "Failed"
        payment.failure_reason = "Incomplete Razorpay payment parameters."
        db.session.commit()
        return jsonify({"success": False, "error": "Incomplete payment verification parameters."}), 400

    if rp_order_id != payment.gateway_order_id:
        payment.status = "Failed"
        payment.failure_reason = "Razorpay Order ID mismatch."
        db.session.commit()
        return jsonify({"success": False, "error": "Order ID mismatch. Verification rejected."}), 400

    # Verify cryptographic signature using official Razorpay SDK
    is_valid, sig_err = verify_razorpay_signature(rp_order_id, rp_payment_id, rp_signature)
    if not is_valid:
        payment.status = "Failed"
        payment.failure_reason = sig_err or "Invalid payment signature."
        create_notification(
            user_id=current_user.id,
            title="Payment Verification Failed",
            message=f"Payment verification failed for '{booking.item.title}'. No booking was confirmed.",
            category="payment",
            link=url_for("payments.checkout", booking_id=booking.id)
        )
        db.session.commit()
        return jsonify({"success": False, "error": "Payment signature verification failed."}), 400

    # Verified! Atomically update payment & confirm booking
    try:
        payment.status = "Successful"
        payment.gateway_payment_id = rp_payment_id
        payment.gateway_signature = rp_signature
        payment.payment_method = "Razorpay (Test Mode)" if is_test_key() else "Razorpay"
        payment.is_test_mode = is_test_key()
        payment.deposit_status = "Collected" if booking.security_deposit > 0 else "Not Applicable"
        payment.failure_reason = None
        payment.paid_at = datetime.utcnow()

        booking.status = "Confirmed"

        create_notification(
            user_id=booking.owner_id,
            title="Payment Verified & Booking Confirmed",
            message=f"{current_user.username} paid {format_inr(payment.total_amount)} for '{booking.item.title}' (Order: {rp_order_id}).",
            category="payment",
            link=url_for("bookings.detail", booking_id=booking.id)
        )
        create_notification(
            user_id=current_user.id,
            title="Booking Confirmed!",
            message=f"Your Razorpay payment of {format_inr(payment.total_amount)} (Payment ID: {rp_payment_id}) is verified.",
            category="payment",
            link=url_for("bookings.detail", booking_id=booking.id)
        )
        db.session.commit()
    except Exception as exc:
        db.session.rollback()
        current_app.logger.error(f"DB error confirming payment: {exc}")
        return jsonify({"success": False, "error": "Database error while confirming payment."}), 500

    flash("Payment verified via Razorpay! Your booking is now Confirmed.", "success")
    return jsonify({
        "success": True,
        "message": "Payment verified and booking confirmed!",
        "redirect_url": url_for("bookings.detail", booking_id=booking.id)
    })


@payments_bp.route("/failed/<int:booking_id>", methods=["POST"])
@login_required
@renter_required
def payment_failed(booking_id):
    booking = db.session.get(Booking, booking_id)
    if not booking or booking.renter_id != current_user.id:
        return jsonify({"success": False}), 403

    data = request.get_json(silent=True) or request.form
    reason = (data.get("reason") or "Payment failed at gateway.").strip()

    payment = booking.payment
    if payment and payment.status != "Successful":
        payment.status = "Failed"
        payment.failure_reason = reason
        create_notification(
            user_id=current_user.id,
            title="Payment Failed",
            message=f"Payment failed for '{booking.item.title}': {reason}",
            category="payment",
            link=url_for("payments.checkout", booking_id=booking.id)
        )
        db.session.commit()

    return jsonify({"success": True, "status": "Failed"})


@payments_bp.route("/cancelled/<int:booking_id>", methods=["POST"])
@login_required
@renter_required
def payment_cancelled(booking_id):
    booking = db.session.get(Booking, booking_id)
    if not booking or booking.renter_id != current_user.id:
        return jsonify({"success": False}), 403

    payment = booking.payment
    if payment and payment.status != "Successful":
        payment.status = "Failed"
        payment.failure_reason = "Payment cancelled or dismissed before completion. Click Retry Payment to try again."
        db.session.commit()

    return jsonify({"success": True, "status": "Failed"})


@payments_bp.route("/test-checkout/<int:booking_id>", methods=["POST"])
@login_required
@renter_required
def test_checkout(booking_id):
    """Fallback clearly labelled local simulation when Razorpay keys are unset."""
    if is_razorpay_enabled():
        flash("Razorpay is configured. Please complete checkout using Razorpay.", "info")
        return redirect(url_for("payments.checkout", booking_id=booking_id))

    booking = db.session.get(Booking, booking_id)
    if not booking or booking.renter_id != current_user.id:
        abort(403)

    ok, err = _validate_booking_payable(booking)
    if not ok:
        flash(err, "warning")
        return redirect(url_for("bookings.detail", booking_id=booking.id))

    payment = booking.payment
    if not payment or payment.status == "Successful":
        flash("Payment record invalid or already completed.", "warning")
        return redirect(url_for("bookings.detail", booking_id=booking.id))

    action = request.form.get("test_action", "success")
    if action == "fail":
        payment.status = "Failed"
        payment.failure_reason = "Simulated failure in local test mode."
        db.session.commit()
        flash("Simulated local payment failed. No funds were charged.", "danger")
        return redirect(url_for("payments.checkout", booking_id=booking.id))

    _sync_backend_amounts(booking, payment)
    payment.payment_method = "Local Simulation (No Gateway Keys)"
    payment.gateway_order_id = f"sim_order_{uuid.uuid4().hex[:12]}"
    payment.gateway_payment_id = f"sim_pay_{uuid.uuid4().hex[:12]}"
    payment.is_test_mode = True
    payment.status = "Successful"
    payment.deposit_status = "Collected" if booking.security_deposit > 0 else "Not Applicable"
    payment.paid_at = datetime.utcnow()
    booking.status = "Confirmed"

    create_notification(
        user_id=booking.owner_id,
        title="Simulated Payment Received",
        message=f"Local simulation payment of {format_inr(payment.total_amount)} completed for '{booking.item.title}'.",
        category="payment",
        link=url_for("bookings.detail", booking_id=booking.id)
    )
    db.session.commit()
    flash("Simulated local payment recorded (Development Mode without Razorpay keys). Booking confirmed!", "success")
    return redirect(url_for("bookings.detail", booking_id=booking.id))


@payments_bp.route("/owner/earnings")
@login_required
@owner_required
def owner_earnings():
    payments = Payment.query.filter_by(payee_id=current_user.id).order_by(Payment.created_at.desc()).all()
    total_earnings = sum(p.rental_amount for p in payments if p.status == "Successful")
    pending_earnings = sum(p.rental_amount for p in payments if p.status in ["Not Initiated", "Pending"])

    now = datetime.utcnow()
    monthly_earnings = sum(
        p.rental_amount for p in payments
        if p.status == "Successful" and p.paid_at and p.paid_at.year == now.year and p.paid_at.month == now.month
    )

    return render_template(
        "payments/owner_earnings.html",
        payments=payments,
        total_earnings=total_earnings,
        monthly_earnings=monthly_earnings,
        pending_earnings=pending_earnings
    )


@payments_bp.route("/owner/deposits")
@login_required
@owner_required
def owner_payments():
    payments = Payment.query.filter_by(payee_id=current_user.id).order_by(Payment.created_at.desc()).all()
    held_total = sum(p.security_deposit for p in payments if p.deposit_status in ["Collected", "Held", "Pending Refund", "Refund Pending"])
    refunded_total = sum(p.refund_amount or 0.0 for p in payments)
    deducted_total = sum(p.deduction_amount or 0.0 for p in payments)

    return render_template(
        "payments/owner_payments.html",
        payments=payments,
        held_total=held_total,
        refunded_total=refunded_total,
        deducted_total=deducted_total
    )


@payments_bp.route("/owner/deposit/<int:payment_id>", methods=["POST"])
@login_required
@owner_required
def update_deposit(payment_id):
    payment = db.session.get(Payment, payment_id)
    if not payment or payment.payee_id != current_user.id:
        abort(403)

    if payment.status != "Successful" or payment.security_deposit <= 0:
        flash("No collected security deposit found for this transaction.", "warning")
        return redirect(url_for("payments.owner_payments"))

    if payment.deposit_status not in ["Collected", "Held", "Pending Refund", "Refund Pending"]:
        flash(f"Deposit has already been processed ({payment.deposit_status}).", "info")
        return redirect(url_for("payments.owner_payments"))

    action = request.form.get("deposit_action")
    deduction = request.form.get("deduction_amount", type=float) or 0.0
    reason = request.form.get("deduction_reason", "").strip()

    if action == "refund_full":
        refund_amt = float(payment.security_deposit)
        deduct_amt = 0.0
        new_dep_status = "Refunded"
        reason_text = "Full security deposit refunded upon safe return"
    elif action == "deduct":
        if deduction <= 0 or deduction > payment.security_deposit:
            flash("Deduction amount must be between ₹1 and the full security deposit.", "danger")
            return redirect(url_for("payments.owner_payments"))
        deduct_amt = round(deduction, 2)
        refund_amt = round(payment.security_deposit - deduct_amt, 2)
        reason_text = reason or "Damage / late return deduction"
        new_dep_status = "Withheld" if refund_amt == 0 else "Refunded"
    else:
        flash("Invalid deposit action.", "warning")
        return redirect(url_for("payments.owner_payments"))

    # Execute actual Razorpay refund if this was a Razorpay payment and refund_amt > 0
    is_real_rp_payment = (
        payment.gateway_payment_id
        and payment.gateway_payment_id.startswith("pay_")
    )
    if refund_amt > 0:
        if is_real_rp_payment:
            if not is_razorpay_enabled():
                flash("Razorpay credentials are required to issue a gateway refund.", "danger")
                return redirect(url_for("payments.owner_payments"))
            try:
                rfnd = refund_razorpay_payment(
                    payment.gateway_payment_id,
                    int(round(refund_amt * 100)),
                    notes={"booking_id": str(payment.booking_id), "reason": reason_text[:100]}
                )
                payment.refund_id = rfnd.get("id")
                payment.refund_status = "Processed"
            except Exception as exc:
                payment.refund_status = "Failed"
                db.session.commit()
                flash(f"Razorpay refund failed: {exc}", "danger")
                return redirect(url_for("payments.owner_payments"))
        else:
            # Local simulation mode (non-Razorpay test entry)
            payment.refund_id = f"sim_rfnd_{uuid.uuid4().hex[:10]}"
            payment.refund_status = "Simulated Refund"
    else:
        payment.refund_status = "Withheld"

    payment.deduction_amount = deduct_amt
    payment.refund_amount = refund_amt
    payment.deduction_reason = reason_text if deduct_amt > 0 else None
    payment.deposit_status = new_dep_status
    payment.refunded_at = datetime.utcnow()

    if refund_amt > 0:
        msg = f"Security deposit refund of {format_inr(refund_amt)} processed (Refund ID: {payment.refund_id})."
    else:
        msg = f"Security deposit of {format_inr(deduct_amt)} withheld ({reason_text})."

    create_notification(
        user_id=payment.payer_id,
        title="Security Deposit Update",
        message=f"{msg} (Booking #BK-{payment.booking_id})",
        category="payment",
        link=url_for("payments.renter_payments")
    )
    db.session.commit()
    flash(msg, "success")
    return redirect(url_for("payments.owner_payments"))
