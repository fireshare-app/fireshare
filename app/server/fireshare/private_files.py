"""Files in private messages (private_messages.py).

A file is encrypted on the PC that sends it, once, with a key that is only in the message
that goes with it. So what is here is bytes nobody on this server can read, without a name or
a type: the server sees who sends to whom, when, about how much, and which PC picked it up.

An upload is started here (`begin`), arrives in parts, and is sent by the message that names
it (`private_messages.put`). Every copy of that message for a PC that can take files leads to
it, and only those PCs can download it. Once the last of them has it, it is deleted
(`settle`). So is one that waited too long, one whose sender was banned, and an upload that
was given up on.

A file for someone who blocked its sender arrives like any other, as the sender isn't told.
It is deleted when it is sent, and its size goes on counting until it would have expired.

Everything is counted here and nothing is left to the apps: how large a file is, how much of
someone's waits, and how much they send in a day. That day is a ledger by the hour
(PrivateTraffic). A file is counted when it is started, once for each PC it will go to.
"""
import os
import secrets
import time
from datetime import datetime, timedelta
from pathlib import Path

from flask import current_app

from . import db, util

FOLDER = 'private_files'
# One part, up or down. nginx takes 10 MB for any route.
PART_BYTES = 8 * 1024 * 1024
MB = 1024 * 1024
# What encrypting adds to a MB: a tag of 16 bytes for each 64 KB.
TAGS_PER_MB = 16 * 16
# A small file costs a row and a request too.
LEAST = 4096
# Uploads one person can have under way.
MAX_OPEN = 20
# An upload nothing has arrived for in this long was given up on.
ABANDONED = timedelta(hours=24)

# held: nobody will download it any more, but it still counts.
UPLOADING, SENT, HELD = 'uploading', 'sent', 'held'


class Refused(Exception):
    """Why not: a code the app knows, and a sentence for whoever reads it."""
    def __init__(self, code, message, status=400, **extra):
        super().__init__(message)
        self.code, self.message, self.status, self.extra = code, message, status, extra

    def json(self):
        return {'code': self.code, 'error': self.message, **self.extra}


def _gone():
    return Refused('private_file', 'That file is no longer on the server.', 404)


def root():
    return Path(current_app.config['PATHS']['processed']) / FOLDER


def path_of(file_id):
    return root() / file_id


# ---------------------------------------------------------------------------
# Limits
# ---------------------------------------------------------------------------

def most(conf):
    """The largest file someone can send, before it is encrypted. 0: none."""
    from . import upload_limits
    if not conf['private_upload_mb']:
        return 0
    size = min(conf['private_upload_mb'], conf['private_waiting_mb'], conf['private_daily_mb']) * MB
    return min(size, upload_limits.max_bytes() or size)


def _encrypted(size):
    """The most a file of this size can be once it is encrypted."""
    return size + -(-size // MB) * TAGS_PER_MB


def stored_bytes(user_id=None):
    """What there is of these files, counting what is still on its way in."""
    from .models import PrivateFile as F
    q = db.session.query(db.func.coalesce(db.func.sum(F.size), 0))
    return int((q.filter(F.from_user == user_id) if user_id is not None else q.filter(F.state != HELD)).scalar())


def _hour(when):
    return when.replace(minute=0, second=0, microsecond=0)


def sent_today(user_id, now=None):
    from .models import PrivateTraffic as T
    since = _hour((now or datetime.utcnow()) - timedelta(hours=23))
    return int(db.session.query(db.func.coalesce(db.func.sum(T.bytes), 0)).filter(T.user_id == user_id, T.hour >= since).scalar())


def _count(user_id, size, when=None):
    """The caller commits. A negative size gives back what was counted at `when`."""
    db.session.execute(db.text(
        'INSERT INTO private_traffic (user_id, hour, bytes) VALUES (:u, :h, max(0, :n)) '
        'ON CONFLICT (user_id, hour) DO UPDATE SET bytes = max(0, bytes + :n)'
    ).bindparams(db.bindparam('h', type_=db.DateTime)), {'u': user_id, 'h': _hour(when or datetime.utcnow()), 'n': size})


def _check_day(user_id, size, conf):
    if sent_today(user_id) + size > conf['private_daily_mb'] * _encrypted(MB):
        raise Refused('private_day', 'That\'s all you can send in a day on this server. Try again later.', 429)


# ---------------------------------------------------------------------------
# Uploading
# ---------------------------------------------------------------------------

def _takers(user_ids, but):
    """How many PCs of these people can take files, without the one that sends."""
    from .models import PrivateDevice as D
    return D.query.filter(D.user_id.in_(user_ids), D.files.is_(True), D.id != but).count()


def begin(user, device, to_id, size, conf):
    """Take a new upload of `size` encrypted bytes, for someone. Raises Refused."""
    from . import private_messages, storage_usage, upload_limits
    from .models import PrivateFile
    largest = most(conf)
    if not largest:
        raise Refused('private_no_files', 'This server takes no files in private messages.', 403)
    if type(size) is not int or size <= 0:
        raise Refused('private', 'That file could not be read.')
    to, _, wrong = private_messages.recipient(user, to_id)
    if wrong:
        raise Refused(*wrong, 403)
    if size > _encrypted(largest):
        raise Refused('private_large', f'That file is too large. This server takes up to {largest // MB} MB in a private message.', 413)
    if not _takers((to.id,), device.id):
        raise Refused('private_old', 'They need a newer version of Hearth to get files.', 409)
    # One at a time, or two that are started together would both see the last of the room.
    with util.data_file_lock('private-files'):
        if PrivateFile.query.filter_by(from_user=user.id, state=UPLOADING).count() >= MAX_OPEN:
            raise Refused('private_full', 'Too many of your files are still on their way. Try again once some of them are sent.', 409)
        if private_messages.waiting_bytes(user.id) + size > conf['private_waiting_mb'] * _encrypted(MB):
            raise Refused('private_full', private_messages.FULL, 409)
        cost = max(size, LEAST) * _takers((user.id, to.id), device.id)
        _check_day(user.id, cost, conf)
        coming = db.session.query(db.func.coalesce(db.func.sum(PrivateFile.size), 0)).filter_by(state=UPLOADING).scalar()
        root().mkdir(parents=True, exist_ok=True)
        if upload_limits.check_disk(size + int(coming), root()) or storage_usage.reserve(size):
            raise Refused('private_room', 'This server is out of space. Try again later.', 507)
        now = datetime.utcnow()
        file = PrivateFile(id=secrets.token_hex(16), from_user=user.id, from_device=device.id, to_user=to.id, size=size,
                           cost=cost, state=UPLOADING, created_at=now, active_at=now)
        path_of(file.id).touch()
        _count(user.id, cost, now)
        db.session.add(file)
        db.session.commit()
    return file


def uploading(device, file_id):
    """An upload of this PC's that isn't sent yet. Raises Refused."""
    from .models import PrivateFile
    file = db.session.get(PrivateFile, file_id)
    if file is None or file.from_device != device.id or file.state != UPLOADING:
        raise _gone()
    return file


def received(file):
    try:
        return path_of(file.id).stat().st_size
    except FileNotFoundError:
        raise _gone()


def write_part(file, offset, length, stream, conf):
    """Add the next part. Returns how much has arrived. A part whose answer was lost can be
    sent again, and counts again. One that would leave a gap is refused, with where to carry
    on from."""
    from .models import PrivateFile
    there, file_id, size = received(file), file.id, file.size
    if type(offset) is not int or not 0 <= offset <= there:
        raise Refused('offset', 'A part is missing.', 409, received=there)
    if length is None or not 0 < length <= PART_BYTES:
        raise Refused('size', 'This part can\'t be taken.', 413)
    if offset + length > size:
        raise Refused('size', 'This file is larger than it said it was.', 413)
    again = min(length, there - offset)
    if again:
        _check_day(file.from_user, again, conf)
        _count(file.from_user, again)
    file.active_at = datetime.utcnow()
    db.session.commit()
    try:
        with open(path_of(file_id), 'r+b') as f:
            f.seek(offset)
            left = length
            while left and (chunk := stream.read(min(left, MB))):
                f.write(chunk)
                left -= len(chunk)
            there = max(there, f.tell())
    except FileNotFoundError:
        raise _gone()
    # Sent or cancelled while this was arriving.
    if not PrivateFile.query.filter_by(id=file_id, state=UPLOADING).count():
        raise _gone()
    return there


def cancel(file):
    """Whoever sends it changed their mind. What never arrived isn't counted."""
    remove([file])
    db.session.commit()


# ---------------------------------------------------------------------------
# Sending, for private_messages.put
# ---------------------------------------------------------------------------

def to_send(device, to, file_id, uid):
    """The upload this message sends, when all of it is here, or None. One that was sent
    already is found by the same message, which may have had no answer or have more copies."""
    from .models import PrivateFile
    file = db.session.get(PrivateFile, file_id)
    if file is None or (file.from_device, file.to_user) != (device.id, to.id) or file.uid not in (None, uid):
        return None
    if file.state == UPLOADING:
        try:
            return file if received(file) == file.size else None
        except Refused:
            return None
    return file


def sent(file, uid, more):
    """The caller commits, then calls settle."""
    file.uid, file.active_at = uid, datetime.utcnow()
    if not more and file.state == UPLOADING:
        file.state = SENT


# ---------------------------------------------------------------------------
# Downloading
# ---------------------------------------------------------------------------

def _copy_for(device, file_id):
    from . import private_messages as mail
    from .models import PrivateMail as M
    copy = M.query.filter(M.file == file_id, M.to_device == device.id, M.state.in_((mail.WAITING, mail.FETCHING))).first()
    if copy is None:
        raise _gone()
    return copy


def read_part(device, file_id, offset):
    """(a part of it, its whole size), for a PC it is for. Raises Refused."""
    from .models import PrivateMail as M
    copy = _copy_for(device, file_id)
    try:
        with open(path_of(file_id), 'rb') as f:
            size = os.fstat(f.fileno()).st_size
            if type(offset) is not int or not 0 <= offset < size:
                raise Refused('offset', 'There is no such part.', 416)
            length = min(PART_BYTES, size - offset)
            # Enough to lose a few parts on the way, or to start over once.
            allowed = M.query.filter(M.id == copy.id, M.fetched + length <= 2 * size + PART_BYTES).update(
                {M.fetched: M.fetched + length}, synchronize_session=False)
            db.session.commit()
            if not allowed:
                raise Refused('private_often', 'This file was downloaded too many times.', 429)
            f.seek(offset)
            return f.read(length), size
    except FileNotFoundError:
        raise _gone()


def got(device, file_id):
    """This PC has all of it, or doesn't want it. Its sender hears from the service."""
    from . import private_messages as mail
    copy = _copy_for(device, file_id)
    if copy.to_user == copy.from_user:
        db.session.delete(copy)
    else:
        copy.state, copy.body, copy.size = mail.TAKEN, '', 0
    db.session.commit()
    settle([file_id])


# ---------------------------------------------------------------------------
# Deleting
# ---------------------------------------------------------------------------

def _unlink(file_id):
    try:
        path_of(file_id).unlink(missing_ok=True)
    except OSError:
        pass  # Windows, while it is being read. The sweep finds it.


def remove(files):
    """The caller commits."""
    for file in files:
        if file.state == UPLOADING:
            try:
                left = file.size - received(file)
            except Refused:
                left = 0
            if left > 0:
                _count(file.from_user, -(file.cost * left // file.size), file.created_at)
        _unlink(file.id)
        db.session.delete(file)


def settle(file_ids):
    """Delete the ones no PC still has to download. Commits."""
    from . import private_messages as mail
    from .models import PrivateFile, PrivateMail
    # Sorted out by what is true now, whatever else was done meanwhile.
    db.session.commit()
    for file in PrivateFile.query.filter(PrivateFile.id.in_(file_ids), PrivateFile.state != UPLOADING).all():
        states = {s for (s,) in db.session.query(PrivateMail.state).filter_by(file=file.id)}
        if states & {mail.WAITING, mail.FETCHING}:
            continue
        if mail.HELD in states:
            file.state = HELD
            _unlink(file.id)
        else:
            remove([file])
    db.session.commit()


def drop(condition):
    """Delete these files, whoever still waits for them. The caller commits."""
    from .models import PrivateFile
    remove(PrivateFile.query.filter(condition).all())


def sweep(now):
    """Delete uploads that were given up on, files nobody is to have any more, and what has
    no row."""
    from .models import PrivateFile as F, PrivateTraffic as T
    old = now - ABANDONED
    # Some copies went, and the app never came back with the rest.
    F.query.filter(F.state == UPLOADING, F.uid.isnot(None), F.active_at < old).update({F.state: SENT}, synchronize_session=False)
    drop(db.and_(F.state == UPLOADING, F.active_at < old))
    T.query.filter(T.hour < now - timedelta(days=2)).delete(synchronize_session=False)
    db.session.commit()
    settle([i for (i,) in db.session.query(F.id).filter(F.state != UPLOADING)])
    try:
        found = list(os.scandir(root()))
    except OSError:
        return
    known = {i for (i,) in db.session.query(F.id).filter(F.state != HELD)}
    for entry in found:
        if entry.name not in known and entry.stat().st_mtime < time.time() - 3600:
            _unlink(entry.name)
