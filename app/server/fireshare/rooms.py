"""Text and voice rooms for the desktop app (ENABLE_ROOMS=true).

The rooms service (rooms_service.py) carries the messages. LiveKit, a media server that
entrypoint.sh starts beside it, carries voice and screen sharing. This module is what the
two, and Flask, share: whether rooms are on, their settings, LiveKit's key, and the tokens
that let someone into a voice room.

A LiveKit token is a JWT naming one account and one room, and what it may send there. It
gets a person in; what keeps them in is the service, which looks every second at who is
connected and removes whoever may no longer be there.
"""
import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import time
from pathlib import Path

import requests
from flask import current_app

from . import db
from . import permissions as perms

SERVICE_PORT = 5006
LIVEKIT_PORT = 7880
LIVEKIT_TCP_PORT = 7881
LIVEKIT_UDP_PORT = 7882
LIVEKIT_API = f'http://127.0.0.1:{LIVEKIT_PORT}'

SECTION = 'rooms'
MAX_ROOMS = 100
MAX_PEOPLE = 25
NAME_MAX, TOPIC_MAX = 48, 200
MAX_TEXT = 2000
PAGE = 50
MAX_PINS = 50
# Different emoji on one message.
MAX_REACTIONS = 20
# How long a token lets someone in for. LiveKit gives those inside new ones.
TOKEN_SECONDS = 120

SHARE_HEIGHTS = (720, 1080, 1440)
SHARE_FPS = (30, 60)

DEFAULTS = {
    'max_people': 10,
    # The most a shared screen may send, which the app keeps to.
    'share_height': 1080,
    'share_fps': 60,
    'share_mbps': 8,
    # Messages older than this many days are deleted. 0 keeps them.
    'keep_messages_days': 0,
}


def enabled(environ=None):
    """Off unless ENABLE_ROOMS turns it on: voice needs ports opened, so it is asked for."""
    env = os.environ if environ is None else environ
    return str(env.get('ENABLE_ROOMS') or '').strip().lower() in ('true', '1', 'yes', 'on')


def _whole(value, low, high, default):
    try:
        value = int(value)
    except (TypeError, ValueError, OverflowError):
        return default
    return min(max(value, low), high)


def settings(config=None):
    """The `rooms` section of config.json, with defaults, and everything in range."""
    if config is None:
        from .api.helpers import load_config
        try:
            config = load_config()
        except (OSError, ValueError):
            config = {}
    raw = config.get(SECTION) if isinstance(config, dict) else None
    raw = raw if isinstance(raw, dict) else {}
    height, fps = raw.get('share_height'), raw.get('share_fps')
    return {
        'max_people': _whole(raw.get('max_people'), 2, MAX_PEOPLE, DEFAULTS['max_people']),
        'share_height': height if height in SHARE_HEIGHTS else DEFAULTS['share_height'],
        'share_fps': fps if fps in SHARE_FPS else DEFAULTS['share_fps'],
        'share_mbps': _whole(raw.get('share_mbps'), 1, 50, DEFAULTS['share_mbps']),
        'keep_messages_days': _whole(raw.get('keep_messages_days'), 0, 3650, DEFAULTS['keep_messages_days']),
    }


def people_limit(room, conf=None):
    most = (conf or settings())['max_people']
    return min(room.people_limit, most) if room.people_limit else most


# ---------------------------------------------------------------------------
# LiveKit's key, and its tokens
# ---------------------------------------------------------------------------

def _key_path(app=None):
    return Path((app or current_app).config['DATA_DIRECTORY'], '.livekit_key')


def make_key(app=None):
    """LiveKit's API key and secret, made at the first start with rooms on and kept in the
    data directory, readable by the app's user only, as the secret key is."""
    path = _key_path(app)
    if not path.is_file():
        tmp = path.with_name(f'{path.name}.{secrets.token_hex(4)}')
        fd = os.open(tmp, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(fd, 'w') as f:
            json.dump({'key': 'fs' + secrets.token_hex(8), 'secret': secrets.token_urlsafe(48)}, f)
        try:
            os.link(tmp, path)  # fails if another process made it first: that one counts
        except FileExistsError:
            pass
        finally:
            os.unlink(tmp)
    return key(app)


def key(app=None):
    """(key, secret), or None before make_key has run."""
    try:
        with open(_key_path(app)) as f:
            data = json.load(f)
        return data['key'], data['secret']
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _b64(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b'=').decode()


def _jwt(claims, app=None, seconds=TOKEN_SECONDS):
    pair = key(app)
    if pair is None:
        raise RuntimeError('LiveKit has no key yet')
    now = int(time.time())
    claims = {**claims, 'iss': pair[0], 'nbf': now - 10, 'exp': now + seconds}
    body = '.'.join(_b64(json.dumps(part, separators=(',', ':')).encode())
                    for part in ({'alg': 'HS256', 'typ': 'JWT'}, claims))
    return f"{body}.{_b64(hmac.new(pair[1].encode(), body.encode(), hashlib.sha256).digest())}"


def livekit_room(room_id):
    return f'room-{int(room_id)}'


ROOM_RE = re.compile(r'^room-([1-9][0-9]{0,9})$')
# u7: the account in voice. u7-share: what it shares. u7-watch-…: a screen it watches on.
IDENTITY_RE = re.compile(r'^u([1-9][0-9]{0,9})(?:-(share|watch-[0-9a-f]{8}))?$')


def parse_identity(identity):
    """(account id, 'voice' | 'share' | 'watch') of a LiveKit participant, or None."""
    m = IDENTITY_RE.match(identity or '')
    return (int(m.group(1)), (m.group(2) or 'voice').split('-')[0]) if m else None


def _token(user, session, room, kind, identity, grant):
    """`session` is the device's AppSession: its id goes along as metadata, so the service
    can end the connection when that device is signed out."""
    return _jwt({
        'sub': identity,
        'name': user.name,
        'metadata': json.dumps({'device': session.id, 'kind': kind}),
        'video': {'roomJoin': True, 'room': livekit_room(room.id), 'canPublishData': False,
                  'canUpdateOwnMetadata': False, **grant},
    })


def voice_token(user, session, room):
    return _token(user, session, room, 'voice', f'u{user.id}',
                  {'canPublish': True, 'canPublishSources': ['microphone'], 'canSubscribe': True})


def share_token(user, session, room):
    """For OBS, which only sends. LiveKit calls what comes over WHIP a camera and a
    microphone, so those are the sources to allow; the identity is what makes it a share."""
    return _token(user, session, room, 'share', f'u{user.id}-share',
                  {'canPublish': True, 'canPublishSources': ['camera', 'microphone'], 'canSubscribe': False})


def watch_token(user, session, room):
    return _token(user, session, room, 'watch', f'u{user.id}-watch-{secrets.token_hex(4)}',
                  {'canPublish': False, 'canSubscribe': True, 'hidden': True})


# ---------------------------------------------------------------------------
# LiveKit's API, on loopback
# ---------------------------------------------------------------------------

class LiveKitError(Exception):
    pass


def livekit(method, body, app=None, timeout=3):
    """One call of LiveKit's RoomService."""
    room = body.get('room') or body.get('name') or ''
    token = _jwt({'video': {'roomCreate': True, 'roomList': True, 'roomAdmin': True, 'room': room}}, app, 30)
    try:
        r = requests.post(f'{LIVEKIT_API}/twirp/livekit.RoomService/{method}', json=body, timeout=timeout,
                          headers={'Authorization': f'Bearer {token}'})
    except requests.RequestException as e:
        raise LiveKitError(str(e))
    if r.status_code == 404:
        return None
    if r.status_code != 200:
        raise LiveKitError(f'{method}: HTTP {r.status_code}')
    return r.json()


def open_voice(room, conf=None, app=None):
    """Have LiveKit make the room: it makes none by itself (auto_create is off)."""
    livekit('CreateRoom', {
        'name': livekit_room(room.id),
        'empty_timeout': 60, 'departure_timeout': 20,
        # Each person may also be sharing, and watching: the people limit itself is
        # Flask's to keep (api/rooms.py), and this only keeps LiveKit's rooms bounded.
        'max_participants': people_limit(room, conf) * 4,
    }, app)


def in_voice(app=None, timeout=3):
    """{room id: [participant]} for every room with anyone in it, as LiveKit has them:
    {identity, uid, kind, device, joined, muted, sharing}."""
    out = {}
    for lk in (livekit('ListRooms', {}, app, timeout) or {}).get('rooms') or []:
        m = ROOM_RE.match(lk.get('name') or '')
        if not m:
            continue
        found = livekit('ListParticipants', {'room': lk['name']}, app, timeout) or {}
        people = []
        for p in found.get('participants') or []:
            who = parse_identity(p.get('identity'))
            try:
                device = json.loads(p.get('metadata') or '{}').get('device')
            except (ValueError, AttributeError):
                device = None
            tracks = p.get('tracks') or []
            mics = [t for t in tracks if (t.get('type') or 'AUDIO') == 'AUDIO']
            people.append({
                'identity': p.get('identity'), 'uid': who[0] if who else None, 'kind': who[1] if who else None,
                'device': device if isinstance(device, int) else None,
                'joined': int(p.get('joined_at') or p.get('joinedAt') or 0),
                'muted': not mics or all(t.get('muted') for t in mics),
                'sending': any(t.get('type') == 'VIDEO' for t in tracks),
            })
        out[int(m.group(1))] = people
    return out


def remove(room_id, identity, app=None):
    livekit('RemoveParticipant', {'room': livekit_room(room_id), 'identity': identity}, app)


def close_voice(room_id, app=None):
    livekit('DeleteRoom', {'room': livekit_room(room_id)}, app)


def remove_everywhere(uid, app=None, only=None):
    """End an account's voice, sharing and watching."""
    for room_id, people in in_voice(app).items():
        for p in people:
            if p['uid'] == uid and (only is None or room_id == only):
                remove(room_id, p['identity'], app)


# ---------------------------------------------------------------------------
# LiveKit's configuration
# ---------------------------------------------------------------------------

def livekit_config(app=None, environ=None):
    """What LiveKit runs with, as the YAML it reads. JSON is YAML, which keeps a value
    from the environment a value, whatever is in it."""
    env = os.environ if environ is None else environ
    api_key, secret = make_key(app)
    rtc = {
        'udp_port': LIVEKIT_UDP_PORT, 'tcp_port': LIVEKIT_TCP_PORT,
        'allow_tcp_fallback': True,
        'use_external_ip': True,
        # The machine's own address too, for people on the same network. In a container
        # that is only useful with host networking.
        'advertise_internal_ip': True,
    }
    public = (env.get('ROOMS_PUBLIC_IP') or '').strip()
    if public:
        import ipaddress
        ipaddress.ip_address(public)  # ValueError stops the start with what was wrong
        rtc['node_ip'] = public
        rtc['use_external_ip'] = False
    # Asked at the start to learn this server's public address, and handed to the apps,
    # which learn theirs from it. Always named: without, LiveKit has them ask Google.
    rtc['stun_servers'] = [s.strip() for s in (env.get('ROOMS_STUN_SERVERS') or 'stun.cloudflare.com:3478').split(',')
                           if s.strip()]
    return json.dumps({
        'port': LIVEKIT_PORT,
        'bind_addresses': ['127.0.0.1'],
        'keys': {api_key: secret},
        'rtc': rtc,
        'room': {'auto_create': False, 'empty_timeout': 60, 'departure_timeout': 20,
                 'enabled_codecs': [{'mime': 'audio/opus'}, {'mime': 'audio/red'}, {'mime': 'video/h264'}]},
        'turn': {'enabled': False},
        'logging': {'level': 'warn', 'json': False},
    }, indent=1)
