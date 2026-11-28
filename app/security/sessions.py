import hashlib
import hmac
import re
import time
from .config import SECRET, TTL, PASSWORD


ROLES = ("viewer", "investigator", "reviewer", "admin")   # quyền tăng dần
SHARED_USER = "doi-rui-ro"   # đăng nhập bằng mật khẩu chung (demo/chưa có tài khoản riêng) → quản trị
_TOKEN = re.compile(r"[0-9]{1,12}\.[a-z0-9_-]{1,40}\.(" + "|".join(ROLES) + r")\.[a-f0-9]{64}")


def make_token(*, secret=None, user=SHARED_USER, role="admin") -> str:
    """Phiên đội rủi ro: hạn.người.vai-trò.chữ-ký — chữ ký HMAC phủ cả người và vai trò (không sửa tay được)."""
    body = f"{int(time.time()) + TTL}.{user}.{role}"
    return body + "." + hmac.new(SECRET if secret is None else secret, body.encode(), hashlib.sha256).hexdigest()


def token_actor(tok: str | None, *, secret=None) -> dict | None:
    if not tok or not _TOKEN.fullmatch(tok):
        return None
    body, sig = tok.rsplit(".", 1)
    good = hmac.new(SECRET if secret is None else secret, body.encode(), hashlib.sha256).hexdigest()
    exp, user, role = body.split(".")
    if not hmac.compare_digest(sig, good) or int(exp) <= time.time():
        return None
    return {"user": user, "role": role}


def valid_token(tok: str | None, *, secret=None) -> bool:
    return token_actor(tok, secret=secret) is not None


def check_password(pw: str, *, password=None) -> bool:
    expected = PASSWORD if password is None else password
    return bool(expected) and hmac.compare_digest(pw.encode(), expected.encode())
