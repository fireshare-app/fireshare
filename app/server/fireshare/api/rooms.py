"""The desktop app's rooms: listing and managing them, their messages, and getting into
voice. Messages are sent through the rooms service (rooms_service.py).

For the desktop app: these take a device's token, or the website's login for managing.
Getting into voice needs a device, since the tokens it hands out end with that device.
"""
import json
from datetime import datetime
from functools import wraps

from flask import g, jsonify, request
from flask_login import current_user

from .. import db, env_settings, logger, moderation, rooms
from .. import permissions as perms
from ..jsonfile import write_json_atomic
from ..models import Room, RoomMessage, RoomReaction, RoomRead, User
from . import api
from .decorators import json_body, require_perm
from .helpers import config_file_path

VOICE_OFF = 'Voice isn\'t answering on this server. Ask its owner to check it.'


def rooms_on(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not rooms.enabled():
            return jsonify({'error': 'Rooms are turned off on this server.'}), 404
        return f(*args, **kwargs)
    return decorated


def _changed(status=200):
    """Every room, after a change. The service sees the change by itself and tells the
    others."""
    return jsonify({'rooms': [r.json() for r in _all_rooms()]}), status


def _all_rooms():
    return Room.query.order_by(Room.position, Room.id).all()


def _room(room_id, kind=None):
    room = db.session.get(Room, room_id)
    return room if room is not None and kind in (None, room.kind) else None


GONE = 'That room is gone.'


@api.route('/api/rooms', methods=['GET'])
@rooms_on
@require_perm(perms.USE_ROOMS)
def list_rooms():
    conf = rooms.settings()
    newest = dict(db.session.query(RoomMessage.room_id, db.func.max(RoomMessage.id)).group_by(RoomMessage.room_id).all())
    read = {r.room_id: r.message_id for r in RoomRead.query.filter_by(user_id=current_user.id).all()}
    return jsonify({
        'rooms': [r.json() | {'newest': newest.get(r.id, 0), 'read': read.get(r.id, 0),
                              'people_limit': rooms.people_limit(r, conf) if r.kind == 'voice' else None}
                  for r in _all_rooms()],
        'share': {k: conf[f'share_{k}'] for k in ('height', 'fps', 'mbps')},
        'max_text': rooms.MAX_TEXT,
    })


def _room_fields(body, room):
    """Put what the body says about a room on it. A message when it can't be."""
    if 'name' in body or room.name is None:
        name = perms.clean_text_field(body.get('name'), rooms.NAME_MAX)
        if not name:
            return 'Give the room a name.'
        room.name = ' '.join(name.split())
    if 'topic' in body:
        topic = perms.clean_text_field(body.get('topic'), rooms.TOPIC_MAX)
        room.topic = ' '.join(topic.split()) if topic else None
    if 'people_limit' in body:
        limit = body['people_limit']
        if limit is not None and (isinstance(limit, bool) or not isinstance(limit, int) or not 2 <= limit <= rooms.MAX_PEOPLE):
            return f'The people limit must be 2 to {rooms.MAX_PEOPLE}.'
        room.people_limit = limit
    return None


@api.route('/api/rooms', methods=['POST'])
@rooms_on
@require_perm(perms.MANAGE_ROOMS)
@json_body
def create_room():
    body = request.json_body
    if body.get('kind') not in ('text', 'voice'):
        return jsonify({'error': 'A room is text or voice.'}), 400
    if Room.query.count() >= rooms.MAX_ROOMS:
        return jsonify({'error': f'A server has {rooms.MAX_ROOMS} rooms at most.'}), 409
    last = db.session.query(db.func.max(Room.position)).scalar()
    room = Room(kind=body['kind'], position=(last or 0) + 1, created_at=datetime.utcnow())
    error = _room_fields(body, room)
    if error:
        return jsonify({'error': error}), 400
    db.session.add(room)
    db.session.commit()
    logger.info(f"'{current_user.username}' made the {room.kind} room '{room.name}'")
    return _changed(201)


@api.route('/api/rooms/<int:room_id>', methods=['PUT', 'DELETE'])
@rooms_on
@require_perm(perms.MANAGE_ROOMS)
@json_body
def change_room(room_id):
    room = _room(room_id)
    if room is None:
        return jsonify({'error': GONE}), 404
    if request.method == 'PUT':
        error = _room_fields(request.json_body, room)
        if error:
            db.session.rollback()
            return jsonify({'error': error}), 400
        db.session.commit()
        return _changed()
    name, kind = room.name, room.kind
    # SQLite gives the id to the next room made, so nothing may go on naming it.
    forget_reactions(RoomMessage.room_id == room_id)
    RoomMessage.query.filter_by(room_id=room_id).delete(synchronize_session=False)
    RoomRead.query.filter_by(room_id=room_id).delete(synchronize_session=False)
    db.session.delete(room)
    db.session.commit()
    if kind == 'voice':
        try:
            rooms.close_voice(room_id)
        except (rooms.LiveKitError, RuntimeError) as e:
            logger.warning(f"Rooms: could not close voice in '{name}': {e}")  # the service will
    logger.info(f"'{current_user.username}' deleted the {kind} room '{name}'")
    return _changed()


@api.route('/api/rooms/order', methods=['PUT'])
@rooms_on
@require_perm(perms.MANAGE_ROOMS)
@json_body
def order_rooms():
    wanted = request.json_body.get('ids')
    found = {r.id: r for r in _all_rooms()}
    if not isinstance(wanted, list) or not all(type(i) is int for i in wanted) or sorted(wanted) != sorted(found):
        return jsonify({'error': 'The rooms changed meanwhile. Try again.'}), 409
    for position, room_id in enumerate(wanted, 1):
        found[room_id].position = position
    db.session.commit()
    return _changed()


@api.route('/api/rooms/settings', methods=['GET', 'PUT'])
@rooms_on
@require_perm(perms.MANAGE_ROOMS)
@json_body
def rooms_settings():
    if request.method == 'PUT':
        body = request.json_body
        with open(config_file_path()) as f:
            config = json.load(f)
        section = config.get(rooms.SECTION) if isinstance(config.get(rooms.SECTION), dict) else {}
        section = section | {k: body[k] for k in rooms.DEFAULTS if k in body}
        # What is stored is what will be used, never the odd value that was sent, and a
        # setting a variable holds stays as it was.
        saved = env_settings.keep_locked(config | {rooms.SECTION: rooms.settings({rooms.SECTION: section})}, config)
        write_json_atomic(config_file_path(), saved, indent=2)
    return jsonify({'settings': rooms.settings(), 'heights': rooms.SHARE_HEIGHTS, 'fps': rooms.SHARE_FPS,
                    'max_people': rooms.MAX_PEOPLE,
                    'locked': sorted(k for k in rooms.DEFAULTS if f'{rooms.SECTION}.{k}' in env_settings.locks())})


# ---------------------------------------------------------------------------
# Messages
# ---------------------------------------------------------------------------

def reactions_of(messages):
    """{message id: [{emoji, users: [ids]}]}, each message's in the order they came."""
    ids = [m.id for m in messages if not m.deleted]
    found = {}
    if ids:
        for r in (RoomReaction.query.filter(RoomReaction.message_id.in_(ids))
                  .order_by(RoomReaction.created_at, RoomReaction.user_id).all()):
            found.setdefault(r.message_id, {}).setdefault(r.emoji, []).append(r.user_id)
    return {i: [{'emoji': e, 'users': users} for e, users in by.items()] for i, by in found.items()}


def forget_reactions(which):
    """Delete the reactions to the messages the condition `which` picks, before those go:
    SQLite gives their ids to new ones."""
    RoomReaction.query.filter(RoomReaction.message_id.in_(db.select(RoomMessage.id).where(which))).delete(
        synchronize_session=False)


def message_json(m, users=None, reactions=None):
    """A message as the app gets it. What was deleted keeps its place, without its words
    or who said them."""
    if m.deleted:
        return {'id': m.id, 'room': m.room_id, 'deleted': True, 'at': m.created_at.isoformat() + 'Z'}
    user = (users or {}).get(m.user_id)
    return {
        'id': m.id, 'room': m.room_id, 'deleted': False,
        'user': m.user_id if user is not None else None,
        'username': user.username if user else None,
        'name': user.name if user else m.name,
        'avatar_url': user.avatar_url() if user else None,
        'text': m.text, 'reply_to': m.reply_to,
        'media': {'type': m.media_type, 'id': m.media_id} if m.media_id else None,
        'at': m.created_at.isoformat() + 'Z',
        'edited_at': m.edited_at.isoformat() + 'Z' if m.edited_at else None,
        'pinned': m.pinned_at is not None,
        'reactions': (reactions_of([m]) if reactions is None else reactions).get(m.id, []),
    }


def users_of(messages):
    ids = {m.user_id for m in messages if m.user_id is not None}
    return {u.id: u for u in User.query.filter(User.id.in_(ids)).all()} if ids else {}


@api.route('/api/rooms/<int:room_id>/messages', methods=['GET'])
@rooms_on
@require_perm(perms.USE_ROOMS)
def room_messages(room_id):
    if _room(room_id) is None:
        return jsonify({'error': GONE}), 404
    before = request.args.get('before', type=int)
    q = RoomMessage.query.filter_by(room_id=room_id)
    if before is not None:
        q = q.filter(RoomMessage.id < before)
    found = q.order_by(RoomMessage.id.desc()).limit(rooms.PAGE + 1).all()
    more, found = len(found) > rooms.PAGE, found[:rooms.PAGE][::-1]
    # What the replies among them answer, which may be further back.
    here = {m.id for m in found}
    answered = {m.reply_to for m in found if m.reply_to and not m.deleted} - here
    quoted = RoomMessage.query.filter(RoomMessage.id.in_(answered), RoomMessage.room_id == room_id).all() if answered else []
    users, reactions = users_of(found + quoted), reactions_of(found + quoted)
    return jsonify({'messages': [message_json(m, users, reactions) for m in found], 'more': more,
                    'quoted': [message_json(m, users, reactions) for m in quoted]})


@api.route('/api/rooms/<int:room_id>/pins', methods=['GET'])
@rooms_on
@require_perm(perms.USE_ROOMS)
def room_pins(room_id):
    """What is pinned in a room, the last pinned first."""
    if _room(room_id) is None:
        return jsonify({'error': GONE}), 404
    found = (RoomMessage.query.filter(RoomMessage.room_id == room_id, RoomMessage.pinned_at.isnot(None),
                                      RoomMessage.deleted.is_(False))
             .order_by(RoomMessage.pinned_at.desc(), RoomMessage.id.desc()).all())
    users, reactions = users_of(found), reactions_of(found)
    return jsonify({'messages': [message_json(m, users, reactions) for m in found]})


# ---------------------------------------------------------------------------
# Voice and sharing
# ---------------------------------------------------------------------------

def _voice_room(room_id):
    """(room, None), or (None, a response) when this device may not go in."""
    if getattr(g, 'app_session', None) is None:
        return None, (jsonify({'error': 'Voice works in the desktop app.'}), 403)
    room = _room(room_id, 'voice')
    if room is None:
        return None, (jsonify({'error': GONE}), 404)
    restriction = moderation.restriction_for(current_user.id, None)
    if restriction:
        return None, (jsonify({'error': 'You can\'t use voice right now.', 'restriction': restriction}), 403)
    return room, None


def _in_voice():
    try:
        return rooms.in_voice(), None
    except (rooms.LiveKitError, RuntimeError) as e:
        logger.error(f'Rooms: LiveKit is not answering: {e}')
        return None, (jsonify({'error': VOICE_OFF}), 503)


def _is_in(present, room_id, kind='voice'):
    return any(p['uid'] == current_user.id and p['kind'] == kind for p in present.get(room_id, ()))


@api.route('/api/rooms/<int:room_id>/voice', methods=['POST'])
@rooms_on
@require_perm(perms.USE_ROOMS)
def join_voice(room_id):
    room, refused = _voice_room(room_id)
    if refused:
        return refused
    present, refused = _in_voice()
    if refused:
        return refused
    conf = rooms.settings()
    others = {p['uid'] for p in present.get(room.id, ()) if p['kind'] == 'voice'} - {current_user.id}
    if len(others) >= rooms.people_limit(room, conf):
        return jsonify({'error': f'{room.name} is full.'}), 409
    try:
        rooms.open_voice(room, conf)
        # One voice room per account: leaving the last one is part of joining this.
        for other_id, people in present.items():
            for p in people:
                if p['uid'] == current_user.id and other_id != room.id:
                    rooms.remove(other_id, p['identity'])
    except rooms.LiveKitError as e:
        logger.error(f'Rooms: could not open voice: {e}')
        return jsonify({'error': VOICE_OFF}), 503
    return jsonify({'token': rooms.voice_token(current_user, g.app_session, room), 'path': '/_voice',
                    'room': room.id, 'identity': f'u{current_user.id}'})


@api.route('/api/rooms/<int:room_id>/share', methods=['POST'])
@rooms_on
@require_perm(perms.USE_ROOMS)
def share_to_room(room_id):
    if not current_user.can(perms.SHARE_SCREEN):
        return jsonify({'error': 'You don\'t have permission to share your screen here.'}), 403
    room, refused = _voice_room(room_id)
    if refused:
        return refused
    present, refused = _in_voice()
    if refused:
        return refused
    if not _is_in(present, room.id):
        return jsonify({'error': 'Join the room before sharing to it.'}), 409
    if any(_is_in(present, other, 'share') for other in present):
        return jsonify({'error': 'You\'re already sharing.'}), 409
    conf = rooms.settings()
    return jsonify({'token': rooms.share_token(current_user, g.app_session, room), 'path': '/_voice/whip/v1',
                    'limits': {k: conf[f'share_{k}'] for k in ('height', 'fps', 'mbps')}})


@api.route('/api/rooms/<int:room_id>/watch', methods=['POST'])
@rooms_on
@require_perm(perms.USE_ROOMS)
def watch_room(room_id):
    room, refused = _voice_room(room_id)
    if refused:
        return refused
    present, refused = _in_voice()
    if refused:
        return refused
    if not _is_in(present, room.id):
        return jsonify({'error': 'Join the room to watch.'}), 409
    return jsonify({'token': rooms.watch_token(current_user, g.app_session, room), 'path': '/_voice'})


@api.route('/api/rooms/<int:room_id>/voice/<int:user_id>', methods=['DELETE'])
@rooms_on
@require_perm(perms.USE_ROOMS)
def remove_from_voice(room_id, user_id):
    """End someone's voice and sharing here: a moderator's to do to those below them, and
    anyone's to do to themselves, which also ends a share left behind."""
    if user_id != current_user.id:
        if not moderation.is_moderator(current_user, perms.MODERATE_LIVE_CHAT):
            return jsonify({'error': 'Only moderators can do that.'}), 403
        target = db.session.get(User, user_id)
        if not moderation.may_restrict_account(current_user, target):
            return jsonify({'error': 'You can\'t moderate that person.'}), 403
    only_share = user_id == current_user.id and request.args.get('only') == 'share'
    try:
        for p in rooms.in_voice().get(room_id, ()):
            if p['uid'] == user_id and (not only_share or p['kind'] == 'share'):
                rooms.remove(room_id, p['identity'])
    except (rooms.LiveKitError, RuntimeError):
        return jsonify({'error': VOICE_OFF}), 503
    if user_id != current_user.id:
        logger.info(f"'{current_user.username}' removed account {user_id} from voice in room {room_id}")
    return jsonify({'removed': True})


@api.route('/api/rooms/check', methods=['GET'])
@rooms_on
@require_perm(perms.MANAGE_ROOMS)
def check_voice():
    """For the connection check in the app's settings, which then tries the ports itself:
    a server can't tell whether it is reached from outside."""
    try:
        rooms.livekit('ListRooms', {})
        running, error = True, None
    except (rooms.LiveKitError, RuntimeError) as e:
        running, error = False, 'LiveKit is not running.' if rooms.key() else 'LiveKit was never set up.'
        logger.warning(f'Rooms: {e}')
    return jsonify({'running': running, 'error': error,
                    'udp_port': rooms.LIVEKIT_UDP_PORT, 'tcp_port': rooms.LIVEKIT_TCP_PORT})
