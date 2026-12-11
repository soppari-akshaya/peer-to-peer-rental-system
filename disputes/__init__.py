from flask import Blueprint

disputes_bp = Blueprint("disputes", __name__)

from disputes import routes
