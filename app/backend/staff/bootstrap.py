"""Create an explicitly enabled test reviewer from environment configuration."""

import os

from app.security import check_pin

from .accounts import create_user

BOOTSTRAP_LOCK = 704620291


def bootstrap_test_reviewer(store, environment=None):
    environment = os.environ if environment is None else environment
    if environment.get("STAFF_TEST_ENABLED") != "1":
        return None
    username = environment.get("STAFF_TEST_USERNAME", "reviewer_test").strip().lower()
    password = environment.get("STAFF_TEST_PASSWORD", "")
    if not 12 <= len(password) <= 200:
        raise ValueError("STAFF_TEST_PASSWORD must contain 12..200 characters")
    with store.transaction():
        store.q("SELECT pg_advisory_xact_lock(?)", BOOTSTRAP_LOCK)
        rows = store.q("SELECT * FROM staff_users WHERE username=?", username)
        if rows:
            user = rows[0]
            if not user["active"] or user["role"] != "reviewer":
                raise ValueError(
                    "STAFF_TEST_USERNAME belongs to an inactive or non-reviewer account"
                )
            if not check_pin(password, user["password_salt"], user["password_hash"]):
                raise ValueError(
                    "STAFF_TEST_PASSWORD differs from the existing account; use a new STAFF_TEST_USERNAME"
                )
            return user["user_id"]
        return create_user(store, username, "Nhân viên kiểm thử", password, "reviewer")
