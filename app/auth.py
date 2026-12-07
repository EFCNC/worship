"""Authentication storage and operations, isolated from the public application DB."""
from contextlib import contextmanager
from collections import defaultdict
import hashlib
import hmac
from pathlib import Path
import re
import secrets
import sqlite3
import time

from werkzeug.security import check_password_hash, generate_password_hash


def normalize_email(value):
    value = str(value or '').strip().lower()
    if len(value) > 254 or not value.isascii() or value.count('@') != 1:
        return None
    local, domain = value.split('@')
    if not re.fullmatch(r"[a-z0-9!#$%&'*+/=?^_`{|}~.-]{1,64}", local) or local.startswith('.') or local.endswith('.') or '..' in local:
        return None
    labels = domain.split('.')
    if len(labels) < 2 or any(not re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?', label) for label in labels):
        return None
    return value


class AuthStore:
    def __init__(self, database, team_database, secret, config):
        self.database = str(Path(database).resolve())
        self.team_database = str(Path(team_database).resolve())
        if self.database == self.team_database:
            raise ValueError('Authentication requires a separate database')
        self.secret = secret.encode() if isinstance(secret, str) else secret
        self.config = config

    @contextmanager
    def transaction(self):
        con = sqlite3.connect(self.database, timeout=15)
        con.row_factory = sqlite3.Row
        con.execute('PRAGMA foreign_keys = ON')
        try:
            con.execute('BEGIN IMMEDIATE')
            yield con
            con.commit()
        except BaseException:
            con.rollback()
            raise
        finally:
            con.close()

    def migrate(self):
        Path(self.database).parent.mkdir(parents=True, exist_ok=True)
        # Individual statements keep DDL and version updates in one transaction.
        statements = [
            '''CREATE TABLE IF NOT EXISTS auth_meta (version INTEGER NOT NULL)''',
            '''CREATE TABLE IF NOT EXISTS auth_accounts (
                id INTEGER PRIMARY KEY, kind TEXT NOT NULL CHECK(kind IN ('member','av')),
                team_id INTEGER UNIQUE, email TEXT UNIQUE, username TEXT UNIQUE,
                password_hash TEXT, enabled INTEGER NOT NULL DEFAULT 1,
                version INTEGER NOT NULL DEFAULT 1,
                CHECK((kind='member' AND team_id IS NOT NULL AND email IS NOT NULL)
                   OR (kind='av' AND username IS NOT NULL AND password_hash IS NOT NULL)))''',
            '''CREATE TABLE IF NOT EXISTS auth_challenges (
                id TEXT PRIMARY KEY, email_key TEXT NOT NULL, account_id INTEGER,
                account_version INTEGER, digest TEXT NOT NULL, created REAL NOT NULL,
                expires REAL NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,
                consumed INTEGER NOT NULL DEFAULT 0, ready INTEGER NOT NULL DEFAULT 0,
                remember INTEGER NOT NULL DEFAULT 0,
                FOREIGN KEY(account_id) REFERENCES auth_accounts(id))''',
            '''CREATE INDEX IF NOT EXISTS auth_challenge_email ON auth_challenges(email_key)''',
            '''CREATE TABLE IF NOT EXISTS auth_sessions (
                token_hash TEXT PRIMARY KEY, account_id INTEGER NOT NULL,
                account_version INTEGER NOT NULL, created REAL NOT NULL, expires REAL NOT NULL,
                FOREIGN KEY(account_id) REFERENCES auth_accounts(id))''',
            '''CREATE INDEX IF NOT EXISTS auth_session_account ON auth_sessions(account_id)''',
            '''CREATE TABLE IF NOT EXISTS auth_rate_limits (
                id INTEGER PRIMARY KEY, scope TEXT NOT NULL, subject TEXT NOT NULL,
                created REAL NOT NULL)''',
            '''CREATE INDEX IF NOT EXISTS auth_rate_subject
               ON auth_rate_limits(scope,subject,created)''',
        ]
        with self.transaction() as con:
            for statement in statements:
                con.execute(statement)
            if not con.execute('SELECT 1 FROM auth_meta').fetchone():
                con.execute('INSERT INTO auth_meta VALUES (1)')

    def keyed(self, value):
        return hmac.new(self.secret, value.encode(), hashlib.sha256).hexdigest()

    @staticmethod
    def token_hash(token):
        return hashlib.sha256(token.encode()).hexdigest()

    def people(self, worship_only=False):
        con = sqlite3.connect(f'{Path(self.team_database).as_uri()}?mode=ro', uri=True)
        con.row_factory = sqlite3.Row
        try:
            sql = 'SELECT user_id, name, name_2, email FROM team'
            params = ()
            if worship_only:
                # Match the existing worship scheduling roster (Worship Team, group 11).
                sql += ' WHERE EXISTS (SELECT 1 FROM team_groups tg WHERE tg.user_id=team.user_id AND tg.group_id=?)'
                params = (11,)
            return [dict(row) for row in con.execute(sql, params)]
        finally:
            con.close()

    def import_members(self):
        """Import Worship Team accounts, checking address ambiguity across the congregation."""
        addresses = defaultdict(list)
        report = {'imported': [], 'existing': [], 'missing': [], 'invalid': [], 'duplicate': [], 'review': []}
        eligible = {person['user_id'] for person in self.people(worship_only=True)}
        for person in self.people():
            email = normalize_email(person['email'])
            if not email:
                if person['user_id'] in eligible:
                    report['missing' if not str(person['email'] or '').strip() else 'invalid'].append(person['user_id'])
            else:
                addresses[email].append(person['user_id'])
        with self.transaction() as con:
            for email, all_ids in addresses.items():
                ids = [team_id for team_id in all_ids if team_id in eligible]
                if not ids:
                    continue
                if len(all_ids) != 1:
                    report['duplicate'].extend(ids)
                    continue
                existing = con.execute('SELECT * FROM auth_accounts WHERE team_id=? OR email=?',
                                       (ids[0], email)).fetchall()
                if existing:
                    category = 'existing' if len(existing) == 1 and existing[0]['team_id'] == ids[0] and existing[0]['email'] == email else 'review'
                    report[category].extend(ids)
                    continue
                con.execute("INSERT INTO auth_accounts(kind,team_id,email) VALUES ('member',?,?)", (ids[0], email))
                report['imported'].extend(ids)
        return report

    def change_member_email(self, team_id, email):
        email = normalize_email(email)
        if not email:
            raise ValueError('Enter one valid email address')
        people = self.people()
        if not any(p['user_id'] == team_id for p in people):
            raise ValueError('Team member does not exist')
        if any(p['user_id'] != team_id and normalize_email(p['email']) == email for p in people):
            raise ValueError('Shared address requires a different, unique login email')
        with self.transaction() as con:
            row = con.execute('SELECT id FROM auth_accounts WHERE team_id=?', (team_id,)).fetchone()
            if row:
                con.execute('UPDATE auth_accounts SET email=?,version=version+1 WHERE id=?', (email, row['id']))
                self._revoke(con, row['id'])
            else:
                con.execute("INSERT INTO auth_accounts(kind,team_id,email) VALUES ('member',?,?)", (team_id, email))

    def set_av(self, username, password):
        username = username.strip().lower()
        if not re.fullmatch(r'[a-z0-9_.-]{3,64}', username):
            raise ValueError('Username must be 3–64 letters, digits, dots, underscores or hyphens')
        if len(password) < 12 or len(password) > 256:
            raise ValueError('Use a password of 12–256 characters')
        password_hash = generate_password_hash(password, method='scrypt')
        with self.transaction() as con:
            row = con.execute('SELECT id FROM auth_accounts WHERE username=?', (username,)).fetchone()
            if row:
                con.execute('UPDATE auth_accounts SET password_hash=?,enabled=1,version=version+1 WHERE id=?', (password_hash, row['id']))
                self._revoke(con, row['id'])
            else:
                con.execute("INSERT INTO auth_accounts(kind,username,password_hash) VALUES ('av',?,?)", (username, password_hash))

    def disable(self, account_id):
        with self.transaction() as con:
            if not con.execute('UPDATE auth_accounts SET enabled=0,version=version+1 WHERE id=?', (account_id,)).rowcount:
                raise ValueError('Account does not exist')
            self._revoke(con, account_id)

    @staticmethod
    def _revoke(con, account_id):
        con.execute('DELETE FROM auth_sessions WHERE account_id=?', (account_id,))
        con.execute('UPDATE auth_challenges SET consumed=1 WHERE account_id=?', (account_id,))

    def _limit(self, con, scope, subject, maximum, seconds, now):
        count = con.execute('SELECT COUNT(*) FROM auth_rate_limits WHERE scope=? AND subject=? AND created>?',
                            (scope, subject, now-seconds)).fetchone()[0]
        if count >= maximum:
            return False
        con.execute('INSERT INTO auth_rate_limits(scope,subject,created) VALUES (?,?,?)', (scope, subject, now))
        return True

    @staticmethod
    def _cleanup(con, now):
        con.execute('DELETE FROM auth_rate_limits WHERE created<?', (now-86400,))
        con.execute('DELETE FROM auth_challenges WHERE expires<?', (now-86400,))
        con.execute('DELETE FROM auth_sessions WHERE expires<?', (now,))

    def request_code(self, email, remember, ip, sender, dispatch=None):
        email = normalize_email(email)
        email_key = self.keyed('email:' + (email or 'invalid'))
        challenge = secrets.token_urlsafe(32)
        code = f'{secrets.randbelow(1000000):06d}'
        now = time.time()
        account = None
        with self.transaction() as con:
            self._cleanup(con, now)
            if not self._limit(con, 'send-ip', self.keyed('ip:'+ip), self.config['AUTH_SEND_IP_LIMIT'], 3600, now):
                return challenge
            recent = con.execute('SELECT MAX(created) FROM auth_rate_limits WHERE scope=? AND subject=?', ('send-email', email_key)).fetchone()[0]
            if recent is not None and now-recent < self.config['AUTH_RESEND_SECONDS']:
                return challenge
            if not self._limit(con, 'send-email', email_key, self.config['AUTH_SEND_LIMIT'], 3600, now):
                return challenge
            account = con.execute("SELECT * FROM auth_accounts WHERE kind='member' AND email=? AND enabled=1", (email,)).fetchone()
            con.execute('UPDATE auth_challenges SET consumed=1 WHERE email_key=?', (email_key,))
            con.execute('''INSERT INTO auth_challenges
                (id,email_key,account_id,account_version,digest,created,expires,remember)
                VALUES (?,?,?,?,?,?,?,?)''', (self.token_hash(challenge), email_key,
                account['id'] if account else None, account['version'] if account else None,
                self.keyed(challenge+':'+code), now, now+self.config['AUTH_OTP_SECONDS'], int(remember)))
        # SMTP is outside the write transaction. Web requests dispatch this work
        # asynchronously so response time does not reveal whether an email exists.
        def delivery():
            if not account:
                return
            try:
                sender(email, code, self.config['AUTH_OTP_SECONDS'])
            except Exception:
                # Deliberately do not log exception text: providers can include secrets/recipients.
                return
            with self.transaction() as con:
                con.execute('UPDATE auth_challenges SET ready=1 WHERE id=? AND consumed=0', (self.token_hash(challenge),))
        if dispatch:
            dispatch(delivery)
        else:
            delivery()
        return challenge

    def _new_session(self, con, account, remember, old_token, now):
        if old_token:
            con.execute('DELETE FROM auth_sessions WHERE token_hash=?', (self.token_hash(old_token),))
        token = secrets.token_urlsafe(32)
        duration = self.config['AUTH_REMEMBER_SECONDS'] if remember and account['kind'] == 'member' else self.config['AUTH_SESSION_SECONDS']
        con.execute('INSERT INTO auth_sessions VALUES (?,?,?,?,?)',
                    (self.token_hash(token), account['id'], account['version'], now, now+duration))
        return token, duration, bool(remember and account['kind'] == 'member')

    def verify_code(self, challenge, code, ip, old_token=None):
        now = time.time()
        with self.transaction() as con:
            if not self._limit(con, 'verify-ip', self.keyed('ip:'+ip), self.config['AUTH_VERIFY_IP_LIMIT'], 3600, now):
                return None
            row = con.execute('SELECT * FROM auth_challenges WHERE id=?', (self.token_hash(challenge),)).fetchone()
            if not row or row['consumed'] or row['expires'] <= now or row['attempts'] >= self.config['AUTH_OTP_ATTEMPTS']:
                return None
            if not self._limit(con, 'verify-email', row['email_key'], self.config['AUTH_VERIFY_LIMIT'], 3600, now):
                return None
            con.execute('UPDATE auth_challenges SET attempts=attempts+1 WHERE id=?', (row['id'],))
            valid = re.fullmatch(r'[0-9]{6}', code) and hmac.compare_digest(row['digest'], self.keyed(challenge+':'+code))
            if not valid or not row['ready']:
                return None
            account = con.execute('SELECT * FROM auth_accounts WHERE id=? AND enabled=1 AND version=?',
                                  (row['account_id'], row['account_version'])).fetchone()
            if not account or not any(p['user_id'] == account['team_id'] for p in self.people()):
                return None
            con.execute('UPDATE auth_challenges SET consumed=1 WHERE id=?', (row['id'],))
            return self._new_session(con, account, row['remember'], old_token, now)

    def verify_av(self, username, password, ip, dummy_hash, old_token=None):
        username = username.strip().lower()[:256]
        now = time.time()
        with self.transaction() as con:
            self._cleanup(con, now)
            if not self._limit(con, 'av-ip', self.keyed('ip:'+ip), self.config['AUTH_AV_IP_LIMIT'], 900, now):
                return None
            if not self._limit(con, 'av-user', self.keyed('av:'+username), self.config['AUTH_AV_LIMIT'], 900, now):
                return None
            account = con.execute("SELECT * FROM auth_accounts WHERE username=? AND kind='av'", (username,)).fetchone()
            # Equal password-hashing work for unknown and disabled users.
            valid = check_password_hash(account['password_hash'] if account else dummy_hash, password[:257])
            if not valid or not account or not account['enabled'] or len(password) > 256:
                return None
            return self._new_session(con, account, False, old_token, now)

    def identity(self, token):
        if not token or len(token) > 256:
            return None
        with self.transaction() as con:
            row = con.execute('''SELECT a.id, a.kind, a.team_id, a.email, a.username
                FROM auth_sessions s JOIN auth_accounts a ON a.id=s.account_id
                WHERE s.token_hash=? AND s.expires>? AND a.enabled=1 AND s.account_version=a.version''',
                (self.token_hash(token), time.time())).fetchone()
        if not row:
            return None
        user = dict(row)
        if user['kind'] == 'member':
            person = next((p for p in self.people() if p['user_id'] == user['team_id']), None)
            if not person:
                return None
            user['name'] = person['name'] or person['name_2'] or 'Member'
        else:
            user['name'] = user['username']
        return user

    def logout(self, token, account_id=None):
        with self.transaction() as con:
            if account_id is not None:
                self._revoke(con, account_id)
            elif token:
                con.execute('DELETE FROM auth_sessions WHERE token_hash=?', (self.token_hash(token),))
