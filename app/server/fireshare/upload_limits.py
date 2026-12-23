"""What one upload may be, whatever room the library's storage limit leaves.

Two checks are made before any of the file is kept:

* MAX_UPLOAD_SIZE_GB, the largest file the server takes. A larger one is refused with
  413.
* Room on the disk. An upload lands on local disk even when the library is kept in an
  S3 bucket, and joining the parts of a chunked one takes a part's size more for a
  moment. One that would leave less than SPARE_BYTES free is refused with 507, rather
  than filling the disk partway: a full disk also stops the database from being written.

A third is made once a video has arrived, since only the file itself says what it holds:

* MAX_UPLOAD_RESOLUTION, the largest picture a video may have. A larger one is deleted
  and refused with 413.

Every message is plain text, which the upload dialogs show as the reason.
"""
import os
import shutil

from flask import Response, current_app

from . import render_limits
from .storage_usage import GIB, pretty_size

# The names MAX_UPLOAD_RESOLUTION takes besides WIDTHxHEIGHT, as the 16:9 picture of each.
RESOLUTION_NAMES = {
    '480p': (854, 480),
    '720p': (1280, 720),
    '1080p': (1920, 1080),
    '1440p': (2560, 1440),
    '2160p': (3840, 2160),
    '4k': (3840, 2160),
}

# Kept free on the disk: room for the database, posters and whatever else is running.
SPARE_BYTES = 256 * 1024 * 1024


def max_bytes():
    """The largest upload allowed in bytes, or None for any size."""
    limit_gb = current_app.config.get('MAX_UPLOAD_SIZE_GB') or 0
    return int(limit_gb * GIB) if limit_gb > 0 else None


def parse_resolution(raw):
    """MAX_UPLOAD_RESOLUTION as (width, height), or None for no limit: a name such as
    1440p, or WIDTHxHEIGHT. Empty and 0 are no limit. Raises ValueError for anything else."""
    cleaned = (raw or '').strip().lower()
    if cleaned in ('', '0'):
        return None
    if cleaned in RESOLUTION_NAMES:
        return RESOLUTION_NAMES[cleaned]
    width, x, height = cleaned.partition('x')
    if x and width.strip().isdigit() and height.strip().isdigit() and int(width) > 0 and int(height) > 0:
        return int(width), int(height)
    raise ValueError(f"'{(raw or '').strip()}' is not a resolution such as 1440p or 2560x1440")


def max_resolution():
    """The largest picture an uploaded video may have as (width, height), or None for any."""
    return current_app.config.get('MAX_UPLOAD_RESOLUTION') or None


def resolution_label(resolution):
    """A resolution as text: "1440p (2560x1440)" for one with a name, else "3440x1440"."""
    width, height = resolution
    name = next((name for name, size in RESOLUTION_NAMES.items() if size == (width, height)), None)
    return f'{name} ({width}x{height})' if name else f'{width}x{height}'


def resolution_limit():
    """max_resolution for the pages and upload tools: {width, height, label}, or None."""
    limit = max_resolution()
    if limit is None:
        return None
    return {'width': limit[0], 'height': limit[1], 'label': resolution_label(limit)}


def within_resolution(width, height):
    """Whether a picture of this size is one uploads may have. It is measured in pixels,
    not by its sides, so an upright video counts the same as it would on its side, and a
    wider or taller shape is allowed as long as it holds no more than the limit does."""
    limit = max_resolution()
    if limit is None or not width or not height:
        return True
    return width * height <= limit[0] * limit[1]


def check_resolution(width, height, name=None):
    """A 413 Response when a video's picture is larger than uploads may have, else None."""
    if within_resolution(width, height):
        return None
    return Response(
        status=413,
        response=(f"{name or 'This video'} is {width}x{height}, which is larger than this server takes. "
                  f"The largest video it takes is {resolution_label(max_resolution())}."),
    )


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
