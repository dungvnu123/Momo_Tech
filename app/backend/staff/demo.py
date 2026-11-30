from .accounts import create_user

DEMO_STAFF = [("quantri", "Quản trị", "admin"), ("duyet", "Người duyệt", "reviewer"),
              ("dieutra", "Điều tra viên", "investigator"), ("xem", "Người xem", "viewer")]


def seed_demo(store, password):
    for username, name, role in DEMO_STAFF:
        if not store.q("SELECT 1 FROM staff_users WHERE username=?", username):
            create_user(store, username, name, password, role)   # mật khẩu ≥ 12 ký tự (quy định của accounts)
