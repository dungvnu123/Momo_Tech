"""Tài khoản nhân viên đội rủi ro: mỗi người 1 tài khoản + vai trò (xem < điều tra < duyệt < quản trị).

Mật khẩu băm scrypt + salt riêng. Mật khẩu chung THIENLA_PASSWORD vẫn đăng nhập được (người "doi-rui-ro", quản trị)
để demo/công cụ cũ chạy; vận hành thật nên dùng tài khoản riêng để audit biết ai đã làm gì.
"""

import secrets

from app import db
from app.security import check_pin, hash_pin

DEMO_STAFF = [("quantri", "Quản trị", "admin"), ("duyet", "Người duyệt", "reviewer"),
              ("dieutra", "Điều tra viên", "investigator"), ("xem", "Người xem", "viewer")]


def upsert(store, username, display_name, role, password):
    salt = secrets.token_bytes(16)
    store.run("INSERT INTO staff_users (username, display_name, role, pw_salt, pw_hash) VALUES (?,?,?,?,?) "
              "ON CONFLICT (username) DO UPDATE SET display_name=EXCLUDED.display_name, role=EXCLUDED.role, "
              "pw_salt=EXCLUDED.pw_salt, pw_hash=EXCLUDED.pw_hash, active=TRUE",
              username, display_name, role, salt, hash_pin(password, salt))


def seed_demo(store, password):
    """Bộ tài khoản demo (cùng mật khẩu đội rủi ro) — chỉ dùng cho dữ liệu mô phỏng."""
    for username, name, role in DEMO_STAFF:
        upsert(store, username, name, role, password)


def authenticate(store, username, password):
    if store is None or not db.has_table(store.db, "staff_users"):
        return None
    row = store.q("SELECT username, display_name, role, pw_salt, pw_hash FROM staff_users WHERE username=? AND active",
                  username.strip().lower())
    if not row or not check_pin(password, row[0]["pw_salt"], row[0]["pw_hash"]):
        return None
    return {"user": row[0]["username"], "role": row[0]["role"], "name": row[0]["display_name"]}


if __name__ == "__main__":   # tạo/đổi tài khoản: uv run python -m app.backend.staff <username> <vai-trò> "<Tên>"
    import getpass
    import os
    import sys
    from app.backend.store import Tools
    if len(sys.argv) != 4 or sys.argv[2] not in ("viewer", "investigator", "reviewer", "admin"):
        raise SystemExit("Dùng: python -m app.backend.staff <username> <viewer|investigator|reviewer|admin> \"<Tên hiển thị>\"")
    tools = Tools(os.environ.get("THIENLA_DB", "thienla.db"))
    upsert(tools, sys.argv[1].lower(), sys.argv[3], sys.argv[2], getpass.getpass("Mật khẩu: "))
    print("Đã lưu tài khoản", sys.argv[1].lower())
