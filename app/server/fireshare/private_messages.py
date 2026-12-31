"""Private messages, between two people of this server in Hearth.

They are encrypted on the PC that sends them, for each PC that is to read them, and this
server has none of the keys (the app's crates/core/src/private). What is here is a mailbox:
a copy waits for the PC it is for, and what is in it is deleted as soon as that PC says it has
it. What the server does see is who writes to whom, when, and about how much. A file that
comes with a message is in private_files.py.

A PC (PrivateDevice) registers its public keys, some to use once and one for when those have
run out. It is the app's own and not the sign-in's: an AppSession ends with every change of
password, and what waits for the PC should not be lost with it. The server passes on what
one PC says of another (`approvals`), and can't make that up: it is signed.

Nothing here is worth trusting to the apps. They check every key and signature themselves,
and don't write to a PC that turned up without another one's word for it.
"""
import json
import re
from datetime import datetime, timedelta

from . import db, device_tokens, hearth, private_files
from . import permissions as perms
from .failure_throttle import FailureThrottle

MAX_ONE_TIME = 100
MAX_APPROVALS = 30
# How many of one PC's keys to use once an account gets in a day. After those it gets the one
# for when there are none left, so nobody can use up what is there for everyone else.
CLAIMS_A_DAY = 10
_claims = FailureThrottle('private_keys', window=86400)
# What a message may take, encrypted and padded, and in how many copies one frame has them.
MAX_BODY = 24 * 1024
MAX_COPIES = 12
MAX_FRAME = 320 * 1024
# A row costs something too, however little is in it.
ROW_BYTES = 200
BATCH = 30

KEY_RE = re.compile(r'^[A-Za-z0-9+/]{43}\Z')
SIGNATURE_RE = re.compile(r'^[A-Za-z0-9+/]{86}\Z')
KEY_ID_RE = re.compile(r'^[A-Za-z0-9+/_-]{1,16}\Z')
BODY_RE = re.compile(r'^[A-Za-z0-9+/]+\Z')
UID_RE = re.compile(r'^[0-9a-f]{32}\Z')

# What becomes of a copy. `held` never goes out: who it was for has blocked who sent it, who
# isn't told so. `fetching`: the PC has the message, and not yet the file that is with it.
WAITING, HELD, FETCHING, TAKEN, EXPIRED = 'waiting', 'held', 'fetching', 'taken', 'expired'
EVERYONE, KNOWN = 'everyone', 'known'
BLOCKED, ALLOWED = 'blocked', 'allowed'

FULL = 'Too much of what you sent hasn\'t been picked up yet. Try again once some of it was.'


def _text(value, pattern):
    return value if isinstance(value, str) and pattern.match(value) else None


def _signed_key(value):
    """A key to use once, as it is kept: {'id', 'key', 'sig'}, or None."""
    if not isinstance(value, dict):
        return None
    out = {'id': _text(value.get('id'), KEY_ID_RE), 'key': _text(value.get('key'), KEY_RE),
           'sig': _text(value.get('sig'), SIGNATURE_RE)}
    return out if all(out.values()) else None


# ---------------------------------------------------------------------------
# PCs and their keys
# ---------------------------------------------------------------------------

def device_of(session):
    """The PrivateDevice of a signed-in device, or None before it has one."""
    from .models import PrivateDevice
    return PrivateDevice.query.filter_by(session_id=session.id, user_id=session.user_id).first()


def register(session, body):
    """Put a PC's keys here, or bring them up to date. (the device, None) or (None, why not)."""
    from .models import PrivateDevice, PrivateKey
    curve, ed = _text(body.get('curve'), KEY_RE), _text(body.get('ed'), KEY_RE)
    sig, fallback = _text(body.get('sig'), SIGNATURE_RE), _signed_key(body.get('fallback'))
    once = body.get('one_time')
    once = [_signed_key(k) for k in once] if isinstance(once, list) and len(once) <= MAX_ONE_TIME else None
    if not (curve and ed and sig and fallback) or once is None or None in once:
        return None, 'Those keys could not be read.'
    device = PrivateDevice.query.filter_by(ed=ed).first()
    if device is not None and (device.user_id != session.user_id or device.curve != curve):
        return None, 'Those keys are another account\'s.'
    now = datetime.utcnow()
    # One for each sign-in, and SQLite gives a new sign-in the number of an old one.
    PrivateDevice.query.filter(PrivateDevice.session_id == session.id, PrivateDevice.ed != ed).update(
        {PrivateDevice.session_id: None}, synchronize_session=False)
    if device is None:
        device = PrivateDevice(user_id=session.user_id, curve=curve, ed=ed, created_at=now, approvals='[]')
        db.session.add(device)
    device.session_id, device.name, device.sig, device.seen_at = session.id, session.name, sig, now
    device.fallback, device.files = json.dumps(fallback), body.get('files') is True
    db.session.flush()
    have = {k for (k,) in db.session.query(PrivateKey.key_id).filter_by(device_id=device.id)}
    for key in once[:max(0, MAX_ONE_TIME - len(have))]:
        if key['id'] not in have:
            have.add(key['id'])
            db.session.add(PrivateKey(device_id=device.id, key_id=key['id'], key=key['key'], sig=key['sig']))
    db.session.commit()
    return device, None


def keys_left(device):
    from .models import PrivateKey
    return PrivateKey.query.filter_by(device_id=device.id).count()


def claim(device_ids, by):
    """A key for the account `by` to start talking to each of these PCs with: one that is then
    gone, or the one for when there are none left. {device: key}"""
    from .models import PrivateDevice, PrivateKey
    out = {}
    for device in PrivateDevice.query.filter(PrivateDevice.id.in_(device_ids)).all():
        limits = ((f'{by}|{device.id}', CLAIMS_A_DAY),)
        some = 0 if _claims.retry_after(limits) else 5
        for key in PrivateKey.query.filter_by(device_id=device.id).order_by(PrivateKey.id).limit(some).all():
            # Two may ask at the same moment, and only one of them deletes it.
            if PrivateKey.query.filter_by(id=key.id).delete(synchronize_session=False) == 1:
                out[device.id] = {'id': key.key_id, 'key': key.key, 'sig': key.sig}
                _claims.record_failure(limits)
                break
        else:
            out[device.id] = json.loads(device.fallback)
    db.session.commit()
    return out


def devices_json(user_ids, own=None):
    """{user: [PC]}. A PC's name is told only to whom it belongs."""
    from .models import PrivateDevice
    out = {uid: [] for uid in user_ids}
    for d in PrivateDevice.query.filter(PrivateDevice.user_id.in_(user_ids)).order_by(PrivateDevice.id).all():
        out[d.user_id].append(d.json() | ({'name': d.name, 'seen_at': d.seen_at.isoformat() + 'Z'} if d.user_id == own else {}))
    return out


def approve(by, device, sig):
    """`by`'s word for another PC of the same account. False when it isn't one."""
    if by is None or device is None or by.id == device.id or by.user_id != device.user_id or not _text(sig, SIGNATURE_RE):
        return False
    known = [a for a in json.loads(device.approvals) if a['by'] != by.ed]
    device.approvals = json.dumps((known + [{'by': by.ed, 'sig': sig}])[-MAX_APPROVALS:])
    db.session.commit()
    return True


def forget_devices(condition):
    """Take these PCs off, with their keys and what waits for them. The caller commits."""
    from .models import PrivateDevice, PrivateFile, PrivateKey, PrivateMail
    ids = [i for (i,) in db.session.query(PrivateDevice.id).filter(condition).all()]
    if ids:
        # What they were to download, and what they were still sending.
        files = {f for (f,) in db.session.query(PrivateMail.file).filter(PrivateMail.to_device.in_(ids), PrivateMail.file.isnot(None))}
        private_files.drop(db.and_(PrivateFile.from_device.in_(ids), PrivateFile.state == private_files.UPLOADING))
        PrivateKey.query.filter(PrivateKey.device_id.in_(ids)).delete(synchronize_session=False)
        # Receipts of what they sent have nobody left to go to.
        PrivateMail.query.filter(db.or_(PrivateMail.to_device.in_(ids), db.and_(
            PrivateMail.from_device.in_(ids), PrivateMail.state.in_((TAKEN, EXPIRED))))).delete(synchronize_session=False)
        PrivateDevice.query.filter(PrivateDevice.id.in_(ids)).delete(synchronize_session=False)
        private_files.settle(files)
    return len(ids)


def signed_out(session):
    """Someone signed this device out, and it isn't one that comes back by itself."""
    from .models import PrivateDevice
    forget_devices(db.and_(PrivateDevice.session_id == session.id, PrivateDevice.user_id == session.user_id))


def forget_account(user_id):
    """Before an account goes: account_rows deletes what names it, and the one-time keys name
    only the PC."""
    from .models import PrivateDevice, PrivateFile
    forget_devices(PrivateDevice.user_id == user_id)
    private_files.drop(db.or_(PrivateFile.from_user == user_id, PrivateFile.to_user == user_id))


# ---------------------------------------------------------------------------
# Who may write to whom
# ---------------------------------------------------------------------------

def _marked(user_id, other_id):
    from .models import PrivatePerson
    row = db.session.get(PrivatePerson, (user_id, other_id))
    return row.kind if row else None


def mark(user_id, other_id, kind):
    """The caller commits."""
    from .models import PrivatePerson
    row = db.session.get(PrivatePerson, (user_id, other_id))
    if kind is None:
        if row:
            db.session.delete(row)
    elif row:
        row.kind = kind
    else:
        db.session.add(PrivatePerson(user_id=user_id, other_id=other_id, kind=kind))


def set_who(user, who, known=()):
    """Who may write to someone. `known` are the people their app has conversations with,
    which the server keeps only for as long as it is asked to turn others away."""
    from .models import PrivatePerson, User
    PrivatePerson.query.filter_by(user_id=user.id, kind=ALLOWED).delete(synchronize_session=False)
    user.private_from = KNOWN if who == KNOWN else None
    if who == KNOWN:
        kept = {o for (o,) in db.session.query(PrivatePerson.other_id).filter_by(user_id=user.id)}
        there = {i for (i,) in db.session.query(User.id).filter(User.id.in_(known))} if known else set()
        for other in there - kept - {user.id}:
            db.session.add(PrivatePerson(user_id=user.id, other_id=other, kind=ALLOWED))
    db.session.commit()


# ---------------------------------------------------------------------------
# The mailbox
# ---------------------------------------------------------------------------

def _copies(value):
    if not isinstance(value, list) or not 1 <= len(value) <= MAX_COPIES:
        return None
    out = {}
    for c in value:
        if (not isinstance(c, dict) or type(c.get('device')) is not int or type(c.get('kind')) is not int
                or c['kind'] not in (0, 1) or not isinstance(c.get('body'), str) or len(c['body']) > MAX_BODY
                or not BODY_RE.match(c['body']) or c['device'] in out):
            return None
        out[c['device']] = c
    return out


def recipient(user, to_id):
    """(who it is for, how they marked `user`, None), or (None, None, (code, why not)). That
    they blocked `user` isn't among the reasons: nobody is told."""
    from .models import User
    to = db.session.get(User, to_id) if type(to_id) is int else None
    if to is None or to.id == user.id or to.disabled or not to.can(perms.USE_ROOMS):
        return None, None, ('private_gone', 'They\'re no longer on this server.')
    if not to.can(perms.PRIVATE_MESSAGES):
        return None, None, ('private_closed', 'They can\'t get private messages here.')
    if _marked(user.id, to.id) == BLOCKED:
        return None, None, ('private_blocked', 'You blocked them.')
    how = _marked(to.id, user.id)
    if to.private_from == KNOWN and how is None:
        return None, None, ('private_closed', 'They only take private messages from people they\'ve written to.')
    return to, how, None


def waiting_bytes(user_id=None):
    """What waits to be picked up, files included."""
    from .models import PrivateMail
    q = db.session.query(db.func.coalesce(db.func.sum(PrivateMail.size), 0)).filter(PrivateMail.state.in_((WAITING, HELD)))
    return int((q.filter(PrivateMail.from_user == user_id) if user_id is not None else q).scalar()) + private_files.stored_bytes(user_id)


def put(user, device, msg, conf):
    """Put the copies of one message where they wait. (the PCs they are for, None), or
    (None, (code, what is wrong)). Sending the same again changes nothing, so an app that
    doesn't know whether it arrived does that. `file` is the upload it sends, and `more` says
    that other copies of it follow."""
    from .models import PrivateDevice, PrivateMail
    uid, copies = _text(msg.get('id'), UID_RE), _copies(msg.get('copies'))
    seen = msg.get('seen')
    if uid is None or copies is None or not isinstance(seen, list) or not all(type(i) is int for i in seen):
        return None, ('private', 'That message could not be read.')
    file_id = msg.get('file')
    if file_id is not None and _text(file_id, UID_RE) is None:
        return None, ('private', 'That message could not be read.')
    to, how, wrong = recipient(user, msg.get('to'))
    if wrong:
        return None, wrong
    pcs = {d.id: d for d in PrivateDevice.query.filter(PrivateDevice.user_id.in_((user.id, to.id))).all()}
    there = {i: d.user_id for i, d in pcs.items()}
    # The app wrote to the PCs it knew of. When there are others by now it has to look at them
    # first, and tell whoever is writing if one is a stranger.
    if set(there) != set(seen) | {device.id} or not set(copies) <= set(there) or device.id in copies:
        return None, ('private_devices', 'Someone\'s PCs changed. Try again.')
    known = {d for (d,) in db.session.query(PrivateMail.to_device).filter_by(uid=uid, from_device=device.id)}
    new = [c for i, c in copies.items() if i not in known]
    most = conf['private_waiting_mb'] * 1024 * 1024
    if waiting_bytes(user.id) + sum(len(c['body']) + ROW_BYTES for c in new) > most:
        return None, ('private_full', FULL)
    file = private_files.to_send(device, to, file_id, uid) if file_id else None
    # With no copy left to put here it may well be gone: everyone has it.
    if file_id and file is None and new:
        return None, ('private_file', 'That file is no longer on the server.')
    if user.private_from == KNOWN and _marked(user.id, to.id) is None:
        mark(user.id, to.id, ALLOWED)
    now = datetime.utcnow()
    for c in new:
        held = how == BLOCKED and there[c['device']] == to.id
        db.session.add(PrivateMail(
            to_device=c['device'], to_user=there[c['device']], from_user=user.id, from_device=device.id, uid=uid, kind=c['kind'],
            # Nobody will read it, so it isn't kept either.
            body='' if held else c['body'], size=len(c['body']) + ROW_BYTES, state=HELD if held else WAITING, created_at=now,
            # A PC that can't take files gets the message alone, which then says so.
            file=file.id if file and pcs[c['device']].files else None, fetched=0))
    if file:
        private_files.sent(file, uid, msg.get('more') is True)
    db.session.commit()
    if file:
        private_files.settle([file_id])
    return {c['device'] for c in new}, None


def waiting_for(device_id, after, limit=BATCH):
    from .models import PrivateMail
    return (PrivateMail.query.filter(PrivateMail.to_device == device_id, PrivateMail.state == WAITING, PrivateMail.id > after)
            .order_by(PrivateMail.id).limit(limit).all())


def _whole_numbers(value, most=500):
    return value if isinstance(value, list) and len(value) <= most and all(type(i) is int for i in value) else []


def take(device_id, ids):
    """This PC has these: what was in them goes now. The sender is told, which its other copies
    of what it wrote itself need not be. With a file, that is once the PC has that as well
    (private_files.got)."""
    from .models import PrivateMail
    rows = PrivateMail.query.filter(PrivateMail.id.in_(_whole_numbers(ids)), PrivateMail.to_device == device_id,
                                    PrivateMail.state == WAITING).all()
    senders = set()
    for m in rows:
        if m.file is not None:
            m.state, m.body, m.size = FETCHING, '', 0
        elif m.to_user == m.from_user:
            db.session.delete(m)
        else:
            m.state, m.body, m.size = TAKEN, '', 0
            senders.add(m.from_device)
    db.session.commit()
    return senders


def receipts_for(device_id, limit=500):
    from .models import PrivateMail
    rows = (PrivateMail.query.filter(PrivateMail.from_device == device_id, PrivateMail.state.in_((TAKEN, EXPIRED)))
            .order_by(PrivateMail.id).limit(limit).all())
    return [{'n': m.id, 'id': m.uid, 'device': m.to_device, 'is': m.state} for m in rows]


def files_taken(device_ids):
    """{receipt: the PC that sent it}, of the messages with a file that arrived in full."""
    from .models import PrivateMail
    return dict(db.session.query(PrivateMail.id, PrivateMail.from_device).filter(
        PrivateMail.from_device.in_(device_ids), PrivateMail.state == TAKEN, PrivateMail.file.isnot(None)).all()) if device_ids else {}


def told(device_id, ids):
    """The sender knows what became of these, so nothing of them is left."""
    from .models import PrivateMail
    PrivateMail.query.filter(PrivateMail.id.in_(_whole_numbers(ids)), PrivateMail.from_device == device_id,
                             PrivateMail.state.in_((TAKEN, EXPIRED))).delete(synchronize_session=False)
    db.session.commit()


def drop_from(user_id):
    """What someone sent that nobody has yet, for when they are banned. The caller commits."""
    from .models import PrivateFile, PrivateMail
    PrivateMail.query.filter(PrivateMail.from_user == user_id, PrivateMail.state.in_((WAITING, HELD, FETCHING))).delete(
        synchronize_session=False)
    private_files.drop(PrivateFile.from_user == user_id)


def sweep(conf=None):
    """Delete what waited too long, and the PCs that are gone. Returns how many messages."""
    from .models import AppSession, PrivateDevice, PrivateMail
    conf, now = conf or hearth.settings(), datetime.utcnow()
    old = now - timedelta(days=conf['private_keep_days'])
    late = PrivateMail.query.filter(PrivateMail.state.in_((WAITING, HELD, FETCHING)), PrivateMail.created_at < old)
    late.filter(PrivateMail.to_user == PrivateMail.from_user).delete(synchronize_session=False)
    gone = late.update({'state': EXPIRED, 'body': '', 'size': 0}, synchronize_session=False)
    # Nobody came back to hear of these.
    PrivateMail.query.filter(PrivateMail.state.in_((TAKEN, EXPIRED)),
                             PrivateMail.created_at < old - timedelta(days=60)).delete(synchronize_session=False)
    # A PC stays while its sign-in does, and for a while after: a changed password ends that.
    good = {s.id: s.user_id for s in AppSession.query.all() if device_tokens.is_current(s, now)}
    # By account too, as SQLite gives the number of a sign-in that ended to someone else's.
    for d in PrivateDevice.query.all():
        if good.get(d.session_id) == d.user_id:
            d.seen_at = now
    db.session.flush()
    left = [d.id for d in PrivateDevice.query.all() if good.get(d.session_id) != d.user_id and d.seen_at < old]
    if left:
        forget_devices(PrivateDevice.id.in_(left))
    db.session.commit()
    private_files.sweep(now)
    return gone
