import re
from flask_wtf import FlaskForm
from wtforms import StringField, PasswordField, SelectField, BooleanField, SubmitField
from wtforms.validators import (
    DataRequired,
    Email,
    Length,
    EqualTo,
    ValidationError,
    Regexp
)
from users.models import User


class RegistrationForm(FlaskForm):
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

    password = PasswordField(
        "Password",
        validators=[
            DataRequired(message="Password is required."),
            Length(min=8, message="Password must contain at least 8 characters.")
        ]
    )

    confirm_password = PasswordField(
        "Confirm Password",
        validators=[
            DataRequired(message="Please confirm your password."),
            EqualTo("password", message="Passwords do not match.")
        ]
    )

    role = SelectField(
        "Register As",
        choices=[
            ("renter", "Renter (I want to rent items)"),
            ("owner", "Owner (I want to list items for rent)")
        ],
        validators=[DataRequired(message="Please select a role.")]
    )

    terms_accepted = BooleanField(
        "I accept the Terms & Conditions and Privacy Policy",
        validators=[
            DataRequired(message="You must agree to the Terms & Conditions to register.")
        ]
    )

    submit = SubmitField("Create Account")

    def validate_email(self, field):
        email = field.data.strip().lower()
        if User.query.filter_by(email=email).first():
            raise ValidationError("An account with this email address already exists.")

    def validate_role(self, field):
        if field.data not in ["renter", "owner"]:
            raise ValidationError("Invalid role selected. Only Renter or Owner roles are permitted.")


class LoginForm(FlaskForm):
    email = StringField(
        "Email Address",
        validators=[
            DataRequired(message="Email address is required."),
            Email(message="Please enter a valid email address.")
        ]
    )

    password = PasswordField(
        "Password",
        validators=[
            DataRequired(message="Password is required.")
        ]
    )

    remember_me = BooleanField("Remember Me")

    submit = SubmitField("Login")


class ForgotPasswordForm(FlaskForm):
    email = StringField(
        "Email Address",
        validators=[
            DataRequired(message="Email address is required."),
            Email(message="Please enter a valid email address.")
        ]
    )

    submit = SubmitField("Send Reset Link")


class ResetPasswordForm(FlaskForm):
    password = PasswordField(
        "New Password",
        validators=[
            DataRequired(message="Password is required."),
            Length(min=8, message="Password must contain at least 8 characters.")
        ]
    )

    confirm_password = PasswordField(
        "Confirm New Password",
        validators=[
            DataRequired(message="Please confirm your password."),
            EqualTo("password", message="Passwords do not match.")
        ]
    )

    submit = SubmitField("Update Password")
