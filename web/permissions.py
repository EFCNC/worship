"""Permission enforcement and restricted account administration."""
from datetime import datetime, timezone
import json
import sqlite3

from flask import Blueprint, abort, current_app, g, redirect, render_template, request, url_for

from app.permissions import ROLE_LABELS, ROLE_PERMISSIONS, effective_permissions, has_permission

permissions = Blueprint('permissions', __name__)


def can(permission):
    return has_permission(getattr(g, 'current_user', None), permission)


def require_permission(permission):
    user = getattr(g, 'current_user', None)
    if not user:
        abort(401, description='Sign in to use this feature.')
    if not has_permission(user, permission):
        abort(403, description='Your account does not have permission to use this feature.')


@permissions.route('/admin/permissions', methods=['GET', 'POST'])
def manage():
    from web.auth import check_csrf, store

    require_permission('permissions.manage')
    service = store()
    error = None
    if request.method == 'POST':
        if request.content_length and request.content_length > 8192:
            abort(413)
        check_csrf()
        token = request.cookies.get(current_app.config['AUTH_COOKIE_NAME'], '')
        roles = request.form.getlist('roles')
        try:
            action = request.form.get('action')
            if action == 'provision':
                service.provision_member(int(request.form.get('team_id', '')), request.form.get('email', ''),
                                         roles, actor_token=token)
            elif action in ('roles', 'disable', 'enable'):
                account_id = int(request.form.get('account_id', ''))
                version = int(request.form.get('version', ''))
                if action == 'roles':
                    service.set_roles(account_id, roles, actor_token=token, expected_version=version)
                elif action == 'disable':
                    service.disable(account_id, actor_token=token, expected_version=version)
                else:
                    service.enable(account_id, actor_token=token, expected_version=version)
            else:
                abort(400, description='Unknown permissions action')
        except PermissionError:
            abort(403)
        except (ValueError, OverflowError, sqlite3.IntegrityError) as exc:
            error = str(exc) if isinstance(exc, ValueError) else 'The account or email conflicts with another record.'
        else:
            return redirect(url_for('permissions.manage', saved=1))

    accounts = service.list_accounts()
    account_ids = {account['team_id'] for account in accounts}
    people = sorted((person for person in service.people() if person['user_id'] not in account_ids),
                    key=lambda person: (person['name'] or person['name_2'] or '').casefold())
    for account in accounts:
        account['effective'] = sorted(effective_permissions(account))
    audit = service.permission_audit()
    names = {account['id']: account['name'] for account in accounts}
    for event in audit:
        event['when'] = datetime.fromtimestamp(event['created'], tz=timezone.utc).strftime('%Y-%m-%d %H:%M UTC')
        event['actor'] = names.get(event['actor_id'], 'Server maintenance')
        event['target'] = names.get(event['account_id'], 'Account {}'.format(event['account_id']))
        event['before'] = ', '.join(ROLE_LABELS[role] for role in json.loads(event['before_roles'])) or 'None'
        event['after'] = ', '.join(ROLE_LABELS[role] for role in json.loads(event['after_roles'])) or 'None'
    return render_template('admin/permissions.html', accounts=accounts, people=people,
                           role_labels=ROLE_LABELS, role_permissions=ROLE_PERMISSIONS,
                           audit=audit, error=error, saved=request.args.get('saved') == '1'), 400 if error else 200
