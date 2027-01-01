"""People creating an account themselves, and an administrator answering those who have to ask.

Who may, and when one waits, is signup.py's. Off unless an administrator turns it on.

A request is a row of its own, not a disabled User: until it is approved there is no
account, so nothing that lists, names or signs in accounts has to know about it.
Approving makes the User from what was asked for; denying deletes the request, and the
person may ask again.
"""
from dataclasses import dataclass
from datetime import datetime

from flask import Response, jsonify, request
from flask_login import current_user
from sqlalchemy.exc import IntegrityError
from werkzeug.security import check_password_hash, generate_password_hash

from .. import db, logger, login_throttle, signup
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
    return signup.mode(config if config is not None else load_config()) != signup.OFF


def waiting_count():
    return AccountRequest.query.count()


def is_waiting(username, password):
    """Whether these are the sign-in details of someone still waiting. Only the right
    password says so: to anyone else it is an ordinary failed sign-in."""
    waiting = AccountRequest.query.filter_by(username_key=username.strip().lower()).first()
    return waiting is not None and check_password_hash(waiting.password, password)


def _taken(username):
    return User.query.filter(db.func.lower(User.username) == username.lower()).first() is not None


@dataclass
class Made:
    """What came of asking for an account: one of these."""
    user: User = None        # made, and not committed
    claim: str = None        # waiting, with what Hearth signs in with later, and committed
    waiting: bool = False    # waiting, and committed
    refused: tuple = None    # the response


def _too_many_waiting(ip):
    return (AccountRequest.query.filter_by(ip=ip).count() >= MAX_WAITING_PER_ADDRESS
            or waiting_count() >= MAX_WAITING)


def _new_user(username, password, display_name, bio, permissions):
    return User(username=username, password=password, admin=False, permissions=perms.serialize_permissions(permissions),
                display_name=display_name, bio=bio, profile_public=True, created_at=datetime.utcnow(),
                avatar_version=0, disabled=False)


def _save_avatar(user, avatar):
    """Once the user has an id, in the caller's transaction."""
    if not avatar:
        return
    target = _avatar_path(user.id)
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(avatar)
        user.avatar_version = 1
    except OSError as ex:
        # They can add it again from their profile.
        logger.warning(f'Could not save the picture of {user.username}: {ex}')


def make(form, picture=None, for_hearth=False):
    """Make the account this form asks for, or have it wait for an administrator.

    An account that was made is left to the caller to commit, with what signing in adds."""
    config = load_config()
    mode = signup.mode(config)
    if mode == signup.OFF:
        return Made(refused=(jsonify({'error': 'Accounts can\'t be created here. Ask an administrator of this server for one.'}), 403))
    ip = address()
    # Failed tries count with failed sign-ins, so the form can't be used to go through
    # usernames either.
    wait = login_throttle.retry_after(ip, None)
    if wait:
        return Made(refused=(jsonify({'error': f'Too many attempts. Try again in {wait} seconds.'}), 429, {'Retry-After': str(wait)}))
    full = jsonify({'error': 'There are too many requests waiting already. Try again later.'}), 429
    reason = signup.reason_to_wait(config, ip) if mode == signup.OPEN else None
    waits = mode == signup.APPROVAL or reason is not None
    # Before any work is done for it.
    if waits and _too_many_waiting(ip):
        return Made(refused=full)

    for field, error in (('username', perms.username_error(form.get('username'))),
                         ('password', perms.password_error(form.get('password'))),
                         ('display_name', perms.display_name_error(form.get('display_name')))):
        if error:
            return Made(refused=(jsonify({'error': error, 'field': field}), 400))
    username = perms.normalize_username(form.get('username'))
    taken = jsonify({'error': 'That username is already taken.', 'field': 'username'}), 409
    if _taken(username) or AccountRequest.query.filter_by(username_key=username.lower()).first():
        login_throttle.record_failure(ip, None)
        return Made(refused=taken)
    avatar = None
    if picture:
        avatar, error = encode_profile_image(picture, 'avatar')
        if error:
            return Made(refused=(jsonify({'error': error, 'field': 'file'}), 400))
    password = generate_password_hash(form['password'], method='pbkdf2:sha256')
    display_name, bio = perms.clean_display_name(form.get('display_name')), perms.clean_bio(form.get('bio'))

    try:
        if not waits:
            user = _new_user(username, password, display_name, bio, signup.permissions(config))
            db.session.add(user)
            # From here the database is this request's to write, so the limits are asked
            # again: someone else may have been let in since.
            db.session.flush()
            reason = signup.reason_to_wait(config, ip)
            if reason is None:
                signup.record(user, ip)
                _save_avatar(user, avatar)
                return Made(user=user)
            db.session.rollback()
            if _too_many_waiting(ip):
                return Made(refused=full)
        claim = signup.new_claim() if for_hearth else None
        db.session.add(AccountRequest(
            username=username, username_key=username.lower(), password=password, display_name=display_name, bio=bio,
            avatar=avatar, ip=ip, created_at=datetime.utcnow(), reason=reason,
            claim_hash=signup.hash_claim(claim) if claim else None))
        db.session.commit()
    except IntegrityError:
        # Someone else asked for the same name in the same moment.
        db.session.rollback()
        return Made(refused=taken)
    logger.info(f"'{username}' asked for an account" + (f' (it waits: {reason})' if reason else ''))
    return Made(waiting=True, claim=claim)


@api.route('/api/account/request', methods=['POST'])
@login_ip_required
def request_account():
    """The website's form. Once the account is made, the page signs in with it."""
    if current_user.is_authenticated:
        return jsonify({'error': 'You already have an account.'}), 400
    # A form needs no permission to be sent from another site, and every visitor there has an
    # address of their own, which the limits would let in.
    if request.headers.get('Sec-Fetch-Site') == 'cross-site':
        return jsonify({'error': 'Accounts can only be created on this website.'}), 403
    admit_profile_image()
    made = make(request.form, request.files.get('file'))
    if made.refused:
        return made.refused
    if made.waiting:
        return jsonify({'requested': True}), 201
    db.session.commit()
    logger.info(f"'{made.user.username}' created an account")
    return jsonify({'created': True}), 201


@api.route('/api/admin/account-requests', methods=['GET'])
@admin_required
def list_account_requests():
    waiting = AccountRequest.query.order_by(AccountRequest.created_at, AccountRequest.id).all()
    return jsonify({'requests': [r.json() for r in waiting],
                    # What the administrator starts from when approving one.
                    'default_permissions': signup.permissions(load_config())})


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

    user = _new_user(waiting.username, waiting.password, waiting.display_name, waiting.bio,
                     perms.clean_permissions(request.json_body.get('permissions')))
    db.session.add(user)
    db.session.flush()
    signup.record(user, waiting.ip, approved=True, claim_hash=waiting.claim_hash, created_at=waiting.created_at)
    _save_avatar(user, waiting.avatar)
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


# ---------------------------------------------------------------------------
# Everyone from one address
# ---------------------------------------------------------------------------

@api.route('/api/admin/account-requests', methods=['DELETE'])
@admin_required
def deny_requests_from():
    """Deny every request from one address (?ip=)."""
    ip = request.args.get('ip')
    if not ip:
        return jsonify({'error': 'Which address?'}), 400
    denied = AccountRequest.query.filter_by(ip=ip).delete(synchronize_session=False)
    db.session.commit()
    logger.info(f"Admin '{current_user.username}' denied {denied} account request(s) from {ip}")
    return jsonify({'denied': denied})


@api.route('/api/admin/account-signups/disable', methods=['POST'])
@admin_required
@json_body
def disable_signups_from():
    """Disable the accounts created from one address, and deny the requests from it."""
    ip = request.json_body.get('ip')
    if not isinstance(ip, str) or not ip:
        return jsonify({'error': 'Which address?'}), 400
    names = signup.disable_from(ip)
    denied = AccountRequest.query.filter_by(ip=ip).delete(synchronize_session=False)
    db.session.commit()
    logger.info(f"Admin '{current_user.username}' disabled {len(names)} account(s) created from {ip}: {', '.join(names)}")
    return jsonify({'disabled': names, 'denied': denied})


@api.route('/api/admin/signup-permissions', methods=['GET'])
@admin_required
def signup_permissions():
    """What Settings offers to give new accounts, as the user list describes permissions."""
    from .users import access_json
    return jsonify(access_json(signup.MAY_GIVE))
