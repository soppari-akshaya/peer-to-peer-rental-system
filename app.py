
from flask import Flask, render_template, redirect, url_for
from config import Config
from extensions import db, login_manager, socketio
from users.models import User
import os
from auth import auth_bp

def create_app():
    
    app = Flask(__name__)
    app.config.from_object(Config)

    os.makedirs(
        os.path.join(app.root_path, "instance"),
        exist_ok=True
    )

    db.init_app(app)

    login_manager.init_app(app)
    login_manager.login_view = "auth.login"

    # Load logged-in user from database
    @login_manager.user_loader
    def load_user(user_id):
        return db.session.get(User, int(user_id))

    socketio.init_app(app)
    app.register_blueprint(auth_bp, url_prefix="/auth")
    @app.route("/")
    def home():
        return redirect(url_for("auth.login"))

    with app.app_context():
        db.create_all()

    return app


app = create_app()

if __name__ == "__main__":
    socketio.run(
        app,
        debug=True,
        port=5000
    )
