import base64
import json
from fastapi import Header, HTTPException

from app.config import get_settings
from app.schemas.workspace import Role, UserSession


VALID_ROLES: set[str] = {"Admin", "Engineer", "Viewer"}


def issue_demo_token(email: str, role: Role, name: str | None = None) -> tuple[str, UserSession]:
    """Create a deterministic demo JWT-like token for local/demo workspace auth."""
    display_name = name or email.split("@")[0].replace(".", " ").title()
    parts = [p for p in display_name.split() if p]
    initials = "".join(p[0].upper() for p in parts[:2]) or "OC"
    user = UserSession(
        uid=f"demo-{role.lower()}-{abs(hash(email)) % 10000}",
        name=display_name,
        email=email,
        initials=initials,
        role=role,
        auth_mode="demo",
    )
    payload = base64.urlsafe_b64encode(user.model_dump_json().encode("utf-8")).decode("ascii")
    return f"demo.{payload}.local", user


def resolve_current_user(authorization: str | None = Header(default=None)) -> UserSession:
    """Resolve user from Authorization: Bearer <jwt> (demo tokens in dev; Firebase in Phase 4)."""
    settings = get_settings()
    if not authorization:
        if settings.app_env == "development":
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

    if token.startswith("demo.") and settings.app_env == "development":
        try:
            _, b64_payload, _ = token.split(".", 2)
            raw = base64.urlsafe_b64decode(b64_payload.encode("ascii")).decode("utf-8")
            data = json.loads(raw)
            role = data.get("role", "Engineer")
            if role not in VALID_ROLES:
                role = "Engineer"
            data["role"] = role
            return UserSession.model_validate(data)
        except Exception as exc:
            raise HTTPException(status_code=401, detail="Invalid demo token") from exc

    raise HTTPException(status_code=401, detail="Invalid or unsupported bearer token")
