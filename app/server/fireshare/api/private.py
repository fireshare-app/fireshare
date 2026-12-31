"""The keys private messages are encrypted with, and who may send someone any
(private_messages.py). The messages themselves come over the Hearth service, and the files
that go with them, encrypted, are sent and downloaded here (private_files.py).

For Hearth alone: a PC's keys belong to the device that is signed in.
"""
from functools import wraps

from flask import Response, g, jsonify, request
from flask_login import current_user

from .. import db, hearth, logger, moderation, private_files, private_messages
from .. import permissions as perms
from ..models import AppSession, PrivateDevice, PrivatePerson, User
from . import api
from .decorators import json_body, require_perm
from .hearth import hearth_on

MOST = 200


def _private(f):
    @wraps(f)
    @hearth_on
    @require_perm(perms.USE_ROOMS)
    def decorated(*args, **kwargs):
        if not hearth.settings()['private_messages']:
            return jsonify({'error': 'Private messages are turned off on this server.'}), 404
        if g.app_session is None:
            return jsonify({'error': 'Private messages are only in Hearth.'}), 403
        if not current_user.can(perms.PRIVATE_MESSAGES):
            return jsonify({'error': 'You don\'t have permission to send private messages here.'}), 403
        return f(*args, **kwargs)
    return decorated


def private_on(f):
    return _private(json_body(f))


def _file_route(f):
    """One about a file, given the PC that asks. Its body isn't read here: it may be a part."""
    @wraps(f)
    @_private
    def decorated(*args, **kwargs):
        device = private_messages.device_of(g.app_session)
        if device is None:
            return jsonify({'code': 'private_device', 'error': 'This PC isn\'t set up for private messages here.'}), 409
        try:
            return f(device, *args, **kwargs)
        except private_files.Refused as refused:
            db.session.rollback()
            return jsonify(refused.json()), refused.status
    return decorated


def _may_send():
    held = moderation.restriction_for(current_user.id, None)
    if held:
        raise private_files.Refused('restricted', 'You\'re banned from chat here.' if held['kind'] == 'ban' else
                                    'You\'re timed out. Try again later.', 403)


def _numbers(value, most=MOST):
    good = isinstance(value, list) and len(value) <= most and all(type(i) is int for i in value)
    return sorted(set(value)) if good else None


def _about():
    """What the app has to know to offer private messages at all."""
    conf = hearth.settings()
    device = private_messages.device_of(g.app_session)
    able = {u.id for u in User.query.filter(User.id.in_(db.session.query(PrivateDevice.user_id))).all() if u.can(perms.PRIVATE_MESSAGES)}
    return jsonify({
        'device': device.id if device else None,
        'keys': private_messages.keys_left(device) if device else 0,
        'able': sorted(able),
        'who': current_user.private_from or private_messages.EVERYONE,
        'blocked': [o for (o,) in db.session.query(PrivatePerson.other_id).filter_by(
            user_id=current_user.id, kind=private_messages.BLOCKED).order_by(PrivatePerson.other_id)],
        'keep_days': conf['private_keep_days'],
        'max_text': hearth.MAX_TEXT,
        # Not there on a server from before files, which is how the app tells.
        'files': {'max': private_files.most(conf), 'part': private_files.PART_BYTES},
    })


@api.route('/api/private', methods=['GET'])
@private_on
def private_about():
    return _about()


@api.route('/api/private/device', methods=['PUT'])
@private_on
def private_register():
    """This PC's public keys."""
    was = private_messages.device_of(g.app_session)
    device, error = private_messages.register(g.app_session, request.json_body)
    if error:
        return jsonify({'error': error}), 400
    if was is None:
        logger.info(f"'{current_user.username}' can get private messages on '{device.name}'")
    return _about()


@api.route('/api/private/device/<int:device_id>', methods=['DELETE'])
@private_on
def private_remove(device_id):
    """Take one of someone's own PCs off, and sign it out."""
    device = PrivateDevice.query.filter_by(id=device_id, user_id=current_user.id).first()
    if device is None:
        return jsonify({'error': 'That PC is already gone.'}), 404
    if device.session_id == g.app_session.id:
        return jsonify({'error': 'Sign out to take this PC off.'}), 400
    if device.session_id is not None:
        AppSession.query.filter_by(id=device.session_id, user_id=current_user.id).delete(synchronize_session=False)
    private_messages.forget_devices(PrivateDevice.id == device_id)
    db.session.commit()
    return _about()


@api.route('/api/private/devices', methods=['POST'])
@private_on
def private_devices():
    """The PCs of some people, and their public keys."""
    ids = _numbers(request.json_body.get('people'), 50)
    if ids is None:
        return jsonify({'error': 'Whose?'}), 400
    return jsonify({'people': private_messages.devices_json(ids, own=current_user.id)})


@api.route('/api/private/claim', methods=['POST'])
@private_on
def private_claim():
    ids = _numbers(request.json_body.get('devices'), 60)
    if ids is None:
        return jsonify({'error': 'Which PCs?'}), 400
    return jsonify({'keys': private_messages.claim(ids, current_user.id)})


@api.route('/api/private/approve', methods=['POST'])
@private_on
def private_approve():
    """One PC's signed word that another of the same account's is that too."""
    body = request.json_body
    device = db.session.get(PrivateDevice, body['device']) if type(body.get('device')) is int else None
    if not private_messages.approve(private_messages.device_of(g.app_session), device, body.get('sig')):
        return jsonify({'error': 'That PC is gone. Look again.'}), 409
    return jsonify({'approved': True})


@api.route('/api/private/who', methods=['PUT'])
@private_on
def private_who():
    who, known = request.json_body.get('who'), _numbers(request.json_body.get('known', []), 5000)
    if who not in (private_messages.EVERYONE, private_messages.KNOWN) or known is None:
        return jsonify({'error': 'Who may write to you?'}), 400
    private_messages.set_who(current_user, who, known)
    return _about()


@api.route('/api/private/block', methods=['PUT'])
@private_on
def private_block():
    other, on = request.json_body.get('user'), request.json_body.get('on')
    if type(other) is not int or type(on) is not bool or other == current_user.id or db.session.get(User, other) is None:
        return jsonify({'error': 'Block who?'}), 400
    # Let back, someone may write again also where only people who are known may.
    private_messages.mark(current_user.id, other, private_messages.BLOCKED if on else
                          private_messages.ALLOWED if current_user.private_from else None)
    db.session.commit()
    return _about()


# ---------------------------------------------------------------------------
# Files
# ---------------------------------------------------------------------------

@api.route('/api/private/files', methods=['POST'])
@_file_route
@json_body
def private_file_begin(device):
    """Start sending someone a file. What arrives then is encrypted, and so is what it's called."""
    _may_send()
    body = request.json_body
    file = private_files.begin(current_user, device, body.get('to'), body.get('size'), hearth.settings())
    return jsonify({'id': file.id, 'size': file.size, 'received': 0}), 201


@api.route('/api/private/files/<file_id>', methods=['GET', 'DELETE'])
@_file_route
def private_file(device, file_id):
    """How much of an upload is here, to carry on from, or never mind it."""
    file = private_files.uploading(device, file_id)
    if request.method == 'DELETE':
        private_files.cancel(file)
        return jsonify({'gone': True})
    return jsonify({'id': file.id, 'size': file.size, 'received': private_files.received(file)})


@api.route('/api/private/files/<file_id>/data', methods=['GET', 'PUT'])
@_file_route
def private_file_data(device, file_id):
    """One part: to here from the PC that sends it, or from here to one it is for."""
    offset = request.args.get('offset', type=int)
    if request.method == 'PUT':
        _may_send()
        file = private_files.uploading(device, file_id)
        return jsonify({'received': private_files.write_part(file, offset, request.content_length, request.stream, hearth.settings())})
    part, size = private_files.read_part(device, file_id, offset)
    return Response(part, mimetype='application/octet-stream', headers={
        'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff', 'X-File-Size': str(size)})


@api.route('/api/private/files/<file_id>/got', methods=['POST'])
@_file_route
def private_file_got(device, file_id):
    """This PC needs it no more."""
    private_files.got(device, file_id)
    return jsonify({'got': True})
