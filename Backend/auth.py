import os
import re
import secrets
from flask import Blueprint, jsonify, request, session
from pymongo.errors import DuplicateKeyError
from werkzeug.security import check_password_hash, generate_password_hash
from db import get_db

PUBLIC = {
    "static", "home", "login_page", "app_page",
    "roles", "get_jobs", "auth.register", "auth.login", "auth.me", "auth.logout"
}
bp = Blueprint("auth", __name__)


def current_user():
    name = session.get("user")
    if not name:
        return None
    doc = get_db().users.find_one({"username": name}, {"_id": 0, "username": 1})
    return doc["username"] if doc else None


def get_user_syllabus_topics():
    user = current_user()
    db = get_db()
    if user:
        doc = db.syllabi.find_one({"username": user}, {"_id": 0, "topics": 1})
        if doc and isinstance(doc.get("topics"), list):
            return doc["topics"]
    default_doc = db.default_syllabus.find_one({"_id": "default"}, {"_id": 0, "topics": 1})
    return default_doc.get("topics", []) if default_doc else []


def save_user_syllabus_topics(topics):
    user = current_user()
    if not user:
        return
    get_db().syllabi.update_one(
        {"username": user},
        {"$set": {"username": user, "topics": topics}},
        upsert=True,
    )


def read_form():
    body = request.get_json(silent=True)
    body = body if isinstance(body, dict) else {}
    return str(body.get("username", "")).strip().lower(), str(body.get("password", ""))


@bp.post("/register")
def register():
    name, password = read_form()
    if not re.fullmatch(r"[a-z0-9_]{3,20}", name):
        return jsonify({"error": "Username: 3-20 letters, numbers or _"}), 400
    if not 6 <= len(password) <= 100:
        return jsonify({"error": "Password: at least 6 characters."}), 400
    try:
        get_db().users.insert_one({
            "username": name,
            "password_hash": generate_password_hash(password),
        })
    except DuplicateKeyError:
        return jsonify({"error": "That username is taken."}), 409
    session["user"] = name
    return jsonify({"user": name})


@bp.post("/login")
def login():
    name, password = read_form()
    user_doc = get_db().users.find_one({"username": name})
    if not user_doc or not check_password_hash(user_doc["password_hash"], password):
        return jsonify({"error": "Wrong username or password."}), 401
    session["user"] = name
    return jsonify({"user": name})


@bp.post("/logout")
def logout():
    session.clear()
    return jsonify({"user": None})


@bp.get("/me")
def me():
    return jsonify({"user": current_user()})


def setup(app):
    app.secret_key = os.getenv("SECRET_KEY") or secrets.token_hex(32)
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
    app.config["SESSION_COOKIE_SECURE"] = bool(os.getenv("RENDER"))
    app.register_blueprint(bp)

    @app.before_request
    def require_login():
        if request.endpoint and request.endpoint not in PUBLIC and not current_user():
            return jsonify({"error": "Please log in first."}), 401