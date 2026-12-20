"""Live streaming: one streamer, OBS -> MediaMTX -> Low-Latency HLS, with chat and VODs.

What runs where
---------------
- MediaMTX (app/mediamtx/mediamtx.yml) takes RTMP from OBS on :1935, serves LL-HLS
  on loopback (nginx exposes it under /_stream/) and records every stream under
  <processed>/streams/rec. It asks Flask (api/live_stream.py, mediamtx_auth) before
  every publish and every viewer's session.
- The live service (live_service.py, its own process) watches MediaMTX, opens a
  LiveBroadcast when the stream goes live and closes it when it stops, makes the
  recording into a VOD, and runs the chat's WebSocket server. gunicorn's few
  threads could not hold a socket open for every viewer.
- Flask answers the room page, the VODs and the settings.

ENABLE_LIVE_VODS=false turns VODs off for the whole server, whatever Settings or
the room's "save" switch say: nothing is recorded (entrypoint.sh turns MediaMTX's
recording off), no broadcast is kept, and the VOD settings are hidden. VODs made
before it was set stay listed until they are deleted or pruned.

VODs are not library videos. Their files live under <processed>/streams/vods/<id>/,
outside the video folders, so a library scan never sees them; they are listed and
played only from the live room. With S3_BUCKET set, a VOD's video moves to the
bucket like a library video's files do (remote_storage, media type "vod").

Secrets (the stream key, the private room's link) are kept in
<data>/live_stream.json, readable by its owner only, rather than in config.json,
which Settings sends to the browser.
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

import requests
from flask import current_app
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from . import db, logger

# OBS sends its Server URL's path as the RTMP app and the Stream Key as the stream
# name, and MediaMTX joins them: Server rtmp://host:1935/live + Stream Key
# main?key=<key> is path live/main with query key=<key>. A key of just ?key=<key>
# would make the path "live/", so the stream has a name of its own.
RTMP_APP = 'live'
STREAM_NAME = 'main'
STREAM_PATH = f'{RTMP_APP}/{STREAM_NAME}'
MEDIAMTX_API = 'http://127.0.0.1:9997'
RTMP_PORT = 1935
CHAT_PORT = 5005

ROLES = ('host', 'admin', 'mod', 'user', 'guest')
MODERATOR_ROLES = ('host', 'admin', 'mod')
SLOW_MODE_CHOICES = (0, 3, 10, 30, 60)

DEFAULTS = {
    'title': '',
    'game': '',
    'access': 'public',
    'streamer': '',
    'save_vods': True,
    'keep_chat': True,
    'vod_retention_days': 0,
    'chat_enabled': True,
    'guests_can_chat': True,
    'emoji_only': False,
    'slow_mode': 0,
    'delivery': 'direct',
    'max_viewers': 0,
}

# How viewers get the video. direct: low-latency HLS from this server (MediaMTX),
# about 1-3 s behind, and every viewer streams from this server's upload. bucket:
# segments uploaded once to the S3 bucket and played from there (live_edge.py),
# about 8-12 s behind, so this server's upload no longer limits the audience.
DELIVERIES = ('direct', 'bucket')


def enabled():
    return os.getenv('ENABLE_LIVE_STREAMING', '').lower() in ('true', '1', 'yes')


def room_full(viewers, role, conf):
    """Whether someone in `role` is kept out because `viewers` already watch and the
    room's limit (max_viewers) is reached. The streamer, administrators and
    moderators always get in. Checked when the room hands out the playlist, the
    one way in for every kind of delivery, so a viewer already watching is never
    cut off; a few may slip past the limit when they arrive at the same moment."""
    cap = conf.get('max_viewers') or 0
    return bool(cap) and role not in MODERATOR_ROLES and viewers >= cap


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
    out['access'] = 'private' if out.get('access') == 'private' else 'public'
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
    try:
        out['max_viewers'] = max(0, int(out.get('max_viewers') or 0))
    except (TypeError, ValueError):
        out['max_viewers'] = 0
    for k in ('save_vods', 'keep_chat', 'chat_enabled', 'guests_can_chat', 'emoji_only'):
        out[k] = bool(out.get(k))
    if not vods_allowed():
        out['save_vods'] = False
    for k in ('title', 'game', 'streamer'):
        out[k] = str(out.get(k) or '').strip()[:256]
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
    """live_stream.json, with a stream key and a room link made the first time."""
    def ensure(data):
        changed = False
        if not data.get('stream_key'):
            data['stream_key'] = secrets.token_urlsafe(24)
            changed = True
        if not data.get('room_token'):
            data['room_token'] = secrets.token_urlsafe(9)
            changed = True
        if not data.get('relay_key'):
            data['relay_key'] = secrets.token_urlsafe(24)
            changed = True
        if not isinstance(data.get('ticket_version'), int):
            data['ticket_version'] = 1
            changed = True
        return changed
    return _update_state(ensure, app)


def stream_key(app=None):
    return state(app)['stream_key']


def room_token(app=None):
    return state(app)['room_token']


def relay_key(app=None):
    """What the live service's ffmpeg reads the stream with, for bucket delivery.
    MediaMTX lets it read over RTMP from loopback only (mediamtx_auth)."""
    return state(app)['relay_key']


def regenerate_stream_key():
    state()

    def change(data):
        data['stream_key'] = secrets.token_urlsafe(24)
        return True
    return _update_state(change)['stream_key']


def regenerate_room_token():
    """A new private link. Viewer tickets minted for the old one stop opening new
    sessions (ticket_version), and the caller kicks the sessions already open."""
    state()

    def change(data):
        data['room_token'] = secrets.token_urlsafe(9)
        data['ticket_version'] = int(data.get('ticket_version') or 1) + 1
        return True
    return _update_state(change)['room_token']


def save_next(app=None):
    """The streamer's choice for the next stream, made while offline: True, False,
    or None to follow Settings. Always False when VODs are off (ENABLE_LIVE_VODS)."""
    if not vods_allowed():
        return False
    value = state(app).get('save_next')
    return value if isinstance(value, bool) else None


def set_save_next(value):
    def change(data):
        if value is None:
            data.pop('save_next', None)
        else:
            data['save_next'] = bool(value)
        return True
    _update_state(change)


def take_save_next(app=None):
    """The choice for the next stream, cleared now it has been used."""
    taken = {}

    def change(data):
        taken['v'] = data.pop('save_next', None)
        return 'v' in taken and taken['v'] is not None
    _update_state(change, app)
    if not vods_allowed():
        return False
    v = taken.get('v')
    return v if isinstance(v, bool) else None


# ---------------------------------------------------------------------------
# Who is who
# ---------------------------------------------------------------------------

def streamer(conf=None):
    """The account that streams: the one Settings names, or the first administrator."""
    from .models import User
    name = (conf or settings()).get('streamer')
    user = None
    if name:
        user = User.query.filter(db.func.lower(User.username) == name.lower()).first()
    if user is None:
        user = User.query.filter_by(admin=True).order_by(User.id).first()
    return user


def display_name(user):
    return (getattr(user, 'display_name', None) or user.username) if user else None


def role_for(user, conf=None):
    """host, admin, mod or user for a signed-in account; guest for anyone else."""
    if user is None or not getattr(user, 'is_authenticated', False):
        return 'guest'
    host = streamer(conf)
    if host is not None and host.id == user.id:
        return 'host'
    if user.admin:
        return 'admin'
    if user.can('moderate_live_chat'):
        return 'mod'
    return 'user'


def can_manage_vods(user, conf=None):
    """The streamer and administrators edit and delete VODs."""
    return role_for(user, conf) in ('host', 'admin')


def room_access(user, token=None, conf=None):
    """Whether this visitor may watch the room and its VODs."""
    conf = conf or settings()
    authed = user is not None and getattr(user, 'is_authenticated', False)
    if authed and role_for(user, conf) in ('host', 'admin'):
        return True
    if conf['access'] == 'private':
        return bool(token) and secrets.compare_digest(str(token), room_token())
    if not authed:
        from .api.decorators import browse_requires_login
        if browse_requires_login():
            return False
    return True


def viewer_gate(config=None):
    """What decides who may watch: the room's access and "Require login to
    browse". When it changes, viewers let in under the old rule are let go."""
    if config is None:
        from .api.helpers import load_config
        try:
            config = load_config()
        except (OSError, ValueError):
            config = {}
    app_config = config.get('app_config') if isinstance(config, dict) else None
    login = bool((app_config or {}).get('require_login_to_browse'))
    return (settings(config)['access'], login)


def revoke_viewers():
    """Stop every viewer ticket handed out so far and close the sessions open
    now. The room page fetches a fresh ticket on its next poll, if it may still
    watch; the live service closes chat sockets when ticket_version moves."""
    def change(data):
        data['ticket_version'] = int(data.get('ticket_version') or 1) + 1
        return True
    _update_state(change)
    kick_hls_sessions()


def ticket_version(app=None):
    return state(app)['ticket_version']


def may_lift(role, uid, restriction):
    """Whether someone with this role may lift a timeout or ban: never their own,
    and only the streamer and administrators may lift one on a moderator."""
    from .models import User
    if role not in MODERATOR_ROLES:
        return False
    if restriction.user_id is not None and restriction.user_id == uid:
        return False
    if role in ('host', 'admin'):
        return True
    if restriction.user_id is None:
        return True
    target = db.session.get(User, restriction.user_id)
    return role_for(target) not in MODERATOR_ROLES if target is not None else True


# ---------------------------------------------------------------------------
# Tickets: a viewer's for MediaMTX, a chatter's for the live service
# ---------------------------------------------------------------------------

def _serializer(salt, app=None):
    return URLSafeTimedSerializer((app or current_app).config['SECRET_KEY'], salt=salt)


def viewer_ticket():
    """Put on the playlist URL. MediaMTX passes the query to mediamtx_auth when a
    viewer's session starts, which is how a private room and "require sign-in to
    browse" reach HLS, where there are no cookies to check."""
    return _serializer('live-viewer').dumps({'v': state()['ticket_version'], 'n': secrets.token_hex(6)})


VIEWER_TICKET_MAX_AGE = 12 * 3600


def read_viewer_ticket(ticket, version, app=None, max_age=VIEWER_TICKET_MAX_AGE):
    """The ticket's contents, {v, n}, if it is good for ticket_version `version`;
    else None. `n` tells one player from another, for counting viewers when the
    playlist is served by the live service (bucket delivery)."""
    try:
        data = _serializer('live-viewer', app).loads(ticket, max_age=max_age)
    except (BadSignature, SignatureExpired):
        return None
    if not isinstance(data, dict) or data.get('v') != version:
        return None
    return data


def check_viewer_ticket(ticket, max_age=VIEWER_TICKET_MAX_AGE):
    return read_viewer_ticket(ticket, state()['ticket_version'], max_age=max_age) is not None


CHAT_TICKET_MAX_AGE = 120


def chat_ticket(identity):
    """Signed identity the browser hands the chat server when it connects:
    {uid, name, role, ip}. Short-lived, since it is used once, at connect."""
    return _serializer('live-chat').dumps(identity)


def read_chat_ticket(ticket, app):
    try:
        data = _serializer('live-chat', app).loads(ticket, max_age=CHAT_TICKET_MAX_AGE)
    except (BadSignature, SignatureExpired):
        return None
    if not isinstance(data, dict) or data.get('role') not in ROLES or not data.get('name'):
        return None
    return data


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


def path_state():
    """{ready, ready_time, tracks, inbound_bytes} for the stream's path, or None
    when MediaMTX can't be reached."""
    try:
        p = mediamtx_get(f'/v3/paths/get/{STREAM_PATH}')
    except requests.HTTPError as e:
        if e.response is not None and e.response.status_code == 404:
            return {'ready': False, 'ready_time': None, 'tracks': [], 'inbound_bytes': 0}
        return None
    except (requests.RequestException, ValueError):
        return None
    # MediaMTX 1.15 renamed ready/readyTime to online/onlineTime.
    return {
        'ready': bool(p.get('online', p.get('ready'))),
        'ready_time': p.get('onlineTime') or p.get('readyTime'),
        'tracks': [t.get('codec') for t in p.get('tracks2') or []] or p.get('tracks') or [],
        'inbound_bytes': p.get('inboundBytes') or p.get('bytesReceived') or 0,
    }


def hls_sessions():
    """The HLS sessions watching the stream, or [] when MediaMTX can't say."""
    try:
        items = mediamtx_get('/v3/hlssessions/list?itemsPerPage=1000').get('items') or []
    except (requests.RequestException, ValueError):
        try:
            items = mediamtx_get('/v3/hls/sessions/list?itemsPerPage=1000').get('items') or []
        except (requests.RequestException, ValueError):
            return []
    return [s for s in items if s.get('path') == STREAM_PATH]


def kick_hls_sessions():
    """Close every viewer's session, so a new private link takes effect now rather
    than when each viewer next reloads."""
    for s in hls_sessions():
        sid = s.get('id')
        if not sid:
            continue
        for path in (f'/v3/hlssessions/kick/{sid}', f'/v3/hls/sessions/kick/{sid}'):
            try:
                r = requests.post(f'{MEDIAMTX_API}{path}', timeout=2)
                if r.ok:
                    break
            except requests.RequestException:
                pass


def kick_publisher():
    """Disconnect OBS, so a regenerated stream key stops the stream it guarded."""
    try:
        conns = mediamtx_get('/v3/rtmpconns/list?itemsPerPage=100').get('items') or []
    except (requests.RequestException, ValueError):
        return
    for c in conns:
        if c.get('path') == STREAM_PATH and c.get('state') == 'publish' and c.get('id'):
            try:
                requests.post(f"{MEDIAMTX_API}/v3/rtmpconns/kick/{c['id']}", timeout=2)
            except requests.RequestException:
                pass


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
    watch from the bucket. Written every tick."""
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


def rec_dir(app=None):
    """Where MediaMTX records (recordPath in mediamtx.yml)."""
    return live_root(app) / 'rec' / RTMP_APP / STREAM_NAME


def vod_dir(broadcast_id, app=None):
    return live_root(app) / 'vods' / broadcast_id


VOD_FILE = 'vod.mp4'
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


def recording_segments(started_at, ended_at, app=None):
    """The recorded files that belong to a broadcast, oldest first: those that
    started between its start (less a little, for clocks) and its end, when the
    stream went away. A file the next broadcast is writing started after that, so
    it is never taken, however soon the streamer came back."""
    folder = rec_dir(app)
    try:
        files = [p for p in folder.iterdir() if p.is_file() and p.suffix == '.mp4']
    except OSError:
        return []
    start = started_at - timedelta(seconds=5) if started_at else datetime.min
    end = ended_at or datetime.utcnow()
    picked = []
    for p in files:
        began = segment_start(p)
        if began is not None and start <= began <= end:
            picked.append((began, p.name, p))
    return [p for _, _, p in sorted(picked)]


def finalize(broadcast_id):
    """Make a broadcast's recording into its VOD, or drop it when it isn't to be
    kept. Runs in an app context, after the broadcast has ended."""
    from .models import LiveBroadcast
    from . import remote_storage
    b = db.session.get(LiveBroadcast, broadcast_id)
    if b is None or b.status not in ('processing', 'live'):
        return
    segments = recording_segments(b.started_at, b.ended_at)
    allowed = vods_allowed()
    if not b.save or not allowed or not segments:
        for p in segments:
            p.unlink(missing_ok=True)
        b.status = 'discarded'
        # Nothing will replay it, so its chat (names, and guests' IP addresses) goes too.
        from .models import LiveChatMessage
        LiveChatMessage.query.filter_by(broadcast_id=b.id).delete()
        db.session.commit()
        logger.info(f"Live: broadcast {b.id} ended and was not kept"
                    + (" (VODs are off: ENABLE_LIVE_VODS)" if not allowed
                       else "" if b.save else " (saving was off)"))
        return
    out_dir = vod_dir(b.id)
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / VOD_FILE
    tmp = out_dir / 'vod.tmp.mp4'
    concat = out_dir / 'segments.txt'
    concat.write_text(''.join("file '{}'\n".format(str(p).replace("'", "'\\''")) for p in segments))
    cmd = ['ffmpeg', '-hide_banner', '-loglevel', 'error', '-y', '-f', 'concat', '-safe', '0',
           '-i', str(concat), '-c', 'copy', '-movflags', '+faststart', str(tmp)]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=6 * 3600)
        ok = result.returncode == 0 and tmp.exists() and tmp.stat().st_size > 0
        err = (result.stderr or '').strip()[-500:]
    except (OSError, subprocess.SubprocessError) as e:
        ok, err = False, str(e)
    concat.unlink(missing_ok=True)
    if not ok:
        tmp.unlink(missing_ok=True)
        # The recording moves in with the broadcast, so deleting or pruning it
        # (FAILED_KEEP_DAYS) clears it, rather than leaving it in rec/ for good.
        kept = out_dir / FAILED_RECORDING_DIR
        kept.mkdir(exist_ok=True)
        for p in segments:
            try:
                shutil.move(str(p), str(kept / p.name))
            except OSError:
                pass
        b.status = 'failed'
        db.session.commit()
        logger.error(f"Live: could not make the VOD of broadcast {b.id}: {err}. Its recording is in "
                     f"{kept} for {FAILED_KEEP_DAYS} days.")
        return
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
    if not settings().get('keep_chat', True):
        from .models import LiveChatMessage
        LiveChatMessage.query.filter_by(broadcast_id=b.id).delete()
        db.session.commit()
    remote_storage.queue('vod', b.id)
    logger.info(f"Live: VOD of broadcast {b.id} is ready ({b.file_size:,} bytes, {int(b.duration or 0)} s)")


def delete_broadcast(b):
    """Delete a VOD: its files here and in the bucket, its chat, its row."""
    from .models import LiveChatMessage
    from . import remote_storage
    shutil.rmtree(vod_dir(b.id), ignore_errors=True)
    LiveChatMessage.query.filter_by(broadcast_id=b.id).delete()
    db.session.delete(b)
    db.session.commit()
    remote_storage.queue_tidy()


def prune_vods(days):
    """Delete VODs that ended more than `days` days ago (0 keeps them all), and
    failed ones, with the recording they kept, after FAILED_KEEP_DAYS. Also clears
    what nothing needs any more: the chat of streams that weren't kept (left by
    versions that didn't delete it when the stream ended), and timeouts that are over."""
    from .models import LiveBroadcast, LiveChatMessage, LiveChatRestriction
    now = datetime.utcnow()
    discarded = db.session.query(LiveBroadcast.id).filter(LiveBroadcast.status == 'discarded')
    LiveChatMessage.query.filter(LiveChatMessage.broadcast_id.in_(discarded)).delete(synchronize_session=False)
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


def vod_json(b, conf=None):
    return {
        'id': b.id,
        'title': b.title or 'Untitled stream',
        'game': b.game or None,
        'started_at': b.started_at.isoformat() + 'Z' if b.started_at else None,
        'ended_at': b.ended_at.isoformat() + 'Z' if b.ended_at else None,
        'duration': b.duration,
        'views': b.views or 0,
        'width': b.width,
        'height': b.height,
        'status': b.status,
    }
