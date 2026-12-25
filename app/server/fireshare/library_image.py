"""Turning an image another service sent here (media_import.py) into one in the library, as
library_video does for videos."""
import os
import shutil
from pathlib import Path

from flask import current_app

from . import db, logger, trash, upload_claims, util
from .library_video import LibraryVideoError, check_room, file_name, wait_until_listed
from .models import Image


def add(made, *, user, title, folder='', source_kind=None, client_mtime=None, credited_to=None, wait=120):
    """Move the file `made` into the library as a new image of this account's, and return
    its id once it is listed. The arguments are library_video.add's.

    Raises LibraryVideoError, leaving nothing in the library, when there is no room for it
    or it never got listed. `made` is gone either way.
    """
    from .api.helpers import load_config, resolve_media_subfolder, unique_media_path
    from .api.image import _launch_scan_image
    made = Path(made)
    root = current_app.config['PATHS']['images']
    target = None
    try:
        check_room(user, made.stat().st_size)
        resolved = resolve_media_subfolder(root, folder)
        if resolved is None:
            raise LibraryVideoError('That folder is not inside the image directory.', status=400)
        resolved[0].mkdir(parents=True, exist_ok=True)
        media_id = util.image_id(made)
        with trash.included():
            listed = Image.query.filter_by(image_id=media_id).first() is not None
        if listed:
            raise LibraryVideoError('This image is already in the library.', status=409)
        target = Path(unique_media_path('image', root, resolved[0], file_name(title, made.suffix)))
        # Claimed until it is listed: a scheduled scan would list it as nobody's.
        upload_claims.claim(target)
        shutil.move(str(made), str(target))
        # Written on another volume or as another user, it can be closed to nginx.
        os.chmod(target, 0o644)
        scan = _launch_scan_image(str(target), load_config(), title=title, uploaded_by=user.id,
                                  client_mtime=client_mtime, source_kind=source_kind, credited_to=credited_to)
        wait_until_listed(lambda: Image.query.filter_by(image_id=media_id).first(), scan, wait)
        return media_id
    except Exception as e:
        db.session.rollback()
        # Never a file whose image did get listed after all.
        if target is not None and Image.query.filter_by(path=target.relative_to(root).as_posix()).first() is None:
            target.unlink(missing_ok=True)
        if isinstance(e, OSError):
            logger.exception(f"Could not add {made} to the library")
            raise LibraryVideoError("The image couldn't be saved to the library.") from e
        raise
    finally:
        if target is not None:
            upload_claims.release(target)
        made.unlink(missing_ok=True)
