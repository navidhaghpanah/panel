"""Resolve the acting identity for agent/shop routes (admin session or customer token)."""

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer

from app.agent.access import AgentActor, resolve_landing_token
from app.db import AsyncSession, get_db
from app.models.admin import AdminDetails
from app.operation.permissions import PermissionDenied, enforce_permission
from app.routers.authentication import get_current_for_request

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/admin/token", auto_error=False)


async def optional_admin(
    request: Request,
    db: AsyncSession = Depends(get_db),
    token: str | None = Depends(oauth2_scheme),
) -> AdminDetails | None:
    """Return the signed-in admin, or ``None`` for an anonymous customer request."""
    try:
        return await get_current_for_request(request, db, token)
    except HTTPException:
        return None


def require_admin_permission(admin: AdminDetails, resource: str, action: str) -> None:
    """RBAC check for an admin who uses a customer-facing endpoint."""
    try:
        enforce_permission(admin, resource, action)
    except PermissionDenied as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc


async def require_actor(
    landing_token: str | None,
    admin: AdminDetails | None,
    db: AsyncSession,
    *,
    channel: str = "api",
    admin_permission: tuple[str, str] | None = None,
) -> AgentActor:
    """Admins act as themselves; everyone else must present a valid subscription token."""
    if admin is not None:
        if admin_permission is not None:
            require_admin_permission(admin, *admin_permission)
        actor = AgentActor.from_admin(admin)
        await _attach_admin_wallet(db, actor)
        return actor

    actor = await resolve_landing_token(db, landing_token)
    if actor is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="A subscription token is required",
        )
    return actor


async def _attach_admin_wallet(db: AsyncSession, actor: AgentActor) -> None:
    from app.agent.access import load_wallet

    actor.wallet_key = f"admin:{actor.admin.username}" if actor.admin else None
    await load_wallet(db, actor)
