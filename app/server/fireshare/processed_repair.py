"""Putting back what the processed directory should hold.

Everything in the processed directory is made from the originals: the links that
name each video and image by its id (video_links/, image_links/) and the files
made from them (derived/<id>/). Scans used to make a link only when they listed
a file for the first time, so a processed volume that was emptied, or a new one,
left every video without the link its poster, metadata and transcodes are made
from, and nothing came back. Each scan now puts back what is missing, and the
posters, thumbnails and transcodes are then made again by the steps that make
them for new files.
"""
import os
from pathlib import Path

from flask import current_app

from . import db, logger, remote_storage
from .models import Image, ImageInfo, Video, VideoInfo

TRANSCODE_HEIGHTS = (480, 720, 1080)


def _relink(rows, originals_root, links_dir):
    """Link each row's original into links_dir under its id, where the link is
    missing or points at nothing. Returns how many links were made."""
    links_dir.mkdir(parents=True, exist_ok=True)
    made = 0
    for row in rows:
        src = Path(originals_root / row.path).absolute()
        if not src.is_file():
            continue
        dst = links_dir / f"{_media_id(row)}{row.extension}"
        if dst.exists():
            continue
        if dst.is_symlink():
            # A link left pointing at nothing: the original moved, or the volume it
            # pointed into was mounted elsewhere.
            dst.unlink()
        try:
            os.symlink(src, dst)
            made += 1
        except FileExistsError:
            pass
        except OSError as e:
            logger.warning(f"Could not link {src} to {dst}: {e}")
    return made


def _media_id(row):
    return row.video_id if isinstance(row, Video) else row.image_id


def relink_videos():
    paths = current_app.config['PATHS']
    rows = Video.query.filter(Video.available.isnot(False)).all()
    made = _relink(rows, paths['video'], paths['processed'] / 'video_links')
    if made:
        logger.info(f"Put back {made:,} missing video link(s) in {paths['processed'] / 'video_links'}")
    return made


def relink_images():
    paths = current_app.config['PATHS']
    if not paths.get('images'):
        return 0
    rows = Image.query.filter(Image.available.isnot(False)).all()
    made = _relink(rows, paths['images'], paths['processed'] / 'image_links')
    if made:
        logger.info(f"Put back {made:,} missing image link(s) in {paths['processed'] / 'image_links'}")
    return made


def forget_missing_transcodes():
    """Clear has_<height>p and has_sdr where the file is on neither local disk nor
    the S3 bucket, so the player stops offering it and the next transcode run
    makes it again. Returns how many flags were cleared."""
    derived_root = current_app.config['PATHS']['processed'] / 'derived'
    flags = [(f'has_{h}p', f'{h}p') for h in TRANSCODE_HEIGHTS] + [('has_sdr', 'sdr')]
    cleared = 0
    infos = VideoInfo.query.filter(db.or_(*[getattr(VideoInfo, attr).is_(True) for attr, _ in flags])).all()
    for vi in infos:
        remote = None
        for attr, quality in flags:
            if getattr(vi, attr) is not True:
                continue
            name = f"{vi.video_id}-{quality}.mp4"
            if (derived_root / vi.video_id / name).exists():
                continue
            if remote is None:
                remote = remote_storage.rows_for('video', vi.video_id) if remote_storage.enabled() else {}
            if name in remote:
                continue
            setattr(vi, attr, False)
            cleared += 1
    if cleared:
        db.session.commit()
        logger.info(f"Cleared {cleared:,} transcode flag(s) whose files are gone; they'll be made again")
    return cleared


def forget_missing_image_files():
    """Clear has_webp and has_thumbnail where the file is gone, for images whose
    original is on local disk, so scan-images makes them again. (Both stay local:
    an image whose original is in the bucket has nothing here to make them from.)
    Returns how many flags were cleared."""
    paths = current_app.config['PATHS']
    if not paths.get('images'):
        return 0
    derived_root = paths['processed'] / 'derived'
    cleared = 0
    infos = ImageInfo.query.filter(db.or_(ImageInfo.has_webp.is_(True), ImageInfo.has_thumbnail.is_(True))).all()
    for info in infos:
        derived = derived_root / info.image_id
        stale = [attr for attr, name in (('has_webp', 'image.webp'), ('has_thumbnail', 'thumbnail.webp'))
                 if getattr(info, attr) is True and not (derived / name).exists()]
        if not stale:
            continue
        image = info.image
        if image is None or not (paths['images'] / image.path).is_file():
            continue
        for attr in stale:
            setattr(info, attr, False)
            cleared += 1
    if cleared:
        db.session.commit()
        logger.info(f"Cleared {cleared:,} image preview flag(s) whose files are gone; they'll be made again")
    return cleared
