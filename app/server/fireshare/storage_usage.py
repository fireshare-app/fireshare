"""How much space the library takes up, and the optional limit on it.

STORAGE_LIMIT_GB caps what the library may use: videos, their derived files
(posters, transcodes, crops) and images, on local disk and in the S3 bucket
together when the S3 tier is on. Uploads that would take it past the
limit are refused with 507. The limit is in GiB (1024**3 bytes), the same unit
the disk indicator in the sidebar shows, so a limit of 1024 reads as "1.0 TB".

Walking a large library takes a while, so the total is cached for a minute per
worker. Each accepted upload is added to the cached figure straight away, so a
burst of uploads inside that minute is still counted.
"""
import os
import threading
import time

from flask import Response, current_app

_TTL = 60  # seconds
_lock = threading.Lock()
_cache = {'usage': None, 'expires_at': 0.0}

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
    """Bytes held in the S3 bucket, as (video originals, video derived files,
    images). Read from the database rather than by listing the bucket."""
    from sqlalchemy import case, func
    from .models import RemoteObject
    from . import db
    is_original = case((RemoteObject.name == 'original', 1), else_=0)
    rows = (db.session.query(RemoteObject.media_type, is_original, func.coalesce(func.sum(RemoteObject.size), 0))
            .group_by(RemoteObject.media_type, is_original).all())
    videos = derived = images = 0
    for media_type, original, total in rows:
        if media_type == 'image':
            images += int(total)
        elif original:
            videos += int(total)
        else:
            derived += int(total)
    return videos, derived, images


def _measure():
    paths = current_app.config['PATHS']
    videos = folder_size(paths['video'])
    derived = folder_size(paths['processed'] / 'derived')
    images = folder_size(paths['images']) if paths.get('images') else 0
    remote = 0
    if current_app.config.get('S3_BUCKET'):
        r_videos, r_derived, r_images = _remote_sizes()
        videos, derived, images = videos + r_videos, derived + r_derived, images + r_images
        remote = r_videos + r_derived + r_images
    return {
        'videos_bytes': videos,
        'derived_bytes': derived,
        'images_bytes': images,
        # Of the total, how much is in the S3 bucket rather than on local disk.
        'remote_bytes': remote,
        'used_bytes': videos + derived + images,
    }


def library_usage(refresh=False):
    """Bytes used by videos, derived files and images, cached for a minute."""
    with _lock:
        if not refresh and _cache['usage'] is not None and time.time() < _cache['expires_at']:
            return dict(_cache['usage'])
    usage = _measure()
    with _lock:
        _cache['usage'] = usage
        _cache['expires_at'] = time.time() + _TTL
    return dict(usage)


def note_added(size_bytes):
    """Count an accepted upload against the cached total before the next walk."""
    with _lock:
        if _cache['usage'] is not None and size_bytes:
            _cache['usage']['used_bytes'] += size_bytes


def summary(refresh=False):
    """Usage plus the limit, as the disk indicator and /api/usage report it."""
    usage = library_usage(refresh=refresh)
    limit = limit_bytes()
    usage['limit_bytes'] = limit
    usage['used_pretty'] = pretty_size(usage['used_bytes'])
    usage['limit_pretty'] = pretty_size(limit) if limit else None
    usage['used_percent'] = round(usage['used_bytes'] / limit * 100, 1) if limit else None
    return usage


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
    free = max(0, limit - used)
    return Response(
        status=507,
        response=(
            f"Not enough storage: this upload needs {pretty_size(incoming_bytes)}, and "
            f"{pretty_size(free)} of the {pretty_size(limit)} limit is free. "
            f"Delete some videos or images to make room."
        ),
    )
