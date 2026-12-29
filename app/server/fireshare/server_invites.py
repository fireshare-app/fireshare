"""Links that create accounts: whoever opens one picks a name and a password and is in.

An invite is a credential, so it is kept like one. The code is 128 random bits, stored
only as its sha256, and sits after the # of its link, a part browsers don't send: it
never reaches an access log, an analytics script or a chat app that opens links to
preview them.

An invite never hands out more than its maker has, nor anything in NEVER_GIVEN. That is
checked when it is made and again each time it is used, so it follows what its maker
loses, and it stops working with their account or their right to invite.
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
# New accounts from one address in an hour.
ACCOUNTS_PER_HOUR = 5

# Never given by an invite, whoever makes it: reach over other people's media, over the
# library's setup, over what others say, and over who else gets in.
NEVER_GIVEN = frozenset({
    perms.EDIT_ANY, perms.DELETE_ANY, perms.MANAGE_GAMES, perms.MANAGE_LIBRARY, perms.MANAGE_COLLECTIONS,
    perms.MANAGE_ROOMS, perms.MODERATE_LIVE_CHAT, perms.MODERATE_COMMENTS, perms.INVITE_PEOPLE,
})
DEFAULT_PERMISSIONS = (perms.VIEW_PRIVATE, perms.UPLOAD, perms.EDIT_OWN, perms.DELETE_OWN,
                       perms.USE_ROOMS, perms.SHARE_SCREEN)


def hash_code(code):
    return hashlib.sha256(code.encode('utf-8')).hexdigest()


def new_code():
    return secrets.token_urlsafe(16)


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
    if not isinstance(code, str) or not CODE_RE.match(code):
        return None, None
    invite = ServerInvite.query.filter_by(code_hash=hash_code(code)).first()
    if (invite is None or invite.revoked_at is not None or invite.uses >= invite.max_uses
            or invite.expires_at <= datetime.utcnow()):
        return None, None
    maker = db.session.get(User, invite.created_by)
    if maker is None or not maker.can(perms.INVITE_PEOPLE):
        return None, None
    return invite, maker


def take_use(invite):
    """Count one use, in the caller's transaction. False when the last one went to someone
    else since: the check and the count are one statement, so two people can't share it."""
    from .models import ServerInvite as I
    now = datetime.utcnow()
    return I.query.filter(I.id == invite.id, I.uses < I.max_uses, I.revoked_at.is_(None), I.expires_at > now).update(
        {I.uses: I.uses + 1}, synchronize_session=False) == 1


def active_count(user):
    from .models import ServerInvite as I
    return I.query.filter(I.created_by == user.id, I.revoked_at.is_(None), I.uses < I.max_uses,
                          I.expires_at > datetime.utcnow()).count()


def too_many_accounts(ip):
    from .models import ServerInviteUse as U
    return U.query.filter(U.ip == ip, U.created_at > datetime.utcnow() - timedelta(hours=1)).count() >= ACCOUNTS_PER_HOUR
