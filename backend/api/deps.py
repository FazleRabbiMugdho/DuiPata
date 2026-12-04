"""Request identity and role gates. Validation order step 4 (authorisation) lives here."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from fastapi import Depends, Header

from core.models.errors import Forbidden, ValidationFailed

from .roles import DEFAULT_ROLE, PERMISSION_ROLES, ROLES


@dataclass(frozen=True)
class Caller:
    role: str
    actor: str


def caller(
    x_duipata_role: str | None = Header(default=None),
    x_duipata_actor: str | None = Header(default=None),
) -> Caller:
    role = x_duipata_role or DEFAULT_ROLE
    if role not in ROLES:
        raise ValidationFailed(f"unknown role '{role}'", field="X-DuiPata-Role", valid=sorted(ROLES))
    return Caller(role=role, actor=x_duipata_actor or str(ROLES[role]["actor"]))


def require_role(*roles: str) -> Callable[..., Caller]:
    def dep(c: Caller = Depends(caller)) -> Caller:
        if c.role not in roles:
            raise Forbidden(
                f"this needs the {' or '.join(roles)} role",
                required_role=roles[0] if len(roles) == 1 else list(roles),
                holder_roles=[c.role],
            )
        return c

    return dep


def require_permission(permission: str) -> Callable[..., Caller]:
    return require_role(*PERMISSION_ROLES[permission])
