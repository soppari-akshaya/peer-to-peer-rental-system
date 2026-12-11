from flask_wtf import FlaskForm
from flask_wtf.file import MultipleFileField, FileAllowed
from wtforms import StringField, TextAreaField, FloatField, SelectField, BooleanField, SubmitField, DateField
from wtforms.validators import DataRequired, Length, NumberRange, Optional


class ItemForm(FlaskForm):
    title = StringField(
        "Item Name",
        validators=[DataRequired(message="Item name is required."), Length(min=3, max=150)]
    )
    category_id = SelectField(
        "Category",
        coerce=int,
        validators=[DataRequired(message="Please select a category.")]
    )
    brand = StringField(
        "Brand / Make",
        validators=[Optional(), Length(max=100)]
    )
    condition = SelectField(
        "Condition",
        choices=[
            ("Brand New", "Brand New"),
            ("Like New", "Like New"),
            ("Good", "Good"),
            ("Fair", "Fair")
        ],
        validators=[DataRequired()]
    )
    description = TextAreaField(
        "Item Description",
        validators=[DataRequired(message="Description is required."), Length(min=15, max=3000)]
    )
    specifications = TextAreaField(
        "Specifications & Inclusions (one per line)",
        validators=[Optional(), Length(max=2000)]
    )
    daily_price = FloatField(
        "Daily Rental Price (₹)",
        validators=[DataRequired(message="Daily price is required."), NumberRange(min=1.0, message="Price must be at least ₹1.")]
    )
    weekly_price = FloatField(
        "Weekly Rental Price (₹)",
        validators=[Optional(), NumberRange(min=1.0)]
    )
    monthly_price = FloatField(
        "Monthly Rental Price (₹)",
        validators=[Optional(), NumberRange(min=1.0)]
    )
    security_deposit = FloatField(
        "Refundable Security Deposit (₹)",
        default=0.0,
        validators=[Optional(), NumberRange(min=0.0)]
    )
    location = StringField(
        "Locality / Area & PIN Code",
        validators=[DataRequired(message="Location is required."), Length(max=150)]
    )
    city = StringField(
        "City & State",
        default="Hyderabad, Telangana",
        validators=[DataRequired(message="City is required."), Length(max=100)]
    )
    images = MultipleFileField(
        "Upload Product Images (JPG, PNG, WebP)",
        validators=[FileAllowed(["jpg", "jpeg", "png", "webp"], "Images only (.jpg, .jpeg, .png, .webp)!")]
    )
    is_available = BooleanField("Active & Available for Rent", default=True)
    block_start_date = DateField("Optional Blocked Start Date", validators=[Optional()])
    block_end_date = DateField("Optional Blocked End Date", validators=[Optional()])
    submit = SubmitField("Save Rental Listing")
