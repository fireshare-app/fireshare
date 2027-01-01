"""What surrounds a video or an image, for the panel beside it: what else came from the same
session, its game, the collections it is in, the recording an image was taken during, and what
its file is.

Only what this visitor would find in the library's own lists is named. Someone who came by a
link to a private video learns nothing here about the rest, and nobody does who would have to
sign in to browse.
"""
from datetime import datetime, timedelta
from functools import lru_cache
from itertools import accumulate
from pathlib import Path

from flask import current_app
from flask_login import current_user
from PIL import Image as Picture
from sqlalchemy import or_, select

from . import access, db, logger, remote_storage, video_edit
from .models import (Collection, CollectionVideo, GameMetadata, Image, ImageGameLink, ImageInfo, Video,
                     VideoGameLink, VideoInfo)

# A break longer than this ends a session, and none reaches further than this from what was opened.
BREAK = timedelta(hours=2)
REACH = timedelta(hours=12)
# The most of a session that is listed, nearest first, and how much is looked through for it.
MOST = 24
_LOOK = 400
# The longest recording an image is looked for in.
LONGEST = timedelta(hours=12)
COLORS = 6


def _may_browse():
    from .api.decorators import browse_requires_login
    return current_user.is_authenticated or not browse_requires_login()


def _listed(model, info):
    """The filters that keep a query to what the lists show this visitor."""
    from .api.helpers import in_library, viewer_sees_private
    filters = [model.available.is_(True), *in_library(info)]
    if not viewer_sees_private():
        filters.append(info.private.is_(False))
    return filters


def _when(media):
    return media.recorded_at if isinstance(media, Video) else media.created_at


def _id(media):
    return media.video_id if isinstance(media, Video) else media.image_id


def _length(media):
    seconds = media.info.duration if isinstance(media, Video) and media.info else None
    return timedelta(seconds=seconds or 0)


def _began(media):
    """When a recording began, or an image was taken. A video is dated by its file's time when
    neither the file nor its name says, and a recorder last writes to a file as it stops. That
    date has the fraction of a second the others don't, or is the time the scan found on it.
    One made here (source_kind) is dated by what it was made from."""
    when = _when(media)
    if not isinstance(media, Video) or media.source_kind:
        return when
    of_file = when.microsecond or (
        media.scan_mtime_ns and abs((when - datetime.fromtimestamp(media.scan_mtime_ns / 1e9)).total_seconds()) < 0.01)
    return when - _length(media) if of_file else when


def _game_ids(media):
    link, column = ((VideoGameLink, VideoGameLink.video_id) if isinstance(media, Video)
                    else (ImageGameLink, ImageGameLink.image_id))
    return [g for (g,) in db.session.query(link.game_id).filter(column == _id(media))]


def _together(model, media, game_ids):
    """Whether a row of `model` belongs with `media`: from the same person, or of the same game."""
    same = [model.uploaded_by.is_(None) if media.uploaded_by is None else model.uploaded_by == media.uploaded_by]
    if game_ids:
        link, mine = ((VideoGameLink, Video.video_id) if model is Video else (ImageGameLink, Image.image_id))
        theirs = link.video_id if model is Video else link.image_id
        same.append(mine.in_(select(theirs).where(link.game_id.in_(game_ids))))
    return or_(*same)


def _open(media):
    """Whether the visitor gets in without being asked for the video's password."""
    return not isinstance(media, Video) or (access.may_open(media.info) and access.past_password(media.info))


def _item(media):
    video, info = isinstance(media, Video), media.info
    width, height = info.played_size if video else (info.width, info.height)
    return {
        'type': 'video' if video else 'image',
        'id': _id(media),
        'title': info.title or Path(media.path).stem,
        'at': _when(media).isoformat(),
        'width': width,
        'height': height,
        'duration': round(info._cropped_duration()) if video and info.duration else None,
        'private': bool(info.private),
    }


def session_of(media):
    """{from, to, items}: what was recorded and captured around the same time, in order, with
    this one among it. None when there is nothing else, or nobody knows when this one is from."""
    when = _when(media)
    if when is None or media.info is None or not _may_browse():
        return None
    games = _game_ids(media)
    found = []
    for model, info, column in ((Video, VideoInfo, Video.recorded_at), (Image, ImageInfo, Image.created_at)):
        # The nearest on each side, so a busy day can't push out what is next to this one.
        near = (model.query.join(info).filter(*_listed(model, info), _together(model, media, games)))
        found += near.filter(column.between(when - REACH, when)).order_by(column.desc()).limit(_LOOK).all()
        found += near.filter(column > when, column <= when + REACH).order_by(column).limit(_LOOK).all()
    around = [m for m in {(type(m), m.id): m for m in found}.values()
              if not (type(m) is type(media) and m.id == media.id) and m.info is not None and _open(m)]
    around = sorted([*around, media], key=lambda m: (_when(m), _id(m)))
    here = next(i for i, m in enumerate(around) if m is media)
    # The last end up to each one, and the first start from it on: what came right before can be
    # over long before a recording it was taken during is.
    starts = [_began(m) for m in around]
    ended = list(accumulate((s + _length(m) for s, m in zip(starts, around)), max))
    begins = list(accumulate(reversed(starts), min))[::-1]
    first = last = here
    while first > 0 and begins[first] - ended[first - 1] <= BREAK:
        first -= 1
    while last < len(around) - 1 and begins[last + 1] - ended[last] <= BREAK:
        last += 1
    if last - first + 1 > MOST:
        first = max(first, min(here - MOST // 2, last - MOST + 1))
        last = first + MOST - 1
    items = [_item(m) for m in around[first:last + 1]]
    return {'from': items[0]['at'], 'to': items[-1]['at'], 'items': items} if len(items) > 1 else None


def game_of(media):
    """The game with how many videos and images its page shows this visitor. `listed` is
    whether there is a page to go to."""
    from .api.game import game_is_listed, game_json_with_assets
    ids = _game_ids(media)
    game = db.session.get(GameMetadata, ids[0]) if ids else None
    if game is None:
        return None
    out = {**game_json_with_assets(game), 'listed': False, 'videos': 0, 'images': 0}
    if not _may_browse() or not game_is_listed(game):
        return out
    videos = (Video.query.join(VideoInfo).join(VideoGameLink, VideoGameLink.video_id == Video.video_id)
              .filter(VideoGameLink.game_id == game.id, *_listed(Video, VideoInfo)).count())
    images = (Image.query.join(ImageInfo).join(ImageGameLink, ImageGameLink.image_id == Image.image_id)
              .filter(ImageGameLink.game_id == game.id, *_listed(Image, ImageInfo)).count())
    return {**out, 'listed': True, 'videos': videos, 'images': images}


def collections_of(video):
    """The collections the visitor can find this video in. None for a video they couldn't
    have found by themselves: a collection never says which private video it holds
    (collection._reveals_video_id), so neither does this."""
    from .api import collection as c
    if not _may_browse() or not c._reveals_video_id(video):
        return []
    links = (CollectionVideo.query.join(Collection).filter(CollectionVideo.video_id == video.video_id)
             .order_by(db.func.lower(Collection.title), Collection.id).all())
    out = []
    for link in links:
        state = c.access_state(link.collection)
        if state is None and c._listed(link.collection, state) and c.link_shown(link.collection, link):
            out.append({'uuid': link.collection.uuid, 'title': link.collection.title})
    return out


def recording_of(image):
    """The video that was being recorded when this image was taken, and where in it: {id,
    title, at, width, height}."""
    when = image.created_at
    if when is None or not _may_browse():
        return None
    near = (Video.query.join(VideoInfo)
            .filter(*_listed(Video, VideoInfo), _together(Video, image, _game_ids(image)), VideoInfo.duration.isnot(None)))
    videos = near.filter(Video.recorded_at.between(when - LONGEST, when)).order_by(Video.recorded_at.desc()).limit(_LOOK).all()
    # Dated by when they ended.
    videos += (near.filter(Video.recorded_at > when, Video.recorded_at <= when + LONGEST)
               .order_by(Video.recorded_at).limit(_LOOK).all())
    for video in videos:
        offset = (when - _began(video)).total_seconds()
        at = video.info.played_at(offset) if 0 <= offset <= video.info.duration and _open(video) else None
        if at is not None:
            item = _item(video)
            return {**{k: item[k] for k in ('id', 'title', 'width', 'height')}, 'at': round(at, 2)}
    return None


def file_of(video):
    """What the video's file is. Its name and its audio tracks are for those who may edit it."""
    info = video.info
    size = None
    try:
        size = (current_app.config['PATHS']['video'] / video.path).stat().st_size
    except OSError:
        kept = remote_storage.rows_for('video', video.video_id).get('original')
        size = kept.size if kept is not None else None
    try:
        codec = (info.vcodec or {}).get('codec_name')
        framerate = info.framerate
    except (IndexError, KeyError, TypeError, ValueError, ZeroDivisionError):
        codec = framerate = None
    width, height = info.original_size
    out = {'size': size, 'width': width, 'height': height, 'framerate': framerate, 'codec': codec}
    if current_user.is_authenticated and current_user.can_modify(video, 'edit'):
        out['name'] = Path(video.path).name
        out['audio'] = [video_edit.track_label(s, i) for i, s in enumerate(info.audio_streams)]
    return out


@lru_cache(maxsize=256)
def _colors(path, _mtime):
    with Picture.open(path) as picture:
        small = picture.convert('RGB')
        small.thumbnail((96, 96))
        reduced = small.quantize(24, method=Picture.Quantize.MEDIANCUT).convert('RGB')
    counts = {color: n for n, color in reduced.getcolors()}
    # The most common first, then whichever stands out most from those picked, weighed by how
    # much of the picture it is.
    picked = [max(counts, key=counts.get)]

    def apart(color):
        return min(sum((a - b) ** 2 for a, b in zip(color, p)) for p in picked) ** 0.5
    while len(picked) < COLORS:
        best = max(counts, key=lambda color: apart(color) * counts[color] ** 0.25)
        if apart(best) < 12:
            break
        picked.append(best)
    return tuple('#%02X%02X%02X' % color for color in picked)


def colors_of(image):
    """Up to six of the image's main colours, as hex. None while it has no small copy."""
    derived = Path(current_app.config['PATHS']['processed'], 'derived', image.image_id)
    for path in (derived / 'thumbnail.webp', derived / 'image.webp'):
        try:
            return list(_colors(str(path), path.stat().st_mtime_ns))
        except FileNotFoundError:
            continue
        except (OSError, ValueError) as e:
            logger.warning(f'Could not read the colours of image {image.image_id}: {e}')
    return []


def of_video(video):
    return {'session': session_of(video), 'game': game_of(video), 'collections': collections_of(video),
            'file': file_of(video)}


def of_image(image):
    return {'session': session_of(image), 'game': game_of(image), 'recording': recording_of(image),
            'colors': colors_of(image)}
