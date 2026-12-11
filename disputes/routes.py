from flask import render_template, redirect, url_for, flash, request, abort
from flask_login import login_required, current_user
from sqlalchemy import or_

from disputes import disputes_bp
from disputes.models import Dispute
from bookings.models import Booking
from notifications.models import create_notification
from utils.decorators import renter_required, owner_required
from utils.helpers import save_dispute_evidence
from extensions import db


@disputes_bp.route("/renter")
@login_required
@renter_required
def renter_disputes():
    disputes = Dispute.query.filter(
        or_(Dispute.reporter_id == current_user.id, Dispute.against_user_id == current_user.id)
    ).order_by(Dispute.created_at.desc()).all()
    bookings = Booking.query.filter_by(renter_id=current_user.id).order_by(Booking.created_at.desc()).all()
    return render_template("disputes/renter_disputes.html", disputes=disputes, bookings=bookings)


@disputes_bp.route("/owner")
@login_required
@owner_required
def owner_disputes():
    disputes = Dispute.query.filter(
        or_(Dispute.reporter_id == current_user.id, Dispute.against_user_id == current_user.id)
    ).order_by(Dispute.created_at.desc()).all()
    bookings = Booking.query.filter_by(owner_id=current_user.id).order_by(Booking.created_at.desc()).all()
    return render_template("disputes/owner_disputes.html", disputes=disputes, bookings=bookings)


@disputes_bp.route("/create", methods=["GET", "POST"])
@login_required
def create_dispute():
    booking_id = request.args.get("booking_id", type=int) or request.form.get("booking_id", type=int)
    user_bookings = Booking.query.filter(
        or_(Booking.renter_id == current_user.id, Booking.owner_id == current_user.id)
    ).order_by(Booking.created_at.desc()).all()

    if request.method == "POST":
        booking = db.session.get(Booking, booking_id) if booking_id else None
        if not booking or current_user.id not in [booking.renter_id, booking.owner_id]:
            flash("Please select a valid booking you belong to.", "danger")
            return redirect(url_for("disputes.create_dispute"))

        category = request.form.get("category", "").strip()
        description = request.form.get("description", "").strip()
        if not category or len(description) < 10:
            flash("Please choose a category and provide at least 10 characters of description.", "warning")
            return redirect(url_for("disputes.create_dispute", booking_id=booking.id))

        evidence_file = request.files.get("evidence_image")
        evidence_path = None
        if evidence_file and evidence_file.filename:
            evidence_path = save_dispute_evidence(evidence_file)
            if not evidence_path:
                flash("Invalid evidence image format. Allowed: JPG, PNG, WebP.", "warning")
                return redirect(url_for("disputes.create_dispute", booking_id=booking.id))

        against_id = booking.owner_id if current_user.id == booking.renter_id else booking.renter_id
        dispute = Dispute(
            booking_id=booking.id,
            reporter_id=current_user.id,
            against_user_id=against_id,
            category=category,
            description=description,
            evidence_image=evidence_path,
            status="Open"
        )
        booking.status = "Disputed"
        db.session.add(dispute)

        create_notification(
            user_id=against_id,
            title="Dispute Raised",
            message=f"{current_user.username} opened a dispute ({category}) for booking #BK-{booking.id}.",
            category="dispute",
            link=url_for("disputes.owner_disputes" if against_id == booking.owner_id else "disputes.renter_disputes")
        )
        db.session.commit()
        flash("Dispute submitted! Platform admins and the other party have been notified.", "success")
        return redirect(url_for("disputes.renter_disputes" if current_user.is_renter else "disputes.owner_disputes"))

    return render_template("disputes/create.html", bookings=user_bookings, selected_booking_id=booking_id)


@disputes_bp.route("/respond/<int:dispute_id>", methods=["POST"])
@login_required
@owner_required
def respond_dispute(dispute_id):
    dispute = db.session.get(Dispute, dispute_id)
    if not dispute or current_user.id not in [dispute.reporter_id, dispute.against_user_id]:
        abort(403)

    response_text = request.form.get("owner_response", "").strip()
    if not response_text:
        flash("Please enter a response.", "warning")
        return redirect(url_for("disputes.owner_disputes"))

    dispute.owner_response = response_text
    if dispute.status == "Open":
        dispute.status = "Under Review"

    create_notification(
        user_id=dispute.reporter_id,
        title="Dispute Response Added",
        message=f"Owner responded to dispute #DSP-{dispute.id}.",
        category="dispute",
        link=url_for("disputes.renter_disputes")
    )
    db.session.commit()
    flash("Your response has been recorded.", "success")
    return redirect(url_for("disputes.owner_disputes"))
