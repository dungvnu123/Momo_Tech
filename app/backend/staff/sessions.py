import hashlib
import hmac
import re
import time

from fastapi import HTTPException

COOKIE = "tl_staff"
TTL = 8 * 3600
ROLES = ("viewer", "investigator", "reviewer", "admin")   # quyền tăng dần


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
        raise HTTPException(403, "Tài khoản này không được xác minh (cần người duyệt / quản trị)")
    return user


def actor(request, store, min_role="viewer"):
    """Người đang thao tác, cho mọi lệnh GHI ngoài xác minh (xác minh luôn cần tài khoản người duyệt thật):
    tài khoản nhân viên nếu đã đăng nhập; không thì phiên mật khẩu chung đội rủi ro = "doi-rui-ro" (điều tra viên —
    chạy AI, xử lý việc, nhưng KHÔNG duyệt); chạy local không đặt mật khẩu = quản trị local. Thiếu quyền → 403."""
    try:
        user = current_user(request, store)
    except HTTPException as error:
        if error.status_code != 401:
            raise
        policy = request.app.state.web_security
        if not policy.password:
            user = {"user_id": "local", "username": "local", "role": "admin"}
        elif policy.valid_session(request) or policy.valid_service_key(request):
            user = {"user_id": "shared", "username": "doi-rui-ro", "role": "investigator"}
        else:
            raise
    if ROLES.index(user["role"]) < ROLES.index(min_role):
        raise HTTPException(403, f"Không đủ quyền (cần {min_role}, tài khoản đang là {user['role']})")
    return {"user_id": user["user_id"], "user": user["username"], "role": user["role"]}
