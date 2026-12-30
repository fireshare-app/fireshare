import os
import re
import threading
from pathlib import Path
from subprocess import Popen

from flask import current_app, jsonify, request, Response
from flask_login import login_required, current_user

from .. import (chunked_upload, db, logger, quick_share, remote_storage, storage_usage, trash, upload_body, upload_claims,
                upload_limits, user_storage, util)
from ..constants import SUPPORTED_FILE_TYPES, auto_transcode_default
from ..models import Collection, Video
from .. import video_hashes
from .. import permissions as P
from . import api
from .decorators import require_perm
from .helpers import (
    load_config,
    media_folder_names,
    parse_client_mtime,
    put_in_library,
    requested_upload_folder,
    resolve_upload_directory,
    secure_filename,
    unique_media_path,
    wants_chat_only,
    with_default_folder,
)
from . import transcoding as _transcoding_mod


def _check_upload_size(file_size_bytes, check_quota=True):
    """A 413 Response if the file is larger than uploads may be (upload_limits), or a
    507 if it would take the uploader past their own storage limit (user_storage) or
    the library past STORAGE_LIMIT_GB, else None.

    Chunked routes pass check_quota=False and count each chunk with
    _check_chunk_room instead.
    """
    size_err = upload_limits.check_size(file_size_bytes)
    if size_err:
        return size_err
    if check_quota:
        return user_storage.reserve(file_size_bytes) or storage_usage.reserve(file_size_bytes)
    return None


@api.after_request
def _release_unkept_storage(response):
    """Uploads reserve their room against STORAGE_LIMIT_GB before they are saved
    (storage_usage.reserve). One turned away after that, with a 4xx such as a bad
    folder or a duplicate, hands the room back instead of holding it until the
    next walk of the library."""
    if 400 <= response.status_code < 500:
        storage_usage.release_reserved()
    # Room in the uploader's own limit goes back after any failure: it is counted
    # apart from the files on disk, so nothing else would take it off again.
    if response.status_code >= 400:
        user_storage.release_reserved()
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

    Every chunk counts against STORAGE_LIMIT_GB, and against the uploader's own
    limit (user_storage), for the bytes it adds, as it arrives. Counting only the declared fileSize, once, on part 1 let a client
    skip part 1, or declare a small file and send large parts, and write past the
    limit; parts of an upload that never completes stay on disk until the sweep.
    Part 1 still checks the whole declared size as well, so an upload that cannot
    fit is turned away before the rest of it is sent. The disk is checked the same
    way: the whole file on part 1, then each part, since other uploads may have taken
    the room meanwhile. Joining the parts takes one part's size more for a moment.

    part_path is where this part is stored. A part sent again (a retry after a
    dropped connection) replaces the copy already there, so only what it adds
    beyond that copy is counted.
    """
    part_bytes = _stream_size(blob.stream)
    if part_bytes > file_size:
        return Response(status=400, response='A chunk cannot be larger than the whole file.')
    # The parts of one upload share a reservation in the uploader's limit, named
    # for where they are stored: <folder>/<checkSum>.
    upload_key = f"chunks:{str(part_path).rsplit('.part', 1)[0]}"
    try:
        already_here = os.path.getsize(part_path)
    except OSError:
        already_here = 0
    added = max(0, part_bytes - already_here)
    if chunk_part == 1:
        quota_err = user_storage.check_room(file_size, key=upload_key) or storage_usage.check_room(file_size)
        if quota_err:
            return quota_err
        to_come = max(added, file_size - chunked_upload.bytes_here(part_path)) + part_bytes
    else:
        to_come = added
    disk_err = upload_limits.check_disk(to_come, os.path.dirname(part_path))
    if disk_err:
        return disk_err
    return user_storage.reserve(added, key=upload_key) or storage_usage.reserve(added)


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


def _wants_private():
    """Whether the video starts out private, for an upload that says so. None leaves it to
    the server's own setting, as an upload that says nothing always did, and so does a
    visitor's. Showing it to everyone takes the right to change one's videos, as it does
    after the upload."""
    if not current_user.is_authenticated:
        return None
    wanted = {'true': True, 'false': False}.get((request.form.get('private') or '').strip().lower())
    if wanted is False and not (current_user.can(P.EDIT_OWN) or current_user.can(P.EDIT_ANY)):
        return None
    return wanted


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


def _unsupported_type(filetype):
    """The 400 for a video type Fireshare doesn't take, saying what it does take. MKV
    gets its own: browsers can't play it, but it remuxes to MP4 without losing quality."""
    supported = ', '.join(t.upper() for t in SUPPORTED_FILE_TYPES)
    if filetype.lower() == 'mkv':
        message = 'MKV files aren\u2019t supported. Remux it to MP4 first (in OBS: File \u2192 Remux Recordings), which keeps its quality.'
    else:
        message = f'{filetype.upper()} files aren\u2019t supported. Upload {supported}.'
    return Response(status=400, response=message)


def _current_uploader_id():
    """The id to attribute an upload to, or None for an anonymous public upload."""
    return current_user.id if current_user.is_authenticated else None


def _faststart_upload(save_path):
    """With FASTSTART_UPLOADS on, move a just-saved upload's index to the front of the
    file (util.faststart_in_place).

    It runs here, before the duplicate check hashes the file, because a video's id is
    the hash of its first 16 MB and the remux changes them: the id is then that of the
    file as it's kept, so a later scan of the same file, even into a new database,
    gives the same id and the same links. Nothing else touches the path meanwhile: it's
    claimed (upload_claims) until its scan-video run ends.

    Returns the hash the file had as it arrived when the remux changed it, else None.
    The uploader's own copy still has that hash, and so does the library's copy of a
    file uploaded before uploads were remuxed: _reject_duplicate looks for both.
    """
    if not current_app.config.get('FASTSTART_UPLOADS'):
        return None
    path = Path(save_path)
    if util.FASTSTART_FORMATS.get(path.suffix.lower()) is None:
        return None
    try:
        received = util.video_id(path)
        if util.faststart_in_place(path):
            return received
    except Exception as e:
        logger.warning(f"Faststart skipped for {save_path}: {e}")
    return None


def known_video(file_hash):
    """The video in the library known by this hash, whose file is there. An original moved
    to the S3 bucket is still in the library."""
    video = video_hashes.find(file_hash)
    if video is None or ((current_app.config['PATHS']['video'] / video.path).is_file()
                         or remote_storage.has_original('video', video.video_id)):
        return video
    return None


def _reject_duplicate(save_path, collection_id=None, uploader=None, received=None, chat_only=False):
    """
    If the file just written to save_path has the same content hash as a video
    already in the library, delete it and return a 409 response pointing at the
    existing video. Returns None when the upload is genuinely new.

    `received` is the hash the file arrived with, when making it faststart changed it
    (_faststart_upload). A video known by either hash is the same video
    (video_hashes), and a new upload is remembered by the hash it arrived with.

    An upload meant for a collection still gets there: the video already in the
    library is added to it instead, when the uploader may add that video. The
    uploader is the signed-in user unless `uploader` names the account the upload
    is made as (an upload token's owner).

    One the library has only as something sent to a room (chat_only) joins it properly,
    unless this upload is for a room as well.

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
    existing = video_hashes.find(video_id) or video_hashes.find(received)
    if not existing:
        trashed = trash.find_by_hash(video_id) or trash.find_by_hash(received)
        if trashed:
            return _in_trash_response(save_path, trashed, uploader if uploader is not None else current_user)
        if received and received != video_id:
            try:
                video_hashes.remember(received, video_id)
                db.session.commit()
            except Exception as e:
                db.session.rollback()
                logger.warning(f"Could not record the hash {save_path} arrived with: {e}")
        return None
    video_id = existing.video_id
    existing_file = paths['video'] / existing.path
    if existing_file.resolve() == Path(save_path).resolve():
        return None
    # An original moved to the S3 bucket is still in the library.
    if not existing_file.is_file() and not remote_storage.has_original('video', video_id):
        return None
    _discard_upload(save_path)
    logger.info(f"Rejected duplicate upload {save_path}: identical to video {video_id} at {existing.path}")
    user = uploader if uploader is not None else current_user
    if not chat_only:
        put_in_library(existing, user)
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
    if may_see_existing(existing, user):
        body.update(
            video_id=video_id,
            title=existing.info.title if existing.info and existing.info.title else Path(existing.path).stem,
            url=f'/w/{video_id}',
        )
    resp = jsonify(body)
    resp.status_code = 409
    return resp


# What ffprobe may open an upload as: MP4/M4V, MOV, and WebM/Matroska. A file named like a
# video but holding a playlist (ffconcat, HLS, DASH) is none of these, so it is refused
# before the scan runs ffmpeg on it and follows it to other files (GHSA-ccq4-hh84-9v79).
_UPLOAD_FORMATS = 'mov,matroska'


def _reject_unreadable(save_path):
    """None when the just-saved upload is really an MP4, MOV or WebM video, whatever the
    name says, and its picture is no larger than uploads may have (MAX_UPLOAD_RESOLUTION).
    Otherwise delete it, free its claim, and return a 400 or 413 response."""
    streams = util.get_media_info(save_path, formats=_UPLOAD_FORMATS)
    if not streams:
        _discard_upload(save_path)
        return Response(status=400, response='This file is not an MP4, MOV or WebM video.')
    too_large = upload_limits.check_resolution(*_picture_size(streams))
    if too_large:
        _discard_upload(save_path)
    return too_large


def _picture_size(streams):
    """(width, height) of the largest video stream ffprobe listed, leaving out cover art.
    (0, 0) when none says."""
    sizes = [(int(s.get('width') or 0), int(s.get('height') or 0)) for s in streams
             if s.get('codec_type') == 'video' and not (s.get('disposition') or {}).get('attached_pic')]
    return max(sizes, key=lambda size: size[0] * size[1], default=(0, 0))


def _discard_upload(save_path):
    """Remove an upload that isn't kept because the library has the file."""
    try:
        os.remove(save_path)
    except OSError as e:
        logger.warning(f"Could not remove duplicate upload {save_path}: {e}")
    upload_claims.release(save_path)
    # It was counted against the storage limit as it arrived, perhaps in parts
    # over many requests; measure again rather than keep counting it.
    storage_usage.invalidate()


def _in_trash_response(save_path, trashed, user):
    """The 409 for an upload whose file is in the trash. Whoever may restore it is told
    which video it is and offered that. Anyone else learns only that it was deleted, and
    can't put it back by uploading it: an administrator may have removed it on purpose."""
    _discard_upload(save_path)
    logger.info(f"Rejected upload {save_path}: it is video {trashed.video_id}, which is in the trash")
    resp = jsonify(trash.in_trash_json([trashed], user))
    resp.status_code = 409
    return resp


def may_see_existing(video, user):
    """Whether a duplicate upload's answer may say which video, or image, it duplicates.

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
                       client_mtime=None, collection_id=None, source=None, copy_from=None, private=None, tonemap=None,
                       credited_to=None, chat_only=False):
    """
    Launch scan-video and publish an initial transcoding-running status when
    auto-transcode is enabled so SSE subscribers can reflect upload-triggered work.
    Optionally apply tag_ids and game_id to the video after the scan completes,
    and add it to the collection with collection_id.
    client_mtime is the uploader's original modified time (see
    helpers.parse_client_mtime), the recorded date when the file has none.
    chat_only keeps it out of the website's lists (VideoInfo.chat_only).

    For a video made here rather than uploaded (library_video): source is what it was
    made from, (kind, id, start in seconds), copy_from the video it starts out like,
    private whether it starts private (None: as copy_from is, or the default),
    tonemap the operator its SDR version is made with, and credited_to who posted it
    where it was imported from.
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
    if source:
        kind, source_id, start = source
        cmd.append(f"--source-kind={kind}")
        if source_id:
            cmd.append(f"--source-id={source_id}")
        if start is not None:
            cmd.append(f"--source-start={float(start)}")
    if copy_from:
        cmd.append(f"--copy-from={copy_from}")
    if private is not None:
        cmd.append("--private" if private else "--public")
    if tonemap:
        cmd.append(f"--tonemap={tonemap}")
    if credited_to:
        cmd.append(f"--credited-to={credited_to}")
    if chat_only:
        cmd.append("--chat-only")
    scan_proc = Popen(cmd, shell=False, start_new_session=True)
    # Counted against the uploader's limit as a file from here, until its row is made.
    user_storage.settle(uploaded_by, 'video', save_path)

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


def _receive_upload(config, upload_folder, collection_id=None):
    """Save a video sent whole in the `file` field into upload_folder, and start its
    scan. Returns the response for the request."""
    paths = current_app.config['PATHS']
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
        return _unsupported_type(filetype)
    upload_directory = resolve_upload_directory(paths['video'], upload_folder)
    if upload_directory is None:
        return Response(status=400, response='That upload folder is not inside the video directory.')
    file_size = _stream_size(file.stream)
    size_err = (upload_limits.check_size(file_size) or upload_limits.check_disk(file_size, upload_directory)
                or _check_upload_size(file_size))
    if size_err:
        return size_err
    os.makedirs(upload_directory, exist_ok=True)
    save_path = _new_video_path(paths, upload_directory, filename)
    file.save(save_path)
    unreadable = _reject_unreadable(save_path)
    if unreadable:
        return unreadable
    received = _faststart_upload(save_path)
    chat_only = wants_chat_only()
    duplicate = _reject_duplicate(save_path, collection_id, received=received, chat_only=chat_only)
    if duplicate:
        return duplicate
    _launch_scan_video(save_path, config, *_parse_upload_metadata(),
                       uploaded_by=_current_uploader_id(),
                       client_mtime=parse_client_mtime(request.form.get('lastModified')),
                       collection_id=collection_id, chat_only=chat_only, private=_wants_private())
    return Response(status=201)


def _receive_chunked_upload(config, upload_folder, collection_id=None, name_in_form=True):
    """Store one part of a video sent in parts into upload_folder, and once the last
    part is in, start the video's scan. Returns the response for the request.

    The signed-in upload form names the file in a `fileName` field; the public one
    (name_in_form=False) leaves it as the name of the `blob` part.
    """
    paths = current_app.config['PATHS']
    required_files = ['blob']
    required_form_fields = ['chunkPart', 'totalChunks', 'checkSum', 'fileSize']
    if name_in_form:
        required_form_fields.append('fileName')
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

    if name_in_form:
        raw_name = request.form.get('fileName')
    else:
        raw_name = blob.filename
        if not raw_name or raw_name.strip() == '' or raw_name == 'blob':
            return Response(status=400)
    filename = secure_filename(raw_name)
    if not filename:
        return Response(status=400)
    filetype = filename.split('.')[-1]
    if filetype.lower() not in SUPPORTED_FILE_TYPES:
        return _unsupported_type(filetype)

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
                                       blob, fileSize, filename)
    if response is not None:
        return response

    unreadable = _reject_unreadable(save_path)
    if unreadable:
        return unreadable
    received = _faststart_upload(save_path)
    chat_only = wants_chat_only()
    duplicate = _reject_duplicate(save_path, collection_id, received=received, chat_only=chat_only)
    if duplicate:
        return duplicate
    _launch_scan_video(save_path, config, *_parse_upload_metadata(),
                       uploaded_by=_current_uploader_id(),
                       client_mtime=parse_client_mtime(request.form.get('lastModified')),
                       collection_id=collection_id, chat_only=chat_only, private=_wants_private())
    return Response(status=201)


def _public_upload_setup(parts=False):
    """Settings and folder for an upload from the public form, as
    (config, folder, None), or (None, None, response) when it is refused. parts is for
    one part of a file."""
    try:
        config = load_config()
    except ValueError:
        logger.error("Invalid or corrupt config file")
        return None, None, Response(status=400)

    app_config = config['app_config']
    # Not beside "Visitors only see Quick Share", whose limits it would get around.
    if not app_config['allow_public_upload'] or quick_share.only(config):
        logger.warning("A public upload attempt was made but public uploading is disabled")
        return None, None, Response(status=401)

    upload_body.library(current_app.config['PATHS']['video'], parts=parts,
                        default_folder=app_config['public_upload_folder_name'])
    folder = requested_upload_folder(app_config['public_upload_folder_name'],
                                     allowed=app_config.get('allow_public_folder_selection', False))
    return config, folder, None


def _member_upload_setup(parts=False):
    """Settings, folder and collection for an upload from a signed-in account, as
    (config, folder, collection_id, None), or (None, None, None, response) when it
    is refused. parts is for one part of a file."""
    try:
        config = load_config()
    except ValueError:
        return None, None, None, Response(status=500, response="Invalid or corrupt config file")

    upload_body.library(current_app.config['PATHS']['video'], parts=parts,
                        default_folder=config['app_config']['admin_upload_folder_name'])
    collection_id, collection_error = _requested_collection()
    if collection_error:
        return None, None, None, collection_error

    folder = requested_upload_folder(config['app_config']['admin_upload_folder_name'])
    return config, folder, collection_id, None


@api.route('/api/upload/public', methods=['POST'])
def public_upload_video():
    config, folder, refused = _public_upload_setup()
    if refused:
        return refused
    return _receive_upload(config, folder)


@api.route('/api/uploadChunked/public', methods=['POST'])
def public_upload_videoChunked():
    config, folder, refused = _public_upload_setup(parts=True)
    if refused:
        return refused
    return _receive_chunked_upload(config, folder, name_in_form=False)


@api.route('/api/upload-room', methods=['GET'])
@require_perm(P.UPLOAD)
def upload_room():
    """How much an upload may add to the disk now, for the upload queue: it holds the next
    file back until there is room for it, when room will come (`frees_up`: finished uploads
    move to the S3 bucket). `capacity_bytes` is the most there could ever be. Both are None
    when the disk's size can't be told."""
    space = upload_limits.disk_space(current_app.config['PATHS']['video'])
    total, free = space or (None, None)
    return jsonify({
        'room_bytes': None if space is None else max(0, free - upload_limits.SPARE_BYTES),
        'capacity_bytes': None if space is None else max(0, total - upload_limits.SPARE_BYTES),
        'frees_up': bool(current_app.config.get('S3_BUCKET')),
    })


@api.route('/api/upload-folders', methods=['GET'])
@login_required
def get_upload_folders():
    paths = current_app.config['PATHS']
    default_folder = None
    try:
        default_folder = load_config()['app_config']['admin_upload_folder_name']
    except Exception:
        pass
    folders = with_default_folder(media_folder_names('video', paths['video']), default_folder)
    return jsonify({'folders': folders, 'default_folder': default_folder})


@api.route('/api/upload-folders/public', methods=['GET'])
def get_public_upload_folders():
    paths = current_app.config['PATHS']
    try:
        config = load_config()
    except Exception:
        return jsonify({'folders': [], 'default_folder': None})

    if not config.get('app_config', {}).get('allow_public_folder_selection', False) or quick_share.only(config):
        return Response(status=403)

    default_folder = config['app_config'].get('public_upload_folder_name')
    folders = with_default_folder(media_folder_names('video', paths['video']), default_folder)
    return jsonify({'folders': folders, 'default_folder': default_folder})


@api.route('/api/upload', methods=['POST'])
@require_perm(P.UPLOAD)
def upload_video():
    config, folder, collection_id, refused = _member_upload_setup()
    if refused:
        return refused
    return _receive_upload(config, folder, collection_id=collection_id)


@api.route('/api/uploadChunked', methods=['POST'])
@require_perm(P.UPLOAD)
def upload_videoChunked():
    config, folder, collection_id, refused = _member_upload_setup(parts=True)
    if refused:
        return refused
    return _receive_chunked_upload(config, folder, collection_id=collection_id)
