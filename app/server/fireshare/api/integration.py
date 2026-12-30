"""Routes for another service that saves videos and images to this library, such as a chat bot.

They are on only while INTEGRATION_API_TOKEN is set, and take that secret as
"Authorization: Bearer <token>". It can add them, under a profile or the account of whoever
posted them, and remove the ones it added. It can see what the accounts here are called, and
nothing else about them. It can't list the library or change settings.
"""
from functools import wraps

from flask import current_app, jsonify, request

from .. import db, poster_profiles, trash, upload_limits, media_import
from ..models import Image, Video, VideoInfo
from . import api
from .decorators import json_body
from .helpers import bearer_token_is, parse_client_mtime
from .misc import _get_local_version

# What this version can do, for a service that works with many versions. 'images' comes on
# top while there is a folder for them.
FEATURES = ('import', 'remove', 'uncredit', 'profiles', 'accounts', 'folders', 'gone')

# How many ids and keys can be asked about at once.
MAX_ASKED = 500


def _refuse(status, error, message):
    return jsonify({'error': error, 'message': message}), status


def integration_token_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        token = current_app.config.get('INTEGRATION_API_TOKEN')
        if not token:
            return _refuse(404, 'off', 'This Fireshare takes no integrations.')
        if not bearer_token_is(token):
            return _refuse(401, 'unauthorized', 'A valid integration token is required.')
        return f(*args, **kwargs)
    return decorated


@api.route('/api/integration', methods=['GET'])
@integration_token_required
def integration_info():
    """The version, what it can do, what an import may be, and how many videos anyone
    with a link can open: `public` ones, and `link_only` ones that nothing here lists."""
    linkable = (Video.query.join(VideoInfo, VideoInfo.video_id == Video.video_id)
                .filter(Video.available.is_(True), VideoInfo.password_hash.is_(None)))
    return jsonify({
        'version': _get_local_version(),
        'features': [*FEATURES, *(['images'] if media_import.takes_images() else [])],
        'limits': {'upload_bytes': upload_limits.max_bytes(), 'resolution': upload_limits.resolution_limit(),
                   'image_pixels': upload_limits.max_image_pixels()},
        'videos': {
            'public': linkable.filter(VideoInfo.private.isnot(True), VideoInfo.chat_only.isnot(True)).count(),
            'link_only': linkable.filter((VideoInfo.private.is_(True) & VideoInfo.link_access.is_(None))
                                         | (VideoInfo.private.isnot(True) & VideoInfo.chat_only.is_(True))).count(),
        },
    })


@api.route('/api/integration/import', methods=['POST'])
@integration_token_required
@json_body
def start_import():
    """Fetch a video or image from its address and add it to the library, as the owner's upload.

    url          the file's address, on Discord (required)
    filename     its name, when the address doesn't end in it
    title        its title; the file's name when left out
    credited_to  who posted it, shown with it
    poster_key   the service's own id for whoever posted it: the file goes under a
                 profile of theirs, named credited_to (poster_profiles.py)
    make_profile false: only an account linked to them gets it (link_account), and no
                 profile is made
    poster_avatar  the address of their picture on Discord, for that profile
    source       what the service is saving from, shown with the profile: "Discord"
    folder       where in the library it goes, at most two deep, as "discord/clips";
                 the upload folder when left out
    posted_at    when, in milliseconds since the epoch; the date of a file that
                 carries none

    Answers 202 with the import's id, to ask about at /api/integration/import/<id>.
    """
    body = request.json_body
    try:
        row = media_import.start(
            body.get('url'), filename=body.get('filename'), title=body.get('title'),
            credited_to=body.get('credited_to'), poster_key=body.get('poster_key'),
            poster_avatar=body.get('poster_avatar'), poster_source=body.get('source'),
            make_profile=body.get('make_profile', True), folder=body.get('folder'),
            client_mtime=parse_client_mtime(body.get('posted_at')))
    except media_import.ImportRefused as e:
        return _refuse(e.status, e.error, str(e))
    return jsonify(media_import.to_json(row)), 202


@api.route('/api/integration/import/<import_id>', methods=['GET'])
@integration_token_required
def import_status(import_id):
    """How an import is going: downloading, saving, done with the link to it, or failed
    with the reason."""
    row = media_import.find(import_id)
    if row is None:
        return _refuse(404, 'not_found', 'There is no such import.')
    return jsonify(media_import.to_json(row))


def _imported(media_id):
    """The video or image, and None; or None, and why this service can't touch it."""
    row = Video.query.filter_by(video_id=media_id).first() or Image.query.filter_by(image_id=media_id).first()
    if row is None:
        return None, _refuse(404, 'not_found', 'That is not in the library.')
    if row.source_kind != media_import.SOURCE:
        return None, _refuse(403, 'not_imported', 'Only what was imported can be changed.')
    return row, None


@api.route('/api/integration/gone', methods=['POST'])
@integration_token_required
@json_body
def what_is_gone():
    """Which of these the service can forget, so it keeps nothing about people it no longer
    needs. Changes nothing.

    media     ids of what was saved here: answered are those deleted for good. What is in
              the trash can come back, so it isn't gone
    profiles  keys of people: `profiles` are those with neither a profile nor an account,
              `empty_profiles` those whose profile has nothing under it any more
    """
    asked = {}
    for field in ('media', 'profiles'):
        values = request.json_body.get(field) or []
        if not isinstance(values, list) or len(values) > MAX_ASKED or not all(isinstance(v, str) for v in values):
            return _refuse(400, f'bad_{field}', f'{field} is a list of {MAX_ASKED} at most.')
        asked[field] = values
    gone, empty = poster_profiles.unused(asked['profiles'])
    return jsonify({'media': media_import.gone(asked['media']), 'profiles': gone, 'empty_profiles': empty})


@api.route('/api/integration/media/<media_id>', methods=['DELETE'])
@integration_token_required
def remove_import(media_id):
    """Move a video or image that was imported here to the trash. No other can be removed."""
    row, refused = _imported(media_id)
    if refused:
        return refused
    try:
        trashed = trash.delete(row)
    except trash.TrashError as e:
        return _refuse(500, 'failed', str(e))
    return jsonify({'trashed': trashed, 'retention_days': trash.retention_days() if trashed else 0})


@api.route('/api/integration/media/<media_id>/credit', methods=['DELETE'])
@integration_token_required
def remove_credit(media_id):
    """Take the name of whoever posted an imported video or image off it, when they ask."""
    row, refused = _imported(media_id)
    if refused:
        return refused
    row.credited_to = None
    db.session.commit()
    return jsonify({'credited_to': None})


@api.route('/api/integration/profiles/<key>', methods=['PUT'])
@integration_token_required
@json_body
def put_profile(key):
    """Make the profile of the person with this key, or bring it up to date. What is saved
    with the same poster_key goes under it.

    name     what it is called
    avatar   the address of their picture on Discord; null takes the picture off, and
             left out leaves it as it is
    source   what made it, shown to administrators; kept from when it was made

    An account its person signs in to is theirs: nothing about it changes.
    """
    if not poster_profiles.is_key(key):
        return _refuse(400, 'bad_poster', 'A key is 16 to 64 letters, digits, dashes and underscores.')
    body = request.json_body
    user, made = poster_profiles.for_poster(
        key, media_import.clean_text(body.get('name'), media_import.MAX_CREDIT),
        media_import.clean_text(body.get('source'), 32))
    if 'avatar' in body:
        poster_profiles.set_picture(user.id, media_import.picture_url(body['avatar']))
    return jsonify({'url': f'/u/{user.username}', 'username': user.username, 'name': user.name,
                    'avatar_url': user.avatar_url(), 'profile_only': user.profile_only}), 201 if made else 200


@api.route('/api/integration/profiles/<key>', methods=['DELETE'])
@integration_token_required
def remove_profile(key):
    """Delete the profile of someone whose posts were saved here, when they ask. The
    videos and images stay, as the owner's. One that has become an account someone signs in to
    stays too, and no longer gets their posts."""
    user = poster_profiles.find(key)
    if user is None:
        return _refuse(404, 'not_found', 'There is no such profile.')
    return jsonify({'deleted': poster_profiles.forget(user, media_import.owner())})


@api.route('/api/integration/accounts', methods=['GET'])
@integration_token_required
def list_accounts():
    """What the accounts are called that a person's posts can go under, to pick one from.
    `key` is the poster_key of whoever it is linked to. A `disabled` one can't be picked: it
    is there because it is linked, and still gets that person's posts."""
    return jsonify({'accounts': [{'username': u.username, 'name': u.name, 'key': u.poster_key, 'disabled': bool(u.disabled)}
                                 for u in poster_profiles.accounts()]})


@api.route('/api/integration/profiles/<key>/account', methods=['PUT'])
@integration_token_required
@json_body
def link_account(key):
    """Have what the person with this key posts go under an account that is here already, in
    place of a profile. What was under their profile moves there, and the profile goes.

    username  the account's (required)
    source    where they post: "Discord"
    media     ids of what was saved here from them before; those that are the owner's, or
              nobody's since their profile was deleted, move there too
    """
    if not poster_profiles.is_key(key):
        return _refuse(400, 'bad_poster', 'A key is 16 to 64 letters, digits, dashes and underscores.')
    body = request.json_body
    media = body.get('media') or []
    if not isinstance(media, list) or not all(isinstance(m, str) for m in media):
        return _refuse(400, 'bad_media', 'media is a list of ids.')
    username = body.get('username')
    user = poster_profiles.link(
        key, username, media_import.clean_text(body.get('source'), 32), media_import.owner(),
        media, media_import.SOURCE) if isinstance(username, str) else None
    if user is None:
        return _refuse(404, 'no_account', 'There is no account with that name that someone can sign in to.')
    return jsonify({'url': f'/u/{user.username}', 'username': user.username, 'name': user.name})


@api.route('/api/integration/profiles/<key>/account', methods=['DELETE'])
@integration_token_required
def unlink_account(key):
    """Undo that. What is under the account stays there. A profile is never touched."""
    if not poster_profiles.unlink(key):
        return _refuse(404, 'not_found', 'There is no such link.')
    return jsonify({'linked': False})
