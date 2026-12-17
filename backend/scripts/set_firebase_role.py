"""Assign a server-side RBAC custom claim ('Admin' | 'Engineer' | 'Viewer') to a Firebase user.

Usage:
    python scripts/set_firebase_role.py --email alex@opscopilot.dev --role Admin
"""

import argparse
from app.auth import VALID_ROLES, _get_firebase_app
from app.config import get_settings


def main() -> None:
    parser = argparse.ArgumentParser(description="Set Firebase custom-claim RBAC role.")
    parser.add_argument("--email", required=True, help="User email address in Firebase Auth")
    parser.add_argument("--role", required=True, choices=sorted(VALID_ROLES))
    args = parser.parse_args()

    settings = get_settings()
    app = _get_firebase_app(settings)
    if app is None:
        raise SystemExit("Configure FIREBASE_PROJECT_ID / FIREBASE_CREDENTIALS_JSON in .env first.")

    from firebase_admin import auth

    user = auth.get_user_by_email(args.email, app=app)
    auth.set_custom_user_claims(user.uid, {"role": args.role}, app=app)
    print(f"Assigned role '{args.role}' to {args.email} (uid={user.uid})")


if __name__ == "__main__":
    main()
