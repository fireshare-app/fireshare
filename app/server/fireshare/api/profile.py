"""Public profile pages, profile editing, and avatars.

Security notes for everything in this module:

* Every username arriving from a URL or body is put through
  permissions.normalize_username() before it reaches the database or the
  filesystem. It only ever matches ``[A-Za-z0-9][A-Za-z0-9_.-]*[A-Za-z0-9]``, so
  path traversal, NUL bytes, and bidi/homoglyph tricks are rejected at the edge
  rather than escaped later.
* Avatar files are named from the integer primary key, never from a username or
  an uploaded filename, so no request can influence the path that gets written.
* Uploaded avatars are decoded and re-encoded through Pillow rather than stored
  as received. That strips EXIF and renders a polyglot file (a valid image whose
  tail is script or archive data) inert, because only the decoded pixels survive.
* Sort parameters are matched against an allowlist before reaching text(), which
  is what keeps them out of the SQL string.
"""
import io
import os
import tempfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from flask import current_app, jsonify, make_response, request, Response, send_file, render_template, redirect, abort
from flask_login import login_required, current_user
from sqlalchemy import func
from sqlalchemy.sql import text

from .. import access, db, logger, upload_body, upload_limits
from .. import permissions as perms
from ..models import (User, Video, VideoInfo, VideoView, VideoTagLink, VideoGameLink,
                      Image, ImageInfo, ImageView, ImageTagLink, ImageGameLink,
                      GameMetadata)
from . import api
from .decorators import admin_required, json_body, browse_login_required, browse_requires_login
from .helpers import in_library, public_base_url

# Re-encoded output is always WebP, so one extension covers every upload.
AVATAR_EXTENSION = 'webp'
AVATAR_SIZE = 256
AVATAR_QUALITY = 82
# Matches the SteamGridDB hero crop this replaces, so an uploaded banner and the
# auto-derived game art sit at the same proportions.
BANNER_WIDTH = 1920
BANNER_HEIGHT = 620
BANNER_QUALITY = 82
# Hearth's icon for the server. It goes with the server's name, so it is small.
SERVER_PICTURE_SIZE = 160
SERVER_PICTURE_QUALITY = 85
# Generous for a 256px square, tight enough that a worker never buffers anything
# large. Checked before the body is read, then again against what was read.
AVATAR_MAX_UPLOAD_BYTES = 5 * 1024 * 1024
# A decoded image larger than this is a decompression bomb, not an avatar: a few
# hundred KB of crafted PNG can expand to gigabytes of pixels in memory.
AVATAR_MAX_DECODED_PIXELS = 50_000_000
# What is read of an animated avatar at most: its frames, and the pixels in all of them.
# One with more stands still. The frames kept are fewer, no two closer than FRAME_MS.
ANIMATION_MAX_READ = 1500
ANIMATION_MAX_PIXELS = 400_000_000
ANIMATION_MAX_FRAMES = 300
ANIMATION_FRAME_MS = 30
ANIMATION_QUALITY = 75
# A phone's photo can hold several pictures too, which are no animation.
ANIMATED_FORMATS = ('GIF', 'PNG', 'WEBP', 'AVIF')

ALLOWED_VIDEO_SORTS = (
    'updated_at desc',
    'updated_at asc',
    'video_info.title desc',
    'video_info.title asc',
    'views desc',
    'views asc',
)

ALLOWED_IMAGE_SORTS = (
    'updated_at desc',
    'updated_at asc',
    'image_info.title desc',
    'image_info.title asc',
)


# ---------------------------------------------------------------------------
# Lookup helpers
# ---------------------------------------------------------------------------

def _avatar_dir():
    return Path(current_app.config['PATHS']['data']) / 'avatars'


def _avatar_path(user_id):
    """Absolute path to a user's avatar file.

    user_id is an integer primary key read back from the database, so this path
    is never influenced by request content.
    """
    return _avatar_dir() / f"{int(user_id)}.{AVATAR_EXTENSION}"


def _animation_path(user_id):
    """Absolute path to the animation of an avatar that moves. See _avatar_path on naming."""
    return _avatar_dir() / f"{int(user_id)}.animated.{AVATAR_EXTENSION}"


def remove_avatar_files(user_id, still=True):
    """Take away someone's avatar, or with still=False only the animation of it."""
    for path in ([_avatar_path(user_id)] if still else []) + [_animation_path(user_id)]:
        try:
            path.unlink(missing_ok=True)
        except OSError as ex:
            logger.warning(f'Could not remove avatar file {path}: {ex}')


def _banner_dir():
    return Path(current_app.config['PATHS']['data']) / 'banners'


def _banner_path(user_id):
    """Absolute path to a user's banner file. See _avatar_path on naming."""
    return _banner_dir() / f"{int(user_id)}.{AVATAR_EXTENSION}"


def _lookup_user(username):
    """Resolve a username from a URL to a User, or None.

    Returns None for a malformed username without touching the database, so an
    invalid name and a missing account are indistinguishable to the caller.
    """
    normalized = perms.normalize_username(username)
    if normalized is None:
        return None
    # SQLAlchemy parameterizes this; the normalization above is what keeps the
    # value out of paths and rendered output further down.
    return User.query.filter(func.lower(User.username) == normalized.lower()).first()


def _can_view_profile(user):
    """Whether the current requester may see this profile at all."""
    if user is None or user.disabled:
        return False
    if user.profile_public:
        return True
    # A hidden profile is still reachable by its owner and by administrators.
    if not current_user.is_authenticated:
        return False
    return current_user.id == user.id or current_user.admin


def _can_view_private_media(user):
    """Whether the requester may see this user's private uploads."""
    if not current_user.is_authenticated:
        return False
    if current_user.id == user.id:
        return True  # you always see your own
    return current_user.can(perms.VIEW_PRIVATE)


def _resolve_or_404(username):
    """Return a viewable user, or abort with 404.

    A hidden or disabled profile 404s rather than 403s so the response never
    confirms that the account exists.
    """
    user = _lookup_user(username)
    if not _can_view_profile(user):
        abort(404)
    return user


# ---------------------------------------------------------------------------
# Profile
# ---------------------------------------------------------------------------

@api.route('/api/users/<username>/profile', methods=['GET'])
@browse_login_required()
def get_user_profile(username):
    user = _resolve_or_404(username)
    include_private = _can_view_private_media(user)

    video_q = Video.query.join(VideoInfo).filter(
        Video.uploaded_by == user.id, Video.available == True, *in_library(VideoInfo)
    )
    image_q = Image.query.join(ImageInfo).filter(
        Image.uploaded_by == user.id, Image.available == True, *in_library(ImageInfo)
    )

    public_videos = video_q.filter(VideoInfo.private == False).count()
    public_images = image_q.filter(ImageInfo.private == False).count()
    total_videos = video_q.count() if include_private else public_videos
    total_images = image_q.count() if include_private else public_images

    visible_video_ids = [
        v.video_id for v in (
            video_q if include_private else video_q.filter(VideoInfo.private == False)
        ).with_entities(Video.video_id).all()
    ]
    visible_image_ids = [
        i.image_id for i in (
            image_q if include_private else image_q.filter(ImageInfo.private == False)
        ).with_entities(Image.image_id).all()
    ]

    total_views = 0
    game_counts = Counter()
    if visible_video_ids:
        total_views += VideoView.query.filter(VideoView.video_id.in_(visible_video_ids)).count()
        game_counts.update(
            row.game_id for row in VideoGameLink.query
            .filter(VideoGameLink.video_id.in_(visible_video_ids))
            .with_entities(VideoGameLink.game_id).all()
        )
    if visible_image_ids:
        total_views += ImageView.query.filter(ImageView.image_id.in_(visible_image_ids)).count()
        game_counts.update(
            row.game_id for row in ImageGameLink.query
            .filter(ImageGameLink.image_id.in_(visible_image_ids))
            .with_entities(ImageGameLink.game_id).all()
        )
    game_ids = set(game_counts)

    # Most recent upload across whatever this viewer can see, so the profile can
    # say how active the account is. Uses created_at (when it entered the
    # library) rather than updated_at, which later edits would bump.
    last_upload = None
    if visible_video_ids:
        last_upload = (Video.query
                       .filter(Video.video_id.in_(visible_video_ids))
                       .with_entities(func.max(Video.created_at)).scalar())
    if visible_image_ids:
        newest_image = (Image.query
                        .filter(Image.image_id.in_(visible_image_ids))
                        .with_entities(func.max(Image.created_at)).scalar())
        if newest_image and (last_upload is None or newest_image > last_upload):
            last_upload = newest_image

    # Header art comes from whichever game this person uploads most, so a profile
    # looks like what they actually play without anyone having to upload a banner.
    # Ties break on the lower game id to keep the choice stable between requests.
    banner_game = None
    if game_counts:
        top_game_id = min(game_counts, key=lambda gid: (-game_counts[gid], gid))
        game = db.session.get(GameMetadata, top_game_id)
        if game and game.steamgriddb_id:
            art = game.json()
            banner_game = {
                'name': art['name'],
                'steamgriddb_id': art['steamgriddb_id'],
                # hero_2 is the wide banner crop; hero_1 is the fallback.
                'banner_url': art['banner_url'],
                'hero_url': art['hero_url'],
                'upload_count': game_counts[top_game_id],
            }

    is_self = current_user.is_authenticated and current_user.id == user.id

    payload = user.profile_json()
    payload.update({
        'stats': {
            'videos': total_videos,
            'images': total_images,
            'public_videos': public_videos,
            'public_images': public_images,
            'private_videos': total_videos - public_videos if include_private else 0,
            'private_images': total_images - public_images if include_private else 0,
            'total_views': total_views,
            'games': len(game_ids),
        },
        'banner_game': banner_game,
        'last_upload_at': last_upload.isoformat() if last_upload else None,
        'is_self': is_self,
        'can_edit': is_self or (current_user.is_authenticated and current_user.admin),
        'showing_private': include_private,
        'profile_public': bool(user.profile_public),
    })
    return jsonify(payload)


@api.route('/api/users/<username>/videos', methods=['GET'])
@browse_login_required()
def get_user_videos(username):
    user = _resolve_or_404(username)

    sort = request.args.get('sort', 'updated_at desc')
    if sort not in ALLOWED_VIDEO_SORTS:
        return jsonify({'error': 'Invalid sort parameter'}), 400

    query = Video.query.join(VideoInfo).filter(
        Video.uploaded_by == user.id, Video.available == True, *in_library(VideoInfo)
    )
    if not _can_view_private_media(user):
        query = query.filter(VideoInfo.private == False)
    # Safe: sort is one of ALLOWED_VIDEO_SORTS, never the raw parameter.
    if 'views' not in sort:
        query = query.order_by(text(sort))

    from .helpers import video_games, video_tags, video_view_counts

    videos = query.all()
    ids = [v.video_id for v in videos]
    views, tags, games = video_view_counts(ids), video_tags(ids), video_games(ids)
    videos_json = []
    for v in videos:
        vjson = v.json()
        vjson['view_count'] = views.get(v.video_id, 0)
        vjson['tags'] = tags.get(v.video_id, [])
        vjson.update(games[v.video_id])
        if vjson.get('info', {}).get('has_password'):
            vjson['info']['session_unlocked'] = access.session_unlocked(v.video_id)
        videos_json.append(vjson)

    if sort == 'views asc':
        videos_json.sort(key=lambda d: d['view_count'])
    elif sort == 'views desc':
        videos_json.sort(key=lambda d: d['view_count'], reverse=True)

    return jsonify({'videos': videos_json})


@api.route('/api/users/<username>/images', methods=['GET'])
@browse_login_required()
def get_user_images(username):
    user = _resolve_or_404(username)

    sort = request.args.get('sort', 'updated_at desc')
    if sort not in ALLOWED_IMAGE_SORTS:
        return jsonify({'error': 'Invalid sort parameter'}), 400

    query = Image.query.join(ImageInfo).filter(
        Image.uploaded_by == user.id, Image.available == True, *in_library(ImageInfo)
    )
    if not _can_view_private_media(user):
        query = query.filter(ImageInfo.private == False)

    from .image import _image_list_json
    result = _image_list_json(query.order_by(text(sort)).all())

    return jsonify({'images': result})


@api.route('/api/users/<username>/games', methods=['GET'])
@browse_login_required()
def get_user_games(username):
    """Games this user has uploaded for, newest-uploaded first.

    Mirrors /api/games so the profile tab can render the same cards, but scoped
    to the media this viewer is allowed to see and annotated with how much of it
    this person contributed.
    """
    user = _resolve_or_404(username)
    include_private = _can_view_private_media(user)

    video_q = Video.query.join(VideoInfo).filter(
        Video.uploaded_by == user.id, Video.available == True, *in_library(VideoInfo)
    )
    image_q = Image.query.join(ImageInfo).filter(
        Image.uploaded_by == user.id, Image.available == True, *in_library(ImageInfo)
    )
    if not include_private:
        video_q = video_q.filter(VideoInfo.private == False)
        image_q = image_q.filter(ImageInfo.private == False)

    video_ids = [v.video_id for v in video_q.with_entities(Video.video_id).all()]
    image_ids = [i.image_id for i in image_q.with_entities(Image.image_id).all()]

    video_counts = Counter()
    image_counts = Counter()
    if video_ids:
        video_counts.update(
            row.game_id for row in VideoGameLink.query
            .filter(VideoGameLink.video_id.in_(video_ids))
            .with_entities(VideoGameLink.game_id).all()
        )
    if image_ids:
        image_counts.update(
            row.game_id for row in ImageGameLink.query
            .filter(ImageGameLink.image_id.in_(image_ids))
            .with_entities(ImageGameLink.game_id).all()
        )

    game_ids = set(video_counts) | set(image_counts)
    if not game_ids:
        return jsonify([])

    from .game import game_json_with_assets

    games = GameMetadata.query.filter(GameMetadata.id.in_(game_ids)).all()
    result = []
    for game in games:
        data = game_json_with_assets(game)
        data['video_count'] = video_counts.get(game.id, 0)
        data['image_count'] = image_counts.get(game.id, 0)
        result.append(data)

    # Most-uploaded first, then alphabetically, matching how the banner picks.
    result.sort(key=lambda g: (-(g['video_count'] + g['image_count']), (g['name'] or '').lower()))
    resp = jsonify(result)
    resp.headers['Cache-Control'] = 'no-store'
    return resp


@api.route('/api/account/profile', methods=['PUT'])
@login_required
@json_body
def update_own_profile():
    body = request.json_body

    if 'display_name' in body:
        error = perms.display_name_error(body.get('display_name'), current_user.display_name)
        if error:
            return jsonify({'error': error, 'field': 'display_name'}), 400
        current_user.display_name = perms.changed_display_name(body.get('display_name'), current_user.display_name)
    if 'bio' in body:
        current_user.bio = perms.clean_bio(body.get('bio'))
    if 'profile_public' in body:
        current_user.profile_public = bool(body.get('profile_public'))

    db.session.commit()
    return jsonify(current_user.profile_json() | {'profile_public': bool(current_user.profile_public)})


# ---------------------------------------------------------------------------
# Avatars
# ---------------------------------------------------------------------------

@api.route('/api/users/<username>/avatar', methods=['GET'])
def get_user_avatar(username):
    """Serve a user's avatar.

    Available for any enabled account, including one whose aggregated profile
    page is hidden: the avatar sits next to that user's public uploads in the
    feed, which is a different surface from the browsable profile.

    With ?play=1 it is the animation of one that moves. Without, it always stands still,
    so that whatever shows it has to ask for the rest.
    """
    user = _lookup_user(username)
    if user is None or user.disabled or not user.has_avatar:
        abort(404)

    path = _avatar_path(user.id)
    if request.args.get('play') and user.avatar_animated and _animation_path(user.id).is_file():
        path = _animation_path(user.id)
    if not path.is_file():
        abort(404)

    response = send_file(str(path), mimetype='image/webp', conditional=True)
    # The filename carries a version query param, so the bytes at this URL never
    # change; nosniff keeps a browser from reinterpreting them as anything else.
    response.headers['Cache-Control'] = 'public, max-age=31536000, immutable'
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['Content-Security-Policy'] = "default-src 'none'; img-src 'self'"
    return response


def encode_profile_image(file_storage, kind, see_through=False):
    """Validate and re-encode an uploaded avatar, banner or server picture. Returns (webp bytes, None),
    or (None, an error message).

    kind is 'avatar' (square), 'banner' (wide) or 'server' (square, and may be see-through,
    as logos are). Only decoded pixel data is returned:
    the original bytes are never kept, so trailing payloads and embedded metadata
    cannot survive the round trip. see_through keeps what is see-through for any kind.
    """
    if kind == 'avatar':
        target_size = (AVATAR_SIZE, AVATAR_SIZE)
        quality = AVATAR_QUALITY
    elif kind == 'banner':
        target_size = (BANNER_WIDTH, BANNER_HEIGHT)
        quality = BANNER_QUALITY
    elif kind == 'server':
        target_size = (SERVER_PICTURE_SIZE, SERVER_PICTURE_SIZE)
        quality = SERVER_PICTURE_QUALITY
    else:
        raise ValueError(f'unknown image kind {kind!r}')

    from PIL import Image as PILImage, ImageOps, UnidentifiedImageError

    # Read one byte past the cap so a body with a missing or lying Content-Length
    # is still bounded.
    raw = file_storage.read(AVATAR_MAX_UPLOAD_BYTES + 1)
    if not raw:
        return None, 'The uploaded file was empty.'
    if len(raw) > AVATAR_MAX_UPLOAD_BYTES:
        return None, _image_too_big()

    try:
        with PILImage.open(io.BytesIO(raw)) as probe:
            # Pillow reads dimensions from the header without decoding pixels, so
            # a bomb is caught before any large allocation happens.
            width, height = probe.size
            if width <= 0 or height <= 0:
                return None, 'That image could not be read.'
            if width * height > upload_limits.max_image_pixels(AVATAR_MAX_DECODED_PIXELS):
                return None, 'That image is too large to process.'
            probe.verify()
    except (UnidentifiedImageError, PILImage.DecompressionBombError):
        return None, 'That file is not a supported image.'
    except Exception:
        return None, 'That image could not be read.'

    # verify() leaves the file object unusable, so decode from a fresh buffer.
    try:
        with PILImage.open(io.BytesIO(raw)) as img:
            img.seek(0)  # animated source: keep the first frame only
            # Honour EXIF rotation before the orientation tag is discarded.
            img = ImageOps.exif_transpose(img)
            clear = (see_through or kind == 'server') and (img.mode in ('RGBA', 'LA', 'PA') or 'transparency' in img.info)
            img = img.convert('RGBA' if clear else 'RGB')
            # Centre-crop to the target aspect, then scale to the stored size.
            img = ImageOps.fit(img, target_size, method=PILImage.LANCZOS)

            out = io.BytesIO()
            img.save(out, 'WEBP', quality=quality, method=4)
            return out.getvalue(), None
    except PILImage.DecompressionBombError:
        return None, 'That image is too large to process.'
    except Exception as ex:
        logger.error(f'Failed to process {kind}: {ex}')
        return None, 'That image could not be processed.'


def _is_animated(raw):
    from PIL import Image as PILImage
    try:
        with PILImage.open(io.BytesIO(raw)) as img:
            return img.format in ANIMATED_FORMATS and bool(getattr(img, 'is_animated', False))
    except Exception:
        return False


def _encode_animation(raw):
    """An animated picture as an animated WebP of an avatar's size, or None when it has too
    much in it or can't be read. As with a still one, only its decoded pixels are kept.
    Frames are read one after another, and no more of them than the limits allow."""
    from PIL import Image as PILImage, ImageOps
    frames, times = [], []
    try:
        with PILImage.open(io.BytesIO(raw)) as img:
            pixels = img.size[0] * img.size[1]
            # A PNG can have a picture for what doesn't play it, which isn't one of its frames.
            at = 1 if img.info.get('default_image') else 0
            read = 0
            while True:
                try:
                    img.seek(at)
                except EOFError:
                    break
                read += 1
                if read > ANIMATION_MAX_READ or read * pixels > ANIMATION_MAX_PIXELS:
                    return None
                img.load()
                time = int(img.info.get('duration') or 0)
                # Browsers take one this short for one that doesn't say.
                time = time if time > 10 else 100
                if times and times[-1] < ANIMATION_FRAME_MS:
                    times[-1] += time
                else:
                    if len(frames) == ANIMATION_MAX_FRAMES:
                        return None
                    frames.append(ImageOps.fit(img.convert('RGBA'), (AVATAR_SIZE, AVATAR_SIZE), method=PILImage.LANCZOS))
                    times.append(time)
                at += 1
        if len(frames) < 2:
            return None
        out = io.BytesIO()
        frames[0].save(out, 'WEBP', save_all=True, append_images=frames[1:], duration=times, loop=0,
                       quality=ANIMATION_QUALITY, method=2)
        return out.getvalue()
    except Exception as ex:
        logger.warning(f'Could not keep an avatar animated: {ex}')
        return None


def _image_too_big():
    return f'Images must be smaller than {AVATAR_MAX_UPLOAD_BYTES // (1024 * 1024)}MB.'


def admit_profile_image(limit=AVATAR_MAX_UPLOAD_BYTES):
    """End a request that brings an avatar or banner when it is too big, before it is read."""
    upload_body.at_most(limit, lambda: make_response(jsonify({'error': _image_too_big()}), 400))


def _store_profile_image(user, file_storage, kind):
    """Save an uploaded avatar or banner as the user's. Returns None on success or an
    error message. An avatar that moves is saved standing still, and once more moving.
    The caller commits."""
    raw = file_storage.read(AVATAR_MAX_UPLOAD_BYTES + 1)
    moves = kind == 'avatar' and len(raw) <= AVATAR_MAX_UPLOAD_BYTES and _is_animated(raw)
    data, error = encode_profile_image(io.BytesIO(raw), kind, see_through=moves)
    if error:
        return error
    animation = _encode_animation(raw) if moves else None
    if kind != 'avatar':
        return _write_picture(_banner_path(user.id), data)
    error = _write_picture(_avatar_path(user.id), data)
    if error:
        return error
    if animation and _write_picture(_animation_path(user.id), animation):
        animation = None  # It stands still, then.
    if not animation:
        remove_avatar_files(user.id, still=False)
    user.avatar_animated = animation is not None
    return None


def _write_picture(target, data):
    """Returns None on success or an error message."""
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        # Write to a temp file in the destination directory and replace, so a
        # concurrent read never observes a partially written avatar.
        fd, tmp_name = tempfile.mkstemp(dir=str(target.parent), suffix='.tmp')
        try:
            with os.fdopen(fd, 'wb') as tmp:
                tmp.write(data)
            os.replace(tmp_name, str(target))
        except Exception:
            if os.path.exists(tmp_name):
                os.remove(tmp_name)
            raise
    except Exception as ex:
        logger.error(f'Failed to save {target}: {ex}')
        return 'That image could not be processed.'
    return None


@api.route('/api/account/avatar', methods=['POST'])
@login_required
def upload_own_avatar():
    admit_profile_image()
    if 'file' not in request.files:
        return jsonify({'error': 'No file was provided.'}), 400

    error = _store_profile_image(current_user, request.files['file'], 'avatar')
    if error:
        return jsonify({'error': error}), 400

    current_user.avatar_version = (current_user.avatar_version or 0) + 1
    db.session.commit()
    logger.info(f"User '{current_user.username}' updated their avatar")
    return jsonify({'avatar_url': current_user.avatar_url()})


@api.route('/api/account/avatar', methods=['DELETE'])
@login_required
def delete_own_avatar():
    remove_avatar_files(current_user.id)
    current_user.avatar_version = 0
    current_user.avatar_animated = False
    db.session.commit()
    return jsonify({'avatar_url': None})


@api.route('/api/users/<username>/avatar', methods=['DELETE'])
@admin_required
def delete_user_avatar(username):
    """Let an administrator remove someone else's avatar (moderation)."""
    user = _lookup_user(username)
    if user is None:
        abort(404)

    remove_avatar_files(user.id)
    user.avatar_version = 0
    user.avatar_animated = False
    db.session.commit()
    logger.info(f"Admin '{current_user.username}' removed the avatar for '{user.username}'")
    return jsonify({'avatar_url': None})


# ---------------------------------------------------------------------------
# Banners
# ---------------------------------------------------------------------------

@api.route('/api/users/<username>/banner', methods=['GET'])
def get_user_banner(username):
    """Serve a user's uploaded banner. Same reasoning as get_user_avatar."""
    user = _lookup_user(username)
    if user is None or user.disabled or not user.has_banner:
        abort(404)

    path = _banner_path(user.id)
    if not path.is_file():
        abort(404)

    response = send_file(str(path), mimetype='image/webp', conditional=True)
    response.headers['Cache-Control'] = 'public, max-age=31536000, immutable'
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['Content-Security-Policy'] = "default-src 'none'; img-src 'self'"
    return response


@api.route('/api/account/banner', methods=['POST'])
@login_required
def upload_own_banner():
    admit_profile_image()
    if 'file' not in request.files:
        return jsonify({'error': 'No file was provided.'}), 400

    error = _store_profile_image(current_user, request.files['file'], 'banner')
    if error:
        return jsonify({'error': error}), 400

    current_user.banner_version = (current_user.banner_version or 0) + 1
    db.session.commit()
    logger.info(f"User '{current_user.username}' updated their profile banner")
    return jsonify({'banner_url': current_user.banner_url()})


@api.route('/api/account/banner', methods=['DELETE'])
@login_required
def delete_own_banner():
    """Remove the override, so the profile falls back to game art or the gradient."""
    path = _banner_path(current_user.id)
    if path.is_file():
        try:
            path.unlink()
        except OSError as ex:
            logger.warning(f'Could not remove banner file {path}: {ex}')

    current_user.banner_version = 0
    db.session.commit()
    return jsonify({'banner_url': None})


@api.route('/api/users/<username>/banner', methods=['DELETE'])
@admin_required
def delete_user_banner(username):
    """Let an administrator remove someone else's banner (moderation)."""
    user = _lookup_user(username)
    if user is None:
        abort(404)

    path = _banner_path(user.id)
    if path.is_file():
        try:
            path.unlink()
        except OSError as ex:
            logger.warning(f'Could not remove banner file {path}: {ex}')

    user.banner_version = 0
    db.session.commit()
    logger.info(f"Admin '{current_user.username}' removed the banner for '{user.username}'")
    return jsonify({'banner_url': None})


# ---------------------------------------------------------------------------
# Shareable profile link (Open Graph shell, mirrors /w/<video_id>)
# ---------------------------------------------------------------------------

@api.route('/u/<username>')
def profile_metadata(username):
    domain = f"https://{current_app.config['DOMAIN']}" if current_app.config.get('DOMAIN') else ''
    user = _lookup_user(username)

    # With browsing locked, a profile's preview card would still give away the
    # name, bio and counts, so a visitor who is not signed in goes to the SPA,
    # which sends them to the login page.
    if not current_user.is_authenticated and browse_requires_login():
        return redirect(f"{domain}/profile/{perms.normalize_username(username) or ''}", code=302)

    if not _can_view_profile(user):
        # Send unknown or hidden profiles to the SPA, which renders its own
        # not-found state. No signal either way about whether the account exists.
        return redirect(f"{domain}/profile/{perms.normalize_username(username) or ''}", code=302)

    public_videos = (Video.query.join(VideoInfo)
                     .filter(Video.uploaded_by == user.id,
                             Video.available == True,
                             VideoInfo.private == False,
                             *in_library(VideoInfo))
                     .count())
    public_images = (Image.query.join(ImageInfo)
                     .filter(Image.uploaded_by == user.id,
                             Image.available == True,
                             ImageInfo.private == False,
                             *in_library(ImageInfo))
                     .count())

    return render_template(
        'profile_metadata.html',
        domain=public_base_url(),
        username=user.username,
        name=user.name,
        bio=user.bio,
        avatar_path=user.avatar_url(),
        public_videos=public_videos,
        public_images=public_images,
    )
