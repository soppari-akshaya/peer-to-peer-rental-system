from flask import render_template, redirect, url_for, flash, request, abort
from flask_login import login_required, current_user

from reviews import reviews_bp
from items.models import Item, Review
from bookings.models import Booking
from notifications.models import create_notification
from utils.decorators import owner_required
from extensions import db


@reviews_bp.route("/submit/<int:booking_id>", methods=["POST"])
@login_required
def submit_review(booking_id):
    booking = db.session.get(Booking, booking_id)
    if not booking:
        abort(404)

    if current_user.id not in [booking.renter_id, booking.owner_id]:
        abort(403)

    if booking.status != "Completed":
        flash("Reviews can only be submitted after a rental is completed.", "warning")
        return redirect(url_for("bookings.detail", booking_id=booking.id))

    existing = Review.query.filter_by(booking_id=booking.id, reviewer_id=current_user.id).first()
    if existing:
        flash("You have already submitted a review for this rental.", "info")
        return redirect(url_for("bookings.detail", booking_id=booking.id))

    rating = request.form.get("rating", type=int)
    comment = request.form.get("comment", "").strip()
    if not rating or rating < 1 or rating > 5:
        flash("Please choose a rating between 1 and 5.", "danger")
        return redirect(url_for("bookings.detail", booking_id=booking.id))

    is_renter_reviewing = (current_user.id == booking.renter_id)
    reviewee_id = booking.owner_id if is_renter_reviewing else booking.renter_id
    review_type = "renter_to_owner" if is_renter_reviewing else "owner_to_renter"

    review = Review(
        item_id=booking.item_id,
        reviewer_id=current_user.id,
        booking_id=booking.id,
        reviewee_id=reviewee_id,
        review_type=review_type,
        rating=rating,
        comment=comment
    )
    db.session.add(review)
    db.session.flush()

    # Recalculate item average rating if renter reviewed the item/owner
    if is_renter_reviewing:
        item = booking.item
        item_reviews = Review.query.filter(
            Review.item_id == item.id,
            Review.review_type.in_(["item", "renter_to_owner"])
        ).all()
        if item_reviews:
            item.review_count = len(item_reviews)
            item.rating = round(sum(r.rating for r in item_reviews) / len(item_reviews), 2)

    create_notification(
        user_id=reviewee_id,
        title="New Review Received",
        message=f"{current_user.username} left a {rating}-star review for '{booking.item.title}'.",
        category="review",
        link=url_for("bookings.detail", booking_id=booking.id)
    )
    db.session.commit()
    flash("Thank you! Your review has been published.", "success")
    return redirect(url_for("bookings.detail", booking_id=booking.id))


@reviews_bp.route("/owner")
@login_required
@owner_required
def owner_reviews():
    owner_item_ids = [i.id for i in Item.query.filter_by(owner_id=current_user.id).all()]
    reviews = Review.query.filter(
        Review.item_id.in_(owner_item_ids)
    ).order_by(Review.created_at.desc()).all() if owner_item_ids else []

    avg_rating = round(sum(r.rating for r in reviews) / len(reviews), 2) if reviews else 5.0
    return render_template("reviews/owner_reviews.html", reviews=reviews, avg_rating=avg_rating)
