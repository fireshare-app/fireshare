"""The live service: `fireshare live-service`, started by entrypoint.sh beside
MediaMTX when ENABLE_LIVE_STREAMING is true.

One asyncio process that
- watches MediaMTX for the stream going live and stopping, opening and closing
  the LiveBroadcast for it and counting its viewers;
- makes each ended broadcast's recording into a VOD (live_streaming.finalize),
  in a thread so the chat carries on meanwhile;
- runs the chat: a WebSocket server on 127.0.0.1:5005, which nginx exposes under
  /_chat/. gunicorn has a few dozen threads in all, and a socket open for every
  viewer would take them;
- with delivery on "Large audience", packs the stream into the S3 bucket and
  serves its playlist on the same port, at /edge/index.m3u8 (nginx /_edge/).
  See live_edge.py.

The browser connects with a ticket Flask signed (live_streaming.chat_ticket), so
who is who (account, role, a guest's address) is decided by Flask and can't be
changed by the browser. Messages, timeouts and bans are kept in the database, so
the chat survives a restart of this process and the VOD can replay it.

Messages from the browser are JSON objects with a "type":
  send  {text}                            post a message
  mod   {action, ...}                     moderators only:
        delete {id}                       remove one message
        timeout {id, seconds}             mute the sender of message id
        ban {id}                          ban the sender of message id
        unban {restriction}               lift a timeout or ban
        clear                             remove every message so far
        set {emoji_only|slow_mode|guests_can_chat}
To the browser:
  hello {you, room, history, viewers}     on connect
  msg {message}                           a new message
  deleted {ids} / cleared                 messages removed
  room {room}                             the room's settings or state changed
  you {you}                               this connection's restriction changed
  viewers {viewers, chatters}             the counts, every few seconds
  error {code, text}                      a message was refused
"""
import asyncio
import json
import logging
import subprocess
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from http import HTTPStatus
from urllib.parse import parse_qs, urlsplit

from . import db, logger, live_streaming as live
from .live_edge import Edge

POLL_SECONDS = 2.0
# How long the stream may be gone before the broadcast ends: OBS reconnecting
# after a network drop comes back as the same broadcast.
END_GRACE_SECONDS = 20.0
HISTORY = 80
OFFLOAD_CHECK_SECONDS = 30
MAX_TEXT = 300
TIMEOUT_CHOICES = (60, 300, 600, 3600, 86400)
# A burst limit for everyone, moderators included, on top of slow mode.
BURST = (5, 5.0)  # at most 5 messages in 5 seconds


def is_emoji_only(text):
    """Whether a message is nothing but emoji (and spaces)."""
    stripped = ''.join(text.split())
    if not stripped:
        return False
    for ch in stripped:
        cp = ord(ch)
        if ch in '\u200d\ufe0f\ufe0e\u20e3':
            continue
        if 0x1F3FB <= cp <= 0x1F3FF or 0xE0020 <= cp <= 0xE007F:  # skin tones, tag sequences
            continue
        if 0x1F1E6 <= cp <= 0x1F1FF:  # flags
            continue
        cat = unicodedata.category(ch)
        if cat == 'So' or 0x1F000 <= cp <= 0x1FAFF or 0x2600 <= cp <= 0x27BF or 0x2B00 <= cp <= 0x2BFF:
            continue
        return False
    return True


def _iso(dt):
    return dt.isoformat() + 'Z' if dt else None


class Conn:
    __slots__ = ('ws', 'uid', 'name', 'role', 'ip', 'read_only', 'last_sent', 'recent')

    def __init__(self, ws, ident):
        self.ws = ws
        self.uid = ident.get('uid')
        self.name = ident['name']
        self.role = ident['role']
        self.ip = ident.get('ip')
        self.read_only = bool(ident.get('read_only'))
        self.last_sent = 0.0
        self.recent = []

    @property
    def moderator(self):
        return self.role in live.MODERATOR_ROLES


RANK = {'host': 3, 'admin': 3, 'mod': 2, 'user': 1, 'guest': 0}


class LiveService:
    def __init__(self, app):
        self.app = app
        self.conns = set()
        self.broadcast_id = None
        self.gone_since = None
        self.gone_at = None
        self.sessions_seen = set()
        self.gate = None
        self.finalizer = ThreadPoolExecutor(max_workers=1, thread_name_prefix='live-vod')
        self.last_room = None
        self.last_prune = 0.0
        self.last_counts = None
        self.last_offload_check = 0.0
        self.offload_proc = None
        self.edge = Edge(app)
        self.version = None

    # -- database ---------------------------------------------------------

    def _broadcast(self):
        from .models import LiveBroadcast
        if not self.broadcast_id:
            return None
        b = db.session.get(LiveBroadcast, self.broadcast_id)
        return b if b is not None and b.status == 'live' else None

    def room_state(self, b=None, conf=None):
        conf = conf or live.settings()
        b = b if b is not None else self._broadcast()
        if b is None:
            return {'live': False, 'broadcast_id': None, 'chat_enabled': conf['chat_enabled'],
                    'emoji_only': conf['emoji_only'], 'slow_mode': conf['slow_mode'],
                    'guests_can_chat': conf['guests_can_chat']}
        return {'live': True, 'broadcast_id': b.id, 'chat_enabled': conf['chat_enabled'],
                'emoji_only': b.emoji_only, 'slow_mode': b.slow_mode, 'guests_can_chat': b.guests_can_chat,
                'started_at': _iso(b.started_at)}

    def restriction_for(self, conn):
        """The timeout or ban that applies to this connection now, or None."""
        from .models import LiveChatRestriction as R
        if conn.role in ('host', 'admin'):
            return None
        now = datetime.utcnow()
        q = R.query.filter(db.or_(R.until.is_(None), R.until > now))
        if conn.uid is not None:
            q = q.filter(R.user_id == conn.uid)
        elif conn.ip:
            q = q.filter(R.user_id.is_(None), R.ip == conn.ip)
        else:
            return None
        rows = q.all()
        if not rows:
            return None
        ban = next((r for r in rows if r.kind == 'ban'), None)
        r = ban or max(rows, key=lambda r: r.until)
        return {'kind': r.kind, 'until': _iso(r.until)}

    def you(self, conn):
        return {'name': conn.name, 'role': conn.role, 'moderator': conn.moderator,
                'read_only': conn.read_only, 'restriction': self.restriction_for(conn)}

    @staticmethod
    def message_json(m, for_mod=False):
        out = {'id': m.id, 'at': m.offset_ms, 'name': m.name, 'role': m.role, 'text': m.text,
               'sent': _iso(m.created_at)}
        return out

    def history(self):
        """The chat so far, or while offline the end of the last stream's."""
        from .models import LiveChatMessage as M, LiveBroadcast
        bid = self.broadcast_id
        if not bid:
            last = (LiveBroadcast.query.filter(LiveBroadcast.status != 'live')
                    .order_by(LiveBroadcast.started_at.desc()).first())
            if last is None:
                return []
            bid = last.id
        rows = (M.query.filter_by(broadcast_id=bid, deleted=False)
                .order_by(M.id.desc()).limit(HISTORY).all())
        return [self.message_json(m) for m in reversed(rows)]

    # -- sending ----------------------------------------------------------

    async def send(self, conn, payload):
        try:
            await conn.ws.send(json.dumps(payload))
        except Exception:
            pass

    def broadcast(self, payload, only=None):
        from websockets.asyncio.server import broadcast as ws_broadcast
        targets = [c.ws for c in self.conns if only is None or only(c)]
        if targets:
            ws_broadcast(targets, json.dumps(payload))

    # -- the stream -------------------------------------------------------

    def _close_stale_on_start(self):
        """Broadcasts a previous run left open or unfinished."""
        from .models import LiveBroadcast
        mtx = live.path_state()
        ready = bool(mtx and mtx['ready'])
        for b in LiveBroadcast.query.filter(LiveBroadcast.status.in_(('live', 'processing'))).all():
            if b.status == 'live' and ready and self.broadcast_id is None:
                self.broadcast_id = b.id  # still going: carry on with it
                continue
            if b.status == 'live':
                b.ended_at = b.ended_at or datetime.utcnow()
                b.status = 'processing'
            db.session.commit()
            self.finalizer.submit(self._finalize, b.id)

    def _finalize(self, broadcast_id):
        with self.app.app_context():
            try:
                live.finalize(broadcast_id)
            except Exception as e:
                db.session.rollback()
                logger.error(f"Live: making the VOD of broadcast {broadcast_id} failed: {e}")
                from .models import LiveBroadcast
                b = db.session.get(LiveBroadcast, broadcast_id)
                if b is not None and b.status == 'processing':
                    b.status = 'failed'
                    db.session.commit()
            finally:
                db.session.remove()

    def _start_broadcast(self, mtx, conf):
        from .models import LiveBroadcast
        started = live.parse_mediamtx_time(mtx.get('ready_time')) or datetime.utcnow()
        save = live.take_save_next(self.app)
        b = LiveBroadcast(
            id=live.new_broadcast_id(), status='live',
            title=conf['title'] or None, game=conf['game'] or None,
            started_at=started, save=live.vods_allowed() and (conf['save_vods'] if save is None else save),
            emoji_only=conf['emoji_only'], slow_mode=conf['slow_mode'],
            guests_can_chat=conf['guests_can_chat'])
        db.session.add(b)
        db.session.commit()
        self.broadcast_id = b.id
        self.sessions_seen = set()
        logger.info(f"Live: stream started, broadcast {b.id}")
        return b

    def _end_broadcast(self):
        b = self._broadcast()
        gone_at = self.gone_at
        self.broadcast_id = None
        self.gone_since = None
        self.gone_at = None
        self.sessions_seen = set()
        if b is None:
            return
        # When the stream went away, not when the grace ran out: the recording
        # files that started before then are this broadcast's (finalize).
        b.ended_at = gone_at or datetime.utcnow() - timedelta(seconds=END_GRACE_SECONDS)
        if b.ended_at < b.started_at:
            b.ended_at = datetime.utcnow()
        b.status = 'processing'
        db.session.commit()
        logger.info(f"Live: stream ended, broadcast {b.id}")
        self.finalizer.submit(self._finalize, b.id)

    def tick(self):
        """One look at MediaMTX. Returns the counts to send, if they changed."""
        conf = live.settings()
        mtx = live.path_state()
        ready = bool(mtx and mtx['ready'])
        b = self._broadcast()
        if b is None and self.broadcast_id:
            # Deleted or closed from outside.
            self.broadcast_id = None
        if ready:
            if b is not None and self.gone_since is not None:
                # Back within the grace: the same broadcast, with a hole in its VOD.
                gap = int((time.monotonic() - self.gone_since) * 1000)
                b.gap_ms = (b.gap_ms or 0) + gap
                db.session.commit()
            self.gone_since = None
            self.gone_at = None
            if b is None:
                b = self._start_broadcast(mtx, conf)
        elif b is not None and mtx is not None:
            now = time.monotonic()
            if self.gone_since is None:
                self.gone_since = now
                self.gone_at = datetime.utcnow()
            elif now - self.gone_since >= END_GRACE_SECONDS:
                self._end_broadcast()
                b = None

        mode = live.delivery(conf, self.app)
        self.edge.sync(b.id if b is not None else None, mode == 'bucket', ready)

        viewers = 0
        if b is not None and mode == 'bucket':
            viewers = self.edge.viewer_count()
            fresh = self.edge.take_new_views()
            if fresh or viewers > (b.peak_viewers or 0):
                b.views = (b.views or 0) + fresh
                b.peak_viewers = max(b.peak_viewers or 0, viewers)
                db.session.commit()
        elif b is not None and ready:
            sessions = live.hls_sessions()
            viewers = len(sessions)
            new = {s.get('id') for s in sessions if s.get('id')} - self.sessions_seen
            if new or viewers > (b.peak_viewers or 0):
                self.sessions_seen |= new
                b.views = (b.views or 0) + len(new)
                b.peak_viewers = max(b.peak_viewers or 0, viewers)
                db.session.commit()
        try:
            live.write_now({'delivery': mode, 'viewers': viewers,
                            'edge_ready': self.edge.playlist is not None}, self.app)
        except OSError as e:
            logger.warning(f"Live: could not write the viewer count: {e}")

        self._check_gate()

        room = self.room_state(b, conf)
        if room != self.last_room:
            self.last_room = room
            self.broadcast({'type': 'room', 'room': room})

        if time.time() - self.last_offload_check > OFFLOAD_CHECK_SECONDS:
            self.last_offload_check = time.time()
            self.offload_when_due()

        if time.time() - self.last_prune > 3600:
            self.last_prune = time.time()
            # Every hour, even with no retention set: it also clears failed VODs'
            # recordings, unsaved streams' chat and timeouts that are over.
            live.prune_vods(conf['vod_retention_days'])

        counts = {'viewers': viewers, 'chatters': sum(1 for c in self.conns if not c.read_only)}
        if counts != self.last_counts:
            self.last_counts = counts
            self.broadcast({'type': 'viewers', **counts})

    def _check_gate(self):
        """Close the chat of everyone but the streamer and administrators when who
        may watch changes (the room made private, a new private link, "Require
        login to browse"). Their pages reconnect, and Flask checks them again for
        the new ticket."""
        self.version = live.ticket_version(self.app)
        gate = (live.viewer_gate(), self.version)
        if self.gate is not None and gate != self.gate:
            for c in list(self.conns):
                if c.role not in ('host', 'admin'):
                    asyncio.ensure_future(c.ws.close(4403, 'access changed'))
        self.gate = gate

    def offload_when_due(self):
        """Start `fireshare offload --due` once a VOD this service listed for the S3
        bucket (or a deleted one's tidy-up) is due. The web app's timer only wakes for
        what the web app itself listed, so the VODs made here would otherwise wait
        for the next upload or scan to carry them along."""
        from . import remote_storage
        if not remote_storage.enabled(self.app):
            return
        if self.offload_proc is not None and self.offload_proc.poll() is None:
            return
        delay = self.app.config.get('S3_OFFLOAD_DELAY_MINUTES', 10) * 60
        now = time.time()
        if any(e.kind in ('vod', remote_storage.TIDY) and e.due(delay) <= now
               for e in remote_storage._entries(self.app)):
            try:
                self.offload_proc = subprocess.Popen(['fireshare', 'offload', '--due'], start_new_session=True)
            except OSError as e:
                logger.error(f"Live: could not start the S3 offload for VODs: {e}")

    async def watch(self):
        with self.app.app_context():
            self._close_stale_on_start()
            self.version = live.ticket_version(self.app)
        await asyncio.get_running_loop().run_in_executor(self.edge.pool, self.edge.sweep)
        asyncio.ensure_future(self.edge.run())
        while True:
            try:
                with self.app.app_context():
                    self.tick()
            except Exception as e:
                logger.error(f"Live: watching the stream failed: {e}")
                with self.app.app_context():
                    db.session.rollback()
            finally:
                with self.app.app_context():
                    db.session.remove()
            await asyncio.sleep(POLL_SECONDS)

    # -- chat -------------------------------------------------------------

    def _refuse(self, code, text):
        return {'type': 'error', 'code': code, 'text': text}

    def on_send(self, conn, text):
        from .models import LiveChatMessage
        if conn.read_only:
            return self._refuse('nickname', 'Pick a name to chat.')
        self._refresh_role(conn)
        text = ' '.join(str(text or '').split())[:MAX_TEXT]
        if not text:
            return None
        conf = live.settings()
        b = self._broadcast()
        if b is None:
            return self._refuse('offline', 'Chat opens when the stream starts.')
        if not conf['chat_enabled']:
            return self._refuse('off', 'Chat is turned off.')
        restriction = self.restriction_for(conn)
        if restriction:
            return {'type': 'you', 'you': self.you(conn)}
        now = time.monotonic()
        conn.recent = [t for t in conn.recent if now - t < BURST[1]]
        if len(conn.recent) >= BURST[0]:
            return self._refuse('burst', 'Slow down a little.')
        if not conn.moderator:
            if conn.role == 'guest' and not b.guests_can_chat:
                return self._refuse('guests', 'Only signed-in viewers can chat right now.')
            if b.emoji_only and not is_emoji_only(text):
                return self._refuse('emoji', 'Emoji-only mode is on.')
            if b.slow_mode and now - conn.last_sent < b.slow_mode:
                wait = int(b.slow_mode - (now - conn.last_sent)) + 1
                return self._refuse('slow', f'Slow mode: wait {wait}s.')
        conn.last_sent = now
        conn.recent.append(now)
        offset = self.offset_ms(b)
        m = LiveChatMessage(broadcast_id=b.id, offset_ms=offset, created_at=datetime.utcnow(),
                            user_id=conn.uid, name=conn.name, role=conn.role,
                            ip=conn.ip if conn.uid is None else None, text=text)
        db.session.add(m)
        db.session.commit()
        self.broadcast({'type': 'msg', 'message': self.message_json(m)})
        return None

    def offset_ms(self, b):
        """How far into the VOD a message sent now lands: time since the start,
        less the moments the stream was gone (not recorded). While it is gone,
        the point where it went."""
        now = self.gone_at if self.gone_at is not None else datetime.utcnow()
        return max(0, int((now - b.started_at).total_seconds() * 1000) - (b.gap_ms or 0))

    def _refresh_role(self, conn):
        """An account's role as it is now, not as it was when it connected, so a
        moderator whose permission is taken away stops moderating at once."""
        from .models import User
        if conn.uid is None:
            return
        user = db.session.get(User, conn.uid)
        conn.role = live.role_for(user) if user is not None and not user.disabled else 'user'

    def _target(self, mod, message_id):
        """The message a moderation names, if the moderator outranks its sender."""
        from .models import LiveChatMessage
        try:
            m = db.session.get(LiveChatMessage, int(message_id))
        except (TypeError, ValueError):
            return None, self._refuse('target', 'That message is gone.')
        if m is None or m.broadcast_id != self.broadcast_id:
            return None, self._refuse('target', 'That message is gone.')
        if RANK.get(m.role, 0) >= RANK[mod.role] and not (mod.role in ('host', 'admin') and m.role == 'mod'):
            return None, self._refuse('rank', "You can't moderate that person.")
        return m, None

    def _restrict(self, mod, m, kind, seconds=None):
        from .models import LiveChatRestriction as R
        until = datetime.utcnow() + timedelta(seconds=seconds) if kind == 'timeout' else None
        r = R(kind=kind, user_id=m.user_id, ip=m.ip if m.user_id is None else None, name=m.name,
              until=until, created_at=datetime.utcnow(), created_by=mod.uid)
        if r.user_id is None and not r.ip:
            return self._refuse('target', "That person can't be told apart from others.")
        db.session.add(r)
        if kind == 'ban':
            # A ban takes what they said with it, as Twitch and YouTube do.
            from .models import LiveChatMessage as M
            q = M.query.filter_by(broadcast_id=self.broadcast_id, deleted=False)
            q = q.filter(M.user_id == m.user_id) if m.user_id is not None else q.filter(M.ip == m.ip)
            ids = [x.id for x in q.all()]
            for x in q.all():
                x.deleted = True
            if ids:
                self.broadcast({'type': 'deleted', 'ids': ids})
        db.session.commit()
        self._notify_restricted(m.user_id, m.ip if m.user_id is None else None)
        verb = 'banned' if kind == 'ban' else f'timed out for {_span(seconds)}'
        self.broadcast({'type': 'notice', 'text': f'{m.name} was {verb}.'},
                       only=lambda c: c.moderator)
        logger.info(f"Live chat: {mod.name} {verb} {m.name}")
        return None

    def _notify_restricted(self, uid, ip):
        for c in self.conns:
            if (uid is not None and c.uid == uid) or (uid is None and ip and c.uid is None and c.ip == ip):
                asyncio.ensure_future(self.send(c, {'type': 'you', 'you': self.you(c)}))

    def on_mod(self, conn, msg):
        from .models import LiveChatMessage as M, LiveChatRestriction as R
        self._refresh_role(conn)
        if not conn.moderator:
            return self._refuse('forbidden', 'Only moderators can do that.')
        action = msg.get('action')
        b = self._broadcast()
        if action == 'set':
            if b is None:
                return self._refuse('offline', 'The room is offline.')
            if 'emoji_only' in msg:
                b.emoji_only = bool(msg['emoji_only'])
            if 'slow_mode' in msg:
                try:
                    value = int(msg['slow_mode'])
                except (TypeError, ValueError):
                    value = -1
                if value not in live.SLOW_MODE_CHOICES:
                    return self._refuse('value', 'Slow mode is off, 3s, 10s, 30s or 1m.')
                b.slow_mode = value
            if 'guests_can_chat' in msg:
                b.guests_can_chat = bool(msg['guests_can_chat'])
            db.session.commit()
            room = self.room_state(b)
            self.last_room = room
            self.broadcast({'type': 'room', 'room': room})
            return None
        if action == 'unban':
            r = db.session.get(R, msg.get('restriction')) if msg.get('restriction') else None
            if r is not None and not live.may_lift(conn.role, conn.uid, r):
                return self._refuse('rank', "You can't lift that one.")
            if r is not None:
                uid, ip = r.user_id, r.ip
                db.session.delete(r)
                db.session.commit()
                self._notify_restricted(uid, ip)
            return None
        if b is None:
            return self._refuse('offline', 'The room is offline.')
        if action == 'clear':
            M.query.filter_by(broadcast_id=b.id, deleted=False).update({'deleted': True})
            db.session.commit()
            self.broadcast({'type': 'cleared', 'by': conn.name})
            return None
        if action in ('delete', 'timeout', 'ban'):
            m, err = self._target(conn, msg.get('id'))
            if err:
                return err
            if action == 'delete':
                m.deleted = True
                db.session.commit()
                self.broadcast({'type': 'deleted', 'ids': [m.id]})
                return None
            if action == 'timeout':
                try:
                    seconds = int(msg.get('seconds') or 600)
                except (TypeError, ValueError):
                    seconds = 600
                if seconds not in TIMEOUT_CHOICES:
                    seconds = 600
                return self._restrict(conn, m, 'timeout', seconds)
            return self._restrict(conn, m, 'ban')
        return self._refuse('action', 'Unknown action.')

    async def handle(self, ws):
        query = parse_qs(urlsplit(ws.request.path).query)
        ident = live.read_chat_ticket((query.get('ticket') or [''])[0], self.app)
        if ident is None:
            await ws.close(4401, 'ticket')
            return
        conn = Conn(ws, ident)
        with self.app.app_context():
            try:
                hello = {'type': 'hello', 'you': self.you(conn), 'room': self.room_state(),
                         'history': self.history(), **(self.last_counts or {'viewers': 0, 'chatters': 0})}
            finally:
                db.session.remove()
        self.conns.add(conn)
        try:
            await self.send(conn, hello)
            async for raw in ws:
                if isinstance(raw, bytes) or len(raw) > 4096:
                    continue
                try:
                    msg = json.loads(raw)
                except ValueError:
                    continue
                if not isinstance(msg, dict):
                    continue
                with self.app.app_context():
                    try:
                        if msg.get('type') == 'send':
                            reply = self.on_send(conn, msg.get('text'))
                        elif msg.get('type') == 'mod':
                            reply = self.on_mod(conn, msg)
                        else:
                            reply = None
                    except Exception as e:
                        db.session.rollback()
                        logger.error(f"Live chat: {e}")
                        reply = self._refuse('server', 'Something went wrong.')
                    finally:
                        db.session.remove()
                if reply:
                    await self.send(conn, reply)
        except Exception:
            pass
        finally:
            self.conns.discard(conn)

    def http(self, connection, request):
        """Plain HTTP on the chat's port: the health check, and the playlist for
        bucket delivery. Answered from memory, never the database, since every
        viewer's player asks for the playlist every two seconds."""
        url = urlsplit(request.path)
        if url.path == '/healthz':
            return connection.respond(HTTPStatus.OK, 'ok\n')
        if url.path == '/edge/index.m3u8':
            if self.version is None:
                return connection.respond(HTTPStatus.SERVICE_UNAVAILABLE, 'Starting\n')
            status, body = self.edge.serve(url.query, self.version)
            resp = connection.respond(HTTPStatus(status), body)
            if status == 200:
                del resp.headers['Content-Type']
                resp.headers['Content-Type'] = 'application/vnd.apple.mpegurl'
            resp.headers['Cache-Control'] = 'no-store'
            return resp
        return None

    async def run(self, host='127.0.0.1', port=live.CHAT_PORT):
        from websockets.asyncio.server import serve
        # websockets logs every plain HTTP answer ("connection rejected") at INFO.
        quiet = logging.getLogger('fireshare.live.ws')
        quiet.setLevel(logging.WARNING)
        async with serve(self.handle, host, port, process_request=self.http, logger=quiet,
                         max_size=8192, ping_interval=20, ping_timeout=20):
            logger.info(f"Live: chat listening on {host}:{port}")
            await self.watch()


def _span(seconds):
    if seconds >= 86400:
        return f'{seconds // 86400} day' + ('s' if seconds >= 172800 else '')
    if seconds >= 3600:
        return f'{seconds // 3600} hour' + ('s' if seconds >= 7200 else '')
    return f'{seconds // 60} min'


def run(app):
    asyncio.run(LiveService(app).run())
