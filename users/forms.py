from flask_wtf import FlaskForm
from flask_wtf.file import FileField, FileAllowed
from wtforms import StringField, TextAreaField, PasswordField, SubmitField
from wtforms.validators import DataRequired, Email, Length, EqualTo, ValidationError, Regexp
from flask_login import current_user
from users.models import User


class ProfileUpdateForm(FlaskForm):
    username = StringField(
        "Full Name",
        validators=[
            DataRequired(message="Full name is required."),
            Length(min=2, max=100, message="Name must be between 2 and 100 characters.")
        ]
    )

    email = StringField(
        "Email Address",
        validators=[
            DataRequired(message="Email address is required."),
            Email(message="Please enter a valid email address.")
        ]
    )

    phone_number = StringField(
        "Phone Number",
        validators=[
            DataRequired(message="Phone number is required."),
            Regexp(r'^\+?[0-9\s\-()]{10,20}$', message="Enter a valid Indian mobile number (e.g. +91 98480 12345).")
        ]
    )

    location = StringField(
        "City / Location",
        validators=[Length(max=150, message="Location must be under 150 characters.")]
    )

    bio = TextAreaField(
        "About Me / Bio",
        validators=[Length(max=500, message="Bio must be under 500 characters.")]
    )

    avatar = FileField(
        "Profile Picture",
        validators=[FileAllowed(["jpg", "jpeg", "png", "webp"], "Images only (.jpg, .jpeg, .png, .webp)!")]
    )

    submit = SubmitField("Save Changes")

    def validate_email(self, field):
        email_clean = field.data.strip().lower()
        if email_clean != current_user.email:
            existing = User.query.filter_by(email=email_clean).first()
            if existing:
                raise ValidationError("This email is already in use by another account.")


class ChangePasswordForm(FlaskForm):
    current_password = PasswordField(
        "Current Password",
        validators=[DataRequired(message="Current password is required.")]
    )

    new_password = PasswordField(
        "New Password",
        validators=[
            DataRequired(message="New password is required."),
            Length(min=8, message="Password must contain at least 8 characters.")
        ]
    )

    confirm_new_password = PasswordField(
        "Confirm New Password",
        validators=[
            DataRequired(message="Please confirm your new password."),
            EqualTo("new_password", message="New passwords do not match.")
        ]
    )

    submit = SubmitField("Update Password")

    def validate_current_password(self, field):
        if not current_user.check_password(field.data):
            raise ValidationError("Current password is incorrect.")
