from flask import Blueprint

items_bp = Blueprint("items", __name__)

from items import routes
