"""Fixed application roles and their effective capabilities."""

ROLE_LABELS = {
    'worship': 'Worship / AV',
    'deacon': 'Deacon',
    'superuser': 'Superuser',
}

WORSHIP = frozenset({
    'worship.edit', 'schedule.edit', 'schedule.availability.self',
    'songs.edit', 'slides.edit', 'slides.control',
})
DEACON = frozenset({
    'people.view', 'people.edit', 'attendance.manage', 'calendar.manage',
    'info.manage', 'reports.manage',
})
ROLE_PERMISSIONS = {
    'worship': WORSHIP,
    'deacon': DEACON,
    'superuser': WORSHIP | DEACON | {'permissions.manage'},
}


def effective_permissions(user):
    if not user or not user.get('enabled', True):
        return frozenset()
    roles = user.get('roles', [])
    if user.get('kind') == 'av':
        # Shared credentials can never acquire congregation or security access.
        roles = [role for role in roles if role == 'worship']
    permissions = set().union(*(ROLE_PERMISSIONS.get(role, ()) for role in roles))
    if user.get('kind') != 'member' or user.get('team_id') is None:
        permissions.discard('schedule.availability.self')
    return frozenset(permissions)


def has_permission(user, permission):
    return permission in effective_permissions(user)
