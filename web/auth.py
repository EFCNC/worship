"""Public sign-in pages and server-verified identity integration."""
import json
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import secrets
import sqlite3
import time
from threading import BoundedSemaphore

import click
from flask import Blueprint, abort, current_app, g, redirect, render_template, request, session, url_for
from werkzeug.security import generate_password_hash

from app.auth import AuthStore, normalize_email
from app.auth_mail import send_code

auth = Blueprint('auth', __name__)
GENERIC_SENT = 'If this address has a member account, a code has been sent. Check your inbox and spam folder. If no email arrives, contact the church office or try again later.'
INVALID_CODE = 'That code could not be verified. It may be incorrect, expired, or replaced. Try again or request a new code.'


def init_auth(app):
    root = Path(__file__).resolve().parents[1]
    development = os.environ.get('AUTH_DEVELOPMENT') == '1'
    app.config.setdefault('AUTH_DEVELOPMENT', development)
    if not app.config.get('SECRET_KEY'):
        app.config['SECRET_KEY'] = os.environ.get('AUTH_SECRET')
    defaults = {
        'AUTH_DATABASE': str(root / 'db' / 'auth.db'),
        'AUTH_TEAM_DATABASE': str(root / 'db' / 'worship.db'),
        'AUTH_COOKIE_NAME': 'worship_auth',
        'AUTH_COOKIE_SECURE': not app.config['AUTH_DEVELOPMENT'],
        'AUTH_MAIL_MODE': 'smtp', 'AUTH_MAIL_FROM': '', 'AUTH_MAIL_PASSWORD': '',
        'AUTH_CAPTURE_DIRECTORY': str(root / '.auth-mail'), 'AUTH_MAIL_TIMEOUT': 10,
        'AUTH_OTP_SECONDS': 600, 'AUTH_OTP_ATTEMPTS': 5, 'AUTH_RESEND_SECONDS': 60,
        'AUTH_SEND_LIMIT': 5, 'AUTH_SEND_IP_LIMIT': 30,
        'AUTH_VERIFY_LIMIT': 10, 'AUTH_VERIFY_IP_LIMIT': 100,
        'AUTH_SESSION_SECONDS': 43200, 'AUTH_REMEMBER_SECONDS': 2592000,
        'AUTH_AV_LIMIT': 10, 'AUTH_AV_IP_LIMIT': 50,
        'ALLOW_DEVELOPMENT_SQL': False,
    }
    for key, default in defaults.items():
        value = os.environ.get(key)
        if value is not None:
            value = value == '1' if isinstance(default, bool) else int(value) if isinstance(default, int) else value
        app.config.setdefault(key, default if value is None else value)
    if not app.config['AUTH_DEVELOPMENT'] and not app.config['AUTH_COOKIE_SECURE']:
        raise ValueError('Secure authentication cookies are required outside development')
    if app.config['AUTH_MAIL_MODE'] == 'capture' and not app.config['AUTH_DEVELOPMENT']:
        raise ValueError('Email capture requires AUTH_DEVELOPMENT=1')
    for key, default in defaults.items():
        if isinstance(default, int) and not isinstance(default, bool) and app.config[key] <= 0:
            raise ValueError(f'{key} must be positive')
    app.config.update(SESSION_COOKIE_NAME='worship_prelogin', SESSION_COOKIE_HTTPONLY=True,
                      SESSION_COOKIE_SECURE=app.config['AUTH_COOKIE_SECURE'], SESSION_COOKIE_SAMESITE='Lax')
    secret = app.config['SECRET_KEY']
    if secret:
        if len(secret) < 32:
            raise ValueError('AUTH_SECRET must contain at least 32 characters')
        store = AuthStore(app.config['AUTH_DATABASE'], app.config['AUTH_TEAM_DATABASE'], secret, app.config)
        store.migrate()
        app.extensions['auth_store'] = store
        app.extensions['auth_dummy_hash'] = generate_password_hash(secrets.token_urlsafe(32), method='scrypt')
        app.extensions['auth_mail_executor'] = ThreadPoolExecutor(max_workers=2, thread_name_prefix='auth-mail')
        app.extensions['auth_mail_slots'] = BoundedSemaphore(30)
    app.register_blueprint(auth)
    from web.permissions import permissions
    app.register_blueprint(permissions)
    app.before_request(load_identity)
    app.context_processor(auth_context)
    app.after_request(auth_response_headers)
    register_commands(app)


def store():
    result = current_app.extensions.get('auth_store')
    if not result:
        abort(503, description='Sign-in is awaiting server configuration. You can continue browsing without signing in.')
    return result


def csrf_token():
    if not current_app.secret_key:
        return ''
    if 'csrf' not in session:
        session['csrf'] = secrets.token_urlsafe(32)
    return session['csrf']


def check_csrf():
    expected = session.get('csrf')
    supplied = request.headers.get('X-CSRF-Token') or request.form.get('csrf_token', '')
    if not expected or not secrets.compare_digest(expected, supplied):
        abort(400, description='This form has expired. Reload the page and try again.')
    if request.headers.get('Sec-Fetch-Site') == 'cross-site':
        abort(400)


def load_identity():
    g.current_user = None
    g.csp_nonce = secrets.token_urlsafe(24)
    if request.path.startswith('/static/'):
        return
    service = current_app.extensions.get('auth_store')
    token = request.cookies.get(current_app.config['AUTH_COOKIE_NAME'])
    if service and token:
        g.current_user = service.identity(token)
    if request.blueprint == 'auth' and request.method == 'POST':
        store()
        if request.content_length and request.content_length > 8192:
            abort(413)
        if current_app.config['AUTH_COOKIE_SECURE'] and not request.is_secure:
            abort(400, description='Sign-in requires HTTPS.')
        check_csrf()


def auth_context():
    from web.permissions import can
    from app.permissions import effective_permissions
    user = getattr(g, 'current_user', None)
    # Expose only the display identity in page scripts, not login email/account IDs.
    public_user = {'id': user['team_id'], 'name': user['name'], 'kind': user['kind'],
                   'permissions': sorted(effective_permissions(user))} if user else None
    return {'current_user': user, 'verified_user': public_user, 'csrf_token': csrf_token,
            'can': can, 'csp_nonce': getattr(g, 'csp_nonce', '')}


def auth_response_headers(response):
    response.headers['X-Content-Type-Options'] = 'nosniff'
    if response.mimetype == 'text/html' and getattr(g, 'csp_nonce', None):
        response.headers['Content-Security-Policy'] = (
            f"script-src 'self' 'nonce-{g.csp_nonce}'; object-src 'none'; base-uri 'none'; frame-ancestors 'self'"
        )
    if request.blueprint == 'auth' or response.mimetype == 'text/html' or getattr(g, 'current_user', None):
        response.headers['Cache-Control'] = 'no-store'
        response.headers['Referrer-Policy'] = 'same-origin'
    if request.blueprint == 'auth':
        response.headers['X-Frame-Options'] = 'DENY'
    # Retire identity cookies left by the old profile picker.
    for name in ('user_id', 'user_name', 'marked_date'):
        if name in request.cookies:
            response.delete_cookie(name, path='/')
    return response


def finish_login(result):
    token, duration, remember = result
    session.clear()
    csrf_token()
    response = redirect(url_for('profile'))
    response.set_cookie(current_app.config['AUTH_COOKIE_NAME'], token, max_age=duration if remember else None,
                        secure=current_app.config['AUTH_COOKIE_SECURE'], httponly=True, samesite='Lax', path='/')
    return response


def deliver(email, code, expiry):
    try:
        sender = current_app.extensions.get('auth_sender')
        if sender:
            sender(email, code, expiry)
        else:
            send_code(current_app.config, email, code, expiry)
    except Exception:
        current_app.logger.warning('Authentication email delivery failed; check the configured sender and delivery service.')
        raise


def send_challenge(email, remember):
    app = current_app._get_current_object()
    def sender(*args):
        with app.app_context():
            deliver(*args)
    def dispatch(job):
        override = app.extensions.get('auth_dispatch')
        if override:
            override(job)
            return
        slots = app.extensions['auth_mail_slots']
        if not slots.acquire(blocking=False):
            app.logger.warning('Authentication email delivery capacity reached; retry later.')
            return
        def run():
            try:
                job()
            except Exception:
                app.logger.warning('Authentication email delivery could not be completed.')
            finally:
                slots.release()
        try:
            app.extensions['auth_mail_executor'].submit(run)
        except RuntimeError:
            slots.release()
    challenge = store().request_code(email, remember, request.remote_addr or '', sender, dispatch)
    if challenge is None:
        pending = session.get('pending_login')
        if pending and pending['email'] == email:
            # A refused resend must not discard a code that can still be redeemed.
            return
        # Keep the same nonrevealing form for a throttled request in a new browser.
        challenge = secrets.token_urlsafe(32)
    session['pending_login'] = {'challenge': challenge, 'email': email, 'remember': remember, 'sent': time.time()}


@auth.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'GET':
        return render_template('auth/login.html', configured=bool(current_app.extensions.get('auth_store')))
    submitted_email = request.form.get('email', '')
    remember = request.form.get('remember') == 'on'
    email = normalize_email(submitted_email)
    if not email:
        return render_template('auth/login.html', configured=True, email=submitted_email[:254],
                               remember=remember, error='Enter one valid email address.'), 400
    send_challenge(email, remember)
    return redirect(url_for('auth.verify'))


@auth.route('/login/verify', methods=['GET', 'POST'])
def verify():
    pending = session.get('pending_login')
    if not pending:
        return redirect(url_for('auth.login'))
    error = None
    if request.method == 'POST':
        result = store().verify_code(pending['challenge'], request.form.get('code', '').strip(),
                                     request.remote_addr or '', request.cookies.get(current_app.config['AUTH_COOKIE_NAME']))
        if result:
            return finish_login(result)
        error = INVALID_CODE
    remaining = max(0, int(pending['sent'] + current_app.config['AUTH_RESEND_SECONDS'] - time.time()) + 1)
    return render_template('auth/verify.html', email=pending['email'], message=GENERIC_SENT,
                           remaining=remaining, error=error), 400 if error else 200


@auth.post('/login/resend')
def resend():
    pending = session.get('pending_login')
    if pending and time.time() - pending['sent'] >= current_app.config['AUTH_RESEND_SECONDS']:
        send_challenge(pending['email'], pending['remember'])
    return redirect(url_for('auth.verify'))


@auth.route('/login/av', methods=['GET', 'POST'])
def av_login():
    error = None
    configured = bool(current_app.extensions.get('auth_store'))
    if request.method == 'POST':
        result = store().verify_av(request.form.get('username', ''), request.form.get('password', ''),
                                   request.remote_addr or '', current_app.extensions['auth_dummy_hash'],
                                   request.cookies.get(current_app.config['AUTH_COOKIE_NAME']))
        if result:
            return finish_login(result)
        error = 'Sign-in failed. Check your username and password, or try again later.'
    return render_template('auth/av.html', configured=configured, error=error), 400 if error else 200


@auth.post('/logout')
def logout():
    user = g.current_user
    store().logout(request.cookies.get(current_app.config['AUTH_COOKIE_NAME']),
                   user['id'] if user and request.path.endswith('/all') else None)
    session.clear()
    response = redirect(url_for('auth.login'))
    response.delete_cookie(current_app.config['AUTH_COOKIE_NAME'], path='/',
                           secure=current_app.config['AUTH_COOKIE_SECURE'], httponly=True, samesite='Lax')
    return response


@auth.post('/logout/all')
def logout_all():
    return logout()


def register_commands(app):
    @app.cli.group('auth')
    def commands():
        """Maintain login accounts. Run on the server, never through public APIs."""

    @commands.command('import-members')
    def import_members():
        """Import unique Worship Team emails (group 11); report skipped team IDs."""
        click.echo(json.dumps(store().import_members(), indent=2))

    @commands.command('set-member-email')
    @click.argument('team_id', type=int)
    @click.argument('email')
    def set_member_email(team_id, email):
        """Explicitly link/change a login email and revoke all previous sessions."""
        try:
            store().change_member_email(team_id, email)
        except (ValueError, sqlite3.IntegrityError) as exc:
            raise click.ClickException(str(exc)) from None
        click.echo('Login email saved; previous sessions and codes revoked.')

    @commands.command('set-av')
    @click.argument('username')
    @click.password_option(confirmation_prompt=True)
    def set_av(username, password):
        """Create or reset AV credentials without putting passwords in shell history."""
        try:
            store().set_av(username, password)
        except ValueError as exc:
            raise click.ClickException(str(exc)) from None
        click.echo('AV account saved; previous sessions revoked.')

    @commands.command('disable')
    @click.argument('account_id', type=int)
    def disable(account_id):
        try:
            store().disable(account_id)
        except ValueError as exc:
            raise click.ClickException(str(exc)) from None
        click.echo('Account disabled; sessions and codes revoked.')

    @commands.command('list-accounts')
    def list_accounts():
        click.echo(json.dumps(store().list_accounts(), indent=2))

    @commands.command('enable')
    @click.argument('account_id', type=int)
    def enable(account_id):
        """Re-enable a known account without restoring previously removed roles."""
        try:
            store().enable(account_id)
        except ValueError as exc:
            raise click.ClickException(str(exc)) from None
        click.echo('Account enabled. Existing role assignments are unchanged.')

    @commands.command('bootstrap-superuser')
    @click.argument('team_id', type=int)
    @click.argument('email')
    def bootstrap_superuser(team_id, email):
        """Enroll the first named Superuser, or recover if none remain."""
        try:
            account_id = store().bootstrap_superuser(team_id, email)
        except (ValueError, sqlite3.IntegrityError) as exc:
            raise click.ClickException(str(exc)) from None
        click.echo(f'Superuser enabled for account {account_id}. Previous sessions and codes are revoked.')

    @commands.command('set-roles')
    @click.argument('account_id', type=int)
    @click.option('--role', 'roles', type=click.Choice(['worship', 'deacon', 'superuser']), multiple=True)
    def set_roles(account_id, roles):
        """Replace all application roles for an account (no flags removes all)."""
        try:
            store().set_roles(account_id, roles)
        except (ValueError, sqlite3.IntegrityError) as exc:
            raise click.ClickException(str(exc)) from None
        click.echo('Account roles saved.')

    @commands.command('provision-member')
    @click.argument('team_id', type=int)
    @click.argument('email')
    @click.option('--role', 'roles', type=click.Choice(['worship', 'deacon', 'superuser']), multiple=True)
    def provision_member(team_id, email, roles):
        """Create a named login for a roster member and assign explicit roles."""
        try:
            account_id = store().provision_member(team_id, email, roles)
        except (ValueError, sqlite3.IntegrityError) as exc:
            raise click.ClickException(str(exc)) from None
        click.echo(f'Created account {account_id}.')
