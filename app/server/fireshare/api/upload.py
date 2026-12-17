import json
import os
import re
import threading
from pathlib import Path
from subprocess import Popen

from flask import current_app, jsonify, request, Response
from flask_login import login_required, current_user

from .. import chunked_upload, db, logger, remote_storage, storage_usage, upload_claims, util
from .. import env_settings
from ..constants import SUPPORTED_FILE_TYPES, auto_transcode_default
from ..models import Collection, Video
from .. import permissions as P
from . import api
from .decorators import require_perm
from .helpers import (
    media_folder_names,
    parse_client_mtime,
    resolve_upload_directory,
    sanitize_upload_folder,
    secure_filename,
    unique_media_path,
)
from . import transcoding as _transcoding_mod


def _check_upload_size(file_size_bytes, check_quota=True):
    """A 413 Response if the file exceeds DEMO_UPLOAD_LIMIT_MB, a 507 if it would
    take the library past STORAGE_LIMIT_GB, else None.

    Chunked routes pass check_quota=False and count each chunk with
    _check_chunk_room instead.
    """
    if current_app.config.get('DEMO_MODE'):
        limit_mb = current_app.config.get('DEMO_UPLOAD_LIMIT_MB', 0)
        if limit_mb and limit_mb > 0 and file_size_bytes > limit_mb * 1024 * 1024:
            return Response(
                status=413,
                response=f'File exceeds the {limit_mb} MB upload limit for this demo.',
            )
    if check_quota:
        return storage_usage.reserve(file_size_bytes)
    return None


@api.after_request
def _release_unkept_storage(response):
    """Uploads reserve their room against STORAGE_LIMIT_GB before they are saved
    (storage_usage.reserve). One turned away after that, with a 4xx such as a bad
    folder or a duplicate, hands the room back instead of holding it until the
    next walk of the library."""
    if 400 <= response.status_code < 500:
        storage_usage.release_reserved()
    return response


def _stream_size(stream):
    """Bytes in an uploaded part. Werkzeug has already spooled it to memory or a
    temporary file, so this measures it without reading it."""
    position = stream.tell()
    stream.seek(0, os.SEEK_END)
    size = stream.tell()
    stream.seek(position)
    return size


def _check_chunk_room(blob, file_size, chunk_part, part_path):
    """A Response when one chunk of a chunked upload can't be taken, else None.

    Every chunk counts against STORAGE_LIMIT_GB for the bytes it adds, as it
    arrives. Counting only the declared fileSize, once, on part 1 let a client
    skip part 1, or declare a small file and send large parts, and write past the
    limit; parts of an upload that never completes stay on disk until the sweep.
    Part 1 still checks the whole declared size as well, so an upload that cannot
    fit is turned away before the rest of it is sent.

    part_path is where this part is stored. A part sent again (a retry after a
    dropped connection) replaces the copy already there, so only what it adds
    beyond that copy is counted.
    """
    part_bytes = _stream_size(blob.stream)
    if part_bytes > file_size:
        return Response(status=400, response='A chunk cannot be larger than the whole file.')
    if chunk_part == 1:
        quota_err = storage_usage.check_room(file_size)
        if quota_err:
            return quota_err
    try:
        already_here = os.path.getsize(part_path)
    except OSError:
        already_here = 0
    return storage_usage.reserve(max(0, part_bytes - already_here))


# A cap on totalChunks. Every chunk is one request and one file on disk, and the
# completeness check stats every part up to totalChunks, so an unbounded value
# lets a single request hold a worker thread for hours. 20000 chunks is still
# 1.8 TB at the browser's 90 MB chunk size.
MAX_CHUNKS = 20000


def _positive_int(value, maximum=None):
    """A positive int from form input, or None when it is missing, malformed, or out of range."""
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return None
    if parsed < 1 or (maximum is not None and parsed > maximum):
        return None
    return parsed


def _parse_chunk_numbers():
    """(chunkPart, totalChunks, None) from the request form, or (None, None, a 400 Response).

    Every chunked upload route goes through this, so none of them loops over a
    client's totalChunks without the cap.
    """
    total_chunks = _positive_int(request.form.get('totalChunks'), MAX_CHUNKS)
    if not total_chunks:
        return None, None, Response(status=400, response=f'totalChunks must be between 1 and {MAX_CHUNKS}.')
    chunk_part = _positive_int(request.form.get('chunkPart'), total_chunks)
    if not chunk_part:
        return None, None, Response(status=400, response='chunkPart must be between 1 and totalChunks.')
    return chunk_part, total_chunks, None


def _new_video_path(paths, upload_directory, filename):
    """The path an uploaded video is saved at, claimed for the scan-video run the
    upload launches (see upload_claims) before anything is written there."""
    save_path = unique_media_path('video', paths['video'], upload_directory, filename)
    upload_claims.claim(save_path)
    return save_path


def _store_chunk(paths, upload_directory, check_sum, chunk_part, total_chunks, blob, file_size, filename):
    """Store one part of a browser chunked upload, and join the file once every part is in.

    Parts may arrive in any order: the browser sends the first alone, then
    several at once (see chunked_upload). Returns (save_path, None) to the one
    request that joined the file, and (None, a Response) to every other: 202
    while parts are missing or another request is joining them, 400 or 500.
    """
    part = chunked_upload.part_path(upload_directory, check_sum, chunk_part)
    # Guard against path traversal: ensure the resolved path stays within upload_directory
    if not os.path.realpath(part).startswith(os.path.realpath(upload_directory) + os.sep):
        return None, Response(status=400)

    chunked_upload.write_part(upload_directory, check_sum, chunk_part, blob.stream)
    if chunked_upload.complete_part_set(upload_directory, check_sum, total_chunks) is None:
        return None, Response(status=202)

    try:
        staging = chunked_upload.assemble(upload_directory, check_sum, total_chunks)
    except PermissionError:
        raise  # the API's PermissionError handler logs it and explains the cause
    except Exception as e:
        logger.exception(f"Could not reassemble upload {check_sum} in {upload_directory}: {e}")
        return None, Response(status=500, response="Error reassembling file")
    if staging is None:
        return None, Response(status=202)  # another request is joining these parts

    if os.path.getsize(staging) != file_size:
        os.remove(staging)
        # Its parts were counted as they arrived, over many requests.
        storage_usage.invalidate()
        return None, Response(status=500, response="File size mismatch after reassembly")
    # The media name is taken only now, so the window in which another upload
    # could take the same name is as short as it can be.
    save_path = _new_video_path(paths, upload_directory, filename)
    os.rename(staging, save_path)
    return save_path, None


def _parse_upload_metadata():
    """Return (tag_ids, game_id, title) parsed from current request form data."""
    tag_ids_raw = request.form.get('tag_ids', '')
    tag_ids = [int(t) for t in tag_ids_raw.split(',') if t.strip().isdigit()] or None
    game_id_raw = request.form.get('game_id', '')
    game_id = int(game_id_raw) if game_id_raw.strip().isdigit() else None
    title = request.form.get('title', '').strip() or None
    return tag_ids, game_id, title


def _requested_collection():
    """(collection id, None) for the collection an upload is to join, (None, None)
    when it names none, or (None, an error Response).

    Checked before any of the file is written, so a large upload isn't sent only
    to be refused. Putting a video in a collection is managing the collection, so
    it takes manage_collections on top of upload.
    """
    uuid = (request.form.get('collection') or '').strip()
    if not uuid:
        return None, None
    if not current_user.can(P.MANAGE_COLLECTIONS):
        return None, Response(status=403, response='You do not have permission to add videos to collections.')
    collection = Collection.query.filter_by(uuid=uuid).first()
    if not collection:
        return None, Response(status=404, response='That collection no longer exists.')
    return collection.id, None


def _current_uploader_id():
    """The id to attribute an upload to, or None for an anonymous public upload."""
    return current_user.id if current_user.is_authenticated else None


def _reject_duplicate(save_path, collection_id=None, uploader=None):
    """
    If the file just written to save_path has the same content hash as a video
    already in the library, delete it and return a 409 response pointing at the
    existing video. Returns None when the upload is genuinely new.

    An upload meant for a collection still gets there: the video already in the
    library is added to it instead, when the uploader may add that video. The
    uploader is the signed-in user unless `uploader` names the account the upload
    is made as (an upload token's owner).

    A row whose own file is missing from disk does not count: that upload is a
    restore, and scan-video flips the row back to available. Nor does the row
    whose path *is* save_path, which is the same restore landing exactly where
    the missing original used to live.
    """
    paths = current_app.config['PATHS']
    try:
        video_id = util.video_id(Path(save_path))
    except OSError as e:
        logger.warning(f"Could not hash upload {save_path} for duplicate check: {e}")
        return None
    existing = Video.query.filter_by(video_id=video_id).first()
    if not existing:
        return None
    existing_file = paths['video'] / existing.path
    if existing_file.resolve() == Path(save_path).resolve():
        return None
    # An original moved to the S3 bucket is still in the library.
    if not existing_file.is_file() and not remote_storage.has_original('video', video_id):
        return None
    try:
        os.remove(save_path)
    except OSError as e:
        logger.warning(f"Could not remove duplicate upload {save_path}: {e}")
    upload_claims.release(save_path)
    # It was counted against the storage limit as it arrived, perhaps in parts
    # over many requests; measure again rather than keep counting it.
    storage_usage.invalidate()
    logger.info(f"Rejected duplicate upload {save_path}: identical to video {video_id} at {existing.path}")
    user = uploader if uploader is not None else current_user
    added_to_collection = False
    if collection_id is not None:
        from .collection import add_video_to_collection, may_link_video
        collection = db.session.get(Collection, collection_id)
        if collection and user.is_authenticated and may_link_video(existing, user):
            add_video_to_collection(collection, video_id, added_by=user.id)
            db.session.commit()
            added_to_collection = True
    body = {
        'error': 'duplicate',
        'message': ('This video is already in the library, so that one was added to the collection.'
                    if added_to_collection else 'This video is already in the library.'),
        'added_to_collection': added_to_collection,
    }
    if _may_see_existing(existing, user):
        body.update(
            video_id=video_id,
            title=existing.info.title if existing.info and existing.info.title else Path(existing.path).stem,
            url=f'/w/{video_id}',
        )
    resp = jsonify(body)
    resp.status_code = 409
    return resp


def _may_see_existing(video, user):
    """Whether a duplicate upload's answer may say which video it duplicates.

    A private video is link-only and its id is its link, so naming it to anyone
    who uploads the same file (an anonymous visitor, on a public upload) would
    hand them the video's link and title. It is named only when it is public, or
    to someone who could find it anyway: its editors and accounts that see
    private videos.
    """
    if video.info is not None and not video.info.private:
        return True
    return user.is_authenticated and (user.can(P.VIEW_PRIVATE) or user.can_modify(video, 'edit'))


def _launch_scan_video(save_path, config, tag_ids=None, game_id=None, title=None, uploaded_by=None,
                       client_mtime=None, collection_id=None):
    """
    Launch scan-video and publish an initial transcoding-running status when
    auto-transcode is enabled so SSE subscribers can reflect upload-triggered work.
    Optionally apply tag_ids and game_id to the video after the scan completes,
    and add it to the collection with collection_id.
    client_mtime is the uploader's original modified time (see
    helpers.parse_client_mtime), the recorded date when the file has none.
    """
    paths = current_app.config['PATHS']
    data_path = paths['data']
    videos_path = paths['video']
    app = current_app._get_current_object()
    cmd = ["fireshare", "scan-video", f"--path={save_path}"]
    if tag_ids:
        cmd.append(f"--tag-ids={','.join(str(t) for t in tag_ids)}")
    if game_id:
        cmd.append(f"--game-id={game_id}")
    if title:
        cmd.append(f"--title={title}")
    if uploaded_by is not None:
        cmd.append(f"--uploaded-by={int(uploaded_by)}")
    if client_mtime is not None:
        cmd.append(f"--client-mtime={float(client_mtime)}")
    if collection_id is not None:
        cmd.append(f"--collection-id={int(collection_id)}")
    scan_proc = Popen(cmd, shell=False, start_new_session=True)

    def reap_and_cleanup():
        try:
            scan_proc.wait()
            status = util.read_transcoding_status(data_path)
            if status.get('pid') == scan_proc.pid:
                util.clear_transcoding_status(data_path)
        except Exception as e:
            logger.debug(f"Scan process cleanup skipped: {e}")
        # scan-video put the new video on the list for the S3 bucket.
        remote_storage.wake(app)

    threading.Thread(target=reap_and_cleanup, daemon=True).start()

    transcoding_enabled = current_app.config.get('ENABLE_TRANSCODING', False)
    auto_transcode = config.get('transcoding', {}).get('auto_transcode', auto_transcode_default())
    transcode_already_running = _transcoding_mod._transcoding_process is not None and _transcoding_mod._transcoding_process.poll() is None
    if transcoding_enabled and auto_transcode and not transcode_already_running:
        try:
            util.write_transcoding_status(data_path, 0, 0, None, scan_proc.pid)
        except Exception as e:
            logger.warning(f"Failed to write initial upload transcoding status: {e}")

    return scan_proc


@api.route('/api/upload/public', methods=['POST'])
def public_upload_video():
    paths = current_app.config['PATHS']
    with open(paths['data'] / 'config.json', 'r') as configfile:
        try:
            config = env_settings.apply(json.load(configfile))
        except:
            logger.error("Invalid or corrupt config file")
            return Response(status=400)
        configfile.close()

    if not config['app_config']['allow_public_upload']:
        logger.warning("A public upload attempt was made but public uploading is disabled")
        return Response(status=401)

    upload_folder = config['app_config']['public_upload_folder_name']
    if config['app_config'].get('allow_public_folder_selection', False):
        requested_folder = sanitize_upload_folder(request.form.get('folder'))
        if requested_folder:
            upload_folder = requested_folder

    if 'file' not in request.files:
        return Response(status=400)
    file = request.files['file']
    if file.filename == '':
        return Response(status=400)
    filename = secure_filename(file.filename)
    if not filename:
        return Response(status=400)
    filetype = filename.split('.')[-1]
    if filetype.lower() not in SUPPORTED_FILE_TYPES:
        return Response(status=400)
    file.seek(0, 2)
    size_err = _check_upload_size(file.tell())
    file.seek(0)
    if size_err:
        return size_err
    upload_directory = resolve_upload_directory(paths['video'], upload_folder)
    if upload_directory is None:
        return Response(status=400, response='That upload folder is not inside the video directory.')
    os.makedirs(upload_directory, exist_ok=True)
    save_path = _new_video_path(paths, upload_directory, filename)
    file.save(save_path)
    duplicate = _reject_duplicate(save_path)
    if duplicate:
        return duplicate
    _launch_scan_video(save_path, config, *_parse_upload_metadata(),
                       uploaded_by=_current_uploader_id(),
                       client_mtime=parse_client_mtime(request.form.get('lastModified')))
    return Response(status=201)


@api.route('/api/uploadChunked/public', methods=['POST'])
def public_upload_videoChunked():
    paths = current_app.config['PATHS']
    with open(paths['data'] / 'config.json', 'r') as configfile:
        try:
            config = env_settings.apply(json.load(configfile))
        except:
            logger.error("Invalid or corrupt config file")
            return Response(status=400)
        configfile.close()

    if not config['app_config']['allow_public_upload']:
        logger.warning("A public upload attempt was made but public uploading is disabled")
        return Response(status=401)

    upload_folder = config['app_config']['public_upload_folder_name']

    required_files = ['blob']
    required_form_fields = ['chunkPart', 'totalChunks', 'checkSum', 'fileSize']
    if not all(key in request.files for key in required_files) or not all(key in request.form for key in required_form_fields):
        return Response(status=400)
    blob = request.files.get('blob')
    chunkPart, totalChunks, chunk_error = _parse_chunk_numbers()
    if chunk_error:
        return chunk_error
    checkSum = re.sub(r'[^a-zA-Z0-9_-]', '', request.form.get('checkSum'))
    fileSize = _positive_int(request.form.get('fileSize'))
    if fileSize is None:
        return Response(status=400, response='fileSize must be a positive integer.')
    if not checkSum:
        return Response(status=400)
    if not blob.filename or blob.filename.strip() == '' or blob.filename == 'blob':
        return Response(status=400)
    filename = secure_filename(blob.filename)
    if not filename:
        return Response(status=400)
    filetype = filename.split('.')[-1]  # TODO, probe filetype with fmpeg instead and remux to supporrted
    if filetype.lower() not in SUPPORTED_FILE_TYPES:
        return Response(status=400)
    size_err = _check_upload_size(fileSize, check_quota=False)
    if size_err:
        return size_err

    if config['app_config'].get('allow_public_folder_selection', False):
        requested_folder = sanitize_upload_folder(request.form.get('folder'))
        if requested_folder:
            upload_folder = requested_folder

    upload_directory = resolve_upload_directory(paths['video'], upload_folder)
    if upload_directory is None:
        return Response(status=400, response='That upload folder is not inside the video directory.')
    room_err = _check_chunk_room(blob, fileSize, chunkPart,
                                 chunked_upload.part_path(upload_directory, checkSum, chunkPart))
    if room_err:
        return room_err
    os.makedirs(upload_directory, exist_ok=True)

    save_path, response = _store_chunk(paths, upload_directory, checkSum, chunkPart, totalChunks,
                                       blob, fileSize, filename)
    if response is not None:
        return response

    duplicate = _reject_duplicate(save_path)
    if duplicate:
        return duplicate
    _launch_scan_video(save_path, config, *_parse_upload_metadata(),
                       uploaded_by=_current_uploader_id(),
                       client_mtime=parse_client_mtime(request.form.get('lastModified')))
    return Response(status=201)


@api.route('/api/upload-folders', methods=['GET'])
@login_required
def get_upload_folders():
    paths = current_app.config['PATHS']
    folders = media_folder_names('video', paths['video'])
    default_folder = None
    try:
        with open(paths['data'] / 'config.json', 'r') as configfile:
            config = env_settings.apply(json.load(configfile))
        default_folder = config['app_config']['admin_upload_folder_name']
    except Exception:
        pass
    if default_folder and default_folder not in folders:
        folders.append(default_folder)
        folders.sort()
    return jsonify({'folders': folders, 'default_folder': default_folder})


@api.route('/api/upload-folders/public', methods=['GET'])
def get_public_upload_folders():
    paths = current_app.config['PATHS']
    try:
        with open(paths['data'] / 'config.json', 'r') as configfile:
            config = env_settings.apply(json.load(configfile))
    except Exception:
        return jsonify({'folders': [], 'default_folder': None})

    if not config.get('app_config', {}).get('allow_public_folder_selection', False):
        return Response(status=403)

    folders = media_folder_names('video', paths['video'])

    default_folder = config['app_config'].get('public_upload_folder_name')
    if default_folder and default_folder not in folders:
        folders.append(default_folder)
        folders.sort()
    return jsonify({'folders': folders, 'default_folder': default_folder})


@api.route('/api/upload', methods=['POST'])
@require_perm(P.UPLOAD)
def upload_video():
    paths = current_app.config['PATHS']
    with open(paths['data'] / 'config.json', 'r') as configfile:
        try:
            config = env_settings.apply(json.load(configfile))
        except:
            return Response(status=500, response="Invalid or corrupt config file")
        configfile.close()

    collection_id, collection_error = _requested_collection()
    if collection_error:
        return collection_error

    upload_folder = config['app_config']['admin_upload_folder_name']
    requested_folder = sanitize_upload_folder(request.form.get('folder'))
    if requested_folder:
        upload_folder = requested_folder

    if 'file' not in request.files:
        return Response(status=400)
    file = request.files['file']
    if file.filename == '':
        return Response(status=400)
    filename = secure_filename(file.filename)
    if not filename:
        return Response(status=400)
    filetype = filename.split('.')[-1]
    if filetype.lower() not in SUPPORTED_FILE_TYPES:
        return Response(status=400)
    file.seek(0, 2)
    size_err = _check_upload_size(file.tell())
    file.seek(0)
    if size_err:
        return size_err
    upload_directory = resolve_upload_directory(paths['video'], upload_folder)
    if upload_directory is None:
        return Response(status=400, response='That upload folder is not inside the video directory.')
    os.makedirs(upload_directory, exist_ok=True)
    save_path = _new_video_path(paths, upload_directory, filename)
    file.save(save_path)
    duplicate = _reject_duplicate(save_path, collection_id)
    if duplicate:
        return duplicate
    _launch_scan_video(save_path, config, *_parse_upload_metadata(),
                       uploaded_by=_current_uploader_id(),
                       client_mtime=parse_client_mtime(request.form.get('lastModified')),
                       collection_id=collection_id)
    return Response(status=201)


@api.route('/api/uploadChunked', methods=['POST'])
@require_perm(P.UPLOAD)
def upload_videoChunked():
    paths = current_app.config['PATHS']
    with open(paths['data'] / 'config.json', 'r') as configfile:
        try:
            config = env_settings.apply(json.load(configfile))
        except:
            return Response(status=500, response="Invalid or corrupt config file")
        configfile.close()

    collection_id, collection_error = _requested_collection()
    if collection_error:
        return collection_error

    upload_folder = config['app_config']['admin_upload_folder_name']
    requested_folder = sanitize_upload_folder(request.form.get('folder'))
    if requested_folder:
        upload_folder = requested_folder

    required_files = ['blob']
    required_form_fields = ['chunkPart', 'totalChunks', 'checkSum', 'fileName', 'fileSize']

    if not all(key in request.files for key in required_files) or not all(key in request.form for key in required_form_fields):
        return Response(status=400)

    blob = request.files.get('blob')
    chunkPart, totalChunks, chunk_error = _parse_chunk_numbers()
    if chunk_error:
        return chunk_error
    checkSum = re.sub(r'[^a-zA-Z0-9_-]', '', request.form.get('checkSum'))
    fileName = secure_filename(request.form.get('fileName'))
    fileSize = _positive_int(request.form.get('fileSize'))
    if fileSize is None:
        return Response(status=400, response='fileSize must be a positive integer.')

    if not checkSum:
        return Response(status=400)

    if not fileName:
        return Response(status=400)

    filetype = fileName.split('.')[-1]
    if filetype.lower() not in SUPPORTED_FILE_TYPES:
        return Response(status=400)

    size_err = _check_upload_size(fileSize, check_quota=False)
    if size_err:
        return size_err

    upload_directory = resolve_upload_directory(paths['video'], upload_folder)
    if upload_directory is None:
        return Response(status=400, response='That upload folder is not inside the video directory.')
    room_err = _check_chunk_room(blob, fileSize, chunkPart,
                                 chunked_upload.part_path(upload_directory, checkSum, chunkPart))
    if room_err:
        return room_err
    os.makedirs(upload_directory, exist_ok=True)

    save_path, response = _store_chunk(paths, upload_directory, checkSum, chunkPart, totalChunks,
                                       blob, fileSize, fileName)
    if response is not None:
        return response

    duplicate = _reject_duplicate(save_path, collection_id)
    if duplicate:
        return duplicate
    _launch_scan_video(save_path, config, *_parse_upload_metadata(),
                       uploaded_by=_current_uploader_id(),
                       client_mtime=parse_client_mtime(request.form.get('lastModified')),
                       collection_id=collection_id)
    return Response(status=201)
