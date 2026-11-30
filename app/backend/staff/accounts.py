import secrets
import re
from uuid import uuid4

from fastapi import HTTPException

from app.security import check_pin, hash_pin


def create_user(store, username, display_name, password, role="reviewer"):
    username = username.lower().strip()
    if role not in {"viewer", "investigator", "reviewer", "admin"} or not 12 <= len(password) <= 200:
        raise ValueError(
            "Role must be viewer/investigator/reviewer/admin; password needs at least 12 characters"
        )
    if (
        not re.fullmatch(r"[a-z0-9_.-]{3,64}", username)
        or not 1 <= len(display_name.strip()) <= 100
    ):
        raise ValueError("Invalid staff name")
    salt = secrets.token_bytes(16)
    user_id = uuid4().hex
    store.run(
        "INSERT INTO staff_users(user_id,username,display_name,role,password_salt,password_hash) VALUES (?,?,?,?,?,?)",
        user_id,
        username.lower().strip(),
        display_name.strip(),
        role,
        salt,
        hash_pin(password, salt),
    )
    return user_id


def authenticate(store, username, password):
    rows = store.q("SELECT * FROM staff_users WHERE username=?", username.lower().strip())
    user = rows[0] if rows else None
    salt = user["password_salt"] if user else b"staff-dummy-salt!"
    digest = user["password_hash"] if user else b"\0" * 32
    matches = check_pin(password, salt, digest)
    if not matches or not user or not user["active"]:
        raise HTTPException(401, "Sai tài khoản hoặc mật khẩu nhân viên")
    return user


def public_user(user):
    return {key: user[key] for key in ("user_id", "username", "display_name", "role")}
