"""People asking for an account, and an administrator letting them in or not.

Off unless an administrator turns it on (app_config.allow_account_requests).

A request is a row of its own, not a disabled User: until it is approved there is no
account, so nothing that lists, names or signs in accounts has to know about it.
Approving makes the User from what was asked for; denying deletes the request, and the
person may ask again.
"""
from datetime import datetime

from flask import Response, jsonify, request
from flask_login import current_user
from sqlalchemy.exc import IntegrityError
from werkzeug.security import check_password_hash, generate_password_hash

from .. import db, logger, login_throttle
from .. import permissions as perms
from ..ip_whitelist import login_ip_required
from ..models import AccountRequest, User
from ..quick_share import address
from . import api
from .decorators import admin_required, json_body
from .helpers import load_config
from .profile import _avatar_path, admit_profile_image, encode_profile_image

# How many requests may wait at once: from one address, and in all. The form is open to
# anyone, and each request holds a picture and a place in the administrator's list.
MAX_WAITING_PER_ADDRESS = 3
MAX_WAITING = 200


def enabled(config=None):
    config = config if config is not None else load_config()
    return (config.get('app_config') or {}).get('allow_account_requests') is True


def waiting_count():
    return AccountRequest.query.count()


def is_waiting(username, password):
    """Whether these are the sign-in details of someone still waiting. Only the right
    password says so: to anyone else it is an ordinary failed sign-in."""
    waiting = AccountRequest.query.filter_by(username_key=username.strip().lower()).first()
    return waiting is not None and check_password_hash(waiting.password, password)


def _taken(username):
    return User.query.filter(db.func.lower(User.username) == username.lower()).first() is not None


@api.route('/api/account/request', methods=['POST'])
@login_ip_required
def request_account():
    if not enabled():
        return jsonify({'error': 'This server is not taking account requests.'}), 403
    if current_user.is_authenticated:
        return jsonify({'error': 'You already have an account.'}), 400

    ip = address()
    # Failed tries count with failed sign-ins, so the form can't be used to go through
    # usernames either.
    wait = login_throttle.retry_after(ip, None)
    if wait:
        return jsonify({'error': f'Too many attempts. Try again in {wait} seconds.'}), 429
    if (AccountRequest.query.filter_by(ip=ip).count() >= MAX_WAITING_PER_ADDRESS
            or waiting_count() >= MAX_WAITING):
        return jsonify({'error': 'There are too many requests waiting already. Try again later.'}), 429

    admit_profile_image()
    form = request.form
    error = perms.username_error(form.get('username')) or perms.password_error(form.get('password')) \
        or perms.display_name_error(form.get('display_name'))
    if error:
        return jsonify({'error': error}), 400
    username = perms.normalize_username(form.get('username'))
    taken = jsonify({'error': 'That username is already taken.'}), 409
    if _taken(username) or AccountRequest.query.filter_by(username_key=username.lower()).first():
        login_throttle.record_failure(ip, None)
        return taken

    avatar = None
    if request.files.get('file'):
        avatar, error = encode_profile_image(request.files['file'], 'avatar')
        if error:
            return jsonify({'error': error}), 400

    db.session.add(AccountRequest(
        username=username,
        username_key=username.lower(),
        password=generate_password_hash(form['password'], method='pbkdf2:sha256'),
        display_name=perms.clean_display_name(form.get('display_name')),
        bio=perms.clean_bio(form.get('bio')),
        avatar=avatar,
        ip=ip,
        created_at=datetime.utcnow(),
    ))
    try:
        db.session.commit()
    except IntegrityError:
        # Someone else asked for the same name in the same moment.
        db.session.rollback()
        return taken
    logger.info(f"'{username}' asked for an account")
    return jsonify({'requested': True}), 201


@api.route('/api/admin/account-requests', methods=['GET'])
@admin_required
def list_account_requests():
    waiting = AccountRequest.query.order_by(AccountRequest.created_at, AccountRequest.id).all()
    return jsonify({'requests': [r.json() for r in waiting]})


@api.route('/api/admin/account-requests/<int:request_id>/avatar', methods=['GET'])
@admin_required
def account_request_avatar(request_id):
    waiting = db.session.get(AccountRequest, request_id)
    if waiting is None or not waiting.avatar:
        return Response(status=404)
    return Response(waiting.avatar, mimetype='image/webp', headers={
        # Never kept: SQLite gives the id to the next request.
        'Cache-Control': 'private, no-store',
        'X-Content-Type-Options': 'nosniff',
    })


@api.route('/api/admin/account-requests/<int:request_id>/approve', methods=['POST'])
@admin_required
@json_body
def approve_account_request(request_id):
    """Make the account, with the permissions the administrator picked for it."""
    waiting = db.session.get(AccountRequest, request_id)
    if waiting is None:
        return jsonify({'error': 'That request is no longer waiting.'}), 404
    if _taken(waiting.username):
        return jsonify({'error': f'There is an account called {waiting.username} now. '
                                 'Deny this request, and they can ask again with another name.'}), 409

    user = User(
        username=waiting.username,
        password=waiting.password,
        admin=False,
        permissions=perms.serialize_permissions(perms.clean_permissions(request.json_body.get('permissions'))),
        display_name=waiting.display_name,
        bio=waiting.bio,
        profile_public=True,
        created_at=datetime.utcnow(),
        avatar_version=0,
        disabled=False,
    )
    db.session.add(user)
    db.session.flush()
    if waiting.avatar:
        target = _avatar_path(user.id)
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(waiting.avatar)
            user.avatar_version = 1
        except OSError as ex:
            # They can add it again from their profile.
            logger.warning(f'Could not save the picture of {waiting.username}: {ex}')
    db.session.delete(waiting)
    db.session.commit()
    logger.info(f"Admin '{current_user.username}' approved the account '{user.username}'")
    return jsonify({'user': user.admin_json()}), 201


@api.route('/api/admin/account-requests/<int:request_id>', methods=['DELETE'])
@admin_required
def deny_account_request(request_id):
    waiting = db.session.get(AccountRequest, request_id)
    if waiting is None:
        return jsonify({'error': 'That request is no longer waiting.'}), 404
    username = waiting.username
    db.session.delete(waiting)
    db.session.commit()
    logger.info(f"Admin '{current_user.username}' denied the account '{username}'")
    return jsonify({'denied': True})
