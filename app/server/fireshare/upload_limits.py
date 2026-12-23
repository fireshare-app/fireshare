"""What one upload may be, whatever room the library's storage limit leaves.

Two checks, made before any of the file is kept:

* MAX_UPLOAD_SIZE_GB, the largest file the server takes. A larger one is refused with
  413.
* Room on the disk. An upload lands on local disk even when the library is kept in an
  S3 bucket, and joining the parts of a chunked one takes a part's size more for a
  moment. One that would leave less than SPARE_BYTES free is refused with 507, rather
  than filling the disk partway: a full disk also stops the database from being written.

Both messages are plain text, which the upload dialogs show as the reason.
"""
import os
import shutil

from flask import Response, current_app

from . import render_limits
from .storage_usage import GIB, pretty_size

# Kept free on the disk: room for the database, posters and whatever else is running.
SPARE_BYTES = 256 * 1024 * 1024


def max_bytes():
    """The largest upload allowed in bytes, or None for any size."""
    limit_gb = current_app.config.get('MAX_UPLOAD_SIZE_GB') or 0
    return int(limit_gb * GIB) if limit_gb > 0 else None


def disk_space(path):
    """(total, free) bytes of the disk `path` is on, or None when it can't be told. The
    folder itself need not exist yet. Some network mounts report a size of 0, which says
    nothing about the room there."""
    path = os.path.abspath(str(path))
    while not os.path.exists(path):
        parent = os.path.dirname(path)
        if parent == path:
            return None
        path = parent
    try:
        usage = shutil.disk_usage(path)
    except OSError:
        return None
    return (usage.total, usage.free) if usage.total > 0 else None


def best_for_editing():
    """The largest video that edits well on this server (render_limits.recommended), or
    None when any does."""
    disk = disk_space(current_app.config['PATHS']['processed']) if current_app.config.get('S3_BUCKET') else None
    return render_limits.recommended(gpu=bool(current_app.config.get('TRANSCODE_GPU')),
                                     disk_total=max(0, disk[0] - SPARE_BYTES) if disk else None)


def check_size(size, name=None):
    """A 413 Response when a file of this size is larger than uploads may be, else None."""
    limit = max_bytes()
    if limit is None or size <= limit:
        return None
    return Response(
        status=413,
        response=f"{name or 'This file'} is too large to upload. The largest upload this server takes is {pretty_size(limit)}.",
    )


def check_disk(incoming, directory):
    """A 507 Response when `incoming` more bytes would leave the disk `directory` is on
    without SPARE_BYTES free, else None."""
    space = disk_space(directory)
    if space is None or space[1] - incoming >= SPARE_BYTES:
        return None
    if incoming > space[0] - SPARE_BYTES:
        # Not a matter of waiting: it wouldn't fit on the disk empty.
        return Response(status=507, response="This upload is too large for the server's disk.")
    message = "The server's disk doesn't have enough free space for this upload right now."
    if current_app.config.get('S3_BUCKET'):
        message += ' Space frees up as finished uploads move to cloud storage, so try again in a few minutes.'
    return Response(status=507, response=message)
