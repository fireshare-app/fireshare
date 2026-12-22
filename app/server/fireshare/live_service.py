"""The live service: `fireshare live-service`, started by entrypoint.sh beside
MediaMTX when ENABLE_LIVE_STREAMING is true.

One asyncio process, for every room at once, that
- watches MediaMTX for streams going live and stopping, opening and closing the
  LiveBroadcast for each and counting its viewers;
- makes each ended broadcast's recording into a VOD (live_streaming.finalize),
  in a thread so the chat carries on meanwhile;
- runs the chat: a WebSocket server on 127.0.0.1:5005, which nginx exposes under
  /_chat/. gunicorn has a few dozen threads in all, and a socket open for every
  viewer would take them. Each connection belongs to one room's chat;
- with delivery on "Large audience", packs each live stream into the S3 bucket
  and serves its playlist on the same port, at /edge/u<id>/index.m3u8 (nginx
  /_edge/u<id>/). See live_edge.py.

The browser connects with a ticket Flask signed (live_streaming.chat_ticket), so
which room, and who is who in it (account, role, a guest's address), is decided by
Flask and can't be changed by the browser. Messages, timeouts and bans are kept in the database, so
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
import re
import subprocess
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from http import HTTPStatus
from urllib.parse import parse_qs, urlsplit

from . import db, logger, live_announce, live_emotes, live_streaming as live
from .live_edge import Edge, PUMP_SECONDS, new_pool, sweep

POLL_SECONDS = 2.0
# How long the stream may be gone before the broadcast ends: OBS reconnecting
# after a network drop comes back as the same broadcast.
END_GRACE_SECONDS = 20.0
HISTORY = 80
OFFLOAD_CHECK_SECONDS = 30
MAX_TEXT = 300
TIMEOUT_CHOICES = (60, 300, 600, 3600, 86400)
# How often each room's watching time (viewer_seconds) is written to its broadcast.
VIEWER_SECONDS_FLUSH = 60
# A burst limit for everyone, moderators included, on top of slow mode.
BURST = (5, 5.0)  # at most 5 messages in 5 seconds


def is_emoji_only(text):
    """Whether a message is nothing but emoji and emote codes (live_emotes.py),
    and spaces."""
    words = [w for w in text.split() if w not in live_emotes.CODES]
    if not text.split():
        return False
    for ch in ''.join(words):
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


EDGE_PATH_RE = re.compile(r'^/edge/u([1-9][0-9]{0,9})/index\.m3u8$')


class Conn:
    __slots__ = ('ws', 'ch', 'v', 'uid', 'name', 'role', 'ip', 'read_only', 'last_sent', 'recent', 'told')

    def __init__(self, ws, ident):
        self.ws = ws
        self.ch = ident['ch']
        # The room's ticket_version the connection was let in under.
        self.v = ident.get('v')
        self.uid = ident.get('uid')
        self.name = ident['name']
        self.role = ident['role']
        self.ip = ident.get('ip')
        self.read_only = bool(ident.get('read_only'))
        self.last_sent = 0.0
        self.recent = []
        # The restriction this chatter was last told of (you), to tell them when it changes.
        self.told = None

    @property
    def moderator(self):
        return self.role in live.MODERATOR_ROLES


RANK = {'host': 3, 'admin': 3, 'mod': 2, 'user': 1, 'guest': 0}

# on_send's and on_mod's answer for a connection whose account has been deleted or
# disabled: the socket is closed.
ACCOUNT_GONE = object()


class Room:
    """One channel's room as the service sees it: its broadcast, while there is one,
    the stream's comings and goings, and its packager for bucket delivery."""

    def __init__(self, uid, edge):
        self.uid = uid
        self.path = live.path_for(uid)
        self.edge = edge
        self.broadcast_id = None
        self.gone_since = None
        self.gone_at = None
        self.sessions_seen = set()
        self.viewers = 0
        # Watching time not yet written to the broadcast, and when it was last counted.
        self.viewer_seconds = 0.0
        self.counted_at = None
        self.flushed_at = time.monotonic()
        self.last_room = None
        self.last_counts = None
        self.kicked = False


class LiveService:
    def __init__(self, app):
        self.app = app
        self.conns = set()
        self.rooms = {}
        self.gate = None
        self.finalizer = ThreadPoolExecutor(max_workers=1, thread_name_prefix='live-vod')
        self.last_prune = 0.0
        self.last_offload_check = 0.0
        self.offload_proc = None
        self.pool = new_pool()
        # {uid: ticket_version}, for checking bucket viewers' tickets from memory.
        # None until the first tick.
        self.versions = None

    def room(self, uid):
        r = self.rooms.get(uid)
        if r is None:
            r = self.rooms[uid] = Room(uid, Edge(self.app, uid, self.pool))
        return r

    # -- database ---------------------------------------------------------

    def _broadcast(self, room):
        from .models import LiveBroadcast
        if room is None or not room.broadcast_id:
            return None
        b = db.session.get(LiveBroadcast, room.broadcast_id)
        return b if b is not None and b.status == 'live' else None

    def room_state(self, room, b=None, conf=None):
        conf = conf or live.settings()
        b = b if b is not None else self._broadcast(room)
        if b is None:
            return {'live': False, 'broadcast_id': None, 'chat_enabled': conf['chat_enabled'],
                    'emoji_only': conf['emoji_only'], 'slow_mode': conf['slow_mode'],
                    'guests_can_chat': live.guests_can_chat(live.channel_of(room.uid), conf)}
        return {'live': True, 'broadcast_id': b.id, 'chat_enabled': conf['chat_enabled'],
                'emoji_only': b.emoji_only, 'slow_mode': b.slow_mode, 'guests_can_chat': b.guests_can_chat,
                'started_at': _iso(b.started_at)}

    def restriction_for(self, conn, active=None):
        """The timeout or ban that applies to this connection now, or None. They
        apply in every room. `active` is every restriction in force, when the caller
        has read them already (_check_restrictions, for every connection at once)."""
        from .models import LiveChatRestriction as R
        if conn.role in ('host', 'admin'):
            return None
        if conn.uid is None and not conn.ip:
            return None
        if active is None:
            q = R.query.filter(db.or_(R.until.is_(None), R.until > datetime.utcnow()))
            if conn.uid is not None:
                q = q.filter(R.user_id == conn.uid)
            else:
                q = q.filter(R.user_id.is_(None), R.ip == conn.ip)
            rows = q.all()
        elif conn.uid is not None:
            rows = [r for r in active if r.user_id == conn.uid]
        else:
            rows = [r for r in active if r.user_id is None and r.ip == conn.ip]
        if not rows:
            return None
        ban = next((r for r in rows if r.kind == 'ban'), None)
        r = ban or max(rows, key=lambda r: r.until)
        return {'kind': r.kind, 'until': _iso(r.until)}

    def you(self, conn):
        conn.told = self.restriction_for(conn)
        return {'name': conn.name, 'role': conn.role, 'moderator': conn.moderator,
                'read_only': conn.read_only, 'restriction': conn.told}

    def _check_restrictions(self):
        """Tell every chatter whose timeout or ban is not the one they were last told
        of. A moderator lifts one through Flask (api/live_stream.py lift_restriction),
        which only deletes its row: without this the chatter's page would go on saying
        they are banned until it reconnected."""
        from .models import LiveChatRestriction as R
        if not self.conns:
            return
        active = R.query.filter(db.or_(R.until.is_(None), R.until > datetime.utcnow())).all()
        for c in list(self.conns):
            if self.restriction_for(c, active) != c.told:
                asyncio.ensure_future(self.send(c, {'type': 'you', 'you': self.you(c)}))

    @staticmethod
    def message_json(m, avatar=None):
        """A chat message for the room. `avatar` is the sender's profile picture URL, when
        their account has one (guests have none)."""
        return {'id': m.id, 'at': m.offset_ms, 'name': m.name, 'role': m.role, 'text': m.text,
                'sent': _iso(m.created_at), 'avatar': avatar}

    def history(self, room):
        """The room's chat so far, or while offline the end of its last stream's."""
        from .models import LiveChatMessage as M, LiveBroadcast
        bid = room.broadcast_id
        if not bid:
            last = (LiveBroadcast.query.filter(LiveBroadcast.status != 'live',
                                               LiveBroadcast.user_id == room.uid)
                    .order_by(LiveBroadcast.started_at.desc()).first())
            if last is None:
                return []
            bid = last.id
        rows = (M.query.filter_by(broadcast_id=bid, deleted=False)
                .order_by(M.id.desc()).limit(HISTORY).all())
        avatars = live.avatars_for(m.user_id for m in rows)
        return [self.message_json(m, avatars.get(m.user_id)) for m in reversed(rows)]

    # -- sending ----------------------------------------------------------

    async def send(self, conn, payload):
        try:
            await conn.ws.send(json.dumps(payload))
        except Exception:
            pass

    def broadcast(self, uid, payload, only=None):
        """Send to everyone in room `uid`'s chat (or, with only, some of them)."""
        from websockets.asyncio.server import broadcast as ws_broadcast
        targets = [c.ws for c in self.conns if c.ch == uid and (only is None or only(c))]
        if targets:
            ws_broadcast(targets, json.dumps(payload))

    # -- the streams ------------------------------------------------------

    def _close_stale_on_start(self):
        """Broadcasts a previous run left open or unfinished: carried on with when
        their stream is still going, otherwise ended and made into VODs."""
        from .models import LiveBroadcast
        ready = live.live_paths()
        for b in LiveBroadcast.query.filter(LiveBroadcast.status.in_(('live', 'processing'))).all():
            if (b.status == 'live' and b.user_id is not None and live.path_for(b.user_id) in ready
                    and self.room(b.user_id).broadcast_id is None):
                self.room(b.user_id).broadcast_id = b.id
                continue
            if b.status == 'live':
                b.ended_at = b.ended_at or datetime.utcnow()
                b.status = 'processing'
            db.session.commit()
            self.finalizer.submit(self._finalize, b.id)

    def _finalize(self, broadcast_id, path=None):
        with self.app.app_context():
            try:
                live.finalize(broadcast_id, path)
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

    def _start_broadcast(self, room, mtx, conf):
        from .models import LiveBroadcast
        ch = live.channel_of(room.uid)
        if ch is None:
            # No account behind this path any more (deleted while streaming): no
            # broadcast for it. _stop_if_not_allowed disconnects the stream.
            return None
        started = live.parse_mediamtx_time(mtx.get('ready_time')) or datetime.utcnow()
        save = live.take_save_next(ch)
        b = LiveBroadcast(
            id=live.new_broadcast_id(), status='live', user_id=room.uid, path=room.path,
            title=ch.title or None, game=ch.game or None, game_id=ch.game_id,
            started_at=started, save=live.vods_allowed() and (conf['save_vods'] if save is None else save),
            emoji_only=conf['emoji_only'], slow_mode=conf['slow_mode'],
            guests_can_chat=live.guests_can_chat(ch, conf))
        db.session.add(b)
        db.session.commit()
        room.broadcast_id = b.id
        room.sessions_seen = set()
        logger.info(f"Live: stream started in room u{room.uid}, broadcast {b.id}")
        if conf.get('announce_discord'):
            live_announce.schedule(self.app, room.uid, b.id)
        return b

    def _count_watching(self, room, b, viewers):
        """Add the watching since the last tick to the room's tally, and write it to
        the broadcast about once a minute."""
        now = time.monotonic()
        if room.counted_at is not None and b is not None:
            room.viewer_seconds += viewers * min(now - room.counted_at, POLL_SECONDS * 5)
        room.counted_at = now if b is not None else None
        if b is not None and room.viewer_seconds and now - room.flushed_at >= VIEWER_SECONDS_FLUSH:
            self._flush_watching(room, b)

    def _flush_watching(self, room, b):
        if room.viewer_seconds and b is not None:
            b.viewer_seconds = (b.viewer_seconds or 0) + room.viewer_seconds
            db.session.commit()
        room.viewer_seconds = 0.0
        room.flushed_at = time.monotonic()

    def _end_broadcast(self, room):
        b = self._broadcast(room)
        self._flush_watching(room, b)
        room.counted_at = None
        gone_at = room.gone_at
        room.broadcast_id = None
        room.gone_since = None
        room.gone_at = None
        room.sessions_seen = set()
        if b is None:
            return
        # When the stream went away, not when the grace ran out: the recording
        # files that started before then are this broadcast's (finalize).
        b.ended_at = gone_at or datetime.utcnow() - timedelta(seconds=END_GRACE_SECONDS)
        if b.ended_at < b.started_at:
            b.ended_at = datetime.utcnow()
        b.status = 'processing'
        db.session.commit()
        logger.info(f"Live: stream ended in room u{room.uid}, broadcast {b.id}")
        # With the room's path: the broadcast no longer names its account if that
        # was deleted while it streamed.
        self.finalizer.submit(self._finalize, b.id, room.path)

    def _tick_room(self, room, mtx, conf, mode, sessions):
        """One room's share of a tick: its broadcast, its packager and its viewers.
        `mtx` is its path's state, or None when MediaMTX can't be reached."""
        ready = bool(mtx and mtx['ready'])
        b = self._broadcast(room)
        if b is None and room.broadcast_id:
            # Deleted or closed from outside.
            room.broadcast_id = None
        if ready:
            if b is not None and room.gone_since is not None:
                # Back within the grace: the same broadcast, with a hole in its VOD.
                gap = int((time.monotonic() - room.gone_since) * 1000)
                b.gap_ms = (b.gap_ms or 0) + gap
                db.session.commit()
            room.gone_since = None
            room.gone_at = None
            if b is None:
                b = self._start_broadcast(room, mtx, conf)
        elif b is not None and mtx is not None:
            now = time.monotonic()
            if room.gone_since is None:
                room.gone_since = now
                room.gone_at = datetime.utcnow()
            elif now - room.gone_since >= END_GRACE_SECONDS:
                self._end_broadcast(room)
                b = None

        room.edge.sync(b.id if b is not None else None, mode == 'bucket', ready)

        viewers = 0
        if b is not None and mode == 'bucket':
            viewers = room.edge.viewer_count()
            fresh = room.edge.take_new_views()
            if fresh or viewers > (b.peak_viewers or 0):
                b.views = (b.views or 0) + fresh
                b.peak_viewers = max(b.peak_viewers or 0, viewers)
                db.session.commit()
        elif b is not None and ready:
            mine = [s for s in sessions if s.get('path') == room.path]
            viewers = len(mine)
            new = {s.get('id') for s in mine if s.get('id')} - room.sessions_seen
            if new or viewers > (b.peak_viewers or 0):
                room.sessions_seen |= new
                b.views = (b.views or 0) + len(new)
                b.peak_viewers = max(b.peak_viewers or 0, viewers)
                db.session.commit()
        room.viewers = viewers
        self._count_watching(room, b, viewers)

        state = self.room_state(room, b, conf)
        if state != room.last_room:
            room.last_room = state
            self.broadcast(room.uid, {'type': 'room', 'room': state})
        counts = {'viewers': viewers,
                  'chatters': sum(1 for c in self.conns if c.ch == room.uid and not c.read_only)}
        if counts != room.last_counts:
            room.last_counts = counts
            self.broadcast(room.uid, {'type': 'viewers', **counts})
        return b

    def _stop_if_not_allowed(self, room, ready):
        """Disconnect a stream whose account may no longer go live (its permission
        taken away, or the account disabled), once."""
        if not ready:
            room.kicked = False
            return
        if room.kicked:
            return
        ch = live.channel_of(room.uid)
        if ch is None or not live.can_stream(ch.user):
            room.kicked = True
            logger.info(f"Live: stopping the stream in room u{room.uid}: the account may no longer go live")
            live.kick_publisher(room.path)

    def tick(self):
        """One look at MediaMTX, for every room."""
        conf = live.settings()
        states = live.paths_state()
        mode = live.delivery(conf, self.app)
        ready = live.live_paths(states) if states is not None else set()
        for path in ready:
            self.room(live.uid_from_path(path))
        sessions = live.hls_sessions() if mode == 'direct' and ready else []

        total, per_room = 0, {}
        for uid, room in list(self.rooms.items()):
            mtx = None if states is None else states.get(room.path) or {
                'ready': False, 'ready_time': None, 'tracks': [], 'inbound_bytes': 0}
            self._stop_if_not_allowed(room, bool(mtx and mtx['ready']))
            b = self._tick_room(room, mtx, conf, mode, sessions)
            total += room.viewers
            if room.viewers:
                per_room[str(uid)] = room.viewers
            if (b is None and not room.broadcast_id and not room.edge.running
                    and not any(c.ch == uid for c in self.conns)):
                # Nothing going on there: let it go until it is needed again.
                del self.rooms[uid]
        try:
            live.write_now({'delivery': mode, 'viewers': total, 'rooms': per_room}, self.app)
        except OSError as e:
            logger.warning(f"Live: could not write the viewer count: {e}")

        self._check_gate()
        self._check_restrictions()

        if time.time() - self.last_offload_check > OFFLOAD_CHECK_SECONDS:
            self.last_offload_check = time.time()
            self.offload_when_due()

        if time.time() - self.last_prune > 3600:
            self.last_prune = time.time()
            # Every hour, even with no retention set: it also clears failed VODs'
            # recordings, unsaved streams' chat and timeouts that are over.
            live.prune_vods(conf['vod_retention_days'])

    def _check_gate(self):
        """Close the chat of everyone but the room's streamer and administrators
        when who may watch it changes (the room made private, a new private link).
        Their pages reconnect, and Flask checks them again for the new ticket. A
        room whose account was deleted is closed to everyone."""
        versions = live.ticket_versions()
        if self.gate is not None and versions != self.gate:
            old = self.gate
            for c in list(self.conns):
                now = versions.get(c.ch)
                if now is None:
                    # The room is gone, with its account: nobody stays, its streamer included.
                    asyncio.ensure_future(c.ws.close(4403, 'access changed'))
                    continue
                if c.role in ('host', 'admin') or c.v == now:
                    # Let in under the rule as it is now (handle checked the ticket).
                    continue
                if now != old.get(c.ch):
                    asyncio.ensure_future(c.ws.close(4403, 'access changed'))
        self.gate = versions
        self.versions = versions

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

    async def pump_edges(self):
        """Upload what each room's packager finished, every room at once."""
        while True:
            edges = [r.edge for r in list(self.rooms.values()) if r.edge.running]
            if edges:
                results = await asyncio.gather(*(e.pump() for e in edges), return_exceptions=True)
                for e in results:
                    if isinstance(e, Exception):
                        logger.error(f"Live: bucket delivery failed: {e}")
            await asyncio.sleep(PUMP_SECONDS)

    async def watch(self):
        with self.app.app_context():
            self._close_stale_on_start()
            self.versions = live.ticket_versions()
        await asyncio.get_running_loop().run_in_executor(self.pool, sweep, self.app)
        asyncio.ensure_future(self.pump_edges())
        while True:
            try:
                with self.app.app_context():
                    self.tick()
            except Exception as e:
                logger.error(f"Live: watching the streams failed: {e}")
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
        if not self._refresh_role(conn):
            return ACCOUNT_GONE
        text = ' '.join(str(text or '').split())[:MAX_TEXT]
        if not text:
            return None
        conf = live.settings()
        room = self.rooms.get(conn.ch)
        b = self._broadcast(room)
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
                return self._refuse('emoji', 'Emote-only mode is on: emotes and emoji only.')
            if b.slow_mode and now - conn.last_sent < b.slow_mode:
                wait = int(b.slow_mode - (now - conn.last_sent)) + 1
                return self._refuse('slow', f'Slow mode: wait {wait}s.')
        conn.last_sent = now
        conn.recent.append(now)
        offset = self.offset_ms(room, b)
        m = LiveChatMessage(broadcast_id=b.id, offset_ms=offset, created_at=datetime.utcnow(),
                            user_id=conn.uid, name=conn.name, role=conn.role,
                            ip=conn.ip if conn.uid is None else None, text=text)
        db.session.add(m)
        db.session.commit()
        avatar = live.avatars_for([conn.uid]).get(conn.uid)
        self.broadcast(conn.ch, {'type': 'msg', 'message': self.message_json(m, avatar)})
        return None

    def offset_ms(self, room, b):
        """How far into the VOD a message sent now lands: time since the start,
        less the moments the stream was gone (not recorded). While it is gone,
        the point where it went."""
        now = room.gone_at if room.gone_at is not None else datetime.utcnow()
        return max(0, int((now - b.started_at).total_seconds() * 1000) - (b.gap_ms or 0))

    def _refresh_role(self, conn):
        """An account's role as it is now, not as it was when it connected, so a
        moderator whose permission is taken away stops moderating at once. False when
        the account has been deleted or disabled since: it may not chat or moderate
        any more, and a deleted account's id may by now be someone else's (SQLite
        gives the next new account the last id deleted), so nothing more is saved
        under it."""
        from .models import User
        if conn.uid is None:
            return True
        user = db.session.get(User, conn.uid)
        if user is None or user.disabled:
            conn.role = 'user'
            return False
        conn.role = live.role_for(user, live.channel_of(conn.ch))
        return True

    def _account(self, conn):
        from .models import User
        return db.session.get(User, conn.uid) if conn.uid is not None else None

    def _target(self, mod, message_id, action='delete'):
        """The message a moderation names, if the moderator outranks its sender. A
        streamer may delete a moderator's message in their own room, but only an
        administrator times out or bans one: that holds in every room."""
        from .models import LiveChatMessage
        try:
            m = db.session.get(LiveChatMessage, int(message_id))
        except (TypeError, ValueError):
            return None, self._refuse('target', 'That message is gone.')
        room = self.rooms.get(mod.ch)
        if m is None or room is None or m.broadcast_id != room.broadcast_id:
            return None, self._refuse('target', 'That message is gone.')
        if RANK.get(m.role, 0) >= RANK[mod.role]:
            return None, self._refuse('rank', "You can't moderate that person.")
        if (m.role == 'mod' and action != 'delete' and mod.role == 'host'
                and live.role_for(self._account(mod)) != 'admin'):
            return None, self._refuse('rank', "Only an administrator can time out or ban a moderator.")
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
            q = M.query.filter_by(broadcast_id=m.broadcast_id, deleted=False)
            q = q.filter(M.user_id == m.user_id) if m.user_id is not None else q.filter(M.ip == m.ip)
            ids = [x.id for x in q.all()]
            for x in q.all():
                x.deleted = True
            if ids:
                self.broadcast(mod.ch, {'type': 'deleted', 'ids': ids})
        db.session.commit()
        self._notify_restricted(m.user_id, m.ip if m.user_id is None else None)
        verb = 'banned' if kind == 'ban' else f'timed out for {_span(seconds)}'
        self.broadcast(mod.ch, {'type': 'notice', 'text': f'{m.name} was {verb}.'},
                       only=lambda c: c.moderator)
        logger.info(f"Live chat: {mod.name} {verb} {m.name}")
        return None

    def _notify_restricted(self, uid, ip):
        for c in self.conns:
            if (uid is not None and c.uid == uid) or (uid is None and ip and c.uid is None and c.ip == ip):
                asyncio.ensure_future(self.send(c, {'type': 'you', 'you': self.you(c)}))

    def on_mod(self, conn, msg):
        from .models import LiveChatMessage as M, LiveChatRestriction as R
        if not self._refresh_role(conn):
            return ACCOUNT_GONE
        if not conn.moderator:
            return self._refuse('forbidden', 'Only moderators can do that.')
        action = msg.get('action')
        room = self.rooms.get(conn.ch)
        b = self._broadcast(room)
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
            state = self.room_state(room, b)
            room.last_room = state
            self.broadcast(conn.ch, {'type': 'room', 'room': state})
            return None
        if action == 'unban':
            r = db.session.get(R, msg.get('restriction')) if msg.get('restriction') else None
            if r is not None and not live.may_lift(self._account(conn), r):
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
            self.broadcast(conn.ch, {'type': 'cleared', 'by': conn.name})
            return None
        if action in ('delete', 'timeout', 'ban'):
            m, err = self._target(conn, msg.get('id'), action)
            if err:
                return err
            if action == 'delete':
                m.deleted = True
                db.session.commit()
                self.broadcast(conn.ch, {'type': 'deleted', 'ids': [m.id]})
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
        current = False
        with self.app.app_context():
            try:
                # The ticket says who they were let in as; whether the room still
                # lets them in is asked now. _check_gate only closes the sockets open
                # when access changes, and a ticket from just before would open another.
                current = live.chat_ticket_current(ident)
                if current:
                    room = self.room(conn.ch)
                    hello = {'type': 'hello', 'you': self.you(conn), 'room': self.room_state(room),
                             'history': self.history(room),
                             **(room.last_counts or {'viewers': 0, 'chatters': 0})}
            finally:
                db.session.remove()
        if not current:
            await ws.close(4403, 'access changed')
            return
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
                if reply is ACCOUNT_GONE:
                    # Its page reconnects, and Flask gives it a ticket for whoever it
                    # is now: a guest, once the account is gone or disabled.
                    await ws.close(4403, 'account')
                    break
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
        m = EDGE_PATH_RE.match(url.path)
        if m:
            if self.versions is None:
                return connection.respond(HTTPStatus.SERVICE_UNAVAILABLE, 'Starting\n')
            uid = int(m.group(1))
            room = self.rooms.get(uid)
            if room is None or uid not in self.versions:
                return connection.respond(HTTPStatus.NOT_FOUND, 'Not live\n')
            status, body = room.edge.serve(url.query, self.versions[uid])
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
