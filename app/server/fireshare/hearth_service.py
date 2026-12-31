"""The Hearth service: `fireshare hearth-service`, started by entrypoint.sh beside LiveKit
when ENABLE_HEARTH is on.

One asyncio process with Hearth's WebSocket, on 127.0.0.1:5006, which nginx
exposes as /_hearth/. A device connects with its token in the Authorization header, checked
before the connection is accepted. A request with an Origin header is refused: that is a
web page, and none has business here.

It carries the messages of the rooms, voice rooms' chat too, and once a second it looks at the database and
at LiveKit, and
- closes the connections of devices that were signed out, and of accounts that were
  disabled or lost use_rooms, and tells everyone about changes to rooms and people;
- removes from voice whoever may no longer be there: LiveKit lets in anyone with a token
  and knows nothing of what happens to the account after.

It passes on private messages between two people, which it can't read (private_messages.py).

It also introduces the apps that connect to each other directly (hearth.routes()): it passes on
what they need to find each other, between two people in the same voice room and nobody else.
What they then send never comes here. Without LiveKit it is also this service that lets people
into voice. The same look every second ends what may no longer be: whoever it takes out of a
room is gone from the list everyone gets, and the others' apps drop them.

Looking, and not being told, means there is no way in for a notice to be forged on and
none to be missed.

Messages from the app are JSON objects with a "type":
  send   {room, text, reply_to?, media?: {type, id}, nonce?}
  edit   {id, text}
  delete {id}
  react  {id, emoji, on}
  pin    {id, on}                      moderators, and who may manage rooms
  read   {room, id}
  typing {room}
  status {status}                      online, away, or invisible: shown as offline
  idle   {idle}                        whether nobody is at this device now
  mod    {action: timeout, user, seconds} / {action: ban, user} / {action: lift, user}
         / {action: kick, user}        out of voice, where that is direct
  voice  {on, room, muted}             into voice and out of it, where that is direct
  share  {on, room}                    a screen that goes directly
  watch  {on, user}                    whose screen is watched directly
  signal {to, data}                    to the app someone in the same voice room is in it with
  private_ready {ed}                   this device takes private messages, with these keys
  private_send {id, to, seen, copies: [{device, kind, body}], file?, more?}   file: an upload it
                                       sends. more: other copies of it follow
  private_got  {mail}                  has them, so they go from here
  private_told {receipts}              knows what became of them
To the app:
  hello    {rooms, people, voice, me, routes, stun}  on connect
  message  {message, quoted?, nonce?}  quoted: what it replies to. nonce: only to who sent it
  edited   {message} / deleted {id, room}
  reactions {id, room, reactions}      all of them, after a change
  pinned   {id, room, pinned}
  rooms    {rooms}                     made, renamed, moved or deleted
  people   {people}                    everyone who may use rooms, and who is online or away
  voice    {voice}                     who is in each voice room
  me       {me}                        this account's own permissions or restriction
  typing   {room, user}
  read     {room, id}                  this account read it on another device
  signal   {from, data}
  voice_end {why, text}                removed, elsewhere, or refused
  share_end {text}                     what is shared directly has to stop
  share_need {server}                  whether someone needs it to come over this server too
  private  {mail: [{n, id, user, device, kind, body, at, file}]}   what waits for this device
  private_sent {id}                    it waits here now for whom it is for
  private_receipts {receipts: [{n, id, device, is}]}         taken, or expired
  private_devices {}                   the PCs of this account changed
  error    {code, text, nonce?}
"""
import asyncio
import json
import logging
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from http import HTTPStatus

from . import db, device_tokens, hearth, logger, moderation, private_messages
from . import permissions as perms

LOOK_SECONDS = 1.0
MAX_MESSAGE = 16 * 1024
CONNECTIONS_PER_ACCOUNT = 5
MAX_CONNECTIONS = 500
# At most this many of anything in this many seconds, and of messages among them.
BURST_ALL = (60, 10.0)
# Two apps that connect directly send each other many small ones at once, and someone who joins
# a full room does that with everyone in it. These count apart.
BURST_SIGNAL = (1000, 10.0)
BURST_SEND = (5, 5.0)
BURST_PRIVATE = (12, 5.0)
TIMEOUTS = (60, 300, 600, 3600, 86400)
STATUSES = ('online', 'away', 'invisible')
SWEEP_SECONDS = 3600
SEND_TIMEOUT = 10
# What is direct lasts this long after its device's connection was cut: the app comes back, and
# the sound and the picture never went through here.
GRACE_SECONDS = 15
# LiveKit starts along with this, and first finds the server's public address. Not answering
# yet is only worth a warning after this long.
LIVEKIT_START_SECONDS = 30
# What someone without one of these is told they may not do.
TO = {perms.WRITE_IN_ROOMS: 'write in rooms', perms.USE_VOICE: 'use voice', perms.PRIVATE_MESSAGES: 'send private messages'}


class Conn:
    __slots__ = ('ws', 'uid', 'device', 'all', 'signals', 'sent', 'typing', 'idle', 'private', 'after', 'busy')

    def __init__(self, ws, uid, device):
        self.ws = ws
        self.uid = uid
        self.device = device
        self.all = []
        self.signals = []
        self.sent = []
        self.typing = 0.0
        self.idle = False
        # The PrivateDevice this is, once it said so; the last copy it was given, and whether it
        # still has to say that it has those.
        self.private = None
        self.after = 0
        self.busy = False


def too_fast(stamps, limit):
    """Counts this one, unless it is one too many."""
    now = time.monotonic()
    stamps[:] = [t for t in stamps if now - t < limit[1]]
    if len(stamps) >= limit[0]:
        return True
    stamps.append(now)
    return False


def clean_text(value):
    """A message as it is kept: line breaks stay, other control characters and the marks
    that reorder text go."""
    if not isinstance(value, str) or len(value) > hearth.MAX_TEXT * 2:
        return None
    lines = value.replace('\r\n', '\n').replace('\r', '\n').split('\n')
    text = '\n'.join(perms._CONTROL_CHARS.sub('', line.replace('\t', ' ')).rstrip() for line in lines).strip()
    while '\n\n\n' in text:
        text = text.replace('\n\n\n', '\n\n')
    return text


def is_emoji(value):
    """Whether it is one emoji, or a sequence that makes one, and no words. Newer emoji than
    this Python knows are taken by their place in Unicode."""
    if not isinstance(value, str) or not 1 <= len(value) <= 16:
        return False
    picture = False
    for i, c in enumerate(value):
        code = ord(c)
        if unicodedata.category(c) == 'So' or 0x1F000 <= code <= 0x1FAFF or c in '\u203c\u2049\u20e3':
            picture = True
        elif c in '0123456789#*':
            # Only as a keycap: the digit, then the marks that make it one.
            if i or value[1:] not in ('\ufe0f\u20e3', '\u20e3'):
                return False
        elif not (c in '\u200d\ufe0f' or 0xE0020 <= code <= 0xE007F):
            return False
    return picture


class HearthService:
    def __init__(self, app):
        self.app = app
        self.conns = set()
        self.pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix='hearth')
        # What everyone was last told, to tell them only of changes.
        self.rooms = None
        self.people = None
        self.voice = {}
        self.me = {}
        self.livekit_down = False
        # Until when LiveKit may still be starting. None once it has answered.
        self.livekit_starting = time.monotonic() + LIVEKIT_START_SECONDS
        self.swept = None
        # What goes from app to app, as those apps say: {(uid, 'voice' | 'share') or
        # (uid, 'watch', whose): what in_voice() has of a participant, and `room`}.
        self.direct = {}
        # {uid: (room, device)} of who is in voice through LiveKit, as last looked.
        self.where = {}
        # Who shares a screen, as last looked. None before the first look.
        self.sharers = None
        # Whose direct screen someone watches over LiveKit, which it then has to be sent to.
        self.needs = set()
        self.soon = asyncio.Event()
        # {uid: its PCs that take private messages, and what was said of them}, as last looked.
        self.pcs = {}
        # The receipts of files that were passed on already.
        self.fetched = set()

    # -- what there is ----------------------------------------------------

    def _rooms(self):
        conf = hearth.settings()
        return [r.json() | {'people_limit': hearth.people_limit(r, conf) if r.kind == 'voice' else None}
                for r in hearth.visible_rooms(conf)]

    def _people(self):
        """Everyone who may use the rooms, with whether they are connected. Who chose to
        look offline does, to the others and in their own list alike. Who left every device
        they are connected with is away, whatever they chose."""
        from .models import User
        connected = {c.uid for c in self.conns}
        here = {c.uid for c in self.conns if not c.idle}

        def shown(u):
            online = u.id in connected and u.presence != 'invisible'
            return {'online': online, 'away': online and (u.presence == 'away' or u.id not in here)}
        return [{'id': u.id, 'username': u.username, 'name': u.name, 'avatar_url': u.avatar_url(),
                 'role': moderation.badge(u), **shown(u)}
                for u in User.query.filter(User.disabled.isnot(True)).order_by(db.func.lower(User.username)).all()
                if u.can(perms.USE_ROOMS)]

    @staticmethod
    def _me(user, conf=None):
        from .api.desktop import me_json
        return me_json(user, conf)

    # -- sending ------------------------------------------------------------

    async def send(self, conn, payload):
        try:
            await asyncio.wait_for(conn.ws.send(json.dumps(payload)), SEND_TIMEOUT)
        except Exception:
            # Gone, or too slow to keep: its app reconnects and catches up.
            asyncio.ensure_future(self._close(conn, 1011, 'too slow'))

    @staticmethod
    async def _close(conn, code, reason):
        try:
            await conn.ws.close(code, reason)
        except Exception:
            pass

    def tell(self, payload, only=None):
        for c in list(self.conns):
            if only is None or only(c):
                asyncio.ensure_future(self.send(c, payload))

    # -- the look around, every second ------------------------------------

    def _check_devices(self):
        """Close the connections of devices and accounts that may no longer have one."""
        from .models import AppSession, User
        if not self.conns:
            return
        now = datetime.utcnow()
        good = {s.id: s.user_id for s in AppSession.query.filter(AppSession.id.in_({c.device for c in self.conns})).all()
                if device_tokens.is_current(s, now)}
        users = {u.id: u for u in User.query.filter(User.id.in_({c.uid for c in self.conns})).all()}
        for c in list(self.conns):
            user = users.get(c.uid)
            if good.get(c.device) != c.uid or user is None or user.disabled:
                self.conns.discard(c)
                asyncio.ensure_future(self._close(c, 4401, 'signed out'))
            elif not user.can(perms.USE_ROOMS):
                self.conns.discard(c)
                asyncio.ensure_future(self._close(c, 4403, 'no rooms'))
        conf = hearth.settings()
        for uid in {c.uid for c in self.conns}:
            me = self._me(users[uid], conf)
            if self.me.get(uid) != me:
                known = uid in self.me
                self.me[uid] = me
                if known:
                    self.tell({'type': 'me', 'me': me}, only=lambda c, uid=uid: c.uid == uid)
        for uid in set(self.me) - {c.uid for c in self.conns}:
            del self.me[uid]

    def look(self):
        self._check_devices()
        found = self._rooms()
        if found != self.rooms:
            first, self.rooms = self.rooms is None, found
            if not first:
                self.tell({'type': 'rooms', 'rooms': found})
        people = self._people()
        if people != self.people:
            self.people = people
            self.tell({'type': 'people', 'people': people})
        self._look_at_pcs()
        self._look_at_files()

    def _look_at_pcs(self):
        """Tell someone's own PCs when another is added, approved or gone."""
        from .models import PrivateDevice
        uids = {c.uid for c in self.conns if c.private is not None}
        now = {uid: [] for uid in uids}
        if uids:
            for uid, *about in db.session.query(PrivateDevice.user_id, PrivateDevice.id, PrivateDevice.approvals, PrivateDevice.files).filter(
                    PrivateDevice.user_id.in_(uids)).order_by(PrivateDevice.id).all():
                now[uid].append(about)
        for uid in uids:
            if uid in self.pcs and self.pcs[uid] != now[uid]:
                self.tell({'type': 'private_devices'}, only=lambda c, uid=uid: c.uid == uid and c.private is not None)
        self.pcs = now

    def _look_at_files(self):
        """Tell who sent a file that a PC has it now, which that said to Flask."""
        found = private_messages.files_taken({c.private for c in self.conns if c.private is not None})
        for device_id in {d for n, d in found.items() if n not in self.fetched}:
            self._tell_receipts(device_id)
        self.fetched = set(found)

    def _direct_now(self):
        """What is direct, without what belongs to devices that have been gone a while."""
        here, now = {c.device for c in self.conns}, time.monotonic()
        for key, it in list(self.direct.items()):
            if it['device'] in here:
                it['seen'] = now
            elif now - it['seen'] > GRACE_SECONDS:
                del self.direct[key]
        return list(self.direct.values())

    def _end_direct(self, it, why='removed', text=''):
        """Over for good, unless another took its place meanwhile."""
        if self.direct.get(it['key']) is not it:
            return
        del self.direct[it['key']]
        if it['kind'] == 'voice':
            self.tell({'type': 'voice_end', 'why': why, 'text': text}, only=lambda c: c.device == it['device'])
        elif it['kind'] == 'share':
            self.tell({'type': 'share_end', 'text': text}, only=lambda c: c.device == it['device'])
        self.soon.set()

    def _look_at_voice(self, direct=(), gone=None):
        """In a thread: who is in voice, once whoever may not be is removed. None when
        LiveKit can't be asked. What of `direct` may not be goes on `gone`, for the caller."""
        from .models import AppSession, User
        with self.app.app_context():
            try:
                conf = hearth.settings()
                try:
                    present = hearth.in_voice(self.app)
                except (hearth.LiveKitError, RuntimeError):
                    # Not started at all with HEARTH_VOICE=false.
                    if conf['voice']:
                        raise
                    present = {}
                for it in direct:
                    present.setdefault(it['room'], []).append(it)
                if not present:
                    self.where, self.needs, self.sharers = {}, set(), set()
                    return {}
                everyone = [p for people in present.values() for p in people]
                now = datetime.utcnow()
                devices = {s.id: s.user_id for s in AppSession.query.filter(
                    AppSession.id.in_({p['device'] for p in everyone if p['device'] is not None})).all()
                    if device_tokens.is_current(s, now)}
                users = {u.id: u for u in User.query.filter(User.id.in_({p['uid'] for p in everyone if p['uid']})).all()}
                held = {r.user_id for r in moderation.active_restrictions()}
                # None with voice turned off, which closes the ones people are in.
                voice_rooms = {r.id: r for r in hearth.visible_rooms(conf) if r.kind == 'voice'}
                may_share = hearth.may_share(conf)
                last = {}  # the room each account joined last, which is the one it is in
                for room_id, people in present.items():
                    for p in people:
                        if p['kind'] == 'voice' and p['joined'] >= last.get(p['uid'], (-1, None))[0]:
                            last[p['uid']] = (p['joined'], room_id)
                out, where, needs, stays = {}, {}, set(), {}
                for room_id, people in present.items():
                    if room_id not in voice_rooms:
                        if gone is not None:
                            gone.extend(p for p in people if p.get('key'))
                        if any(not p.get('key') for p in people) or not people:
                            hearth.close_voice(room_id, self.app)
                        continue
                    stays[room_id] = [p for p in people
                                      if self._may_stay(p, room_id, users.get(p['uid']), devices, held, last)
                                      and (may_share or p['kind'] != 'share')]
                self._keep_limits(stays, voice_rooms, conf)
                for room_id, stay in stays.items():
                    for p in present[room_id]:
                        if any(p is s for s in stay):
                            continue
                        if p.get('key'):
                            if gone is not None:
                                gone.append(p)
                        else:
                            logger.info(f"Hearth: {p['identity']} may not be in voice room {room_id}; removing")
                            hearth.remove(room_id, p['identity'], self.app)
                    sharing = {p['uid'] for p in stay if p['kind'] == 'share' and p['sending']}
                    watching = {p['uid'] for p in stay if p['kind'] == 'watch'}
                    where.update({p['uid']: (room_id, p['device']) for p in stay if p['kind'] == 'voice'})
                    # An app from before there was a choice doesn't say whose screen it is after.
                    over_here = {p['of'] for p in stay if p['kind'] == 'watch' and not p.get('key')}
                    needs |= {p['uid'] for p in stay if p['kind'] == 'share' and p.get('key')
                              and (p['uid'] in over_here or None in over_here)}
                    who = [{'user': p['uid'], 'muted': p['muted'], 'sharing': p['uid'] in sharing,
                            'watching': p['uid'] in watching, 'since': p['joined']}
                           for p in stay if p['kind'] == 'voice']
                    if who:
                        out[room_id] = sorted(who, key=lambda w: (w['since'], w['user']))
                self.where, self.needs = where, needs
                return out
            except (hearth.LiveKitError, RuntimeError) as e:
                if self.livekit_starting is not None and time.monotonic() < self.livekit_starting:
                    return None
                if not self.livekit_down:
                    logger.warning(f'Hearth: LiveKit is not answering: {e}')
                self.livekit_down = True
                return None
            finally:
                db.session.remove()

    def _keep_limits(self, stays, rooms, conf):
        """Take out of `stays`, {room: who may be there}, the last to come past the limits on
        people and on shared screens. Flask looks at those before it gives someone a token, but
        several can have one at once, and it doesn't know of screens that go directly. Whoever
        was there at the last look stays, so a limit made lower ends nothing that is going."""
        first = self.sharers is None

        def too_many(joined, known, most):
            """Of {uid: when}, the newest of those not `known`, as many as are past `most`."""
            over = len(joined) - most
            new = [] if first or over <= 0 else sorted((at, uid) for uid, at in joined.items() if uid not in known)
            return {uid for _, uid in new[-over:]} if new else set()

        for room_id, stay in stays.items():
            out = too_many({p['uid']: p['joined'] for p in stay if p['kind'] == 'voice'},
                           {uid for uid, (room, _) in self.where.items() if room == room_id},
                           hearth.people_limit(rooms[room_id], conf))
            stays[room_id] = [p for p in stay if p['uid'] not in out]
        sharing = {}
        for p in (p for stay in stays.values() for p in stay if p['kind'] == 'share'):
            # One screen can go both directly and over LiveKit.
            sharing[p['uid']] = min(p['joined'], sharing.get(p['uid'], p['joined']))
        out = too_many(sharing, self.sharers or (), conf['max_shares']) if conf['max_shares'] else set()
        for room_id, stay in stays.items():
            stays[room_id] = [p for p in stay if p['kind'] != 'share' or p['uid'] not in out]
        self.sharers = set(sharing) - out

    @staticmethod
    def _may_stay(p, room_id, user, devices, held, last):
        if user is None or user.disabled or not user.can(perms.USE_VOICE) or user.id in held:
            return False
        if devices.get(p['device']) != user.id:
            return False
        if p['kind'] == 'share' and not user.can(perms.SHARE_SCREEN):
            return False
        # In one room at a time, and sharing or watching only where they are in voice.
        return last.get(user.id, (0, None))[1] == room_id

    def sweep(self):
        """Delete the messages past the time they are kept."""
        from .models import RoomMessage as M
        conf = hearth.settings()
        days, gone = conf['keep_messages_days'], private_messages.sweep(conf)
        if gone:
            logger.info(f'Hearth: {gone} private message(s) were not picked up in time')
            for c in list(self.conns):
                if c.private is not None:
                    self._tell_receipts(c.private)
        if days:
            from .api.rooms import forget_reactions
            old = M.created_at < datetime.utcnow() - timedelta(days=days)
            forget_reactions(old)
            gone = M.query.filter(old).delete(synchronize_session=False)
            db.session.commit()
            if gone:
                logger.info(f'Hearth: deleted {gone} message(s) older than {days} day(s)')

    async def watch(self):
        while True:
            started = time.monotonic()
            with self.app.app_context():
                try:
                    self.look()
                    if self.swept is None or started - self.swept > SWEEP_SECONDS:
                        self.swept = started
                        self.sweep()
                except Exception as e:
                    db.session.rollback()
                    logger.error(f'Hearth: the look around failed: {e}')
                finally:
                    db.session.remove()
            self.soon.clear()
            gone = []
            try:
                voice = await asyncio.get_running_loop().run_in_executor(
                    self.pool, self._look_at_voice, self._direct_now(), gone)
            except Exception as e:
                logger.error(f'Hearth: looking at voice failed: {e}')
                voice = None
            if voice is not None:
                self.livekit_down, self.livekit_starting = False, None
                if voice != self.voice:
                    self.voice = voice
                    self.tell({'type': 'voice', 'voice': voice})
                self._tell_needs()
            for it in gone:
                self._end_direct(it)
            # Sooner when someone joined or left directly, which LiveKit's own can't tell of.
            try:
                await asyncio.wait_for(self.soon.wait(), max(0.1, LOOK_SECONDS - (time.monotonic() - started)))
                await asyncio.sleep(0.05)
            except asyncio.TimeoutError:
                pass

    def _tell_needs(self):
        for it in self.direct.values():
            server = it['uid'] in self.needs
            if it['kind'] == 'share' and it['server'] != server:
                it['server'] = server
                self.tell({'type': 'share_need', 'server': server}, only=lambda c, it=it: c.device == it['device'])

    # -- what the app asks for ---------------------------------------------

    @staticmethod
    def _no(code, text, nonce=None):
        return {'type': 'error', 'code': code, 'text': text, **({'nonce': nonce} if nonce else {})}

    def _speaker(self, conn, nonce=None, may=perms.WRITE_IN_ROOMS):
        """(the account, None) when it may do this now, else (None, the refusal)."""
        from .models import AppSession, User
        user = db.session.get(User, conn.uid)
        session = db.session.get(AppSession, conn.device)
        if user is None or not user.can(perms.USE_ROOMS) or session is None or session.user_id != user.id:
            return None, self._no('forbidden', 'You can\'t use rooms here any more.', nonce)
        if not user.can(may):
            return None, self._no('forbidden', f'You don\'t have permission to {TO[may]} here.', nonce)
        restriction = moderation.restriction_for(user.id, None)
        if restriction:
            text = 'You\'re banned from chat here.' if restriction['kind'] == 'ban' else 'You\'re timed out. Try again later.'
            return None, self._no('restricted', text, nonce)
        return user, None

    def _words_ok(self, user, text):
        return (moderation.is_moderator(user, perms.MODERATE_ROOMS)
                or not moderation.blocked(text, moderation.settings()['blocked_words']))

    def _media(self, value):
        """(type, id) of the library item to post, (None, None) for none, or False when it
        isn't one. Whether each reader may see it is asked when they do."""
        from .models import Image, Video
        if value is None:
            return None, None
        if (not isinstance(value, dict) or not all(isinstance(value.get(k), str) for k in ('type', 'id'))
                or len(value['id']) > 32):
            return False
        model = {'video': (Video, Video.video_id), 'image': (Image, Image.image_id)}.get(value.get('type'))
        if model is None or model[0].query.filter(model[1] == value['id']).first() is None:
            return False
        return value['type'], value['id']

    def on_send(self, conn, msg):
        from .api.rooms import message_json, users_of
        from .models import Room, RoomMessage
        nonce = msg.get('nonce') if isinstance(msg.get('nonce'), str) and len(msg['nonce']) <= 40 else None
        user, refusal = self._speaker(conn, nonce)
        if refusal:
            return refusal
        room = db.session.get(Room, msg['room']) if type(msg.get('room')) is int else None
        if room is None or (room.kind == 'voice' and not hearth.settings()['voice']):
            return self._no('room', 'That room is gone.', nonce)
        text = clean_text(msg.get('text') or '')
        if text is None or len(text) > hearth.MAX_TEXT:
            return self._no('long', f'Messages can be {hearth.MAX_TEXT} characters at most.', nonce)
        media = self._media(msg.get('media'))
        if media is False:
            return self._no('media', 'That clip is no longer in the library.', nonce)
        if not text and media[0] is None:
            return None
        if too_fast(conn.sent, BURST_SEND):
            return self._no('fast', 'Slow down a little.', nonce)
        if not self._words_ok(user, text):
            return self._no('blocked', moderation.BLOCKED_TEXT, nonce)
        reply = msg.get('reply_to')
        quoted = RoomMessage.query.filter_by(id=reply, room_id=room.id, deleted=False).first() if type(reply) is int else None
        m = RoomMessage(room_id=room.id, user_id=user.id, name=user.name, text=text, reply_to=quoted.id if quoted else None,
                        media_type=media[0], media_id=media[1], created_at=datetime.utcnow(), deleted=False)
        db.session.add(m)
        db.session.commit()
        self._mark_read(conn.uid, room.id, m.id)
        payload = {'type': 'message', 'message': message_json(m, {user.id: user}, {})}
        if quoted:
            # It can be further back than the others' apps have loaded.
            payload['quoted'] = message_json(quoted, users_of([quoted]))
        self.tell(payload, only=lambda c: c is not conn)
        return payload | ({'nonce': nonce} if nonce else {})

    def _message(self, message_id):
        from .models import RoomMessage
        m = db.session.get(RoomMessage, message_id) if type(message_id) is int else None
        return m if m is not None and not m.deleted else None

    def on_edit(self, conn, msg):
        from .api.rooms import message_json
        user, refusal = self._speaker(conn)
        if refusal:
            return refusal
        m = self._message(msg.get('id'))
        if m is None or m.user_id != user.id:
            return self._no('target', 'That message is gone.')
        text = clean_text(msg.get('text') or '')
        if text is None or len(text) > hearth.MAX_TEXT:
            return self._no('long', f'Messages can be {hearth.MAX_TEXT} characters at most.')
        if not text and not m.media_id:
            return self._no('empty', 'Delete the message to remove it.')
        if too_fast(conn.sent, BURST_SEND):
            return self._no('fast', 'Slow down a little.')
        if not self._words_ok(user, text):
            return self._no('blocked', moderation.BLOCKED_TEXT)
        if text != m.text:
            m.text, m.edited_at = text, datetime.utcnow()
            db.session.commit()
            self.tell({'type': 'edited', 'message': message_json(m, {user.id: user})})
        return None

    def on_delete(self, conn, msg):
        from .models import User
        user = db.session.get(User, conn.uid)
        m = self._message(msg.get('id'))
        if m is None or user is None or not user.can(perms.USE_ROOMS):
            return self._no('target', 'That message is gone.')
        if m.user_id != user.id:
            if not moderation.is_moderator(user, perms.MODERATE_ROOMS):
                return self._no('forbidden', 'You can only delete your own messages.')
            author = db.session.get(User, m.user_id) if m.user_id is not None else None
            if author is not None and not moderation.may_restrict_account(user, author):
                return self._no('forbidden', 'You can\'t moderate that person.')
        self._erase([m])
        db.session.commit()
        self.tell({'type': 'deleted', 'id': m.id, 'room': m.room_id})
        return None

    @staticmethod
    def _erase(messages):
        from .api.rooms import forget_reactions
        from .models import RoomMessage
        if messages:
            forget_reactions(RoomMessage.id.in_([m.id for m in messages]))
        for m in messages:
            m.deleted, m.text, m.media_type, m.media_id, m.reply_to, m.pinned_at = True, '', None, None, None, None

    def on_react(self, conn, msg):
        from .api.rooms import reactions_of
        from .models import RoomReaction
        user, refusal = self._speaker(conn)
        if refusal:
            return refusal
        m, emoji = self._message(msg.get('id')), msg.get('emoji')
        if m is None:
            return self._no('target', 'That message is gone.')
        if not is_emoji(emoji):
            return self._no('emoji', 'That isn\'t an emoji this server takes.')
        row = db.session.get(RoomReaction, (m.id, user.id, emoji))
        if bool(msg.get('on')) == (row is not None):
            return None
        if row is not None:
            db.session.delete(row)
        else:
            used = {e for (e,) in db.session.query(RoomReaction.emoji).filter_by(message_id=m.id).distinct()}
            if emoji not in used and len(used) >= hearth.MAX_REACTIONS:
                return self._no('many', f'A message takes {hearth.MAX_REACTIONS} different emoji at most.')
            db.session.add(RoomReaction(message_id=m.id, user_id=user.id, emoji=emoji, created_at=datetime.utcnow()))
        db.session.commit()
        self.tell({'type': 'reactions', 'id': m.id, 'room': m.room_id, 'reactions': reactions_of([m]).get(m.id, [])})
        return None

    def on_pin(self, conn, msg):
        from .models import RoomMessage
        user, refusal = self._speaker(conn, may=perms.USE_ROOMS)
        if refusal:
            return refusal
        if not (moderation.is_moderator(user, perms.MODERATE_ROOMS) or user.can(perms.MANAGE_ROOMS)):
            return self._no('forbidden', 'Only moderators can pin messages.')
        m, on = self._message(msg.get('id')), bool(msg.get('on'))
        if m is None:
            return self._no('target', 'That message is gone.')
        if on == (m.pinned_at is not None):
            return None
        if on and RoomMessage.query.filter(RoomMessage.room_id == m.room_id,
                                           RoomMessage.pinned_at.isnot(None)).count() >= hearth.MAX_PINS:
            return self._no('many', f'A room has {hearth.MAX_PINS} pinned messages at most. Unpin one first.')
        m.pinned_at = datetime.utcnow() if on else None
        db.session.commit()
        self.tell({'type': 'pinned', 'id': m.id, 'room': m.room_id, 'pinned': on})
        return None

    def _mark_read(self, uid, room_id, message_id):
        from .models import RoomRead
        row = db.session.get(RoomRead, (uid, room_id))
        if row is None:
            db.session.add(RoomRead(user_id=uid, room_id=room_id, message_id=message_id))
        elif row.message_id >= message_id:
            return False
        else:
            row.message_id = message_id
        db.session.commit()
        return True

    def on_read(self, conn, msg):
        from .models import RoomMessage
        room_id, message_id = msg.get('room'), msg.get('id')
        if type(room_id) is not int or type(message_id) is not int:
            return None
        if RoomMessage.query.filter_by(id=message_id, room_id=room_id).first() is None:
            return None
        if self._mark_read(conn.uid, room_id, message_id):
            self.tell({'type': 'read', 'room': room_id, 'id': message_id},
                      only=lambda c: c.uid == conn.uid and c is not conn)
        return None

    def on_typing(self, conn, msg):
        now = time.monotonic()
        known = {r['id'] for r in self.rooms or ()}
        if type(msg.get('room')) is int and msg['room'] in known and now - conn.typing >= 2:
            conn.typing = now
            if self._speaker(conn)[0] is not None:
                self.tell({'type': 'typing', 'room': msg['room'], 'user': conn.uid}, only=lambda c: c.uid != conn.uid)
        return None

    def on_status(self, conn, msg):
        from .models import User
        user = db.session.get(User, conn.uid)
        if user is None or msg.get('status') not in STATUSES:
            return None
        user.presence = None if msg['status'] == 'online' else msg['status']
        db.session.commit()
        # The next look tells everyone, and this account's other devices.
        return None

    def on_idle(self, conn, msg):
        # Of this connection alone, and gone with it. The next look tells everyone.
        conn.idle = msg.get('idle') is True
        return None

    # -- from app to app ------------------------------------------------------

    def _where(self, uid):
        """(room, device) someone is in voice with, or (None, None)."""
        it = self.direct.get((uid, 'voice'))
        return (it['room'], it['device']) if it else self.where.get(uid, (None, None))

    def _put_direct(self, conn, kind, room, of=None):
        key = (conn.uid, kind) if of is None else (conn.uid, kind, of)
        it = {'key': key, 'identity': f'u{conn.uid}-direct-{kind}', 'uid': conn.uid, 'kind': kind, 'device': conn.device,
              'room': room, 'joined': int(time.time()), 'muted': False, 'sending': True, 'of': of, 'server': False,
              'seen': time.monotonic()}
        self.direct[key] = it
        self.soon.set()
        return it

    def _drop_direct(self, *key):
        if self.direct.pop(key, None):
            self.soon.set()

    def on_voice(self, conn, msg):
        """Into voice, out of it, or muted there. An app says so again after its connection was
        cut, and keeps its place."""
        from .models import Room
        now = self.direct.get((conn.uid, 'voice'))
        if msg.get('on') is not True:
            if now and now['device'] == conn.device:
                self._drop_direct(conn.uid, 'voice')
            return None

        def no(text):
            return {'type': 'voice_end', 'why': 'refused', 'text': text}
        conf = hearth.settings()
        room = db.session.get(Room, msg['room']) if type(msg.get('room')) is int else None
        if hearth.routes()['voice'] != hearth.DIRECT:
            return no('Voice goes over the server here. Join again.')
        if room is None or room.kind != 'voice' or not conf['voice']:
            return no('That room is gone.')
        _, refusal = self._speaker(conn, may=perms.USE_VOICE)
        if refusal:
            return no(refusal['text'])
        if now is None or now['device'] != conn.device or now['room'] != room.id:
            others = sum(it['kind'] == 'voice' and it['room'] == room.id and it['uid'] != conn.uid
                         for it in self.direct.values())
            if others >= hearth.people_limit(room, conf):
                return no(f'{room.name} is full.')
            if now and now['device'] != conn.device:
                self._end_direct(now, 'elsewhere')
            now = self._put_direct(conn, 'voice', room.id)
        if now['muted'] != (msg.get('muted') is True):
            now['muted'] = msg.get('muted') is True
            self.soon.set()
        return None

    def on_share(self, conn, msg):
        now = self.direct.get((conn.uid, 'share'))
        if msg.get('on') is not True:
            if now and now['device'] == conn.device:
                self._drop_direct(conn.uid, 'share')
            return None

        def no(text):
            return {'type': 'share_end', 'text': text}
        conf = hearth.settings()
        user, refusal = self._speaker(conn, may=perms.USE_VOICE)
        if refusal:
            return no(refusal['text'])
        if hearth.routes()['share'] == hearth.SERVER:
            return no('Shared screens go over the server here. Share it again.')
        if not hearth.may_share(conf):
            return no('Screen sharing is turned off on this server.')
        if not user.can(perms.SHARE_SCREEN):
            return no('You don\'t have permission to share your screen here.')
        room, device = self._where(conn.uid)
        if room is None or room != msg.get('room') or device != conn.device:
            return no('Join the room before sharing to it.')
        if now and now['device'] == conn.device and now['room'] == room:
            return None
        if now and now['device'] != conn.device:
            return no('You\'re already sharing.')
        sharing = ({it['uid'] for it in self.direct.values() if it['kind'] == 'share'}
                   | {w['user'] for people in self.voice.values() for w in people if w['sharing']}) - {conn.uid}
        if conf['max_shares'] and len(sharing) >= conf['max_shares']:
            return no('As many screens are being shared as this server allows. Try again when someone stops.')
        self._put_direct(conn, 'share', room)
        return None

    def on_watch(self, conn, msg):
        whose = msg.get('user')
        if type(whose) is not int:
            return None
        room, device = self._where(conn.uid)
        if msg.get('on') is not True:
            self._drop_direct(conn.uid, 'watch', whose)
        elif room is not None and device == conn.device and self.direct.get((whose, 'share'), {}).get('room') == room:
            self._put_direct(conn, 'watch', room, whose)
        return None

    def on_signal(self, conn, msg):
        """Between two people in the same voice room, and only the apps they are in it with:
        what is in there names their network addresses."""
        to, data = msg.get('to'), msg.get('data')
        if type(to) is not int or not isinstance(data, dict) or set(hearth.routes().values()) == {hearth.SERVER}:
            return None
        (room, device), (their_room, their_device) = self._where(conn.uid), self._where(to)
        if room is not None and room == their_room and device == conn.device:
            self.tell({'type': 'signal', 'from': conn.uid, 'data': data},
                      only=lambda c: c.uid == to and c.device == their_device)
        return None

    # -- private messages ------------------------------------------------------

    def _private_device(self, conn):
        """The PrivateDevice this connection is of, while private messages are on."""
        from .models import PrivateDevice, User
        if conn.private is None or not hearth.settings()['private_messages']:
            return None
        user = db.session.get(User, conn.uid)
        if user is None or not user.can(perms.PRIVATE_MESSAGES):
            return None
        device = db.session.get(PrivateDevice, conn.private)
        return device if device is not None and (device.user_id, device.session_id) == (conn.uid, conn.device) else None

    def _give(self, conn):
        """What waits for this device, some at a time and in order: more once it has those."""
        if conn.busy:
            return
        mail = private_messages.waiting_for(conn.private, conn.after)
        if mail:
            conn.busy, conn.after = True, mail[-1].id
            payload = {'type': 'private', 'mail': [
                {'n': m.id, 'id': m.uid, 'user': m.from_user, 'device': m.from_device, 'kind': m.kind, 'body': m.body,
                 'at': m.created_at.isoformat() + 'Z', 'file': m.file} for m in mail]}
            self.tell(payload, only=lambda c: c is conn)

    def _tell_receipts(self, device_id):
        receipts = private_messages.receipts_for(device_id) if any(c.private == device_id for c in self.conns) else None
        if receipts:
            self.tell({'type': 'private_receipts', 'receipts': receipts}, only=lambda c: c.private == device_id)

    def on_private_ready(self, conn, msg):
        from .models import PrivateDevice, User
        device = PrivateDevice.query.filter_by(session_id=conn.device, user_id=conn.uid).first()
        user = db.session.get(User, conn.uid)
        if (device is None or device.ed != msg.get('ed') or not hearth.settings()['private_messages']
                or user is None or not user.can(perms.PRIVATE_MESSAGES)):
            return self._no('private_device', 'This PC isn\'t set up for private messages here.')
        conn.private, conn.after, conn.busy = device.id, 0, False
        self._give(conn)
        self._tell_receipts(device.id)
        return None

    def on_private_send(self, conn, msg):
        uid = msg['id'] if isinstance(msg.get('id'), str) and len(msg['id']) <= 40 else None
        user, refusal = self._speaker(conn, uid, perms.PRIVATE_MESSAGES)
        if refusal:
            return refusal
        device = self._private_device(conn)
        if device is None:
            return self._no('private_device', 'This PC isn\'t set up for private messages here.', uid)
        if too_fast(conn.sent, BURST_PRIVATE):
            return self._no('fast', 'Slow down a little.', uid)
        went, wrong = private_messages.put(user, device, msg, hearth.settings())
        if wrong:
            return self._no(*wrong, uid)
        for c in list(self.conns):
            if c.private in went:
                self._give(c)
        return {'type': 'private_sent', 'id': uid}

    def on_private_got(self, conn, msg):
        if self._private_device(conn) is None:
            return None
        senders = private_messages.take(conn.private, msg.get('mail'))
        for device_id in senders:
            self._tell_receipts(device_id)
        conn.busy = False
        self._give(conn)
        return None

    def on_private_told(self, conn, msg):
        if self._private_device(conn) is not None:
            private_messages.told(conn.private, msg.get('receipts'))
        return None

    def on_mod(self, conn, msg):
        """Time out, ban, or let back: the same restriction live chat and comments keep to."""
        from .models import LiveChatRestriction, RoomMessage, User
        user = db.session.get(User, conn.uid)
        if not moderation.is_moderator(user, perms.MODERATE_ROOMS) or not user.can(perms.USE_ROOMS):
            return self._no('forbidden', 'Only moderators can do that.')
        target = db.session.get(User, msg['user']) if type(msg.get('user')) is int else None
        if target is None or target.id == user.id or not moderation.may_restrict_account(user, target):
            return self._no('forbidden', 'You can\'t moderate that person.')
        action = msg.get('action')
        if action == 'kick':
            for it in [it for it in self.direct.values() if it['uid'] == target.id]:
                self._end_direct(it)
        elif action == 'lift':
            for r in LiveChatRestriction.query.filter_by(user_id=target.id).all():
                if moderation.may_lift(user, r):
                    db.session.delete(r)
            db.session.commit()
        elif action == 'timeout' and msg.get('seconds') in TIMEOUTS and type(msg['seconds']) is int:
            moderation.restrict(target.id, None, target.name, msg['seconds'], by=user.id)
        elif action == 'ban':
            moderation.restrict(target.id, None, target.name, None, by=user.id)
            # A ban takes the last day of what they said with it.
            recent = RoomMessage.query.filter(RoomMessage.user_id == target.id, RoomMessage.deleted.is_(False),
                                              RoomMessage.created_at > datetime.utcnow() - timedelta(days=1)).all()
            self._erase(recent)
            private_messages.drop_from(target.id)
            db.session.commit()
            for m in recent:
                self.tell({'type': 'deleted', 'id': m.id, 'room': m.room_id})
        else:
            return self._no('action', 'That isn\'t something to do.')
        logger.info(f"Hearth: '{user.username}' used {action} on '{target.username}'")
        return None

    HANDLERS = {'send': on_send, 'edit': on_edit, 'delete': on_delete, 'read': on_read, 'typing': on_typing, 'status': on_status,
                'idle': on_idle,
                'mod': on_mod, 'react': on_react, 'pin': on_pin,
                'private_ready': on_private_ready, 'private_send': on_private_send, 'private_got': on_private_got,
                'private_told': on_private_told, 'voice': on_voice, 'share': on_share, 'watch': on_watch, 'signal': on_signal}

    # -- connections --------------------------------------------------------

    def admit(self, connection, request):
        """Before the connection is accepted: the health check, and who may have one."""
        if request.path == '/healthz':
            return connection.respond(HTTPStatus.OK, 'ok\n')
        if request.headers.get('Origin') is not None:
            return connection.respond(HTTPStatus.FORBIDDEN, 'Not from a web page\n')
        try:
            token = device_tokens.bearer(request.headers.get('Authorization'))
        except Exception:  # more than one such header
            token = None
        with self.app.app_context():
            try:
                session, user = device_tokens.session_for(token)
                if session is None:
                    return connection.respond(HTTPStatus.UNAUTHORIZED, 'Signed out\n')
                if not user.can(perms.USE_ROOMS):
                    return connection.respond(HTTPStatus.FORBIDDEN, 'No rooms for this account\n')
                if (len(self.conns) >= MAX_CONNECTIONS
                        or sum(c.uid == user.id for c in self.conns) >= CONNECTIONS_PER_ACCOUNT):
                    return connection.respond(HTTPStatus.TOO_MANY_REQUESTS, 'Too many connections\n')
                connection.fireshare = (user.id, session.id)
            finally:
                db.session.remove()
        return None

    async def handle(self, ws):
        from .models import User
        uid, device = ws.fireshare
        # Counted again: several may have been let in at the same moment.
        if sum(c.uid == uid for c in self.conns) >= CONNECTIONS_PER_ACCOUNT:
            await ws.close(4429, 'too many')
            return
        conn = Conn(ws, uid, device)
        self.conns.add(conn)
        try:
            with self.app.app_context():
                try:
                    user = db.session.get(User, uid)
                    if user is None:
                        return
                    # For this connection only. What the others were last told stays as it
                    # is, so the next look tells them of anything new here.
                    hello = {'type': 'hello', 'me': self._me(user), 'rooms': self._rooms(),
                             'people': self._people(), 'voice': self.voice,
                             'routes': hearth.routes(), 'stun': hearth.stun_servers()}
                    self.me.setdefault(uid, hello['me'])
                finally:
                    db.session.remove()
            await self.send(conn, hello)
            async for raw in ws:
                if conn not in self.conns:
                    break
                kind = self._kind(raw)
                if too_fast(*((conn.signals, BURST_SIGNAL) if kind == 'signal' else (conn.all, BURST_ALL))):
                    await ws.close(4429, 'too fast')
                    break
                # Only an encrypted message is long, with a copy for each PC it goes to.
                if len(raw) > MAX_MESSAGE and kind != 'private_send':
                    await ws.close(1009, 'too long')
                    break
                reply = self.on_message(conn, raw)
                if reply:
                    await self.send(conn, reply)
        except Exception as e:
            # A dropped connection is ordinary; anything else is worth knowing of.
            from websockets.exceptions import ConnectionClosed
            if not isinstance(e, ConnectionClosed):
                logger.error(f'Hearth: a connection failed: {type(e).__name__}: {e}')
        finally:
            self.conns.discard(conn)

    @staticmethod
    def _kind(raw):
        try:
            return json.loads(raw).get('type')
        except (AttributeError, ValueError, RecursionError):
            return None

    def on_message(self, conn, raw):
        if isinstance(raw, bytes):
            return None
        try:
            msg = json.loads(raw)
        except (ValueError, RecursionError):
            return None
        handler = self.HANDLERS.get(msg.get('type')) if isinstance(msg, dict) and isinstance(msg.get('type'), str) else None
        if handler is None:
            return None
        with self.app.app_context():
            try:
                return handler(self, conn, msg)
            except Exception as e:
                db.session.rollback()
                logger.error(f"Hearth: {msg.get('type')} failed: {type(e).__name__}: {e}")
                return self._no('server', 'Something went wrong. Try again.')
            finally:
                db.session.remove()

    async def run(self, host='127.0.0.1', port=hearth.SERVICE_PORT):
        from websockets.asyncio.server import serve
        quiet = logging.getLogger('fireshare.hearth.ws')
        quiet.setLevel(logging.CRITICAL)
        async with serve(self.handle, host, port, process_request=self.admit, logger=quiet, compression=None,
                         max_size=private_messages.MAX_FRAME, ping_interval=20, ping_timeout=20, close_timeout=2) as server:
            self.port = server.sockets[0].getsockname()[1]
            logger.info(f'Hearth: listening on {host}:{self.port}')
            await self.watch()


def run(app):
    asyncio.run(HearthService(app).run())
