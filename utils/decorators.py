from functools import wraps
from flask import abort, flash, redirect, url_for
from flask_login import current_user


def role_required(*roles):
    """
    Decorator to restrict route access to specific user roles.
    Redirects unauthorized logged-in users to their corresponding dashboard.
    """
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            if not current_user.is_authenticated:
                return redirect(url_for("auth.login"))

            if not current_user.is_active:
                flash("Your account has been deactivated. Please contact support.", "danger")
                return redirect(url_for("auth.logout"))

            if current_user.role not in roles:
                flash("You do not have permission to access that page.", "warning")
                return redirect(url_for(current_user.get_dashboard_url()))

            return f(*args, **kwargs)
        return decorated_function
    return decorator


def renter_required(f):
    return role_required("renter")(f)


def owner_required(f):
    return role_required("owner")(f)


def admin_required(f):
    return role_required("admin")(f)
