"""Tài khoản nhân viên demo (dữ liệu mô phỏng) — cùng mật khẩu đội rủi ro, chỉ tạo khi build demo.

Vai trò theo app/backend/staff/accounts.py: viewer (xem) · reviewer (xác minh, đổi trạng thái vụ việc, duyệt chỉ báo) · admin.
"""

from .accounts import create_user

DEMO_STAFF = [("quantri", "Quản trị", "admin"), ("duyet", "Người duyệt", "reviewer"), ("xem", "Người xem", "viewer")]


def seed_demo(store, password):
    for username, name, role in DEMO_STAFF:
        if not store.q("SELECT 1 FROM staff_users WHERE username=?", username):
            create_user(store, username, name, password, role)   # mật khẩu ≥ 12 ký tự (quy định của accounts)
