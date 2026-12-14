import re
from flask import render_template, redirect, url_for, flash, request, abort
from flask_login import login_required, current_user
from sqlalchemy import func, or_

from admin import admin_bp
from users.models import User
from items.models import Item, Category
from bookings.models import Booking, PAYMENT_PENDING_STATUSES
from payments.models import Payment
from disputes.models import Dispute
from notifications.models import create_notification
from utils.decorators import admin_required
from extensions import db


def _get_payment_summary():
    """Aggregate payment, deposit, and refund analytics (excluding refundable deposits from rental revenue)."""
    total_transactions = Payment.query.count()
    successful_count = Payment.query.filter_by(status="Successful").count()
    failed_count = Payment.query.filter_by(status="Failed").count()
    pending_count = Payment.query.filter(Payment.status.in_(["Not Initiated", "Pending"])).count()

    total_rental_revenue = db.session.query(
        func.coalesce(func.sum(Payment.rental_amount), 0.0)
    ).filter(Payment.status == "Successful").scalar() or 0.0

    total_deposits_collected = db.session.query(
        func.coalesce(func.sum(Payment.security_deposit), 0.0)
    ).filter(
        Payment.status == "Successful",
        Payment.deposit_status.in_(["Collected", "Held", "Pending Refund", "Refund Pending", "Refunded", "Partially Deducted", "Withheld", "Forfeited"]),
    ).scalar() or 0.0

    deposits_held = db.session.query(
        func.coalesce(func.sum(Payment.security_deposit), 0.0)
    ).filter(
        Payment.status == "Successful",
        Payment.deposit_status.in_(["Collected", "Held", "Pending Refund", "Refund Pending"]),
    ).scalar() or 0.0

    refund_count = Payment.query.filter(
        or_(
            Payment.refund_status == "Processed",
            Payment.deposit_status.in_(["Refunded", "Partially Deducted"]),
        )
    ).count()

    total_refunded_amount = db.session.query(
        func.coalesce(func.sum(Payment.refund_amount), 0.0)
    ).filter(Payment.refund_amount > 0).scalar() or 0.0

    return {
        "total_transactions": total_transactions,
        "successful_count": successful_count,
        "failed_count": failed_count,
        "pending_count": pending_count,
        "total_rental_revenue": round(float(total_rental_revenue), 2),
        "total_deposits_collected": round(float(total_deposits_collected), 2),
        "deposits_held": round(float(deposits_held), 2),
        "refund_count": refund_count,
        "total_refunded_amount": round(float(total_refunded_amount), 2),
    }


@admin_bp.route("/dashboard")
@login_required
@admin_required
def dashboard():
    total_users = User.query.filter_by(is_demo=False).count()
    total_renters = User.query.filter_by(role="renter", is_demo=False).count()
    total_owners = User.query.filter_by(role="owner", is_demo=False).count()
    total_items = Item.query.count()
    active_items = Item.query.filter_by(is_available=True).count()
    total_bookings = Booking.query.count()
    pending_bookings = Booking.query.filter(Booking.status.in_(PAYMENT_PENDING_STATUSES)).count()
    pay_summary = _get_payment_summary()
    open_disputes = Dispute.query.filter(Dispute.status.in_(["Open", "Under Review"])).count()
    total_categories = Category.query.count()

    recent_users = User.query.filter_by(is_demo=False).order_by(User.created_at.desc()).limit(6).all()
    recent_disputes = Dispute.query.order_by(Dispute.created_at.desc()).limit(5).all()

    return render_template(
        "admin/dashboard.html",
        user=current_user,
        stats={
            "total_users": total_users,
            "total_renters": total_renters,
            "total_owners": total_owners,
            "total_items": total_items,
            "active_items": active_items,
            "total_bookings": total_bookings,
            "pending_bookings": pending_bookings,
            "total_payments": pay_summary["successful_count"],
            "total_revenue": pay_summary["total_rental_revenue"],
            **pay_summary,
            "open_disputes": open_disputes,
            "total_categories": total_categories
        },
        recent_users=recent_users,
        recent_disputes=recent_disputes
    )


@admin_bp.route("/users")
@login_required
@admin_required
def users_list():
    q = request.args.get("q", "").strip()
    query = User.query.filter_by(is_demo=False)
    if q:
        pat = f"%{q}%"
        query = query.filter(or_(User.username.ilike(pat), User.email.ilike(pat)))
    users = query.order_by(User.created_at.desc()).all()
    return render_template("admin/users.html", users=users, q=q)


@admin_bp.route("/users/toggle/<int:user_id>", methods=["POST"])
@login_required
@admin_required
def toggle_user(user_id):
    u = db.session.get(User, user_id)
    if not u:
        abort(404)
    if u.id == current_user.id:
        flash("You cannot deactivate your own admin account.", "warning")
        return redirect(url_for("admin.users_list"))

    u.is_active = not u.is_active
    db.session.commit()
    flash(f"User '{u.username}' {'activated' if u.is_active else 'deactivated'}.", "info")
    return redirect(url_for("admin.users_list"))


@admin_bp.route("/listings")
@login_required
@admin_required
def listings_list():
    items = Item.query.order_by(Item.created_at.desc()).all()
    return render_template("admin/listings.html", items=items)


@admin_bp.route("/listings/delete/<int:item_id>", methods=["POST"])
@login_required
@admin_required
def remove_listing(item_id):
    item = db.session.get(Item, item_id)
    if not item:
        abort(404)
    title = item.title
    db.session.delete(item)
    db.session.commit()
    flash(f"Removed listing '{title}'.", "info")
    return redirect(url_for("admin.listings_list"))


@admin_bp.route("/categories", methods=["GET", "POST"])
@login_required
@admin_required
def categories_list():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        icon = request.form.get("icon", "bi-box").strip()
        desc = request.form.get("description", "").strip()
        if not name:
            flash("Category name is required.", "warning")
            return redirect(url_for("admin.categories_list"))
        slug = re.sub(r'[^a-z0-9]+', '-', name.lower()).strip('-')
        if Category.query.filter_by(slug=slug).first():
            flash("Category already exists.", "warning")
            return redirect(url_for("admin.categories_list"))
        cat = Category(name=name, slug=slug, icon=icon or "bi-box", description=desc)
        db.session.add(cat)
        db.session.commit()
        flash(f"Added category '{name}'.", "success")
        return redirect(url_for("admin.categories_list"))

    categories = Category.query.order_by(Category.name.asc()).all()
    return render_template("admin/categories.html", categories=categories)


@admin_bp.route("/bookings")
@login_required
@admin_required
def bookings_list():
    bookings = Booking.query.order_by(Booking.created_at.desc()).all()
    return render_template("admin/bookings.html", bookings=bookings)


@admin_bp.route("/payments")
@login_required
@admin_required
def payments_list():
    status_filter = request.args.get("status", "All")
    query = Payment.query
    if status_filter != "All":
        query = query.filter_by(status=status_filter)
    payments = query.order_by(Payment.created_at.desc()).all()
    summary = _get_payment_summary()
    return render_template(
        "admin/payments.html",
        payments=payments,
        summary=summary,
        status_filter=status_filter,
    )


@admin_bp.route("/disputes")
@login_required
@admin_required
def disputes_list():
    disputes = Dispute.query.order_by(Dispute.created_at.desc()).all()
    return render_template("admin/disputes.html", disputes=disputes)


@admin_bp.route("/disputes/update/<int:dispute_id>", methods=["POST"])
@login_required
@admin_required
def update_dispute(dispute_id):
    dispute = db.session.get(Dispute, dispute_id)
    if not dispute:
        abort(404)
    status = request.form.get("status", "Under Review")
    notes = request.form.get("admin_notes", "").strip()
    if status in ["Open", "Under Review", "Resolved", "Rejected"]:
        dispute.status = status
    if notes:
        dispute.admin_notes = notes

    for uid in [dispute.reporter_id, dispute.against_user_id]:
        create_notification(
            user_id=uid,
            title=f"Dispute #DSP-{dispute.id} Updated",
            message=f"Admin updated dispute status to '{dispute.status}'.",
            category="dispute",
            link=url_for("notifications.index")
        )
    db.session.commit()
    flash(f"Dispute #DSP-{dispute.id} updated to {dispute.status}.", "success")
    return redirect(url_for("admin.disputes_list"))
