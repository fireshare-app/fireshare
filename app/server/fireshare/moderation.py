"""What live chat and video comments share: who may not speak, and which words they
don't take.

Timeouts and bans (LiveChatRestriction) are on an account, or for a guest on an IP
address, and hold in every room and under every video. The blocked words are the server's
one list (Settings > Comments & chat).
"""
import re
import unicodedata
from datetime import datetime, timedelta

from . import db, permissions

SECTION = 'community'
MAX_WORDS = 500
MAX_WORD_LENGTH = 60

BLOCKED_TEXT = 'Not sent: it has a word this server blocks. Change it and try again.'

# Digits and signs people type for a letter. 1, ! and | stand for an i or an l, so a word
# with one is read both ways.
_SWAPS = {'0': 'o', '3': 'e', '4': 'a', '@': 'a', '5': 's', '$': 's', '7': 't', '+': 't', '8': 'b', '9': 'g'}
_SWAPS = [str.maketrans({**_SWAPS, '1': c, '!': c, '|': c}) for c in 'il']


def settings(config=None):
    """The `community` section of config.json, with defaults for anything missing."""
    from .constants import DEFAULT_CONFIG
    if config is None:
        from .api.helpers import load_config
        try:
            config = load_config()
        except (OSError, ValueError):
            config = {}
    raw = config.get(SECTION) if isinstance(config, dict) else None
    out = dict(DEFAULT_CONFIG[SECTION])
    if isinstance(raw, dict):
        out.update({k: raw[k] for k in out if k in raw})
    out['comments'] = bool(out['comments'])
    out['guests_can_comment'] = bool(out['guests_can_comment'])
    out['blocked_words'] = clean_words(out['blocked_words'])
    return out


def clean_words(words):
    """The blocked words as they are kept: trimmed, in lower case, each once."""
    out = []
    for word in words if isinstance(words, (list, tuple)) else ():
        word = ' '.join(str(word).split()).lower()[:MAX_WORD_LENGTH].strip()
        if word and word not in out:
            out.append(word)
    return out[:MAX_WORDS]


def _plain(text):
    """Text without accents, invisible characters or capitals."""
    text = unicodedata.normalize('NFKD', str(text))
    return ''.join(c for c in text if not unicodedata.combining(c)
                   and unicodedata.category(c) != 'Cf').lower()


def _readings(token):
    """Every way one word, as typed, may read: as it stands ("$hit"), without the
    punctuation around it ("word!"), and without any ("w.o.r.d")."""
    edges = re.sub(r'^\W+|\W+$', '', token)
    return {r.translate(swaps) for r in (token, edges, re.sub(r'[\W_]+', '', token)) if r for swaps in _SWAPS}


def blocked(text, words):
    """Whether `text` has one of the blocked words or phrases in it, as whole words, in
    any case and with the usual swaps (g4rbage)."""
    if not words:
        return False
    plain = _plain(text)
    # Split at spaces, and at the punctuation inside a run of them too ("this,that").
    phrases = [[_readings(p) for p in _plain(word).split()] for word in words]
    for apart in (r'\s+', r'[\W_]+'):
        said = [_readings(t) for t in re.split(apart, plain) if t]
        for phrase in phrases:
            if phrase and any(all(p & said[i + k] for k, p in enumerate(phrase))
                              for i in range(len(said) - len(phrase) + 1)):
                return True
    return False


def active_restrictions():
    """Every timeout and ban in force now."""
    from .models import LiveChatRestriction as R
    return R.query.filter(db.or_(R.until.is_(None), R.until > datetime.utcnow())).all()


class NameRefused(Exception):
    """Why a guest can't go by a name."""
    def __init__(self, text, status=400):
        super().__init__(text)
        self.code = 'name'
        self.status = status


def guest_name(raw):
    """A guest's nickname, checked: not one an account here uses, nor with a blocked word."""
    from . import live_streaming as live
    from .models import User
    name = live.clean_guest_name(raw)
    if not name:
        raise NameRefused('Use 1-24 letters, digits, spaces, dots, dashes or underscores.')
    # Nor an account's display name, which is what is shown for it.
    if User.query.filter(db.or_(db.func.lower(User.username) == name.lower(),
                                db.func.lower(User.display_name) == name.lower())).first() is not None:
        raise NameRefused('That name belongs to an account here. Pick another, or sign in.', 409)
    if blocked(name, settings()['blocked_words']):
        raise NameRefused('That name has a word this server blocks. Pick another.')
    return name


# ---------------------------------------------------------------------------
# Who moderates, and whom
# ---------------------------------------------------------------------------

MODERATE = (permissions.MODERATE_LIVE_CHAT, permissions.MODERATE_COMMENTS, permissions.MODERATE_ROOMS)


def is_moderator(user, *may):
    """An administrator, or an account with one of these permissions: by default, any
    of those for moderating."""
    if user is None or getattr(user, 'disabled', False):
        return False
    return bool(user.admin) or any(user.can(p) for p in may or MODERATE)


def badge(user):
    """An account's role as shown beside its name: admin, mod or user."""
    return 'admin' if user.admin else 'mod' if is_moderator(user) else 'user'


def may_restrict_account(user, target):
    """Whether `user`, who moderates somewhere, may time out or ban this account. It holds
    in every chat and under every video, so nobody does it to an administrator, and only an
    administrator to a moderator."""
    if target is None or target.admin:
        return False
    return user.admin or not is_moderator(target)


def sees_all(user):
    """Whether they may see everyone who is timed out or banned."""
    from . import live_streaming as live
    return is_moderator(user) or live.can_stream(user)


def may_lift(user, restriction):
    """Whether this account may lift a timeout or ban, never its own: administrators any;
    moderators any but one on a moderator; anyone else (a streamer, an uploader) only the
    ones they made."""
    from .models import User
    if user is None or not getattr(user, 'is_authenticated', False) or getattr(user, 'disabled', False):
        return False
    if restriction.user_id is not None and restriction.user_id == user.id:
        return False
    if user.admin:
        return True
    if is_moderator(user):
        target = db.session.get(User, restriction.user_id) if restriction.user_id is not None else None
        return not is_moderator(target)
    return restriction.created_by is not None and restriction.created_by == user.id


def restrict(user_id, ip, name, seconds=None, by=None):
    """Time out an account, or a guest by address, or ban them without `seconds`."""
    from .models import LiveChatRestriction as R
    now = datetime.utcnow()
    r = R(kind='ban' if seconds is None else 'timeout', user_id=user_id, ip=ip if user_id is None else None, name=name,
          until=now + timedelta(seconds=seconds) if seconds is not None else None, created_at=now, created_by=by)
    db.session.add(r)
    db.session.commit()
    return r


def restriction_for(user_id, ip, active=None):
    """The timeout or ban on this account, or on this guest's address: {kind, until}, or
    None. A ban comes before any timeout, and the longest timeout before others. `active`
    is active_restrictions(), when the caller checks many people."""
    if user_id is None and not ip:
        return None
    if active is None:
        from .models import LiveChatRestriction as R
        who = R.user_id == user_id if user_id is not None else db.and_(R.user_id.is_(None), R.ip == ip)
        active = R.query.filter(db.or_(R.until.is_(None), R.until > datetime.utcnow()), who).all()
    rows = [r for r in active if (r.user_id == user_id if user_id is not None else r.user_id is None and r.ip == ip)]
    if not rows:
        return None
    r = next((r for r in rows if r.kind == 'ban'), None) or max(rows, key=lambda r: r.until)
    return {'kind': r.kind, 'until': r.until.isoformat() + 'Z' if r.until else None}
