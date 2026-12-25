"""Turning a file Fireshare made into a video in the library.

A clip of a stream, an edit saved as a new video, a montage and a video another service
sent here (media_import.py) all end here. Whoever
makes the file:

  1. asks check_room() with a guess at its size, before the work;
  2. writes it anywhere outside the library, with unique_args() in its ffmpeg command;
  3. hands it to add(), which moves it in and starts the same scan an upload gets, so its
     poster, folder rules, transcodes, webhooks and the move to S3 are the upload's too.
"""
import os
import re
import shutil
import time
import uuid
from pathlib import Path

from flask import current_app

from . import db, logger, storage_usage, trash, upload_claims, user_storage, util
from .models import Video

# A file name's length, well inside the 255 bytes most file systems take, with room for
# the suffix a taken name gets and for characters of several bytes.
NAME_BYTES = 180
# The scan passes over files named like the transcodes it used to keep in the library.
_LIKE_A_TRANSCODE = re.compile(r'-(?:480p|720p|1080p)$', re.IGNORECASE)


class LibraryVideoError(Exception):
    """The video couldn't be added, with a message fit to show whoever asked."""

    def __init__(self, message, status=500):
        super().__init__(message)
        self.status = status


def unique_args():
    """ffmpeg output options that make a file's bytes its own. A video's id is a hash of
    them, and the same few seconds copied twice would otherwise be one video."""
    return ['-metadata', f'comment=fireshare:{uuid.uuid4().hex}']


def check_room(user, size):
    """Raise LibraryVideoError when a file of this size wouldn't fit in the account's
    storage limit or the library's."""
    refused = user_storage.check_room(size, user=user) or storage_usage.check_room(size)
    if refused:
        raise LibraryVideoError(refused.get_data(as_text=True), status=refused.status_code)


def room(user):
    """How many bytes a new video of this account's may take, or None for any number."""
    free = [max(0, usage['limit_bytes'] - usage['used_bytes'])
            for usage in (user_storage.summary(user), storage_usage.summary()) if usage['limit_bytes']]
    return min(free) if free else None


def file_name(title, extension='.mp4'):
    """A safe file name for a title."""
    from .api.helpers import secure_filename
    stem = re.sub(r'\s+', ' ', title or '').strip()
    stem = secure_filename(stem).strip(' .-_')
    while len(stem.encode()) > NAME_BYTES:
        stem = stem[:-1]
    stem = stem.rstrip(' .-_') or 'clip'
    if _LIKE_A_TRANSCODE.search(stem):
        stem += '-clip'
    return f'{stem}{extension}'


def add(made, *, user, title, folder='', source_kind=None, source_id=None, source_start=None,
        copy_from=None, private=None, tonemap=None, game_id=None, tag_ids=None, client_mtime=None, credited_to=None, wait=120):
    """Move the file `made` into the library as a new video of this account's, and return
    its id once it is listed.

    folder      where in the library, from its root; '' for the root itself
    source_*    what it was made from (Video.source_kind)
    copy_from   a video whose privacy, password, game and tags it starts with
    private     whether it starts private; None for as copy_from is, or the server's default
    client_mtime  when it was recorded, in seconds since the epoch, unless the file says
    credited_to who posted it, for one that was imported
    tonemap     the operator an HDR video's SDR version is made with (VideoInfo.tonemap)

    Raises LibraryVideoError, leaving nothing in the library, when there is no room for
    it or it never got listed. `made` is gone either way.
    """
    from .api.helpers import load_config, resolve_media_subfolder, unique_media_path
    from .api.upload import _launch_scan_video
    made = Path(made)
    root = current_app.config['PATHS']['video']
    target = None
    try:
        check_room(user, made.stat().st_size)
        resolved = resolve_media_subfolder(root, folder)
        if resolved is None:
            raise LibraryVideoError('That folder is not inside the video directory.', status=400)
        resolved[0].mkdir(parents=True, exist_ok=True)
        media_id = util.video_id(made)
        with trash.included():
            listed = Video.query.filter_by(video_id=media_id).first() is not None
        if listed:
            raise LibraryVideoError('This video is already in the library.', status=409)
        target = Path(unique_media_path('video', root, resolved[0], file_name(title, made.suffix)))
        # Claimed before it appears: across volumes the move is a copy, and a scheduled
        # scan must not take half of one.
        upload_claims.claim(target)
        shutil.move(str(made), str(target))
        # Written on another volume or as another user, it can be closed to nginx.
        os.chmod(target, 0o644)
        scan = _launch_scan_video(
            str(target), load_config(), tag_ids=tag_ids, game_id=game_id, title=title, uploaded_by=user.id,
            source=(source_kind, source_id, source_start) if source_kind else None,
            copy_from=copy_from, private=private, tonemap=tonemap, client_mtime=client_mtime,
            credited_to=credited_to)
        wait_until_listed(lambda: Video.query.filter_by(video_id=media_id).first(), scan, wait)
        return media_id
    except Exception as e:
        db.session.rollback()
        if target is not None:
            upload_claims.release(target)
            # Never a file whose video did get listed after all.
            if Video.query.filter_by(path=target.relative_to(root).as_posix()).first() is None:
                target.unlink(missing_ok=True)
        if isinstance(e, OSError):
            logger.exception(f"Could not add {made} to the library")
            raise LibraryVideoError("The video couldn't be saved to the library.") from e
        raise
    finally:
        made.unlink(missing_ok=True)


def wait_until_listed(find, scan, seconds):
    """Wait for the scan to list the file, which is when find() finds it. The scan itself
    goes on, with the poster and the transcodes, for as long as they take."""
    until = time.monotonic() + seconds
    while True:
        ended = scan.poll() is not None
        # End the read, so the next one sees what the scan has committed since.
        db.session.rollback()
        if find() is not None:
            return
        if ended or time.monotonic() > until:
            if not ended:
                scan.terminate()
            raise LibraryVideoError("The file was made, but couldn't be added to the library.")
        time.sleep(0.25)
