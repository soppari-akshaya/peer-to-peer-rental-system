from datetime import date
from flask import render_template, request, redirect, url_for, flash, abort
from flask_login import current_user, login_required
from sqlalchemy import or_

from items import items_bp
from items.models import Item, Category, ItemImage, Review, Wishlist, AvailabilityBlock
from items.forms import ItemForm
from bookings.models import Booking, PAYMENT_PENDING_STATUSES
from utils.decorators import owner_required, renter_required
from utils.helpers import save_item_image
from extensions import db


@items_bp.route("/")
@items_bp.route("/browse")
@login_required
def index():
    q = request.args.get("q", "").strip()
    category_slug = request.args.get("category", "").strip()
    location = request.args.get("location", "").strip()
    condition = request.args.get("condition", "").strip()
    min_price = request.args.get("min_price", type=float)
    max_price = request.args.get("max_price", type=float)
    min_rating = request.args.get("min_rating", type=float)
    availability = request.args.get("availability", "available")
    sort = request.args.get("sort", "newest")
    page = request.args.get("page", 1, type=int)

    query = Item.query

    if availability == "available":
        query = query.filter(Item.is_available.is_(True))
    elif availability == "unavailable":
        query = query.filter(Item.is_available.is_(False))

    if q:
        search_pattern = f"%{q}%"
        query = query.filter(
            or_(
                Item.title.ilike(search_pattern),
                Item.description.ilike(search_pattern),
                Item.brand.ilike(search_pattern),
                Item.specifications.ilike(search_pattern)
            )
        )

    selected_category = None
    if category_slug and category_slug != "all":
        selected_category = Category.query.filter_by(slug=category_slug).first()
        if selected_category:
            query = query.filter(Item.category_id == selected_category.id)

    if location and location != "all":
        loc_pattern = f"%{location}%"
        query = query.filter(
            or_(
                Item.location.ilike(loc_pattern),
                Item.city.ilike(loc_pattern)
            )
        )

    if condition and condition != "all":
        query = query.filter(Item.condition == condition)

    if min_price is not None:
        query = query.filter(Item.daily_price >= min_price)
    if max_price is not None:
        query = query.filter(Item.daily_price <= max_price)

    if min_rating is not None:
        query = query.filter(Item.rating >= min_rating)

    if sort == "price_asc":
        query = query.order_by(Item.daily_price.asc())
    elif sort == "price_desc":
        query = query.order_by(Item.daily_price.desc())
    elif sort == "rating":
        query = query.order_by(Item.rating.desc(), Item.review_count.desc())
    else:
        query = query.order_by(Item.created_at.desc())

    items_paginated = query.paginate(page=page, per_page=12, error_out=False)

    categories = Category.query.order_by(Category.name.asc()).all()
    cities = db.session.query(Item.city).filter(Item.city.isnot(None)).distinct().all()
    base_cities = [
        "Hyderabad, Telangana",
        "Bengaluru, Karnataka",
        "Chennai, Tamil Nadu",
        "Mumbai, Maharashtra",
        "Pune, Maharashtra",
        "Delhi, NCR",
        "Vijayawada, Andhra Pradesh",
        "Visakhapatnam, Andhra Pradesh",
        "Warangal, Telangana"
    ]
    city_set = set(base_cities)
    for c in cities:
        if c[0]:
            city_set.add(c[0])
    city_list = ["Hyderabad, Telangana"] + sorted([c for c in city_set if c != "Hyderabad, Telangana"])

    hyderabad_localities = [
        "Madhapur", "Hitech City", "Gachibowli", "Kondapur", "Kukatpally",
        "Miyapur", "Ameerpet", "Banjara Hills", "Jubilee Hills", "Begumpet",
        "Manikonda", "Nallagandla", "Secunderabad", "Dilsukhnagar", "LB Nagar",
        "Uppal", "Tarnaka", "Mehdipatnam", "Kompally", "Financial District"
    ]

    wishlisted_ids = set()
    if current_user.is_renter:
        wishlisted_ids = {w.item_id for w in Wishlist.query.filter_by(user_id=current_user.id).all()}

    return render_template(
        "items/index.html",
        items=items_paginated.items,
        pagination=items_paginated,
        categories=categories,
        cities=city_list,
        hyderabad_localities=hyderabad_localities,
        selected_category=selected_category,
        wishlisted_ids=wishlisted_ids,
        current_filters={
            "q": q,
            "category": category_slug,
            "location": location,
            "condition": condition,
            "min_price": min_price,
            "max_price": max_price,
            "min_rating": min_rating,
            "availability": availability,
            "sort": sort
        }
    )


@items_bp.route("/<int:item_id>")
@login_required
def details(item_id):
    item = db.session.get(Item, item_id)
    if not item:
        abort(404)

    similar_items = Item.query.filter(
        Item.category_id == item.category_id,
        Item.id != item.id,
        Item.is_available.is_(True)
    ).limit(4).all()

    if len(similar_items) < 3:
        more_items = Item.query.filter(
            Item.id != item.id,
            Item.is_available.is_(True)
        ).limit(4 - len(similar_items)).all()
        similar_items.extend([i for i in more_items if i not in similar_items])

    reviews = item.reviews.order_by(Review.created_at.desc()).all()

    # Gather booked & owner-blocked date ranges for calendar
    today = date.today()
    booked_bookings = Booking.query.filter(
        Booking.item_id == item.id,
        Booking.status.in_([*PAYMENT_PENDING_STATUSES, "Confirmed", "Active"]),
        Booking.end_date >= today
    ).order_by(Booking.start_date.asc()).all()

    blocked_ranges = AvailabilityBlock.query.filter(
        AvailabilityBlock.item_id == item.id,
        AvailabilityBlock.end_date >= today
    ).order_by(AvailabilityBlock.start_date.asc()).all()

    unavailable_ranges = []
    for b in booked_bookings:
        unavailable_ranges.append({
            "start": b.start_date.strftime("%Y-%m-%d"),
            "end": b.end_date.strftime("%Y-%m-%d"),
            "label": "Booked"
        })
    for blk in blocked_ranges:
        unavailable_ranges.append({
            "start": blk.start_date.strftime("%Y-%m-%d"),
            "end": blk.end_date.strftime("%Y-%m-%d"),
            "label": blk.reason or "Unavailable"
        })

    is_wishlisted = False
    if current_user.is_renter:
        is_wishlisted = Wishlist.query.filter_by(user_id=current_user.id, item_id=item.id).first() is not None

    return render_template(
        "items/details.html",
        item=item,
        similar_items=similar_items,
        reviews=reviews,
        unavailable_ranges=unavailable_ranges,
        booked_bookings=booked_bookings,
        blocked_ranges=blocked_ranges,
        is_wishlisted=is_wishlisted
    )


@items_bp.route("/book/<int:item_id>", methods=["GET", "POST"])
@login_required
@renter_required
def book_item(item_id):
    """Redirect or render booking summary before submitting booking request."""
    item = db.session.get(Item, item_id)
    if not item:
        abort(404)

    if current_user.id == item.owner_id:
        flash("You cannot rent your own item listing.", "warning")
        return redirect(url_for("items.details", item_id=item_id))

    if not item.is_available:
        flash("This item is currently marked as unavailable for booking.", "warning")
        return redirect(url_for("items.details", item_id=item_id))

    start_date_str = request.form.get("start_date") or request.args.get("start_date")
    end_date_str = request.form.get("end_date") or request.args.get("end_date")

    if not start_date_str or not end_date_str:
        flash("Please select your rental start and end dates.", "info")
        return redirect(url_for("items.details", item_id=item_id))

    from datetime import datetime
    try:
        s_date = datetime.strptime(start_date_str, "%Y-%m-%d").date()
        e_date = datetime.strptime(end_date_str, "%Y-%m-%d").date()
    except ValueError:
        flash("Invalid date format selected.", "danger")
        return redirect(url_for("items.details", item_id=item_id))

    if s_date < date.today():
        flash("Start date cannot be in the past.", "warning")
        return redirect(url_for("items.details", item_id=item_id))

    if e_date < s_date:
        flash("End date must be on or after the start date.", "warning")
        return redirect(url_for("items.details", item_id=item_id))

    has_conflict, reason = Booking.has_date_conflict(item.id, s_date, e_date)
    if has_conflict:
        flash(reason, "danger")
        return redirect(url_for("items.details", item_id=item_id))

    from flask import current_app
    total_days = (e_date - s_date).days + 1
    rental_amount, pricing_tier = item.calculate_rental_price(total_days)
    fee_percent = float(current_app.config.get("PLATFORM_FEE_PERCENT", 0.0) or 0.0)
    platform_fee = round(rental_amount * (fee_percent / 100.0), 2) if fee_percent > 0 else 0.0
    total_payable = round(rental_amount + platform_fee + (item.security_deposit or 0.0), 2)

    return render_template(
        "items/booking_preview.html",
        item=item,
        start_date=start_date_str,
        end_date=end_date_str,
        total_days=total_days,
        rental_amount=rental_amount,
        platform_fee=platform_fee,
        pricing_tier=pricing_tier,
        total_payable=total_payable,
        user=current_user
    )


# ==============================
# OWNER LISTING MANAGEMENT (CRUD)
# ==============================

@items_bp.route("/owner/my-listings")
@login_required
@owner_required
def owner_listings():
    items = Item.query.filter_by(owner_id=current_user.id).order_by(Item.created_at.desc()).all()
    return render_template("owner/listings.html", items=items)


@items_bp.route("/owner/add", methods=["GET", "POST"])
@login_required
@owner_required
def create_item():
    form = ItemForm()
    categories = Category.query.order_by(Category.name.asc()).all()
    form.category_id.choices = [(c.id, c.name) for c in categories]

    if form.validate_on_submit():
        item = Item(
            owner_id=current_user.id,
            category_id=form.category_id.data,
            title=form.title.data.strip(),
            brand=form.brand.data.strip() if form.brand.data else None,
            condition=form.condition.data,
            description=form.description.data.strip(),
            specifications=form.specifications.data.strip() if form.specifications.data else None,
            daily_price=form.daily_price.data,
            weekly_price=form.weekly_price.data,
            monthly_price=form.monthly_price.data,
            security_deposit=form.security_deposit.data or 0.0,
            location=form.location.data.strip(),
            city=form.city.data.strip(),
            is_available=bool(form.is_available.data)
        )
        db.session.add(item)
        db.session.flush()

        # Process multiple uploaded images
        uploaded_files = request.files.getlist("images")
        saved_count = 0
        for idx, file_storage in enumerate(uploaded_files):
            if file_storage and file_storage.filename:
                filename = save_item_image(file_storage)
                if filename:
                    if saved_count == 0:
                        item.primary_image = filename
                    img = ItemImage(
                        item_id=item.id,
                        image_url=filename,
                        is_primary=(saved_count == 0),
                        caption=f"{item.title} Image {saved_count + 1}"
                    )
                    db.session.add(img)
                    saved_count += 1

        # Optional initial blocked dates
        if form.block_start_date.data and form.block_end_date.data:
            if form.block_end_date.data >= form.block_start_date.data:
                block = AvailabilityBlock(
                    item_id=item.id,
                    start_date=form.block_start_date.data,
                    end_date=form.block_end_date.data,
                    reason="Initial unavailable dates"
                )
                db.session.add(block)

        db.session.commit()
        flash(f"'{item.title}' has been published to the marketplace!", "success")
        return redirect(url_for("items.owner_listings"))

    return render_template("owner/item_form.html", form=form, is_edit=False, item=None)


@items_bp.route("/owner/edit/<int:item_id>", methods=["GET", "POST"])
@login_required
@owner_required
def edit_item(item_id):
    item = db.session.get(Item, item_id)
    if not item:
        abort(404)

    if item.owner_id != current_user.id:
        flash("You do not have permission to edit this listing.", "danger")
        return redirect(url_for("items.owner_listings"))

    form = ItemForm(obj=item)
    categories = Category.query.order_by(Category.name.asc()).all()
    form.category_id.choices = [(c.id, c.name) for c in categories]

    if form.validate_on_submit():
        item.category_id = form.category_id.data
        item.title = form.title.data.strip()
        item.brand = form.brand.data.strip() if form.brand.data else None
        item.condition = form.condition.data
        item.description = form.description.data.strip()
        item.specifications = form.specifications.data.strip() if form.specifications.data else None
        item.daily_price = form.daily_price.data
        item.weekly_price = form.weekly_price.data
        item.monthly_price = form.monthly_price.data
        item.security_deposit = form.security_deposit.data or 0.0
        item.location = form.location.data.strip()
        item.city = form.city.data.strip()
        item.is_available = bool(form.is_available.data)

        uploaded_files = request.files.getlist("images")
        for file_storage in uploaded_files:
            if file_storage and file_storage.filename:
                filename = save_item_image(file_storage)
                if filename:
                    if not item.primary_image:
                        item.primary_image = filename
                    img = ItemImage(
                        item_id=item.id,
                        image_url=filename,
                        is_primary=False,
                        caption=f"{item.title}"
                    )
                    db.session.add(img)

        db.session.commit()
        flash(f"Updated '{item.title}' successfully!", "success")
        return redirect(url_for("items.owner_listings"))

    return render_template("owner/item_form.html", form=form, is_edit=True, item=item)


@items_bp.route("/owner/toggle/<int:item_id>", methods=["POST"])
@login_required
@owner_required
def toggle_availability(item_id):
    item = db.session.get(Item, item_id)
    if not item:
        abort(404)

    if item.owner_id != current_user.id:
        flash("Unauthorized action.", "danger")
        return redirect(url_for("items.owner_listings"))

    item.is_available = not item.is_available
    db.session.commit()
    status_label = "activated" if item.is_available else "deactivated"
    flash(f"Listing '{item.title}' has been {status_label}.", "info")
    return redirect(url_for("items.owner_listings"))


@items_bp.route("/owner/delete/<int:item_id>", methods=["POST"])
@login_required
@owner_required
def delete_item(item_id):
    item = db.session.get(Item, item_id)
    if not item:
        abort(404)

    if item.owner_id != current_user.id:
        flash("You do not have permission to delete this listing.", "danger")
        return redirect(url_for("items.owner_listings"))

    active_bookings = Booking.query.filter(
        Booking.item_id == item.id,
        Booking.status.in_([*PAYMENT_PENDING_STATUSES, "Confirmed", "Active"])
    ).count()
    if active_bookings > 0:
        flash("Cannot delete listing while it has pending, confirmed, or active bookings. Deactivate it instead.", "warning")
        return redirect(url_for("items.owner_listings"))

    title = item.title
    db.session.delete(item)
    db.session.commit()
    flash(f"Listing '{title}' has been deleted.", "success")
    return redirect(url_for("items.owner_listings"))
