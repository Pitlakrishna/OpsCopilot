# Firebase Auth Custom Claims & RBAC Policy (Synthetic)

## Section 1: Server-Side Role Enforcement
OpsCopilot assigns exactly one RBAC role (`Admin`, `Engineer`, or `Viewer`) via Firebase Auth custom claims set exclusively by an administrative backend script (`firebase_admin.auth.set_custom_user_claims`). FastAPI rejects any client-supplied role header or body field during authorization checks.

## Section 2: Document Access Matrix
- `Admin`: Full read/write access to all indexed documents, RBAC audit docs, and user claim tools.
- `Engineer`: Can upload PDF/Markdown runbooks and query engineering runbooks, postmortems, and service telemetry.
- `Viewer`: Read-only chat access restricted to documents tagged with `Viewer` in Qdrant `allowed_roles` metadata.
