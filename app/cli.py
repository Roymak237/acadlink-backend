"""Small admin CLI.

Usage (from the backend folder, with the virtualenv active):
    python -m app.cli create-admin --email you@uni.edu --name "Your Name"
    python -m app.cli set-role --email someone@uni.edu --role admin
    python -m app.cli set-password --email someone@uni.edu
    python -m app.cli cleanup-uploads
"""

import argparse
import getpass
import sys

from sqlalchemy import select

from app.config import get_settings
from app.database import SessionLocal
from app.models import Role, User
from app.security import MAX_PASSWORD_BYTES, hash_password
from app.uploads import cleanup_orphan_uploads


def _read_password() -> str:
    while True:
        password = getpass.getpass("Password (min 8 chars): ")
        if len(password) < 8:
            print("Password must be at least 8 characters.")
            continue
        if len(password.encode("utf-8")) > MAX_PASSWORD_BYTES:
            print(f"Password must be at most {MAX_PASSWORD_BYTES} bytes.")
            continue
        if getpass.getpass("Repeat password: ") != password:
            print("Passwords don't match.")
            continue
        return password


def create_admin(email: str, name: str, password: str | None) -> int:
    email = email.strip().lower()
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == email))
        if user is not None:
            user.role = Role.admin
            db.commit()
            print(f"{email} already existed and is now an admin.")
            return 0
        db.add(User(email=email, name=name.strip(), password_hash=hash_password(password or _read_password()), role=Role.admin))
        db.commit()
    print(f"Created admin {email}.")
    return 0


def set_role(email: str, role: str) -> int:
    email = email.strip().lower()
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == email))
        if user is None:
            print(f"No user with email {email}.", file=sys.stderr)
            return 1
        user.role = Role(role)
        db.commit()
    print(f"{email} is now {role}.")
    return 0


def set_password(email: str, password: str | None = None) -> int:
    email = email.strip().lower()
    if password is not None:
        if len(password) < 8:
            print("Password must be at least 8 characters.", file=sys.stderr)
            return 1
        if len(password.encode("utf-8")) > MAX_PASSWORD_BYTES:
            print(f"Password must be at most {MAX_PASSWORD_BYTES} bytes.", file=sys.stderr)
            return 1
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == email))
        if user is None:
            print(f"No user with email {email}.", file=sys.stderr)
            return 1
        user.password_hash = hash_password(password if password is not None else _read_password())
        db.commit()
    print(f"Password updated for {email}.")
    return 0


def cleanup_uploads(grace_minutes: float | None = None) -> int:
    settings = get_settings()
    grace = settings.upload_orphan_grace_minutes if grace_minutes is None else grace_minutes
    with SessionLocal() as db:
        removed = cleanup_orphan_uploads(db, settings.upload_path, min_age_seconds=max(0, grace) * 60)
    print(f"Removed {len(removed)} orphan upload(s).")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    sub = parser.add_subparsers(dest="command", required=True)

    p_admin = sub.add_parser("create-admin", help="Create an admin account, or promote an existing one")
    p_admin.add_argument("--email", required=True)
    p_admin.add_argument("--name", default="Admin")
    p_admin.add_argument("--password", help="Skip the prompt (avoid on shared machines: it ends up in shell history)")

    p_role = sub.add_parser("set-role", help="Change a user's role")
    p_role.add_argument("--email", required=True)
    p_role.add_argument("--role", required=True, choices=[r.value for r in Role])

    p_pw = sub.add_parser("set-password", help="Reset a user's password")
    p_pw.add_argument("--email", required=True)
    p_pw.add_argument("--password", help="Skip the prompt (avoid on shared machines: it ends up in shell history)")

    p_clean = sub.add_parser("cleanup-uploads", help="Delete upload files that no note references")
    p_clean.add_argument(
        "--grace-minutes",
        type=float,
        default=None,
        help="Keep unreferenced files newer than this (default: UPLOAD_ORPHAN_GRACE_MINUTES)",
    )

    args = parser.parse_args(argv)
    if args.command == "create-admin":
        return create_admin(args.email, args.name, args.password)
    if args.command == "set-password":
        return set_password(args.email, args.password)
    if args.command == "cleanup-uploads":
        return cleanup_uploads(args.grace_minutes)
    return set_role(args.email, args.role)


if __name__ == "__main__":
    raise SystemExit(main())
