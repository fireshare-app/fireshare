"""How much space the library takes up, and the optional limit on it.

STORAGE_LIMIT_GB caps what the library may use: videos, their derived files
(posters, transcodes, crops), images and saved live streams (VODs), on local
disk and in the S3 bucket together when the S3 tier is on. Uploads that would take it past the
limit are refused with 507. The limit is in GiB (1024**3 bytes), the same unit
the disk indicator in the sidebar shows, so a limit of 1024 reads as "1.0 TB".

Quick shares (quick_share.py) count too, and so do the encrypted files that wait in private
messages (private_files.py).

Walking a large library takes a while, so the total is cached for a minute.
The cache is a small file in the data directory that every gunicorn worker
shares, and each accepted upload is added to it straight away, so a burst of
uploads inside that minute is counted whichever workers take them. A cache per
worker let each worker see room the others had already handed out.

An upload reserves its bytes with reserve(), which checks for room and counts
them in one step under the file's lock, so two uploads at once can't both take
the last of the room. A request whose upload is then not kept (refused, or a
duplicate) hands them back (release_reserved), and a file removed after it was
counted marks the figure for measuring again (invalidate).
"""
import fcntl
import json
import os
import threading
import time
from contextlib import contextmanager

from flask import Response, current_app, g, has_request_context

from . import logger
from .constants import TRASH_DIR

_TTL = 60  # seconds
# A refresh asked for within this long of the last walk gets that walk's figure:
# anyone signed in can ask for one, and each walks the whole library.
_MIN_REFRESH_SECONDS = 10
_STATE_FILE = 'storage_usage.json'
# Every figure _measure returns. A cache without one of them was saved by a version
# that didn't count it, before an upgrade, and is measured again.
_USAGE_KEYS = frozenset({'videos_bytes', 'derived_bytes', 'images_bytes', 'vods_bytes', 'quick_bytes', 'private_bytes',
                         'remote_bytes', 'used_bytes'})
_lock = threading.Lock()
# Used only when the shared file can't be opened.
_memory = {}

GIB = 1024 ** 3


def folder_size(*folder_paths):
    """Combined size in bytes of one or more folders, walked with scandir.

    Symlinks are counted as links, not followed, so /processed/video_links does not
    count every video a second time.
    """
    total = 0
    for folder_path in folder_paths:
        if not folder_path:
            continue
        stack = [str(folder_path)]
        while stack:
            directory = stack.pop()
            try:
                with os.scandir(directory) as it:
                    for entry in it:
                        try:
                            if entry.is_dir(follow_symlinks=False):
                                stack.append(entry.path)
                            else:
                                total += entry.stat(follow_symlinks=False).st_size
                        except OSError:
                            pass
            except OSError:
                pass
    return total


def pretty_size(size_bytes):
    """A size the way the disk indicator shows it: MB below 1 GB, then GB, then TB."""
    size_mb = size_bytes / (1024 * 1024)
    if size_mb < 10:
        return f"{round(size_mb, 1)} MB"
    if size_mb < 1024:
        return f"{round(size_mb)} MB"
    if size_mb < 1024 * 1024:
        return f"{round(size_mb / 1024, 1)} GB"
    return f"{round(size_mb / (1024 * 1024), 1)} TB"


def limit_bytes():
    """The configured storage limit in bytes, or None when there is none."""
    limit_gb = current_app.config.get('STORAGE_LIMIT_GB') or 0
    return int(limit_gb * GIB) if limit_gb > 0 else None


def _remote_sizes():
    """Bytes held in the S3 bucket and not on local disk too, as (video originals,
    video derived files, images). Read from the database rather than by listing
    the bucket.

    An object whose file is also on local disk is left out, because the walk has
    counted it there: a source brought back for a transcode run or the crop
    editor keeps its bucket copy until the next offload removes the local one,
    and the offload stores a file a moment before it removes it."""
    from sqlalchemy import func
    from .models import RemoteObject, Video, Image
    from . import db, trash
    rows = db.session.query(RemoteObject.media_type, RemoteObject.media_id,
                            RemoteObject.name, RemoteObject.size) \
        .filter(RemoteObject.media_type.in_(('video', 'image'))).all()
    if not rows:
        return 0, 0, 0
    paths = current_app.config['PATHS']
    roots = {'video': paths['video'], 'image': paths.get('images')}
    originals = {'video': {}, 'image': {}}
    if any(media_type == 'video' and name == 'original' for media_type, _, name, _ in rows):
        with trash.included():
            originals['video'] = dict(db.session.query(
                Video.video_id, func.coalesce(Video.trash_path, Video.path)).all())
    if any(media_type == 'image' and name == 'original' for media_type, _, name, _ in rows):
        with trash.included():
            originals['image'] = dict(db.session.query(
                Image.image_id, func.coalesce(Image.trash_path, Image.path)).all())

    def local_copy(media_type, media_id, name):
        if name == 'original':
            rel = originals.get(media_type, {}).get(media_id)
            root = roots.get(media_type)
            return os.path.join(str(root), rel) if rel and root else None
        for folder in (('derived', media_id), (TRASH_DIR, f'video-{media_id}')):
            path = os.path.join(str(paths['processed']), *folder, name)
            if os.path.isfile(path):
                return path
        return None

    videos = derived = images = 0
    for media_type, media_id, name, size in rows:
        local = local_copy(media_type, media_id, name)
        if local and os.path.isfile(local):
            continue
        if media_type == 'image':
            images += size or 0
        elif name == 'original':
            videos += size or 0
        else:
            derived += size or 0
    return videos, derived, images


def _measure():
    from . import private_files
    paths = current_app.config['PATHS']
    videos = folder_size(paths['video'])
    # The editor's files are made from the videos too, and are counted with the rest.
    # So are those of what is in the trash. Its originals are inside the library folders.
    derived = folder_size(paths['processed'] / 'derived', paths['processed'] / 'editor',
                          paths['processed'] / TRASH_DIR)
    images = folder_size(paths['images']) if paths.get('images') else 0
    remote = 0
    if current_app.config.get('S3_BUCKET'):
        r_videos, r_derived, r_images = _remote_sizes()
        videos, derived, images = videos + r_videos, derived + r_derived, images + r_images
        remote = r_videos + r_derived + r_images
    remote_quick = _remote_quick_bytes()
    quick = folder_size(paths['processed'] / 'quick_share') + remote_quick
    vods, remote_vods = _vod_bytes()
    # With all of what is still being uploaded, which has its room already.
    private = private_files.stored_bytes()
    remote += remote_vods + remote_quick
    return {
        'videos_bytes': videos,
        'derived_bytes': derived,
        'images_bytes': images,
        # Saved live streams, wherever their video is (live_streaming.py).
        'vods_bytes': vods,
        # What people without an account uploaded (quick_share.py).
        'quick_bytes': quick,
        # Encrypted files that wait in private messages (private_files.py).
        'private_bytes': private,
        # Of the total, how much is in the S3 bucket rather than on local disk.
        'remote_bytes': remote,
        'used_bytes': videos + derived + images + vods + quick + private,
    }


def _remote_quick_bytes():
    """What quick shares (quick_share.py) take up in the bucket, without those whose file
    is still on local disk too, which the walk has counted."""
    from . import db
    from .models import QuickShare, RemoteObject
    if not current_app.config.get('S3_BUCKET'):
        return 0
    root = current_app.config['PATHS']['processed'] / 'quick_share'
    rows = db.session.query(QuickShare.folder, QuickShare.extension, RemoteObject.size) \
        .join(RemoteObject, RemoteObject.media_id == QuickShare.folder).filter(RemoteObject.media_type == 'quick')
    return sum(size or 0 for folder, extension, size in rows if not (root / folder / f'media.{extension}').is_file())


def _vod_bytes():
    """What saved live streams take up, as (all of it, the part in the bucket): each
    VOD's video, from its row, whether it is on disk or in the bucket. They live outside the library's folders, so the walk
    above doesn't see them, but they are the server's media all the same."""
    from sqlalchemy import func
    from . import db
    from .models import LiveBroadcast, RemoteObject
    try:
        total = db.session.query(func.coalesce(func.sum(LiveBroadcast.file_size), 0)) \
            .filter(LiveBroadcast.status == 'ready').scalar()
        remote = 0
        if current_app.config.get('S3_BUCKET'):
            remote = db.session.query(func.coalesce(func.sum(RemoteObject.size), 0)) \
                .join(LiveBroadcast, LiveBroadcast.id == RemoteObject.media_id) \
                .filter(RemoteObject.media_type == 'vod', LiveBroadcast.status == 'ready').scalar()
    except Exception as e:
        db.session.rollback()
        logger.warning(f"Could not count live stream VODs in the storage used: {e}")
        return 0, 0
    return int(total or 0), int(remote or 0)


def room_for_recordings():
    """Whether everything being recorded now would fit in STORAGE_LIMIT_GB as VODs. Always,
    without a limit."""
    from . import live_streaming
    limit = limit_bytes()
    return not limit or library_usage()['used_bytes'] + sum(live_streaming.recorded_files().values()) <= limit


@contextmanager
def _shared_state():
    """The cached usage, {'usage', 'expires_at', 'added'}, read and written under
    an exclusive lock on its file, so it is one figure across every worker.

    Changes made to the yielded dict are saved when the block ends without an
    error.
    """
    with _lock:
        try:
            fd = os.open(current_app.config['PATHS']['data'] / _STATE_FILE, os.O_RDWR | os.O_CREAT, 0o644)
        except OSError as e:
            logger.warning(f"Could not open the shared storage usage cache, using this worker's own: {e}")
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


def _usage_in(state, refresh=False):
    """library_usage, given the shared state already locked."""
    usage = state.get('usage')
    now = time.time()
    if isinstance(usage, dict) and _USAGE_KEYS <= usage.keys():
        fresh = now < state.get('expires_at', 0)
        # A refresh right after a walk would only walk again to the same figure.
        recent = now - state.get('measured_at', 0) < _MIN_REFRESH_SECONDS
        if (fresh and not refresh) or (refresh and fresh and recent):
            usage = dict(usage)
            usage['used_bytes'] += state.get('added', 0)
            return usage
    usage = _measure()
    state.clear()
    # measured_at is when the walk began: anything reserved after that may not
    # be in it.
    state.update(usage=usage, expires_at=time.time() + _TTL, added=0, measured_at=now)
    return dict(usage)


def library_usage(refresh=False):
    """Bytes used by videos, derived files and images, cached for a minute.

    The walk runs under the lock, so when the cache runs out one worker walks
    the library and the rest wait for its figure rather than each walking too.
    refresh walks again unless the last walk was within _MIN_REFRESH_SECONDS.
    """
    with _shared_state() as state:
        return _usage_in(state, refresh)


def reserve(incoming_bytes):
    """Take room for an upload of incoming_bytes: a 507 Response when it would go
    over the limit, else None, with the bytes counted against the cached total
    until the next walk measures them.

    The check and the count are one step under the shared lock, so uploads that
    arrive together can't each see the same free space. The bytes are remembered
    for this request, and handed back by release_reserved if it doesn't keep them.
    """
    incoming = max(0, int(incoming_bytes or 0))
    limit = limit_bytes()
    with _shared_state() as state:
        if limit:
            used = _usage_in(state)['used_bytes']
            if used + incoming > limit:
                return _no_room(incoming, used, limit)
        if not incoming or not isinstance(state.get('usage'), dict):
            # Nothing to count yet: the first walk measures what is on disk.
            return None
        state['added'] = state.get('added', 0) + incoming
        # The walk these bytes are counted on top of.
        walk = state.get('measured_at')
    if has_request_context():
        g.setdefault('storage_reserved', []).append((incoming, walk))
    return None


def release_reserved():
    """Hand back what this request reserved, for an upload it did not keep: one
    refused partway, or a duplicate that was deleted again.

    Bytes counted on top of an earlier walk than the current one are left alone:
    the walk since dropped them already, or counted a file that was there then,
    which the next walk leaves out once it is gone.
    """
    reserved = g.pop('storage_reserved', None) if has_request_context() else None
    if not reserved:
        return
    with _shared_state() as state:
        if not isinstance(state.get('usage'), dict):
            return
        current = state.get('measured_at')
        back = sum(size for size, walk in reserved if walk == current)
        if back:
            state['added'] = max(0, state.get('added', 0) - back)


def invalidate():
    """Measure the library again at the next check. For files removed after they
    were counted: a rejected duplicate, or a joined upload that came out the
    wrong size, whose parts arrived over many requests and walks."""
    with _shared_state() as state:
        state['expires_at'] = 0


def summary(refresh=False):
    """Usage plus the limit, as the disk indicator and /api/usage report it."""
    usage = library_usage(refresh=refresh)
    limit = limit_bytes()
    usage['limit_bytes'] = limit
    usage['used_pretty'] = pretty_size(usage['used_bytes'])
    usage['limit_pretty'] = pretty_size(limit) if limit else None
    usage['used_percent'] = round(usage['used_bytes'] / limit * 100, 1) if limit else None
    return usage


def tiers(usage):
    """A summary() split into where it is kept: the library's bytes on local disk, and in
    the S3 bucket (None without one). A file in both counts as on disk, as it does in the
    total."""
    cloud = usage['remote_bytes'] if current_app.config.get('S3_BUCKET') else None
    disk = max(0, usage['used_bytes'] - (cloud or 0))
    return {
        'disk_bytes': disk,
        'disk_pretty': pretty_size(disk),
        'cloud_bytes': cloud,
        'cloud_pretty': None if cloud is None else pretty_size(cloud),
    }


def disks():
    """The disks Fireshare's folders are on, each once however many of the folders it
    holds: [{'folders': ['videos', 'images'], 'total_bytes', 'free_bytes'}]. The sizes are
    None for a disk that doesn't say (some network mounts)."""
    from .upload_limits import disk_space
    paths = current_app.config['PATHS']
    found = {}
    for name, path in (('videos', paths['video']), ('images', paths.get('images')),
                       ('processed', paths['processed']), ('data', paths['data'])):
        if not path:
            continue
        try:
            device = os.stat(path).st_dev
        except OSError:
            continue
        if device not in found:
            total, free = disk_space(path) or (None, None)
            found[device] = {'folders': [], 'total_bytes': total, 'free_bytes': free}
        found[device]['folders'].append(name)
    return list(found.values())


def check_room(incoming_bytes):
    """A 507 Response when an upload of this size would go over the limit, else None.

    The message is plain text, which the upload dialogs show as the reason.
    """
    limit = limit_bytes()
    if not limit:
        return None
    used = library_usage()['used_bytes']
    if used + max(0, incoming_bytes or 0) <= limit:
        return None
    return _no_room(incoming_bytes, used, limit)


def _no_room(incoming_bytes, used, limit):
    free = max(0, limit - used)
    return Response(
        status=507,
        response=(
            f"Not enough storage: this upload needs {pretty_size(incoming_bytes)}, and "
            f"{pretty_size(free)} of the {pretty_size(limit)} limit is free. "
            f"Delete some videos or images to make room."
        ),
    )
