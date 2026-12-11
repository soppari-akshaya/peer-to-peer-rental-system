from flask import render_template, redirect, url_for, flash, abort
from flask_login import login_required, current_user

from notifications import notifications_bp
from notifications.models import Notification
from extensions import db


@notifications_bp.route("/")
@login_required
def index():
    notifications = Notification.query.filter_by(user_id=current_user.id).order_by(Notification.created_at.desc()).all()
    return render_template("notifications/index.html", notifications=notifications)


@notifications_bp.route("/read/<int:notif_id>", methods=["POST"])
@login_required
def mark_read(notif_id):
    notif = db.session.get(Notification, notif_id)
    if not notif or notif.user_id != current_user.id:
        abort(403)
    notif.is_read = True
    db.session.commit()
    return redirect(url_for("notifications.index"))


@notifications_bp.route("/read-all", methods=["POST"])
@login_required
def mark_all_read():
    Notification.query.filter_by(user_id=current_user.id, is_read=False).update({"is_read": True})
    db.session.commit()
    flash("All notifications marked as read.", "info")
    return redirect(url_for("notifications.index"))
