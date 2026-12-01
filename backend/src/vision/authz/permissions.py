from vision.modules.identity.models import OverrideEffect, User


def effective_permissions(user: User) -> set[str]:
    """Permisos del rol + concesiones individuales − denegaciones individuales (deny prevalece)."""
    perms = {p.code for p in user.role.permissions}
    for o in user.overrides:
        if o.effect == OverrideEffect.grant:
            perms.add(o.permission.code)
    for o in user.overrides:
        if o.effect == OverrideEffect.deny:
            perms.discard(o.permission.code)
    return perms
