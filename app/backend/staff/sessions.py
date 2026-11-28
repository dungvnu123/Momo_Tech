import hashlib
import hmac
import re
import time

from fastapi import HTTPException

COOKIE = "tl_staff"
TTL = 8 * 3600


def revoke_session(request, store):
    try:
        user = current_user(request, store)
    except HTTPException:
        return
    store.run(
        "UPDATE staff_users SET session_version=session_version+1 WHERE user_id=?", user["user_id"]
    )


def make_session(user, secret):
    body = f"{user['user_id']}.{user['session_version']}.{int(time.time()) + TTL}"
    signature = hmac.new(secret, b"staff:" + body.encode(), hashlib.sha256).hexdigest()
    return body + "." + signature


def current_user(request, store, *, reviewer=False):
    token = request.cookies.get(COOKIE, "")
    if not re.fullmatch(r"[a-f0-9]{32}\.[0-9]{1,10}\.[0-9]{1,12}\.[a-f0-9]{64}", token):
        raise HTTPException(401, "Cần đăng nhập bằng tài khoản nhân viên")
    body, signature = token.rsplit(".", 1)
    expected = hmac.new(
        request.app.state.web_security.secret, b"staff:" + body.encode(), hashlib.sha256
    ).hexdigest()
    user_id, version, expires = body.split(".")
    if not hmac.compare_digest(signature, expected) or int(expires) <= time.time():
        raise HTTPException(401, "Phiên nhân viên đã hết hạn")
    rows = store.q(
        "SELECT * FROM staff_users WHERE user_id=? AND active=TRUE AND session_version=?",
        user_id,
        int(version),
    )
    if not rows:
        raise HTTPException(401, "Phiên nhân viên không còn hiệu lực")
    user = rows[0]
    if reviewer and user["role"] not in {"reviewer", "admin"}:
        raise HTTPException(403, "Tài khoản chỉ xem không được xác minh")
    return user
