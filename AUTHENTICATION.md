# Login setup and operation

The application uses email sign-in codes sent from `efcncnotification@gmail.com`
through Gmail SMTP with a Google app password. PyOTP and authenticator apps are not
part of this implementation.

Authentication is integrated into the Flask entry point, shared navigation, profile
page, and personal availability API. Without server authentication configuration,
public browsing remains available and login shows a setup-pending message. Live
Gmail delivery and production HTTPS/proxy configuration must be verified before rollout.
Local credentials, databases, email captures and new tests are excluded from commits.

Public worship browsing remains available. Sign-in supplies verified identity, and
role assignments determine access to editing, private congregation information and live
slide control. Roles are stored in the authentication database and are combined per person.
Legacy `user_id` and `user_name` cookies are ignored and removed.

## Server configuration

Set these environment variables in the server's secret/environment configuration:

| Variable | Value |
| --- | --- |
| `AUTH_SECRET` | A stable, cryptographically random secret of at least 32 characters |
| `AUTH_MAIL_FROM` | `efcncnotification@gmail.com` |
| `AUTH_MAIL_PASSWORD` | Its Gmail app password, independent of the AV application password |

Generate a secret with `python -c "import secrets; print(secrets.token_urlsafe(48))"`.
Keep it stable across processes and restarts. Changing it invalidates pre-login cookies
and pending codes; existing opaque sessions can be revoked with the account commands.
Do not put credentials in source control or command arguments. `.env` files are ignored,
but this app does not automatically load them.

Serve over HTTPS. Cookies are HttpOnly, SameSite=Lax and Secure by default. If TLS is
terminated by a reverse proxy, configure the deployment to communicate the original
HTTPS scheme to Flask using only trusted proxy headers. Client IP limits use Flask's
`remote_addr`; configure trusted proxy handling in the deployment if necessary.
Never trust arbitrary forwarded headers directly from the internet.

Without `AUTH_SECRET`, browsing works and the sign-in page explains that setup is pending.
Authentication records live in `db/auth.db`, separate from the public application database.
Keep that file private, restrict its filesystem permissions to the server account, and
include it in protected backups. Never place it or email captures under public/static/export
directories. Optional `AUTH_DATABASE` and `AUTH_TEAM_DATABASE` override the default paths.
All server processes must use the same database and secret for shared limits and sessions.

Gmail uses STARTTLS at smtp.gmail.com:587 with a 10-second timeout. App passwords require
Google 2-Step Verification and may be unavailable for some accounts; see
[Google's app-password instructions](https://support.google.com/mail/answer/185833) and
[SMTP setup](https://support.google.com/a/answer/176600).
Email work uses a bounded, in-memory background queue, keeping SMTP timing out of web
responses. If a server restarts before delivery completes, request a new code; email jobs
are not persisted. Challenges become usable only after successful delivery.
Delivery failures leave the challenge unusable and emit a generic server warning without
provider exception text, addresses, codes or credentials. Browser responses are identical
for known and unknown addresses and include delivery troubleshooting text.

## Account maintenance

Run these commands on the server from the project root after configuring `AUTH_SECRET`:

```text
python -m flask --app web.index auth import-members
python -m flask --app web.index auth list-accounts
python -m flask --app web.index auth set-member-email TEAM_ID UNIQUE_EMAIL
python -m flask --app web.index auth set-av AV_USERNAME
python -m flask --app web.index auth bootstrap-superuser TEAM_ID UNIQUE_EMAIL
python -m flask --app web.index auth disable ACCOUNT_ID
```

Schema creation is additive and repeatable, in its own transaction. `import-members`
targets only the existing Worship Team group (`group_id=11`, 敬拜團 / Worship Team),
matching the scheduling roster. Import reports team
IDs grouped as imported, existing, missing, invalid, duplicate, or requiring review.
Only Worship Team members appear in the report. Duplicate-address checks still cover the
whole congregation, so an address shared with someone outside the group is also skipped.
Imports never select one person from a shared address or update an existing login email.
Accounts imported before this filtering change remain intact; use `list-accounts` and
`disable ACCOUNT_ID` to review and disable any previously imported accounts as needed.
The explicit `set-member-email` command remains available for administrator-selected
exceptions outside the group.
Resolve ambiguous records with a unique login address and the explicit `set-member-email`
command. Contact email edits in the People page do not change login emails; use
the maintenance command for that. Email changes, account disablement, and AV resets
revoke existing sessions and pending codes. AV passwords are prompted twice, must have
12–256 characters, and are stored with Werkzeug scrypt hashing.

The restricted People API accepts only known roster/contact fields and cannot delete linked
roster records. Public downloads are restricted to approved export types under `files/` and the
administrator-configured worship/EasySlides export directories. Image
uploads use sanitized filenames. `/API/query` is disabled unless **both**
`AUTH_DEVELOPMENT=1` and `ALLOW_DEVELOPMENT_SQL=1` are explicitly configured; leave the
SQL switch off for normal development too. It also requires an authenticated Superuser
and a valid CSRF token.

## Roles and Permissions panel

| Feature | Guest | Worship / AV | Deacon | Superuser |
| --- | --- | --- | --- | --- |
| Worship notes, published schedules, songs, chords, sheets and public slide views | Yes | Yes | Yes | Yes |
| Edit worship arrangements, songs, schedules and slides; control the live presentation | | Yes | | Yes |
| Personal availability (named account only) | | Yes | | Yes |
| Congregation directory, attendance, announcements, calendar and reports | | | Yes | Yes |
| Create login accounts, assign roles, disable or enable accounts, inspect permissions history | | | | Yes |

The first migration assigns Worship to existing eligible Worship Team accounts and the
shared AV account. Existing named accounts outside that group receive public access only.
No Deacon or Superuser roles are inferred automatically. Repeated imports do not restore
roles explicitly removed in the Permissions panel. Shared AV credentials can hold only
Worship and cannot submit personal availability without an individual identity.

After deployment, run `auth list-accounts` and `auth import-members`, then use
`auth bootstrap-superuser TEAM_ID UNIQUE_EMAIL` with a confirmed congregation roster ID
and email address. This creates or elevates the first named Superuser. Sign in with
an email code, then open **Admin → Permissions** to provision other congregation members
and assign their roles. A member with Worship and Deacon has the combined access.
The panel records role and account-status changes, revokes sessions and pending codes
when access changes, and prevents removing or disabling the last active Superuser.

Server maintenance commands also support the same account operations:

```text
python -m flask --app web.index auth provision-member TEAM_ID UNIQUE_EMAIL --role deacon
python -m flask --app web.index auth set-roles ACCOUNT_ID --role worship --role deacon
python -m flask --app web.index auth enable ACCOUNT_ID
```

`set-roles` replaces the complete set of roles. Leaving out the role options removes
all privileged access. A disabled account must be enabled before it can sign in again.

## Local development and tests

Use a separate disposable roster/database and a local-only server:

```text
AUTH_DEVELOPMENT=1
AUTH_SECRET=<stable random local secret>
AUTH_MAIL_MODE=capture
AUTH_DATABASE=<private temporary auth database path>
AUTH_TEAM_DATABASE=<temporary roster database path>
```

Set these as environment settings using your shell or process manager. Capture mode
writes private `.eml` files under `.auth-mail/` (or `AUTH_CAPTURE_DIRECTORY`); it never
sends real email or prints codes. Delete captures after testing. Capture mode and
insecure cookies are rejected outside explicit development mode. Automated checks can
inject a fake sender through `app.extensions['auth_sender']`.

Local authentication and authorization checks are kept in the ignored `.auth-tests/`
folder. They use temporary databases and fake delivery. The local regression copies
`test_slide_refresh_authorized.py` and `test_background_controls_authorized.cjs` exercise
the existing slide regressions with the POST/CSRF contract and template script nonces.
The tracked slide tests still use the earlier API and template assumptions.

## Defaults

| Setting | Default |
| --- | --- |
| `AUTH_OTP_SECONDS` | 600 (10 minutes) |
| `AUTH_OTP_ATTEMPTS` | 5 per challenge |
| `AUTH_RESEND_SECONDS` | 60 |
| `AUTH_SEND_LIMIT` | 5 per email per rolling hour |
| `AUTH_SEND_IP_LIMIT` | 30 per IP per rolling hour |
| `AUTH_VERIFY_LIMIT` | 10 attempts per email per rolling hour, across challenges |
| `AUTH_VERIFY_IP_LIMIT` | 100 per IP per rolling hour |
| `AUTH_SESSION_SECONDS` | 43200 (12 hours) |
| `AUTH_REMEMBER_SECONDS` | 2592000 (30 days) |
| `AUTH_AV_LIMIT` | 10 per username per rolling 15 minutes |
| `AUTH_AV_IP_LIMIT` | 50 per IP per rolling 15 minutes |
| `AUTH_MAIL_TIMEOUT` | 10 seconds |

Codes contain six random digits, including leading zeros. Successful resends invalidate old codes. A throttled resend preserves the browser’s
existing pending challenge, so its previously delivered code remains usable until expiry.
Redemption and session creation are atomic; concurrent redemption succeeds only once.
Limits are stored in SQLite, survive restarts and span browsers. Address/IP limit keys
and OTP digests use HMAC-SHA256. Opaque session tokens have only their SHA-256 hashes
stored on the server. Expiries are fixed and do not slide on use.

Remember is unchecked initially. Unchecked member and AV sessions use browser-session
cookies with a 12-hour server expiry. Remembered members get a persistent 30-day cookie.
Some browsers restore session cookies when restoring a previous browsing session; server
expiry still applies. Remember refers to a browser profile, not a physical computer.
Logout revokes the current token. Sign out all devices also invalidates pending codes.
Authentication and personal-availability mutations require CSRF tokens; availability no
longer changes through GET requests.

Design references: [OWASP sessions](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html),
[CSRF](https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html),
and [OTP guidance](https://cheatsheetseries.owasp.org/cheatsheets/Multifactor_Authentication_Cheat_Sheet.html).

Before deployment, manually verify delivery to an approved mailbox, remembered sessions
across a browser restart, and simultaneous guest/member/AV profiles. Those live checks
require the complete sender address, secure credential configuration and chosen AV username.

## Integration rollout and rollback

Back up the congregation and authentication databases before deployment. Deploy the
shared templates and API together: personal availability now uses POST, and the old
mutating GET is rejected (405). Refresh browser pages that were open before deployment.
The release also changes slide refresh/export and announcement duplication to POST,
announcement deletion to DELETE, and live slide reset to POST. Privileged requests
require CSRF tokens. Existing open presentation tabs must be reloaded so their Socket.IO
connections identify their mode. Public display and musician connections are read-only.

Configure the stable AUTH_SECRET, notification sender, Gmail app password, private auth
database path and HTTPS/proxy scheme before live verification. All workers must share
the same secret and authentication database. Re-run the repeatable member import against
the intended roster, create AV credentials using the maintenance command and bootstrap
the first Superuser before testing private pages. Verify each role individually, a
combined-role account, login revocation, direct API calls and read-only public slide views.

If verification fails, stop rollout and revert the integration release to the previous
revision, keeping protected database backups. Existing schema creation is additive; do
not automatically delete or overwrite either database during rollback. Returning to the
legacy profile selector restores editable-cookie identity, not verified authentication.

Local integration checks are in ignored `.auth-tests/test_actual_app.py`,
`.auth-tests/test_ui_integration.py` and `.auth-tests/test_api_integration.py`. They are
intentionally not available through Git. The actual-app suite exercises independent
guest/member/AV sessions, CSRF and self-availability, remembered-cookie restoration,
all-device revocation and public routes. A restored cookie jar is an automated check;
manual testing across a real browser restart is still required.
