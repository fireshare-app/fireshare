"""How much each account's uploads take up, and the optional limit on it.

An account's uploads are the videos and images it uploaded: the files themselves,
not the posters and transcodes made from them (STORAGE_LIMIT_GB counts those, for
the library as a whole). Its limit is the one an administrator set on it (Settings
> Users), else the server's default for accounts
(app_config.default_user_storage_limit_gb), else none. Administrators are outside
the default, and take a limit only when one is set on their account. Uploads that
would take an account past its limit are refused with 507, as the library's limit
refuses them. An anonymous upload has no account, so only the library's limit
holds it.

What an account has stored is read from the database: the size the scan recorded
for each of its videos and images. An upload has no row until its scan has run, so
what is on its way in is kept here in the meantime, in a small file in the data
directory that every gunicorn worker shares:

* a reservation for each upload in progress, made as its bytes arrive (reserve),
  one per request, or one per chunked upload that its parts add to;
* then a settled entry for the saved file (settle), which lasts until the scan has
  made its row, so the file is never counted twice or not at all.

The check and the count are one step under the file's lock, so uploads that arrive
together can't each take the last of the room. A request that ends in an error
hands back what it reserved (release_reserved).
"""
import fcntl
import glob
import json
import os
import threading
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

from flask import Response, current_app, g, has_request_context
from flask_login import current_user

from . import logger
from .storage_usage import GIB, pretty_size

_STATE_FILE = 'user_storage.json'
_lock = threading.Lock()
# Used only when the shared file can't be opened.
_memory = {}

# How long a reservation lasts without its upload finishing: a request that died
# before it could hand its bytes back. Longer than any single request runs.
_REQUEST_HOLD_SECONDS = 60 * 60
# A chunked upload's reservation is renewed by each part, and one that has gone
# quiet (a closed tab, a lost connection) lets its room go after this long, so the
# account is not held to an upload that is never coming. A slow upload whose next
# part takes longer picks up where it was: reserve counts its parts on disk again.
_CHUNKED_HOLD_SECONDS = 15 * 60
# A saved file whose scan never made a row for it stops counting after this long.
_SETTLED_HOLD_SECONDS = 60 * 60


def default_limit_bytes():
    """The limit accounts have when none is set on them, in bytes, or None."""
    from .api.helpers import load_config
    try:
        limit_gb = load_config().get('app_config', {}).get('default_user_storage_limit_gb') or 0
        limit_gb = float(limit_gb)
    except Exception:
        return None
    return int(limit_gb * GIB) if limit_gb > 0 else None


def limit_bytes(user, default=...):
    """The limit on this account's uploads in bytes, or None when it has none.

    default is the server's default when the caller has it already (a list of
    accounts reads it once)."""
    if user is None:
        return None
    own = user.storage_limit_bytes
    if own is not None:
        return own if own > 0 else None
    if user.admin:
        return None
    return default_limit_bytes() if default is ... else default


def limit_source(user):
    """Where the account's limit comes from: 'custom', 'unlimited' (set on the
    account), or 'default'."""
    if user.storage_limit_bytes is None:
        return 'default'
    return 'custom' if user.storage_limit_bytes > 0 else 'unlimited'


def stored_bytes(user_ids=None):
    """{user id: bytes} of the videos and images each account uploaded, for the
    accounts in user_ids, or for every account that uploaded anything.

    A row's size is what the scan recorded. One no scan has sized yet is read from
    its file. What the account put in the trash counts until it is deleted for good.
    What someone else deleted doesn't: the account can't see it there, or make the room."""
    from . import trash
    with trash.included():
        return _stored_bytes(user_ids)


def _stored_bytes(user_ids):
    from sqlalchemy import func, or_
    from . import db
    from .models import Image, Video
    paths = current_app.config['PATHS']
    totals = {}
    for model, root in ((Video, paths['video']), (Image, paths.get('images'))):
        mine = [model.uploaded_by.isnot(None), model.available.is_(True),
                or_(model.deleted_at.is_(None), model.deleted_by == model.uploaded_by)]
        if user_ids is not None:
            mine.append(model.uploaded_by.in_(list(user_ids)))
        sized = (db.session.query(model.uploaded_by, func.coalesce(func.sum(model.scan_size), 0))
                 .filter(*mine).group_by(model.uploaded_by).all())
        for user_id, size in sized:
            totals[user_id] = totals.get(user_id, 0) + int(size or 0)
        if not root:
            continue
        for user_id, path in db.session.query(model.uploaded_by, func.coalesce(model.trash_path, model.path)) \
                .filter(*mine, model.scan_size.is_(None)).all():
            try:
                totals[user_id] = totals.get(user_id, 0) + os.path.getsize(os.path.join(str(root), path))
            except OSError:
                pass
    return totals


@contextmanager
def _shared_state():
    """What is on its way in, {user id: {key: entry}}, read and written under an
    exclusive lock on its file, so it is one record across every worker. Changes
    made to the yielded dict are saved when the block ends without an error."""
    with _lock:
        try:
            fd = os.open(current_app.config['PATHS']['data'] / _STATE_FILE, os.O_RDWR | os.O_CREAT, 0o644)
        except OSError as e:
            logger.warning(f"Could not open the shared account storage record, using this worker's own: {e}")
            yield _memory
            return
        with os.fdopen(fd, 'r+') as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            try:
                state = json.loads(f.read() or '{}')
            except ValueError:
                state = {}
            if not isinstance(state, dict):
                state = {}
            yield state
            f.seek(0)
            f.truncate()
            json.dump(state, f)


def _has_row(media_type, rel_path):
    from .models import Image, Video
    model = Image if media_type == 'image' else Video
    return model.query.filter_by(path=rel_path).first() is not None


def _root(media_type):
    paths = current_app.config['PATHS']
    return paths.get('images') if media_type == 'image' else paths['video']


def _pending(state, user_id, skip_key=None):
    """Bytes on their way in for this account, after dropping the entries that no
    longer stand for anything: reservations that ran out, and saved files the scan
    has since made a row for (the database counts those now) or that are gone."""
    entries = state.get(str(user_id))
    if not isinstance(entries, dict):
        state.pop(str(user_id), None)
        return 0
    now = time.time()
    total = 0
    for key, entry in list(entries.items()):
        done = not isinstance(entry, dict) or now >= entry.get('expires', 0)
        if not done and entry.get('path'):
            root = _root(entry.get('type'))
            done = (not root or not os.path.isfile(os.path.join(str(root), entry['path']))
                    or _has_row(entry.get('type'), entry['path']))
        if done:
            del entries[key]
        elif key != skip_key:
            total += int(entry.get('bytes') or 0)
    if not entries:
        del state[str(user_id)]
    return total


def uploader():
    """The account an upload in this request is made as: the upload token's owner
    (upload_as, set by the token routes), else whoever is signed in, else None."""
    if not has_request_context():
        return None
    named = g.get('upload_as')
    if named is not None:
        return named
    return current_user if current_user.is_authenticated else None


def _parts_on_disk(key):
    """Bytes of the parts a chunked upload has on disk, from its key
    ("chunks:<folder>/<checkSum>")."""
    prefix = key.split(':', 1)[1]
    total = 0
    for part in glob.glob(glob.escape(prefix) + '.part[0-9]*'):
        if part.endswith('.tmp'):
            continue
        try:
            total += os.path.getsize(part)
        except OSError:
            pass
    return total


def chunked_key(upload_directory, check_sum):
    """The key the parts of one chunked upload share."""
    return f'chunks:{upload_directory}:{check_sum}'


def reserve(incoming_bytes, key=None, user=None):
    """Take room in the uploader's limit for incoming_bytes: a 507 Response when
    that would go over it, else None, with the bytes counted until the upload's
    file is settled or the request fails.

    key names a chunked upload (chunked_key), whose parts add to one reservation.
    Without it the reservation is this request's own.
    """
    user = user or uploader()
    limit = limit_bytes(user)
    if not limit:
        return None
    incoming = max(0, int(incoming_bytes or 0))
    chunked = key is not None
    key = key or f'request:{uuid.uuid4().hex}'
    with _shared_state() as state:
        used = stored_bytes([user.id]).get(user.id, 0) + _pending(state, user.id)
        # A chunked upload with no reservation left (it went quiet for a while, or
        # a part of it failed) is counted again from the parts it has on disk.
        resumed = _parts_on_disk(key) if chunked and key not in state.get(str(user.id), {}) else 0
        used += resumed
        if used + incoming > limit:
            # The upload ends here, so what its earlier parts reserved is let go.
            state.get(str(user.id), {}).pop(key, None)
            return _no_room(incoming, used, limit)
        entry = state.setdefault(str(user.id), {}).setdefault(key, {'bytes': resumed})
        entry['bytes'] = int(entry.get('bytes') or 0) + incoming
        entry['expires'] = time.time() + (_CHUNKED_HOLD_SECONDS if chunked else _REQUEST_HOLD_SECONDS)
    g.setdefault('user_storage_reserved', []).append((user.id, key))
    return None


def check_room(incoming_bytes, key=None, user=None):
    """A 507 Response when the uploader's limit has no room for an upload of this
    size, else None. Nothing is reserved. key is the chunked upload being checked,
    whose own reservation so far is not counted against it."""
    user = user or uploader()
    limit = limit_bytes(user)
    if not limit:
        return None
    incoming = max(0, int(incoming_bytes or 0))
    with _shared_state() as state:
        used = stored_bytes([user.id]).get(user.id, 0) + _pending(state, user.id, skip_key=key)
    if used + incoming <= limit:
        return None
    return _no_room(incoming, used, limit)


def settle(user_id, media_type, save_path):
    """An upload this request reserved room for is saved at save_path and its scan
    is starting. Its reservations give way to an entry for the file itself, which
    counts until the scan has made its row."""
    reserved = g.get('user_storage_reserved') if has_request_context() else None
    if not reserved or user_id is None:
        return
    # The keys stay on the request: one that brought several images settles each
    # in turn, and every one of them counts.
    keys = [key for uid, key in reserved if uid == user_id]
    if not keys:
        return
    root = _root(media_type)
    try:
        rel_path = str(Path(save_path).relative_to(root))
        size = os.path.getsize(save_path)
    except (OSError, ValueError, TypeError) as e:
        logger.warning(f"Could not settle the storage reserved for {save_path}: {e}")
        return
    with _shared_state() as state:
        entries = state.setdefault(str(user_id), {})
        for key in keys:
            entries.pop(key, None)
        entries[f'file:{media_type}:{rel_path}'] = {
            'bytes': size, 'type': media_type, 'path': rel_path,
            'expires': time.time() + _SETTLED_HOLD_SECONDS,
        }


def release_reserved():
    """Hand back what this request reserved and did not settle, for an upload that
    was refused or failed. A chunked upload's whole reservation goes, since a part
    that fails ends the upload."""
    reserved = g.pop('user_storage_reserved', None) if has_request_context() else None
    if not reserved:
        return
    with _shared_state() as state:
        for user_id, key in reserved:
            entries = state.get(str(user_id))
            if isinstance(entries, dict):
                entries.pop(key, None)
                if not entries:
                    del state[str(user_id)]


def forget(user_id):
    """Drop what is recorded for a deleted account: SQLite hands its id to the
    next account made."""
    with _shared_state() as state:
        state.pop(str(user_id), None)


def summary(user, default=..., stored=None):
    """An account's usage and limit, as Settings and the sidebar show them.
    stored is stored_bytes() when the caller has it already."""
    if stored is None:
        stored = stored_bytes([user.id])
    used = stored.get(user.id, 0)
    limit = limit_bytes(user, default)
    return {
        'used_bytes': used,
        'used_pretty': pretty_size(used),
        'limit_bytes': limit,
        'limit_pretty': pretty_size(limit) if limit else None,
        'used_percent': round(used / limit * 100, 1) if limit else None,
        'limit_source': limit_source(user),
        # What Settings' field holds: the account's own limit in GiB, 0 for no
        # limit, None for the default.
        'limit_gb': (round(user.storage_limit_bytes / GIB, 3)
                     if user.storage_limit_bytes is not None else None),
    }


def _no_room(incoming_bytes, used, limit):
    free = max(0, limit - used)
    return Response(
        status=507,
        response=(
            f"Not enough storage: this upload needs {pretty_size(incoming_bytes)}, and "
            f"{pretty_size(free)} of your {pretty_size(limit)} limit is free. "
            f"Delete some of your videos or images to make room, or ask an administrator for more."
        ),
    )
