import os
import uuid
from datetime import datetime, timedelta
from PIL import Image
from werkzeug.utils import secure_filename
from flask import current_app


def format_inr(amount, show_decimals=False):
    """
    Format a numeric amount in Indian Rupee (en-IN) grouping:
    e.g., 1500 -> ₹1,500, 12000 -> ₹12,000, 125000 -> ₹1,25,000.
    """
    if amount is None:
        return "₹0"
    try:
        val = float(amount)
    except (TypeError, ValueError):
        return "₹0"

    negative = val < 0
    val = abs(val)
    rounded = round(val, 2)

    has_fraction = abs(rounded - int(rounded)) > 1e-6
    if show_decimals or has_fraction:
        int_part, dec_part = f"{rounded:.2f}".split(".")
    else:
        int_part = str(int(round(val)))
        dec_part = None

    if len(int_part) > 3:
        last3 = int_part[-3:]
        rest = int_part[:-3]
        groups = []
        while len(rest) > 2:
            groups.insert(0, rest[-2:])
            rest = rest[:-2]
        if rest:
            groups.insert(0, rest)
        formatted_int = ",".join(groups) + "," + last3
    else:
        formatted_int = int_part

    prefix = "-₹" if negative else "₹"
    if dec_part is not None:
        return f"{prefix}{formatted_int}.{dec_part}"
    return f"{prefix}{formatted_int}"


def to_ist(dt):
    """Convert naive UTC datetime to IST (UTC + 5:30)."""
    if not dt or not isinstance(dt, datetime):
        return dt
    return dt + timedelta(hours=5, minutes=30)


def format_date_in(value):
    """Format date or datetime in DD/MM/YYYY format."""
    if not value:
        return "—"
    if isinstance(value, datetime):
        value = to_ist(value)
    return value.strftime("%d/%m/%Y")


def format_datetime_ist(value):
    """Format datetime in DD/MM/YYYY, hh:mm AM/PM IST format."""
    if not value:
        return "—"
    if isinstance(value, datetime):
        value = to_ist(value)
        return value.strftime("%d/%m/%Y, %I:%M %p IST")
    return value.strftime("%d/%m/%Y")


def allowed_file(filename, allowed_extensions=None):
    if not allowed_extensions:
        allowed_extensions = current_app.config.get("ALLOWED_IMAGE_EXTENSIONS", {"png", "jpg", "jpeg", "webp"})
    return "." in filename and filename.rsplit(".", 1)[1].lower() in allowed_extensions


def save_avatar_image(file_storage, old_filename=None):
    """
    Validates, crops/resizes, and saves an avatar image using Pillow.
    Returns the saved filename or None if invalid.
    """
    if not file_storage or not file_storage.filename:
        return None

    if not allowed_file(file_storage.filename):
        return None

    ext = file_storage.filename.rsplit(".", 1)[1].lower()
    if ext == "jpeg":
        ext = "jpg"
    unique_filename = f"avatar_{uuid.uuid4().hex[:12]}.{ext}"

    save_dir = current_app.config.get(
        "AVATARS_FOLDER",
        os.path.join(current_app.root_path, "static", "uploads", "avatars")
    )
    os.makedirs(save_dir, exist_ok=True)
    dest_path = os.path.join(save_dir, unique_filename)

    try:
        image = Image.open(file_storage)
        if ext in ["jpg", "jpeg"] and image.mode in ["RGBA", "P"]:
            image = image.convert("RGB")

        image.thumbnail((300, 300), Image.Resampling.LANCZOS)
        image.save(dest_path, optimize=True, quality=85)

        if old_filename and old_filename not in ["default_avatar.png", "default-avatar.png"]:
            old_path = os.path.join(save_dir, old_filename)
            if os.path.exists(old_path):
                try:
                    os.remove(old_path)
                except OSError:
                    pass

        return unique_filename
    except Exception as e:
        current_app.logger.error(f"Error processing avatar image: {e}")
        return None


def save_item_image(file_storage):
    """
    Validates, resizes (max 1200x1200), and saves a product image using Pillow.
    Returns the saved filename or None if invalid.
    """
    if not file_storage or not file_storage.filename:
        return None

    if not allowed_file(file_storage.filename):
        return None

    ext = file_storage.filename.rsplit(".", 1)[1].lower()
    if ext == "jpeg":
        ext = "jpg"
    unique_filename = f"item_{uuid.uuid4().hex[:12]}.{ext}"

    save_dir = current_app.config.get(
        "ITEMS_FOLDER",
        os.path.join(current_app.root_path, "static", "uploads", "items")
    )
    os.makedirs(save_dir, exist_ok=True)
    dest_path = os.path.join(save_dir, unique_filename)

    try:
        image = Image.open(file_storage)
        if ext in ["jpg", "jpeg"] and image.mode in ["RGBA", "P"]:
            image = image.convert("RGB")

        image.thumbnail((1200, 1200), Image.Resampling.LANCZOS)
        image.save(dest_path, optimize=True, quality=88)
        return unique_filename
    except Exception as e:
        current_app.logger.error(f"Error processing item image: {e}")
        return None


def save_dispute_evidence(file_storage):
    """Validates and saves dispute evidence image."""
    if not file_storage or not file_storage.filename:
        return None
    if not allowed_file(file_storage.filename):
        return None

    ext = file_storage.filename.rsplit(".", 1)[1].lower()
    if ext == "jpeg":
        ext = "jpg"
    unique_filename = f"dispute_{uuid.uuid4().hex[:12]}.{ext}"
    save_dir = current_app.config.get(
        "DISPUTES_FOLDER",
        os.path.join(current_app.root_path, "static", "uploads", "disputes")
    )
    os.makedirs(save_dir, exist_ok=True)
    dest_path = os.path.join(save_dir, unique_filename)
    try:
        image = Image.open(file_storage)
        if ext in ["jpg", "jpeg"] and image.mode in ["RGBA", "P"]:
            image = image.convert("RGB")
        image.thumbnail((1200, 1200), Image.Resampling.LANCZOS)
        image.save(dest_path, optimize=True, quality=85)
        return unique_filename
    except Exception as e:
        current_app.logger.error(f"Error processing dispute evidence: {e}")
        return None


def save_chat_attachment(file_storage):
    """Validates (extension + max 5 MB size + image integrity) and saves chat attachment."""
    if not file_storage or not file_storage.filename:
        return None, None

    allowed = current_app.config.get("ALLOWED_ATTACHMENT_EXTENSIONS", {"png", "jpg", "jpeg", "webp", "pdf", "txt"})
    if not allowed_file(file_storage.filename, allowed):
        return None, None

    # Enforce 5 MB max attachment limit safely
    max_bytes = 5 * 1024 * 1024
    stream = file_storage.stream
    pos = stream.tell()
    stream.seek(0, os.SEEK_END)
    size = stream.tell()
    stream.seek(pos)
    if size <= 0 or size > max_bytes:
        return None, None

    orig_name = secure_filename(file_storage.filename) or f"attachment.{file_storage.filename.rsplit('.', 1)[1].lower()}"
    ext = orig_name.rsplit(".", 1)[1].lower() if "." in orig_name else ""
    if ext not in allowed:
        return None, None
    unique_filename = f"chat_{uuid.uuid4().hex[:12]}.{ext}"
    save_dir = current_app.config.get(
        "CHAT_FOLDER",
        os.path.join(current_app.root_path, "static", "uploads", "chat")
    )
    os.makedirs(save_dir, exist_ok=True)
    dest_path = os.path.join(save_dir, unique_filename)

    try:
        if ext in {"png", "jpg", "jpeg", "webp"}:
            image = Image.open(file_storage)
            if ext in ["jpg", "jpeg"] and image.mode in ["RGBA", "P"]:
                image = image.convert("RGB")
            image.thumbnail((1200, 1200), Image.Resampling.LANCZOS)
            image.save(dest_path, optimize=True, quality=85)
        else:
            file_storage.save(dest_path)
        return unique_filename, orig_name
    except Exception as e:
        current_app.logger.error(f"Error saving chat attachment: {e}")
        return None, None
