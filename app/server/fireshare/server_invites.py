"""Links that create accounts: whoever opens one picks a name and a password and is in.

An invite is a credential, so it is kept like one. The code is 128 random bits, stored
only as its sha256, and sits after the # of its link, a part browsers don't send: it
never reaches an access log, an analytics script or a chat app that opens links to
preview them.

An invite never hands out more than its maker has, nor anything in NEVER_GIVEN. That is
checked when it is made and again each time it is used, so it follows what its maker
loses, and it stops working with their account or their right to invite.

A permanent one has a code its maker chose, to be easy to remember and to put where people
find it. That is no secret, so it is kept as it is and can be read again. It has no end and
no number of uses, only a switch: revoked_at is when it was turned off.
"""
import hashlib
import re
import secrets
from datetime import datetime, timedelta

from . import db
from . import permissions as perms

CODE_RE = re.compile(r'^[A-Za-z0-9_-]{22}$')
DEFAULT_USES, MAX_USES = 5, 100
DEFAULT_DAYS, MAX_DAYS = 7, 30
MAX_ACTIVE = 20
# The code of a permanent one, whatever its case.
LINK_MIN, LINK_MAX = 3, 32
LINK_RE = re.compile(r'^[a-z0-9][a-z0-9_-]{1,30}[a-z0-9]$')
# What a permanent one has for the limits that others have, so that both count the same way.
NO_END, NO_LIMIT = datetime(9999, 1, 1), 2 ** 31 - 1
# New accounts from one address in an hour.
ACCOUNTS_PER_HOUR = 5

# Never given by an invite, whoever makes it: reach over other people's media, over the
# library's setup, over what others say, and over who else gets in.
NEVER_GIVEN = frozenset({
    perms.EDIT_ANY, perms.DELETE_ANY, perms.MANAGE_GAMES, perms.MANAGE_LIBRARY, perms.MANAGE_COLLECTIONS,
    perms.MODERATE_ROOMS, perms.MANAGE_ROOMS, perms.MANAGE_HEARTH, perms.MODERATE_LIVE_CHAT, perms.MODERATE_COMMENTS,
    perms.INVITE_PEOPLE, perms.PERMANENT_INVITES,
})
# What a new account gets unless the invite's maker picks otherwise.
DEFAULT_PERMISSIONS = perms.PRESETS['hearth']


def hash_code(code):
    return hashlib.sha256(code.encode('utf-8')).hexdigest()


def new_code():
    return secrets.token_urlsafe(16)


def clean_link(value):
    """The code someone chose for a permanent invite as it is kept, or None if it can't be one."""
    value = value.strip().lower() if isinstance(value, str) else ''
    return value if LINK_RE.match(value) else None


def may_give(user):
    """The permissions this account may put in an invite."""
    return [p for p in perms.GRANTABLE_PERMISSIONS if p not in NEVER_GIVEN and user.can(p)]


def permissions_of(invite, maker):
    """What an account made with this invite gets now."""
    allowed = set(may_give(maker))
    return sorted(p for p in perms.parse_permissions(invite.permissions) if p in allowed)


def find(code):
    """(invite, its maker) while the invite works, else (None, None). There is one answer
    for a code that is wrong, used up, expired or revoked."""
    from .models import ServerInvite, User
    if not isinstance(code, str):
        return None, None
    invite = ServerInvite.query.filter_by(code_hash=hash_code(code)).first() if CODE_RE.match(code) else None
    if invite is None and clean_link(code):
        invite = ServerInvite.query.filter_by(link=clean_link(code)).first()
    if (invite is None or invite.revoked_at is not None or invite.uses >= invite.max_uses
            or invite.expires_at <= datetime.utcnow()):
        return None, None
    maker = db.session.get(User, invite.created_by)
    if maker is None or not maker.can(perms.PERMANENT_INVITES if invite.link else perms.INVITE_PEOPLE):
        return None, None
    return invite, maker


def take_use(invite):
    """Count one use, in the caller's transaction. False when the last one went to someone
    else since: the check and the count are one statement, so two people can't share it."""
    from .models import ServerInvite as I
    now = datetime.utcnow()
    return I.query.filter(I.id == invite.id, I.uses < I.max_uses, I.revoked_at.is_(None), I.expires_at > now).update(
        {I.uses: I.uses + 1}, synchronize_session=False) == 1


def listed():
    """The filter for the invites that are shown: those that work, and permanent ones that are
    turned off, which can be turned on again."""
    from .models import ServerInvite as I
    return db.or_(I.link.isnot(None), db.and_(I.revoked_at.is_(None), I.expires_at > datetime.utcnow()))


def active_count(user):
    from .models import ServerInvite as I
    return I.query.filter(I.created_by == user.id, listed(), I.uses < I.max_uses).count()


def too_many_accounts(ip):
    from .models import ServerInviteUse as U
    return U.query.filter(U.ip == ip, U.created_at > datetime.utcnow() - timedelta(hours=1)).count() >= ACCOUNTS_PER_HOUR
