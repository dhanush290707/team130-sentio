"""Secure CLI utility to provision preconfigured coordinator/reviewer accounts.

Never logs or prints plaintext passwords or password hashes.

Examples:
    pipenv run python -m backend.services.provision_coordinators \
        --username coordinator1 --display-name "Wellbeing Coordinator" --role coordinator

    SENTIO_USER_PASSWORD='...' pipenv run python -m backend.services.provision_coordinators \
        --username reviewer1 --display-name "Event Reviewer" --role reviewer --password-env SENTIO_USER_PASSWORD
"""

from __future__ import annotations

import argparse
import getpass
import os
import sys

from backend.database import SessionLocal
from backend.services.auth_service import provision_coordinator_account


def main() -> None:
    parser = argparse.ArgumentParser(description="Provision Sentio coordinator/reviewer accounts.")
    parser.add_argument("--username", required=True, help="Unique login username.")
    parser.add_argument("--display-name", required=True, help="Display name for audit logs.")
    parser.add_argument(
        "--role",
        choices=["coordinator", "reviewer"],
        default="coordinator",
        help="Account role (coordinator or reviewer).",
    )
    parser.add_argument(
        "--password-env",
        default=None,
        help="Name of environment variable holding the password (avoids shell history).",
    )
    parser.add_argument(
        "--deactivate",
        action="store_true",
        help="Deactivate the account instead of creating/activating it.",
    )
    args = parser.parse_args()

    password: str | None = None
    if not args.deactivate:
        if args.password_env:
            password = os.getenv(args.password_env, "")
            if not password:
                print(f"Error: environment variable '{args.password_env}' is empty or unset.", file=sys.stderr)
                sys.exit(1)
        else:
            password = getpass.getpass(f"Enter password for {args.username} (min 8 chars): ")
            confirm = getpass.getpass("Confirm password: ")
            if password != confirm:
                print("Error: passwords do not match.", file=sys.stderr)
                sys.exit(1)

    db = SessionLocal()
    try:
        user = provision_coordinator_account(
            db,
            username=args.username,
            display_name=args.display_name,
            password=password,
            role=args.role,
            is_active=not args.deactivate,
        )
        state = "active" if user.is_active else "inactive"
        print(f"Provisioned user '{user.username}' (role={user.role}, status={state}).")
    finally:
        db.close()


if __name__ == "__main__":
    main()
