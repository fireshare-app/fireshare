"""Live streaming: OBS -> MediaMTX -> Low-Latency HLS, with chat and VODs.

Every account that may stream (administrators, and the live_stream permission)
has a channel (models.LiveChannel): a room at /live/<username>, a stream key of
its own, and its own public/private setting and private link. Several may be live
at once, up to Settings' stream limit; /live lists them when more than one is.
The viewer limit counts everyone watching any of them. Moderators, timeouts and
bans apply in every room.

What runs where
---------------
- MediaMTX (app/mediamtx/mediamtx.yml) takes RTMP from OBS on :1935, serves LL-HLS
  on loopback (nginx exposes it under /_stream/) and records every stream under
  <processed>/streams/rec/<path>. It asks Flask (api/live_stream.py, mediamtx_auth)
  before every publish and every viewer's session. Each channel streams to its own
  path, live/u<user id>.
- The live service (live_service.py, its own process) watches MediaMTX, opens a
  LiveBroadcast when a stream goes live and closes it when it stops, makes the
  recording into a VOD, and runs the chat's WebSocket server. gunicorn's few
  threads could not hold a socket open for every viewer.
- Flask answers the room page, the VODs and the settings.

ENABLE_LIVE_VODS=false turns VODs off for the whole server, whatever Settings or
the room's "save" switch say: nothing is recorded (entrypoint.sh turns MediaMTX's
recording off), no broadcast is kept, and the VOD settings are hidden. VODs made
before it was set stay listed until they are deleted or pruned.

The recordings share a disk with the database, so they may not fill it. With S3_BUCKET
set, the live service saves what is recorded once it takes most of the disk (split): it
becomes a VOD that moves to the bucket at once, and the recording goes on in a new part.
When the server's storage limit has no room for it, or the disk fills up all the same, it
stops recording every stream while there is still room for their VODs to be made and
SPARE_BYTES to spare (disk_floor). The streams stay live, and each keeps what was
recorded.

VODs are not library videos. Their files live under <processed>/streams/vods/<id>/,
outside the video folders, so a library scan never sees them; they are listed and
played only from the live room. With S3_BUCKET set, a VOD's video moves to the
bucket like a library video's files do (remote_storage, media type "vod").

Each channel's stream key and private link are kept on its row, never in
config.json, which Settings sends to the browser. The live service's own key for
reading streams back (bucket delivery) is in <data>/live_stream.json, readable by
its owner only.
"""
import fcntl
import json
import os
import re
import secrets
import shutil
import subprocess
import time
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qs

import requests
from flask import current_app
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from . import db, fmp4_join, logger

# OBS sends its Server URL's path as the RTMP app and the Stream Key as the stream
# name, and MediaMTX joins them: Server rtmp://host:1935/live + Stream Key
# u7?key=<key> is path live/u7 with query key=<key>. Every channel uses the same
# Server; the name before the key says whose stream it is, and the key must be
# that account's (mediamtx_auth).
RTMP_APP = 'live'
PATH_RE = re.compile(r'^live/u([1-9][0-9]{0,9})$')
# Where a smaller size of a room's stream is published (live_ladder.py): apart from the
# rooms' own paths, so nothing that lists or records those finds them.
SIZES_APP = 'live-sizes'
SIZE_PATH_RE = re.compile(r'^live-sizes/u([1-9][0-9]{0,9})-([1-9][0-9]{2,3})$')
# Where the single stream of the first version streamed. Only its old VODs'
# recordings can still be there.
LEGACY_PATH = f'{RTMP_APP}/main'
MEDIAMTX_API = 'http://127.0.0.1:9997'
RTMP_PORT = 1935
CHAT_PORT = 5005

ROLES = ('host', 'admin', 'mod', 'user', 'guest')
MODERATOR_ROLES = ('host', 'admin', 'mod')
SLOW_MODE_CHOICES = (0, 3, 10, 30, 60)

DEFAULTS = {
    'save_vods': True,
    'keep_chat': True,
    'vod_retention_days': 0,
    'chat_enabled': True,
    'guests_can_chat': True,
    'emoji_only': False,
    'slow_mode': 0,
    'delivery': 'direct',
    'max_viewers': 0,
    'max_streams': 0,
    # Post to the Discord webhook (Settings > Integrations) when a room goes live.
    'announce_discord': False,
    # Smaller sizes for viewers on slow connections (live_ladder.py), and how many may
    # be made at once in every room together.
    'qualities': False,
    'quality_sizes': [720, 480],
    'quality_max': 2,
}
# The sizes there are to offer.
QUALITY_SIZES = (720, 480)

# How viewers get the video. direct: low-latency HLS from this server (MediaMTX),
# about 1-3 s behind, and every viewer streams from this server's upload. bucket:
# segments uploaded once to the S3 bucket and played from there (live_edge.py),
# about 8-12 s behind, so this server's upload no longer limits the audience.
DELIVERIES = ('direct', 'bucket')


def enabled():
    """On unless ENABLE_LIVE_STREAMING is false, 0, no or off, any case. entrypoint.sh
    reads it the same way to decide whether to start MediaMTX and the live service."""
    return os.getenv('ENABLE_LIVE_STREAMING', '').strip().lower() not in ('false', '0', 'no', 'off')


def off_message():
    """Why live streaming is off, in the operator's words (LIVE_STREAMING_OFF_MESSAGE), for
    administrators on the Live page. None while it is on, or with nothing to say."""
    return None if enabled() else ' '.join(os.getenv('LIVE_STREAMING_OFF_MESSAGE', '').split()) or None


def stream_name_for(uid):
    return f'u{int(uid)}'


def path_for(uid):
    """The MediaMTX path an account streams to."""
    return f'{RTMP_APP}/{stream_name_for(uid)}'


def uid_from_path(path):
    """The account a stream path belongs to, or None for any other path."""
    m = PATH_RE.match(str(path or ''))
    return int(m.group(1)) if m else None


def size_name(uid, height):
    return f'{stream_name_for(uid)}-{int(height)}'


def size_path(uid, height):
    """The MediaMTX path one size of an account's stream is published to."""
    return f'{SIZES_APP}/{size_name(uid, height)}'


def size_from_path(path):
    """(account, height) of a size's path, or None for any other path."""
    m = SIZE_PATH_RE.match(str(path or ''))
    return (int(m.group(1)), int(m.group(2))) if m else None


def watched_uid(path):
    """Whose stream someone reading `path` watches, in its own size or a smaller one."""
    size = size_from_path(path)
    return size[0] if size else uid_from_path(path)


def relay_input(uid, relay_key):
    """ffmpeg's options to read an account's stream from MediaMTX, which allows it on
    loopback with the relay key (api/live_stream.py mediamtx_auth)."""
    return ['-rtmp_app', RTMP_APP, '-rtmp_playpath', f'{stream_name_for(uid)}?key={relay_key}',
            '-rtmp_live', 'live', '-i', f'rtmp://127.0.0.1:{RTMP_PORT}']


def room_full(viewers, role, conf, watching=False):
    """Whether someone in `role` is kept out because `viewers` already watch, in
    every room together, and Settings' limit (max_viewers) is reached. The room's
    streamer, administrators and moderators always get in. Checked when a room
    hands out the playlist, the one way in for every kind of delivery. `watching`
    is for a viewer who is in already (their page shows the ticket it plays with):
    they are one of `viewers`, and are never cut off. A few may slip past the limit
    when they arrive at the same moment."""
    cap = conf.get('max_viewers') or 0
    return bool(cap) and not watching and role not in MODERATOR_ROLES and viewers >= cap


def vods_allowed():
    """Whether streams may be kept as VODs at all (ENABLE_LIVE_VODS, on unless set to
    false, 0, no or off). entrypoint.sh reads the variable the same way."""
    return os.getenv('ENABLE_LIVE_VODS', '').strip().lower() not in ('false', '0', 'no', 'off')


def ingest_url(host):
    """The Server OBS streams to: LIVE_INGEST_URL when set (a TLS proxy in front of
    RTMP, another port, another host), or rtmp://<the host the page was loaded
    from>:1935/live."""
    url = os.getenv('LIVE_INGEST_URL', '').strip()
    return url or f'rtmp://{host}:{RTMP_PORT}/{RTMP_APP}'


# ---------------------------------------------------------------------------
# Settings and secrets
# ---------------------------------------------------------------------------

def settings(config=None):
    """The live_streaming section of config.json, with defaults for anything
    missing and anything out of range put back in range."""
    if config is None:
        from .api.helpers import load_config
        try:
            config = load_config()
        except (OSError, ValueError):
            config = {}
    raw = config.get('live_streaming') if isinstance(config, dict) else None
    out = dict(DEFAULTS)
    if isinstance(raw, dict):
        out.update({k: raw[k] for k in DEFAULTS if k in raw})
    out['delivery'] = out['delivery'] if out.get('delivery') in DELIVERIES else 'direct'
    try:
        out['slow_mode'] = int(out.get('slow_mode') or 0)
    except (TypeError, ValueError):
        out['slow_mode'] = 0
    if out['slow_mode'] not in SLOW_MODE_CHOICES:
        out['slow_mode'] = 0
    try:
        out['vod_retention_days'] = max(0, int(out.get('vod_retention_days') or 0))
    except (TypeError, ValueError):
        out['vod_retention_days'] = 0
    for k in ('max_viewers', 'max_streams'):
        try:
            out[k] = max(0, int(out.get(k) or 0))
        except (TypeError, ValueError):
            out[k] = 0
    sizes = out.get('quality_sizes')
    out['quality_sizes'] = [h for h in QUALITY_SIZES if h in sizes] if isinstance(sizes, (list, tuple)) else \
        list(QUALITY_SIZES)
    try:
        out['quality_max'] = max(1, int(out.get('quality_max') or 1))
    except (TypeError, ValueError):
        out['quality_max'] = DEFAULTS['quality_max']
    for k in ('save_vods', 'keep_chat', 'chat_enabled', 'guests_can_chat', 'emoji_only', 'announce_discord',
              'qualities'):
        out[k] = bool(out.get(k))
    if not vods_allowed():
        out['save_vods'] = False
    return out


def delivery(conf=None, app=None):
    """The delivery in use: "bucket" only while S3 storage is set up, since that
    is where the segments go; otherwise "direct"."""
    from . import remote_storage
    conf = conf or settings()
    if conf.get('delivery') == 'bucket' and remote_storage.enabled(app):
        return 'bucket'
    return 'direct'


def _state_file(app=None):
    app = app or current_app
    return Path(app.config['DATA_DIRECTORY']) / 'live_stream.json'


def _read_state(path):
    try:
        with open(path) as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_state(path, data):
    tmp = path.with_name(path.name + f'.{os.getpid()}.tmp')
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w') as f:
        json.dump(data, f)
    os.replace(tmp, path)


def _update_state(fn, app=None):
    """Read, change and write live_stream.json under a lock, so two workers
    making the first key, or a regeneration racing a read, can't each hand out a
    different secret. Returns the state as written."""
    path = _state_file(app)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path.with_name(path.name + '.lock'), 'a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        data = _read_state(path)
        changed = fn(data)
        if changed:
            _write_state(path, data)
        return data


def state(app=None):
    """live_stream.json, with the relay key made the first time."""
    def ensure(data):
        if not data.get('relay_key'):
            data['relay_key'] = secrets.token_urlsafe(24)
            return True
        return False
    return _update_state(ensure, app)


def relay_key(app=None):
    """What the live service's ffmpeg reads streams with, for bucket delivery.
    MediaMTX lets it read over RTMP from loopback only (mediamtx_auth)."""
    return state(app)['relay_key']


# ---------------------------------------------------------------------------
# Channels: an account's room and stream key
# ---------------------------------------------------------------------------

def can_stream(user):
    """Whether an account may go live: administrators, and the live_stream permission."""
    if user is None or not getattr(user, 'is_authenticated', False) or getattr(user, 'disabled', False):
        return False
    return bool(user.admin) or user.can('live_stream')


def channel_of(user_id):
    from .models import LiveChannel
    return db.session.get(LiveChannel, user_id) if user_id else None


def legacy_room():
    """The one room of the single-streamer version, as it was left: whether it was
    private (Settings, or LIVE_STREAM_ACCESS), its next title and game, and who
    streamed (Settings, LIVE_STREAMER, or else the first administrator). Rooms made
    since start from it, so a server that kept its stream private stays private."""
    try:
        from .api.setup import _read_config
        section = (_read_config() or {}).get('live_streaming')
    except (OSError, ValueError, RuntimeError):
        section = None
    section = section if isinstance(section, dict) else {}
    access = os.getenv('LIVE_STREAM_ACCESS', '').strip().lower() or str(section.get('access') or '')
    return {
        'private': access == 'private',
        'title': str(section.get('title') or '').strip()[:256] or None,
        'game': str(section.get('game') or '').strip()[:256] or None,
        'streamer': os.getenv('LIVE_STREAMER', '').strip() or str(section.get('streamer') or '').strip(),
    }


def legacy_streamer_id(legacy=None):
    """The account that streamed in the single-streamer version, or None."""
    from .models import User
    name = (legacy or legacy_room())['streamer']
    if name:
        user = User.query.filter(db.func.lower(User.username) == name.lower()).first()
        if user is not None:
            return user.id
    first = User.query.filter_by(admin=True).order_by(User.id).first()
    return first.id if first is not None else None


def ensure_channel(user):
    """The account's channel, made now if it may stream and has none. None for an
    account that may not stream and never had one. A new room is private when the
    single room of the version before was (legacy_room); the account that streamed
    there also gets its next title and game."""
    from .models import LiveChannel
    ch = channel_of(user.id)
    if ch is not None or not can_stream(user):
        return ch
    legacy = legacy_room()
    carried = {}
    if (legacy['title'] or legacy['game']) and legacy_streamer_id(legacy) == user.id:
        carried = {'title': legacy['title'], 'game': legacy['game']}
    ch = LiveChannel(user_id=user.id, stream_key=secrets.token_urlsafe(24),
                     room_token=secrets.token_urlsafe(9), ticket_version=1,
                     access='private' if legacy['private'] else 'public',
                     created_at=datetime.utcnow(), **carried)
    db.session.add(ch)
    try:
        db.session.commit()
    except Exception:
        # Two requests made it at once; the other's row stands.
        db.session.rollback()
        ch = channel_of(user.id)
    return ch


def channel_by_username(name):
    """The channel of the account with this username (any case), with the account,
    or (None, None). An account that may stream has a room even before it has
    opened it, so it is made here."""
    from .models import User
    if not name:
        return None, None
    user = User.query.filter(db.func.lower(User.username) == str(name).lower()).first()
    if user is None or getattr(user, 'disabled', False):
        return None, None
    ch = ensure_channel(user)
    return (ch, user) if ch is not None else (None, None)


def channel_by_key(key):
    from .models import LiveChannel
    if not key:
        return None
    ch = LiveChannel.query.filter_by(stream_key=str(key)).first()
    # A lookup by value, then a constant-time compare, so the match itself can't
    # be timed character by character.
    if ch is not None and secrets.compare_digest(ch.stream_key, str(key)):
        return ch
    return None


def regenerate_stream_key(ch):
    ch.stream_key = secrets.token_urlsafe(24)
    db.session.commit()
    return ch.stream_key


def regenerate_room_token(ch):
    """A new private link. Viewer tickets minted for the old one stop opening new
    sessions (ticket_version), and the caller kicks the sessions already open."""
    ch.room_token = secrets.token_urlsafe(9)
    ch.ticket_version = (ch.ticket_version or 1) + 1
    db.session.commit()
    return ch.room_token


def save_next(ch):
    """The streamer's choice for their next stream, made while offline: True,
    False, or None to follow Settings. Always False when VODs are off."""
    if not vods_allowed() or ch is None:
        return False if not vods_allowed() else None
    return ch.save_next


def guests_can_chat(ch, conf=None):
    """Whether signed-out viewers may chat in a room's next stream: the room's own
    choice, or Settings'."""
    if ch is not None and ch.guests_can_chat is not None:
        return bool(ch.guests_can_chat)
    return bool((conf or settings())['guests_can_chat'])


def take_save_next(ch):
    """The choice for the next stream, cleared now it has been used."""
    if ch is None:
        return None
    value = ch.save_next
    if value is not None:
        ch.save_next = None
        db.session.commit()
    return value if vods_allowed() else False


# ---------------------------------------------------------------------------
# Who is who
# ---------------------------------------------------------------------------

def display_name(user):
    return (getattr(user, 'display_name', None) or user.username) if user else None


def role_for(user, ch=None):
    """host (the channel's own account), admin, mod or user for a signed-in
    account; guest for anyone else. Without a channel, never host."""
    if user is None or not getattr(user, 'is_authenticated', False):
        return 'guest'
    if ch is not None and ch.user_id == user.id:
        return 'host'
    if user.admin:
        return 'admin'
    if user.can('moderate_live_chat'):
        return 'mod'
    return 'user'


def can_manage_room(user, ch):
    """The channel's streamer and administrators: its title, game, privacy, link,
    and its VODs."""
    return role_for(user, ch) in ('host', 'admin')


def can_manage_vod(user, b):
    """A VOD's streamer and administrators edit and delete it."""
    if user is None or not getattr(user, 'is_authenticated', False):
        return False
    return bool(user.admin) or (b.user_id is not None and b.user_id == user.id)


def room_access(user, ch, token=None):
    """Whether this visitor may watch the channel's room and its VODs.

    A public room opens to anyone with its address, like a direct link to a video,
    even with "Require login to browse" on: that setting only keeps it off the
    lists a visitor who isn't signed in sees (the Live page, the room's past
    streams). A private room needs its link."""
    authed = user is not None and getattr(user, 'is_authenticated', False)
    if authed and can_manage_room(user, ch):
        return True
    if ch is None:
        return False
    if ch.access == 'private':
        return opens_private_room(ch, token)
    return True


def opens_private_room(ch, token):
    """Whether `token` is this private room's link. Compared as bytes, in constant
    time; compare_digest refuses text that isn't ASCII, which a visitor can send."""
    if ch is None or ch.access != 'private' or not token:
        return False
    return secrets.compare_digest(str(token).encode(), ch.room_token.encode())


def revoke_viewers(ch=None):
    """Stop the viewer tickets handed out so far, for one channel or all, and close
    their sessions open now. Room pages fetch a fresh ticket on their next poll, if
    they may still watch; the live service closes chat sockets when a channel's
    ticket_version moves."""
    from .models import LiveChannel
    rows = [ch] if ch is not None else LiveChannel.query.all()
    for c in rows:
        c.ticket_version = (c.ticket_version or 1) + 1
    db.session.commit()
    kick_hls_sessions(path_for(ch.user_id) if ch is not None else None)


def ticket_versions():
    """{user id: ticket_version} for every channel: what the live service checks
    bucket viewers' tickets against."""
    from .models import LiveChannel
    return {uid: v for uid, v in db.session.query(LiveChannel.user_id, LiveChannel.ticket_version).all()}


# ---------------------------------------------------------------------------
# Tickets: a viewer's for MediaMTX, a chatter's for the live service
# ---------------------------------------------------------------------------

def _serializer(salt, app=None):
    return URLSafeTimedSerializer((app or current_app).config['SECRET_KEY'], salt=salt)


def viewer_ticket(ch):
    """Put on the playlist URL. MediaMTX passes the query to mediamtx_auth when a
    viewer's session starts, which is how a private room and "require sign-in to
    browse" reach HLS, where there are no cookies to check. Good for this channel
    only, and only until its ticket_version moves."""
    return _serializer('live-viewer').dumps({'c': ch.user_id, 'v': ch.ticket_version, 'n': secrets.token_hex(6)})


VIEWER_TICKET_MAX_AGE = 12 * 3600


def read_viewer_ticket(ticket, uid, version, app=None, max_age=VIEWER_TICKET_MAX_AGE):
    """The ticket's contents, {c, v, n}, if it is good for channel `uid` at
    ticket_version `version`; else None. `n` tells one player from another, for
    counting viewers when the playlist is served by the live service (bucket
    delivery)."""
    try:
        data = _serializer('live-viewer', app).loads(ticket, max_age=max_age)
    except (BadSignature, SignatureExpired):
        return None
    if not isinstance(data, dict) or data.get('c') != uid or data.get('v') != version:
        return None
    return data


def check_viewer_ticket(ticket, ch, max_age=VIEWER_TICKET_MAX_AGE):
    return read_viewer_ticket(ticket, ch.user_id, ch.ticket_version, max_age=max_age) is not None


CHAT_TICKET_MAX_AGE = 120


def chat_ticket(identity):
    """Signed identity the browser hands the chat server when it connects:
    {ch, v, uid, name, role, ip}, where ch is the room's channel and v its
    ticket_version when the ticket was made. Short-lived, since it is used once, at
    connect; and no good once who may watch the room changes (chat_ticket_current),
    so a viewer the change shut out can't reconnect with one they got just before."""
    return _serializer('live-chat').dumps(identity)


def read_chat_ticket(ticket, app):
    try:
        data = _serializer('live-chat', app).loads(ticket, max_age=CHAT_TICKET_MAX_AGE)
    except (BadSignature, SignatureExpired):
        return None
    if (not isinstance(data, dict) or data.get('role') not in ROLES or not data.get('name')
            or not isinstance(data.get('ch'), int) or not isinstance(data.get('v'), int)):
        return None
    return data


def chat_ticket_current(identity):
    """Whether a chat ticket was made under the room's access as it is now. Read from
    the database when the socket connects, since a ticket is good for two minutes
    and a room made private, or given a new link, shuts its viewers out at once."""
    ch = channel_of(identity['ch'])
    return ch is not None and identity.get('v') == ch.ticket_version


GUEST_NAME_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9 _.-]{0,22}[A-Za-z0-9_]$|^[A-Za-z0-9]$')


def clean_guest_name(value):
    """A guest's nickname: 1-24 letters, digits, spaces, dots, dashes and
    underscores, starting with a letter or digit. None when it isn't one."""
    name = re.sub(r'\s+', ' ', str(value or '')).strip()
    if not GUEST_NAME_RE.match(name):
        return None
    return name


# ---------------------------------------------------------------------------
# MediaMTX
# ---------------------------------------------------------------------------

def mediamtx_get(path, timeout=2):
    r = requests.get(f'{MEDIAMTX_API}{path}', timeout=timeout)
    r.raise_for_status()
    return r.json()


def _path_json(p):
    # MediaMTX 1.15 renamed ready/readyTime to online/onlineTime.
    return {
        'ready': bool(p.get('online', p.get('ready'))),
        'ready_time': p.get('onlineTime') or p.get('readyTime'),
        'tracks': [t.get('codec') for t in p.get('tracks2') or []] or p.get('tracks') or [],
        'inbound_bytes': p.get('inboundBytes') or p.get('bytesReceived') or 0,
        'height': next((t['codecProps']['height'] for t in p.get('tracks2') or []
                        if isinstance(t.get('codecProps'), dict) and t['codecProps'].get('height')), None),
    }


def paths_state():
    """{path: {ready, ready_time, tracks, inbound_bytes}} for every channel's path
    MediaMTX has now (a path exists while someone publishes or reads it), or None
    when MediaMTX can't be reached."""
    try:
        items = mediamtx_get('/v3/paths/list?itemsPerPage=1000').get('items') or []
    except (requests.RequestException, ValueError):
        return None
    return {p['name']: _path_json(p) for p in items
            if isinstance(p, dict) and uid_from_path(p.get('name')) is not None}


def size_paths_ready():
    """The paths of smaller sizes MediaMTX has a stream on now."""
    try:
        items = mediamtx_get('/v3/paths/list?itemsPerPage=1000').get('items') or []
    except (requests.RequestException, ValueError):
        return set()
    return {p['name'] for p in items if isinstance(p, dict) and size_from_path(p.get('name'))
            and _path_json(p)['ready']}


def path_state(path):
    """paths_state's record for one path, with ready False when it has none, or
    None when MediaMTX can't be reached."""
    # From the list of paths, not /v3/paths/get/<path>: MediaMTX answers that with
    # a 404 for a path with no stream on it, and logs each one as an error, which
    # every room page polling while offline would fill its log with.
    states = paths_state()
    if states is None:
        return None
    return states.get(path) or {'ready': False, 'ready_time': None, 'tracks': [], 'inbound_bytes': 0,
                                'height': None}


def live_paths(states=None):
    """The paths streaming now, from paths_state()."""
    states = paths_state() if states is None else states
    return {path for path, p in (states or {}).items() if p['ready']}


def stream_limit_reached(path, conf=None):
    """Whether a new stream on `path` would be one more than Settings' stream
    limit (max_streams) allows. Counts the other rooms' open broadcasts: a room
    keeps its place through the end grace, and the path's own stream doesn't
    count, so OBS reconnecting is never refused. Not MediaMTX's API: this runs
    inside MediaMTX's publish check, and asking MediaMTX then waits on itself.
    Two streams starting within the same couple of seconds may both get in."""
    from .models import LiveBroadcast
    cap = (conf or settings()).get('max_streams') or 0
    if not cap:
        return False
    uid = uid_from_path(path)
    q = (db.session.query(LiveBroadcast.user_id).filter(LiveBroadcast.status == 'live',
                                                         LiveBroadcast.user_id.isnot(None)))
    if uid is not None:
        q = q.filter(LiveBroadcast.user_id != uid)
    return q.distinct().count() >= cap


def hls_sessions(path=None):
    """The HLS sessions watching one channel's path, or every channel's when path is
    None, in any size; [] when MediaMTX can't say."""
    try:
        items = mediamtx_get('/v3/hlssessions/list?itemsPerPage=1000').get('items') or []
    except (requests.RequestException, ValueError):
        try:
            items = mediamtx_get('/v3/hls/sessions/list?itemsPerPage=1000').get('items') or []
        except (requests.RequestException, ValueError):
            return []
    if path is not None:
        uid = uid_from_path(path)
        return [s for s in items if s.get('path') == path or (uid and watched_uid(s.get('path')) == uid)]
    return [s for s in items if watched_uid(s.get('path')) is not None]


def session_viewer(session):
    """One key for each viewer among the sessions. A player keeps its ticket when it
    changes size, and for a moment has a session on both."""
    ticket = (parse_qs(session.get('query') or '').get('ticket') or [''])[0]
    return ticket or session.get('id')


def viewers_by_room(sessions):
    """{account: the viewers watching its room}, from hls_sessions()."""
    rooms = {}
    for s in sessions:
        viewer = session_viewer(s)
        # One MediaMTX gives neither a ticket nor an id for still watches.
        rooms.setdefault(watched_uid(s.get('path')), set()).add(viewer or id(s))
    return rooms


def count_viewers(sessions):
    return sum(len(v) for v in viewers_by_room(sessions).values())


def kick_hls_sessions(path=None):
    """Close viewers' sessions (one path's, or all), so a new private link takes
    effect now rather than when each viewer next reloads."""
    for s in hls_sessions(path):
        sid = s.get('id')
        if not sid:
            continue
        for api_path in (f'/v3/hlssessions/kick/{sid}', f'/v3/hls/sessions/kick/{sid}'):
            try:
                r = requests.post(f'{MEDIAMTX_API}{api_path}', timeout=2)
                if r.ok:
                    break
            except requests.RequestException:
                pass


def kick_publisher(path):
    """Disconnect OBS from a path, so a regenerated stream key stops the stream it
    guarded."""
    try:
        conns = mediamtx_get('/v3/rtmpconns/list?itemsPerPage=1000').get('items') or []
    except (requests.RequestException, ValueError):
        return
    for c in conns:
        if c.get('path') == path and c.get('state') == 'publish' and c.get('id'):
            try:
                requests.post(f"{MEDIAMTX_API}/v3/rtmpconns/kick/{c['id']}", timeout=2)
            except requests.RequestException:
                pass


def unrecorded_paths():
    """The paths MediaMTX was told not to record (set_recording), or None when it can't be
    reached."""
    try:
        items = mediamtx_get('/v3/config/paths/list?itemsPerPage=1000').get('items') or []
    except (requests.RequestException, ValueError):
        return None
    return {p['name'] for p in items if isinstance(p, dict) and uid_from_path(p.get('name')) is not None
            and p.get('record') is False}


def set_recording(path, on):
    """Stop recording a path, or go back to recording it as mediamtx.yml says. MediaMTX
    applies it to a stream that is on without interrupting it: a path of its own settings
    takes the place of the pattern in mediamtx.yml, and all it changes is `record`. It lasts
    until it is undone, or MediaMTX restarts. Whether MediaMTX took it."""
    try:
        if on:
            r = requests.delete(f'{MEDIAMTX_API}/v3/config/paths/delete/{path}', timeout=2)
            return r.ok or r.status_code == 404
        return requests.post(f'{MEDIAMTX_API}/v3/config/paths/replace/{path}', json={'record': False},
                             timeout=2).ok
    except requests.RequestException:
        return False


# ---------------------------------------------------------------------------
# Files
# ---------------------------------------------------------------------------

def live_root(app=None):
    """Live streaming's own folder. Not <processed>/live, which is live
    transcoding's cache: its sweep walks that folder as its own."""
    return Path((app or current_app).config['PROCESSED_DIRECTORY']) / 'streams'


NOW_FILE = 'now.json'


def write_now(data, app=None):
    """What the live service knows that Flask can't ask MediaMTX for: how many
    watch from the bucket, {delivery, viewers (all rooms), rooms {uid: viewers}}.
    Written every tick."""
    root = live_root(app)
    root.mkdir(parents=True, exist_ok=True)
    tmp = root / (NOW_FILE + '.tmp')
    tmp.write_text(json.dumps({**data, 'at': time.time()}))
    os.replace(tmp, root / NOW_FILE)


def read_now(max_age=10, app=None):
    """write_now's last record, or {} once it is older than `max_age` seconds
    (the live service has stopped)."""
    try:
        data = json.loads((live_root(app) / NOW_FILE).read_text())
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict) or time.time() - float(data.get('at') or 0) > max_age:
        return {}
    return data


def total_viewers(mode):
    """Everyone watching any room now: the live service's count from the bucket,
    or MediaMTX's sessions for direct delivery."""
    if mode == 'bucket':
        return read_now().get('viewers') or 0
    return count_viewers(hls_sessions())


def room_viewers(path, mode):
    """Everyone watching one room now."""
    if mode == 'bucket':
        uid = uid_from_path(path)
        return (read_now().get('rooms') or {}).get(str(uid)) or 0
    return count_viewers(hls_sessions(path))


def rec_dir(path, app=None):
    """Where MediaMTX records a path (recordPath in mediamtx.yml)."""
    return live_root(app) / 'rec' / path


def broadcast_path(b):
    """The path a broadcast streamed to: the one kept on its row, which outlasts its
    account. A row from before it was kept has its account's path, or the first
    version's single path when it has no account."""
    return b.path or (path_for(b.user_id) if b.user_id else LEGACY_PATH)


def vod_dir(broadcast_id, app=None):
    return live_root(app) / 'vods' / broadcast_id


# Kept free beside what making the VODs takes, for the database, uploads and thumbnails.
SPARE_BYTES = 1024 ** 3
# A stream whose recording was stopped this soon started on a full disk: there is no VOD
# in it.
LEAST_KEPT_SECONDS = 10


def recorded_files(app=None):
    """{path of a recorded file: its size}, for everything recorded that isn't a VOD yet."""
    out = {}
    for p in (live_root(app) / 'rec').rglob('*.mp4'):
        try:
            out[p] = p.stat().st_size
        except OSError:
            pass
    return out


def disk_floor(app=None):
    """How much of the disk has to stay free while streams are recorded: SPARE_BYTES, and
    the largest recorded file there is. Making a VOD on a nearly full disk takes room for
    one file of its recording at a time (fmp4_join), and the VODs are made one after
    another, so that is enough for all of the streams there are."""
    return SPARE_BYTES + max(recorded_files(app).values(), default=0)


def disk_free(app=None):
    """Free bytes where streams are recorded."""
    root = live_root(app)
    return shutil.disk_usage(root if root.is_dir() else root.parent).free


def recorded_seconds(b):
    """How much of a broadcast was recorded before recording was stopped, or None when
    nothing stopped it. 0 when it is too little to keep."""
    if b.recording_stopped_at is None:
        return None
    seconds = (b.recording_stopped_at - b.started_at).total_seconds() - (b.gap_ms or 0) / 1000
    return seconds if seconds >= LEAST_KEPT_SECONDS else 0


# ---------------------------------------------------------------------------
# Long streams, saved in parts
# ---------------------------------------------------------------------------

def parts_of(b):
    """Every part there is of a broadcast's stream, in order: just itself, unless it was
    split."""
    from .models import LiveBroadcast
    if not b.stream_id:
        return [b]
    return LiveBroadcast.query.filter_by(stream_id=b.stream_id).order_by(LiveBroadcast.part).all()


def stream_key(b):
    """One id for a stream, whichever part is on."""
    return b.stream_id or b.id


def stream_started_at(b):
    return min(p.started_at for p in parts_of(b))


def stream_recorded_seconds(b):
    """recorded_seconds of the whole stream, the parts saved before this one included."""
    last = recorded_seconds(b)
    if last is None:
        return None
    return last + sum((p.ended_at - p.started_at).total_seconds() - (p.gap_ms or 0) / 1000
                      for p in parts_of(b) if p.id != b.id and p.ended_at)


def was_split_off(b):
    """Whether the stream went on in another part after this one."""
    return bool(b.stream_id) and parts_of(b)[-1].id != b.id


def split(b):
    """End a broadcast that is live where the file being recorded now starts, and go on in a
    new one from there. Returns it, with everything that happened since moved to it, or
    None when there is nothing to split off yet. Nothing is lost between the two: MediaMTX
    starts each file on the frame after the last one's."""
    from .live_clips import CAPTURE_SECONDS
    from .models import LiveBroadcast, LiveChatMessage, LiveMarker, LivePoll, Video
    files = recording_segments(broadcast_path(b), b.started_at, None, exact=(b.part or 1) > 1)
    if len(files) < 2:
        return None
    at = segment_start(files[-1])
    if at <= b.started_at or (datetime.utcnow() - at).total_seconds() < CAPTURE_SECONDS + 10:
        # The new part has to hold as much as a clip of the last moments takes.
        return None
    b.stream_id, b.part = stream_key(b), b.part or 1
    new = LiveBroadcast(
        id=new_broadcast_id(), status='live', user_id=b.user_id, path=b.path, title=b.title, game=b.game,
        game_id=b.game_id, started_at=at, save=b.save, emoji_only=b.emoji_only, slow_mode=b.slow_mode,
        guests_can_chat=b.guests_can_chat, pinned_message_id=b.pinned_message_id, pinned_by=b.pinned_by,
        stream_id=b.stream_id, part=b.part + 1)
    db.session.add(new)
    # On the clock of the part that ends, which has no gap after the file started: a
    # stream that drops out and comes back is recorded to another.
    passed = int((at - b.started_at).total_seconds() * 1000) - (b.gap_ms or 0)
    for model in (LiveChatMessage, LiveMarker):
        model.query.filter(model.broadcast_id == b.id, model.offset_ms >= passed).update(
            {'broadcast_id': new.id, 'offset_ms': model.offset_ms - passed}, synchronize_session=False)
    for poll in LivePoll.query.filter(LivePoll.broadcast_id == b.id, db.or_(
            LivePoll.offset_ms >= passed, LivePoll.closed_at.is_(None))).all():
        poll.broadcast_id, poll.offset_ms = new.id, max(0, poll.offset_ms - passed)
    # Clips taken since say where in the saved stream they are from.
    Video.query.filter(Video.source_kind == 'live', Video.source_id == b.id,
                       Video.source_start >= passed / 1000).update(
        {'source_id': new.id, 'source_start': Video.source_start - passed / 1000}, synchronize_session=False)
    # Just before the file the new part begins with, which finalize then leaves to it.
    b.ended_at = at - timedelta(microseconds=1)
    b.status = 'processing'
    db.session.commit()
    return new


VOD_FILE = 'vod.mp4'
VOD_TMP_FILE = 'vod.tmp.mp4'
# There while a VOD is made one recorded file at a time (fmp4_join): which are to go where.
JOIN_FILE = 'join.json'
POSTER_FILE = 'poster.jpg'
# Where a broadcast whose VOD could not be made keeps its recording, and for how
# long, whatever the retention setting.
FAILED_RECORDING_DIR = 'recording'
FAILED_KEEP_DAYS = 7


def new_broadcast_id():
    return uuid.uuid4().hex


def parse_mediamtx_time(value):
    """MediaMTX's RFC 3339 time as a naive UTC datetime, or None."""
    if not value:
        return None
    try:
        text = re.sub(r'(\.\d{6})\d+', r'\1', str(value)).replace('Z', '+00:00')
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is not None:
        dt = (dt - dt.utcoffset()).replace(tzinfo=None)
    return dt


def _probe(path):
    """(duration seconds, width, height) of a video file, or (None, None, None)."""
    try:
        out = subprocess.run(
            ['ffprobe', '-v', 'error', '-print_format', 'json', '-show_format', '-show_streams', str(path)],
            capture_output=True, text=True, timeout=120)
        data = json.loads(out.stdout or '{}')
    except (OSError, subprocess.SubprocessError, ValueError):
        return None, None, None
    duration = None
    try:
        duration = float((data.get('format') or {}).get('duration'))
    except (TypeError, ValueError):
        pass
    for s in data.get('streams') or []:
        if s.get('codec_type') == 'video':
            return duration, s.get('width'), s.get('height')
    return duration, None, None


# recordPath names each file by when it started: %Y-%m-%d_%H-%M-%S-%f%z.
SEGMENT_NAME_RE = re.compile(
    r'(\d{4})-(\d{2})-(\d{2})_(\d{2})-(\d{2})-(\d{2})-(\d{1,6})(Z|[+-]\d{2}:?\d{2})?\.mp4$')


def segment_start(path):
    """When a recorded file started, as naive UTC, from its name. A name without
    an offset (recorded before %z was added) is read as this machine's local time."""
    m = SEGMENT_NAME_RE.search(path.name)
    if not m:
        return None
    y, mo, d, h, mi, sec, frac, tz = m.groups()
    try:
        dt = datetime(int(y), int(mo), int(d), int(h), int(mi), int(sec), int(frac.ljust(6, '0')))
    except ValueError:
        return None
    if tz in (None, ''):
        return datetime.utcfromtimestamp(time.mktime(dt.timetuple()) + dt.microsecond / 1e6)
    if tz == 'Z':
        return dt
    sign = 1 if tz[0] == '+' else -1
    digits = tz[1:].replace(':', '')
    return dt - sign * timedelta(hours=int(digits[:2]), minutes=int(digits[2:]))


def recording_segments(path, started_at, ended_at, app=None, exact=False):
    """The recorded files that belong to a broadcast, oldest first: those that
    started between its start (less a little, for clocks) and its end, when the
    stream went away. A file the next broadcast is writing started after that, so
    it is never taken, however soon the streamer came back. `exact` is for a part of a
    stream that was split, which starts with the file it is said to and not before."""
    folder = rec_dir(path, app)
    try:
        files = [p for p in folder.iterdir() if p.is_file() and p.suffix == '.mp4']
    except OSError:
        return []
    start = started_at - timedelta(seconds=0 if exact else 5) if started_at else datetime.min
    end = ended_at or datetime.utcnow()
    picked = []
    for p in files:
        began = segment_start(p)
        if began is not None and start <= began <= end:
            picked.append((began, p.name, p))
    return [p for _, _, p in sorted(picked)]


def _delete_chat(broadcast_ids):
    """Delete what was said in these broadcasts (a list of ids or a query for them), polls
    and votes included. The caller commits."""
    from .models import LiveChatMessage
    from . import live_polls
    LiveChatMessage.query.filter(LiveChatMessage.broadcast_id.in_(broadcast_ids)).delete(synchronize_session=False)
    live_polls.delete_of(broadcast_ids)


def _drop_unkept_chat(b):
    """Delete the chat of a broadcast that has ended when nothing will replay it. The parts
    of a long stream wait for its last, since the room shows their chat until then."""
    parts = parts_of(b)
    if any(p.status == 'live' for p in parts):
        return
    keep = settings().get('keep_chat', True)
    _delete_chat([p.id for p in parts if p.status == 'discarded' or (p.status == 'ready' and not keep)])


def _delete_markers(broadcast_ids):
    from .models import LiveMarker
    LiveMarker.query.filter(LiveMarker.broadcast_id.in_(broadcast_ids)).delete(synchronize_session=False)


def _copy_join(segments, out_dir, tmp):
    """Join the recorded files with ffmpeg, which leaves them as they are. Returns what
    went wrong, or None."""
    concat = out_dir / 'segments.txt'
    concat.write_text(''.join("file '{}'\n".format(str(p).replace("'", "'\\''")) for p in segments))
    cmd = ['ffmpeg', '-hide_banner', '-loglevel', 'error', '-y', '-f', 'concat', '-safe', '0',
           '-i', str(concat), '-c', 'copy', '-movflags', '+faststart', str(tmp)]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=6 * 3600)
        if result.returncode == 0 and tmp.exists() and tmp.stat().st_size > 0:
            return None
        return (result.stderr or '').strip()[-500:] or 'ffmpeg failed'
    except (OSError, subprocess.SubprocessError) as e:
        return str(e)
    finally:
        concat.unlink(missing_ok=True)


def _join(segments, out_dir, tmp):
    """Make the recorded files into one, `tmp`. Returns what went wrong, or None.

    With room to spare, ffmpeg writes a second copy of them. Without, they are moved into
    the new file one at a time (fmp4_join), which a restart in the middle carries on with."""
    joining = out_dir / JOIN_FILE
    try:
        if not joining.exists():
            left = disk_free() - sum(p.stat().st_size for p in segments)
            if left >= disk_floor():
                return _copy_join(segments, out_dir, tmp)
            try:
                fmp4_join.begin(segments, tmp, joining)
            except fmp4_join.Mp4Error as e:
                # Only ffmpeg can try these, with a whole copy.
                if left >= fmp4_join.SPARE_BYTES:
                    return _copy_join(segments, out_dir, tmp)
                return f'the disk has no room for a copy of the recording, which it needs: {e}'
        fmp4_join.carry_on(tmp, joining)
    except fmp4_join.NoRoom as e:
        return f'the disk is too full: {e}'
    except (OSError, ValueError, fmp4_join.Mp4Error) as e:
        return str(e)
    return None


def finalize(broadcast_id, path=None):
    """Make a broadcast's recording into its VOD, or drop it when it isn't to be
    kept. Runs in an app context, after the broadcast has ended. `path` is where it
    streamed, when the caller knows: a broadcast whose account was deleted while it
    was live no longer says (account_rows)."""
    from .models import LiveBroadcast
    from . import remote_storage
    b = db.session.get(LiveBroadcast, broadcast_id)
    if b is None or b.status not in ('processing', 'live'):
        return
    segments = recording_segments(path or broadcast_path(b), b.started_at, b.ended_at,
                                  exact=(b.part or 1) > 1)
    if not segments and b.user_id is not None:
        # A stream the single-streamer version was still recording when the server
        # was upgraded: the upgrade gave it its streamer, but its files are where
        # that version kept them.
        segments = recording_segments(LEGACY_PATH, b.started_at, b.ended_at)
    allowed = vods_allowed()
    out_dir = vod_dir(b.id)
    out = out_dir / VOD_FILE
    tmp = out_dir / VOD_TMP_FILE
    joining = out_dir / JOIN_FILE
    # A restart cut this off while the recording was being moved into the VOD, so some of
    # it is only there.
    resumed = joining.exists()
    if not resumed and (not b.save or not allowed or not segments or recorded_seconds(b) == 0):
        for p in segments:
            p.unlink(missing_ok=True)
        b.status = 'discarded'
        # Nothing will replay it, so its chat (names, and guests' IP addresses) goes too.
        _drop_unkept_chat(b)
        _delete_markers([b.id])
        db.session.commit()
        logger.info(f"Live: broadcast {b.id} ended and was not kept"
                    + (" (VODs are off: ENABLE_LIVE_VODS)" if not allowed
                       else " (saving was off)" if not b.save
                       else " (there was no storage left when it started)" if b.recording_stopped_at else ""))
        return
    out_dir.mkdir(parents=True, exist_ok=True)
    # Already in place when it was cut off after the last file was in.
    err = None if resumed and out.exists() else _join(segments, out_dir, tmp)
    if err is not None:
        # The recording moves in with the broadcast, so deleting or pruning it
        # (FAILED_KEEP_DAYS) clears it, rather than leaving it in rec/ for good.
        kept = out_dir / FAILED_RECORDING_DIR
        kept.mkdir(exist_ok=True)
        if joining.exists() and fmp4_join.moved(joining):
            # The start of the recording is in the new file only. It plays as far as it goes.
            os.replace(tmp, kept / VOD_FILE)
        tmp.unlink(missing_ok=True)
        joining.unlink(missing_ok=True)
        for p in segments:
            try:
                shutil.move(str(p), str(kept / p.name))
            except OSError:
                pass
        b.status = 'failed'
        _drop_unkept_chat(b)
        db.session.commit()
        logger.error(f"Live: could not make the VOD of broadcast {b.id}: {err}. Its recording is in "
                     f"{kept} for {FAILED_KEEP_DAYS} days.")
        return
    if tmp.exists():
        os.replace(tmp, out)
    duration, width, height = _probe(out)
    poster_at = min(10.0, (duration or 0) / 2)
    try:
        subprocess.run(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-y', '-ss', f'{poster_at:.2f}',
                        '-i', str(out), '-frames:v', '1', '-vf', 'scale=1280:-2', '-q:v', '3',
                        str(out_dir / POSTER_FILE)], capture_output=True, timeout=120)
    except (OSError, subprocess.SubprocessError):
        pass
    for p in segments:
        p.unlink(missing_ok=True)
    b.duration = duration or ((b.ended_at - b.started_at).total_seconds() if b.ended_at else None)
    b.width, b.height = width, height
    b.file_size = out.stat().st_size
    b.status = 'ready'
    db.session.commit()
    joining.unlink(missing_ok=True)
    _drop_unkept_chat(b)
    db.session.commit()
    if was_split_off(b):
        # The stream is still being recorded, and needs the room this takes.
        remote_storage.queue('vod', b.id, now=True)
    else:
        remote_storage.queue('vod', b.id)
    logger.info(f"Live: VOD of broadcast {b.id} is ready ({b.file_size:,} bytes, {int(b.duration or 0)} s)")


def delete_broadcast(b):
    """Delete a VOD: its files here and in the bucket, its chat and markers, its row."""
    from . import remote_storage
    shutil.rmtree(vod_dir(b.id), ignore_errors=True)
    _delete_chat([b.id])
    _delete_markers([b.id])
    db.session.delete(b)
    db.session.commit()
    remote_storage.queue_tidy()


def prune_vods(days):
    """Delete VODs that ended more than `days` days ago (0 keeps them all), and
    failed ones, with the recording they kept, after FAILED_KEEP_DAYS. Also clears
    what nothing needs any more: the chat of streams that weren't kept (left by
    versions that didn't delete it when the stream ended), and timeouts that are over."""
    from .models import LiveBroadcast, LiveChatRestriction
    now = datetime.utcnow()
    discarded = db.session.query(LiveBroadcast.id).filter(LiveBroadcast.status == 'discarded')
    _delete_chat(discarded)
    _delete_markers(discarded)
    LiveChatRestriction.query.filter(LiveChatRestriction.kind == 'timeout',
                                     LiveChatRestriction.until.isnot(None),
                                     LiveChatRestriction.until <= now).delete(synchronize_session=False)
    db.session.commit()
    old = LiveBroadcast.query.filter(LiveBroadcast.status == 'failed',
                                     LiveBroadcast.ended_at < now - timedelta(days=FAILED_KEEP_DAYS)).all()
    if days:
        old += LiveBroadcast.query.filter(LiveBroadcast.status.in_(('ready', 'discarded', 'failed')),
                                          LiveBroadcast.ended_at < now - timedelta(days=days)).all()
    old = list({b.id: b for b in old}.values())
    for b in old:
        delete_broadcast(b)
    if old:
        logger.info(f"Live: deleted {len(old)} VOD(s) older than {days} days")
    return len(old)


def usage_summary(now=None):
    """Live streaming's part of /api/usage: the streams on the air now, and what
    was streamed and watched over the last 7 and 30 days. A broadcast counts in a
    window for the part of it inside the window; a stream still live counts up to
    now. Watching time (viewer_seconds) is split the same way."""
    from .models import LiveBroadcast
    now = now or datetime.utcnow()
    conf = settings()
    mode = delivery(conf)
    open_rows = LiveBroadcast.query.filter_by(status='live').all()
    out_now = []
    if open_rows:
        rooms = (read_now().get('rooms') or {}) if mode == 'bucket' else None
        watching = viewers_by_room(hls_sessions() if mode == 'direct' else [])
        for b in open_rows:
            path = broadcast_path(b)
            viewers = (rooms.get(str(b.user_id)) or 0) if rooms is not None else \
                len(watching.get(uid_from_path(path)) or ())
            out_now.append({
                'streamer': b.user.username if b.user else None,
                'started_at': stream_started_at(b).isoformat() + 'Z',
                'viewers': viewers,
                'peak_viewers': max(b.peak_viewers or 0, viewers),
            })

    def window(days):
        start = now - timedelta(days=days)
        rows = LiveBroadcast.query.filter(
            LiveBroadcast.started_at <= now,
            db.or_(LiveBroadcast.ended_at.is_(None), LiveBroadcast.ended_at >= start)).all()
        stream_s, viewer_s, lengths = 0.0, 0.0, {}
        for b in rows:
            end = b.ended_at or now
            whole = max(0.0, (end - b.started_at).total_seconds())
            inside = max(0.0, (min(end, now) - max(b.started_at, start)).total_seconds())
            if whole == 0 and b.started_at < start:
                continue
            stream_s += inside
            viewer_s += (b.viewer_seconds or 0) * (inside / whole if whole else 1)
            # The parts of a long stream are one stream.
            lengths[stream_key(b)] = lengths.get(stream_key(b), 0) + whole
        return {'streams': len(lengths), 'stream_seconds': round(stream_s), 'viewer_seconds': round(viewer_s),
                'longest_seconds': round(max(lengths.values(), default=0))}

    return {'now': out_now, 'last_7_days': window(7), 'last_30_days': window(30)}


def game_json(name, game):
    """The game a stream is playing: its name, and its artwork when it is a game in
    the library (picked from SteamGridDB). None when no game is set."""
    if game is not None:
        from .api.game import game_is_listed
        g = game.json()
        return {'name': name or g['name'], 'id': g['steamgriddb_id'], 'hero_url': g['hero_url'],
                'banner_url': g['banner_url'], 'logo_url': g['logo_url'], 'icon_url': g['icon_url'],
                # Whether the game has a page this viewer can open (the Games list shows
                # it); a game picked only for streaming has none.
                'listed': game_is_listed(game)}
    return {'name': name} if name else None


def avatars_for(user_ids):
    """{user id: profile picture URL} for those of these accounts that have one: one
    query for a whole chat's worth of senders."""
    from .models import User
    ids = {i for i in user_ids if i is not None}
    if not ids:
        return {}
    return {u.id: u.avatar_url() for u in User.query.filter(User.id.in_(ids)).all() if u.has_avatar}


def streamer_json(user):
    if user is None:
        return None
    return {'username': user.username, 'name': display_name(user), 'avatar_url': user.avatar_url()}


def vod_json(b, conf=None):
    return {
        'id': b.id,
        'title': b.title or 'Untitled stream',
        # Which part of a long stream this is, or null for one in one piece.
        'part': b.part,
        'game': b.game or None,
        'game_info': game_json(b.game, b.game_meta),
        'streamer': streamer_json(b.user),
        'started_at': b.started_at.isoformat() + 'Z' if b.started_at else None,
        'ended_at': b.ended_at.isoformat() + 'Z' if b.ended_at else None,
        'duration': b.duration,
        'views': b.views or 0,
        'width': b.width,
        'height': b.height,
        'status': b.status,
    }
