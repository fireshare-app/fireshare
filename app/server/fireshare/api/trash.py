"""The Trash page: what is in it, restoring it, and deleting it for good.

Who sees what is trash.may_see: administrators everything, anyone else what they
deleted. An item someone may not see is answered as one that isn't there.
"""
from flask import jsonify, request, Response, send_file
from flask_login import current_user, login_required

from .. import db, live_clips, logger, trash
from ..models import GameMetadata, ImageGameLink, User, Video, VideoGameLink
from . import api
from .decorators import admin_required, demo_restrict, json_body
from .helpers import _id_chunks, image_view_counts, video_view_counts

# The most items one request may name.
MAX_ITEMS = 5000


def _scope(value):
    """Whose items: everyone's (None), for an administrator who didn't ask for only
    their own, else the signed-in account's id."""
    return None if current_user.admin and value != 'mine' else current_user.id


def _named_items(find=None, may=None, missing='It is no longer in the trash.'):
    """(rows, errors) for the items named in the request's body, [{type, id}], or
    (None, Response) when it names none. Looks in the trash, unless given another
    `find(kind, id)` and `may(row)`."""
    find = find or trash.find
    may = may or (lambda row: trash.may_see(row, current_user))
    named = request.json_body.get('items')
    if not isinstance(named, list) or not named:
        return None, Response(status=400, response='Name at least one item.')
    if len(named) > MAX_ITEMS:
        return None, Response(status=400, response=f'At most {MAX_ITEMS} items at a time.')
    rows, errors, seen = [], [], set()
    for item in named:
        kind_name = item.get('type') if isinstance(item, dict) else None
        media_id = item.get('id') if isinstance(item, dict) else None
        if kind_name not in ('video', 'image') or not isinstance(media_id, str):
            return None, Response(status=400, response='Each item needs a type and an id.')
        if (kind_name, media_id) in seen:
            continue
        seen.add((kind_name, media_id))
        row = find(kind_name, media_id)
        if row is None or not may(row):
            errors.append({'type': kind_name, 'id': media_id, 'error': missing})
        else:
            rows.append((kind_name, media_id, row))
    return rows, errors


def _games(kind_name, ids):
    """{media id: game name} for trashed items."""
    link = VideoGameLink if kind_name == 'video' else ImageGameLink
    column = link.video_id if kind_name == 'video' else link.image_id
    names = {}
    for chunk in _id_chunks(ids):
        for media_id, name in (db.session.query(column, GameMetadata.name)
                               .join(GameMetadata, GameMetadata.id == link.game_id)
                               .filter(column.in_(chunk)).order_by(link.id)):
            names.setdefault(media_id, name)
    return names


@api.route('/api/trash')
@login_required
def get_trash():
    """What is in the trash, newest first. ?scope=mine narrows an administrator's list to
    what they deleted themselves."""
    owner = _scope(request.args.get('scope'))
    found = []
    for kind_name, views_of in (('video', video_view_counts), ('image', image_view_counts)):
        rows = trash.items(kind_name, deleted_by=owner)
        ids = [getattr(row, f'{kind_name}_id') for row in rows]
        users = {u.id: u for chunk in _id_chunks([r.deleted_by for r in rows])
                 for u in User.query.filter(User.id.in_(chunk))}
        with trash.included():
            views, games = views_of(ids), _games(kind_name, ids)
        for row, media_id in zip(rows, ids):
            found.append((row.deleted_at, {**trash.trash_json(row, users), 'view_count': views.get(media_id, 0),
                                           'game': games.get(media_id)}))
    found.sort(key=lambda pair: pair[0], reverse=True)
    listed = [item for _, item in found]
    return jsonify({
        'items': listed,
        'used_bytes': sum(item['size'] for item in listed),
        'retention_days': trash.retention_days(),
    })


@api.route('/api/trash/summary')
@admin_required
def get_trash_summary():
    """How much is in the trash, for the setting: items, people and bytes, and with
    ?days= how many of them a shorter setting would delete."""
    rows = trash.items('video') + trash.items('image')
    days = request.args.get('days', type=int)
    result = {
        'items': len(rows),
        'people': len({row.deleted_by for row in rows if row.deleted_by is not None}),
        'bytes': sum(trash.size_of(row) for row in rows),
    }
    if days is not None and days >= 0:
        result['due'] = trash.count_due(rows, days)
    return jsonify(result)


@api.route('/api/trash/<any(video, image):kind_name>/<media_id>/poster')
@login_required
def get_trash_poster(kind_name, media_id):
    """An item's thumbnail. Its own address stopped working when it was deleted."""
    row = trash.find(kind_name, media_id)
    if row is None or not trash.may_see(row, current_user):
        return Response(status=404)
    folder = trash.derived_of(row)
    names = (('custom_poster.webp', 'image/webp'), ('poster.jpg', 'image/jpeg')) if kind_name == 'video' \
        else (('thumbnail.webp', 'image/webp'), ('image.webp', 'image/webp'))
    for name, mimetype in names:
        if (folder / name).is_file():
            response = send_file(folder / name, mimetype=mimetype)
            response.headers['Cache-Control'] = 'private, no-cache'
            return response
    return Response(status=404)


@api.route('/api/media/delete', methods=['POST'])
@login_required
@demo_restrict
@json_body
def delete_media():
    """Delete videos and images: {items: [{type, id}], for_good: bool}: what the account
    may delete, and clips of its own streams. They go to the trash. When there is none (retention 0) they are only deleted if for_good says so, so
    a page that was open while the setting changed can't delete for good unasked."""
    def may(row):
        return current_user.can_modify(row, 'delete') or (
            isinstance(row, Video) and live_clips.is_streamer_of(current_user, row))

    if trash.retention_days() == 0 and request.json_body.get('for_good') is not True:
        return jsonify({'error': 'trash_off', 'message': "This server doesn't keep deleted media."}), 409

    def find(kind_name, media_id):
        k = trash.kind(kind_name)
        return k.model.query.filter(getattr(k.model, k.id_name) == media_id).first()

    rows, errors = _named_items(find, may,
                                "It is gone, or it isn't yours to delete.")
    if rows is None:
        return errors
    deleted = []
    for kind_name, media_id, row in rows:
        try:
            trash.delete(row, by=current_user)
            deleted.append({'type': kind_name, 'id': media_id})
        except trash.TrashError as e:
            errors.append({'type': kind_name, 'id': media_id, 'error': str(e)})
    return jsonify({'deleted': deleted, 'errors': errors, 'trashed': trash.retention_days() > 0})


@api.route('/api/trash/restore', methods=['POST'])
@login_required
@demo_restrict
@json_body
def restore_from_trash():
    """Put items back in the library. Body: {items: [{type, id}]}."""
    rows, errors = _named_items()
    if rows is None:
        return errors
    restored = []
    for kind_name, media_id, row in rows:
        try:
            trash.restore(row)
            restored.append({'type': kind_name, 'id': media_id})
        except trash.TrashError as e:
            errors.append({'type': kind_name, 'id': media_id, 'error': str(e)})
    return jsonify({'restored': restored, 'errors': errors})


def _purge(rows, errors):
    deleted, freed = [], 0
    for kind_name, media_id, row in rows:
        size = trash.size_of(row)
        try:
            if trash.purge(row):
                deleted.append({'type': kind_name, 'id': media_id})
                freed += size
        except Exception:
            db.session.rollback()
            logger.exception(f"Could not delete {kind_name} {media_id} for good")
            errors.append({'type': kind_name, 'id': media_id, 'error': "It couldn't be deleted."})
    return jsonify({'deleted': deleted, 'errors': errors, 'freed_bytes': freed})


@api.route('/api/trash/delete', methods=['POST'])
@login_required
@demo_restrict
@json_body
def delete_from_trash():
    """Delete items for good. Body: {items: [{type, id}]}."""
    rows, errors = _named_items()
    if rows is None:
        return errors
    return _purge(rows, errors)


@api.route('/api/trash/empty', methods=['POST'])
@login_required
@demo_restrict
@json_body
def empty_trash():
    """Delete everything in the trash for good, as the page lists it: an administrator's
    {scope: 'mine'} leaves what others deleted."""
    owner = _scope(request.json_body.get('scope'))
    rows = [(kind_name, getattr(row, f'{kind_name}_id'), row)
            for kind_name in ('video', 'image') for row in trash.items(kind_name, deleted_by=owner)]
    return _purge(rows, [])
