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
To the app:
  hello    {rooms, people, voice, me}  on connect
  message  {message, nonce?}           nonce: only to who sent it
  edited   {message} / deleted {id, room}
  reactions {id, room, reactions}      all of them, after a change
  pinned   {id, room, pinned}
  rooms    {rooms}                     made, renamed, moved or deleted
  people   {people}                    everyone who may use rooms, and who is online or away
  voice    {voice}                     who is in each voice room
  me       {me}                        this account's own permissions or restriction
  typing   {room, user}
  read     {room, id}                  this account read it on another device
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

from . import db, device_tokens, hearth, logger, moderation
from . import permissions as perms

LOOK_SECONDS = 1.0
MAX_MESSAGE = 16 * 1024
CONNECTIONS_PER_ACCOUNT = 5
MAX_CONNECTIONS = 500
# At most this many of anything in this many seconds, and of messages among them.
BURST_ALL = (60, 10.0)
BURST_SEND = (5, 5.0)
TIMEOUTS = (60, 300, 600, 3600, 86400)
STATUSES = ('online', 'away', 'invisible')
SWEEP_SECONDS = 3600
SEND_TIMEOUT = 10


class Conn:
    __slots__ = ('ws', 'uid', 'device', 'all', 'sent', 'typing', 'idle')

    def __init__(self, ws, uid, device):
        self.ws = ws
        self.uid = uid
        self.device = device
        self.all = []
        self.sent = []
        self.typing = 0.0
        self.idle = False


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
        self.swept = None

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

    def _look_at_voice(self):
        """In a thread: who is in voice, once whoever may not be is removed. None when
        LiveKit can't be asked."""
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
                    return {}
                if not present:
                    return {}
                everyone = [p for people in present.values() for p in people]
                now = datetime.utcnow()
                devices = {s.id: s.user_id for s in AppSession.query.filter(
                    AppSession.id.in_({p['device'] for p in everyone if p['device'] is not None})).all()
                    if device_tokens.is_current(s, now)}
                users = {u.id: u for u in User.query.filter(User.id.in_({p['uid'] for p in everyone if p['uid']})).all()}
                held = {r.user_id for r in moderation.active_restrictions()}
                # None with voice turned off, which closes the ones people are in.
                voice_rooms = {r.id for r in hearth.visible_rooms(conf) if r.kind == 'voice'}
                may_share = hearth.may_share(conf)
                last = {}  # the room each account joined last, which is the one it is in
                for room_id, people in present.items():
                    for p in people:
                        if p['kind'] == 'voice' and p['joined'] >= last.get(p['uid'], (-1, None))[0]:
                            last[p['uid']] = (p['joined'], room_id)
                out = {}
                for room_id, people in present.items():
                    if room_id not in voice_rooms:
                        hearth.close_voice(room_id, self.app)
                        continue
                    stay = [p for p in people
                            if self._may_stay(p, room_id, users.get(p['uid']), devices, held, last)
                            and (may_share or p['kind'] != 'share')]
                    for p in people:
                        if p not in stay:
                            logger.info(f"Hearth: {p['identity']} may not be in voice room {room_id}; removing")
                            hearth.remove(room_id, p['identity'], self.app)
                    sharing = {p['uid'] for p in stay if p['kind'] == 'share' and p['sending']}
                    watching = {p['uid'] for p in stay if p['kind'] == 'watch'}
                    who = [{'user': p['uid'], 'muted': p['muted'], 'sharing': p['uid'] in sharing,
                            'watching': p['uid'] in watching, 'since': p['joined']}
                           for p in stay if p['kind'] == 'voice']
                    if who:
                        out[room_id] = sorted(who, key=lambda w: (w['since'], w['user']))
                return out
            except (hearth.LiveKitError, RuntimeError) as e:
                if not self.livekit_down:
                    logger.warning(f'Hearth: LiveKit is not answering: {e}')
                self.livekit_down = True
                return None
            finally:
                db.session.remove()

    @staticmethod
    def _may_stay(p, room_id, user, devices, held, last):
        if user is None or user.disabled or not user.can(perms.USE_ROOMS) or user.id in held:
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
        days = hearth.settings()['keep_messages_days']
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
            try:
                voice = await asyncio.get_running_loop().run_in_executor(self.pool, self._look_at_voice)
            except Exception as e:
                logger.error(f'Hearth: looking at voice failed: {e}')
                voice = None
            if voice is not None:
                self.livekit_down = False
                if voice != self.voice:
                    self.voice = voice
                    self.tell({'type': 'voice', 'voice': voice})
            await asyncio.sleep(max(0.1, LOOK_SECONDS - (time.monotonic() - started)))

    # -- what the app asks for ---------------------------------------------

    @staticmethod
    def _no(code, text, nonce=None):
        return {'type': 'error', 'code': code, 'text': text, **({'nonce': nonce} if nonce else {})}

    def _speaker(self, conn, nonce=None):
        """(the account, None) when it may say something now, else (None, the refusal)."""
        from .models import AppSession, User
        user = db.session.get(User, conn.uid)
        session = db.session.get(AppSession, conn.device)
        if user is None or not user.can(perms.USE_ROOMS) or session is None or session.user_id != user.id:
            return None, self._no('forbidden', 'You can\'t use rooms here any more.', nonce)
        restriction = moderation.restriction_for(user.id, None)
        if restriction:
            text = 'You\'re banned from chat here.' if restriction['kind'] == 'ban' else 'You\'re timed out. Try again later.'
            return None, self._no('restricted', text, nonce)
        return user, None

    def _words_ok(self, user, text):
        return (moderation.is_moderator(user, perms.MODERATE_LIVE_CHAT)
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
        from .api.rooms import message_json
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
        if type(reply) is not int or RoomMessage.query.filter_by(id=reply, room_id=room.id, deleted=False).first() is None:
            reply = None
        m = RoomMessage(room_id=room.id, user_id=user.id, name=user.name, text=text, reply_to=reply,
                        media_type=media[0], media_id=media[1], created_at=datetime.utcnow(), deleted=False)
        db.session.add(m)
        db.session.commit()
        self._mark_read(conn.uid, room.id, m.id)
        payload = {'type': 'message', 'message': message_json(m, {user.id: user}, {})}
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
            if not moderation.is_moderator(user, perms.MODERATE_LIVE_CHAT):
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
        user, refusal = self._speaker(conn)
        if refusal:
            return refusal
        if not (moderation.is_moderator(user, perms.MODERATE_LIVE_CHAT) or user.can(perms.MANAGE_ROOMS)):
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

    def on_mod(self, conn, msg):
        """Time out, ban, or let back: the same restriction live chat and comments keep to."""
        from .models import LiveChatRestriction, RoomMessage, User
        user = db.session.get(User, conn.uid)
        if not moderation.is_moderator(user, perms.MODERATE_LIVE_CHAT) or not user.can(perms.USE_ROOMS):
            return self._no('forbidden', 'Only moderators can do that.')
        target = db.session.get(User, msg['user']) if type(msg.get('user')) is int else None
        if target is None or target.id == user.id or not moderation.may_restrict_account(user, target):
            return self._no('forbidden', 'You can\'t moderate that person.')
        action = msg.get('action')
        if action == 'lift':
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
            db.session.commit()
            for m in recent:
                self.tell({'type': 'deleted', 'id': m.id, 'room': m.room_id})
        else:
            return self._no('action', 'That isn\'t something to do.')
        logger.info(f"Hearth: '{user.username}' used {action} on '{target.username}'")
        return None

    HANDLERS = {'send': on_send, 'edit': on_edit, 'delete': on_delete, 'read': on_read, 'typing': on_typing, 'status': on_status,
                'idle': on_idle,
                'mod': on_mod, 'react': on_react, 'pin': on_pin}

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
                             'people': self._people(), 'voice': self.voice}
                    self.me.setdefault(uid, hello['me'])
                finally:
                    db.session.remove()
            await self.send(conn, hello)
            async for raw in ws:
                if conn not in self.conns:
                    break
                if too_fast(conn.all, BURST_ALL):
                    await ws.close(4429, 'too fast')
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
                         max_size=MAX_MESSAGE, ping_interval=20, ping_timeout=20, close_timeout=2) as server:
            self.port = server.sockets[0].getsockname()[1]
            logger.info(f'Hearth: listening on {host}:{self.port}')
            await self.watch()


def run(app):
    asyncio.run(HearthService(app).run())
