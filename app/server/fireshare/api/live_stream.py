"""Live streaming's routes: the rooms, their VODs, stream keys and private links.

See live_streaming.py for how the pieces fit. Everything here answers 404 while
ENABLE_LIVE_STREAMING is false, which is also what keeps entrypoint.sh from starting
MediaMTX and the live service.

Every account that may stream has a room, /live/<username>, named here by
`room=<username>`. A private room is reached with its link
(/live/<username>?t=<token>). The token is passed on every call here as `t`; the
playlist URL the room hands a viewer carries a signed ticket instead, which is
what MediaMTX checks (mediamtx_auth), so HLS needs no cookies and the token never
reaches MediaMTX's logs.
"""
import os
import secrets
from datetime import datetime
from functools import wraps
from urllib.parse import parse_qs, quote

from flask import current_app, g, jsonify, redirect, request, Response, send_file
from flask_login import current_user

from .. import (db, features, live_clips, live_ladder, live_markers, live_polls, logger, live_emotes, live_streaming as live, moderation,
                remote_storage)
from ..ip_whitelist import get_client_ip
from ..models import LiveBroadcast, LiveChannel, LiveChatMessage, LiveMarker, User
from . import api
from .decorators import admin_required


def _requires_live(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not live.enabled():
            return Response(status=404)
        return f(*args, **kwargs)
    return decorated


def _user():
    return current_user if current_user.is_authenticated else None


def _token():
    return request.args.get('t') or request.headers.get('X-Live-Room-Token')


def _find_room(name):
    """(channel, account, None) for a room the visitor may open, or (None, None, a
    refusal). A room that isn't there and a private one answer alike, so nobody
    can find a private room by trying names: 404 without a link, 403 with a link
    that doesn't open it."""
    ch, host = live.channel_by_username(name)
    if ch is not None and live.room_access(_user(), ch, _token()):
        return ch, host, None
    if _token():
        return None, None, Response(status=403, response='This live room is private.')
    return None, None, Response(status=404, response='There is no live room here.')


def _requires_emotes(f):
    """Where emotes are used: live chat, and the comments under videos."""
    @wraps(f)
    def decorated(*args, **kwargs):
        if not live.enabled() and not moderation.settings()['comments']:
            return Response(status=404)
        return f(*args, **kwargs)
    return decorated


def _requires_room(f):
    """A room's routes: `room` (a username) names it, and only those it is open to
    (live.room_access) get past (_find_room). The channel and its account are in
    g.channel and g.host."""
    @wraps(f)
    def decorated(*args, **kwargs):
        ch, host, refusal = _find_room(request.args.get('room'))
        if refusal is not None:
            return refusal
        g.channel, g.host = ch, host
        return f(*args, **kwargs)
    return decorated


def _requires_room_manager(f):
    """The room's streamer and administrators."""
    @wraps(f)
    def decorated(*args, **kwargs):
        if not live.can_manage_room(_user(), g.channel):
            return Response(status=403)
        return f(*args, **kwargs)
    return decorated


def _requires_streamer(f):
    """An account that may go live, for its own stream key."""
    @wraps(f)
    def decorated(*args, **kwargs):
        user = _user()
        if not live.can_stream(user):
            return Response(status=403)
        g.channel = live.ensure_channel(user)
        return f(*args, **kwargs)
    return decorated


# ---------------------------------------------------------------------------
# MediaMTX's hook
# ---------------------------------------------------------------------------

def _supplied_key(body):
    """The key arrives as the query of the stream name (u7?key=<key>).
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
    uid = live.uid_from_path(path)
    ch = live.channel_of(live.watched_uid(path))
    from_here = body.get('ip') in ('127.0.0.1', '::1')

    if action == 'publish' and live.size_from_path(path):
        # A smaller size of a stream, made by the live service (live_ladder.py).
        supplied = _supplied_key(body)
        if from_here and supplied and secrets.compare_digest(supplied, live.relay_key()):
            return Response(status=204)
        return Response(status=401)

    if action == 'publish':
        supplied = _supplied_key(body)
        owner = ch.user if ch is not None else None
        if (ch is None or not supplied or not secrets.compare_digest(supplied, ch.stream_key)
                or not live.can_stream(owner)):
            logger.warning(f"Live: publish refused from {body.get('ip')} (path={path!r})")
            return Response(status=401)
        if live.stream_limit_reached(path):
            logger.warning(f"Live: publish refused for {owner.username}: "
                           f"the stream limit ({live.settings()['max_streams']}) is reached")
            return Response(status=401)
        logger.info(f"Live: publish accepted for {owner.username} from {body.get('ip')} over {protocol}")
        return Response(status=204)

    # The live service's ffmpeg, packing a stream into the bucket for "Large audience"
    # delivery (live_edge.py) or making a smaller size of it: over RTMP, from this
    # machine, with its key.
    if action == 'read' and protocol == 'rtmp' and uid is not None:
        supplied = _supplied_key(body)
        if from_here and supplied and secrets.compare_digest(supplied, live.relay_key()):
            return Response(status=204)
        return Response(status=401)

    # Viewers watch only over HLS, so a stream can't be pulled from the public
    # RTMP port around nginx, and only with a ticket its room handed out (status()).
    if action == 'read' and protocol == 'hls' and ch is not None:
        ticket = (parse_qs(body.get('query') or '').get('ticket') or [''])[0]
        if ticket and live.check_viewer_ticket(ticket, ch):
            return Response(status=204)
        return Response(status=401)

    return Response(status=401)


# ---------------------------------------------------------------------------
# The rooms
# ---------------------------------------------------------------------------

def _open_broadcast(uid):
    return (LiveBroadcast.query.filter_by(status='live', user_id=uid)
            .order_by(LiveBroadcast.started_at.desc()).first())


def _iso(dt):
    return dt.isoformat() + 'Z' if dt else None


def _channel_game(ch):
    return live.game_json(ch.game, ch.game_meta)


def _browse_closed(user):
    """"Require login to browse" is on and this visitor isn't signed in: they may
    open a public room by its address, but get no lists of rooms or past streams."""
    from .decorators import browse_requires_login
    signed_in = user is not None and getattr(user, 'is_authenticated', False)
    return not signed_in and browse_requires_login()


def _visible_channels(user):
    """The rooms someone may see listed: public ones they may watch, and the
    private ones they run. A private room is reached only with its link, so it
    is listed to no one else. Behind "Require login to browse", none to a visitor
    who isn't signed in."""
    if _browse_closed(user):
        return []
    out = []
    for ch in LiveChannel.query.all():
        host = ch.user
        if host is None or getattr(host, 'disabled', False) or not live.can_stream(host):
            continue
        if ch.access == 'private' and not live.can_manage_room(user, ch):
            continue
        if not live.room_access(user, ch):
            continue
        out.append(ch)
    return out


@api.route('/api/live-stream/streams')
@_requires_live
def list_streams():
    """Who is live now, for /live (the stream browser when more than one is) and
    the sidebar's Live entry. Only rooms the visitor may see are listed."""
    user = _user()
    conf = live.settings()
    mode = live.delivery(conf)
    states = live.paths_state()
    live_now = live.live_paths(states) if states is not None else set()
    watching = live.viewers_by_room(live.hls_sessions() if mode == 'direct' and live_now else [])
    rooms_now = (live.read_now().get('rooms') or {}) if mode == 'bucket' else {}
    streams, channels = [], []
    for ch in _visible_channels(user):
        host = ch.user
        path = live.path_for(ch.user_id)
        b = _open_broadcast(ch.user_id) if path in live_now else None
        if b is not None:
            viewers = (rooms_now.get(str(ch.user_id)) or 0) if mode == 'bucket' else \
                len(watching.get(ch.user_id) or ())
            streams.append({
                'streamer': live.streamer_json(host),
                'title': b.title or '',
                'game': live.game_json(b.game, b.game_meta),
                'started_at': _iso(live.stream_started_at(b)),
                'viewers': viewers,
                'private': ch.access == 'private',
                'poster_url': None,
            })
        else:
            last = (LiveBroadcast.query.filter(LiveBroadcast.user_id == ch.user_id,
                                               LiveBroadcast.status != 'live')
                    .order_by(LiveBroadcast.started_at.desc()).first())
            channels.append({
                'streamer': live.streamer_json(host),
                'title': ch.title or '',
                'game': _channel_game(ch),
                'last_live': _iso(last.ended_at) if last is not None else None,
                'private': ch.access == 'private',
            })
    streams.sort(key=lambda x: -x['viewers'])
    channels.sort(key=lambda x: x['last_live'] or '', reverse=True)
    return jsonify({
        'server_up': states is not None,
        'live': streams,
        'offline': channels,
        'me': ({'username': user.username, 'name': live.display_name(user)}
               if live.can_stream(user) else None),
    })


@api.route('/api/live-stream/status')
@_requires_live
@_requires_room
def live_stream_status():
    """Everything a room's page needs, polled every few seconds."""
    conf = live.settings()
    ch, host = g.channel, g.host
    user = _user()
    role = live.role_for(user, ch)
    manage = role in ('host', 'admin')
    out = {
        'enabled': True,
        'access': True,
        'private': ch.access == 'private',
        'streamer': live.streamer_json(host),
        'role': role if user else None,
        'can_moderate': role in live.MODERATOR_ROLES,
        'can_manage': manage,
        'is_host': role == 'host',
        'is_admin': bool(user is not None and user.admin),
        # False with ENABLE_LIVE_VODS=false: the room hides its "save" switch.
        'vods_allowed': live.vods_allowed(),
    }
    if manage:
        out['clips_by'] = live_clips.clips_by(ch)
        # False with ENABLE_LIVE_CLIPS=false: the room hides "Who can clip".
        out['clips_allowed'] = features.enabled('live_clips')
    if manage and ch.access == 'private':
        # The streamer and administrators get in without the link, so the page
        # needs it to give them one to share.
        out['room_token'] = ch.room_token

    path = live.path_for(ch.user_id)
    mtx = live.path_state(path)
    b = _open_broadcast(ch.user_id)
    is_live = bool(mtx and mtx['ready']) and b is not None
    delivery = live.delivery(conf)
    viewers = total = 0
    if is_live:
        if delivery == 'bucket':
            now = live.read_now()
            viewers = (now.get('rooms') or {}).get(str(ch.user_id)) or 0
            total = now.get('viewers') or 0
        else:
            watching = live.viewers_by_room(live.hls_sessions())
            viewers = len(watching.get(ch.user_id) or ())
            total = sum(len(v) for v in watching.values())
    out.update({
        'server_up': mtx is not None,
        'live': is_live,
        'viewers': viewers,
        'delivery': delivery,
        # From the bucket, a few hundred viewers polling every 5 s would be most of
        # this server's work; the chat socket carries the counts in between.
        'poll_ms': 15000 if delivery == 'bucket' else 5000,
        'chat_enabled': conf['chat_enabled'],
        'title': (b.title if is_live else ch.title) or '',
        'game': (b.game if is_live else ch.game) or '',
        'game_info': live.game_json(b.game, b.game_meta) if is_live else _channel_game(ch),
    })
    if is_live:
        # 'yes', 'signin' or null: whether this visitor gets the Clip button.
        out['clip'] = live_clips.may_clip(user, ch, b)
        # Whether they get the flag that marks a moment.
        out['can_mark'] = live_markers.may_mark(role, b)
        out['broadcast'] = {
            'id': b.id,
            'started_at': _iso(live.stream_started_at(b)),
            'save': b.save,
            'emoji_only': b.emoji_only,
            'slow_mode': b.slow_mode,
            'guests_can_chat': b.guests_can_chat,
            'peak_viewers': b.peak_viewers,
            'views': b.views,
            'tracks': mtx.get('tracks') or [],
        }
        if manage and b.recording_stopped_at is not None:
            # There is no storage left: how many seconds of the stream were kept.
            out['broadcast']['recorded_seconds'] = live.stream_recorded_seconds(b)
        # The viewer limit counts everyone watching any room, this viewer included
        # once they are in. Their page sends back the ticket it plays with, so the
        # poll of someone already watching isn't refused the room they fill.
        held = request.args.get('ticket')
        watching = bool(held) and live.check_viewer_ticket(held, ch)
        if live.room_full(total, role, conf, watching=watching):
            # No playlist, so no way in: the page says the room is full and keeps
            # asking, so the viewer gets in when someone leaves.
            out['full'] = True
            out['max_viewers'] = conf['max_viewers']
        else:
            ticket = quote(live.viewer_ticket(ch))
            if delivery == 'bucket':
                out['playlist'] = f'/_edge/{live.stream_name_for(ch.user_id)}/index.m3u8?ticket={ticket}'
            else:
                out['playlist'] = f'/_stream/{path}/index.m3u8?ticket={ticket}'
            out['qualities'] = _qualities(ch.user_id, conf, mtx.get('height'))
    else:
        saved = live.save_next(ch)
        out['next'] = {
            'save': conf['save_vods'] if saved is None else saved,
            'emoji_only': conf['emoji_only'],
            'slow_mode': conf['slow_mode'],
            'guests_can_chat': live.guests_can_chat(ch, conf),
        }
    if manage:
        out['stats'] = {'inbound_bytes': (mtx or {}).get('inbound_bytes') or 0}
        # Whether going live posts to Discord (Settings > Live streaming), so Stream
        # setup can say a private room won't be.
        from ..live_announce import discord_webhook
        from .helpers import load_config
        try:
            webhook = discord_webhook(load_config())
        except (OSError, ValueError):
            webhook = ''
        out['announces'] = bool(conf.get('announce_discord') and webhook)
    return jsonify(out)


def _qualities(uid, conf, source_height):
    """What the player's quality menu lists besides the stream itself, or None when no
    smaller size is offered. `available`: False at the server's limit, unless the size is
    being made for this room already."""
    heights = live_ladder.offered(conf, source_height)
    if not heights:
        return None
    now = live.read_now()
    made = (now.get('sizes') or {}).get(str(uid)) or []
    return [{'height': h, 'bitrate': live_ladder.BITRATES[h],
             'available': h in made or not now.get('sizes_full')} for h in heights]


@api.route('/api/live-stream/quality', methods=['POST'])
@_requires_live
@_requires_room
def ask_for_quality():
    """A viewer picked a smaller size, which is made only once someone wants it:
    {state: ready, starting, full, failed or off}, with its playlist when ready. The page
    asks again every second until it is."""
    body = request.get_json(silent=True) or {}
    ch = g.channel
    # Only someone the room let in, which a full one doesn't.
    if not live.check_viewer_ticket(str(body.get('ticket') or ''), ch):
        return Response(status=403)
    height = body.get('height')
    conf = live.settings()
    if height not in live_ladder.offered(conf):
        return jsonify({'state': 'off'})
    state = live_ladder.ask_service(ch.user_id, height) or 'failed'
    out = {'state': state}
    if state == 'ready':
        out['playlist'] = (f'/_edge/{live.size_name(ch.user_id, height)}/index.m3u8'
                           if live.delivery(conf) == 'bucket' else
                           f'/_stream/{live.size_path(ch.user_id, height)}/index.m3u8')
    return jsonify(out)


def _library_game_named(name):
    """The library's one game with exactly this name, ignoring case, or None (also
    when two share it). Lets a name typed by hand still bring the game's artwork."""
    from ..models import GameMetadata
    if not name:
        return None
    games = GameMetadata.query.filter(db.func.lower(GameMetadata.name) == name.lower()).limit(2).all()
    return games[0] if len(games) == 1 else None


def _pick_game(body):
    """(name, game row) for a room's game from the request: `game` is the name as
    typed; `game_id`, a SteamGridDB id picked from the search, brings the game's
    artwork, adding it to the library first if it isn't there. A name typed by hand
    that matches a game in the library gets that game's artwork. With no SteamGridDB
    key, or when SteamGridDB can't be reached, the name alone is kept."""
    name = str(body.get('game') or '').strip()[:256] or None
    if not name:
        return None, None
    try:
        sgid = int(body.get('game_id')) if body.get('game_id') else None
    except (TypeError, ValueError):
        sgid = None
    if not sgid:
        game = _library_game_named(name)
        # Matched by name: show it as the library spells it.
        return (game.name if game else name), game
    from .game import ensure_game
    from ..models import GameMetadata
    from .. import permissions as P
    user = _user()
    if not (user.admin or any(user.can(p) for p in (P.MANAGE_GAMES, P.UPLOAD, P.EDIT_OWN, P.EDIT_ANY))):
        # Adding a game to the library takes what POST /api/games asks for; without
        # it, a game already there is linked and any other keeps only its name.
        return name, GameMetadata.query.filter_by(steamgriddb_id=sgid).first() or _library_game_named(name)
    try:
        game, status, error, _ = ensure_game(sgid, name)
    except Exception as e:
        db.session.rollback()
        game, error = None, str(e)
    if game is None:
        logger.info(f"Live: kept the game {name!r} without artwork: {error}")
        game = _library_game_named(name)
    return name, game


@api.route('/api/live-stream/room', methods=['PUT'])
@_requires_live
@_requires_room
@_requires_room_manager
def update_room():
    """The room's title and game, whether this stream (or, offline, the next) is
    kept as a VOD, who may watch (public or private), who may clip it, and whether guests
    may chat. Live, title and game
    change the stream on now; offline, the next one."""
    ch = g.channel
    body = request.get_json(silent=True) or {}
    b = _open_broadcast(ch.user_id)
    if 'game' in body:
        game_name, game = _pick_game(body)
    if b is not None:
        if 'title' in body:
            b.title = str(body['title'] or '').strip()[:256] or None
        if 'game' in body:
            b.game, b.game_id = game_name, game.id if game is not None else None
        if 'save' in body:
            b.save = bool(body['save']) and live.vods_allowed()
    elif 'save' in body and live.vods_allowed():
        ch.save_next = bool(body['save'])
    if 'guests_can_chat' in body:
        # The room's own choice from now on, and the stream on now's, which the
        # live service passes to the chat on its next look.
        ch.guests_can_chat = bool(body['guests_can_chat'])
        if b is not None:
            b.guests_can_chat = ch.guests_can_chat
    # The room keeps the title and game for its next stream either way.
    if 'title' in body:
        ch.title = str(body['title'] or '').strip()[:256] or None
    if 'game' in body:
        ch.game, ch.game_id = game_name, game.id if game is not None else None
    if body.get('clips_by') in live_clips.CLIPS_BY:
        ch.clips_by = body['clips_by']
    revoke = False
    if body.get('access') in ('public', 'private') and body['access'] != ch.access:
        ch.access = body['access']
        revoke = True
    db.session.commit()
    if revoke:
        # Viewers let in under the old rule must come back through the new one.
        live.revoke_viewers(ch)
    return Response(status=204)


@api.route('/api/live-stream/room/link')
@_requires_live
@_requires_room
@_requires_room_manager
def get_room_link():
    return jsonify({'token': g.channel.room_token})


@api.route('/api/live-stream/room/link', methods=['POST'])
@_requires_live
@_requires_room
@_requires_room_manager
def regenerate_room_link():
    ch = g.channel
    token = live.regenerate_room_token(ch)
    # Viewers on the old link stop now, not when they next reload.
    if ch.access == 'private':
        live.kick_hls_sessions(live.path_for(ch.user_id))
    return jsonify({'token': token})


@api.route('/api/live-stream/chat-ticket', methods=['POST'])
@_requires_live
@_requires_room
def chat_ticket():
    """A short-lived ticket the browser hands the chat server when it connects.
    Signed-in accounts chat under their name; anyone else gives a nickname,
    which may not be one an account here already uses."""
    ch = g.channel
    user = _user()
    ip = get_client_ip()
    room = {'ch': ch.user_id, 'v': ch.ticket_version}
    if user is not None:
        identity = {**room, 'uid': user.id, 'name': live.display_name(user)[:64],
                    'role': live.role_for(user, ch), 'ip': ip}
    else:
        body = request.get_json(silent=True) or {}
        raw = body.get('name')
        if raw is None:
            # Read-only: a guest who hasn't picked a nickname yet can watch the chat.
            identity = {**room, 'uid': None, 'name': '~', 'role': 'guest', 'ip': ip, 'read_only': True}
        else:
            try:
                name = moderation.guest_name(raw)
            except moderation.NameRefused as e:
                return Response(status=e.status, response=str(e))
            identity = {**room, 'uid': None, 'name': name, 'role': 'guest', 'ip': ip}
    return jsonify({'ticket': live.chat_ticket(identity), 'path': '/_chat/'})


# ---------------------------------------------------------------------------
# VODs
# ---------------------------------------------------------------------------

def _vod_or_404(broadcast_id):
    b = db.session.get(LiveBroadcast, broadcast_id)
    if b is None or b.status != 'ready':
        return None
    return b


def _requires_vod(f):
    """A VOD's routes: anyone its room is open to, with the room's link for a
    private one. A VOD whose account is gone (or from before rooms had accounts)
    is for administrators only. The VOD is in g.vod and its room in g.channel."""
    @wraps(f)
    def decorated(broadcast_id, *args, **kwargs):
        b = _vod_or_404(broadcast_id)
        if b is None:
            return Response(status=404)
        ch = live.channel_of(b.user_id)
        if not live.room_access(_user(), ch, _token()):
            return Response(status=403, response='This live room is private.')
        g.vod, g.channel = b, ch
        return f(broadcast_id, *args, **kwargs)
    return decorated


def _room_query(ch):
    """?t=<token> for the media links of a VOD in a private room, when the visitor
    came with that room's link. Only ever on that room's own VODs: a link that is
    copied or shared must not carry another room's private link with it, nor any
    token onto a public room's."""
    token = _token()
    return f'?t={quote(token)}' if live.opens_private_room(ch, token) else ''


def _vod_with_urls(b, ch):
    """A VOD as the API gives it. `ch` is its room, or None when its account is gone."""
    out = live.vod_json(b)
    q = _room_query(ch)
    out['video_url'] = f'/api/live-stream/vods/{b.id}/video{q}'
    out['poster_url'] = f'/api/live-stream/vods/{b.id}/poster{q}'
    out['chat_count'] = LiveChatMessage.query.filter_by(broadcast_id=b.id, deleted=False).count()
    out['can_manage'] = live.can_manage_vod(_user(), b)
    return out


@api.route('/api/live-stream/vods')
@_requires_live
def list_vods():
    """A room's VODs (room=<username>), or with no room the latest from every
    room the visitor may see listed, for /live while nobody is live. Behind
    "Require login to browse", a visitor who isn't signed in gets none of a public
    room's: they came for the stream, and the list is browsing. Its private link
    lists them, as it always has."""
    name = request.args.get('room')
    if name:
        ch, _, refusal = _find_room(name)
        if refusal is not None:
            return refusal
        if ch.access != 'private' and _browse_closed(_user()) and not live.can_manage_room(_user(), ch):
            return jsonify({'vods': [], 'processing': 0})
        rooms, limit = {ch.user_id: ch}, 200
    else:
        rooms, limit = {c.user_id: c for c in _visible_channels(_user())}, 60
    uids = list(rooms)
    vods = (LiveBroadcast.query.filter(LiveBroadcast.status == 'ready', LiveBroadcast.user_id.in_(uids))
            .order_by(LiveBroadcast.started_at.desc()).limit(limit).all())
    pending = LiveBroadcast.query.filter(LiveBroadcast.status == 'processing',
                                         LiveBroadcast.user_id.in_(uids)).count()
    return jsonify({'vods': [_vod_with_urls(b, rooms.get(b.user_id)) for b in vods], 'processing': pending})


@api.route('/api/live-stream/vods/<broadcast_id>')
@_requires_live
@_requires_vod
def get_vod(broadcast_id):
    b, ch = g.vod, g.channel
    user = _user()
    out = _vod_with_urls(b, ch)
    out['can_manage'] = live.can_manage_vod(user, b)
    out['private'] = ch is not None and ch.access == 'private'
    out['clip'] = live_clips.may_clip(user, ch)
    out['is_mine'] = user is not None and b.user_id == user.id
    out['markers'] = [live_markers.as_json(m) for m in live_markers.of(b.id)]
    out['polls'] = live_polls.replay(b.id)
    if out['clip'] == 'yes':
        # For the size a clip of it will have.
        out['file_size'] = b.file_size
    if out['can_manage'] and ch is not None and ch.access == 'private':
        out['room_token'] = ch.room_token
    return jsonify(out)


@api.route('/api/live-stream/vods/<broadcast_id>/chat')
@_requires_live
@_requires_vod
def get_vod_chat(broadcast_id):
    """The chat as it was sent, by how far into the stream each message came."""
    rows = (LiveChatMessage.query.filter_by(broadcast_id=g.vod.id, deleted=False)
            .order_by(LiveChatMessage.offset_ms, LiveChatMessage.id).all())
    avatars = live.avatars_for(m.user_id for m in rows)
    return jsonify([{'id': m.id, 'at': m.offset_ms, 'name': m.name, 'role': m.role, 'text': m.text,
                     'avatar': avatars.get(m.user_id)} for m in rows])


# ---------------------------------------------------------------------------
# Markers: moments of a stream, on its VOD's seek bar
# ---------------------------------------------------------------------------

@api.route('/api/live-stream/markers', methods=['POST'])
@_requires_live
@_requires_room
def mark_live():
    """Mark the moment on the caller's screen in the stream that is on: {at, behind} as
    for a capture (api/clips.py), and an optional label."""
    from .clips import _moment
    ch, user = g.channel, _user()
    b = _open_broadcast(ch.user_id)
    if not live_markers.may_mark(live.role_for(user, ch), b):
        return Response(status=403, response='Only the streamer and moderators can mark a moment, in a stream '
                                             'that is being saved.')
    body = request.get_json(silent=True)
    body = body if isinstance(body, dict) else {}
    offset = (_moment(body) - b.started_at).total_seconds() * 1000 - (b.gap_ms or 0)
    try:
        m = live_markers.add(b, offset, body.get('label'), user.id)
    except live_markers.MarkerError as e:
        return Response(status=409, response=str(e))
    return jsonify(live_markers.as_json(m)), 201


@api.route('/api/live-stream/vods/<broadcast_id>/markers', methods=['POST'])
@_requires_live
@_requires_vod
def mark_vod(broadcast_id):
    """Add a marker to a saved stream: {at: seconds, label}."""
    if not live.can_manage_vod(_user(), g.vod):
        return Response(status=403)
    body = request.get_json(silent=True)
    try:
        at = float(body['at'])
        if not 0 <= at <= (g.vod.duration or 0) + 1:
            raise ValueError
    except (TypeError, KeyError, ValueError):
        return Response(status=400, response="That moment isn't in the stream.")
    try:
        m = live_markers.add(g.vod, at * 1000, body.get('label'), _user().id)
    except live_markers.MarkerError as e:
        return Response(status=409, response=str(e))
    return jsonify(live_markers.as_json(m)), 201


@api.route('/api/live-stream/markers/<int:marker_id>', methods=['PUT', 'DELETE'])
@_requires_live
def change_marker(marker_id):
    """Rename a marker ({label}, blank for none) or remove it."""
    m = db.session.get(LiveMarker, marker_id)
    if m is None:
        return Response(status=404)
    if not live_markers.may_change(_user(), m):
        return Response(status=403)
    if request.method == 'DELETE':
        db.session.delete(m)
        db.session.commit()
        return Response(status=204)
    body = request.get_json(silent=True)
    if not isinstance(body, dict) or 'label' not in body:
        return Response(status=400)
    m.label = live_markers.clean_label(body['label'])
    db.session.commit()
    return jsonify(live_markers.as_json(m))


@api.route('/api/live-stream/emotes')
@_requires_emotes
def get_emotes():
    """Chat's emotes: each one's code and BetterTTV id (live_emotes.py)."""
    resp = jsonify(live_emotes.as_json())
    # Short: the list changes with an upgrade, and should show soon after one.
    resp.headers['Cache-Control'] = 'public, max-age=300'
    return resp


@api.route('/api/live-stream/emotes/<emote_id>/<size>')
@_requires_emotes
def emote_image(emote_id, size):
    """An emote's image, fetched from BetterTTV the first time anyone asks for it
    and kept, so viewers' browsers never reach BetterTTV. Only the emotes in
    live_emotes.py: this is no open proxy."""
    if emote_id not in live_emotes.IDS or size not in live_emotes.SIZES:
        return Response(status=404)
    path = live_emotes.fetch(emote_id, size)
    if path is None:
        # Not for long: the server tries BetterTTV again after RETRY_SECONDS.
        return Response(status=502, headers={'Cache-Control': 'public, max-age=60'})
    if current_app.config.get('ENVIRONMENT') == 'production':
        # nginx sends the file (prod.conf, /_internal/live-emotes/), with its own
        # headers: through the /api/ proxy, an animated emote outgrows its buffers
        # and nginx logs a warning for every one.
        resp = Response(status=200)
        resp.headers['X-Accel-Redirect'] = f'/_internal/live-emotes/{path.name}'
        return resp
    resp = send_file(path, mimetype='image/webp', conditional=True)
    resp.headers['Cache-Control'] = 'public, max-age=31536000, immutable'
    resp.headers['X-Content-Type-Options'] = 'nosniff'
    return resp


@api.route('/api/live-stream/emotes/cache')
@_requires_live
@admin_required
def emote_cache():
    """How many emote images the server has, and whether a download is running."""
    return jsonify(live_emotes.cache_state())


@api.route('/api/live-stream/emotes/download', methods=['POST'])
@_requires_live
@admin_required
def download_emotes():
    """Fetch every emote image the server doesn't have yet, in the background, so
    none waits on BetterTTV the first time it's shown."""
    live_emotes.start_download(current_app._get_current_object())
    return jsonify(live_emotes.cache_state())


@api.route('/api/live-stream/vods/<broadcast_id>/video')
@_requires_live
@_requires_vod
def vod_video(broadcast_id):
    b = g.vod
    # A player's first request starts at byte 0; seeks ask for later ranges. The clip
    # dialog's (?for=clip) belong to a view already counted.
    rng = request.headers.get('Range', '')
    if (not rng or rng.startswith('bytes=0-')) and request.args.get('for') != 'clip':
        b.views = (b.views or 0) + 1
        db.session.commit()
    path = remote_storage.vod_local_path(b.id)
    if not path.is_file():
        url = remote_storage.vod_redirect(b)
        if url:
            return redirect(url, code=302)
        return Response(status=404)
    if current_app.config.get('ENVIRONMENT') == 'production':
        # nginx sends the file (prod.conf, /_internal/live-vods/), with ranges and
        # sendfile, rather than a gunicorn thread per viewer.
        resp = Response(status=200)
        resp.headers['X-Accel-Redirect'] = f'/_internal/live-vods/{b.id}/{live.VOD_FILE}'
        resp.headers['Content-Type'] = 'video/mp4'
        return resp
    return send_file(path, mimetype='video/mp4', conditional=True)


@api.route('/api/live-stream/vods/<broadcast_id>/poster')
@_requires_live
@_requires_vod
def vod_poster(broadcast_id):
    path = live.vod_dir(g.vod.id) / live.POSTER_FILE
    if not path.is_file():
        return Response(status=404)
    resp = send_file(path, mimetype='image/jpeg', conditional=True)
    resp.headers['Cache-Control'] = 'private, max-age=3600'
    return resp


@api.route('/api/live-stream/vods/<broadcast_id>', methods=['PUT'])
@_requires_live
def update_vod(broadcast_id):
    b = _vod_or_404(broadcast_id)
    if b is None:
        return Response(status=404)
    if not live.can_manage_vod(_user(), b):
        return Response(status=403)
    body = request.get_json(silent=True) or {}
    if 'title' in body:
        b.title = str(body['title'] or '').strip()[:256] or None
    if 'game' in body:
        b.game, game = _pick_game(body)
        b.game_id = game.id if game is not None else None
    db.session.commit()
    return jsonify(live.vod_json(b))


@api.route('/api/live-stream/vods/<broadcast_id>', methods=['DELETE'])
@_requires_live
def delete_vod(broadcast_id):
    b = db.session.get(LiveBroadcast, broadcast_id)
    if b is None or b.status == 'live':
        return Response(status=404)
    if not live.can_manage_vod(_user(), b):
        return Response(status=403)
    if b.status == 'processing':
        # The live service is making it into a VOD right now; deleting it under
        # that would leave its files behind.
        return Response(status=409, response='This stream is still being saved. Try again once it is ready.')
    live.delete_broadcast(b)
    logger.info(f"Live: {current_user.username} deleted the VOD of broadcast {broadcast_id}")
    return Response(status=204)


# ---------------------------------------------------------------------------
# Who may moderate and stream
# ---------------------------------------------------------------------------

@api.route('/api/live-stream/moderators')
@_requires_live
@admin_required
def list_moderators():
    """Accounts that may moderate the chat: administrators and holders of the
    moderate_live_chat permission (granted under Settings > Users)."""
    out = []
    for u in User.query.order_by(User.username).all():
        if getattr(u, 'disabled', False):
            continue
        if u.admin or u.can('moderate_live_chat'):
            out.append({'username': u.username, 'name': live.display_name(u), 'admin': bool(u.admin)})
    return jsonify(out)


@api.route('/api/live-stream/streamers')
@_requires_live
@admin_required
def list_streamers():
    """Accounts that may go live: administrators and holders of the live_stream
    permission (granted under Settings > Users)."""
    out = []
    for u in User.query.order_by(User.username).all():
        if live.can_stream(u):
            out.append({'username': u.username, 'name': live.display_name(u), 'admin': bool(u.admin)})
    return jsonify(out)


# ---------------------------------------------------------------------------
# Your own stream key
# ---------------------------------------------------------------------------

def _key_payload(ch):
    host = request.host.rsplit(':', 1)[0] if not request.host.startswith('[') else request.host.split(']')[0] + ']'
    return {
        # The room this key streams to (/live/<username>).
        'room': ch.user.username if ch.user else None,
        'stream_key': ch.stream_key,
        'obs_server': live.ingest_url(host),
        # LIVE_INGEST_URL is set: the page doesn't name port 1935.
        'custom_server': bool(os.getenv('LIVE_INGEST_URL', '').strip()),
        'obs_stream_key': f'{live.stream_name_for(ch.user_id)}?key={ch.stream_key}',
        # Whether "Large audience" delivery can be chosen: it needs the bucket.
        'bucket_available': remote_storage.enabled(),
        # Whether smaller sizes are made on a graphics card, for "Offer lower qualities".
        'sizes_on_gpu': live_ladder.wants_gpu(current_app),
    }


@api.route('/api/live-stream/key')
@_requires_live
@_requires_streamer
def get_live_stream_key():
    """The signed-in account's own stream key and OBS settings."""
    return jsonify(_key_payload(g.channel))


@api.route('/api/live-stream/key', methods=['POST'])
@_requires_live
@_requires_streamer
def regenerate_live_stream_key():
    live.regenerate_stream_key(g.channel)
    # Whoever is streaming with the old key is disconnected now.
    live.kick_publisher(live.path_for(g.channel.user_id))
    return jsonify(_key_payload(g.channel))


@api.route('/api/live-stream/bucket-check', methods=['POST'])
@_requires_live
@admin_required
def bucket_check():
    """For "Large audience" delivery: put a small object in the bucket and hand
    back a short link to it. Settings fetches it from the browser, which shows
    whether the bucket lets this site's pages read from it (CORS), as the player
    must."""
    from ..live_edge import key_root
    if not remote_storage.enabled():
        return jsonify({'error': 'S3 storage is not set up (S3_BUCKET).'}), 400
    key = f'{key_root(current_app)}/check.txt'
    try:
        remote_storage._client().put_object(
            Bucket=current_app.config['S3_BUCKET'], Key=key, Body=b'fireshare-live-ok',
            ContentType='text/plain', CacheControl='no-store')
    except Exception as e:
        logger.warning(f"Live: the bucket check could not write to the bucket: {e}")
        return jsonify({'error': 'Fireshare could not write to the bucket. Check the S3 settings and its permissions.'}), 502
    return jsonify({'url': remote_storage.presigned_url(key, ttl=300), 'expect': 'fireshare-live-ok'})
