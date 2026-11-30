"""Tài khoản nhân viên demo (dữ liệu mô phỏng) — cùng mật khẩu đội rủi ro, chỉ tạo khi build demo.

Vai trò (staff/sessions.ROLES): viewer (xem) · investigator (chạy điều tra, xử lý việc AI, trạng thái vụ việc, gửi báo tin)
· reviewer (+ xác minh kết quả Agent, duyệt chỉ báo) · admin (+ audit).
"""

from .accounts import create_user

DEMO_STAFF = [("quantri", "Quản trị", "admin"), ("duyet", "Người duyệt", "reviewer"),
              ("dieutra", "Điều tra viên", "investigator"), ("xem", "Người xem", "viewer")]


def seed_demo(store, password):
    for username, name, role in DEMO_STAFF:
        if not store.q("SELECT 1 FROM staff_users WHERE username=?", username):
            create_user(store, username, name, password, role)   # mật khẩu ≥ 12 ký tự (quy định của accounts)
