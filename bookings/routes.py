from datetime import datetime, date
from flask import render_template, redirect, url_for, flash, request, abort, current_app
from flask_login import login_required, current_user

from bookings import bookings_bp
from bookings.models import (
    Booking,
    STATUS_PAYMENT_PENDING,
    PAYMENT_PENDING_STATUSES,
)
from items.models import Item, AvailabilityBlock, Review
from payments.models import Payment
from payments.razorpay_service import is_razorpay_enabled
from notifications.models import create_notification
from utils.decorators import renter_required, owner_required
from extensions import db


@bookings_bp.route("/request/<int:item_id>", methods=["POST"])
@login_required
@renter_required
def request_booking(item_id):
    item = db.session.get(Item, item_id)
    if not item:
        abort(404)

    if current_user.id == item.owner_id:
        flash("You cannot book your own listing.", "warning")
        return redirect(url_for("items.details", item_id=item_id))

    if not item.is_available:
        flash("This item is currently unavailable.", "warning")
        return redirect(url_for("items.details", item_id=item_id))

    start_str = request.form.get("start_date", "").strip()
    end_str = request.form.get("end_date", "").strip()
    notes = request.form.get("notes", "").strip()

    try:
        start_date = datetime.strptime(start_str, "%Y-%m-%d").date()
        end_date = datetime.strptime(end_str, "%Y-%m-%d").date()
    except ValueError:
        flash("Invalid booking dates provided.", "danger")
        return redirect(url_for("items.details", item_id=item_id))

    if start_date < date.today():
        flash("Start date cannot be in the past.", "danger")
        return redirect(url_for("items.details", item_id=item_id))

    if end_date < start_date:
        flash("End date cannot be earlier than start date.", "danger")
        return redirect(url_for("items.details", item_id=item_id))

    has_conflict, reason = Booking.has_date_conflict(item.id, start_date, end_date)
    if has_conflict:
        flash(reason, "danger")
        return redirect(url_for("items.details", item_id=item_id))

    total_days = (end_date - start_date).days + 1
    rental_amount, _ = item.calculate_rental_price(total_days)
    deposit = float(item.security_deposit or 0.0)
    fee_pct = float(current_app.config.get("PLATFORM_FEE_PERCENT", 0) or 0)
    platform_fee = round(rental_amount * (fee_pct / 100.0), 2)
    total_amount = round(rental_amount + deposit + platform_fee, 2)

    booking = Booking(
        item_id=item.id,
        renter_id=current_user.id,
        owner_id=item.owner_id,
        start_date=start_date,
        end_date=end_date,
        total_days=total_days,
        daily_rate=item.daily_price,
        rental_amount=rental_amount,
        security_deposit=deposit,
        total_amount=total_amount,
        status=STATUS_PAYMENT_PENDING,
        notes=notes or None
    )
    db.session.add(booking)
    db.session.flush()

    rp_active = is_razorpay_enabled()
    payment = Payment(
        booking_id=booking.id,
        payer_id=current_user.id,
        payee_id=item.owner_id,
        rental_amount=rental_amount,
        security_deposit=deposit,
        platform_fee=platform_fee,
        total_amount=total_amount,
        currency="INR",
        payment_method="Razorpay" if rp_active else "Development Test Mode",
        status="Not Initiated",
        deposit_status="Pending",
        is_test_mode=not rp_active
    )
    db.session.add(payment)

    create_notification(
        user_id=item.owner_id,
        title="New Booking Created (Payment Pending)",
        message=f"{current_user.username} booked '{item.title}' ({start_date.strftime('%d/%m/%Y')} to {end_date.strftime('%d/%m/%Y')}). Awaiting Razorpay payment.",
        category="booking",
        link=url_for("bookings.detail", booking_id=booking.id)
    )

    db.session.commit()
    flash("Booking created! Click Pay Now to complete your Razorpay payment and confirm your rental.", "success")
    return redirect(url_for("bookings.renter_bookings"))


def _apply_status_filter(query, status_filter):
    if not status_filter or status_filter == "all":
        return query
    if status_filter in PAYMENT_PENDING_STATUSES:
        return query.filter(Booking.status.in_(PAYMENT_PENDING_STATUSES))
    return query.filter_by(status=status_filter)


@bookings_bp.route("/renter")
@login_required
@renter_required
def renter_bookings():
    status_filter = request.args.get("status", "all")
    q = _apply_status_filter(Booking.query.filter_by(renter_id=current_user.id), status_filter)
    bookings = q.order_by(Booking.created_at.desc()).all()
    pending_pay_count = sum(1 for b in bookings if b.is_awaiting_payment and (not b.payment or b.payment.status != "Successful"))
    return render_template(
        "bookings/renter_bookings.html",
        bookings=bookings,
        status_filter=status_filter,
        pending_pay_count=pending_pay_count,
    )


@bookings_bp.route("/renter/history")
@login_required
@renter_required
def renter_history():
    bookings = Booking.query.filter(
        Booking.renter_id == current_user.id,
        Booking.status.in_(["Completed", "Rejected", "Cancelled", "Disputed"])
    ).order_by(Booking.updated_at.desc()).all()
    return render_template("bookings/renter_history.html", bookings=bookings)


@bookings_bp.route("/owner")
@login_required
@owner_required
def owner_bookings():
    status_filter = request.args.get("status", "all")
    q = _apply_status_filter(Booking.query.filter_by(owner_id=current_user.id), status_filter)
    bookings = q.order_by(Booking.created_at.desc()).all()
    return render_template("bookings/owner_bookings.html", bookings=bookings, status_filter=status_filter)


@bookings_bp.route("/owner/history")
@login_required
@owner_required
def owner_history():
    bookings = Booking.query.filter(
        Booking.owner_id == current_user.id,
        Booking.status.in_(["Completed", "Rejected", "Cancelled", "Disputed"])
    ).order_by(Booking.updated_at.desc()).all()
    return render_template("bookings/owner_history.html", bookings=bookings)


@bookings_bp.route("/owner/calendar")
@login_required
@owner_required
def owner_calendar():
    items = Item.query.filter_by(owner_id=current_user.id).order_by(Item.title.asc()).all()
    item_ids = [i.id for i in items]

    active_bookings = Booking.query.filter(
        Booking.owner_id == current_user.id,
        Booking.status.in_([*PAYMENT_PENDING_STATUSES, "Confirmed", "Active"])
    ).order_by(Booking.start_date.asc()).all()

    blocks = AvailabilityBlock.query.filter(
        AvailabilityBlock.item_id.in_(item_ids)
    ).order_by(AvailabilityBlock.start_date.asc()).all() if item_ids else []

    return render_template(
        "bookings/owner_calendar.html",
        items=items,
        active_bookings=active_bookings,
        blocks=blocks
    )


@bookings_bp.route("/owner/calendar/block", methods=["POST"])
@login_required
@owner_required
def add_block():
    item_id = request.form.get("item_id", type=int)
    start_str = request.form.get("start_date", "").strip()
    end_str = request.form.get("end_date", "").strip()
    reason = request.form.get("reason", "Maintenance / Unavailable").strip()

    item = db.session.get(Item, item_id) if item_id else None
    if not item or item.owner_id != current_user.id:
        flash("Invalid listing selected.", "danger")
        return redirect(url_for("bookings.owner_calendar"))

    try:
        s_date = datetime.strptime(start_str, "%Y-%m-%d").date()
        e_date = datetime.strptime(end_str, "%Y-%m-%d").date()
    except ValueError:
        flash("Invalid date format.", "danger")
        return redirect(url_for("bookings.owner_calendar"))

    if e_date < s_date:
        flash("End date must be on or after start date.", "warning")
        return redirect(url_for("bookings.owner_calendar"))

    # Prevent blocking over existing confirmed/active bookings
    existing_booking = Booking.query.filter(
        Booking.item_id == item.id,
        Booking.status.in_(["Confirmed", "Active"]),
        Booking.start_date <= e_date,
        Booking.end_date >= s_date
    ).first()
    if existing_booking:
        flash("Cannot block dates that already have a confirmed or active booking.", "danger")
        return redirect(url_for("bookings.owner_calendar"))

    block = AvailabilityBlock(item_id=item.id, start_date=s_date, end_date=e_date, reason=reason)
    db.session.add(block)
    db.session.commit()
    flash(f"Blocked {s_date} to {e_date} for '{item.title}'.", "success")
    return redirect(url_for("bookings.owner_calendar"))


@bookings_bp.route("/owner/calendar/unblock/<int:block_id>", methods=["POST"])
@login_required
@owner_required
def remove_block(block_id):
    block = db.session.get(AvailabilityBlock, block_id)
    if not block or block.item_ref.owner_id != current_user.id:
        flash("Blocked period not found or unauthorized.", "danger")
        return redirect(url_for("bookings.owner_calendar"))

    db.session.delete(block)
    db.session.commit()
    flash("Blocked dates removed.", "info")
    return redirect(url_for("bookings.owner_calendar"))


@bookings_bp.route("/<int:booking_id>")
@login_required
def detail(booking_id):
    booking = db.session.get(Booking, booking_id)
    if not booking:
        abort(404)

    if current_user.id not in [booking.renter_id, booking.owner_id] and not current_user.is_admin:
        flash("You do not have permission to view this booking.", "danger")
        return redirect(url_for(current_user.get_dashboard_url()))

    # Check if user has already submitted a review for this booking
    user_reviewed = Review.query.filter_by(
        booking_id=booking.id,
        reviewer_id=current_user.id
    ).first() is not None

    return render_template("bookings/detail.html", booking=booking, user_reviewed=user_reviewed)


@bookings_bp.route("/cancel/<int:booking_id>", methods=["POST"])
@login_required
@renter_required
def cancel_booking(booking_id):
    booking = db.session.get(Booking, booking_id)
    if not booking or booking.renter_id != current_user.id:
        flash("Booking not found or unauthorized.", "danger")
        return redirect(url_for("bookings.renter_bookings"))

    if not (booking.is_awaiting_payment or booking.status == "Confirmed"):
        flash("This booking can no longer be cancelled.", "warning")
        return redirect(url_for("bookings.detail", booking_id=booking.id))

    booking.status = "Cancelled"
    if booking.payment:
        if booking.payment.status in ["Not Initiated", "Pending", "Failed"]:
            booking.payment.status = "Cancelled"
        elif booking.payment.status == "Successful":
            if booking.payment.deposit_status in ["Collected", "Held"]:
                booking.payment.deposit_status = "Refund Pending"

    create_notification(
        user_id=booking.owner_id,
        title="Booking Cancelled",
        message=f"{current_user.username} cancelled their booking for '{booking.item.title}'.",
        category="booking",
        link=url_for("bookings.detail", booking_id=booking.id)
    )
    db.session.commit()
    flash("Booking cancelled successfully.", "info")
    return redirect(url_for("bookings.renter_bookings"))


@bookings_bp.route("/pickup/owner/<int:booking_id>", methods=["POST"])
@login_required
@owner_required
def confirm_pickup_owner(booking_id):
    booking = db.session.get(Booking, booking_id)
    if not booking or booking.owner_id != current_user.id:
        abort(403)
    if booking.status not in ["Confirmed", "Active"]:
        flash("Booking must be confirmed before handover.", "warning")
        return redirect(url_for("bookings.detail", booking_id=booking.id))

    booking.pickup_confirmed_owner = True
    if booking.pickup_confirmed_renter:
        booking.status = "Active"
        booking.pickup_at = datetime.utcnow()
    create_notification(
        user_id=booking.renter_id,
        title="Owner Confirmed Handover",
        message=f"Owner marked '{booking.item.title}' as handed over. Please confirm receipt.",
        category="booking",
        link=url_for("bookings.detail", booking_id=booking.id)
    )
    db.session.commit()
    flash("Handover confirmed!", "success")
    return redirect(url_for("bookings.detail", booking_id=booking.id))


@bookings_bp.route("/pickup/renter/<int:booking_id>", methods=["POST"])
@login_required
@renter_required
def confirm_pickup_renter(booking_id):
    booking = db.session.get(Booking, booking_id)
    if not booking or booking.renter_id != current_user.id:
        abort(403)
    if booking.status not in ["Confirmed", "Active"]:
        flash("Booking must be confirmed first.", "warning")
        return redirect(url_for("bookings.detail", booking_id=booking.id))

    booking.pickup_confirmed_renter = True
    if booking.pickup_confirmed_owner:
        booking.status = "Active"
        booking.pickup_at = datetime.utcnow()
    create_notification(
        user_id=booking.owner_id,
        title="Renter Confirmed Receipt",
        message=f"{current_user.username} confirmed receiving '{booking.item.title}'.",
        category="booking",
        link=url_for("bookings.detail", booking_id=booking.id)
    )
    db.session.commit()
    flash("Item receipt confirmed!", "success")
    return redirect(url_for("bookings.detail", booking_id=booking.id))


@bookings_bp.route("/return/renter/<int:booking_id>", methods=["POST"])
@login_required
@renter_required
def confirm_return_renter(booking_id):
    booking = db.session.get(Booking, booking_id)
    if not booking or booking.renter_id != current_user.id:
        abort(403)
    if booking.status != "Active":
        flash("Only active rentals can be marked as returned.", "warning")
        return redirect(url_for("bookings.detail", booking_id=booking.id))

    booking.return_confirmed_renter = True
    create_notification(
        user_id=booking.owner_id,
        title="Renter Marked Item Returned",
        message=f"{current_user.username} marked '{booking.item.title}' as returned. Please inspect and confirm.",
        category="booking",
        link=url_for("bookings.detail", booking_id=booking.id)
    )
    db.session.commit()
    flash("Return marked! Waiting for owner inspection confirmation.", "info")
    return redirect(url_for("bookings.detail", booking_id=booking.id))


@bookings_bp.route("/return/owner/<int:booking_id>", methods=["POST"])
@login_required
@owner_required
def confirm_return_owner(booking_id):
    booking = db.session.get(Booking, booking_id)
    if not booking or booking.owner_id != current_user.id:
        abort(403)
    if booking.status not in ["Active", "Confirmed"]:
        flash("Only active rentals can be completed.", "warning")
        return redirect(url_for("bookings.detail", booking_id=booking.id))

    condition = request.form.get("return_condition", "Good")
    booking.return_confirmed_owner = True
    booking.return_condition = condition
    booking.returned_at = datetime.utcnow()
    booking.status = "Disputed" if condition == "Damaged" else "Completed"

    if booking.payment and booking.payment.status == "Successful" and booking.payment.security_deposit > 0:
        if condition != "Damaged" and booking.payment.deposit_status in ["Collected", "Held"]:
            booking.payment.deposit_status = "Refund Pending"

    create_notification(
        user_id=booking.renter_id,
        title=f"Rental Return Confirmed ({condition})",
        message=f"Owner confirmed return of '{booking.item.title}' in '{condition}' condition.",
        category="booking",
        link=url_for("bookings.detail", booking_id=booking.id)
    )
    db.session.commit()
    flash(f"Return confirmed ({condition}). Rental status updated to {booking.status}.", "success")
    return redirect(url_for("bookings.detail", booking_id=booking.id))
