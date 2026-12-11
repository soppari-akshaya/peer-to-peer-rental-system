import base64
import json
import os
import threading
import firebase_admin
from firebase_admin import auth as firebase_auth, credentials
from flask import current_app


RENDER_DEFAULT_SECRET_PATH = "/etc/secrets/firebase-service-account.json"
LOCAL_DEFAULT_SECRET_PATH = os.path.join("instance", "firebase-service-account.json")
_FIREBASE_APP_NAME = "rentease_firebase"
_firebase_init_lock = threading.Lock()


REQUIRED_SERVICE_ACCOUNT_ENV_FIELDS = (
    ("type", "FIREBASE_TYPE", "service_account"),
    ("project_id", "FIREBASE_PROJECT_ID", None),
    ("private_key_id", "FIREBASE_PRIVATE_KEY_ID", None),
    ("private_key", "FIREBASE_PRIVATE_KEY", None),
    ("client_email", "FIREBASE_CLIENT_EMAIL", None),
    ("client_id", "FIREBASE_CLIENT_ID", None),
    ("auth_uri", "FIREBASE_AUTH_URI", "https://accounts.google.com/o/oauth2/auth"),
    ("token_uri", "FIREBASE_TOKEN_URI", "https://oauth2.googleapis.com/token"),
    ("auth_provider_x509_cert_url", "FIREBASE_AUTH_PROVIDER_X509_CERT_URL", "https://www.googleapis.com/oauth2/v1/certs"),
    ("client_x509_cert_url", "FIREBASE_CLIENT_X509_CERT_URL", None),
)


def get_firebase_web_config():
    """Return safe public Firebase Web SDK config if configured in environment/app config."""
    api_key = (current_app.config.get("FIREBASE_API_KEY") or "").strip()
    auth_domain = (current_app.config.get("FIREBASE_AUTH_DOMAIN") or "").strip()
    project_id = (current_app.config.get("FIREBASE_PROJECT_ID") or "").strip()
    if not api_key or not auth_domain or not project_id:
        return None
    if api_key.startswith("your_") or project_id.startswith("your-"):
        return None
    return {
        "apiKey": api_key,
        "authDomain": auth_domain,
        "projectId": project_id,
        "storageBucket": (current_app.config.get("FIREBASE_STORAGE_BUCKET") or "").strip(),
        "messagingSenderId": (current_app.config.get("FIREBASE_MESSAGING_SENDER_ID") or "").strip(),
        "appId": (current_app.config.get("FIREBASE_APP_ID") or "").strip(),
    }


def is_firebase_client_configured():
    return get_firebase_web_config() is not None


def _parse_service_account_json(raw_value):
    """Parse raw JSON or base64 service account JSON, validate required fields, and normalize key newlines."""
    text = raw_value.strip()
    if not text:
        raise ValueError("Service account JSON content is empty.")
    if not text.startswith("{"):
        decoded_bytes = base64.b64decode(text)
        text = decoded_bytes.decode("utf-8")
    data = json.loads(text)
    if not isinstance(data, dict):
        raise ValueError("Service account JSON must be a JSON object.")
    if data.get("type") and data.get("type") != "service_account":
        raise ValueError("Service account JSON 'type' must be 'service_account'.")
    for field in ("project_id", "private_key", "client_email"):
        if not (data.get(field) or "").strip():
            raise ValueError(f"Service account JSON is missing required field '{field}'.")
    if "\\n" in data["private_key"]:
        data["private_key"] = data["private_key"].replace("\\n", "\n")
    return data


def _validate_project_id_match(data):
    """Ensure the Admin service account project_id matches FIREBASE_PROJECT_ID when configured."""
    admin_project_id = (data.get("project_id") or "").strip()
    web_project_id = (current_app.config.get("FIREBASE_PROJECT_ID") or "").strip()
    if web_project_id and not web_project_id.startswith("your-") and admin_project_id != web_project_id:
        current_app.logger.error(
            f"Firebase project ID mismatch: Admin='{admin_project_id}' vs Web='{web_project_id}'."
        )
        return (
            "Firebase Admin SDK project ID does not match the configured Firebase Web SDK project ID."
        )
    return None


def build_service_account_from_env():
    """
    Build a complete Firebase service account dictionary from split environment variables.
    Returns (dict_or_None, missing_env_var_names). Never invents or uses placeholder credentials.
    """
    payload = {}
    missing = []
    for json_key, env_name, default_val in REQUIRED_SERVICE_ACCOUNT_ENV_FIELDS:
        raw = (current_app.config.get(env_name) or os.getenv(env_name) or "").strip()
        if not raw:
            if default_val is not None:
                raw = default_val
            else:
                missing.append(env_name)
                continue
        if json_key == "private_key":
            raw = raw.replace("\\n", "\n")
        payload[json_key] = raw

    if missing:
        return None, missing
    return payload, []


def ensure_service_account_file_from_env(target_path):
    """
    If target_path does not already contain a valid service account JSON,
    generate it ONLY when all required split environment variables are present.
    Returns (ok, error_message).
    """
    if os.path.isfile(target_path):
        try:
            with open(target_path, "r", encoding="utf-8") as fh:
                content = fh.read().strip()
            if content:
                _parse_service_account_json(content)
                return True, None  # Preserve existing valid credentials file
        except Exception:
            pass

    payload, missing = build_service_account_from_env()
    if not payload:
        return False, f"Missing required Firebase Admin environment variable(s): {', '.join(missing)}"

    os.makedirs(os.path.dirname(target_path), exist_ok=True)
    with open(target_path, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=2)
        fh.write("\n")
    return True, None


def _load_service_account_file(file_path, display_path):
    """Read, parse, and project-validate a Firebase service account JSON file safely."""
    try:
        with open(file_path, "r", encoding="utf-8") as fh:
            raw_content = fh.read().strip()
        if not raw_content:
            return None, f"Firebase service account file at '{display_path}' is empty."
        parsed = _parse_service_account_json(raw_content)
        proj_err = _validate_project_id_match(parsed)
        if proj_err:
            return None, proj_err
        return parsed, None
    except Exception as exc:
        current_app.logger.error(f"Invalid Firebase service account file at '{display_path}': {type(exc).__name__}")
        return None, f"Firebase service account JSON file at '{display_path}' is invalid or unreadable."


def _resolve_credentials_source():
    """
    Resolve Firebase Admin credentials securely without logging secret contents.
    Priority:
      1. FIREBASE_SERVICE_ACCOUNT_JSON / FIREBASE_CREDENTIALS_JSON (JSON string or base64 env var)
      2. Explicit FIREBASE_SERVICE_ACCOUNT_PATH / FIREBASE_CREDENTIALS_PATH override
      3. Default paths: Render (/etc/secrets/firebase-service-account.json), then local (instance/firebase-service-account.json)
      4. Split env vars if all required fields are provided
    Returns (kind, source, error_message).
    """
    creds_json = (
        current_app.config.get("FIREBASE_SERVICE_ACCOUNT_JSON")
        or current_app.config.get("FIREBASE_CREDENTIALS_JSON")
        or ""
    ).strip()
    if creds_json:
        try:
            parsed = _parse_service_account_json(creds_json)
            proj_err = _validate_project_id_match(parsed)
            if proj_err:
                return None, None, proj_err
            return "json", parsed, None
        except Exception as exc:
            current_app.logger.error(f"Invalid Firebase service account JSON configuration: {type(exc).__name__}")
            return None, None, "Firebase Admin service account JSON is invalid or malformed."

    explicit_path = (
        current_app.config.get("FIREBASE_SERVICE_ACCOUNT_PATH")
        or current_app.config.get("FIREBASE_CREDENTIALS_PATH")
        or ""
    ).strip()

    if explicit_path:
        abs_path = explicit_path if os.path.isabs(explicit_path) else os.path.join(current_app.root_path, explicit_path)
        if os.path.isfile(abs_path):
            parsed, err = _load_service_account_file(abs_path, explicit_path)
            if parsed:
                return "json", parsed, None
            # Only fall through to split env generation if the file was empty
            if "empty" not in (err or "").lower():
                return None, None, err

        payload, missing = build_service_account_from_env()
        if payload:
            proj_err = _validate_project_id_match(payload)
            if proj_err:
                return None, None, proj_err
            ok, gen_err = ensure_service_account_file_from_env(abs_path)
            if ok:
                return "json", payload, None
            return None, None, gen_err

        return (
            None,
            None,
            f"Firebase service account file not found or empty at '{explicit_path}'. "
            f"Verify FIREBASE_SERVICE_ACCOUNT_PATH or provide the service account JSON.",
        )

    # No explicit override: check Render Secret File first, then local instance path
    local_abs = os.path.join(current_app.root_path, LOCAL_DEFAULT_SECRET_PATH)
    for candidate_path, label in (
        (RENDER_DEFAULT_SECRET_PATH, RENDER_DEFAULT_SECRET_PATH),
        (local_abs, LOCAL_DEFAULT_SECRET_PATH),
    ):
        if os.path.isfile(candidate_path):
            parsed, err = _load_service_account_file(candidate_path, label)
            if parsed:
                return "json", parsed, None
            return None, None, err

    payload, missing = build_service_account_from_env()
    if payload:
        proj_err = _validate_project_id_match(payload)
        if proj_err:
            return None, None, proj_err
        return "json", payload, None

    return (
        None,
        None,
        "Firebase Admin SDK credentials are not configured on the server. "
        f"Expected '{LOCAL_DEFAULT_SECRET_PATH}' (local) or '{RENDER_DEFAULT_SECRET_PATH}' (Render), "
        "or FIREBASE_SERVICE_ACCOUNT_PATH.",
    )


def is_firebase_admin_configured():
    kind, _, _ = _resolve_credentials_source()
    return kind is not None


def get_firebase_admin_app():
    """Initialize and return the Firebase Admin app once (thread-safe, without logging secrets)."""
    if _FIREBASE_APP_NAME in firebase_admin._apps:
        return firebase_admin.get_app(_FIREBASE_APP_NAME)

    with _firebase_init_lock:
        if _FIREBASE_APP_NAME in firebase_admin._apps:
            return firebase_admin.get_app(_FIREBASE_APP_NAME)

        kind, source, err = _resolve_credentials_source()
        if not kind:
            if err:
                current_app.logger.warning(err)
            return None

        try:
            cred = credentials.Certificate(source)
            return firebase_admin.initialize_app(cred, name=_FIREBASE_APP_NAME)
        except ValueError:
            if _FIREBASE_APP_NAME in firebase_admin._apps:
                return firebase_admin.get_app(_FIREBASE_APP_NAME)
            current_app.logger.error("Failed to initialize Firebase Admin SDK: ValueError")
            return None
        except Exception as exc:
            current_app.logger.error(f"Failed to initialize Firebase Admin SDK: {type(exc).__name__}")
            return None


def verify_firebase_id_token(id_token):
    """
    Verify a Firebase ID token strictly on the backend using Firebase Admin SDK.
    Returns (decoded_claims_dict, error_message).
    """
    token = (id_token or "").strip()
    if not token:
        return None, "Missing Firebase authentication token."

    fb_app = get_firebase_admin_app()
    if not fb_app:
        _, _, cred_err = _resolve_credentials_source()
        return None, cred_err or "Firebase Admin SDK credentials are not configured on the server."

    try:
        decoded = firebase_auth.verify_id_token(token, app=fb_app)
    except Exception as exc:
        current_app.logger.warning(f"Firebase token verification failed: {type(exc).__name__}")
        return None, "Invalid or expired Google sign-in token. Please try again."

    uid = (decoded.get("uid") or decoded.get("sub") or "").strip()
    email = (decoded.get("email") or "").strip().lower()
    email_verified = decoded.get("email_verified", False)

    if not uid or not email:
        return None, "Google account did not return a verified email address."
    if not email_verified:
        return None, "Please verify your Google email address before signing in."

    name = (decoded.get("name") or email.split("@")[0]).strip()[:100]
    provider = (decoded.get("firebase") or {}).get("sign_in_provider") or "google"

    return {
        "uid": uid,
        "email": email,
        "name": name,
        "picture": decoded.get("picture"),
        "provider": "google" if "google" in provider else provider,
    }, None
