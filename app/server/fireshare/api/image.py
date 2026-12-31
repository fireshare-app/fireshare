import logging
import os
import re
from datetime import datetime
from pathlib import Path
from subprocess import Popen

from flask import current_app, g, jsonify, request, Response, send_file, render_template, redirect
from flask_login import login_required, current_user
from sqlalchemy.exc import IntegrityError
from sqlalchemy.sql import text

from .. import db, logger, remote_storage, storage_usage, trash, upload_body, upload_claims, upload_limits, user_storage, util, website
from ..ip_whitelist import get_viewer_ip
from ..models import Image, ImageInfo, ImageView, ImageGameLink, ImageTagLink, GameMetadata, MediaFolder
from .. import permissions as P
from . import api
from .helpers import (
    MoveRefused,
    delete_response,
    public_base_url,
    ensure_media_folder,
    home_feed_own_uploads_only,
    image_games,
    image_tags,
    image_view_counts,
    in_library,
    load_config,
    media_folder_names,
    move_image_file,
    unique_media_path,
    parse_client_mtime,
    put_in_library,
    requested_upload_folder,
    resolve_media_subfolder,
    resolve_upload_directory,
    secure_filename,
    viewer_sees_private,
    wants_chat_only,
    wants_private,
    with_default_folder,
)
from .decorators import require_perm, browse_login_required
from .upload import may_see_existing


# Without the dot, as a filename's extension is compared below.
SUPPORTED_IMAGE_TYPES = {ext.lstrip('.') for ext in util.SUPPORTED_IMAGE_EXTENSIONS}


def _launch_scan_image(save_path, config, game_id=None, tag_ids=None, title=None, uploaded_by=None,
                       client_mtime=None, source_kind=None, credited_to=None, chat_only=False, private=None):
    """Launch scan-image in the background after an image upload. client_mtime is
    the uploader's original modified time (see helpers.parse_client_mtime). source_kind
    and credited_to are for one that was imported (library_image.py). chat_only keeps it
    out of the website's lists (ImageInfo.chat_only). private is whether it starts private
    (None: as the server's default says)."""
    image_directory = current_app.config.get('IMAGE_DIRECTORY')
    if not image_directory:
        return None
    rel_path = os.path.relpath(save_path, image_directory)
    cmd = ["fireshare", "scan-image", f"--path={rel_path}"]
    if game_id:
        cmd.append(f"--game-id={game_id}")
    if tag_ids:
        cmd.append(f"--tag-ids={','.join(str(t) for t in tag_ids)}")
    if title:
        cmd.append(f"--title={title}")
    if uploaded_by is not None:
        cmd.append(f"--uploaded-by={int(uploaded_by)}")
    if client_mtime is not None:
        cmd.append(f"--client-mtime={float(client_mtime)}")
    if source_kind:
        cmd.append(f"--source-kind={source_kind}")
    if credited_to:
        cmd.append(f"--credited-to={credited_to}")
    if chat_only:
        cmd.append("--chat-only")
    if private is not None:
        cmd.append("--private" if private else "--public")
    proc = Popen(cmd, shell=False, start_new_session=True)
    # Counted against the uploader's limit as a file from here, until its row is made.
    user_storage.settle(uploaded_by, 'image', save_path)
    # scan-image puts the new image on the list for the S3 bucket.
    remote_storage.wake_after(proc)
    return proc


def _client_mtimes(files):
    """The uploader's original modified time for each uploaded file, in order, from
    the lastModified values sent with them. When the counts do not line up the
    values cannot be matched to files, so none are used."""
    values = request.form.getlist('lastModified')
    if len(values) != len(files):
        return [None] * len(files)
    return [parse_client_mtime(v) for v in values]


# ---------------------------------------------------------------------------
# Upload endpoints
# ---------------------------------------------------------------------------

def known_image(image_hash):
    """The image in the library with this hash, whose file is there. An original moved to the
    S3 bucket is still in the library."""
    image = Image.query.filter_by(image_id=image_hash).first()
    root = current_app.config.get('IMAGE_DIRECTORY')
    if image is None or not root or not ((Path(root) / image.path).is_file() or remote_storage.has_original('image', image_hash)):
        return None
    return image


def _duplicate_of(save_path, image_directory):
    """The image already in the library with the same content as the upload just
    saved at save_path, or None. As for videos (upload._reject_duplicate), a row
    whose file is gone doesn't count: the upload restores it. Nor does the row whose
    path is save_path itself."""
    try:
        iid = util.image_id(Path(save_path))
    except OSError as e:
        logger.warning(f"Could not hash upload {save_path} for duplicate check: {e}")
        return None
    existing = Image.query.filter_by(image_id=iid).first()
    if not existing:
        return None
    existing_file = Path(image_directory) / existing.path
    if existing_file.resolve() == Path(save_path).resolve():
        return None
    # An original moved to the S3 bucket is still in the library.
    if not existing_file.is_file() and not remote_storage.has_original('image', iid):
        return None
    return existing


def _trashed_twin(save_path):
    """The image in the trash with the same content as the upload just saved, or None."""
    try:
        return trash.find('image', util.image_id(Path(save_path)))
    except OSError as e:
        logger.warning(f"Could not hash upload {save_path} to look for it in the trash: {e}")
        return None


def reject_trashed_image(save_path, user):
    """A 409 when the image just saved at save_path is in the trash, with the upload
    removed, else None. As for videos (upload._in_trash_response)."""
    twin = _trashed_twin(save_path)
    if twin is None:
        return None
    _discard(save_path)
    storage_usage.invalidate()
    resp = jsonify(trash.in_trash_json([twin], user))
    resp.status_code = 409
    return resp


def _discard(save_path):
    try:
        os.remove(save_path)
    except OSError as e:
        logger.warning(f"Could not remove duplicate upload {save_path}: {e}")


def _file_size(file):
    """Bytes in an uploaded file, which is left at its start."""
    file.stream.seek(0, os.SEEK_END)
    size = file.stream.tell()
    file.stream.seek(0)
    return size


def _receive_images(config, image_directory, upload_folder, title=None):
    """Save the images sent in the `file` fields into upload_folder and start their
    scans. title is given to an image only when it is the only one sent. Files
    without a usable name or of a type that isn't supported are skipped. Returns the
    response for the request."""
    if 'file' not in request.files:
        return Response(status=400)
    files = request.files.getlist('file')
    if not files:
        return Response(status=400)
    for file in files:
        size_err = upload_limits.check_size(_file_size(file), file.filename)
        if size_err:
            return size_err
        if file.filename and file.filename.rsplit('.', 1)[-1].lower() in SUPPORTED_IMAGE_TYPES:
            picture_err = upload_limits.check_image(file.stream, file.filename)
            if picture_err:
                return picture_err
    room_err = (upload_limits.check_disk(request.content_length or 0, image_directory)
                or user_storage.reserve(request.content_length or 0)
                or storage_usage.reserve(request.content_length or 0))
    if room_err:
        return room_err

    tag_ids_raw = request.form.get('tag_ids', '')
    tag_ids = [int(t) for t in tag_ids_raw.split(',') if t.strip().isdigit()] or None
    game_id_raw = request.form.get('game_id', '')
    game_id = int(game_id_raw) if game_id_raw.strip().isdigit() else None
    chat_only = wants_chat_only()
    private = wants_private()

    upload_dir = resolve_upload_directory(image_directory, upload_folder)
    if upload_dir is None:
        return Response(status=400, response='That upload folder is not inside the image directory.')
    upload_dir.mkdir(parents=True, exist_ok=True)

    saved = 0
    duplicates = 0
    in_trash = []
    for file, last_modified in zip(files, _client_mtimes(files)):
        if not file.filename:
            continue
        filename = secure_filename(file.filename)
        if not filename:
            continue
        filetype = filename.rsplit('.', 1)[-1].lower()
        if filetype not in SUPPORTED_IMAGE_TYPES:
            continue
        save_path = unique_media_path('image', image_directory, upload_dir, filename)
        # Claimed while it is compared with the trash: a scan that found it now would
        # take it for the trashed image put back.
        upload_claims.claim(save_path)
        try:
            file.save(save_path)
            twin = _trashed_twin(save_path)
            if twin is not None:
                _discard(save_path)
                in_trash.append(twin)
                continue
        finally:
            upload_claims.release(save_path)
        existing = _duplicate_of(save_path, image_directory)
        if existing:
            _discard(save_path)
            logger.info(f"Rejected duplicate upload {save_path}: identical to image {existing.image_id} at {existing.path}")
            if not chat_only:
                put_in_library(existing, current_user)
            duplicates += 1
            twin_id = existing.image_id if may_see_existing(existing, current_user) else None
            continue
        # Attributed to the caller when signed in; the public form may be used either way.
        _launch_scan_image(save_path, config, game_id=game_id, tag_ids=tag_ids,
                           title=title if len(files) == 1 else None,
                           uploaded_by=current_user.id if current_user.is_authenticated else None,
                           client_mtime=last_modified, chat_only=chat_only, private=private)
        saved += 1

    if duplicates or in_trash:
        # Each was counted against the storage limit as it arrived.
        storage_usage.invalidate()
    if in_trash:
        # With how many of the others were saved, for a form that sent several at once.
        resp = jsonify({**trash.in_trash_json(in_trash, current_user), 'saved': saved, 'duplicates': duplicates})
        resp.status_code = 409 if saved == 0 else 201
        return resp
    if saved == 0 and duplicates == 1 and g.get('app_session'):
        # The app posts the one that is here instead.
        return jsonify({'error': 'duplicate', 'message': 'This image is already in the library.', 'image_id': twin_id}), 409
    if saved == 0 and duplicates:
        return Response(status=409, response='This image is already in the library.' if duplicates == 1
                        else f'These {duplicates} images are already in the library.')
    if saved == 0:
        return Response(status=400, response='No valid image files provided.')
    return Response(status=201)


@api.route('/api/upload/image', methods=['POST'])
@require_perm(P.UPLOAD)
def upload_image():
    image_directory = current_app.config.get('IMAGE_DIRECTORY')
    if not image_directory:
        return Response(status=503, response='IMAGE_DIRECTORY is not configured.')

    try:
        config = load_config()
    except Exception:
        return Response(status=500, response='Invalid config file.')

    upload_body.images(image_directory)
    upload_folder = requested_upload_folder(config['app_config'].get('admin_upload_folder_name', 'uploads'))
    title = request.form.get('title', '').strip() or None
    return _receive_images(config, image_directory, upload_folder, title=title)


@api.route('/api/upload/image/public', methods=['POST'])
def upload_image_public():
    image_directory = current_app.config.get('IMAGE_DIRECTORY')
    if not image_directory:
        return Response(status=503, response='IMAGE_DIRECTORY is not configured.')

    try:
        config = load_config()
    except Exception:
        return Response(status=500, response='Invalid config file.')

    app_config = config['app_config']
    if not app_config.get('allow_public_upload', False) or not website.shows_visitors_library(config):
        return Response(status=401)

    upload_body.images(image_directory)
    upload_folder = requested_upload_folder(app_config.get('public_upload_folder_name', 'public uploads'),
                                            allowed=app_config.get('allow_public_folder_selection', False))
    return _receive_images(config, image_directory, upload_folder)


# ---------------------------------------------------------------------------
# Upload folder listing
# ---------------------------------------------------------------------------

@api.route('/api/upload/image/folders', methods=['GET'])
@login_required
def get_image_upload_folders():
    image_directory = current_app.config.get('IMAGE_DIRECTORY')
    if not image_directory:
        return jsonify({'folders': [], 'default_folder': None})
    default_folder = None
    try:
        default_folder = load_config()['app_config'].get('admin_upload_folder_name', 'uploads')
    except Exception:
        pass
    folders = with_default_folder(media_folder_names('image', image_directory), default_folder)
    return jsonify({'folders': folders, 'default_folder': default_folder})


@api.route('/api/upload/image-folders/public', methods=['GET'])
def get_public_image_upload_folders():
    image_directory = current_app.config.get('IMAGE_DIRECTORY')
    try:
        config = load_config()
    except Exception:
        return jsonify({'folders': [], 'default_folder': None})

    if not config.get('app_config', {}).get('allow_public_folder_selection', False) or not website.shows_visitors_library(config):
        return Response(status=403)

    folders = media_folder_names('image', image_directory) if image_directory else []
    default_folder = config['app_config'].get('public_upload_folder_name', 'public uploads')
    folders = with_default_folder(folders, default_folder)
    return jsonify({'folders': folders, 'default_folder': default_folder})


# ---------------------------------------------------------------------------
# List endpoints
# ---------------------------------------------------------------------------

@api.route('/api/images')
@login_required
def get_images():
    sort = request.args.get('sort', 'updated_at desc')
    allowed_sorts = ['updated_at desc', 'updated_at asc', 'image_info.title desc', 'image_info.title asc']
    if sort not in allowed_sorts:
        return jsonify({"error": "Invalid sort parameter"}), 400

    own_uploads_only = home_feed_own_uploads_only(request.args.get('feed'))
    query = Image.query.join(ImageInfo).filter(Image.available == True, *in_library(ImageInfo))
    if own_uploads_only:
        # Everything left is the requester's own, and you always see your own
        # private uploads (as on your profile), view_private or not.
        query = query.filter(Image.uploaded_by == current_user.id)
    elif not viewer_sees_private():
        query = query.filter(ImageInfo.private == False)
    images = query.order_by(text(sort)).all()
    return jsonify({"images": _image_list_json(images), "own_uploads_only": own_uploads_only})


def _image_list_json(images):
    """Each image's json with its view count, tags and game, fetched for the list at once."""
    ids = [img.image_id for img in images]
    views, tags, games = image_view_counts(ids), image_tags(ids), image_games(ids)
    result = []
    for img in images:
        j = img.json()
        j['view_count'] = views.get(img.image_id, 0)
        j['tags'] = tags.get(img.image_id, [])
        j['game'] = games.get(img.image_id)
        result.append(j)
    return result


@api.route('/api/images/public')
@browse_login_required()
def get_public_images():
    sort = request.args.get('sort', 'updated_at desc')
    allowed_sorts = ['updated_at desc', 'updated_at asc', 'image_info.title desc', 'image_info.title asc']
    if sort not in allowed_sorts:
        return jsonify({"error": "Invalid sort parameter"}), 400

    images = (Image.query.join(ImageInfo)
              .filter(Image.available == True, ImageInfo.private == False, *in_library(ImageInfo))
              .order_by(text(sort)).all())
    return jsonify({"images": _image_list_json(images)})


# ---------------------------------------------------------------------------
# Detail / update / delete
# ---------------------------------------------------------------------------

@api.route('/api/image/details/<image_id>', methods=['GET'])
def get_image_details(image_id):
    img = Image.query.filter_by(image_id=image_id).first()
    if not img:
        return Response(status=404)
    if img.info and img.info.private and not current_user.is_authenticated:
        return Response(status=401)
    j = img.json()
    j['view_count'] = ImageView.count(image_id)
    j['tags'] = [l.tag.json() for l in ImageTagLink.query.filter_by(image_id=image_id).all() if l.tag]
    game_link = ImageGameLink.query.filter_by(image_id=image_id).first()
    j['game'] = game_link.game.json() if game_link and game_link.game else None
    return jsonify(j)


@api.route('/api/image/details/<image_id>', methods=['PUT'])
@require_perm(P.EDIT_OWN, P.EDIT_ANY)
def update_image_details(image_id):
    _img = Image.query.filter_by(image_id=image_id).first()
    if _img and not current_user.can_modify(_img, 'edit'):
        return Response(status=403, response='You can only edit your own uploads.')
    img = Image.query.filter_by(image_id=image_id).first()
    if not img or not img.info:
        return Response(status=404)
    data = request.get_json() or {}
    if 'title' in data:
        img.info.title = data['title']
    if 'description' in data:
        img.info.description = data['description']
    if 'private' in data:
        img.info.private = bool(data['private'])
    if 'chat_only' in data:
        img.info.chat_only = bool(data['chat_only'])
    if 'created_at' in data:
        created_at = data['created_at']
        if not created_at:
            img.created_at = None
        else:
            try:
                # Strip any timezone suffix and store as naive local datetime,
                # matching how video recorded_at is persisted.
                dt = datetime.fromisoformat(created_at.replace('Z', '+00:00'))
                img.created_at = dt.replace(tzinfo=None)
            except (ValueError, AttributeError):
                pass
    db.session.commit()
    return Response(status=200)


@api.route('/api/image/delete/<image_id>', methods=['DELETE'])
@require_perm(P.DELETE_OWN, P.DELETE_ANY)
def delete_image(image_id):
    img = Image.query.filter_by(image_id=image_id).first()
    if not img:
        return Response(status=404)
    if not current_user.can_modify(img, 'delete'):
        return Response(status=403, response='You can only delete your own uploads.')

    return delete_response(img)


@api.route('/api/image/move/<image_id>', methods=['POST'])
@require_perm(P.EDIT_OWN, P.EDIT_ANY)
def move_image(image_id):
    img = Image.query.filter_by(image_id=image_id).first()
    if not img:
        return Response(status=404, response=f"An image with id: {image_id}, does not exist.")
    if not current_user.can_modify(img, 'edit'):
        return Response(status=403, response='You can only move your own uploads.')

    target_folder = ((request.get_json(silent=True) or {}).get('folder') or '').strip()
    if not target_folder:
        return Response(status=400, response='A target folder must be provided.')

    image_directory = current_app.config.get('IMAGE_DIRECTORY')
    if not image_directory:
        return Response(status=503, response='IMAGE_DIRECTORY is not configured.')
    resolved = resolve_media_subfolder(Path(image_directory), target_folder)
    if not resolved:
        return Response(status=400, response=f"Folder '{target_folder}' is not inside the image directory.")
    target_folder_path, target_folder = resolved
    if not ensure_media_folder('image', target_folder_path, target_folder):
        return Response(status=400, response=f"Folder '{target_folder}' does not exist.")

    old_folder_id = img.folder_id
    try:
        move_image_file(img, image_directory, target_folder_path, target_folder, current_app.config['PATHS']['processed'])
        db.session.commit()
    except MoveRefused as e:
        db.session.rollback()
        return Response(status=e.status, response=str(e))
    except Exception as e:
        db.session.rollback()
        logger.error(f"Error moving image {image_id}: {e}")
        return Response(status=500, response=str(e))

    if old_folder_id != img.folder_id:
        MediaFolder.cleanup_if_orphaned(old_folder_id, Image)
    logger.info(f"Moved image {image_id} to '{target_folder}'")
    return jsonify({'path': img.path})


# ---------------------------------------------------------------------------
# Serve image files
# ---------------------------------------------------------------------------

@api.route('/api/image')
def serve_image():
    image_id = request.args.get('id')
    if not image_id:
        return Response(status=400)
    img = Image.query.filter_by(image_id=image_id).first()
    if not img:
        return Response(status=404)
    if img.info and img.info.private and not current_user.is_authenticated:
        return Response(status=401)

    paths = current_app.config['PATHS']
    # Prefer full-quality WebP, fall back to original symlink
    webp_path = paths['processed'] / 'derived' / image_id / 'image.webp'
    if webp_path.exists():
        return send_file(str(webp_path), mimetype='image/webp')
    orig_path = paths['processed'] / 'image_links' / f"{image_id}{img.extension}"
    if orig_path.exists():
        return send_file(str(orig_path))
    return remote_storage.image_original_redirect(img) or Response(status=404)


@api.route('/api/image/original')
def serve_image_original():
    image_id = request.args.get('id')
    if not image_id:
        return Response(status=400)
    img = Image.query.filter_by(image_id=image_id).first()
    if not img:
        return Response(status=404)
    if img.info and img.info.private and not current_user.is_authenticated:
        return Response(status=401)

    paths = current_app.config['PATHS']
    orig_path = paths['processed'] / 'image_links' / f"{image_id}{img.extension}"
    if orig_path.exists():
        # Saved under its title, like a downloaded video, falling back to its id.
        title = secure_filename((img.info.title or '').strip()) if img.info else ''
        filename = f"{title or image_id}{img.extension}"
        return send_file(str(orig_path), as_attachment=True, download_name=filename)
    title = secure_filename((img.info.title or '').strip()) if img.info else ''
    moved = remote_storage.image_original_redirect(img, download_name=f"{title or image_id}{img.extension}")
    return moved or Response(status=404)


@api.route('/api/image/thumbnail')
def serve_image_thumbnail():
    image_id = request.args.get('id')
    if not image_id:
        return Response(status=400)
    img = Image.query.filter_by(image_id=image_id).first()
    if not img:
        return Response(status=404)
    if img.info and img.info.private and not current_user.is_authenticated:
        return Response(status=401)

    paths = current_app.config['PATHS']
    thumb_path = paths['processed'] / 'derived' / image_id / 'thumbnail.webp'
    if thumb_path.exists():
        return send_file(str(thumb_path), mimetype='image/webp')
    webp_path = paths['processed'] / 'derived' / image_id / 'image.webp'
    if webp_path.exists():
        return send_file(str(webp_path), mimetype='image/webp')
    orig_path = paths['processed'] / 'image_links' / f"{image_id}{img.extension}"
    if orig_path.exists():
        return send_file(str(orig_path))
    return remote_storage.image_original_redirect(img) or Response(status=404)


# ---------------------------------------------------------------------------
# View tracking
# ---------------------------------------------------------------------------

@api.route('/api/image/view', methods=['POST'])
def add_image_view():
    data = request.get_json() or {}
    image_id = data.get('image_id')
    if not image_id:
        return Response(status=400)
    img = Image.query.filter_by(image_id=image_id).first()
    if not img:
        return Response(status=404)
    ImageView.add_view(image_id, get_viewer_ip())
    return Response(status=200)


@api.route('/api/image/<image_id>/views')
def get_image_views(image_id):
    return jsonify({"count": ImageView.count(image_id)})


# ---------------------------------------------------------------------------
# Game association
# ---------------------------------------------------------------------------

@api.route('/api/images/<image_id>/game', methods=['POST'])
@require_perm(P.MANAGE_GAMES)
def link_image_game(image_id):
    img = Image.query.filter_by(image_id=image_id).first()
    if not img:
        return Response(status=404)
    data = request.get_json() or {}
    game_id = data.get('game_id')
    if not game_id:
        return Response(status=400)
    game = GameMetadata.query.get(game_id)
    if not game:
        return Response(status=404)
    existing = ImageGameLink.query.filter_by(image_id=image_id).first()
    if existing:
        existing.game_id = game_id
    else:
        db.session.add(ImageGameLink(image_id=image_id, game_id=game_id, created_at=datetime.utcnow()))
    db.session.commit()
    return Response(status=200)


@api.route('/api/images/<image_id>/game', methods=['GET'])
def get_image_game(image_id):
    link = ImageGameLink.query.filter_by(image_id=image_id).first()
    if not link:
        return jsonify(None)
    return jsonify(link.json())


@api.route('/api/images/<image_id>/game', methods=['DELETE'])
@require_perm(P.MANAGE_GAMES)
def unlink_image_game(image_id):
    ImageGameLink.query.filter_by(image_id=image_id).delete()
    db.session.commit()
    return Response(status=200)


# ---------------------------------------------------------------------------
# Tag association
# ---------------------------------------------------------------------------

@api.route('/api/images/<image_id>/tags', methods=['POST'])
@require_perm(P.MANAGE_TAGS)
def add_image_tag(image_id):
    img = Image.query.filter_by(image_id=image_id).first()
    if not img:
        return Response(status=404)
    data = request.get_json() or {}
    tag_id = data.get('tag_id')
    if not tag_id:
        return Response(status=400)
    if not ImageTagLink.query.filter_by(image_id=image_id, tag_id=tag_id).first():
        db.session.add(ImageTagLink(image_id=image_id, tag_id=tag_id, created_at=datetime.utcnow()))
        try:
            db.session.commit()
        except IntegrityError:
            # A request sent at the same time linked it first, so it is linked.
            db.session.rollback()
            if not ImageTagLink.query.filter_by(image_id=image_id, tag_id=tag_id).first():
                raise
    return Response(status=200)


@api.route('/api/images/<image_id>/tags/<int:tag_id>', methods=['DELETE'])
@require_perm(P.MANAGE_TAGS)
def remove_image_tag(image_id, tag_id):
    ImageTagLink.query.filter_by(image_id=image_id, tag_id=tag_id).delete()
    db.session.commit()
    return Response(status=200)


# ---------------------------------------------------------------------------
# OpenGraph share page
# ---------------------------------------------------------------------------

@api.route('/i/<image_id>')
def image_metadata(image_id):
    img = Image.query.filter_by(image_id=image_id).first()
    domain = f"https://{current_app.config['DOMAIN']}" if current_app.config.get('DOMAIN') else ""
    if img:
        game_link = ImageGameLink.query.filter_by(image_id=image_id).first()
        game = game_link.game if game_link else None
        return render_template(
            'image_metadata.html',
            image=img.json(),
            domain=public_base_url(),
            game=game.json() if game else None,
        )
    return redirect(f'{domain}/images/{image_id}', code=302)
