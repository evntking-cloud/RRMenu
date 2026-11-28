from __future__ import annotations

import hashlib
import io
import json
import os
import re
import secrets
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup
from flask import Flask, abort, jsonify, make_response, request, send_from_directory, session
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import text

ROOT = Path(__file__).resolve().parent
app = Flask(__name__, static_folder=None)
app.config.update(
    SECRET_KEY=os.environ.get("SECRET_KEY", secrets.token_urlsafe(48)),
    SQLALCHEMY_DATABASE_URI=os.environ.get("DATABASE_URL", f"sqlite:///{ROOT / 'menucalc-dev.sqlite3'}").replace("postgres://", "postgresql+psycopg://", 1).replace("postgresql://", "postgresql+psycopg://", 1),
    SQLALCHEMY_TRACK_MODIFICATIONS=False,
    SQLALCHEMY_ENGINE_OPTIONS={"pool_pre_ping": True, "pool_recycle": 300},
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.environ.get("COOKIE_SECURE", "true" if os.environ.get("RENDER") else "false") != "false",
    PERMANENT_SESSION_LIFETIME=60 * 60 * 10,
    MAX_CONTENT_LENGTH=12 * 1024 * 1024,
)
db = SQLAlchemy(app)
_LOGIN_FAILURES: dict[str, list[float]] = {}


class AppState(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    revision = db.Column(db.Integer, nullable=False, default=0)
    snapshot = db.Column(db.Text, nullable=False, default='{"app":"menu-ingredient-calculator","v":2,"data":{}}')
    updated_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))


class ServerSetting(db.Model):
    key = db.Column(db.String(80), primary_key=True)
    value = db.Column(db.Text, nullable=False)


class BackupRecord(db.Model):
    key = db.Column(db.String(100), primary_key=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    payload = db.Column(db.Text, nullable=False)


def utc_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def get_state() -> AppState:
    row = db.session.get(AppState, 1)
    if row is None:
        row = AppState(id=1, revision=0, snapshot=json.dumps({"app": "menu-ingredient-calculator", "v": 2, "data": {}}, ensure_ascii=False))
        db.session.add(row)
        db.session.commit()
    return row


def js_hash(value: str) -> str:
    return hashlib.sha256(("menu-calc|" + value).encode("utf-8")).hexdigest()


def js_pw_hash(password: str, salt: str) -> str:
    h = hashlib.sha256((salt + "|" + password).encode("utf-8")).hexdigest()
    for _ in range(1000):
        h = hashlib.sha256((h + "|" + salt).encode("utf-8")).hexdigest()
    return h


def verify_user(uid: str, password: str, state: dict) -> dict | None:
    data = state.get("data") or {}
    users = data.get("users") or []
    # Existing app's default first-run account. Change it immediately after first login.
    initial_uid = os.environ.get("APP_ADMIN_USER", "admin").strip().lower()
    initial_password = os.environ.get("APP_ADMIN_PASSWORD", "")
    if not users and initial_password and uid.strip().lower() == initial_uid and secrets.compare_digest(password, initial_password):
        return {"id": "cloud-initial-admin", "uid": initial_uid, "name": "অ্যাডমিন", "role": "admin", "active": True}
    for user in users:
        if not user.get("active", True):
            continue
        if user.get("uid"):
            if user["uid"].strip().lower() != uid.strip().lower():
                continue
            if user.get("salt") and user.get("hash"):
                if secrets.compare_digest(js_pw_hash(password, user["salt"]), user["hash"]):
                    return user
            legacy = user.get("legacy") or {}
            # Migrate accounts written by the previous standalone release.
            if legacy and secrets.compare_digest(js_hash("id|" + uid.strip().lower()), legacy.get("uid", "")) and secrets.compare_digest(js_hash(password), legacy.get("pw", "")):
                return user
        else:
            legacy = user.get("legacy") or {}
            if legacy and secrets.compare_digest(js_hash("id|" + uid.strip().lower()), legacy.get("uid", "")) and secrets.compare_digest(js_hash(password), legacy.get("pw", "")):
                return user
    return None


def authenticated() -> bool:
    return bool(session.get("mic_uid"))


def require_login():
    if not authenticated():
        return jsonify({"error": "login_required", "message": "সেশন শেষ হয়েছে। আবার লগইন করুন।"}), 401
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        origin = request.headers.get("Origin")
        if origin and urlparse(origin).netloc != request.host:
            return jsonify({"error": "bad_origin"}), 403
        expected = str(session.get("csrf", ""))
        supplied = str(request.headers.get("X-CSRF-Token", ""))
        if not expected or not secrets.compare_digest(expected, supplied):
            return jsonify({"error": "csrf", "message": "নিরাপত্তার জন্য অনুরোধটি গ্রহণ করা হয়নি। পেজ রিফ্রেশ করে আবার চেষ্টা করুন।"}), 403
    return None


def current_role() -> str:
    state = get_state()
    data = json.loads(state.snapshot).get("data") or {}
    for user in data.get("users") or []:
        if (user.get("id") == session.get("mic_user_id") or (user.get("uid") or "").lower() == str(session.get("mic_uid", "")).lower()) and user.get("active", True):
            return user.get("role", "custom")
    return "admin" if session.get("mic_initial_admin") else "custom"


def is_admin() -> bool:
    return current_role() == "admin"


def current_permissions() -> set[str]:
    if is_admin():
        return {"admin", "book", "bookDel", "prices", "sell", "recipes", "party", "backup", "settings", "logs"}
    state = get_state()
    data = json.loads(state.snapshot).get("data") or {}
    for user in data.get("users") or []:
        if (user.get("id") == session.get("mic_user_id") or (user.get("uid") or "").lower() == str(session.get("mic_uid", "")).lower()) and user.get("active", True):
            return set(user.get("perms") or [])
    return set()


def require_admin():
    login_error = require_login()
    if login_error:
        return login_error
    if not is_admin():
        return jsonify({"error": "admin_required", "message": "এই কাজটি শুধু অ্যাডমিন করতে পারবেন।"}), 403
    return None


def require_permission(permission: str):
    login_error = require_login()
    if login_error:
        return login_error
    if permission not in current_permissions() and "admin" not in current_permissions():
        return jsonify({"error": "permission_denied", "message": "আপনার অ্যাকাউন্টে এই কাজের অনুমতি নেই।"}), 403
    return None


def write_backup(snapshot: dict, daily: bool = True) -> None:
    """Keep backups in PostgreSQL so the free web host's ephemeral disk is never authoritative."""
    try:
        payload = json.dumps(snapshot, ensure_ascii=False, separators=(",", ":"))
        now = datetime.now(timezone.utc)
        keys = ["latest"]
        if daily:
            keys.append("daily-" + now.strftime("%Y-%m-%d"))
        for key in keys:
            row = db.session.get(BackupRecord, key) or BackupRecord(key=key, created_at=now, payload=payload)
            row.created_at = now
            row.payload = payload
            db.session.add(row)
        db.session.commit()
        daily_rows = BackupRecord.query.filter(BackupRecord.key.like("daily-%")).order_by(BackupRecord.key.desc()).all()
        for old in daily_rows[120:]:
            db.session.delete(old)
        manual_rows = BackupRecord.query.filter(BackupRecord.key.like("menucalc-manual-%")).order_by(BackupRecord.created_at.desc()).all()
        for old in manual_rows[100:]:
            db.session.delete(old)
        db.session.commit()
    except Exception:
        db.session.rollback()
        app.logger.exception("Could not write database backup")


@app.after_request
def security_headers(response):
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "SAMEORIGIN"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/")
def index():
    html = (ROOT / "static" / "index.html").read_text(encoding="utf-8")
    marker = "</head>"
    html = html.replace(marker, '<script>window.MIC_CLOUD_MODE=true;</script>\n' + marker, 1)
    return make_response(html)


@app.get("/health")
def health():
    return jsonify({"ok": True, "service": "menu-ingredient-calculator", "time": utc_iso()})


@app.post("/api/login")
def api_login():
    body = request.get_json(silent=True) or {}
    uid = str(body.get("uid", "")).strip().lower()
    password = str(body.get("password", ""))
    if not uid or not password:
        return jsonify({"error": "credentials_required"}), 400
    ip = request.headers.get("X-Forwarded-For", request.remote_addr or "unknown").split(",")[0].strip()
    now = time.monotonic()
    attempts = [stamp for stamp in _LOGIN_FAILURES.get(ip, []) if now - stamp < 300]
    _LOGIN_FAILURES[ip] = attempts
    if len(attempts) >= 8:
        return jsonify({"error": "rate_limited", "message": "অনেকবার ভুল লগইন হয়েছে; ৫ মিনিট পর চেষ্টা করুন।"}), 429
    state = get_state()
    snapshot = json.loads(state.snapshot)
    user = verify_user(uid, password, snapshot)
    if not user:
        attempts.append(now)
        _LOGIN_FAILURES[ip] = attempts
        return jsonify({"error": "invalid_credentials", "message": "ইউজার ID বা পাসওয়ার্ড সঠিক নয়।"}), 401
    _LOGIN_FAILURES.pop(ip, None)
    session.clear()
    session.permanent = True
    session["mic_uid"] = (user.get("uid") or uid).lower()
    session["mic_user_id"] = user.get("id")
    session["mic_initial_admin"] = bool(user.get("role") == "admin")
    session["csrf"] = secrets.token_urlsafe(24)
    return jsonify({"ok": True, "uid": session["mic_uid"], "csrf": session["csrf"], "revision": state.revision, "snapshot": snapshot, "initial_admin": not bool((snapshot.get("data") or {}).get("users"))})


@app.post("/api/logout")
def api_logout():
    session.clear()
    return jsonify({"ok": True})


@app.get("/api/state")
def api_get_state():
    err = require_login()
    if err:
        return err
    row = get_state()
    return jsonify({"revision": row.revision, "snapshot": json.loads(row.snapshot), "updated_at": row.updated_at.isoformat()})


@app.put("/api/state")
def api_put_state():
    err = require_login()
    if err:
        return err
    body = request.get_json(silent=True) or {}
    try:
        base_revision = int(body.get("base_revision", -1))
    except (ValueError, TypeError):
        return jsonify({"error": "bad_revision"}), 400
    snapshot = body.get("snapshot")
    if not isinstance(snapshot, dict) or not isinstance(snapshot.get("data"), dict):
        return jsonify({"error": "bad_snapshot"}), 400
    if snapshot.get("app") != "menu-ingredient-calculator":
        return jsonify({"error": "wrong_app"}), 400
    row_before = get_state()
    old_data = (json.loads(row_before.snapshot).get("data") or {})
    new_data = snapshot.get("data") or {}
    perms = current_permissions()
    key_permission = {
        "users": "admin", "priceLocks": "admin", "settings": "settings",
        "prices": "prices", "log": "prices", "sell": "sell",
        "customIng": "recipes", "customMenu": "recipes", "recipeOv": "recipes",
        "customParty": "party", "bookings": "book",
    }
    for key in set(old_data) | set(new_data):
        if old_data.get(key) == new_data.get(key):
            continue
        needed = key_permission.get(key)
        if key == "settings":
            changed_fields = {k for k in set(old_data.get(key) or {}) | set(new_data.get(key) or {}) if (old_data.get(key) or {}).get(k) != (new_data.get(key) or {}).get(k)}
            needed = "prices" if changed_fields and changed_fields <= {"lastPrice"} else "settings"
        if key == "audit" and not perms and "admin" not in perms:
            return jsonify({"error": "permission_denied", "message": "অ্যাক্টিভিটি লগে লেখার অনুমতি নেই।"}), 403
        if needed and needed not in perms and "admin" not in perms:
            return jsonify({"error": "permission_denied", "message": "আপনার অ্যাকাউন্টে এই তথ্য বদলানোর অনুমতি নেই।"}), 403
        if key == "bookings" and "bookDel" not in perms and "admin" not in perms:
            old_ids = {str(b.get("id")) for b in old_data.get("bookings", []) if isinstance(b, dict)}
            new_ids = {str(b.get("id")) for b in new_data.get("bookings", []) if isinstance(b, dict)}
            if old_ids - new_ids:
                return jsonify({"error": "permission_denied", "message": "বুকিং মুছতে আলাদা অনুমতি দরকার।"}), 403
    raw = json.dumps(snapshot, ensure_ascii=False, separators=(",", ":"))
    # An optimistic revision check prevents one stale computer silently overwriting another.
    result = db.session.execute(text("UPDATE app_state SET snapshot=:snap, revision=revision+1, updated_at=:now WHERE id=1 AND revision=:rev"), {"snap": raw, "now": datetime.now(timezone.utc), "rev": base_revision})
    if result.rowcount != 1:
        db.session.rollback()
        row = get_state()
        return jsonify({"error": "revision_conflict", "revision": row.revision, "snapshot": json.loads(row.snapshot), "message": "অন্য কম্পিউটারে ডেটা বদলেছে। এই কপিটি আপলোড করা হয়নি; আগে সর্বশেষ ডেটা নিন।"}), 409
    db.session.commit()
    row = get_state()
    write_backup(snapshot)
    return jsonify({"ok": True, "revision": row.revision, "updated_at": row.updated_at.isoformat()})


@app.get("/api/backup-settings")
def backup_settings_get():
    err = require_admin()
    if err:
        return err
    count = BackupRecord.query.count()
    return jsonify({"server_backups": count, "storage": "PostgreSQL", "client_folder_picker": True})


@app.post("/api/backup")
def api_manual_backup():
    err = require_permission("backup")
    if err:
        return err
    row = get_state()
    snap = json.loads(row.snapshot)
    name = "menucalc-manual-" + datetime.now().strftime("%Y%m%d-%H%M%S") + ".json"
    payload = json.dumps(snap, ensure_ascii=False, indent=2)
    db.session.add(BackupRecord(key=name.removesuffix(".json"), created_at=datetime.now(timezone.utc), payload=payload))
    db.session.commit()
    write_backup(snap)
    response = make_response(payload)
    response.headers["Content-Type"] = "application/json; charset=utf-8"
    response.headers["Content-Disposition"] = f'attachment; filename="{name}"'
    return response


CHALDAL_CATEGORIES = {
    "rice": "https://chaldal.com/rices",
    "meat": "https://chaldal.com/meat-new",
}


def walk_for_product_arrays(value):
    if isinstance(value, dict):
        products = value.get("products")
        if isinstance(products, dict) and isinstance(products.get("items"), list):
            yield products["items"]
        for child in value.values():
            yield from walk_for_product_arrays(child)
    elif isinstance(value, list):
        for child in value:
            yield from walk_for_product_arrays(child)


def fetch_chaldal_products(url: str) -> list[dict]:
    response = requests.get(url, headers={"User-Agent": "Mozilla/5.0 (compatible; MenuCalcPriceReview/1.0)"}, timeout=18)
    response.raise_for_status()
    text_body = response.text
    marker = "window.__reactAsyncStatePacket="
    at = text_body.find(marker)
    if at < 0:
        raise ValueError("Chaldal listing structure was not found")
    decoder = json.JSONDecoder()
    packet, _ = decoder.raw_decode(text_body[at + len(marker):].lstrip())
    found = []
    seen = set()
    for items in walk_for_product_arrays(packet):
        for item in items:
            name = item.get("NameWithoutSubText") or item.get("Name")
            price_obj = item.get("DiscountedPrice") or item.get("Price") or {}
            price = (price_obj.get("Lo") or (item.get("Price") or {}).get("Lo"))
            pack = item.get("SubText") or ""
            if name and isinstance(price, (int, float)) and price > 0:
                key = (name, pack)
                if key in seen:
                    continue
                seen.add(key)
                found.append({"product": name, "pack": pack, "price_bdt": float(price), "url": url})
    return found


ALIASES = {
    "rice_bas": ("basmati",), "rice_chini": ("chinigura",), "rice_fine": ("miniket", "nazirshail"),
    "broiler": ("broiler chicken",), "beef": ("beef bone", "beef boneless", "beef meat"),
    "mutton": ("mutton",),
}


def per_unit_price(product: dict, unit: str) -> float | None:
    pack = product.get("pack", "").lower()
    m = re.search(r"([\d.]+)\s*(kg|kilogram|g|gm|gram|l|ltr|litre|ml)", pack)
    if not m:
        return None
    amount = float(m.group(1))
    measure = m.group(2)
    if measure in ("g", "gm", "gram"):
        amount /= 1000
    elif measure == "ml":
        amount /= 1000
    elif measure in ("l", "ltr", "litre"):
        pass
    # Recipe prices use BDT/kg or BDT/litre. Do not auto-convert counts or ambiguous packs.
    if unit == "কেজি" and measure in ("kg", "kilogram", "g", "gm", "gram") and amount > 0:
        return product["price_bdt"] / amount
    if unit == "লিটার" and measure in ("l", "ltr", "litre", "ml") and amount > 0:
        return product["price_bdt"] / amount
    return None


@app.post("/api/price-suggestions")
def api_price_suggestions():
    err = require_admin()
    if err:
        return err
    body = request.get_json(silent=True) or {}
    ingredients = body.get("ingredients") or []
    locks = body.get("locked") or {}
    try:
        products = []
        errors = []
        for category, url in CHALDAL_CATEGORIES.items():
            try:
                products.extend(fetch_chaldal_products(url))
            except Exception as exc:
                errors.append(f"{category}: {type(exc).__name__}")
        proposals = []
        for item in ingredients:
            code = str(item.get("code", ""))
            if locks.get(code) or not ALIASES.get(code):
                continue
            aliases = ALIASES[code]
            choices = []
            for product in products:
                pname = product["product"].lower()
                if any(alias in pname for alias in aliases):
                    rate = per_unit_price(product, str(item.get("unit", "")))
                    if rate:
                        choices.append({**product, "normalized_price": round(rate, 2)})
            if choices:
                # Pick the closest to current rate; user reviews every suggested change.
                current = float(item.get("current") or 0)
                choices.sort(key=lambda p: abs(p["normalized_price"] - current))
                best = choices[0]
                proposals.append({"code": code, "ingredient": item.get("name", code), "unit": item.get("unit", ""), "current": current, **best})
        return jsonify({"proposals": proposals, "source": "Chaldal", "checked_at": utc_iso(), "errors": errors,
                        "note": "এগুলো প্রস্তাবমাত্র। পণ্য/প্যাক সাইজ মিলিয়ে দেখে তারপর Save করুন; লক করা উপকরণ বাদ দেওয়া হয়েছে।"})
    except Exception as exc:
        app.logger.exception("Price scan failed")
        return jsonify({"error": "price_scan_failed", "message": str(exc)}), 502


@app.get("/static/<path:filename>")
def static_files(filename):
    return send_from_directory(ROOT / "static", filename)


with app.app_context():
    db.create_all()
    get_state()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "5000")), debug=False)
