"""Optional S3 tier for the large media files.

With S3_BUCKET set, Fireshare still takes in, probes and transcodes everything on
local disk as before. Once a video or an image has been processed and left alone
for S3_OFFLOAD_DELAY_MINUTES, its big files (the original, plus a video's crop
and transcodes) are copied to the bucket and the local copies removed. Posters,
thumbnails and the rest of the small derived files stay local.

Each copied file is a RemoteObject row. nginx serves the local file when there
is one and otherwise asks Flask, which checks access and redirects the browser
to a short-lived presigned URL, so playback and downloads come straight from the
bucket.

Keys are built from the media id, never from the file's folder or name, so
moving or renaming a file in Fireshare never has to touch the bucket.
"""
import fcntl
import mimetypes
import os
import secrets
import shutil
import threading
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

from flask import current_app, redirect

from . import db, logger

_client_lock = threading.Lock()
_clients = {}


def enabled(app=None):
    try:
        app = app or current_app._get_current_object()
    except RuntimeError:  # no app context: nothing here can reach the database either
        return False
    return bool(app.config.get('S3_BUCKET'))


def _client(for_browser=False, app=None):
    """A boto3 client. The browser one signs URLs for S3_PUBLIC_ENDPOINT_URL when
    that is set, for setups where Fireshare reaches the bucket at an internal
    address the viewer cannot."""
    app = app or current_app
    which = 'browser' if for_browser and app.config.get('S3_PUBLIC_ENDPOINT_URL') else 'server'
    with _client_lock:
        if which not in _clients:
            import boto3
            from botocore.config import Config
            endpoint = app.config.get('S3_PUBLIC_ENDPOINT_URL') if which == 'browser' else app.config.get('S3_ENDPOINT_URL')
            _clients[which] = boto3.client(
                's3',
                endpoint_url=endpoint or None,
                region_name=app.config.get('S3_REGION') or None,
                aws_access_key_id=app.config.get('S3_ACCESS_KEY_ID') or None,
                aws_secret_access_key=app.config.get('S3_SECRET_ACCESS_KEY') or None,
                config=Config(
                    signature_version='s3v4',
                    s3={'addressing_style': app.config.get('S3_ADDRESSING_STYLE') or 'auto'},
                    retries={'max_attempts': 5, 'mode': 'standard'},
                ),
            )
        return _clients[which]


def key_for(media_type, media_id, name, app=None):
    """The object key for one file of one video or image.

    `name` is "original<ext>" for the original, or the file's name inside
    derived/<id>/ for a derived file, e.g. "<id>-720p.mp4".
    """
    app = app or current_app
    prefix = (app.config.get('S3_PREFIX') or '').strip('/')
    base = f"{media_type}s/{media_id}/{name}"
    return f"{prefix}/{base}" if prefix else base


def upload(local_path, key, app=None):
    """Copy one local file to the bucket. Multipart for big files, retried."""
    from boto3.s3.transfer import TransferConfig
    content_type = mimetypes.guess_type(str(local_path))[0] or 'application/octet-stream'
    _client(app=app).upload_file(
        str(local_path),
        (app or current_app).config['S3_BUCKET'],
        key,
        ExtraArgs={'ContentType': content_type},
        Config=TransferConfig(multipart_threshold=64 * 1024 * 1024, multipart_chunksize=64 * 1024 * 1024),
    )


# How long a browser's link to the bucket lasts. Access is checked when Fireshare
# hands the link out, and a link keeps working until it expires whatever changes
# after (a new password, the video made private or deleted), so it lasts only as
# long as it is needed. An image is fetched once. A video is read again on every
# seek, so its link lasts an hour, or twice the video's length plus a quarter of an
# hour for a long one, enough to pause and come back. S3_URL_TTL caps both.
IMAGE_URL_TTL = 15 * 60
VIDEO_URL_TTL = 60 * 60


def video_url_ttl(duration):
    """Seconds a playback or download link to a video of `duration` seconds lasts,
    before the S3_URL_TTL cap."""
    return max(VIDEO_URL_TTL, int(2 * (duration or 0)) + IMAGE_URL_TTL)


def presigned_url(key, download_name=None, app=None, ttl=None):
    """A URL the browser can fetch the object from for `ttl` seconds, never more
    than S3_URL_TTL.

    With `download_name` the bucket answers with Content-Disposition: attachment,
    so the browser saves the file under that name instead of playing it.
    """
    app = app or current_app
    params = {'Bucket': app.config['S3_BUCKET'], 'Key': key}
    if download_name:
        params['ResponseContentDisposition'] = _attachment(download_name)
    limit = int(app.config.get('S3_URL_TTL') or 21600)
    return _client(for_browser=True, app=app).generate_presigned_url(
        'get_object', Params=params, ExpiresIn=min(limit, int(ttl)) if ttl else limit)


def _attachment(name):
    """A Content-Disposition for saving under `name`: a plain ASCII name for old
    browsers and the exact one, UTF-8 encoded, for the rest (RFC 6266)."""
    name = ''.join(c for c in name if c.isprintable()).strip() or 'download'
    ascii_name = name.encode('ascii', 'replace').decode('ascii').replace('?', '_')
    ascii_name = ascii_name.replace('"', '').replace('\\', '')
    return f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(name, safe='')}"


def presigned_input_url(key, app=None):
    """A URL for ffmpeg on this server to read the object from, for re-cropping
    or re-transcoding a video whose original is in the bucket."""
    app = app or current_app
    return _client(app=app).generate_presigned_url(
        'get_object', Params={'Bucket': app.config['S3_BUCKET'], 'Key': key}, ExpiresIn=6 * 3600)


def delete_keys(keys, app=None):
    """Delete objects, 1000 to a request. Returns the keys that could not be
    deleted, after logging why, so the caller can keep track of them and try
    again later rather than lose them in the bucket."""
    app = app or current_app
    keys = [k for k in keys if k]
    failed = set()
    for i in range(0, len(keys), 1000):
        batch = keys[i:i + 1000]
        try:
            resp = _client(app=app).delete_objects(
                Bucket=app.config['S3_BUCKET'],
                Delete={'Objects': [{'Key': k} for k in batch], 'Quiet': True})
            for err in resp.get('Errors', []):
                failed.add(err.get('Key'))
                logger.warning(f"S3: could not delete {err.get('Key')}: {err.get('Code')} {err.get('Message')}")
        except Exception as e:
            failed.update(batch)
            logger.warning(f"S3: could not delete {len(batch)} object(s): {e}")
    return failed


def check_bucket(app):
    """Before each offload: say clearly in the log when the bucket can't be
    reached, rather than failing on every file."""
    try:
        _client(app=app).head_bucket(Bucket=app.config['S3_BUCKET'])
        logger.info(f"S3 storage: using bucket {app.config['S3_BUCKET']}"
                    + (f" under {app.config['S3_PREFIX']}/" if app.config.get('S3_PREFIX') else ''))
        return True
    except Exception as e:
        logger.error(f"S3 storage: cannot reach bucket {app.config['S3_BUCKET']}: {e}. "
                     "Media stays on local disk until it can.")
        return False


def download(key, local_path, mtime=None, app=None):
    """Fetch one object back to local_path, through a temporary name so nothing
    ever sees a half-written file there. The temporary name is hidden and has an
    extension the scanner ignores."""
    local_path = Path(local_path)
    local_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = local_path.with_name(f".{local_path.name}.{secrets.token_hex(4)}.download")
    try:
        _client(app=app).download_file((app or current_app).config['S3_BUCKET'], key, str(tmp))
        if mtime:
            os.utime(tmp, (mtime, mtime))
        os.replace(tmp, local_path)
    finally:
        if tmp.exists():
            tmp.unlink()


# ---------------------------------------------------------------------------
# Which files are in the bucket
# ---------------------------------------------------------------------------

# A video's derived files that go to the bucket, by the suffix in "<id>-<suffix>.mp4",
# with the VideoInfo flag that says the file is current. Posters, previews and the
# rest stay local: they are small, and the cards and embeds load them constantly.
VIDEO_DERIVED = (('cropped', 'has_crop'), ('sdr', 'has_sdr'), ('480p', 'has_480p'),
                 ('720p', 'has_720p'), ('1080p', 'has_1080p'))
_FLAG_BY_NAME_SUFFIX = {f"-{suffix}.mp4": flag for suffix, flag in VIDEO_DERIVED}


def derived_flag(name):
    """The VideoInfo flag for a derived file name like "<id>-720p.mp4", or None."""
    for ending, flag in _FLAG_BY_NAME_SUFFIX.items():
        if name.endswith(ending):
            return flag
    return None


# The lookups below read the RemoteObject rows whether or not S3_BUCKET is set:
# the rows are the record of which files are in the bucket, and that stays true
# while the bucket is unset. Answering "nothing" then would have scans mark every
# offloaded video missing and let a reset delete the only rows that lead to their
# originals, which the next offload would then remove from the bucket as unused.
# What needs the bucket itself (redirects, downloads, the offload) checks enabled().

def _has_app():
    try:
        current_app._get_current_object()
    except RuntimeError:  # no app context: nothing here can reach the database
        return False
    return True


def rows_for(media_type, media_id):
    """{name: RemoteObject} for one video or image."""
    from .models import RemoteObject
    if not _has_app():
        return {}
    return {r.name: r for r in RemoteObject.query.filter_by(media_type=media_type, media_id=media_id)}


def has_original(media_type, media_id):
    """Whether the original of this video or image is in the bucket."""
    from .models import RemoteObject
    if not _has_app():
        return False
    return db.session.query(RemoteObject.id).filter_by(
        media_type=media_type, media_id=media_id, name='original').first() is not None


def remote_original_ids(media_type):
    """The ids of every video (or image) whose original is in the bucket."""
    from .models import RemoteObject
    if not _has_app():
        return set()
    return {mid for (mid,) in db.session.query(RemoteObject.media_id)
            .filter_by(media_type=media_type, name='original')}


def remote_names_by_id(media_type):
    """{media_id: set of names} for everything of one type in the bucket."""
    from .models import RemoteObject
    index = {}
    if not _has_app():
        return index
    for mid, name in db.session.query(RemoteObject.media_id, RemoteObject.name).filter_by(media_type=media_type):
        index.setdefault(mid, set()).add(name)
    return index


def _video_local_path(video, name):
    paths = current_app.config['PATHS']
    if name == 'original':
        return paths['video'] / video.path
    return paths['processed'] / 'derived' / video.video_id / name


# ---------------------------------------------------------------------------
# Serving
# ---------------------------------------------------------------------------

def _redirect_to(key, ttl, download_name=None):
    resp = redirect(presigned_url(key, download_name=download_name, ttl=ttl), code=302)
    # The URL it points at expires, so the redirect itself must not be kept.
    resp.headers['Cache-Control'] = 'no-store'
    return resp


def _video_chain(video, quality, fallback):
    """The files, best first, that can stand for `quality` of a video. The same
    order helpers.get_video_path and nginx follow: the transcode or SDR copy, then
    the crop, then the original. quality None is the uncut original."""
    vid = video.video_id
    vi = video.info
    names = []
    if quality in ('sdr', '480p', '720p', '1080p'):
        if vi and getattr(vi, 'has_sdr' if quality == 'sdr' else f'has_{quality}', False):
            names.append(f"{vid}-{quality}.mp4")
        if not fallback:
            return names
    if quality is not None:
        if vi and vi.has_crop:
            names.append(f"{vid}-cropped.mp4")
        if not fallback and quality == 'cropped':
            return names
    names.append('original')
    return names


def video_object(video, quality, fallback=True):
    """The bucket's RemoteObject for this quality of a video, or None.

    Walks the fallback chain and stops at the first file that is either on local
    disk (None: the caller serves it from there) or in the bucket (its row).
    """
    if not enabled() or video is None:
        return None
    rows = rows_for('video', video.video_id)
    if not rows:
        return None
    for name in _video_chain(video, quality, fallback):
        if _video_local_path(video, name).exists():
            return None
        if name in rows:
            return rows[name]
    return None


def video_redirect(video, quality, fallback=True, download_name=None):
    """A redirect to the bucket for this quality of a video, or None when it is
    on local disk (the caller serves it as before) or nowhere."""
    row = video_object(video, quality, fallback)
    if row is None:
        return None
    duration = video.info.duration if video.info else None
    return _redirect_to(row.key, video_url_ttl(duration), download_name=download_name)


# One read from the bucket while a video is streamed through this server.
STREAM_CHUNK = 1024 * 1024


class _ObjectStream:
    """The chunks of an object being read from the bucket. Its close(), which
    Werkzeug calls when the response ends or the viewer goes away, closes the
    connection to the bucket instead of leaving it open until it is collected."""

    def __init__(self, body):
        self._body = body
        self._chunks = body.iter_chunks(STREAM_CHUNK)

    def __iter__(self):
        return self._chunks

    def close(self):
        self._body.close()


def open_range(key, start, end, app=None):
    """The bytes start..end (inclusive) of an object, as an iterable of chunks
    with a close().

    For files that are streamed through Fireshare rather than redirected to:
    a redirect hands the browser a URL naming the object's key."""
    resp = _client(app=app).get_object(
        Bucket=(app or current_app).config['S3_BUCKET'], Key=key, Range=f'bytes={start}-{end}')
    return _ObjectStream(resp['Body'])


def image_original_redirect(img, download_name=None):
    """A redirect to an image's original in the bucket, or None when it is local
    or not in the bucket."""
    if not enabled() or img is None:
        return None
    image_root = current_app.config['PATHS'].get('images')
    if image_root and (image_root / img.path).exists():
        return None
    rows = rows_for('image', img.image_id)
    if 'original' in rows:
        return _redirect_to(rows['original'].key, IMAGE_URL_TTL, download_name=download_name)
    return None


def media_source(local_path, media_type, media_id, name):
    """What ffmpeg should read for one file: the local path when the file is
    there, else a URL to its copy in the bucket. For jobs that only read part of
    a file (a poster frame, a preview, the editor's audio); jobs that rewrite a
    video's files bring them back to local disk first with ensure_local_video."""
    if Path(local_path).exists() or not enabled():
        return local_path
    row = rows_for(media_type, media_id).get(name)
    return presigned_input_url(row.key) if row else local_path


def remote_playback_source(video_info):
    """playback_source for a video whose files are in the bucket: a URL to the
    SDR copy, else the crop, else the original. None when none of them is."""
    if not enabled():
        return None
    rows = rows_for('video', video_info.video_id)
    vid = video_info.video_id
    for name, wanted in ((f"{vid}-sdr.mp4", video_info.has_sdr), (f"{vid}-cropped.mp4", video_info.has_crop),
                         ('original', True)):
        if wanted and name in rows:
            return presigned_input_url(rows[name].key)
    return None


# ---------------------------------------------------------------------------
# Bringing files back, and moving them
# ---------------------------------------------------------------------------

def _marker(video_id):
    return current_app.config['PATHS']['processed'] / 'derived' / video_id / '.local-copy'


def _sources_to_fetch(video, rows):
    """(name, local path) of each source ensure_local_video would download: the
    original, crop and SDR copy that are in the bucket and not on local disk."""
    vi = video.info
    wanted = ['original']
    if vi and vi.has_crop:
        wanted.append(f"{video.video_id}-cropped.mp4")
    if vi and vi.has_sdr:
        wanted.append(f"{video.video_id}-sdr.mp4")
    missing = []
    for name in wanted:
        local = _video_local_path(video, name)
        if name in rows and not local.exists():
            missing.append((name, local))
    return missing


# What a transcode run leaves free on the disks it brings sources back to, for
# the transcodes it then writes and for everything else the server writes.
FETCH_RESERVE_BYTES = 5 * 1024 ** 3


def room_to_fetch(video):
    """Whether bringing this video's sources back (ensure_local_video) still
    leaves FETCH_RESERVE_BYTES free on each disk they go to."""
    rows = rows_for('video', video.video_id)
    missing = _sources_to_fetch(video, rows)
    needed = sum(rows[name].size or 0 for name, _ in missing)
    if not needed:
        return True
    for _, local in missing:
        folder = local.parent
        while not folder.exists() and folder != folder.parent:
            folder = folder.parent
        if shutil.disk_usage(folder).free - needed < FETCH_RESERVE_BYTES:
            return False
    return True


def ensure_local_video(video):
    """Download a video's sources back to local disk: the original, and the crop
    and SDR copy when it has them. For jobs that make new derived files (the crop
    editor, a transcode run), which read the whole source, sometimes more than once.

    The copies keep their bucket objects, so the next offload only has to delete
    them again. A marker in the derived folder holds that off for
    S3_OFFLOAD_DELAY_MINUTES. Returns False when a download failed, or when a
    source is in the bucket and S3_BUCKET is not set.
    """
    if video is None:
        return True
    rows = rows_for('video', video.video_id)
    if not rows:
        return True
    marker = _marker(video.video_id)
    ok = True
    for name, local in _sources_to_fetch(video, rows):
        if not enabled():
            logger.error(f"S3: {name} of video {video.video_id} is in the bucket, but S3_BUCKET is not set")
            ok = False
            continue
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.touch()
        logger.info(f"S3: fetching {name} of video {video.video_id} back to local disk")
        try:
            download(rows[name].key, local, mtime=rows[name].mtime)
        except Exception as e:
            logger.error(f"S3: could not fetch {name} of video {video.video_id}: {e}")
            ok = False
    if marker.parent.exists():
        marker.touch()
    return ok


def is_own_original(media_type, media_id, local_path):
    """Whether the file at local_path is this video's or image's own original.

    Whatever sits at a record's path is normally its file. The exception is a path
    two records share: once a file has moved to the bucket nothing is on disk at
    its path, and a different file can turn up there. Then the content decides,
    since a video's or image's id is the hash of its first 16 MB.
    """
    from .models import Video, Image
    from . import util
    paths = current_app.config['PATHS']
    root = paths['video'] if media_type == 'video' else paths.get('images')
    if root is None:
        return True
    rel_path = os.path.relpath(str(local_path), str(root))
    model, id_column = (Video, Video.video_id) if media_type == 'video' else (Image, Image.image_id)
    shared = db.session.query(model.id).filter(model.path == rel_path, id_column != media_id).first()
    if shared is None:
        return True
    hasher = util.video_id if media_type == 'video' else util.image_id
    try:
        return hasher(Path(local_path)) == media_id
    except OSError:
        return False


def move_original(old_path, new_path, media_type, media_id):
    """Move a video's or image's original to its new folder.

    When the file is in the bucket rather than on local disk there is nothing to
    move: the bucket key never depends on the folder, so only the caller's
    change to the row's path is needed. Nor is a file at the old path moved when
    it belongs to another video or image (see is_own_original).
    """
    if os.path.lexists(old_path) and not is_own_original(media_type, media_id, old_path):
        logger.warning(f"Not moving {old_path}: it is not the original of {media_type} {media_id}")
        if has_original(media_type, media_id):
            return
        raise FileNotFoundError(f"The original of {media_type} {media_id} is not at {old_path}")
    try:
        shutil.move(str(old_path), str(new_path))
    except FileNotFoundError:
        if not has_original(media_type, media_id):
            raise


# ---------------------------------------------------------------------------
# The offload job
# ---------------------------------------------------------------------------

def _newest_mtime(paths_):
    newest = 0.0
    for p in paths_:
        try:
            newest = max(newest, p.stat().st_mtime)
        except OSError:
            pass
    return newest


def _dir_files(folder):
    try:
        return [p for p in Path(folder).iterdir() if p.is_file()]
    except OSError:
        return []


def _too_new(kind, media_id, newest, delay, now):
    """True while a file of this video or image changed less than the offload delay
    ago. Says so in the log, so an owner watching for the move can see it's coming
    and when, rather than offloads that pass it over without a word."""
    age = now - newest
    if age >= delay:
        return False
    minutes = int(age // 60)
    changed = "under a minute ago" if minutes < 1 else f"{minutes} min ago"
    logger.info(f"S3: {kind} {media_id} stays local for now: its files changed {changed}, "
                f"and they move to the bucket once they're {delay // 60} min old "
                f"(S3_OFFLOAD_DELAY_MINUTES), at the first offload after that")
    return True


def _same_as_row(stat, row):
    return row is not None and row.size == stat.st_size and row.mtime is not None and abs(row.mtime - stat.st_mtime) < 1


def _store(media_type, media_id, name, key, path, stat, rows):
    """Upload one file (unless the bucket already has this exact copy) and record it."""
    from .models import RemoteObject
    row = rows.get(name)
    if _same_as_row(stat, row):
        return row
    upload(path, key)
    if row is None:
        row = RemoteObject(media_type=media_type, media_id=media_id, name=name)
        db.session.add(row)
        rows[name] = row
    row.key, row.size, row.mtime, row.uploaded_at = key, stat.st_size, stat.st_mtime, datetime.utcnow()
    db.session.commit()
    return row


def _drop_local(path, row):
    """Delete the local copy, unless it changed while it was being uploaded."""
    try:
        if _same_as_row(path.stat(), row):
            path.unlink()
            return row.size
    except FileNotFoundError:
        pass
    return 0


def forget_stale():
    """Delete bucket copies nothing uses any more: those of deleted videos and
    images, and a video's crop, SDR copy or transcodes once its flags say the file
    was removed or is being remade. Every delete path in Fireshare is covered by
    this one sweep, so none of them has to know about the bucket."""
    from .models import RemoteObject, Video, VideoInfo, Image
    video_flags = {vi.video_id: vi for vi in VideoInfo.query.all()}
    video_ids = {vid for (vid,) in db.session.query(Video.video_id)}
    image_ids = {iid for (iid,) in db.session.query(Image.image_id)}
    stale = []
    for row in RemoteObject.query.all():
        if row.media_type == 'video':
            if row.media_id not in video_ids:
                stale.append(row)
            elif row.name != 'original':
                flag = derived_flag(row.name)
                vi = video_flags.get(row.media_id)
                if flag is None or vi is None or not getattr(vi, flag, False):
                    stale.append(row)
        elif row.media_type == 'image':
            if row.media_id not in image_ids:
                stale.append(row)
        else:
            stale.append(row)
    if not stale:
        return 0
    failed = delete_keys([r.key for r in stale])
    removed = [r for r in stale if r.key not in failed]
    for r in removed:
        db.session.delete(r)
    db.session.commit()
    if removed:
        logger.info(f"S3: removed {len(removed)} object(s) no longer in use")
    return len(removed)


def _offload_video(video, delay, now):
    """Copy one processed video's large files to the bucket and remove the local
    copies. Returns the bytes freed, or None when the video was skipped."""
    from . import util
    paths = current_app.config['PATHS']
    vid = video.video_id
    vi = video.info
    derived = paths['processed'] / 'derived' / vid
    # Processed: probed, and the poster made. Anything else still to come (a
    # transcode, a crop) brings the files back when it runs.
    if not vi or vi.info is None or not (derived / 'poster.jpg').exists():
        return None
    candidates = []
    original = paths['video'] / video.path
    # A file at the video's path that is not its own original (see is_own_original)
    # must neither stand in for it in the bucket nor be deleted after the upload.
    own_original = original.is_file() and is_own_original('video', vid, original)
    if own_original:
        candidates.append(('original', f"original{video.extension.lower()}", original))
    for suffix, flag in VIDEO_DERIVED:
        p = derived / f"{vid}-{suffix}.mp4"
        if getattr(vi, flag, False) and p.is_file():
            candidates.append((p.name, p.name, p))
    if not candidates:
        return None
    derived_files = _dir_files(derived)
    # Something is still being written (ffmpeg's temporary files), or the video
    # was worked on too recently.
    if any('.tmp' in p.name or p.name.endswith('.download') for p in derived_files):
        return None
    if _too_new('video', vid, _newest_mtime([c[2] for c in candidates] + derived_files), delay, now):
        return None
    with util.video_lock(vid, wait=False) as held:
        if not held:
            return None
        rows = rows_for('video', vid)
        # Never leave a video with its derived files in the bucket and no original
        # anywhere.
        if not own_original and 'original' not in rows:
            return None
        stored = []
        for name, key_name, path in candidates:
            try:
                stat = path.stat()
            except FileNotFoundError:  # deleted or moved since it was listed
                continue
            row = _store('video', vid, name, key_for('video', vid, key_name), path, stat, rows)
            stored.append((path, row))
        freed = sum(_drop_local(path, row) for path, row in stored)
        # The copies of the whole video a cropped, tone-mapped video keeps beside its
        # crop's (api.video._quality_path) only save a later crop change from tone
        # mapping and transcoding again. Left on local disk they would undo the move, and
        # they are not worth a place in the bucket: they go, and a crop changed after
        # the move is made again, as it always was. So does any previous crop's copy a
        # stopped crop change left behind.
        for suffix in ('sdr', '480p', '720p', '1080p'):
            for kind in ('full', 'part'):
                copy = derived / f"{vid}-{suffix}-{kind}.mp4"
                try:
                    size = copy.stat().st_size
                    copy.unlink()
                    freed += size
                except FileNotFoundError:
                    pass
        (derived / f"{vid}-part.json").unlink(missing_ok=True)
        marker = derived / '.local-copy'
        if marker.exists():
            marker.unlink()
    logger.info(f"S3: moved video {vid} to the bucket ({len(stored)} file(s), {freed:,} bytes freed)")
    return freed


def _offload_image(img, delay, now):
    paths = current_app.config['PATHS']
    if not paths.get('images'):
        return None
    iid = img.image_id
    info = img.info
    derived = paths['processed'] / 'derived' / iid
    # The page and the cards show the WebP and the thumbnail, which stay local, so
    # only an image that has both leaves its original to the bucket.
    if not info or not (derived / 'image.webp').exists() or not (derived / 'thumbnail.webp').exists():
        return None
    original = paths['images'] / img.path
    if not original.is_file() or not is_own_original('image', iid, original):
        return None
    if _too_new('image', iid, _newest_mtime([original] + _dir_files(derived)), delay, now):
        return None
    rows = rows_for('image', iid)
    try:
        stat = original.stat()
    except FileNotFoundError:
        return None
    row = _store('image', iid, 'original', key_for('image', iid, f"original{img.extension.lower()}"), original, stat, rows)
    freed = _drop_local(original, row)
    logger.info(f"S3: moved image {iid} to the bucket ({freed:,} bytes freed)")
    return freed


def offload_pass():
    """Move processed files that are due to the bucket. Every scan ends with this;
    with the automatic scan off, the scheduler runs `fireshare offload` every few
    minutes instead.

    Skips videos while a scan or a transcode run is going, since both work through
    every video and expect the files they listed to stay put.
    """
    from . import util
    from .models import Video, Image, TranscodeJob, RemoteObject
    if not enabled():
        if db.session.query(RemoteObject.id).first() is not None:
            logger.warning("S3: some files are in the S3 bucket, but S3_BUCKET is not set, so they "
                           "can't be played or downloaded until it is set again")
        return
    app = current_app._get_current_object()
    paths = app.config['PATHS']
    lock_path = paths['data'] / 'fireshare_offload.lock'
    with open(lock_path, 'a') as lock_file:
        try:
            fcntl.flock(lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            logger.info("S3: an offload is already running")
            return
        if not check_bucket(app):
            return
        forget_stale()

        delay = app.config.get('S3_OFFLOAD_DELAY_MINUTES', 10) * 60
        now = time.time()
        moved = freed = failures = 0

        busy = {vid for (vid,) in db.session.query(TranscodeJob.video_id)
                .filter(TranscodeJob.status.in_(('pending', 'running')))}
        if util.lock_exists(paths['data']):
            waiting_on = "a scan"
        elif util.lock_exists(paths['data'], 'fireshare_transcode.lock') or None in busy:
            waiting_on = "a transcode run"
        else:
            waiting_on = None
        if waiting_on:
            logger.info(f"S3: {waiting_on} is going; videos wait for the next offload")
            videos = []
        else:
            videos = Video.query.filter_by(available=True).order_by(Video.created_at).all()

        for video in videos:
            if video.video_id in busy:
                continue
            try:
                result = _offload_video(video, delay, now)
            except Exception as e:
                db.session.rollback()
                failures += 1
                logger.error(f"S3: could not move video {video.video_id}: {e}")
                if failures >= 3:
                    logger.error("S3: stopping this offload after 3 failures")
                    return
                continue
            if result is not None:
                moved += 1
                freed += result

        for img in Image.query.filter_by(available=True).order_by(Image.created_at).all():
            try:
                result = _offload_image(img, delay, now)
            except Exception as e:
                db.session.rollback()
                failures += 1
                logger.error(f"S3: could not move image {img.image_id}: {e}")
                if failures >= 3:
                    logger.error("S3: stopping this offload after 3 failures")
                    return
                continue
            if result is not None:
                moved += 1
                freed += result

        if moved:
            from . import storage_usage
            storage_usage.library_usage(refresh=True)
            logger.info(f"S3: offload done, {moved} item(s) moved, {freed:,} bytes freed locally")
