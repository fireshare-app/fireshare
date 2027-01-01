"""Hearth's own routes: what this server offers, signing a device in and out,
and invites.

Everything else the app uses is the API the website uses, opened to a device's token by
device_tokens.ALLOWED.
"""
import base64
import binascii
import io
import json
import os
import re
import secrets
from datetime import datetime, timedelta
from pathlib import Path

from flask import Response, current_app, g, jsonify, render_template, request
from flask_login import current_user, login_required
from itsdangerous import BadSignature, URLSafeTimedSerializer
from sqlalchemy.exc import IntegrityError
from werkzeug.security import check_password_hash, generate_password_hash

from .. import chunked_upload, db, device_tokens, env_settings, hearth, logger, login_throttle, moderation, private_messages, server_invites, signup, website
from .. import permissions as perms
from ..ip_whitelist import get_client_ip, login_ip_required
from ..jsonfile import write_json_atomic
from ..models import AccountRequest, AccountSignup, AppCapture, AppSession, ServerInvite, ServerInviteUse, User, Video, VideoInfo
from ..quick_share import address
from . import account_requests, api
from .decorators import admin_required, browse_requires_login, json_body, require_perm
from .helpers import config_file_path, get_steamgriddb_api_key, in_library, load_config, put_in_library, resolve_upload_directory, sanitize_upload_folder
from .profile import AVATAR_MAX_UPLOAD_BYTES, _store_profile_image, admit_profile_image, encode_profile_image

# What the app and this server have to agree on. Something new only takes a name in me_json's
# features, which an app that doesn't know it ignores. API_VERSION goes up by one when what an
# app relies on changes or goes, and an app too old for API_OLDEST is told to update. Leave
# API_OLDEST where it is for as long as the apps from before the change still work here.
API_VERSION = 1
API_OLDEST = 1
MFA_SECONDS = 300
WRONG = 'That username or password isn\'t right.'
BAD_INVITE = 'This invite doesn\'t work. It may have expired or been used up. Ask for a new one.'
# How much an account may keep of its game capture settings, as JSON.
CAPTURE_MOST = 32 * 1024
# The app sends one it has already made small. Someone's own can be an animation, which it
# sends as it is (AVATAR_MAX_UPLOAD_BYTES).
PICTURE_MOST = 2 * 1024 * 1024
FILE_HASH_RE = re.compile(r'^[0-9a-f]{32}\Z')
UPLOAD_ID_RE = re.compile(r'^[A-Za-z0-9_-]{16,128}$')


def _no_store(response):
    response.headers['Cache-Control'] = 'no-store'
    return response


def _signed_in(user, status=200):
    """A new device's token, for the app to keep. Commits."""
    session, token = device_tokens.issue(user, request.json_body.get('device'), get_client_ip())
    user.last_login_at = datetime.utcnow()
    db.session.commit()
    logger.info(f"'{user.username}' signed in with Hearth on '{session.name}'")
    return _no_store(jsonify({'token': token, 'me': me_json(user)})), status


def me_json(user, conf=None):
    conf = conf or hearth.settings()
    restriction = moderation.restriction_for(user.id, None)
    # An app from before private_messages was a permission goes by the feature alone.
    features = [f for f in hearth.features(conf) if f != 'private' or user.can(perms.PRIVATE_MESSAGES)]
    return {
        'id': user.id,
        **user.mention_json(),
        'admin': bool(user.admin),
        # Not the ones for what this server has turned off.
        'permissions': hearth.permissions_in(
            perms.GRANTABLE_PERMISSIONS if user.admin else sorted(perms.working(user.granted_permissions)), conf),
        'must_change_password': bool(user.must_change_password),
        'may_invite_with': server_invites.may_give(user) if conf['invites'] and user.can(perms.INVITE_PEOPLE) else [],
        'moderator': moderation.is_moderator(user, perms.MODERATE_ROOMS),
        'restriction': restriction,
        'status': user.presence or 'online',
        # What this server can do that ones before it couldn't, for the app to offer.
        # room_permissions: writing, voice, private messages, the limits and permanent links
        # are permissions of their own. Before, use_rooms, manage_rooms and invite_people had them.
        # moments: /api/video/<id>/moments, and `at` with a new comment. media_context:
        # /api/video/<id>/context and /api/image/<id>/context.
        'features': ['chat_only', 'known_files', 'reactions', 'pins', 'mentions', 'animated_pictures', 'private_uploads', 'capture', 'room_permissions', 'moments', 'media_context', *features],
        # Whether games can be looked up here, for their names and covers.
        'steamgriddb': bool(get_steamgriddb_api_key()),
    }


def _config():
    try:
        return load_config()
    except (OSError, ValueError):
        return {}


def _own_name(config):
    section = config.get('hearth') if isinstance(config, dict) else None
    name = section.get('server_name') if isinstance(section, dict) else None
    return env_settings.clean_server_name(name)[:env_settings.SERVER_NAME_MAX] if isinstance(name, str) else ''


def server_name(config):
    """What the app calls this server. The website and the previews of shared links go by
    SHARE_SITE_NAME whatever this is."""
    return _own_name(config) or current_app.config['SHARE_SITE_NAME']


def _picture_file():
    return Path(current_app.config['PATHS']['data']) / 'app_server_picture.webp'


def server_picture():
    """The app's icon for this server, or None. It goes whole with the name, so the app has
    it before anyone signs in and keeps it while the server can't be reached."""
    try:
        return 'data:image/webp;base64,' + base64.b64encode(_picture_file().read_bytes()).decode()
    except OSError:
        return None


@api.route('/api/app/info', methods=['GET'])
def app_info():
    """What the app shows before anyone signs in. Open to all, so nothing here says who
    or how much is here, nor which version runs."""
    config = _config()
    return _no_store(jsonify({
        'fireshare': True,
        'api': API_VERSION,
        'api_oldest': API_OLDEST,
        'name': server_name(config),
        'picture': server_picture(),
        # on: there are rooms. unset: the library only. off: the app may not sign in.
        'hearth': hearth.state(config),
        'voice': hearth.enabled(config) and hearth.settings(config)['voice']
                 and (hearth.key() is not None or not hearth.uses_livekit()),
        # Whether someone without an account or an invite can create one: off, approval or open.
        # account_requests is for an app from before there were three.
        'signup': signup.mode(config),
        'account_requests': account_requests.enabled(config),
    }))


def _page_invite(config):
    """The end of the permanent link an administrator put on the Hearth page, while the page is
    what visitors see and the link works. None otherwise."""
    access, front = website.read(config)
    link = (config.get('app_config') or {}).get('hearth_page_invite')
    if access == website.EVERYONE or front != website.HEARTH or not link or not hearth.settings(config)['invites']:
        return None
    invite, _ = server_invites.find(link)
    return invite.link if invite is not None else None


@api.route('/api/hearth-page', methods=['GET'])
def hearth_page():
    """What the website's page about getting Hearth shows of this server. The rest the page
    knows: its own address, and what /api/config says is on."""
    if hearth.refused():
        return jsonify({'error': 'Hearth is turned off on this server.'}), 404
    config = _config()
    return _no_store(jsonify({'name': server_name(config), 'picture': server_picture(), 'invite': _page_invite(config)}))


def _take_off_page(link):
    """A link that was deleted is off the Hearth page for good: someone else may choose the
    same end for theirs."""
    try:
        with open(config_file_path()) as f:
            config = json.load(f)
        app_config = config['app_config']
        if link and app_config.get('hearth_page_invite') == link:
            app_config['hearth_page_invite'] = ''
            write_json_atomic(config_file_path(), config, indent=2)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        logger.warning(f'Could not take a deleted invite off the Hearth page: {e}')


@api.route('/api/app/capture', methods=['GET', 'PUT'])
@login_required
@json_body
def app_capture():
    """How this account set up game capture in the app, for its other PCs. Only its own."""
    kept = db.session.get(AppCapture, current_user.id)
    if request.method == 'GET':
        return _no_store(jsonify({'settings': json.loads(kept.settings) if kept else None}))
    settings = request.json_body.get('settings')
    if not isinstance(settings, dict):
        return jsonify({'error': 'Send the settings.'}), 400
    text = json.dumps(settings, separators=(',', ':'))
    if len(text.encode()) > CAPTURE_MOST:
        return jsonify({'error': 'That is more than can be kept.'}), 413
    # Two of the account's PCs may be the first at once: the last one counts.
    db.session.merge(AppCapture(user_id=current_user.id, settings=text, updated_at=datetime.utcnow()))
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        AppCapture.query.filter_by(user_id=current_user.id).update({'settings': text, 'updated_at': datetime.utcnow()})
        db.session.commit()
    return Response(status=204)


@api.route('/api/app/server-name', methods=['GET', 'PUT'])
@admin_required
@json_body
def app_server_name():
    """What the app calls this server, for an administrator to change. Blank goes back to
    the name it has without one."""
    locked = 'hearth.server_name' in env_settings.locks()
    if request.method == 'PUT':
        name, most = request.json_body.get('name'), env_settings.SERVER_NAME_MAX
        if locked:
            return jsonify({'error': 'The name is set in the server\'s own configuration.'}), 409
        name = env_settings.clean_server_name(name) if isinstance(name, str) else None
        if name is None or len(name) > most:
            return jsonify({'error': f'Use a name of up to {most} characters.'}), 400
        with open(config_file_path()) as f:
            config = json.load(f)
        section = config.get('hearth') if isinstance(config.get('hearth'), dict) else {}
        write_json_atomic(config_file_path(), config | {'hearth': section | {'server_name': name}}, indent=2)
        logger.info(f"'{current_user.username}' changed the server's name in the app to '{name}'")
    config = _config()
    return _no_store(jsonify({'name': _own_name(config), 'shown': server_name(config),
                              'default': current_app.config['SHARE_SITE_NAME'], 'locked': locked,
                              'picture': server_picture()}))


def _body_most(limit):
    """How long a request with a picture of up to `limit` bytes may be. nginx has to let it through."""
    return limit * 4 // 3 + 1024


def _sent_picture(limit=PICTURE_MOST):
    """The picture in a request's body, and what is wrong with it: one of them is None."""
    most = _body_most(limit)
    # Read one byte past the most, as a body may not say how long it is.
    raw = b'' if (request.content_length or 0) > most else request.stream.read(most + 1)
    if not raw or len(raw) > most:
        return None, f'Use a picture of up to {limit // (1024 * 1024)} MB.'
    try:
        return base64.b64decode(json.loads(raw)['picture'], validate=True), None
    except (binascii.Error, KeyError, TypeError, ValueError):
        return None, 'That picture could not be read.'


@api.route('/api/app/my-picture', methods=['PUT'], defaults={'kind': 'avatar'})
@api.route('/api/app/my-banner', methods=['PUT'], defaults={'kind': 'banner'})
@login_required
def app_own_picture(kind):
    """Someone's own profile picture or banner. The website sends these as a form, which
    the app's calls don't do. They are taken off the way the website does it."""
    admit_profile_image(AVATAR_MAX_UPLOAD_BYTES * 4 // 3)
    picture, error = _sent_picture(AVATAR_MAX_UPLOAD_BYTES)
    error = error or _store_profile_image(current_user, io.BytesIO(picture), kind)
    if error:
        return jsonify({'error': error}), 400
    if kind == 'avatar':
        current_user.avatar_version = (current_user.avatar_version or 0) + 1
    else:
        current_user.banner_version = (current_user.banner_version or 0) + 1
    db.session.commit()
    logger.info(f"'{current_user.username}' changed their {kind} in the app")
    return _no_store(jsonify({'avatar_url': current_user.avatar_url(), 'banner_url': current_user.banner_url()}))


@api.route('/api/app/server-picture', methods=['PUT', 'DELETE'])
@admin_required
def app_server_picture():
    """The app's icon for this server, for an administrator to change. The page an
    invite opens shows it too. The rest of the website keeps Fireshare's own."""
    file = _picture_file()
    if request.method == 'DELETE':
        file.unlink(missing_ok=True)
        logger.info(f"'{current_user.username}' took off the server's picture in the app")
        return _no_store(jsonify({'picture': None}))
    picture, error = _sent_picture()
    data, error = (None, error) if error else encode_profile_image(io.BytesIO(picture), 'server')
    if error:
        return jsonify({'error': error}), 400
    new = file.with_name(f'{file.name}.{secrets.token_hex(4)}.tmp')
    try:
        new.write_bytes(data)
        os.replace(new, file)
    except OSError as ex:
        new.unlink(missing_ok=True)
        logger.error(f"Failed to save the server's picture: {ex}")
        return jsonify({'error': 'The picture could not be saved on the server.'}), 500
    logger.info(f"'{current_user.username}' changed the server's picture in the app")
    return _no_store(jsonify({'picture': server_picture()}))


# ---------------------------------------------------------------------------
# Signing in
# ---------------------------------------------------------------------------

def _mfa_step():
    return URLSafeTimedSerializer(current_app.config['SECRET_KEY'], salt='app-login-mfa')


def _password_mark(user):
    # Changes with the password, so a step begun before that can't be finished after it.
    return user.password[-16:]


@api.route('/api/app/login', methods=['POST'])
@login_ip_required
@json_body
def app_login():
    body = request.json_body
    username, password = body.get('username'), body.get('password')
    if (not isinstance(username, str) or not isinstance(password, str) or len(username) > 256
            or len(password) > perms.PASSWORD_MAX_LENGTH):
        return jsonify({'error': WRONG}), 401
    ip = get_client_ip()
    wait = login_throttle.retry_after(ip, username)
    if wait:
        return jsonify({'error': f'Too many failed attempts. Try again in {wait} seconds.'}), 429, {'Retry-After': str(wait)}

    user = User.query.filter_by(username=username).first()
    # As on the website, an account that is disabled or not set up yet answers like a
    # wrong password.
    if not (user and user.password and not user.disabled and check_password_hash(user.password, password)):
        if not user and account_requests.is_waiting(username, password):
            return jsonify({'error': 'Your account is waiting for an administrator to approve it.'}), 403
        login_throttle.record_failure(ip, username)
        return jsonify({'error': WRONG}), 401
    if user.mfa_enabled and user.totp_secret:
        # Asked for only now: whether an account has it on is its owner's to know.
        step = _mfa_step().dumps({'u': user.id, 'p': _password_mark(user)})
        return _no_store(jsonify({'mfa_required': True, 'step': step}))
    login_throttle.clear(ip, username)
    return _signed_in(user)


@api.route('/api/app/login/mfa', methods=['POST'])
@login_ip_required
@json_body
def app_login_mfa():
    from ..auth import _verify_totp  # auth imports this package
    over = jsonify({'error': 'That took too long. Sign in again.', 'restart': True}), 401
    step = request.json_body.get('step')
    try:
        data = _mfa_step().loads(step if isinstance(step, str) and len(step) < 512 else '', max_age=MFA_SECONDS)
        user = db.session.get(User, int(data['u']))
    except (BadSignature, KeyError, TypeError, ValueError):
        return over
    if (user is None or user.disabled or not user.password or not user.mfa_enabled or not user.totp_secret
            or data.get('p') != _password_mark(user)):
        return over
    ip = get_client_ip()
    wait = login_throttle.retry_after(ip, user.username)
    if wait:
        return jsonify({'error': f'Too many failed attempts. Try again in {wait} seconds.'}), 429, {'Retry-After': str(wait)}
    matched = _verify_totp(user, request.json_body.get('code'))
    if matched is None:
        login_throttle.record_failure(ip, user.username)
        return jsonify({'error': 'That code isn\'t right.'}), 401
    # Each code is taken once, also by two requests at the same moment.
    taken = User.query.filter(User.id == user.id, db.or_(User.totp_last_used.is_(None), User.totp_last_used < matched)).update(
        {User.totp_last_used: matched}, synchronize_session=False)
    if taken != 1:
        db.session.rollback()
        return jsonify({'error': 'That code isn\'t right.'}), 401
    login_throttle.clear(ip, user.username)
    return _signed_in(user)


@api.route('/api/app/me', methods=['GET'])
@login_required
def app_me():
    return _no_store(jsonify(me_json(current_user)))


@api.route('/api/app/logout', methods=['POST'])
@login_required
def app_logout():
    if g.app_session is not None:
        private_messages.signed_out(g.app_session)
        db.session.delete(g.app_session)
        db.session.commit()
    return jsonify({'signed_out': True})


@api.route('/api/app/sessions', methods=['GET'])
@login_required
def app_sessions():
    here = g.app_session.id if g.app_session is not None else None
    found = AppSession.query.filter_by(user_id=current_user.id).order_by(AppSession.last_used_at.desc()).all()
    return _no_store(jsonify({'devices': [s.json() | {'this': s.id == here}
                                          for s in found if device_tokens.is_current(s)]}))


@api.route('/api/app/sessions/<int:session_id>', methods=['DELETE'])
@login_required
def app_end_session(session_id):
    session = AppSession.query.filter_by(id=session_id, user_id=current_user.id).first()
    if session is None:
        return jsonify({'error': 'That device is already signed out.'}), 404
    private_messages.signed_out(session)
    db.session.delete(session)
    db.session.commit()
    return jsonify({'signed_out': True})


# ---------------------------------------------------------------------------
# Creating an account without an invite (signup.py)
# ---------------------------------------------------------------------------

NOT_WAITING = 'This server isn\'t waiting to let you in any more. An administrator may have turned your request down. You can ask again.'


@api.route('/api/app/signup', methods=['POST'])
@login_ip_required
@json_body
def app_signup():
    """Make the account and sign its first device in, or have it wait for an administrator.
    While it waits the app holds a claim, which app_signup_check trades for a sign-in."""
    made = account_requests.make(request.json_body, for_hearth=True)
    if made.refused:
        return made.refused
    if made.waiting:
        return _no_store(jsonify({'waiting': True, 'claim': made.claim})), 202
    logger.info(f"'{made.user.username}' created an account from Hearth")
    return _signed_in(made.user, 201)


@api.route('/api/app/signup/check', methods=['POST'])
@login_ip_required
@json_body
def app_signup_check():
    """What became of a request: still waiting, approved (and this device is signed in), or
    neither. Approved but not to be signed in to without the password, where that was changed
    since or two-factor was turned on, it says so."""
    ip = get_client_ip()
    throttled = _throttled(ip)
    if throttled:
        return throttled
    # `over` has the app stop asking, which a 404 from something in between doesn't.
    gone = jsonify({'error': NOT_WAITING, 'over': True}), 404
    claim = request.json_body.get('claim')
    if not signup.is_claim(claim):
        login_throttle.record_failure(ip, None)
        return gone
    claim_hash = signup.hash_claim(claim)
    if AccountRequest.query.filter_by(claim_hash=claim_hash).first():
        return _no_store(jsonify({'waiting': True}))
    row = AccountSignup.query.filter_by(claim_hash=claim_hash).first()
    user = db.session.get(User, row.user_id) if row is not None and row.user_id else None
    if user is None or user.disabled or row.claim_until <= datetime.utcnow():
        login_throttle.record_failure(ip, None)
        return gone
    if (user.mfa_enabled and user.totp_secret) or row.password_mark != signup.password_mark(user):
        return _no_store(jsonify({'sign_in': True}))
    if not signup.take_claim(row):
        db.session.rollback()
        return gone
    return _signed_in(user)


# ---------------------------------------------------------------------------
# Invites
# ---------------------------------------------------------------------------

@api.route('/join', methods=['GET'])
def join_page():
    """What an invite's link opens. The code is after the #, which this never sees: the
    page hands the whole link on to the app, and asks look_at_invite what to say about it,
    with the code in the body as the app does. Its own page, without the website's
    scripts, so nothing an operator adds there (analytics) runs beside a code."""
    nonce = secrets.token_urlsafe(16)
    response = Response(render_template('join.html', name=current_app.config['SHARE_SITE_NAME'], nonce=nonce),
                        mimetype='text/html')
    response.headers['Content-Security-Policy'] = (
        f"default-src 'none'; style-src 'nonce-{nonce}'; script-src 'nonce-{nonce}'; "
        "img-src 'self' data:; font-src 'self'; connect-src 'self'; "
        "base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
    response.headers['Referrer-Policy'] = 'no-referrer'
    response.headers['X-Content-Type-Options'] = 'nosniff'
    return _no_store(response)


NO_PERMANENT = {'error': 'You don\'t have permission to make permanent links here.'}
LINK_TAKEN = {'field': 'link', 'error': 'Another invite on this server ends like that already. Choose something else.'}
INVITES_OFF = {'error': 'Invites are turned off on this server.'}


def _throttled(ip):
    wait = login_throttle.retry_after(ip, None)
    return (jsonify({'error': f'Too many attempts. Try again in {wait} seconds.'}), 429,
            {'Retry-After': str(wait)}) if wait else None


def _some_pictures():
    """Thumbnails of the newest clips, for the page an invite opens. Only what a visitor
    who isn't signed in finds in the library as well."""
    if browse_requires_login():
        return []
    found = (db.session.query(Video.video_id).join(VideoInfo, VideoInfo.video_id == Video.video_id)
             .filter(VideoInfo.private.is_(False), VideoInfo.password_hash.is_(None), Video.available.is_(True),
                     Video.deleted_at.is_(None), *in_library(VideoInfo))
             .order_by(Video.created_at.desc(), Video.id.desc()).limit(5).all())
    return [f'/_content/derived/{video_id}/thumbnail' for video_id, in found]


@api.route('/api/app/invite/look', methods=['POST'])
@login_ip_required
@json_body
def look_at_invite():
    if not hearth.settings()['invites']:
        return jsonify(INVITES_OFF), 404
    ip = get_client_ip()
    throttled = _throttled(ip)
    if throttled:
        return throttled
    invite, maker = server_invites.find(request.json_body.get('code'))
    if invite is None:
        login_throttle.record_failure(ip, None)
        return jsonify({'error': BAD_INVITE}), 404
    return _no_store(jsonify({'server': server_name(_config()), 'picture': server_picture(), 'from': maker.name,
                              'from_avatar': maker.avatar_url(), **_limits_json(invite),
                              'uses_left': None if invite.link else invite.max_uses - invite.uses, 'pictures': _some_pictures()}))


@api.route('/api/app/invite/accept', methods=['POST'])
@login_ip_required
@json_body
def accept_invite():
    """Make the account and sign its first device in."""
    if not hearth.settings()['invites']:
        return jsonify(INVITES_OFF), 404
    body = request.json_body
    throttled = _throttled(get_client_ip())
    if throttled:
        return throttled
    invite, maker = server_invites.find(body.get('code'))
    if invite is None:
        login_throttle.record_failure(get_client_ip(), None)
        return jsonify({'error': BAD_INVITE}), 404
    # By address, an IPv6 network counting as one.
    ip = address()
    if server_invites.too_many_accounts(ip):
        return jsonify({'error': 'Several accounts were just made from this network. Try again in an hour.'}), 429
    for field, error in (('username', perms.username_error(body.get('username'))),
                         ('password', perms.password_error(body.get('password'))),
                         ('display_name', perms.display_name_error(body.get('display_name')))):
        if error:
            return jsonify({'error': error, 'field': field}), 400
    username = perms.normalize_username(body['username'])
    taken = jsonify({'error': 'That username is taken.', 'field': 'username'}), 409
    if account_requests._taken(username):
        return taken
    password = generate_password_hash(body['password'], method='pbkdf2:sha256')

    granted = server_invites.permissions_of(invite, maker)
    invite_id = invite.id
    if not server_invites.take_use(invite):
        db.session.rollback()
        return jsonify({'error': BAD_INVITE}), 404
    user = User(username=username, password=password, admin=False, permissions=perms.serialize_permissions(granted),
                display_name=perms.clean_display_name(body.get('display_name')), profile_public=True,
                created_at=datetime.utcnow(), avatar_version=0, disabled=False)
    db.session.add(user)
    try:
        db.session.flush()
        db.session.add(ServerInviteUse(invite_id=invite_id, user_id=user.id, ip=ip, created_at=datetime.utcnow()))
        logger.info(f"'{username}' made an account with invite {invite_id} from '{maker.username}'")
        return _signed_in(user, 201)
    except IntegrityError:
        # Someone took the name in the same moment. The use goes back with the rest.
        db.session.rollback()
        return taken


def _limits_json(invite):
    """Until when and how often it works. A permanent one has neither."""
    if invite.link:
        return {'expires_at': None, 'max_uses': None}
    return {'expires_at': invite.expires_at.isoformat() + 'Z', 'max_uses': invite.max_uses}


def _invite_json(invite, accounts=(), maker=None):
    return {
        'id': invite.id, 'note': invite.note, 'uses': invite.uses, **_limits_json(invite),
        # The end of a permanent one's address, and whether it is turned on.
        'link': invite.link, 'on': invite.revoked_at is None,
        'created_at': invite.created_at.isoformat() + 'Z',
        'permissions': sorted(perms.parse_permissions(invite.permissions)),
        'from': maker.name if maker else None, 'mine': invite.created_by == current_user.id,
        'accounts': list(accounts),
    }


@require_perm(perms.INVITE_PEOPLE)
@json_body
def server_invites_route():
    if request.method == 'GET':
        I = ServerInvite
        q = I.query.filter(server_invites.listed())
        if not current_user.admin:
            q = q.filter(I.created_by == current_user.id)
        found = q.order_by(I.id.desc()).all()
        used = {}
        if found:
            rows = (db.session.query(ServerInviteUse.invite_id, User.username)
                    .join(User, User.id == ServerInviteUse.user_id)
                    .filter(ServerInviteUse.invite_id.in_([i.id for i in found])).all())
            for invite_id, username in rows:
                used.setdefault(invite_id, []).append(username)
        makers = {u.id: u for u in User.query.filter(User.id.in_({i.created_by for i in found})).all()} if found else {}
        return _no_store(jsonify({
            'invites': [_invite_json(i, used.get(i.id, ()), makers.get(i.created_by)) for i in found],
            'may_give': [perms.permission_json(p) | {'default': p in server_invites.DEFAULT_PERMISSIONS}
                         for p in server_invites.may_give(current_user)],
        }))

    if not hearth.settings()['invites']:
        return jsonify(INVITES_OFF), 403
    body = request.json_body
    link = None
    if body.get('link') is not None:
        if not current_user.can(perms.PERMANENT_INVITES):
            return jsonify(NO_PERMANENT), 403
        link = server_invites.clean_link(body['link'])
        if link is None:
            return jsonify({'field': 'link', 'error': f'The end of the link must be {server_invites.LINK_MIN}-{server_invites.LINK_MAX} letters, '
                            'numbers, dashes or underscores, and start and end with a letter or number.'}), 400
        if ServerInvite.query.filter_by(link=link).first():
            return jsonify(LINK_TAKEN), 409
    limits = {}
    for name, default, most in (('max_uses', server_invites.DEFAULT_USES, server_invites.MAX_USES),
                                ('days', server_invites.DEFAULT_DAYS, server_invites.MAX_DAYS)):
        value = body.get(name, default)
        if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= most:
            return jsonify({'error': f'{name} must be 1 to {most}.'}), 400
        limits[name] = value
    allowed = server_invites.may_give(current_user)
    wanted = body.get('permissions', [p for p in server_invites.DEFAULT_PERMISSIONS if p in allowed])
    if not isinstance(wanted, list) or not all(isinstance(p, str) for p in wanted):
        return jsonify({'error': 'permissions must be a list.'}), 400
    if set(wanted) - set(allowed):
        # Said, not dropped: the link would otherwise do less than its maker thinks.
        return jsonify({'error': 'You can\'t give some of those permissions with an invite.'}), 403
    if server_invites.active_count(current_user) >= server_invites.MAX_ACTIVE:
        return jsonify({'error': f'You already have {server_invites.MAX_ACTIVE} invites. Revoke one first.'}), 409
    code = link or server_invites.new_code()
    now = datetime.utcnow()
    # A chosen code can be chosen again after its invite is deleted, so it is no hash that has to stay unique.
    invite = ServerInvite(code_hash=server_invites.hash_code(server_invites.new_code() if link else code), created_by=current_user.id,
                          permissions=perms.serialize_permissions(wanted), uses=0,
                          note=perms.clean_text_field(body.get('note'), 64), link=link,
                          max_uses=server_invites.NO_LIMIT if link else limits['max_uses'], created_at=now,
                          expires_at=server_invites.NO_END if link else now + timedelta(days=limits['days']))
    db.session.add(invite)
    try:
        db.session.commit()
    except IntegrityError:
        # Someone else chose it in the same moment.
        db.session.rollback()
        return jsonify(LINK_TAKEN), 409
    logger.info(f"'{current_user.username}' made " + (f"the permanent invite {invite.id}" if link else f"invite {invite.id} for {invite.max_uses} account(s)"))
    # The app adds the server's address: it knows the one that works from where it is.
    return _no_store(jsonify({'invite': _invite_json(invite, maker=current_user), 'code': code})), 201


# The name the routes list uses; the function's own would hide the module above.
api.add_url_rule('/api/app/invites', 'server_invites', server_invites_route, methods=['GET', 'POST'])


def _listed_invite(invite_id):
    """This invite, if it is this account's or an administrator asks, else None."""
    invite = db.session.get(ServerInvite, invite_id)
    return invite if invite is not None and (invite.created_by == current_user.id or current_user.admin) else None


@api.route('/api/app/invites/<int:invite_id>', methods=['PUT'])
@require_perm(perms.INVITE_PEOPLE)
@json_body
def switch_server_invite(invite_id):
    """Turn a permanent invite off, or on again."""
    on = request.json_body.get('on')
    if not isinstance(on, bool):
        return jsonify({'error': 'on must be true or false.'}), 400
    invite = _listed_invite(invite_id)
    if invite is None or not invite.link:
        return jsonify({'error': 'That invite is gone.'}), 404
    if on and not current_user.can(perms.PERMANENT_INVITES):
        return jsonify(NO_PERMANENT), 403
    invite.revoked_at = None if on else invite.revoked_at or datetime.utcnow()
    db.session.commit()
    logger.info(f"'{current_user.username}' turned invite {invite.id} {'on' if on else 'off'}")
    return jsonify({'on': on})


@api.route('/api/app/invites/<int:invite_id>', methods=['DELETE'])
@require_perm(perms.INVITE_PEOPLE)
def revoke_server_invite(invite_id):
    """Stop an invite. With ?accounts=disable, an administrator also disables every
    account it made: for a link that got out."""
    invite = _listed_invite(invite_id)
    if invite is None:
        return jsonify({'error': 'That invite is gone.'}), 404
    invite.revoked_at = invite.revoked_at or datetime.utcnow()
    # A permanent one's end is free to be chosen again.
    link, invite.link = invite.link, None
    disabled = 0
    if request.args.get('accounts') == 'disable':
        if not current_user.admin:
            return jsonify({'error': 'Only an administrator can disable accounts.'}), 403
        made = User.query.join(ServerInviteUse, ServerInviteUse.user_id == User.id).filter(
            ServerInviteUse.invite_id == invite.id, User.admin.isnot(True)).all()
        for user in made:
            disabled += not user.disabled
            user.disabled = True
    db.session.commit()
    _take_off_page(link)
    logger.info(f"'{current_user.username}' revoked invite {invite.id}" + (f' and disabled {disabled} account(s)' if disabled else ''))
    return jsonify({'revoked': True, 'disabled': disabled})


# ---------------------------------------------------------------------------
# Uploading
# ---------------------------------------------------------------------------

@api.route('/api/app/known-file', methods=['POST'])
@json_body
@require_perm(perms.UPLOAD)
def app_known_file():
    """The id the library has a file under, for the app to post that one and not send the file
    again. Asked by its hash (util.video_id, util.image_id). It says no more than uploading the
    file would, and does what that would: for the library too (chat_only not set), one sent
    to a room only joins it."""
    from .image import known_image
    from .upload import known_video, may_see_existing
    body = request.json_body
    find, file_hash = {'video': known_video, 'image': known_image}.get(str(body.get('kind'))), body.get('hash')
    if find is None or not isinstance(file_hash, str) or not FILE_HASH_RE.match(file_hash):
        return jsonify({'error': 'Bad file.'}), 400
    item = find(file_hash)
    if item is None or not may_see_existing(item, current_user):
        return _no_store(jsonify({'id': None}))
    if not body.get('chat_only'):
        put_in_library(item, current_user)
    return _no_store(jsonify({'id': item.video_id if body['kind'] == 'video' else item.image_id}))


@api.route('/api/app/upload-parts', methods=['GET'])
@require_perm(perms.UPLOAD)
def app_upload_parts():
    """Which parts of an upload are here, so one that was interrupted carries on. The id is
    a random one the app made for that file; without it there is nothing to find."""
    upload_id = request.args.get('id') or ''
    if not UPLOAD_ID_RE.match(upload_id):
        return jsonify({'error': 'Bad upload id.'}), 400
    root = current_app.config['PATHS']['video']
    folder = sanitize_upload_folder(request.args.get('folder')) or load_config()['app_config']['admin_upload_folder_name']
    directory = resolve_upload_directory(root, folder)
    return _no_store(jsonify({'parts': chunked_upload.parts_here(directory, upload_id) if directory else []}))
