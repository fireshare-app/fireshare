"""The live service: `fireshare live-service`, started by entrypoint.sh beside
MediaMTX unless ENABLE_LIVE_STREAMING is false.

One asyncio process, for every room at once, that
- watches MediaMTX for streams going live and stopping, opening and closing the
  LiveBroadcast for each and counting its viewers;
- makes each ended broadcast's recording into a VOD (live_streaming.finalize),
  in a thread so the chat carries on meanwhile;
- saves long recordings in parts, and stops recording, but never the stream, before the
  disk is full;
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
  send  {text}                            post a message; from a moderator, "/marker name"
                                          marks the moment instead
  vote  {poll, choice}                    vote in the poll, or change the vote
  mod   {action, ...}                     moderators only:
        delete {id}                       remove one message
        timeout {id, seconds}             mute the sender of message id
        ban {id}                          ban the sender of message id
        unban {restriction}               lift a timeout or ban
        clear                             remove every message so far
        set {emoji_only|slow_mode|guests_can_chat}
        pin {id} / unpin                  keep one message above the chat
        poll {question, options, seconds} start a poll
        end_poll                          end the one that is on
To the browser:
  hello {you, room, history, viewers,     on connect. markers: for moderators
         poll, markers}
  msg {message}                           a new message
  deleted {ids} / cleared                 messages removed
  room {room}                             the room's settings, state or pinned message changed
  poll {poll}                             a poll started, was voted in or ended
  marker {marker} / unmarked {id}         for moderators: a moment was marked or renamed,
                                          or its marker removed
  you {you}                               this connection's restriction changed
  viewers {viewers, chatters}             the counts, every few seconds
  error {code, text}                      a message was refused
"""
import asyncio
import json
import logging
import re
import secrets
import subprocess
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from http import HTTPStatus
from urllib.parse import parse_qs, urlsplit

from . import (db, features, logger, live_announce, live_clips, live_emotes, live_ladder, live_markers, live_polls,
               live_streaming as live, moderation, permissions, storage_usage, website)
from .live_edge import Edge, PUMP_SECONDS, new_pool, sweep

POLL_SECONDS = 2.0
# How long the stream may be gone before the broadcast ends: OBS reconnecting
# after a network drop comes back as the same broadcast.
END_GRACE_SECONDS = 20.0
HISTORY = 80
OFFLOAD_CHECK_SECONDS = 30
CAPTURE_TIDY_SECONDS = 300
MAX_TEXT = 300
TIMEOUT_CHOICES = (60, 300, 600, 3600, 86400)
# How often each room's watching time (viewer_seconds) is written to its broadcast.
VIEWER_SECONDS_FLUSH = 60
RECORDING_STOPPED_TEXT = 'Saving stopped: the server is out of storage space. The stream is still live.'
# How much of the room there is for recordings they may take before what is recorded is
# saved and moved to the S3 bucket.
SPLIT_SHARE = 0.8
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


EDGE_PATH_RE = re.compile(r'^/edge/u([1-9][0-9]{0,9})(?:-([1-9][0-9]{2,3}))?/index\.m3u8$')
# Flask asking for a smaller size of a room's stream (live_ladder.ask_service).
SIZE_PATH_RE = re.compile(r'^/size/u([1-9][0-9]{0,9})-([1-9][0-9]{2,3})$')


class Conn:
    __slots__ = ('ws', 'ch', 'v', 'uid', 'name', 'role', 'ip', 'read_only', 'last_sent', 'recent', 'told', 'vote')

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
        # The poll they voted in and what they chose: (poll id, choice).
        self.vote = None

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

    def __init__(self, uid, edge, ladder):
        self.uid = uid
        self.path = live.path_for(uid)
        self.edge = edge
        # The smaller sizes of the stream being made for its viewers.
        self.ladder = ladder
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
        # The poll that is on, and whether votes came in since the room was last told.
        self.poll_id = None
        self.poll_changed = False
        # {marker id: label}, as the room's moderators were last told.
        self.markers = {}


class LiveService:
    def __init__(self, app):
        self.app = app
        self.conns = set()
        self.rooms = {}
        self.gate = None
        self.finalizer = ThreadPoolExecutor(max_workers=1, thread_name_prefix='live-vod')
        self.last_prune = 0.0
        self.last_tidy = 0.0
        self.last_offload_check = 0.0
        self.offload_proc = None
        self.pool = new_pool()
        # {uid: ticket_version}, for checking bucket viewers' tickets from memory.
        # None until the first tick.
        self.versions = None
        # The paths MediaMTX was told not to record. None until it has said which.
        self.unrecorded = None

    def room(self, uid):
        r = self.rooms.get(uid)
        if r is None:
            edge = Edge(self.app, uid, self.pool)
            r = self.rooms[uid] = Room(uid, edge, live_ladder.Ladder(
                self.app, uid, lambda height, command: Edge(self.app, uid, self.pool, edge, height, command), self.pool))
        return r

    def sizes_made(self):
        """How many smaller sizes are being made, in every room together."""
        return sum(len(r.ladder.heights()) for r in self.rooms.values())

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
        return {'live': True, 'broadcast_id': b.id, **({'part': b.part} if b.part else {}),
                'chat_enabled': conf['chat_enabled'],
                'emoji_only': b.emoji_only, 'slow_mode': b.slow_mode, 'guests_can_chat': b.guests_can_chat,
                'started_at': _iso(b.started_at), 'pinned': self._pinned(b)}

    def _pinned(self, b):
        from .models import LiveChatMessage
        m = db.session.get(LiveChatMessage, b.pinned_message_id) if b.pinned_message_id else None
        if m is None or m.deleted or not self._in_stream(m, b):
            return None
        return {'id': m.id, 'name': m.name, 'role': m.role, 'text': m.text, 'by': b.pinned_by}

    @staticmethod
    def _in_stream(m, b):
        """Whether a message was said in this stream, in any part of it."""
        return b is not None and (m.broadcast_id == b.id or m.broadcast_id in [p.id for p in live.parts_of(b)])

    def _tell_room(self, room, b):
        """Send the room its state now, rather than on the next tick."""
        state = self.room_state(room, b)
        if state != room.last_room:
            room.last_room = state
            self.broadcast(room.uid, {'type': 'room', 'room': state})

    def restriction_for(self, conn, active=None):
        """The timeout or ban that applies to this connection now, or None. They
        apply in every room. `active` is every restriction in force, when the caller
        has read them already (_check_restrictions, for every connection at once)."""
        if conn.role in ('host', 'admin'):
            return None
        return moderation.restriction_for(conn.uid, conn.ip, active)

    def you(self, conn):
        conn.told = self.restriction_for(conn)
        return {'name': conn.name, 'role': conn.role, 'moderator': conn.moderator,
                'read_only': conn.read_only, 'restriction': conn.told}

    def _check_restrictions(self):
        """Tell every chatter whose timeout or ban is not the one they were last told
        of. A moderator lifts one through Flask (api/live_stream.py lift_restriction),
        which only deletes its row: without this the chatter's page would go on saying
        they are banned until it reconnected."""
        if not self.conns:
            return
        active = moderation.active_restrictions()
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
        b = db.session.get(LiveBroadcast, bid)
        parts = [p.id for p in live.parts_of(b)] if b is not None else [bid]
        rows = (M.query.filter(M.broadcast_id.in_(parts), M.deleted.is_(False))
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

    # -- polls and markers ------------------------------------------------

    def _poll_for(self, conn, poll):
        """The poll as this connection may see it. Who hasn't voted sees no results until
        it ends, moderators aside."""
        mine = live_polls.choice_of(poll, conn.uid, conn.ip)
        conn.vote = (poll.id, mine) if mine is not None else None
        return live_polls.as_json(poll, live_polls.counts_of([poll])[poll.id],
                                  results=conn.moderator or mine is not None, mine=mine)

    def _hello_poll(self, conn, room):
        poll = live_polls.latest(room.broadcast_id)
        if poll is None:
            return None
        if poll.closed_at is not None and (datetime.utcnow() - poll.closed_at).total_seconds() > \
                live_polls.SHOW_RESULT_SECONDS:
            return None
        return self._poll_for(conn, poll)

    def _tell_poll(self, room, poll):
        """Send the poll to the room: with the results to moderators and whoever voted, and
        to each with their own vote."""
        room.poll_changed = False
        counts = live_polls.counts_of([poll])[poll.id]

        def sees(c):
            mine = c.vote[1] if c.vote and c.vote[0] == poll.id else None
            return c.moderator or mine is not None, mine
        for results, mine in {sees(c) for c in self.conns if c.ch == room.uid}:
            self.broadcast(room.uid, {'type': 'poll', 'poll': live_polls.as_json(poll, counts, results, mine)},
                           only=lambda c, group=(results, mine): sees(c) == group)

    def _tick_poll(self, room):
        """End the room's poll when its time is up, and pass on the votes since last time."""
        from .models import LivePoll
        if room.poll_id is None:
            return
        poll = db.session.get(LivePoll, room.poll_id)
        if poll is None:
            room.poll_id = None
        elif not live_polls.is_open(poll):
            self._close_poll(room, poll)
        elif room.poll_changed:
            self._tell_poll(room, poll)

    def _close_poll(self, room, poll):
        room.poll_id = None
        live_polls.close(poll)
        self._tell_poll(room, poll)

    def on_vote(self, conn, msg):
        if not self._refresh_role(conn):
            return ACCOUNT_GONE
        room = self.rooms.get(conn.ch)
        b = self._broadcast(room)
        poll = live_polls.latest(b.id) if b is not None else None
        if poll is None or poll.id != msg.get('poll'):
            return self._refuse('poll', 'That poll has ended.')
        if self.restriction_for(conn):
            return {'type': 'you', 'you': self.you(conn)}
        if conn.role == 'guest' and not b.guests_can_chat:
            return self._refuse('guests', 'Only signed-in viewers can vote right now.')
        if self._too_fast(conn):
            return self._refuse('burst', 'Slow down a little.')
        try:
            live_polls.vote(poll, conn.uid, conn.ip, msg.get('choice'))
        except live_polls.PollError as e:
            return self._refuse('poll', str(e))
        room.poll_changed = True
        reply = {'type': 'poll', 'poll': self._poll_for(conn, poll)}
        # Their other windows (the pop-out chat) show the same vote.
        for c in self.conns:
            if c is not conn and c.ch == conn.ch and c.uid == conn.uid and (c.uid is not None or c.ip == conn.ip):
                asyncio.ensure_future(self.send(c, {'type': 'poll', 'poll': self._poll_for(c, poll)}))
        return reply

    def _mark(self, conn, room, b, label):
        if not live_markers.may_mark(conn.role, b):
            return self._refuse('marker', "This stream isn't being saved, so there is nothing to mark."
                                if conn.moderator else 'Only the streamer and moderators can mark a moment.')
        try:
            m = live_markers.add(b, self.offset_ms(room, b), label, conn.uid)
        except live_markers.MarkerError as e:
            return self._refuse('marker', str(e))
        self._tell_markers(room, b, [m])
        return None

    def _tell_markers(self, room, b, markers=None):
        """Tell the room's moderators of the markers they don't know of yet: made or
        changed through Flask by the flag on the player, or `markers`, just made here."""
        now = live_markers.of(b.id) if markers is None else markers
        new = [m for m in now if room.markers.get(m.id, 0) != m.label]
        for m in live_markers.chat_json(new):
            self.broadcast(room.uid, {'type': 'marker', 'marker': m}, only=lambda c: c.moderator)
        room.markers.update({m.id: m.label for m in new})
        if markers is None:
            for gone in set(room.markers) - {m.id for m in now}:
                del room.markers[gone]
                self.broadcast(room.uid, {'type': 'unmarked', 'id': gone}, only=lambda c: c.moderator)

    # -- the streams ------------------------------------------------------

    def _close_stale_on_start(self):
        """Broadcasts a previous run left open or unfinished: carried on with when
        their stream is still going, otherwise ended and made into VODs."""
        from .models import LiveBroadcast
        ready = live.live_paths()
        for b in LiveBroadcast.query.filter(LiveBroadcast.status.in_(('live', 'processing'))).all():
            if (b.status == 'live' and b.user_id is not None and live.path_for(b.user_id) in ready
                    and self.room(b.user_id).broadcast_id is None):
                room = self.room(b.user_id)
                room.broadcast_id = b.id
                poll = live_polls.latest(b.id)
                if poll is not None and poll.closed_at is None:
                    room.poll_id = poll.id
                room.markers = {m.id: m.label for m in live_markers.of(b.id)}
                continue
            if b.status == 'live':
                b.ended_at = b.ended_at or datetime.utcnow()
                b.status = 'processing'
            db.session.commit()
            live_polls.close_all(b.id)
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
        room.poll_id = None
        room.markers = {}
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
        room.poll_id = None
        room.markers = {}
        if b is None:
            return
        # When the stream went away, not when the grace ran out: the recording
        # files that started before then are this broadcast's (finalize).
        b.ended_at = gone_at or datetime.utcnow() - timedelta(seconds=END_GRACE_SECONDS)
        if b.ended_at < b.started_at:
            b.ended_at = datetime.utcnow()
        b.status = 'processing'
        db.session.commit()
        live_polls.close_all(b.id)
        logger.info(f"Live: stream ended in room u{room.uid}, broadcast {b.id}")
        # With the room's path: the broadcast no longer names its account if that
        # was deleted while it streamed.
        self.finalizer.submit(self._finalize, b.id, room.path)

    def _tick_room(self, room, mtx, conf, mode, sessions, sizes_ready=()):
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

        # Named for the stream, so that its next part doesn't start them again.
        name = live.stream_key(b) if b is not None else None
        room.edge.sync(name, mode == 'bucket', ready)
        room.ladder.tick(name, conf, mode, ready, (mtx or {}).get('height'),
                         sessions, sizes_ready)

        viewers = 0
        if b is not None and mode == 'bucket':
            viewers = room.edge.viewer_count()
            fresh = room.edge.take_new_views()
            if fresh or viewers > (b.peak_viewers or 0):
                b.views = (b.views or 0) + fresh
                b.peak_viewers = max(b.peak_viewers or 0, viewers)
                db.session.commit()
        elif b is not None and ready:
            mine = [s for s in sessions if live.watched_uid(s.get('path')) == room.uid]
            viewers = live.count_viewers(mine)
            new = {live.session_viewer(s) for s in mine} - {None} - room.sessions_seen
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
        if b is not None:
            self._tick_poll(room)
            self._tell_markers(room, b)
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

    def _guard_disk(self):
        """Keep the recordings from filling the disk. When they take most of it, what is
        recorded is saved and moved to the S3 bucket, and recording goes on (_split_all).
        When there is no storage for that, or only the room left that making the VODs takes
        (live_streaming.disk_floor), every stream stops being recorded: they fill the same
        disk. A stream stopped here isn't recorded again, however much room there is later,
        so that its VODs have no hole."""
        if not live.vods_allowed():
            return
        recorded = [(room, b) for room in self.rooms.values()
                    for b in (self._broadcast(room),) if b is not None and b.recording_stopped_at is None]
        if not recorded:
            return
        free, floor = live.disk_free(self.app), live.disk_floor(self.app)
        why = f'{free:,} bytes are free on the disk, and {floor:,} are kept free'
        if free >= floor:
            if not self._time_to_split(recorded, free, floor):
                return
            if storage_usage.room_for_recordings():
                self._split_all(recorded)
                return
            why = 'the library would go over its storage limit (STORAGE_LIMIT_GB)'
        for room, b in recorded:
            b.recording_stopped_at = room.gone_at or datetime.utcnow()
            logger.warning(f"Live: stopped recording room u{room.uid}, broadcast {b.id}: {why}. The stream goes on.")
        db.session.commit()
        for room, b in recorded:
            if b.save:
                self.broadcast(room.uid, {'type': 'notice', 'text': RECORDING_STOPPED_TEXT},
                               only=lambda c: c.role in ('host', 'admin'))

    def _time_to_split(self, recorded, free, floor):
        """Whether what is recorded should go to the S3 bucket now: it takes SPLIT_SHARE of
        the room there is for it, or, on a small disk, ten more minutes of every stream
        (one more file each) would fill it before what was saved has moved."""
        from . import remote_storage
        if not remote_storage.enabled(self.app):
            return False
        sizes = {room.path: [] for room, _ in recorded}
        for p, size in live.recorded_files(self.app).items():
            path = p.parent.relative_to(live.live_root(self.app) / 'rec').as_posix()
            if path in sizes:
                sizes[path].append(size)
        taken = sum(map(sum, sizes.values()))
        soon = floor + sum(max(s, default=0) for s in sizes.values())
        if taken < SPLIT_SHARE * (taken + free) and not (free < soon and taken >= (taken + free) / 2):
            return False
        # What was split off before comes first: its room isn't free yet.
        from .models import LiveBroadcast
        before = LiveBroadcast.query.filter(LiveBroadcast.part.isnot(None), LiveBroadcast.status.in_(
            ('processing', 'ready')), LiveBroadcast.ended_at > datetime.utcnow() - timedelta(days=1)).all()
        return not any(live.was_split_off(b) and (
            b.status == 'processing' or remote_storage.vod_local_path(b.id, self.app).is_file()) for b in before)

    def _split_all(self, recorded):
        for room, b in recorded:
            if room.gone_since is not None:
                continue
            self._flush_watching(room, b)
            new = live.split(b)
            if new is None:
                continue
            new.peak_viewers = room.viewers
            db.session.commit()
            room.broadcast_id = new.id
            room.markers = {m.id: m.label for m in live_markers.of(new.id)}
            logger.info(f"Live: saving part {b.part} of the stream in room u{room.uid}, broadcast {b.id}, and going "
                        f"on in broadcast {new.id}")
            self.finalizer.submit(self._finalize, b.id, room.path)

    def _sync_recording(self):
        """Have MediaMTX record every path but those whose recording was stopped. It is asked
        first what it was told before, by a run of this service that has ended."""
        if self.unrecorded is None:
            self.unrecorded = live.unrecorded_paths()
            if self.unrecorded is None:
                return
        stopped = {room.path for room in self.rooms.values()
                   for b in (self._broadcast(room),) if b is not None and b.recording_stopped_at is not None}
        for path in stopped - self.unrecorded:
            if live.set_recording(path, False):
                self.unrecorded.add(path)
        for path in self.unrecorded - stopped:
            if live.set_recording(path, True):
                self.unrecorded.discard(path)

    def tick(self):
        """One look at MediaMTX, for every room."""
        conf = live.settings()
        states = live.paths_state()
        mode = live.delivery(conf, self.app)
        ready = live.live_paths(states) if states is not None else set()
        for path in ready:
            self.room(live.uid_from_path(path))
        sessions = live.hls_sessions() if mode == 'direct' and ready else []
        sizes_ready = live.size_paths_ready() if mode == 'direct' and self.sizes_made() else set()

        total, per_room = 0, {}
        for uid, room in list(self.rooms.items()):
            mtx = None if states is None else states.get(room.path) or {
                'ready': False, 'ready_time': None, 'tracks': [], 'inbound_bytes': 0}
            self._stop_if_not_allowed(room, bool(mtx and mtx['ready']))
            b = self._tick_room(room, mtx, conf, mode, sessions, sizes_ready)
            total += room.viewers
            if room.viewers:
                per_room[str(uid)] = room.viewers
            if (b is None and not room.broadcast_id and not room.edge.running
                    and not any(c.ch == uid for c in self.conns)):
                # Nothing going on there: let it go until it is needed again.
                del self.rooms[uid]
        if states is not None:
            self._guard_disk()
            self._sync_recording()
        try:
            live.write_now({'delivery': mode, 'viewers': total, 'rooms': per_room,
                            'sizes': {str(uid): r.ladder.heights() for uid, r in self.rooms.items() if r.ladder.sizes},
                            'sizes_full': bool(conf['qualities']) and live_ladder.full(self.app, conf, self.sizes_made())},
                           self.app)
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

        if time.time() - self.last_tidy > CAPTURE_TIDY_SECONDS:
            self.last_tidy = time.time()
            live_clips.tidy(self.app)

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
            edges = [e for r in list(self.rooms.values())
                     for e in (r.edge, *(s.edge for s in r.ladder.sizes.values() if s.edge is not None)) if e.running]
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
        if self._too_fast(conn):
            return self._refuse('burst', 'Slow down a little.')
        command = re.match(r'/marker(?:\s+(.*))?$', text, re.I)
        if command:
            return self._mark(conn, room, b, command.group(1))
        now = time.monotonic()
        if not conn.moderator:
            if conn.role == 'guest' and not b.guests_can_chat:
                return self._refuse('guests', 'Only signed-in viewers can chat right now.')
            if b.emoji_only and not is_emoji_only(text):
                return self._refuse('emoji', 'Emote-only mode is on: emotes and emoji only.')
            if b.slow_mode and now - conn.last_sent < b.slow_mode:
                wait = int(b.slow_mode - (now - conn.last_sent)) + 1
                return self._refuse('slow', f'Slow mode: wait {wait}s.')
            if moderation.blocked(text, moderation.settings()['blocked_words']):
                return self._refuse('blocked', moderation.BLOCKED_TEXT)
        conn.last_sent = now
        offset = self.offset_ms(room, b)
        m = LiveChatMessage(broadcast_id=b.id, offset_ms=offset, created_at=datetime.utcnow(),
                            user_id=conn.uid, name=conn.name, role=conn.role,
                            ip=conn.ip if conn.uid is None else None, text=text)
        db.session.add(m)
        db.session.commit()
        avatar = live.avatars_for([conn.uid]).get(conn.uid)
        self.broadcast(conn.ch, {'type': 'msg', 'message': self.message_json(m, avatar)})
        return None

    @staticmethod
    def _too_fast(conn):
        """The burst limit, for messages and votes alike. Counts this one when it isn't."""
        now = time.monotonic()
        conn.recent = [t for t in conn.recent if now - t < BURST[1]]
        if len(conn.recent) >= BURST[0]:
            return True
        conn.recent.append(now)
        return False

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
        # Nor on a website that is for administrators only now: there they are a visitor.
        if user is None or user.disabled or (not user.admin and website.admins_only()):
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
        from .models import LiveChatMessage, User
        try:
            m = db.session.get(LiveChatMessage, int(message_id))
        except (TypeError, ValueError):
            return None, self._refuse('target', 'That message is gone.')
        room = self.rooms.get(mod.ch)
        if m is None or room is None or not self._in_stream(m, self._broadcast(room)):
            return None, self._refuse('target', 'That message is gone.')
        if RANK.get(m.role, 0) >= RANK[mod.role]:
            return None, self._refuse('rank', "You can't moderate that person.")
        # Nor who moderates the rooms in Hearth, where it holds too.
        target = db.session.get(User, m.user_id) if action != 'delete' and m.user_id is not None else None
        if (action != 'delete' and live.role_for(self._account(mod)) != 'admin'
                and ((m.role == 'mod' and mod.role == 'host') or moderation.is_moderator(target, permissions.MODERATE_ROOMS))):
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
            b = self._broadcast(self.rooms.get(mod.ch))
            q = M.query.filter(M.broadcast_id.in_([p.id for p in live.parts_of(b)] if b else [m.broadcast_id]),
                               M.deleted.is_(False))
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
            self._tell_room(room, b)
            return None
        if action == 'unban':
            r = db.session.get(R, msg.get('restriction')) if msg.get('restriction') else None
            if r is not None and not moderation.may_lift(self._account(conn), r):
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
            M.query.filter(M.broadcast_id.in_([p.id for p in live.parts_of(b)]), M.deleted.is_(False)).update(
                {'deleted': True}, synchronize_session=False)
            db.session.commit()
            self.broadcast(conn.ch, {'type': 'cleared', 'by': conn.name})
            self._tell_room(room, b)
            return None
        if action == 'pin':
            try:
                m = db.session.get(M, int(msg.get('id')))
            except (TypeError, ValueError):
                m = None
            if m is None or m.deleted or not self._in_stream(m, b):
                return self._refuse('target', 'That message is gone.')
            b.pinned_message_id, b.pinned_by = m.id, conn.name
            db.session.commit()
            self._tell_room(room, b)
            return None
        if action == 'unpin':
            b.pinned_message_id = b.pinned_by = None
            db.session.commit()
            self._tell_room(room, b)
            return None
        if action == 'poll':
            if not live.settings()['chat_enabled']:
                return self._refuse('off', 'Chat is turned off.')
            if not features.enabled('live_polls'):
                return self._refuse('poll', 'Polls are turned off on this server.')
            try:
                poll = live_polls.start(b, self.offset_ms(room, b), msg.get('question'), msg.get('options'),
                                        msg.get('seconds'), conn.uid)
            except live_polls.PollError as e:
                return self._refuse('poll', str(e))
            room.poll_id = poll.id
            self._tell_poll(room, poll)
            return None
        if action == 'end_poll':
            poll = live_polls.latest(b.id)
            if poll is not None and poll.closed_at is None:
                self._close_poll(room, poll)
            return None
        if action in ('delete', 'timeout', 'ban'):
            m, err = self._target(conn, msg.get('id'), action)
            if err:
                return err
            if action == 'delete':
                m.deleted = True
                db.session.commit()
                self.broadcast(conn.ch, {'type': 'deleted', 'ids': [m.id]})
                if b.pinned_message_id == m.id:
                    self._tell_room(room, b)
                return None
            if action == 'timeout':
                try:
                    seconds = int(msg.get('seconds') or 600)
                except (TypeError, ValueError):
                    seconds = 600
                if seconds not in TIMEOUT_CHOICES:
                    seconds = 600
                return self._restrict(conn, m, 'timeout', seconds)
            reply = self._restrict(conn, m, 'ban')
            self._tell_room(room, b)
            return reply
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
                             'history': self.history(room), 'poll': self._hello_poll(conn, room),
                             'markers': (live_markers.chat_json(live_markers.of(room.broadcast_id))
                                         if conn.moderator and room.broadcast_id else []),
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
                        elif msg.get('type') == 'vote':
                            reply = self.on_vote(conn, msg)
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
            edge = room.edge
            if m.group(2):
                size = room.ladder.sizes.get(int(m.group(2)))
                if size is None or size.edge is None:
                    return connection.respond(HTTPStatus.NOT_FOUND, 'Not made now\n')
                edge = size.edge
            status, body = edge.serve(url.query, self.versions[uid])
            resp = connection.respond(HTTPStatus(status), body)
            if status == 200:
                del resp.headers['Content-Type']
                resp.headers['Content-Type'] = 'application/vnd.apple.mpegurl'
            resp.headers['Cache-Control'] = 'no-store'
            return resp
        m = SIZE_PATH_RE.match(url.path)
        if m:
            return connection.respond(*self._ask_size(int(m.group(1)), int(m.group(2)), url.query))
        return None

    def _ask_size(self, uid, height, query):
        """(status, body) for Flask, which checked the viewer who picked this size. nginx
        doesn't pass this path on, and the key keeps out anything else on the machine."""
        key = (parse_qs(query or '').get('key') or [''])[0]
        with self.app.app_context():
            if not key or not secrets.compare_digest(key.encode(), live.relay_key(self.app).encode()):
                return HTTPStatus.FORBIDDEN, 'Forbidden\n'
            conf = live.settings()
            room = self.rooms.get(uid)
            state = 'off'
            if room is not None:
                state = room.ladder.ask(height, room.broadcast_id, conf, live.delivery(conf, self.app),
                                        live_ladder.full(self.app, conf, self.sizes_made()))
        return HTTPStatus.OK, json.dumps({'state': state})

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
