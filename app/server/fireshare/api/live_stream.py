"""Live streaming (spike): one streamer, OBS -> MediaMTX -> Low-Latency HLS.

MediaMTX (app/mediamtx/mediamtx.yml) takes RTMP on :1935 and serves LL-HLS on
loopback, which nginx exposes under /_stream/. It asks mediamtx_auth() before
every publish and read. Everything here answers 404 unless ENABLE_LIVE_STREAMING
is true, which is also what makes entrypoint.sh start MediaMTX.

The stream key lives in <DATA_DIRECTORY>/live_stream.json rather than the
database, so the spike adds no migration.
"""
import json
import os
import secrets
from functools import wraps
from pathlib import Path
from urllib.parse import parse_qs

import requests
from flask import current_app, jsonify, request, Response

from .. import logger
from . import api
from .decorators import strict_admin_required

# OBS sends its Server URL's path as the RTMP app and the Stream Key as the stream
# name, and MediaMTX joins them: Server rtmp://host:1935/live + Stream Key
# main?key=<key> is path live/main with query key=<key>. A key of just ?key=<key>
# would make the path "live/", so the stream has a name of its own.
RTMP_APP = 'live'
STREAM_NAME = 'main'
STREAM_PATH = f'{RTMP_APP}/{STREAM_NAME}'
MEDIAMTX_API = 'http://127.0.0.1:9997'
RTMP_PORT = 1935


def live_enabled():
    return os.getenv('ENABLE_LIVE_STREAMING', '').lower() in ('true', '1', 'yes')


def _requires_live(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not live_enabled():
            return Response(status=404)
        return f(*args, **kwargs)
    return decorated


def _key_file():
    return Path(current_app.config['DATA_DIRECTORY']) / 'live_stream.json'


def _write_key(path, key, exclusive):
    """Write the key file readable by its owner only. exclusive: fail if it exists,
    so two workers making the first key can't each hand out a different one."""
    flags = os.O_WRONLY | os.O_CREAT | (os.O_EXCL if exclusive else os.O_TRUNC)
    fd = os.open(path, flags, 0o600)
    with os.fdopen(fd, 'w') as f:
        json.dump({'stream_key': key}, f)


def stream_key():
    path = _key_file()
    try:
        return json.loads(path.read_text())['stream_key']
    except (FileNotFoundError, KeyError, ValueError):
        pass
    try:
        _write_key(path, secrets.token_urlsafe(24), exclusive=True)
    except FileExistsError:
        pass  # another worker made it first; theirs is the key
    return json.loads(path.read_text())['stream_key']


def regenerate_stream_key():
    key = secrets.token_urlsafe(24)
    tmp = _key_file().with_suffix('.tmp')
    _write_key(tmp, key, exclusive=False)
    os.replace(tmp, _key_file())
    return key


def _supplied_key(body):
    """The key arrives as the query of the stream name (main?key=<key>).
    MediaMTX's own ?user=&pass= form lands in password, so either works."""
    if body.get('password'):
        return body['password']
    query = parse_qs(body.get('query') or '')
    return (query.get('key') or [''])[0]


@api.route('/api/live-stream/mediamtx-auth', methods=['POST'])
@_requires_live
def mediamtx_auth():
    # MediaMTX calls gunicorn directly on loopback. nginx refuses this path, and a
    # request that came through it would carry X-Forwarded-For.
    if request.remote_addr != '127.0.0.1' or 'X-Forwarded-For' in request.headers:
        return Response(status=404)

    body = request.get_json(silent=True) or {}
    action = body.get('action')
    path = body.get('path')
    protocol = body.get('protocol')

    if action == 'publish':
        supplied = _supplied_key(body)
        if path == STREAM_PATH and supplied and secrets.compare_digest(supplied, stream_key()):
            logger.info(f"Live stream: publish accepted from {body.get('ip')} over {protocol}")
            return Response(status=204)
        logger.warning(f"Live stream: publish refused from {body.get('ip')} (path={path!r})")
        return Response(status=401)

    # Watching only over HLS, so the stream can't be pulled from the public RTMP
    # port around nginx (where a private stream's link check will sit).
    if action == 'read' and protocol == 'hls' and path == STREAM_PATH:
        return Response(status=204)

    return Response(status=401)


def _mediamtx_path():
    try:
        r = requests.get(f'{MEDIAMTX_API}/v3/paths/get/{STREAM_PATH}', timeout=1)
    except requests.RequestException:
        return None, False
    if r.status_code != 200:
        return None, True  # up, but nothing configured or publishing there
    return r.json(), True


def _viewer_count():
    """MediaMTX keeps an HLS session per player (by cookie over HTTPS, by a query
    parameter over HTTP), so its session list is the viewer count."""
    try:
        r = requests.get(f'{MEDIAMTX_API}/v3/hls/sessions/list', params={'itemsPerPage': 1000}, timeout=1)
        r.raise_for_status()
    except requests.RequestException:
        return None
    return sum(1 for s in r.json().get('items') or [] if s.get('path') == STREAM_PATH)


@api.route('/api/live-stream/status')
@_requires_live
def live_stream_status():
    info, server_up = _mediamtx_path()
    info = info or {}
    return jsonify({
        'viewers': _viewer_count() if info.get('online') else 0,
        'server_up': server_up,
        'live': bool(info.get('online')),
        'online_since': info.get('onlineTime'),
        'tracks': info.get('tracks2') or [],
        'inbound_bytes': info.get('inboundBytes'),
        'playlist': f'/_stream/{STREAM_PATH}/index.m3u8',
    })


def _key_payload(key):
    host = request.host.rsplit(':', 1)[0] if not request.host.startswith('[') else request.host.split(']')[0] + ']'
    return {
        'stream_key': key,
        'obs_server': f'rtmp://{host}:{RTMP_PORT}/{RTMP_APP}',
        'obs_stream_key': f'{STREAM_NAME}?key={key}',
    }


@api.route('/api/live-stream/key')
@_requires_live
@strict_admin_required
def get_live_stream_key():
    return jsonify(_key_payload(stream_key()))


@api.route('/api/live-stream/key', methods=['POST'])
@_requires_live
@strict_admin_required
def regenerate_live_stream_key():
    # A streamer already connected stays on until they reconnect; kicking them
    # through MediaMTX's API is left for after the spike.
    return jsonify(_key_payload(regenerate_stream_key()))
