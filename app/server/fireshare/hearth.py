"""Hearth, the desktop app: whether this server has it on, and what it allows there.

ENABLE_HEARTH has three states. true: on, with text rooms, voice and screen sharing. false: this
server has no Hearth. The app is refused, and the website doesn't mention it. Unset: an
administrator decides, in the setup wizard or Settings (hearth.enabled in config.json). Until they
turn it on there are no rooms, but the app can sign in and browse. entrypoint.sh follows that
setting, and starts and stops what runs beside Flask with it.

The Hearth service (hearth_service.py) carries the messages. LiveKit, a media server that
entrypoint.sh starts beside it, carries voice and screen sharing. This module is what the
two, and Flask, share: the settings, LiveKit's key, and the tokens that let someone into a
voice room.

A LiveKit token is a JWT naming one account and one room, and what it may send there. It
gets a person in; what keeps them in is the service, which looks every second at who is
connected and removes whoever may no longer be there.

Voice and shared screens can also go straight from one person's app to another's, and then
take nothing of this server's connection: HEARTH_SHARE_ROUTE and HEARTH_VOICE_ROUTE say which
(see routes()). The service only passes on what two apps need to find each other. With voice
direct there is no LiveKit at all, and the service itself knows who is in a room.
"""
import base64
import hashlib
import hmac
import ipaddress
import json
import os
import re
import secrets
import socket
import struct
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
# Where LiveKit's relay listens, with HEARTH_TURN_DOMAIN.
LIVEKIT_TURN_PORT = 5349
STUN_COOKIE = 0x2112A442  # in every message of the protocol
LIVEKIT_API = f'http://127.0.0.1:{LIVEKIT_PORT}'

SECTION = 'hearth'
MAX_ROOMS = 100
MAX_PEOPLE = 25
NAME_MAX, TOPIC_MAX = 48, 200
MAX_TEXT = 2000
PAGE = 50
MAX_PINS = 50
# Different emoji on one message.
MAX_REACTIONS = 20
PRIVATE_UPLOAD_MAX, PRIVATE_WAITING_MAX, PRIVATE_DAILY_MAX, PRIVATE_KEEP_MAX = 10_000, 100_000, 1_000_000, 90
# How long a token lets someone in for. LiveKit gives those inside new ones.
TOKEN_SECONDS = 120

# The largest picture a shared screen may have, and its lines. source: as large as it is.
SHARE_SIZES = {'720p': 720, '1080p': 1080, '1440p': 1440, '2160p': 2160, 'source': None}
SHARE_FPS = (15, 30, 60)
SHARE_MBPS_MAX = 50
MAX_SHARES = 100

# How voice and shared screens get from one person to another. server: through LiveKit here.
# direct: from app to app, or not at all. prefer-direct: from app to app where the two
# networks allow it, and through LiveKit where they don't.
SERVER, PREFER, DIRECT = ROUTES = ('server', 'prefer-direct', 'direct')
ROUTE_VARS = {'share': ('HEARTH_SHARE_ROUTE', PREFER), 'voice': ('HEARTH_VOICE_ROUTE', SERVER)}

DEFAULTS = {
    # What there is. Without voice there is no screen sharing either.
    'voice': True,
    'screen_share': True,
    'invites': True,
    'max_people': 10,
    # Screens shared at once, in every room together. 0: no limit.
    'max_shares': 0,
    # The most a shared screen may send, which the app keeps to.
    'share_size': '1080p',
    'share_fps': 60,
    'share_mbps': 8,
    # Messages older than this many days are deleted. 0 keeps them.
    'keep_messages_days': 0,
    # Private messages (private_messages.py), which are encrypted, and wait here only until
    # they are picked up: how much of what one person sent may wait, and for how long. Files
    # (private_files.py) also have a largest size, 0 for none at all, and a most for a day.
    'private_messages': True,
    'private_upload_mb': 100,
    'private_waiting_mb': 500,
    'private_daily_mb': 1000,
    'private_keep_days': 14,
    # The address voice reaches this server on. Blank: LiveKit finds it. Read as LiveKit starts.
    'public_ip': '',
}
# What someone with manage_hearth can change from the app. The rest is an administrator's,
# on the website.
LIMITS = ('max_people', 'max_shares', 'share_size', 'share_fps', 'share_mbps', 'keep_messages_days',
          'private_upload_mb', 'private_waiting_mb', 'private_daily_mb', 'private_keep_days')


def _switch():
    """What ENABLE_HEARTH says: True, False, or None while it is unset. env_settings.validate
    stops a server where it is neither true nor false."""
    from .env_settings import parse_bool
    try:
        return parse_bool(os.environ.get('ENABLE_HEARTH') or '')
    except ValueError:
        return None


def refused():
    """Whether this server has no Hearth at all. Only ENABLE_HEARTH=false does that, so this
    reads no file: every request from the app asks."""
    return _switch() is False


def state(config=None):
    """'on', 'off' (ENABLE_HEARTH=false), or 'unset' while it is neither, and not turned on in
    Settings either. config: config.json as read already, if it was."""
    switch = _switch()
    if switch is None:
        if config is None:
            from .api.helpers import load_config
            try:
                config = load_config()
            except (OSError, ValueError):
                config = {}
        section = config.get(SECTION) if isinstance(config, dict) else None
        return 'on' if isinstance(section, dict) and section.get('enabled') is True else 'unset'
    return 'on' if switch else 'off'


def enabled(config=None):
    """Whether there are rooms. Not the same as the app being let in: that is refused()."""
    return state(config) == 'on'


def parse_route(raw):
    route = raw.strip().lower().replace('_', '-')
    if route not in ROUTES:
        raise ValueError(f"'{raw.strip()}' is not one of {', '.join(ROUTES)}")
    return route


def route_errors(environ=None):
    """What is wrong with the two variables, for env_settings.validate to stop the start on:
    a typo must not send over this server what was to stay off it."""
    env = os.environ if environ is None else environ
    errors, found = [], {}
    for what, (var, _) in ROUTE_VARS.items():
        raw = env.get(var) or ''
        if raw.strip():
            try:
                found[what] = parse_route(raw)
            except ValueError as e:
                errors.append(f'{var}: {e}')
    if found.get('voice') == DIRECT and found.get('share', DIRECT) != DIRECT:
        errors.append(f"HEARTH_SHARE_ROUTE: '{found['share']}' needs LiveKit, which HEARTH_VOICE_ROUTE=direct does "
                      'without. Set both to direct, or HEARTH_VOICE_ROUTE to prefer-direct')
    return errors


def routes(environ=None):
    """{'share': …, 'voice': …}, each one of ROUTES. Voice that is direct takes sharing along:
    there is no LiveKit for it to go through."""
    env = os.environ if environ is None else environ
    out = {}
    for what, (var, default) in ROUTE_VARS.items():
        raw = env.get(var) or ''
        try:
            out[what] = parse_route(raw) if raw.strip() else default
        except ValueError:
            out[what] = default
    if out['voice'] == DIRECT:
        out['share'] = DIRECT
    return out


def uses_livekit(environ=None):
    return routes(environ)['voice'] != DIRECT


def stun_servers(environ=None):
    """Asked for the address someone is seen at from outside. Always named: without, LiveKit
    has the apps ask Google."""
    env = os.environ if environ is None else environ
    return [s.strip() for s in (env.get('HEARTH_STUN_SERVERS') or 'stun.cloudflare.com:3478').split(',') if s.strip()]


DOMAIN_RE = re.compile(r'^(?=.{1,253}$)[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+$')


def parse_turn_domain(raw):
    name = raw.strip().lower()
    if not DOMAIN_RE.match(name) or name.rsplit('.', 1)[1].isdigit():
        raise ValueError(f"'{raw.strip()}' is not a host name, such as turn.example.com, without https:// or a port")
    return name


def turn_domain(environ=None):
    """HEARTH_TURN_DOMAIN: the host name LiveKit's relay (TURN) is reached at, for a server only a
    web proxy reaches. None: no relay. LiveKit sends the apps to port 443 there, whatever port it
    listens on itself, and the proxy that ends TLS passes that on to LIVEKIT_TURN_PORT."""
    raw = (os.environ if environ is None else environ).get('HEARTH_TURN_DOMAIN') or ''
    return parse_turn_domain(raw) if raw.strip() else None


def turn_errors(environ=None):
    try:
        turn_domain(environ)
    except ValueError as e:
        return [f'HEARTH_TURN_DOMAIN: {e}']
    return []


def own_ip():
    """This machine's (or container's) own IPv4 address, on the way out. Nothing is sent."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.connect(('192.0.2.1', 9))
        return ipaddress.IPv4Address(s.getsockname()[0])


def turn_config(domain):
    """LiveKit's relay, which takes what the proxy passes on and hands it to LiveKit itself.
    That is all it may reach: LiveKit would otherwise relay to any public address, for anyone in
    voice, and to no private one, which its own is in a container."""
    own = ipaddress.ip_network(own_ip())
    return {
        'enabled': True, 'domain': domain, 'tls_port': LIVEKIT_TURN_PORT, 'external_tls': True,
        'bind_addresses': ['0.0.0.0'],
        'allow_restricted_peer_cidrs': [str(own)],
        # What is denied goes before what is allowed: everything but that one address.
        'deny_peer_cidrs': [str(n) for n in sorted(ipaddress.ip_network('0.0.0.0/0').address_exclude(own))] + ['::/0'],
    }


def find_public_ip(seconds=2.0):
    """The IPv4 address a STUN server sees this one come from, or None. LiveKit asks the same
    servers when it starts; this is to show an administrator."""
    until = time.monotonic() + seconds
    for server in stun_servers():
        host, _, port = server.rpartition(':') if ':' in server else (server, '', '3478')
        ask = struct.pack('!HHI', 1, 0, STUN_COOKIE) + os.urandom(12)
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.connect((host, int(port)))
                # Twice, as either may be lost.
                for wait in (0.5, seconds):
                    left = min(wait, until - time.monotonic())
                    if left <= 0:
                        return None
                    s.send(ask)
                    s.settimeout(left)
                    try:
                        found = _stun_address(s.recv(2048), ask[4:])
                    except TimeoutError:
                        continue
                    if found:
                        return found
        except (OSError, ValueError, OverflowError):
            continue
    return None


def _stun_address(answer, asked):
    """The IPv4 address in the answer to the question with this cookie and id (RFC 5389)."""
    if len(answer) < 20 or answer[:2] != b'\x01\x01' or answer[4:20] != asked:
        return None
    at = 20
    while at + 4 <= len(answer):
        kind, size = struct.unpack_from('!HH', answer, at)
        value = answer[at + 4:at + 4 + size]
        if kind in (0x0001, 0x0020) and len(value) == 8 and value[1] == 1:
            number = struct.unpack('!I', value[4:])[0]
            return str(ipaddress.IPv4Address(number ^ STUN_COOKIE if kind == 0x0020 else number))
        at += 4 + size + -size % 4
    return None


def _whole(value, low, high, default):
    try:
        value = int(value)
    except (TypeError, ValueError, OverflowError):
        return default
    return min(max(value, low), high)


def settings(config=None):
    """The `hearth` section of config.json, with defaults, and everything in range."""
    if config is None:
        from . import env_settings
        from .api.helpers import load_config
        try:
            config = load_config()
        except (OSError, ValueError):
            config = env_settings.apply({})
    raw = config.get(SECTION) if isinstance(config, dict) else None
    raw = raw if isinstance(raw, dict) else {}
    size, fps = raw.get('share_size'), raw.get('share_fps')
    return {
        **{k: raw[k] if isinstance(raw.get(k), bool) else DEFAULTS[k] for k in ('voice', 'screen_share', 'invites', 'private_messages')},
        'max_people': _whole(raw.get('max_people'), 2, MAX_PEOPLE, DEFAULTS['max_people']),
        'max_shares': _whole(raw.get('max_shares'), 0, MAX_SHARES, DEFAULTS['max_shares']),
        'share_size': size if isinstance(size, str) and size in SHARE_SIZES else DEFAULTS['share_size'],
        'share_fps': fps if fps in SHARE_FPS else DEFAULTS['share_fps'],
        'share_mbps': _whole(raw.get('share_mbps'), 1, SHARE_MBPS_MAX, DEFAULTS['share_mbps']),
        'keep_messages_days': _whole(raw.get('keep_messages_days'), 0, 3650, DEFAULTS['keep_messages_days']),
        'private_upload_mb': _whole(raw.get('private_upload_mb'), 0, PRIVATE_UPLOAD_MAX, DEFAULTS['private_upload_mb']),
        'private_waiting_mb': _whole(raw.get('private_waiting_mb'), 1, PRIVATE_WAITING_MAX, DEFAULTS['private_waiting_mb']),
        'private_daily_mb': _whole(raw.get('private_daily_mb'), 1, PRIVATE_DAILY_MAX, DEFAULTS['private_daily_mb']),
        'private_keep_days': _whole(raw.get('private_keep_days'), 1, PRIVATE_KEEP_MAX, DEFAULTS['private_keep_days']),
        'public_ip': clean_ip(raw.get('public_ip')) or '',
    }


def clean_ip(value):
    """An IP address as it is written, or None for anything else."""
    try:
        return str(ipaddress.ip_address(value.strip())) if isinstance(value, str) else None
    except ValueError:
        return None


def share_limits(conf):
    """The most a shared screen may be, as the app gets it. height None: as large as it is."""
    return {'height': SHARE_SIZES[conf['share_size']], 'fps': conf['share_fps'], 'mbps': conf['share_mbps']}


def may_share(conf):
    return conf['voice'] and conf['screen_share']


def features(conf):
    """What the app shows only where the server has it on."""
    if not enabled():
        return []
    return ['rooms', *(['voice'] if conf['voice'] else []), *(['private'] if conf['private_messages'] else [])]


def permissions_in(permissions, conf):
    """An account's permissions without the ones for what is turned off, so the app doesn't
    offer it."""
    off = {perms.SHARE_SCREEN} if not may_share(conf) else set()
    if not conf['voice']:
        off.add(perms.USE_VOICE)
    if not conf['private_messages']:
        off.add(perms.PRIVATE_MESSAGES)
    if not conf['invites']:
        off |= {perms.INVITE_PEOPLE, perms.PERMANENT_INVITES}
    return [p for p in permissions if p not in off]


def visible_rooms(conf):
    """The rooms there are, in order: without voice, only the text ones. The others and
    their messages are kept for when it is turned on again."""
    from .models import Room
    q = Room.query.order_by(Room.position, Room.id)
    return (q if conf['voice'] else q.filter_by(kind='text')).all()


def people_limit(room, conf=None):
    most = (conf or settings())['max_people']
    return min(room.people_limit, most) if room.people_limit else most


# ---------------------------------------------------------------------------
# LiveKit's key, and its tokens
# ---------------------------------------------------------------------------

def _key_path(app=None):
    return Path((app or current_app).config['DATA_DIRECTORY'], '.livekit_key')


def make_key(app=None):
    """LiveKit's API key and secret, made at the first start with Hearth on and kept in the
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


def _token(user, session, room, kind, identity, grant, of=None):
    """`session` is the device's AppSession: its id goes along as metadata, so the service
    can end the connection when that device is signed out."""
    return _jwt({
        'sub': identity,
        'name': user.name,
        'metadata': json.dumps({'device': session.id, 'kind': kind} | ({'of': of} if of else {})),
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


def watch_token(user, session, room, of=None):
    """`of` is whose screen it is for, as far as the app said: a screen that goes directly is
    only sent here as well while someone needs it to be."""
    return _token(user, session, room, 'watch', f'u{user.id}-watch-{secrets.token_hex(4)}',
                  {'canPublish': False, 'canSubscribe': True, 'hidden': True}, of)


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
    if not uses_livekit():
        return
    livekit('CreateRoom', {
        'name': livekit_room(room.id),
        'empty_timeout': 60, 'departure_timeout': 20,
        # Each person may also be sharing, and watching: the people limit itself is
        # Flask's to keep (api/rooms.py), and this only keeps LiveKit's rooms bounded.
        'max_participants': people_limit(room, conf) * 4,
    }, app)


def in_voice(app=None, timeout=3):
    """{room id: [participant]} for every room with anyone in it, as LiveKit has them:
    {identity, uid, kind, device, joined, muted, sending, of}. Without LiveKit that is nobody:
    who is in voice directly, the service alone knows."""
    out = {}
    if not uses_livekit():
        return out
    for lk in (livekit('ListRooms', {}, app, timeout) or {}).get('rooms') or []:
        m = ROOM_RE.match(lk.get('name') or '')
        if not m:
            continue
        found = livekit('ListParticipants', {'room': lk['name']}, app, timeout) or {}
        people = []
        for p in found.get('participants') or []:
            who = parse_identity(p.get('identity'))
            try:
                about = json.loads(p.get('metadata') or '{}')
                device, of = about.get('device'), about.get('of')
            except (ValueError, AttributeError):
                device = of = None
            tracks = p.get('tracks') or []
            mics = [t for t in tracks if (t.get('type') or 'AUDIO') == 'AUDIO']
            people.append({
                'identity': p.get('identity'), 'uid': who[0] if who else None, 'kind': who[1] if who else None,
                'device': device if isinstance(device, int) else None,
                'joined': int(p.get('joined_at') or p.get('joinedAt') or 0),
                'muted': not mics or all(t.get('muted') for t in mics),
                'sending': any(t.get('type') == 'VIDEO' for t in tracks),
                'of': of if isinstance(of, int) else None,
            })
        out[int(m.group(1))] = people
    return out


def remove(room_id, identity, app=None):
    livekit('RemoveParticipant', {'room': livekit_room(room_id), 'identity': identity}, app)


def close_voice(room_id, app=None):
    if uses_livekit():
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
        # LiveKit sends itself a packet at the address it found, and doesn't listen until that
        # arrives or this runs out. Many routers never let it back in, and LiveKit then uses the
        # address all the same. One that arrives does so in milliseconds; LiveKit's own is 5s.
        'external_ip_validation_timeout': '1s',
        # The machine's own address too, for people on the same network. In a container
        # that is only useful with host networking.
        'advertise_internal_ip': True,
    }
    public = settings()['public_ip']
    if public:
        rtc['node_ip'] = public
        rtc['use_external_ip'] = False
    # Asked at the start to learn this server's public address, and handed to the apps,
    # which learn theirs from it.
    rtc['stun_servers'] = stun_servers(env)
    relay = turn_domain(env)
    return json.dumps({
        'port': LIVEKIT_PORT,
        'bind_addresses': ['127.0.0.1'],
        'keys': {api_key: secret},
        'rtc': rtc,
        'room': {'auto_create': False, 'empty_timeout': 60, 'departure_timeout': 20,
                 'enabled_codecs': [{'mime': 'audio/opus'}, {'mime': 'audio/red'}, {'mime': 'video/h264'}]},
        'turn': turn_config(relay) if relay else {'enabled': False},
        'logging': {'level': 'warn', 'json': False},
    }, indent=1)
