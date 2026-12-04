"""CLI script to provision a WattWise administrator without hardcoded passwords."""

from __future__ import annotations

import argparse
import getpass
import sys

from database import User, create_admin_user, init_db


def create_admin_account(username: str, password: str, city: str = "Bengaluru") -> User:
    """Initialize database tables if needed and create an administrator account."""
    init_db()
    return create_admin_user(username=username, password=password, city=city)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Create a WattWise administrator account.")
    parser.add_argument("--username", help="Admin username (min 3 characters)")
    parser.add_argument("--city", default="Bengaluru", help="Admin city (default: Bengaluru)")
    args = parser.parse_args(argv)

    username = (args.username or input("Admin username: ")).strip()
    password = getpass.getpass("Admin password (min 8 chars): ")
    confirm = getpass.getpass("Confirm admin password: ")
    if password != confirm:
        print("Error: Passwords do not match.", file=sys.stderr)
        return 1

    try:
        user = create_admin_account(username=username, password=password, city=args.city)
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    print(f"Created admin user '{user.username}' (city={user.city}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
