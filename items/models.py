from datetime import datetime
from extensions import db
from utils.helpers import format_inr


class Category(db.Model):
    __tablename__ = "categories"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(80), unique=True, nullable=False)
    slug = db.Column(db.String(80), unique=True, nullable=False)
    icon = db.Column(db.String(50), nullable=True, default="bi-box")
    image_url = db.Column(db.String(500), nullable=True)
    description = db.Column(db.String(255), nullable=True)

    items = db.relationship("Item", backref="category_ref", lazy="dynamic")

    def __repr__(self):
        return f"<Category {self.name}>"


class Item(db.Model):
    __tablename__ = "items"

    id = db.Column(db.Integer, primary_key=True)
    owner_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    category_id = db.Column(db.Integer, db.ForeignKey("categories.id"), nullable=True, index=True)

    title = db.Column(db.String(150), nullable=False, index=True)
    description = db.Column(db.Text, nullable=False)
    brand = db.Column(db.String(100), nullable=True)
    condition = db.Column(db.String(50), default="Good")  # Brand New, Like New, Good, Fair
    specifications = db.Column(db.Text, nullable=True)

    # Rental pricing
    daily_price = db.Column(db.Float, nullable=False)
    weekly_price = db.Column(db.Float, nullable=True)
    monthly_price = db.Column(db.Float, nullable=True)
    security_deposit = db.Column(db.Float, default=0.0)

    # Location details
    location = db.Column(db.String(150), nullable=False)
    city = db.Column(db.String(100), nullable=True, index=True)

    # Visuals
    primary_image = db.Column(db.String(500), nullable=True)

    # Status flags
    is_available = db.Column(db.Boolean, default=True, index=True)
    is_featured = db.Column(db.Boolean, default=False, index=True)

    # Aggregated metrics
    rating = db.Column(db.Float, default=5.0)
    review_count = db.Column(db.Integer, default=0)

    created_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relationships
    owner = db.relationship("User", backref=db.backref("items", lazy="dynamic"))
    images = db.relationship("ItemImage", backref="item_ref", cascade="all, delete-orphan", lazy="dynamic")
    reviews = db.relationship("Review", backref="item_ref", cascade="all, delete-orphan", lazy="dynamic")
    availability_blocks = db.relationship("AvailabilityBlock", backref="item_ref", cascade="all, delete-orphan", lazy="dynamic")

    @property
    def formatted_daily_price(self):
        return format_inr(self.daily_price)

    @property
    def formatted_weekly_price(self):
        if self.weekly_price:
            return format_inr(self.weekly_price)
        return format_inr(self.daily_price * 6)

    @property
    def formatted_monthly_price(self):
        if self.monthly_price:
            return format_inr(self.monthly_price)
        return format_inr(self.daily_price * 22)

    def calculate_rental_price(self, total_days):
        """
        Calculate rental cost using daily, weekly, and monthly tiers on backend.
        Returns (rental_amount, pricing_tier_label).
        """
        if total_days <= 0:
            return 0.0, "0 days"

        standard_daily_total = round(total_days * self.daily_price, 2)

        if total_days >= 30 and self.monthly_price and self.monthly_price > 0:
            months = total_days // 30
            rem = total_days % 30
            weeks = rem // 7 if (self.weekly_price and self.weekly_price > 0) else 0
            days = rem % 7 if weeks > 0 else rem
            tiered = (months * self.monthly_price) + (weeks * (self.weekly_price or 0)) + (days * self.daily_price)
            return round(min(tiered, standard_daily_total), 2), "Monthly Rate Applied"

        if total_days >= 7 and self.weekly_price and self.weekly_price > 0:
            weeks = total_days // 7
            days = total_days % 7
            tiered = (weeks * self.weekly_price) + (days * self.daily_price)
            return round(min(tiered, standard_daily_total), 2), "Weekly Rate Applied"

        return standard_daily_total, "Daily Rate"

    @staticmethod
    def _normalize_image_url(path_or_url):
        if not path_or_url:
            return None
        if path_or_url.startswith("http://") or path_or_url.startswith("https://") or path_or_url.startswith("/"):
            return path_or_url
        return f"/static/uploads/items/{path_or_url}"

    def get_image(self):
        if self.primary_image:
            return self._normalize_image_url(self.primary_image)
        first_img = self.images.first()
        if first_img:
            return self._normalize_image_url(first_img.image_url)
        return "https://images.unsplash.com/photo-1584438784894-089d6a62b8fa?auto=format&fit=crop&w=800&q=80"

    def get_all_images(self):
        urls = []
        if self.primary_image:
            urls.append(self._normalize_image_url(self.primary_image))
        for img in self.images.all():
            norm = self._normalize_image_url(img.image_url)
            if norm and norm not in urls:
                urls.append(norm)
        if not urls:
            urls.append(self.get_image())
        return urls

    def __repr__(self):
        return f"<Item id={self.id} title='{self.title}' price={self.daily_price}>"


class ItemImage(db.Model):
    __tablename__ = "item_images"

    id = db.Column(db.Integer, primary_key=True)
    item_id = db.Column(db.Integer, db.ForeignKey("items.id"), nullable=False)
    image_url = db.Column(db.String(500), nullable=False)
    caption = db.Column(db.String(150), nullable=True)
    is_primary = db.Column(db.Boolean, default=False)


class AvailabilityBlock(db.Model):
    __tablename__ = "availability_blocks"

    id = db.Column(db.Integer, primary_key=True)
    item_id = db.Column(db.Integer, db.ForeignKey("items.id"), nullable=False, index=True)
    start_date = db.Column(db.Date, nullable=False)
    end_date = db.Column(db.Date, nullable=False)
    reason = db.Column(db.String(200), nullable=True, default="Owner blocked dates")
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def __repr__(self):
        return f"<AvailabilityBlock item={self.item_id} {self.start_date}..{self.end_date}>"


class Wishlist(db.Model):
    __tablename__ = "wishlists"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    item_id = db.Column(db.Integer, db.ForeignKey("items.id"), nullable=False, index=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    __table_args__ = (
        db.UniqueConstraint("user_id", "item_id", name="uq_wishlist_user_item"),
    )

    user = db.relationship("User", backref=db.backref("wishlist_entries", cascade="all, delete-orphan", lazy="dynamic"))
    item = db.relationship("Item", backref=db.backref("wishlisted_by", cascade="all, delete-orphan", lazy="dynamic"))


class Review(db.Model):
    __tablename__ = "reviews"

    id = db.Column(db.Integer, primary_key=True)
    item_id = db.Column(db.Integer, db.ForeignKey("items.id"), nullable=False, index=True)
    reviewer_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    booking_id = db.Column(db.Integer, db.ForeignKey("bookings.id"), nullable=True, index=True)
    reviewee_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True, index=True)
    review_type = db.Column(db.String(20), default="item")  # 'item', 'renter_to_owner', 'owner_to_renter'
    rating = db.Column(db.Integer, nullable=False, default=5)
    comment = db.Column(db.Text, nullable=True)
    is_demo = db.Column(db.Boolean, default=False)
    reviewer_location = db.Column(db.String(100), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    reviewer = db.relationship("User", foreign_keys=[reviewer_id], backref="reviews_given")
    reviewee = db.relationship("User", foreign_keys=[reviewee_id], backref="reviews_received")
