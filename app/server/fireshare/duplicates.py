"""Merging library entries that list the same file twice.

A video or image is identified by a hash of its content (video_id, image_id), and
the library lists each once. Before scans checked for it (cli._lost_insert_race),
two copies of one file uploaded together could each be listed, so the same video
or image showed twice. This keeps the first of each and removes the rest. Tags,
games, views and collections are kept by video_id or image_id, so they stay with
the entry that is kept. No file is deleted.
"""
from sqlalchemy import func

from . import db, logger
from .models import Image, ImageInfo, Video, VideoInfo


def _extra_row_ids(model, id_attr, order_by):
    """The primary keys of every row after the first for each id listed more than
    once, the first being the one order_by puts first."""
    id_col = getattr(model, id_attr)
    repeated = [media_id for (media_id,) in db.session.query(id_col)
                .group_by(id_col).having(func.count(model.id) > 1)]
    extra = []
    for media_id in repeated:
        rows = model.query.filter(id_col == media_id).order_by(*order_by).all()
        extra.extend(row.id for row in rows[1:])
    return repeated, extra


def _merge(media, info, id_attr):
    """Merge one kind's duplicate rows. Returns how many entries were listed more
    than once."""
    # The entry kept is one whose file is there, the earliest listed among those.
    repeated, extra = _extra_row_ids(media, id_attr, (media.available.desc(), media.id))
    # Its details (title, privacy and the rest) are the first ones made: they are
    # the ones every edit since went to, as an edit changes the first it finds.
    _, extra_info = _extra_row_ids(info, id_attr, (info.id,))
    # By primary key, in bulk: the relationships between the two would otherwise let
    # the ORM reach the rows being kept.
    if extra:
        media.query.filter(media.id.in_(extra)).delete(synchronize_session=False)
    if extra_info:
        info.query.filter(info.id.in_(extra_info)).delete(synchronize_session=False)
    return len(repeated)


def merge_duplicate_entries():
    """Keep one entry for each video and image listed more than once. Returns
    {'videos': n, 'images': n}, the number of each that were."""
    videos = _merge(Video, VideoInfo, 'video_id')
    images = _merge(Image, ImageInfo, 'image_id')
    db.session.commit()
    if videos or images:
        logger.info(f"Merged duplicate entries: {videos} video(s) and {images} image(s) were listed more than once")
    return {'videos': videos, 'images': images}
