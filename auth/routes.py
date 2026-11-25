
from flask import render_template, redirect, url_for, flash
from flask_login import login_user
from auth import auth_bp
from auth.forms import RegistrationForm, LoginForm
from users.models import User
from extensions import db


@auth_bp.route("/register", methods=["GET", "POST"])
def register():

    form = RegistrationForm()

    if form.validate_on_submit():

        email = form.email.data.strip().lower()

        existing_user = User.query.filter_by(email=email).first()

        if existing_user:
            flash(
                "An account with this email already exists.",
                "danger"
            )
            return render_template("auth/register.html", form=form)

        user = User(
            username=form.username.data.strip(),
            email=email,
            role=form.role.data
        )

        user.set_password(form.password.data)

        db.session.add(user)
        db.session.commit()

        flash(
            "Registration successful! Please log in.",
            "success"
        )

        return redirect(url_for("auth.login"))

    return render_template("auth/register.html", form=form)


@auth_bp.route("/login", methods=["GET", "POST"])
def login():

    form = LoginForm()

    if form.validate_on_submit():

        email = form.email.data.strip().lower()

        user = User.query.filter_by(email=email).first()

        if user and user.check_password(form.password.data):

            login_user(user)

            flash("Login successful!", "success")

            return redirect(url_for("home"))

        flash("Invalid email or password.", "danger")

    return render_template("auth/login.html", form=form)
