"""Who can create an account, and when one waits for an administrator.

account_signup: `off` (administrators and invites only), `approval` (anyone may ask, and an
administrator answers) or `open` (anyone, and they are in at once).

Nothing here can tell a person from a program. What `open` has is limits that turn into
approval instead of a refusal, so that people in one house, or a busy evening, only wait:

* per address (an IPv6 network counting as one): so many accounts in so many days;
* in all: so many in an hour, which is what is left against someone with many addresses;
* an address whose account was disabled or deleted, as the next one is likely the same person's.

What an account made this way may do is signup_permissions, and never anything in NEVER_GIVEN.

Before account_signup there was "Let people request an account" (allow_account_requests). A
config.json that has only that goes by it, as does its variable (env_settings.apply), and saving
the new one writes the old one as well (keep_old), so an older version started on the same data
still asks an administrator.
"""
import hashlib
import re
import secrets
from datetime import datetime, timedelta

from . import db
from . import permissions as perms
from .server_invites import NEVER_GIVEN as NEVER_INVITED

MODES = OFF, APPROVAL, OPEN = ('off', 'approval', 'open')
# Uploader in the library, Member in Hearth, and a live room of their own: everything someone does
# with their own things and with others here. What the uploads may take up is
# default_user_storage_limit_gb. DEFAULT_CONFIG has the same list.
DEFAULT_PERMISSIONS = (*perms.OWN_UPLOADS, *perms.HEARTH_MEMBER, perms.LIVE_STREAM)
# Private media is no longer private when anyone can make an account that sees it.
NEVER_GIVEN = NEVER_INVITED | {perms.VIEW_PRIVATE}
MAY_GIVE = tuple(p for p in perms.GRANTABLE_PERMISSIONS if p not in NEVER_GIVEN)

# setting: (default, lowest, highest)
LIMITS = {
    'signup_per_address': (1, 1, 100),
    'signup_days': (7, 1, 365),
    'signup_per_hour': (20, 1, 1000),
}

# Why someone waits though the server is open, for the administrator to go by.
ADDRESS, BUSY, REMOVED = ('address', 'busy', 'removed')
# How long the address of a deleted account is kept, to have the next one from there wait.
REMEMBER_REMOVED = timedelta(days=90)

# What Hearth holds while someone waits, to be signed in with once they are approved.
CLAIM_PREFIX = 'fsw_'
CLAIM_RE = re.compile(r'^fsw_[A-Za-z0-9_-]{43}$')
CLAIM_LASTS = timedelta(days=30)


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------

def _app(config):
    app = config.get('app_config') if isinstance(config, dict) else None
    return app if isinstance(app, dict) else {}


def mode(config):
    """off, approval or open, by this config as read with the variables applied."""
    app = _app(config)
    if app.get('account_signup') in MODES:
        return app['account_signup']
    return APPROVAL if app.get('allow_account_requests') is True else OFF


def _is_limit(value, low, high):
    return isinstance(value, int) and not isinstance(value, bool) and low <= value <= high


def limits(config):
    app = _app(config)
    return {key: app[key] if _is_limit(app.get(key), low, high) else default
            for key, (default, low, high) in LIMITS.items()}


def permissions(config):
    """What a new account gets. Never more than MAY_GIVE, whatever config.json says."""
    chosen = _app(config).get('signup_permissions')
    chosen = chosen if isinstance(chosen, list) else DEFAULT_PERMISSIONS
    return [p for p in MAY_GIVE if p in chosen]


def wrong(config):
    """What is wrong with these settings in a config about to be saved, or None."""
    app = _app(config)
    if app.get('account_signup') not in (None, *MODES):
        return f'account_signup must be one of {", ".join(MODES)}.'
    for key, (_, low, high) in LIMITS.items():
        if app.get(key) is not None and not _is_limit(app[key], low, high):
            return f'{key} must be {low} to {high}.'
    chosen = app.get('signup_permissions')
    if chosen is not None:
        if not isinstance(chosen, list) or not all(isinstance(p, str) for p in chosen):
            return 'signup_permissions must be a list.'
        if set(chosen) - set(MAY_GIVE):
            # Said, not dropped: accounts would otherwise do less than the administrator thinks.
            return 'New accounts can\'t be given some of those permissions: ' + ', '.join(sorted(set(chosen) - set(MAY_GIVE))) + '.'
    return None


def keep_old(config):
    """config (what a settings save writes) with the setting this replaced set to match."""
    app = _app(config)
    if app.get('account_signup') in MODES:
        app['allow_account_requests'] = app['account_signup'] != OFF
    return config


# ---------------------------------------------------------------------------
# Limits
# ---------------------------------------------------------------------------

def reason_to_wait(config, ip, now=None):
    """Why an account from this address waits for an administrator while the server is open:
    ADDRESS, BUSY or REMOVED. None: it doesn't.

    The caller holds the database's write lock (it has flushed the account), so two at the
    same moment can't both be the last one let in."""
    from .models import AccountSignup as S, ServerInviteUse, User
    now = now or datetime.utcnow()
    conf = limits(config)
    here = S.query.filter(S.ip == ip)
    removed = here.filter(S.user_id.is_(None)).first() or here.join(User, User.id == S.user_id).filter(User.disabled.is_(True)).first()
    if removed or (ServerInviteUse.query.filter(ServerInviteUse.ip == ip)
                   .join(User, User.id == ServerInviteUse.user_id).filter(User.disabled.is_(True)).first()):
        return REMOVED
    if here.filter(S.created_at > now - timedelta(days=conf['signup_days'])).count() >= conf['signup_per_address']:
        return ADDRESS
    # Not the ones an administrator let in: approving a few at once would have others wait.
    if S.query.filter(S.approved.isnot(True), S.created_at > now - timedelta(hours=1)).count() >= conf['signup_per_hour']:
        return BUSY
    return None


def record(user, ip, approved=False, claim_hash=None, created_at=None):
    """Note where an account came from, in the caller's transaction."""
    from .models import AccountSignup
    now = datetime.utcnow()
    forget_removed(now)
    db.session.add(AccountSignup(user_id=user.id, ip=ip, created_at=created_at or now, approved=approved,
                                 claim_hash=claim_hash, claim_until=now + CLAIM_LASTS if claim_hash else None,
                                 password_mark=password_mark(user) if claim_hash else None))


def mark_removed(user_id):
    """Before an account is deleted, in the caller's transaction: its address is remembered
    for a while, and no longer whose it was."""
    from .models import AccountSignup as S
    S.query.filter(S.user_id == user_id).update(
        {S.user_id: None, S.removed_at: datetime.utcnow(), S.claim_hash: None}, synchronize_session=False)


def forget_removed(now=None):
    from .models import AccountSignup as S
    S.query.filter(S.user_id.is_(None), db.func.coalesce(S.removed_at, S.created_at) < (now or datetime.utcnow()) - REMEMBER_REMOVED
                   ).delete(synchronize_session=False)


def disable_from(ip):
    """Disable every account made from this address, but administrators', in the caller's
    transaction. Returns their names."""
    from .models import AccountSignup, User
    made = (User.query.join(AccountSignup, AccountSignup.user_id == User.id)
            .filter(AccountSignup.ip == ip, User.admin.isnot(True), User.disabled.isnot(True)).all())
    for user in made:
        user.disabled = True
    return [user.username for user in made]


# ---------------------------------------------------------------------------
# Waiting in Hearth
# ---------------------------------------------------------------------------

def new_claim():
    return CLAIM_PREFIX + secrets.token_urlsafe(32)


def hash_claim(claim):
    return hashlib.sha256(claim.encode('utf-8')).hexdigest()


def is_claim(value):
    return isinstance(value, str) and bool(CLAIM_RE.match(value))


def password_mark(user):
    # Changes with the password, so a claim from before that signs nobody in after it.
    return (user.password or '')[-16:]


def take_claim(row):
    """Use a claim up, in the caller's transaction. False when it was used in the same moment."""
    from .models import AccountSignup as S
    return S.query.filter(S.id == row.id, S.claim_hash == row.claim_hash).update(
        {S.claim_hash: None, S.claim_until: None, S.password_mark: None}, synchronize_session=False) == 1
