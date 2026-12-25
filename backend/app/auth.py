import base64
import hashlib
import hmac
import json
import os
from pathlib import Path
import secrets
from typing import Any
from fastapi import Depends, Header, HTTPException

from app.config import Settings, get_settings
from app.schemas.workspace import Role, UserSession


VALID_ROLES: set[str] = {"Admin", "Engineer", "Viewer"}
_FIREBASE_APP: Any | None = None
_DEMO_SIGNING_SECRET = (os.getenv("DEMO_AUTH_SECRET") or "").encode("utf-8") or secrets.token_bytes(32)


def _sign_demo_payload(b64_payload: str) -> str:
    digest = hmac.new(_DEMO_SIGNING_SECRET, b64_payload.encode("ascii"), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")


def _get_firebase_app(settings: Settings):
    """Initialize firebase_admin app once when Firebase credentials or project ID exist."""
    global _FIREBASE_APP
    if _FIREBASE_APP is not None:
        return _FIREBASE_APP

    import firebase_admin
    from firebase_admin import credentials

    if firebase_admin._apps:
        _FIREBASE_APP = firebase_admin.get_app()
        return _FIREBASE_APP

    cred = None
    raw_creds = (settings.firebase_credentials_json or "").strip()
    if raw_creds:
        if raw_creds.startswith("{"):
            cred = credentials.Certificate(json.loads(raw_creds))
        elif Path(raw_creds).exists():
            cred = credentials.Certificate(raw_creds)

    options = {"projectId": settings.firebase_project_id} if settings.firebase_project_id else None
    if cred is not None:
        _FIREBASE_APP = firebase_admin.initialize_app(cred, options=options)
    elif settings.firebase_project_id:
        _FIREBASE_APP = firebase_admin.initialize_app(options=options)
    else:
        return None
    return _FIREBASE_APP


def verify_firebase_id_token(token: str, settings: Settings) -> UserSession:
    """Verify Firebase JWT and extract RBAC role strictly from server-side custom claims."""
    app = _get_firebase_app(settings)
    if app is None:
        raise HTTPException(
            status_code=401,
            detail="Firebase Auth is not configured on the server.",
        )

    from firebase_admin import auth as fb_auth

    try:
        decoded: dict[str, Any] = fb_auth.verify_id_token(token, app=app)
    except Exception as exc:
        raise HTTPException(status_code=401, detail="Invalid Firebase ID token") from exc

    # Read role exclusively from custom claim set server-side (never client-supplied)
    claim_role = decoded.get("role")
    role: Role = claim_role if claim_role in VALID_ROLES else "Viewer"
    email = str(decoded.get("email") or "user@opscopilot.dev")
    name = str(decoded.get("name") or email.split("@")[0].replace(".", " ").title())
    parts = [p for p in name.split() if p]
    initials = "".join(p[0].upper() for p in parts[:2]) or "OC"

    return UserSession(
        uid=str(decoded["uid"]),
        name=name,
        email=email,
        initials=initials,
        role=role,
        auth_mode="firebase",
    )


def issue_demo_token(email: str, role: Role, name: str | None = None) -> tuple[str, UserSession]:
    """Create a deterministic HMAC-signed demo token when ALLOW_DEMO_AUTH=true."""
    display_name = name or email.split("@")[0].replace(".", " ").title()
    parts = [p for p in display_name.split() if p]
    initials = "".join(p[0].upper() for p in parts[:2]) or "OC"
    email_hash = hashlib.sha256(email.strip().lower().encode("utf-8")).hexdigest()[:8]
    user = UserSession(
        uid=f"demo-{role.lower()}-{email_hash}",
        name=display_name,
        email=email,
        initials=initials,
        role=role,
        auth_mode="demo",
    )
    payload = base64.urlsafe_b64encode(user.model_dump_json().encode("utf-8")).decode("ascii")
    sig = _sign_demo_payload(payload)
    return f"demo.{payload}.{sig}", user


def resolve_current_user(
    authorization: str | None = Header(default=None),
    settings: Settings = Depends(get_settings),
) -> UserSession:
    """Verify Authorization: Bearer <jwt> via Firebase Admin or optional demo mode."""
    if not authorization:
        if settings.allow_demo_auth and settings.app_env == "development":
            return UserSession(
                uid="demo-engineer",
                name="Alex Kim",
                email="alex@opscopilot.dev",
                initials="AK",
                role="Engineer",
                auth_mode="demo",
            )
        raise HTTPException(status_code=401, detail="Missing Authorization header")

    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise HTTPException(status_code=401, detail="Invalid Authorization header")

    if token.startswith("demo."):
        if not settings.allow_demo_auth:
            raise HTTPException(status_code=401, detail="Demo auth is disabled in this environment")
        try:
            _, b64_payload, provided_sig = token.split(".", 2)
            expected_sig = _sign_demo_payload(b64_payload)
            if not hmac.compare_digest(provided_sig, expected_sig):
                raise ValueError("Invalid demo token signature")
            raw = base64.urlsafe_b64decode(b64_payload.encode("ascii")).decode("utf-8")
            data = json.loads(raw)
            role = data.get("role", "Engineer")
            if role not in VALID_ROLES:
                role = "Viewer"
            data["role"] = role
            return UserSession.model_validate(data)
        except Exception as exc:
            raise HTTPException(status_code=401, detail="Invalid demo token") from exc

    return verify_firebase_id_token(token, settings)
