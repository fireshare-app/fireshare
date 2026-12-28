"""A collection's videos, served by the id of each one's link in the collection.

A collection page is never given a video's own id: that id opens the video at
/w/ for anyone, so a viewer let into a collection could pass a private video on
outside it. The page has only each link's id (CollectionVideo.uuid), and asks
for everything by that: the poster, the files, the live streams, a view, the
account's watch record, and the video's own password. Each route here finds the
collection, checks the visitor may open it, finds the link in it and checks the
visitor is shown it, and only then looks at the video.

How the files go out:
  - Behind the bundled nginx (ENVIRONMENT=production), the player asks nginx for
    /_content/collection/<uuid>/<link id>/<quality> (app/nginx/prod.conf). nginx
    asks nginx_auth below whether the visitor may have it and where the file is,
    keeps that answer for a few seconds as it does for a video's own files, and
    sends the file itself, with sendfile and byte ranges. The answer goes only to
    nginx, so the browser never sees the file's path, which names the video.
  - A file that is only in the S3 bucket is fetched by nginx from the bucket and
    passed on. A redirect to the bucket, as a video's own page gets, would hand
    the browser a URL naming the object's key, which holds the video's id.
  - Anywhere else (development, tests), Flask sends the file, streaming one from
    the bucket itself.
  - Live streams go through the same responses as a video's own (live.py); their
    playlists name everything relative to themselves, so they stay under this
    route.
"""
import socket
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from flask import current_app, jsonify, redirect, request, Response, send_file
from flask_login import current_user, login_required
from werkzeug.security import check_password_hash

from .. import logger, remote_storage
from ..ip_whitelist import get_client_ip, get_viewer_ip
from ..models import VideoView
from . import api
from .collection import (
    PASSWORD_MAX_LENGTH,
    _throttle_record_failure,
    _throttle_retry_after,
    access_state,
    find_collection,
    find_link,
    link_shown,
    link_unlocked,
    poster_file,
    remember_link_unlock,
)
from .decorators import json_body
from .helpers import add_poster_cache_headers, get_video_path
from .live import media_playlist_response, playlist_response, segment_response
from .watch import record_watch_for

# Where nginx serves a collection's files (app/nginx/prod.conf).
CONTENT_PREFIX = '/_content/collection/'

# The qualities the player can ask for. Anything else is the crop when there is
# one and the original when there is not, as a video's own /api/video does.
_QUALITIES = ('480p', '720p', '1080p', 'sdr', 'cropped')


def _quality(value):
    return value if value in _QUALITIES else 'cropped'

_BASE = '/api/collections/<uuid>/videos/<link_id>'


def _open(uuid, link_id, play=False):
    """(link, None) for a link the visitor may have, else (None, error response).

    play: the visitor wants the video itself, which takes a file that is there
    and, for a visitor without an account, the video's own password when it has
    one and the collection's doesn't open it (link_unlocked).
    """
    collection = find_collection(uuid)
    if collection is None:
        return None, Response(status=404)
    if access_state(collection) is not None:
        return None, Response(status=403)
    link = find_link(collection, link_id)
    if not link_shown(collection, link):
        return None, Response(status=404)
    if play:
        if not link.video.available:
            return None, Response(status=404)
        if not link_unlocked(link):
            return None, Response(status=403, response='Password required')
    return link, None


def _behind_nginx():
    # The container runs gunicorn on 127.0.0.1 behind its own nginx, so in
    # production every request has come through it.
    return current_app.config.get('ENVIRONMENT') == 'production'


def media_target(link, quality):
    """Where this quality of the link's video is: ('local', path), ('remote', its
    RemoteObject in the bucket) or (None, None).

    Falls back as the video's own files do: a missing transcode or SDR copy to the
    crop, and the crop to the original (helpers.get_video_path). Browsers can't
    play an .mkv, so its original plays as the MP4 made from it, which stays on
    local disk: the bucket's copy of an .mkv original is never used here, but its
    crop and transcodes, which are MP4s, are.
    """
    video = link.video
    is_mkv = (video.extension or '').lower() == '.mkv'
    row = remote_storage.video_object(video, quality)
    if row is not None and not (is_mkv and row.name == 'original'):
        return 'remote', row
    path = Path(get_video_path(video.video_id, '1' if is_mkv else None, quality))
    if path.is_file():
        return 'local', path
    return None, None


def _remote_upstream(url):
    """Headers telling nginx how to fetch `url`, a signed link to the bucket.

    By address: nginx can only look names up through a resolver of its own, which
    would not see what this server resolves (its hosts file, a Docker network's
    names). With the Host the link was signed for, and the name to check the
    bucket's TLS certificate against. None when the name doesn't resolve.
    """
    parts = urlsplit(url)
    port = parts.port or (443 if parts.scheme == 'https' else 80)
    try:
        found = socket.getaddrinfo(parts.hostname, port, type=socket.SOCK_STREAM)
    except OSError as e:
        logger.warning(f"Collection media: could not look up the bucket's host {parts.hostname}: {e}")
        return None
    family, _, _, _, sockaddr = min(found, key=lambda f: f[0] != socket.AF_INET)
    address = f'[{sockaddr[0]}]' if family == socket.AF_INET6 else sockaddr[0]
    return {
        'X-Collection-Remote': urlunsplit((parts.scheme, f'{address}:{port}', parts.path, parts.query, '')),
        'X-Collection-Remote-Host': parts.netloc,
        'X-Collection-Remote-Name': parts.hostname,
    }


def _send_local(path, link):
    # Named for the link: Flask names the file in Content-Disposition, and the file's
    # own name is the video's id. No ETag, which Werkzeug makes partly from a
    # checksum of the path. video/mp4 for every file, as the video's own /api/video.
    resp = send_file(path, mimetype='video/mp4', conditional=True, etag=False,
                     download_name=f'{link.uuid}{Path(path).suffix}')
    resp.headers['Cache-Control'] = 'no-cache'
    return resp


def _send_remote(row):
    """The bucket object `row`, streamed through here with byte ranges.

    Only without nginx (development): behind it, nginx fetches the object itself,
    so a long playback doesn't hold one of the server's request threads.
    """
    size = int(row.size or 0)
    start, end, status = 0, size - 1, 200
    # Several ranges at once are not worth the multipart answer: the whole file
    # is a correct answer to them (RFC 9110 14.2).
    if request.range is not None and len(request.range.ranges) == 1:
        span = request.range.range_for_length(size)
        if span is None:
            resp = Response(status=416)
            resp.headers['Content-Range'] = f'bytes */{size}'
            return resp
        start, end, status = span[0], span[1] - 1, 206
    if size <= 0:
        return Response(status=404)
    # A HEAD gets the headers without the bucket being asked for the bytes.
    body = b'' if request.method == 'HEAD' else remote_storage.open_range(row.key, start, end)
    resp = Response(body, status=status, mimetype='video/mp4', direct_passthrough=True)
    resp.headers['Content-Length'] = str(end - start + 1)
    resp.headers['Accept-Ranges'] = 'bytes'
    if status == 206:
        resp.headers['Content-Range'] = f'bytes {start}-{end}/{size}'
    resp.headers['Cache-Control'] = 'no-cache'
    # Stream it on as it comes rather than have nginx gather it into a temp file.
    resp.headers['X-Accel-Buffering'] = 'no'
    return resp


@api.route(f'{_BASE}/media')
def collection_video_media(uuid, link_id):
    """The video's file for ?quality=, falling back as its own page's does: a
    missing transcode or SDR copy to the crop, and the crop to the original."""
    link, error = _open(uuid, link_id, play=True)
    if error:
        return error
    quality = _quality(request.args.get('quality'))
    if _behind_nginx():
        # The player asks nginx directly; this is for anything that still asks here.
        return redirect(f'{CONTENT_PREFIX}{uuid}/{link.uuid}/{quality}', code=302)
    kind, target = media_target(link, quality)
    if kind == 'remote':
        return _send_remote(target)
    if kind == 'local':
        return _send_local(target, link)
    return Response(status=404)


@api.route('/api/collections/nginx-auth')
def collection_media_nginx_auth():
    """nginx's check before it serves /_content/collection/<uuid>/<link id>/<quality>
    (app/nginx/prod.conf), which sends the collection, link and quality it took
    from the path as headers, with the visitor's cookies.

    Answers as auth_request needs: 403 to refuse, 200 to let through, with where
    the file is in headers nginx keeps for itself: X-Collection-File, its path
    under the processed folder, or X-Collection-Remote and the rest of
    _remote_upstream for one in the bucket. A 200 naming no file ends in a 404 (no
    such collection or link, or no file), since auth_request turns any answer but
    200, 401 and 403 into a 500.

    Only behind nginx, which keeps this path from the outside: the headers name
    the video.
    """
    if not _behind_nginx():
        return Response(status=404)
    link, error = _open(request.headers.get('X-Fireshare-Collection'),
                        request.headers.get('X-Fireshare-Link'), play=True)
    if error is not None:
        return Response(status=403 if error.status_code == 403 else 200)
    kind, target = media_target(link, _quality(request.headers.get('X-Fireshare-Quality')))
    resp = Response(status=200)
    if kind == 'local':
        processed = Path(current_app.config['PATHS']['processed'])
        resp.headers['X-Collection-File'] = target.relative_to(processed).as_posix()
    elif kind == 'remote':
        upstream = _remote_upstream(remote_storage.presigned_input_url(target.key))
        if upstream:
            resp.headers.update(upstream)
    return resp


@api.route(f'{_BASE}/poster')
def collection_video_poster(uuid, link_id):
    # The poster shows behind a video's own password, as it does on its page.
    link, error = _open(uuid, link_id)
    if error:
        return error
    path, mimetype = poster_file(link.video_id)
    if not path:
        return Response(status=404)
    response = send_file(str(path), mimetype=mimetype, etag=False, download_name=f'{link.uuid}{path.suffix}')
    return add_poster_cache_headers(response, f'{link.uuid}-{path.name}')


@api.route(f'{_BASE}/live/<int:height>p.m3u8')
def collection_video_live_playlist(uuid, link_id, height):
    link, error = _open(uuid, link_id, play=True)
    if error:
        return error
    return playlist_response(link.video, height)


@api.route(f'{_BASE}/live/<int:height>p/<source_hash>/index.m3u8')
def collection_video_live_media_playlist(uuid, link_id, height, source_hash):
    link, error = _open(uuid, link_id, play=True)
    if error:
        return error
    return media_playlist_response(link.video, height, source_hash)


@api.route(f'{_BASE}/live/<int:height>p/<source_hash>/<int:n>.ts')
def collection_video_live_segment(uuid, link_id, height, source_hash, n):
    link, error = _open(uuid, link_id, play=True)
    if error:
        return error
    return segment_response(link.video, height, source_hash, n, etag=False)


@api.route(f'{_BASE}/view', methods=['POST'])
def collection_video_view(uuid, link_id):
    link, error = _open(uuid, link_id, play=True)
    if error:
        return error
    VideoView.add_view(link.video_id, get_viewer_ip())
    return Response(status=200)


@api.route(f'{_BASE}/watch', methods=['POST'])
@login_required
@json_body
def collection_video_watch(uuid, link_id):
    """The signed-in account's record of how far it has watched the video, as
    /api/video/<id>/watch keeps it: the same record its own page shows."""
    link, error = _open(uuid, link_id)
    if error:
        return error
    return record_watch_for(link.video_id, request.json_body)


@api.route(f'{_BASE}/unlock', methods=['POST'])
@json_body
def collection_video_unlock(uuid, link_id):
    """Enter the video's own password, which opens it on this collection's page.

    Throttled as the collection's own password is, per address and per link."""
    link, error = _open(uuid, link_id)
    if error:
        return error
    info = link.video.info
    if not info.password_hash:
        return jsonify({'error': 'This video is not password protected.'}), 400

    ip = get_client_ip()
    wait = _throttle_retry_after(ip, link.uuid)
    if wait:
        response = jsonify({'error': 'Too many attempts. Try again in a few minutes.'})
        response.headers['Retry-After'] = str(wait)
        return response, 429

    submitted = request.json_body.get('password')
    if (not isinstance(submitted, str) or len(submitted) > PASSWORD_MAX_LENGTH
            or not check_password_hash(info.password_hash, submitted)):
        _throttle_record_failure(ip, link.uuid)
        return jsonify({'error': 'Incorrect password.'}), 403

    remember_link_unlock(link)
    return jsonify({'unlocked': True})
