"""Create an initial WattWise admin account via CLI (never uses a default password).

Usage:
    python -m scripts.create_admin --email admin@yourdomain.com
    echo "$ADMIN_PASSWORD" | python -m scripts.create_admin --email admin@yourdomain.com --password-stdin
"""

from __future__ import annotations

import argparse
import getpass
import re
import sys

from backend import db as backend_db
from backend.auth import hash_password
from backend.models import User
from backend.security import write_audit_log

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def validate_admin_password(password: str) -> str:
    """Enforce strong password rules for CLI admin provisioning."""
    if len(password) < 12:
        raise ValueError("Admin password must be at least 12 characters long.")
    has_lower = any(c.islower() for c in password)
    has_upper = any(c.isupper() for c in password)
    has_digit = any(c.isdigit() for c in password)
    if not (has_lower and has_upper and has_digit):
        raise ValueError("Admin password must contain uppercase, lowercase, and at least one digit.")
    return password


def provision_admin(*, email: str, password: str, lang: str = "en") -> int:
    norm_email = email.strip().lower()
    if not _EMAIL_RE.match(norm_email):
        raise ValueError("Invalid email address.")
    validate_admin_password(password)

    backend_db.init_db()
    db = backend_db.SessionLocal()
    try:
        user = db.query(User).filter(User.email == norm_email).first()
        if user is not None:
            user.role = "admin"
            user.password_hash = hash_password(password)
            user.is_active = True
            user.failed_attempts = 0
            user.locked_until = None
            action = "admin.cli_update"
        else:
            user = User(
                email=norm_email,
                password_hash=hash_password(password),
                role="admin",
                preferred_lang=lang if lang in {"en", "kn"} else "en",
                is_active=True,
            )
            db.add(user)
            db.flush()
            action = "admin.cli_create"

        write_audit_log(
            db,
            action=action,
            actor_user_id=user.id,
            target_type="users",
            target_id=str(user.id),
            ip_address="cli-local",
            details={"email": norm_email},
        )
        db.commit()
        return int(user.id)
    finally:
        db.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Create or promote a WattWise admin account securely.")
    parser.add_argument("--email", required=True, help="Admin email address")
    parser.add_argument("--lang", default="en", choices=["en", "kn"], help="Preferred UI language")
    parser.add_argument("--password-stdin", action="store_true", help="Read password from stdin (no prompt)")
    args = parser.parse_args(argv)

    if args.password_stdin:
        password = sys.stdin.readline().rstrip("\r\n")
    else:
        password = getpass.getpass("Enter strong admin password (min 12 chars, A-Z/a-z/0-9): ")
        confirm = getpass.getpass("Confirm admin password: ")
        if password != confirm:
            print("Error: Passwords do not match.", file=sys.stderr)
            return 1

    try:
        user_id = provision_admin(email=args.email, password=password, lang=args.lang)
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    print(f"Admin user provisioned successfully (id={user_id}, email={args.email.strip().lower()}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
