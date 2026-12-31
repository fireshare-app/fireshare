"""Hearth's rooms: listing and managing them, their messages, and getting into voice.
Messages are sent through the Hearth service (hearth_service.py).

For Hearth: these take a device's token, or the website's login for managing.
Getting into voice needs a device, since the tokens it hands out end with that device.
"""
import re
from datetime import datetime

from flask import g, jsonify, request
from flask_login import current_user

from .. import db, hearth, logger, moderation
from .. import permissions as perms
from ..models import Room, RoomMessage, RoomReaction, RoomRead, User
from . import api
from .decorators import json_body, require_perm
from .hearth import hearth_on

TOO_OLD = 'This server connects people to each other directly, which this version of Hearth can\'t. Update the app.'
VOICE_OFF = 'Voice isn\'t answering on this server. Ask its owner to check it.'


def _changed(status=200):
    """Every room, after a change. The service sees the change by itself and tells the
    others."""
    return jsonify({'rooms': [r.json() for r in _all_rooms()]}), status


def _all_rooms(conf=None):
    return hearth.visible_rooms(conf or hearth.settings())


def _room(room_id, kind=None):
    room = db.session.get(Room, room_id)
    if room is None or kind not in (None, room.kind) or (room.kind == 'voice' and not hearth.settings()['voice']):
        return None
    return room


GONE = 'That room is gone.'

# "@username" in a message, and links, whose own @ names nobody. As in the app's mentions.ts.
_LINK_RE = re.compile(r'https?://[^\s<>"]+')
_MENTION_RE = re.compile(r'(?<![A-Za-z0-9_./@-])@([A-Za-z0-9](?:[A-Za-z0-9_.-]*[A-Za-z0-9])?)')
# The most unread messages looked through for someone's name.
MENTIONS_MOST = 300


def mentioned(text):
    """The usernames a message mentions, in lower case."""
    return {name.lower() for name in _MENTION_RE.findall(_LINK_RE.sub(' ', text))}


def unread_mentions(user):
    """{room id: [ids]} of the messages that mention someone and that they haven't read."""
    found = {}
    rows = (db.session.query(RoomMessage.room_id, RoomMessage.id, RoomMessage.text)
            .outerjoin(RoomRead, db.and_(RoomRead.room_id == RoomMessage.room_id, RoomRead.user_id == user.id))
            .filter(RoomMessage.id > db.func.coalesce(RoomRead.message_id, 0), RoomMessage.deleted.is_(False),
                    db.or_(RoomMessage.user_id.is_(None), RoomMessage.user_id != user.id),
                    RoomMessage.text.icontains(f'@{user.username}', autoescape=True))
            .order_by(RoomMessage.id.desc()).limit(MENTIONS_MOST).all())
    for room_id, message_id, text in reversed(rows):
        if user.username.lower() in mentioned(text):
            found.setdefault(room_id, []).append(message_id)
    return found


@api.route('/api/rooms', methods=['GET'])
@hearth_on
@require_perm(perms.USE_ROOMS)
def list_rooms():
    conf = hearth.settings()
    newest = dict(db.session.query(RoomMessage.room_id, db.func.max(RoomMessage.id)).group_by(RoomMessage.room_id).all())
    read = {r.room_id: r.message_id for r in RoomRead.query.filter_by(user_id=current_user.id).all()}
    mentions = unread_mentions(current_user)
    return jsonify({
        'rooms': [r.json() | {'newest': newest.get(r.id, 0), 'read': read.get(r.id, 0),
                              'mentions': mentions.get(r.id, []),
                              'people_limit': hearth.people_limit(r, conf) if r.kind == 'voice' else None}
                  for r in _all_rooms(conf)],
        'share': hearth.share_limits(conf),
        'max_text': hearth.MAX_TEXT,
    })


def _room_fields(body, room):
    """Put what the body says about a room on it. A message when it can't be."""
    if 'name' in body or room.name is None:
        name = perms.clean_text_field(body.get('name'), hearth.NAME_MAX)
        if not name:
            return 'Give the room a name.'
        room.name = ' '.join(name.split())
    if 'topic' in body:
        topic = perms.clean_text_field(body.get('topic'), hearth.TOPIC_MAX)
        room.topic = ' '.join(topic.split()) if topic else None
    if 'people_limit' in body:
        limit = body['people_limit']
        if limit is not None and (isinstance(limit, bool) or not isinstance(limit, int) or not 2 <= limit <= hearth.MAX_PEOPLE):
            return f'The people limit must be 2 to {hearth.MAX_PEOPLE}.'
        room.people_limit = limit
    return None


@api.route('/api/rooms', methods=['POST'])
@hearth_on
@require_perm(perms.MANAGE_ROOMS)
@json_body
def create_room():
    body = request.json_body
    if body.get('kind') not in ('text', 'voice'):
        return jsonify({'error': 'A room is text or voice.'}), 400
    if body['kind'] == 'voice' and not hearth.settings()['voice']:
        return jsonify({'error': 'Voice is turned off on this server.'}), 403
    if Room.query.count() >= hearth.MAX_ROOMS:
        return jsonify({'error': f'A server has {hearth.MAX_ROOMS} rooms at most.'}), 409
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
@hearth_on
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
            hearth.close_voice(room_id)
        except (hearth.LiveKitError, RuntimeError) as e:
            logger.warning(f"Hearth: could not close voice in '{name}': {e}")  # the service will
    logger.info(f"'{current_user.username}' deleted the {kind} room '{name}'")
    return _changed()


@api.route('/api/rooms/order', methods=['PUT'])
@hearth_on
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
@hearth_on
@require_perm(perms.USE_ROOMS)
def room_messages(room_id):
    if _room(room_id) is None:
        return jsonify({'error': GONE}), 404
    before = request.args.get('before', type=int)
    q = RoomMessage.query.filter_by(room_id=room_id)
    if before is not None:
        q = q.filter(RoomMessage.id < before)
    found = q.order_by(RoomMessage.id.desc()).limit(hearth.PAGE + 1).all()
    more, found = len(found) > hearth.PAGE, found[:hearth.PAGE][::-1]
    # What the replies among them answer, which may be further back.
    here = {m.id for m in found}
    answered = {m.reply_to for m in found if m.reply_to and not m.deleted} - here
    quoted = RoomMessage.query.filter(RoomMessage.id.in_(answered), RoomMessage.room_id == room_id).all() if answered else []
    users, reactions = users_of(found + quoted), reactions_of(found + quoted)
    return jsonify({'messages': [message_json(m, users, reactions) for m in found], 'more': more,
                    'quoted': [message_json(m, users, reactions) for m in quoted]})


@api.route('/api/rooms/<int:room_id>/pins', methods=['GET'])
@hearth_on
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
        return None, (jsonify({'error': 'Voice works in Hearth.'}), 403)
    if not current_user.can(perms.USE_VOICE):
        return None, (jsonify({'error': 'You don\'t have permission to use voice here.'}), 403)
    room = _room(room_id, 'voice')
    if room is None:
        return None, (jsonify({'error': GONE}), 404)
    restriction = moderation.restriction_for(current_user.id, None)
    if restriction:
        return None, (jsonify({'error': 'You can\'t use voice right now.', 'restriction': restriction}), 403)
    return room, None


def _in_voice():
    try:
        return hearth.in_voice(), None
    except (hearth.LiveKitError, RuntimeError) as e:
        logger.error(f'Hearth: LiveKit is not answering: {e}')
        return None, (jsonify({'error': VOICE_OFF}), 503)


def _route(what):
    """How voice or a shared screen goes for the app that asks. One from before there was a
    choice doesn't say that it can connect directly, and None is for what it then can't do."""
    route = hearth.routes()[what]
    body = request.get_json(silent=True)
    if isinstance(body, dict) and body.get('direct') is True:
        return route
    return None if route == hearth.DIRECT else hearth.SERVER


def _is_in(present, room_id, kind='voice'):
    return any(p['uid'] == current_user.id and p['kind'] == kind for p in present.get(room_id, ()))


@api.route('/api/rooms/<int:room_id>/voice', methods=['POST'])
@hearth_on
@require_perm(perms.USE_ROOMS)
def join_voice(room_id):
    room, refused = _voice_room(room_id)
    if refused:
        return refused
    route = _route('voice')
    if route is None:
        return jsonify({'error': TOO_OLD}), 409
    if route == hearth.DIRECT:
        # The service lets people in and counts them, over the connection they have with it.
        return jsonify({'route': route, 'stun': hearth.stun_servers(), 'room': room.id})
    present, refused = _in_voice()
    if refused:
        return refused
    conf = hearth.settings()
    others = {p['uid'] for p in present.get(room.id, ()) if p['kind'] == 'voice'} - {current_user.id}
    if len(others) >= hearth.people_limit(room, conf):
        return jsonify({'error': f'{room.name} is full.'}), 409
    try:
        hearth.open_voice(room, conf)
        # One voice room per account: leaving the last one is part of joining this.
        for other_id, people in present.items():
            for p in people:
                if p['uid'] == current_user.id and other_id != room.id:
                    hearth.remove(other_id, p['identity'])
    except hearth.LiveKitError as e:
        logger.error(f'Hearth: could not open voice: {e}')
        return jsonify({'error': VOICE_OFF}), 503
    return jsonify({'token': hearth.voice_token(current_user, g.app_session, room), 'path': '/_voice',
                    'room': room.id, 'identity': f'u{current_user.id}', 'route': route,
                    'stun': hearth.stun_servers()})


@api.route('/api/rooms/<int:room_id>/share', methods=['POST'])
@hearth_on
@require_perm(perms.USE_ROOMS)
def share_to_room(room_id):
    conf = hearth.settings()
    if not hearth.may_share(conf):
        return jsonify({'error': 'Screen sharing is turned off on this server.'}), 403
    if not current_user.can(perms.SHARE_SCREEN):
        return jsonify({'error': 'You don\'t have permission to share your screen here.'}), 403
    room, refused = _voice_room(room_id)
    if refused:
        return refused
    route = _route('share')
    if route is None:
        return jsonify({'error': TOO_OLD}), 409
    leave = {'route': route, 'stun': hearth.stun_servers(), 'limits': hearth.share_limits(conf)}
    if not hearth.uses_livekit():
        # Whether they are in the room, and how many share, is the service's to look at.
        return jsonify(leave)
    present, refused = _in_voice()
    if refused:
        return refused
    if not _is_in(present, room.id):
        return jsonify({'error': 'Join the room before sharing to it.'}), 409
    if route == hearth.DIRECT:
        return jsonify(leave)
    if any(_is_in(present, other, 'share') for other in present):
        return jsonify({'error': 'You\'re already sharing.'}), 409
    sharing = sum(p['kind'] == 'share' for people in present.values() for p in people)
    if conf['max_shares'] and sharing >= conf['max_shares']:
        return jsonify({'error': 'As many screens are being shared as this server allows. Try again when someone stops.'}), 409
    return jsonify(leave | {'token': hearth.share_token(current_user, g.app_session, room), 'path': '/_voice/whip/v1'})


@api.route('/api/rooms/<int:room_id>/watch', methods=['POST'])
@hearth_on
@require_perm(perms.USE_ROOMS)
def watch_room(room_id):
    """To watch over this server. Watching directly takes no pass: the two apps agree on it
    through the service."""
    room, refused = _voice_room(room_id)
    if refused:
        return refused
    if hearth.routes()['share'] == hearth.DIRECT:
        return jsonify({'error': TOO_OLD}), 409
    present, refused = _in_voice()
    if refused:
        return refused
    if not _is_in(present, room.id):
        return jsonify({'error': 'Join the room to watch.'}), 409
    body = request.get_json(silent=True)
    of = body.get('user') if isinstance(body, dict) else None
    return jsonify({'token': hearth.watch_token(current_user, g.app_session, room, of if type(of) is int else None),
                    'path': '/_voice'})


@api.route('/api/rooms/<int:room_id>/voice/<int:user_id>', methods=['DELETE'])
@hearth_on
@require_perm(perms.USE_ROOMS)
def remove_from_voice(room_id, user_id):
    """End someone's voice and sharing here: a moderator's to do to those below them, and
    anyone's to do to themselves, which also ends a share left behind."""
    if user_id != current_user.id:
        if not moderation.is_moderator(current_user, perms.MODERATE_ROOMS):
            return jsonify({'error': 'Only moderators can do that.'}), 403
        target = db.session.get(User, user_id)
        if not moderation.may_restrict_account(current_user, target):
            return jsonify({'error': 'You can\'t moderate that person.'}), 403
    only_share = user_id == current_user.id and request.args.get('only') == 'share'
    try:
        for p in hearth.in_voice().get(room_id, ()):
            if p['uid'] == user_id and (not only_share or p['kind'] == 'share'):
                hearth.remove(room_id, p['identity'])
    except (hearth.LiveKitError, RuntimeError):
        return jsonify({'error': VOICE_OFF}), 503
    if user_id != current_user.id:
        logger.info(f"'{current_user.username}' removed account {user_id} from voice in room {room_id}")
    return jsonify({'removed': True})
