from flask import render_template, redirect, url_for, flash, request, current_app, session, jsonify
from flask_login import login_user, logout_user, login_required, current_user
from itsdangerous import URLSafeTimedSerializer, SignatureExpired, BadSignature

from auth import auth_bp
from auth.forms import (
    RegistrationForm,
    LoginForm,
    ForgotPasswordForm,
    ResetPasswordForm
)
from auth.firebase_service import (
    get_firebase_web_config,
    is_firebase_admin_configured,
    verify_firebase_id_token,
)
from users.models import User
from extensions import db


def get_serializer():
    return URLSafeTimedSerializer(current_app.config["SECRET_KEY"])


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect(url_for(current_user.get_dashboard_url()))

    form = RegistrationForm()

    if form.validate_on_submit():
        email = form.email.data.strip().lower()

        # Extra safety check against admin registration
        role = form.role.data
        if role not in ["renter", "owner"]:
            flash("Invalid role selection.", "danger")
            return render_template("auth/register.html", form=form)

        user = User(
            username=form.username.data.strip(),
            email=email,
            phone_number=form.phone_number.data.strip(),
            role=role,
            is_active=True
        )
        user.set_password(form.password.data)

        db.session.add(user)
        db.session.commit()

        flash("Account created successfully! Please log in.", "success")
        return redirect(url_for("auth.login"))

    return render_template("auth/register.html", form=form)


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for(current_user.get_dashboard_url()))

    form = LoginForm()

    if form.validate_on_submit():
        email = form.email.data.strip().lower()
        user = User.query.filter_by(email=email).first()

        if user and user.is_demo:
            flash("Demonstration chat accounts cannot be used for login.", "warning")
            return render_template(
                "auth/login.html",
                form=form,
                firebase_config=get_firebase_web_config(),
                firebase_admin_ready=is_firebase_admin_configured(),
            )

        if user and user.check_password(form.password.data):
            if not user.is_active:
                flash("Your account has been deactivated. Please contact support.", "danger")
                return render_template(
                    "auth/login.html",
                    form=form,
                    firebase_config=get_firebase_web_config(),
                    firebase_admin_ready=is_firebase_admin_configured(),
                )

            remember = bool(form.remember_me.data)
            login_user(user, remember=remember)

            flash(f"Welcome back, {user.username}!", "success")

            # Check next parameter if safe
            next_page = request.args.get("next")
            if next_page and next_page.startswith("/") and not next_page.startswith("//"):
                return redirect(next_page)

            return redirect(url_for(user.get_dashboard_url()))

        flash("Invalid email or password. Please try again.", "danger")

    return render_template(
        "auth/login.html",
        form=form,
        firebase_config=get_firebase_web_config(),
        firebase_admin_ready=is_firebase_admin_configured(),
    )


@auth_bp.route("/firebase-login", methods=["POST"])
def firebase_login():
    """Verify Firebase ID token via Admin SDK and log in or prompt role for new Google users."""
    if current_user.is_authenticated:
        return jsonify({
            "success": True,
            "needs_role": False,
            "redirect_url": url_for(current_user.get_dashboard_url()),
        })

    data = request.get_json(silent=True) or {}
    id_token = (data.get("id_token") or "").strip()

    claims, err = verify_firebase_id_token(id_token)
    if err:
        err_lower = err.lower()
        is_config_err = any(
            phrase in err_lower
            for phrase in ("not configured", "not found", "invalid or malformed", "invalid or unreadable", "does not match")
        )
        status_code = 503 if is_config_err else 401
        return jsonify({"success": False, "error": err}), status_code

    uid = claims["uid"]
    email = claims["email"]

    # Match by Firebase UID first, then verified email to link existing local accounts safely
    user = User.query.filter_by(firebase_uid=uid).first()
    if not user:
        user = User.query.filter_by(email=email).first()

    if user:
        if user.is_demo:
            return jsonify({
                "success": False,
                "error": "Demonstration chat accounts cannot be used for login.",
            }), 403

        if not user.is_active:
            return jsonify({
                "success": False,
                "error": "Your account has been deactivated. Please contact support.",
            }), 403

        if user.firebase_uid and user.firebase_uid != uid:
            return jsonify({
                "success": False,
                "error": "This email is linked to a different Google account.",
            }), 403

        changed = False
        if not user.firebase_uid:
            user.firebase_uid = uid
            changed = True
        if not user.is_verified:
            user.is_verified = True
            changed = True
        if changed:
            db.session.commit()

        session.pop("pending_google_auth", None)
        login_user(user, remember=True)
        flash(f"Welcome back, {user.username}!", "success")
        return jsonify({
            "success": True,
            "needs_role": False,
            "role": user.role,
            "redirect_url": url_for(user.get_dashboard_url()),
        })

    # New Google user: check if a valid role was supplied or ask for role selection
    requested_role = (data.get("role") or "").strip().lower()
    if requested_role:
        if requested_role not in ["renter", "owner"]:
            return jsonify({
                "success": False,
                "error": "Invalid role selection. Please choose Renter or Owner.",
            }), 400

        new_user = User(
            username=claims["name"],
            email=email,
            role=requested_role,
            firebase_uid=uid,
            auth_provider=claims["provider"],
            password_hash=None,
            is_active=True,
            is_verified=True,
        )
        db.session.add(new_user)
        db.session.commit()
        session.pop("pending_google_auth", None)
        login_user(new_user, remember=True)
        flash(f"Welcome to RentEase, {new_user.username}!", "success")
        return jsonify({
            "success": True,
            "needs_role": False,
            "role": new_user.role,
            "redirect_url": url_for(new_user.get_dashboard_url()),
        })

    # Store verified Google identity in signed server session for first-time role selection
    session["pending_google_auth"] = {
        "uid": uid,
        "email": email,
        "name": claims["name"],
        "provider": claims["provider"],
    }
    return jsonify({
        "success": True,
        "needs_role": True,
        "email": email,
        "name": claims["name"],
        "complete_url": url_for("auth.google_complete_role"),
    })


@auth_bp.route("/google-complete-role", methods=["POST"])
def google_complete_role():
    """Complete registration for first-time verified Google users with Renter or Owner role."""
    if current_user.is_authenticated:
        return jsonify({
            "success": True,
            "redirect_url": url_for(current_user.get_dashboard_url()),
        })

    pending = session.get("pending_google_auth")
    if not pending or not pending.get("uid") or not pending.get("email"):
        return jsonify({
            "success": False,
            "error": "Google sign-in session expired. Please click Continue with Google again.",
        }), 400

    data = request.get_json(silent=True) or request.form
    role = (data.get("role") or "").strip().lower()
    if role not in ["renter", "owner"]:
        return jsonify({
            "success": False,
            "error": "Please select either Renter or Owner. Admin self-registration is not allowed.",
        }), 400

    # Duplicate safeguard
    existing = User.query.filter(
        (User.firebase_uid == pending["uid"]) | (User.email == pending["email"])
    ).first()
    if existing:
        if not existing.is_active:
            return jsonify({"success": False, "error": "Account is deactivated."}), 403
        if not existing.firebase_uid:
            existing.firebase_uid = pending["uid"]
            db.session.commit()
        session.pop("pending_google_auth", None)
        login_user(existing, remember=True)
        return jsonify({
            "success": True,
            "role": existing.role,
            "redirect_url": url_for(existing.get_dashboard_url()),
        })

    user = User(
        username=pending["name"],
        email=pending["email"],
        role=role,
        firebase_uid=pending["uid"],
        auth_provider=pending.get("provider", "google"),
        password_hash=None,
        is_active=True,
        is_verified=True,
    )
    db.session.add(user)
    db.session.commit()
    session.pop("pending_google_auth", None)
    login_user(user, remember=True)
    flash(f"Welcome to RentEase, {user.username}! Your {role.capitalize()} account is ready.", "success")
    return jsonify({
        "success": True,
        "role": user.role,
        "redirect_url": url_for(user.get_dashboard_url()),
    })


@auth_bp.route("/session-status", methods=["GET"])
def session_status():
    """Lightweight session revalidation endpoint used after browser Back/bfcache navigation."""
    return jsonify({"authenticated": bool(current_user.is_authenticated)})


@auth_bp.route("/logout", methods=["GET", "POST"])
def logout():
    uid = current_user.id if current_user.is_authenticated else None
    if uid:
        from chat.events import disconnect_user_sockets
        disconnect_user_sockets(uid)

    remember_cookie = current_app.config.get("REMEMBER_COOKIE_NAME", "remember_token")
    session.clear()
    logout_user()
    session.modified = True
    flash("You have been logged out successfully.", "info")

    response = redirect(url_for("auth.login"))
    response.delete_cookie(
        remember_cookie,
        path=current_app.config.get("REMEMBER_COOKIE_PATH", "/"),
        domain=current_app.config.get("REMEMBER_COOKIE_DOMAIN"),
        secure=bool(current_app.config.get("REMEMBER_COOKIE_SECURE", False)),
        httponly=bool(current_app.config.get("REMEMBER_COOKIE_HTTPONLY", True)),
        samesite=current_app.config.get("REMEMBER_COOKIE_SAMESITE", "Lax"),
    )
    response.delete_cookie(remember_cookie, path="/")
    return response


@auth_bp.route("/forgot-password", methods=["GET", "POST"])
def forgot_password():
    if current_user.is_authenticated:
        return redirect(url_for(current_user.get_dashboard_url()))

    form = ForgotPasswordForm()

    if form.validate_on_submit():
        email = form.email.data.strip().lower()
        user = User.query.filter_by(email=email).first()

        if user:
            s = get_serializer()
            token = s.dumps(user.email, salt="password-reset-salt")
            reset_url = url_for("auth.reset_password", token=token, _external=True)
            flash(
                f"Password reset instructions have been generated. (Demo reset link: <a href='{reset_url}' class='alert-link'>Click here to reset your password</a>)",
                "info"
            )
        else:
            flash(
                "If an account with that email exists, password reset instructions have been generated.",
                "info"
            )

        return render_template("auth/forgot_password.html", form=form, submitted=True)

    return render_template("auth/forgot_password.html", form=form, submitted=False)


@auth_bp.route("/reset-password/<token>", methods=["GET", "POST"])
def reset_password(token):
    if current_user.is_authenticated:
        return redirect(url_for(current_user.get_dashboard_url()))

    s = get_serializer()
    try:
        email = s.loads(token, salt="password-reset-salt", max_age=3600)
    except (SignatureExpired, BadSignature):
        flash("The password reset link is invalid or has expired.", "danger")
        return redirect(url_for("auth.forgot_password"))

    user = User.query.filter_by(email=email).first()
    if not user:
        flash("User not found.", "danger")
        return redirect(url_for("auth.forgot_password"))

    form = ResetPasswordForm()
    if form.validate_on_submit():
        user.set_password(form.password.data)
        db.session.commit()
        flash("Your password has been successfully updated! You can now log in.", "success")
        return redirect(url_for("auth.login"))

    return render_template("auth/reset_password.html", form=form)
