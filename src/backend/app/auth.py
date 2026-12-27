"""Resolve identity through Supabase Auth. Never trust client-provided owner IDs."""

from uuid import UUID
from fastapi import Depends, Request
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from .errors import ServiceError

bearer = HTTPBearer(auto_error=False)


async def current_owner(
    request: Request, credentials: HTTPAuthorizationCredentials | None = Depends(bearer)
):
    if credentials is None:
        raise ServiceError(401, "Sign in required")
    cfg = request.app.state.config
    if not cfg.database or not cfg.key:
        raise ServiceError(503, "Authentication unavailable")
    response = await request.app.state.http.get(
        cfg.database + "/auth/v1/user",
        headers={
            "apikey": cfg.key,
            "Authorization": f"Bearer {credentials.credentials}",
        },
        timeout=8,
    )
    if response.status_code in (400, 401, 403, 422):
        raise ServiceError(401, "Invalid or expired session")
    response.raise_for_status()
    user = response.json()
    if user.get("is_anonymous") or user.get("role") != "authenticated":
        raise ServiceError(403, "A registered account is required")
    return str(UUID(user["id"]))
