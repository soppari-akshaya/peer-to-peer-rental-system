import razorpay
from flask import current_app


def is_razorpay_enabled():
    """Return True if valid Razorpay Test (or enabled Live) credentials exist in config."""
    key_id = (current_app.config.get("RAZORPAY_KEY_ID") or "").strip()
    key_secret = (current_app.config.get("RAZORPAY_KEY_SECRET") or "").strip()
    if not key_id or not key_secret:
        return False
    if key_id == "your_razorpay_key_id" or key_secret == "your_razorpay_key_secret":
        return False
    if key_id.startswith("rzp_live_") and not current_app.config.get("RAZORPAY_LIVE_ENABLED", False):
        return False
    return True


def is_test_key():
    key_id = (current_app.config.get("RAZORPAY_KEY_ID") or "").strip()
    return key_id.startswith("rzp_test_")


def get_razorpay_client():
    """Instantiate official Razorpay Python SDK client."""
    key_id = (current_app.config.get("RAZORPAY_KEY_ID") or "").strip()
    key_secret = (current_app.config.get("RAZORPAY_KEY_SECRET") or "").strip()
    return razorpay.Client(auth=(key_id, key_secret))


def create_razorpay_order(amount_paise, receipt, notes=None):
    """Create a Razorpay order in INR paise via the official SDK."""
    client = get_razorpay_client()
    payload = {
        "amount": int(amount_paise),
        "currency": "INR",
        "receipt": str(receipt),
        "payment_capture": 1,
        "notes": notes or {}
    }
    return client.order.create(data=payload)


def verify_razorpay_signature(order_id, payment_id, signature):
    """Verify Razorpay signature using official SDK utility."""
    client = get_razorpay_client()
    try:
        client.utility.verify_payment_signature({
            "razorpay_order_id": order_id,
            "razorpay_payment_id": payment_id,
            "razorpay_signature": signature
        })
        return True, None
    except razorpay.errors.SignatureVerificationError as exc:
        return False, str(exc) or "Invalid Razorpay payment signature."
    except Exception as exc:
        return False, str(exc)


def refund_razorpay_payment(payment_id, amount_paise, notes=None):
    """Initiate a refund for a captured Razorpay payment via the official SDK."""
    client = get_razorpay_client()
    payload = {
        "amount": int(amount_paise),
        "notes": notes or {}
    }
    return client.payment.refund(payment_id, data=payload)
