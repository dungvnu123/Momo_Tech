import argparse
import getpass
import os

from app.backend.events import ensure_schema
from app.backend.store import Tools
from .accounts import create_user


def main():
    parser = argparse.ArgumentParser(
        description="Create a named staff account; credentials are never printed"
    )
    parser.add_argument("username")
    parser.add_argument("--name", required=True)
    parser.add_argument("--role", choices=("viewer", "investigator", "reviewer", "admin"), default="reviewer")
    args = parser.parse_args()
    password = getpass.getpass("Password (at least 12 characters): ")
    if password != getpass.getpass("Confirm password: "):
        parser.error("Passwords do not match")
    store = Tools(os.environ.get("THIENLA_DB", "thienla.db"))
    try:
        if not ensure_schema(store):
            parser.error("Backend schema is unavailable")
        create_user(store, args.username, args.name, password, args.role)
        print("Staff account created")
    finally:
        store.db.close()


if __name__ == "__main__":
    main()
