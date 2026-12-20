"""Live streaming's routes: the room, its VODs, the stream key and the room link.

See live_streaming.py for how the pieces fit. Everything here answers 404 unless
ENABLE_LIVE_STREAMING is true, which is also what makes entrypoint.sh start
MediaMTX and the live service.

A private room is reached with its link (/live?t=<token>). The token is passed on
every call here as `t`; the playlist URL the room hands a viewer carries a signed
ticket instead, which is what MediaMTX checks (mediamtx_auth), so HLS needs no
cookies and the token never reaches MediaMTX's logs.
"""
import os
import secrets
from datetime import datetime
from functools import wraps
from urllib.parse import parse_qs, quote

from flask import current_app, jsonify, redirect, request, Response, send_file
from flask_login import current_user

from .. import db, logger, live_streaming as live, remote_storage
from ..ip_whitelist import get_client_ip
from ..models import LiveBroadcast, LiveChatMessage, LiveChatRestriction, User
from . import api
from .decorators import strict_admin_required, admin_required, demo_restrict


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


def _requires_room(f):
    """The room and its VODs: anyone the room is open to (live.room_access)."""
    @wraps(f)
    def decorated(*args, **kwargs):
        if not live.room_access(_user(), _token()):
            return Response(status=403, response='This live room is private.')
        return f(*args, **kwargs)
    return decorated


def _requires_vod_manager(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not live.can_manage_vods(_user()):
            return Response(status=403)
        return f(*args, **kwargs)
    return decorated


def _requires_streamer(f):
    """The streamer and administrators: the room's title, game and saving."""
    return _requires_vod_manager(f)


# ---------------------------------------------------------------------------
# MediaMTX's hook
# ---------------------------------------------------------------------------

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
        if path == live.STREAM_PATH and supplied and secrets.compare_digest(supplied, live.stream_key()):
            logger.info(f"Live: publish accepted from {body.get('ip')} over {protocol}")
            return Response(status=204)
        logger.warning(f"Live: publish refused from {body.get('ip')} (path={path!r})")
        return Response(status=401)

    # The live service's ffmpeg, packing the stream into the bucket for "Large
    # audience" delivery (live_edge.py): over RTMP, from this machine, with its key.
    if action == 'read' and protocol == 'rtmp' and path == live.STREAM_PATH:
        supplied = _supplied_key(body)
        if (body.get('ip') in ('127.0.0.1', '::1') and supplied
                and secrets.compare_digest(supplied, live.relay_key())):
            return Response(status=204)
        return Response(status=401)

    # Viewers watch only over HLS, so the stream can't be pulled from the public
    # RTMP port around nginx, and only with a ticket the room handed out (status()).
    if action == 'read' and protocol == 'hls' and path == live.STREAM_PATH:
        ticket = (parse_qs(body.get('query') or '').get('ticket') or [''])[0]
        if ticket and live.check_viewer_ticket(ticket):
            return Response(status=204)
        return Response(status=401)

    return Response(status=401)


# ---------------------------------------------------------------------------
# The room
# ---------------------------------------------------------------------------

def _open_broadcast():
    return LiveBroadcast.query.filter_by(status='live').order_by(LiveBroadcast.started_at.desc()).first()


def _iso(dt):
    return dt.isoformat() + 'Z' if dt else None


def _streamer_json(conf):
    host = live.streamer(conf)
    if host is None:
        return None
    return {'username': host.username, 'name': live.display_name(host)}


@api.route('/api/live-stream/status')
@_requires_live
def live_stream_status():
    """Everything the room page needs, polled every few seconds."""
    conf = live.settings()
    user = _user()
    role = live.role_for(user, conf)
    access = live.room_access(user, _token(), conf)
    out = {
        'enabled': True,
        'access': access,
        'private': conf['access'] == 'private',
        'streamer': _streamer_json(conf),
        'role': role if user else None,
        'can_moderate': role in live.MODERATOR_ROLES,
        'can_manage': role in ('host', 'admin'),
        # False with ENABLE_LIVE_VODS=false: the room hides its "save" switch.
        'vods_allowed': live.vods_allowed(),
    }
    if role in ('host', 'admin') and conf['access'] == 'private':
        # The streamer and administrators get in without the link, so the page
        # needs it to give them one to share.
        out['room_token'] = live.room_token()
    if not access:
        return jsonify(out)

    mtx = live.path_state()
    b = _open_broadcast()
    is_live = bool(mtx and mtx['ready']) and b is not None
    delivery = live.delivery(conf)
    if delivery == 'bucket':
        viewers = (live.read_now().get('viewers') or 0) if is_live else 0
    else:
        viewers = len(live.hls_sessions()) if is_live else 0
    out.update({
        'server_up': mtx is not None,
        'live': is_live,
        'viewers': viewers,
        'delivery': delivery,
        # From the bucket, a few hundred viewers polling every 5 s would be most of
        # this server's work; the chat socket carries the counts in between.
        'poll_ms': 15000 if delivery == 'bucket' else 5000,
        'chat_enabled': conf['chat_enabled'],
        'title': (b.title if is_live else conf['title']) or '',
        'game': (b.game if is_live else conf['game']) or '',
    })
    if is_live:
        out['broadcast'] = {
            'id': b.id,
            'started_at': _iso(b.started_at),
            'save': b.save,
            'emoji_only': b.emoji_only,
            'slow_mode': b.slow_mode,
            'guests_can_chat': b.guests_can_chat,
            'peak_viewers': b.peak_viewers,
            'views': b.views,
            'tracks': mtx.get('tracks') or [],
        }
        if live.room_full(viewers, role, conf):
            # No playlist, so no way in: the page says the room is full and keeps
            # asking, so the viewer gets in when someone leaves.
            out['full'] = True
            out['max_viewers'] = conf['max_viewers']
        else:
            ticket = quote(live.viewer_ticket())
            if delivery == 'bucket':
                out['playlist'] = f'/_edge/index.m3u8?ticket={ticket}'
            else:
                out['playlist'] = f'/_stream/{live.STREAM_PATH}/index.m3u8?ticket={ticket}'
    else:
        saved = live.save_next()
        out['next'] = {
            'save': conf['save_vods'] if saved is None else saved,
            'emoji_only': conf['emoji_only'],
            'slow_mode': conf['slow_mode'],
            'guests_can_chat': conf['guests_can_chat'],
        }
    if role in ('host', 'admin'):
        out['stats'] = {'inbound_bytes': (mtx or {}).get('inbound_bytes') or 0}
    return jsonify(out)


@api.route('/api/live-stream/room', methods=['PUT'])
@_requires_live
@_requires_streamer
@demo_restrict
def update_room():
    """The room's title and game, and whether this stream (or, offline, the next)
    is kept as a VOD. Live, they change the stream on now; offline, the next one."""
    body = request.get_json(silent=True) or {}
    b = _open_broadcast()
    if b is not None:
        if 'title' in body:
            b.title = str(body['title'] or '').strip()[:256] or None
        if 'game' in body:
            b.game = str(body['game'] or '').strip()[:256] or None
        if 'save' in body:
            b.save = bool(body['save']) and live.vods_allowed()
        db.session.commit()
    else:
        if 'save' in body and live.vods_allowed():
            live.set_save_next(bool(body['save']))
    if b is None and ('title' in body or 'game' in body):
        from .setup import _read_config, _write_config
        # The file as stored, not load_config's view of it, which has the values
        # environment variables lock filled in.
        config = _read_config()
        section = config.setdefault('live_streaming', {})
        for k in ('title', 'game'):
            if k in body:
                section[k] = str(body[k] or '').strip()[:256]
        _write_config(config)
    return Response(status=204)


@api.route('/api/live-stream/chat-ticket', methods=['POST'])
@_requires_live
@_requires_room
def chat_ticket():
    """A short-lived ticket the browser hands the chat server when it connects.
    Signed-in accounts chat under their name; anyone else gives a nickname,
    which may not be one an account here already uses."""
    conf = live.settings()
    user = _user()
    ip = get_client_ip()
    if user is not None:
        identity = {'uid': user.id, 'name': live.display_name(user)[:64],
                    'role': live.role_for(user, conf), 'ip': ip}
    else:
        body = request.get_json(silent=True) or {}
        raw = body.get('name')
        if raw is None:
            # Read-only: a guest who hasn't picked a nickname yet can watch the chat.
            identity = {'uid': None, 'name': '~', 'role': 'guest', 'ip': ip, 'read_only': True}
        else:
            name = live.clean_guest_name(raw)
            if not name:
                return Response(status=400, response='Use 1-24 letters, digits, spaces, dots, dashes or underscores.')
            # Nor an account's display name, which is what the chat shows for it.
            taken = User.query.filter(db.or_(db.func.lower(User.username) == name.lower(),
                                             db.func.lower(User.display_name) == name.lower())).first()
            if taken is not None:
                return Response(status=409, response='That name belongs to an account here. Pick another, or sign in.')
            identity = {'uid': None, 'name': name, 'role': 'guest', 'ip': ip}
    return jsonify({'ticket': live.chat_ticket(identity), 'path': '/_chat/'})


# ---------------------------------------------------------------------------
# VODs
# ---------------------------------------------------------------------------

def _vod_or_404(broadcast_id):
    b = db.session.get(LiveBroadcast, broadcast_id)
    if b is None or b.status != 'ready':
        return None
    return b


def _room_query():
    token = _token()
    return f'?t={quote(token)}' if token else ''


def _vod_with_urls(b):
    out = live.vod_json(b)
    q = _room_query()
    out['video_url'] = f'/api/live-stream/vods/{b.id}/video{q}'
    out['poster_url'] = f'/api/live-stream/vods/{b.id}/poster{q}'
    out['chat_count'] = LiveChatMessage.query.filter_by(broadcast_id=b.id, deleted=False).count()
    return out


@api.route('/api/live-stream/vods')
@_requires_live
@_requires_room
def list_vods():
    vods = (LiveBroadcast.query.filter_by(status='ready')
            .order_by(LiveBroadcast.started_at.desc()).limit(200).all())
    pending = LiveBroadcast.query.filter_by(status='processing').count()
    return jsonify({'vods': [_vod_with_urls(b) for b in vods], 'processing': pending})


@api.route('/api/live-stream/vods/<broadcast_id>')
@_requires_live
@_requires_room
def get_vod(broadcast_id):
    b = _vod_or_404(broadcast_id)
    if b is None:
        return Response(status=404)
    conf = live.settings()
    out = _vod_with_urls(b)
    out['streamer'] = _streamer_json(conf)
    out['can_manage'] = live.can_manage_vods(_user(), conf)
    if out['can_manage'] and conf['access'] == 'private':
        out['room_token'] = live.room_token()
    return jsonify(out)


@api.route('/api/live-stream/vods/<broadcast_id>/chat')
@_requires_live
@_requires_room
def get_vod_chat(broadcast_id):
    """The chat as it was sent, by how far into the stream each message came."""
    b = _vod_or_404(broadcast_id)
    if b is None:
        return Response(status=404)
    rows = (LiveChatMessage.query.filter_by(broadcast_id=b.id, deleted=False)
            .order_by(LiveChatMessage.offset_ms, LiveChatMessage.id).all())
    return jsonify([{'id': m.id, 'at': m.offset_ms, 'name': m.name, 'role': m.role, 'text': m.text}
                    for m in rows])


@api.route('/api/live-stream/vods/<broadcast_id>/video')
@_requires_live
@_requires_room
def vod_video(broadcast_id):
    b = _vod_or_404(broadcast_id)
    if b is None:
        return Response(status=404)
    # A player's first request starts at byte 0; seeks ask for later ranges.
    rng = request.headers.get('Range', '')
    if not rng or rng.startswith('bytes=0-'):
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
@_requires_room
def vod_poster(broadcast_id):
    b = _vod_or_404(broadcast_id)
    if b is None:
        return Response(status=404)
    path = live.vod_dir(b.id) / live.POSTER_FILE
    if not path.is_file():
        return Response(status=404)
    resp = send_file(path, mimetype='image/jpeg', conditional=True)
    resp.headers['Cache-Control'] = 'private, max-age=3600'
    return resp


@api.route('/api/live-stream/vods/<broadcast_id>', methods=['PUT'])
@_requires_live
@_requires_vod_manager
@demo_restrict
def update_vod(broadcast_id):
    b = _vod_or_404(broadcast_id)
    if b is None:
        return Response(status=404)
    body = request.get_json(silent=True) or {}
    if 'title' in body:
        b.title = str(body['title'] or '').strip()[:256] or None
    if 'game' in body:
        b.game = str(body['game'] or '').strip()[:256] or None
    db.session.commit()
    return jsonify(live.vod_json(b))


@api.route('/api/live-stream/vods/<broadcast_id>', methods=['DELETE'])
@_requires_live
@_requires_vod_manager
@demo_restrict
def delete_vod(broadcast_id):
    b = db.session.get(LiveBroadcast, broadcast_id)
    if b is None or b.status == 'live':
        return Response(status=404)
    if b.status == 'processing':
        # The live service is making it into a VOD right now; deleting it under
        # that would leave its files behind.
        return Response(status=409, response='This stream is still being saved. Try again once it is ready.')
    live.delete_broadcast(b)
    logger.info(f"Live: {current_user.username} deleted the VOD of broadcast {broadcast_id}")
    return Response(status=204)


# ---------------------------------------------------------------------------
# Moderation outside the chat: active timeouts and bans
# ---------------------------------------------------------------------------

def _requires_moderator(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if live.role_for(_user()) not in live.MODERATOR_ROLES:
            return Response(status=403)
        return f(*args, **kwargs)
    return decorated


@api.route('/api/live-stream/restrictions')
@_requires_live
@_requires_moderator
def list_restrictions():
    now = datetime.utcnow()
    rows = (LiveChatRestriction.query
            .filter(db.or_(LiveChatRestriction.until.is_(None), LiveChatRestriction.until > now))
            .order_by(LiveChatRestriction.created_at.desc()).all())
    return jsonify([{
        'id': r.id, 'kind': r.kind, 'name': r.name, 'guest': r.user_id is None,
        'until': _iso(r.until), 'created_at': _iso(r.created_at),
    } for r in rows])


@api.route('/api/live-stream/restrictions/<int:rid>', methods=['DELETE'])
@_requires_live
@_requires_moderator
def lift_restriction(rid):
    r = db.session.get(LiveChatRestriction, rid)
    user = _user()
    if r is not None and not live.may_lift(live.role_for(user), user.id if user else None, r):
        return Response(status=403, response="You can't lift that one.")
    if r is not None:
        db.session.delete(r)
        db.session.commit()
    return Response(status=204)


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


# ---------------------------------------------------------------------------
# The stream key and the room link (administrators)
# ---------------------------------------------------------------------------

def _key_payload(key):
    host = request.host.rsplit(':', 1)[0] if not request.host.startswith('[') else request.host.split(']')[0] + ']'
    return {
        'stream_key': key,
        'obs_server': live.ingest_url(host),
        # LIVE_INGEST_URL is set: the page doesn't name port 1935.
        'custom_server': bool(os.getenv('LIVE_INGEST_URL', '').strip()),
        'obs_stream_key': f'{live.STREAM_NAME}?key={key}',
        # Whether "Large audience" delivery can be chosen: it needs the bucket.
        'bucket_available': remote_storage.enabled(),
    }


@api.route('/api/live-stream/key')
@_requires_live
@strict_admin_required
def get_live_stream_key():
    return jsonify(_key_payload(live.stream_key()))


@api.route('/api/live-stream/key', methods=['POST'])
@_requires_live
@strict_admin_required
@demo_restrict
def regenerate_live_stream_key():
    key = live.regenerate_stream_key()
    # Whoever is streaming with the old key is disconnected now.
    live.kick_publisher()
    return jsonify(_key_payload(key))


@api.route('/api/live-stream/room-link')
@_requires_live
@admin_required
def get_room_link():
    return jsonify({'token': live.room_token()})


@api.route('/api/live-stream/room-link', methods=['POST'])
@_requires_live
@admin_required
@demo_restrict
def regenerate_room_link():
    token = live.regenerate_room_token()
    # Viewers on the old link stop now, not when they next reload.
    if live.settings()['access'] == 'private':
        live.kick_hls_sessions()
    return jsonify({'token': token})


@api.route('/api/live-stream/bucket-check', methods=['POST'])
@_requires_live
@strict_admin_required
@demo_restrict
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
