from datetime import date
from flask import render_template, redirect, url_for, flash, request, jsonify
from flask_login import login_required, current_user
from sqlalchemy import func

from users import users_bp
from users.forms import ProfileUpdateForm, ChangePasswordForm
from utils.decorators import renter_required, owner_required
from utils.helpers import save_avatar_image
from extensions import db
from items.models import Item, Wishlist
from bookings.models import Booking, PAYMENT_PENDING_STATUSES
from payments.models import Payment
from notifications.models import Notification


@users_bp.route("/dashboard")
@login_required
def dashboard():
    """Generic dashboard entrypoint that redirects to role-specific dashboard."""
    return redirect(url_for(current_user.get_dashboard_url()))


@users_bp.route("/renter/dashboard")
@login_required
@renter_required
def renter_dashboard():
    today = date.today()
    bookings_q = Booking.query.filter_by(renter_id=current_user.id)

    total_bookings = bookings_q.count()
    active_bookings = bookings_q.filter_by(status="Active").count()
    upcoming_bookings = bookings_q.filter(
        Booking.status.in_([*PAYMENT_PENDING_STATUSES, "Confirmed"]),
        Booking.start_date >= today
    ).count()
    pending_bookings = bookings_q.filter(Booking.status.in_(PAYMENT_PENDING_STATUSES)).count()
    approved_unpaid_bookings = bookings_q.filter(Booking.status.in_(PAYMENT_PENDING_STATUSES)).order_by(Booking.start_date.asc()).all()
    completed_rentals = bookings_q.filter_by(status="Completed").count()
    wishlist_count = Wishlist.query.filter_by(user_id=current_user.id).count()

    total_spending = db.session.query(func.coalesce(func.sum(Payment.rental_amount), 0.0)).filter(
        Payment.payer_id == current_user.id,
        Payment.status == "Successful"
    ).scalar() or 0.0

    held_deposits = db.session.query(func.coalesce(func.sum(Payment.security_deposit), 0.0)).filter(
        Payment.payer_id == current_user.id,
        Payment.deposit_status.in_(["Collected", "Held", "Pending Refund", "Refund Pending"])
    ).scalar() or 0.0

    recent_bookings = bookings_q.order_by(Booking.created_at.desc()).limit(5).all()
    upcoming_schedule = bookings_q.filter(
        Booking.status.in_([*PAYMENT_PENDING_STATUSES, "Confirmed", "Active"])
    ).order_by(Booking.start_date.asc()).limit(4).all()
    recent_transactions = Payment.query.filter_by(payer_id=current_user.id).order_by(Payment.created_at.desc()).limit(5).all()
    recent_notifications = Notification.query.filter_by(user_id=current_user.id).order_by(Notification.created_at.desc()).limit(4).all()
    recommended_items = Item.query.filter_by(is_available=True).order_by(Item.rating.desc()).limit(4).all()

    return render_template(
        "renter/dashboard.html",
        user=current_user,
        stats={
            "total_bookings": total_bookings,
            "active_bookings": active_bookings,
            "upcoming_bookings": upcoming_bookings,
            "pending_bookings": pending_bookings,
            "approved_unpaid_count": len(approved_unpaid_bookings),
            "completed_rentals": completed_rentals,
            "wishlist_count": wishlist_count,
            "total_spending": total_spending,
            "held_deposits": held_deposits
        },
        approved_unpaid_bookings=approved_unpaid_bookings,
        recent_bookings=recent_bookings,
        upcoming_schedule=upcoming_schedule,
        recent_transactions=recent_transactions,
        recent_notifications=recent_notifications,
        recommended_items=recommended_items
    )


@users_bp.route("/owner/dashboard")
@login_required
@owner_required
def owner_dashboard():
    items_q = Item.query.filter_by(owner_id=current_user.id)
    bookings_q = Booking.query.filter_by(owner_id=current_user.id)

    total_listed_items = items_q.count()
    active_listings = items_q.filter_by(is_available=True).count()
    payment_pending_count = bookings_q.filter(Booking.status.in_(PAYMENT_PENDING_STATUSES)).count()
    confirmed_bookings = bookings_q.filter(Booking.status.in_(["Confirmed", "Active"])).count()
    completed_rentals = bookings_q.filter_by(status="Completed").count()

    total_earnings = db.session.query(func.coalesce(func.sum(Payment.rental_amount), 0.0)).filter(
        Payment.payee_id == current_user.id,
        Payment.status == "Successful"
    ).scalar() or 0.0

    pending_payments = db.session.query(func.coalesce(func.sum(Payment.rental_amount), 0.0)).filter(
        Payment.payee_id == current_user.id,
        Payment.status.in_(["Not Initiated", "Pending"])
    ).scalar() or 0.0

    held_deposits = db.session.query(func.coalesce(func.sum(Payment.security_deposit), 0.0)).filter(
        Payment.payee_id == current_user.id,
        Payment.status == "Successful",
        Payment.deposit_status.in_(["Collected", "Held", "Pending Refund", "Refund Pending"])
    ).scalar() or 0.0

    recent_bookings_list = bookings_q.order_by(Booking.created_at.desc()).limit(6).all()
    upcoming_schedule = bookings_q.filter(
        Booking.status.in_(["Confirmed", "Active"])
    ).order_by(Booking.start_date.asc()).limit(5).all()
    recent_listings = items_q.order_by(Item.created_at.desc()).limit(5).all()
    recent_notifications = Notification.query.filter_by(user_id=current_user.id).order_by(Notification.created_at.desc()).limit(4).all()

    return render_template(
        "owner/dashboard.html",
        user=current_user,
        stats={
            "total_listed_items": total_listed_items,
            "active_listings": active_listings,
            "payment_pending_count": payment_pending_count,
            "confirmed_bookings": confirmed_bookings,
            "completed_rentals": completed_rentals,
            "total_earnings": total_earnings,
            "pending_payments": pending_payments,
            "held_deposits": held_deposits
        },
        recent_bookings_list=recent_bookings_list,
        upcoming_schedule=upcoming_schedule,
        recent_listings=recent_listings,
        recent_notifications=recent_notifications
    )


@users_bp.route("/wishlist")
@login_required
@renter_required
def wishlist():
    entries = Wishlist.query.filter_by(user_id=current_user.id).order_by(Wishlist.created_at.desc()).all()
    return render_template("renter/wishlist.html", entries=entries)


@users_bp.route("/wishlist/toggle/<int:item_id>", methods=["POST"])
@login_required
@renter_required
def toggle_wishlist(item_id):
    item = db.session.get(Item, item_id)
    if not item:
        flash("Item not found.", "danger")
        return redirect(url_for("items.index"))

    existing = Wishlist.query.filter_by(user_id=current_user.id, item_id=item_id).first()
    if existing:
        db.session.delete(existing)
        db.session.commit()
        flash(f"Removed '{item.title}' from your wishlist.", "info")
    else:
        entry = Wishlist(user_id=current_user.id, item_id=item_id)
        db.session.add(entry)
        db.session.commit()
        flash(f"Saved '{item.title}' to your wishlist!", "success")

    next_url = request.form.get("next") or request.referrer
    if next_url and next_url.startswith("/"):
        return redirect(next_url)
    return redirect(url_for("items.details", item_id=item_id))


@users_bp.route("/profile")
@login_required
def profile():
    return render_template("profile/view.html", user=current_user)


@users_bp.route("/profile/edit", methods=["GET", "POST"])
@login_required
def edit_profile():
    form = ProfileUpdateForm(obj=current_user)

    if form.validate_on_submit():
        current_user.username = form.username.data.strip()
        current_user.email = form.email.data.strip().lower()
        current_user.phone_number = form.phone_number.data.strip()
        current_user.location = form.location.data.strip() if form.location.data else None
        current_user.bio = form.bio.data.strip() if form.bio.data else None

        if form.avatar.data and hasattr(form.avatar.data, "filename") and form.avatar.data.filename:
            saved_filename = save_avatar_image(form.avatar.data, old_filename=current_user.profile_image)
            if saved_filename:
                current_user.profile_image = saved_filename
            else:
                flash("Failed to process image. Please upload a valid PNG, JPG, or WebP file.", "warning")

        db.session.commit()
        flash("Your profile has been updated successfully!", "success")
        return redirect(url_for("users.profile"))

    return render_template("profile/edit.html", form=form, user=current_user)


@users_bp.route("/profile/change-password", methods=["GET", "POST"])
@login_required
def change_password():
    form = ChangePasswordForm()

    if form.validate_on_submit():
        current_user.set_password(form.new_password.data)
        db.session.commit()
        flash("Your password has been changed successfully!", "success")
        return redirect(url_for("users.profile"))

    return render_template("profile/change_password.html", form=form)
