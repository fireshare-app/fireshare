import hmac
import json
import os
import re
import secrets
import shutil
import threading
import time
from functools import wraps
from pathlib import Path
from datetime import datetime
from flask import current_app, g, jsonify, request, Response
from .. import db, logger
from .. import env_settings, folder_rules
from ..constants import TRASH_DIR
from ..models import TranscodeJob, Video, VideoInfo, Image, MediaFolder, ImageFolderRule, ImageGameLink, CollectionVideo


def secure_filename(filename):
    clean = re.sub(r"[/\\?%*:|\"<>\x7F\x00-\x1F\s]", "-", filename)
    return clean


def bearer_token_is(expected):
    """Whether the request carries this secret as "Authorization: Bearer <secret>". Never
    when there is no secret to compare with."""
    if not expected:
        return False
    header = request.headers.get('Authorization', '')
    if not header.startswith('Bearer '):
        return False
    return hmac.compare_digest(header[len('Bearer '):].strip().encode(), expected.encode())


def parse_client_mtime(last_modified_ms):
    """The modified time an uploaded file had on the uploader's machine, in
    seconds since the epoch, or None.

    When a file carries no date in its metadata or its name, the scan falls back
    to its mtime, which for an upload is only the moment the upload finished.
    Browsers report File.lastModified (milliseconds since the epoch) and the
    upload forms send it as `lastModified`; the scan uses it in place of that
    fallback. It is handed to the scan rather than written onto the file, because
    the file's mtime also sets when the video was added to the library.
    Anything missing, malformed or in the future gives None, and such a file is
    dated by its upload time as before.
    """
    try:
        mtime = int(last_modified_ms) / 1000
    except (TypeError, ValueError):
        return None
    if mtime <= 0 or mtime > time.time() + 24 * 60 * 60:
        return None
    return mtime


def post_held_webhooks(video_ids):
    """Post the new-video webhooks held back for any of video_ids that are now due,
    off the request. Called once videos are made public: a private video's webhooks
    wait for that, and go out now unless they still wait for its transcodes (then
    the transcode run posts them).

    Only videos that were held at all start a thread, so the usual save does nothing.
    """
    held = {row.video_id for row in
            db.session.query(VideoInfo.video_id).filter(VideoInfo.webhook_pending.is_(True)).all()}
    held &= set(video_ids)
    if not held:
        return
    app = current_app._get_current_object()

    def post():
        from ..cli import _post_pending_webhooks
        with app.app_context():
            try:
                _post_pending_webhooks(held)
            except Exception:
                logger.exception(f"Posting the held webhooks for {', '.join(sorted(held))} failed")

    threading.Thread(target=post, daemon=True).start()


def withhold_collection_links(video_ids):
    """Mark these videos' collection links withheld, for videos that were just made
    private. A public collection then stops listing them to visitors who can't see
    private media: making a video private unlists it everywhere, collections too.
    Adding it to a collection again clears the mark. Left uncommitted, so it lands
    with the privacy change."""
    video_ids = list(video_ids)
    if video_ids:
        (CollectionVideo.query
         .filter(CollectionVideo.video_id.in_(video_ids))
         .update({'withheld': True}, synchronize_session=False))


# Path separators and control characters are never valid in a folder name. Spaces
# and punctuation are, because auto-sorted uploads are filed under the game's name
# ("Zenless Zone Zero"), and rejecting those would silently drop the upload back
# into the default folder.
_INVALID_FOLDER_CHARS = re.compile(r"[/\\\x00-\x1F\x7F]")
# Any run of dots and whitespace at the start, Unicode spaces included (\s matches
# what str.strip() removes).
_LEADING_DOTS_AND_SPACE = re.compile(r"^[\s.]+")


def sanitize_upload_folder(name):
    """Reduce a user-supplied upload folder to a safe single-level directory name.

    Returns the cleaned name, or None when nothing usable is left and the caller
    should fall back to the configured default folder.
    """
    folder = _INVALID_FOLDER_CHARS.sub('-', name or '')
    # Leading dots would both escape the media root ("..") and hide the folder from
    # the upload folder listing, which skips dotfiles. Dots and whitespace go in one
    # pass: stripping the dots and then the whitespace turned ". .." into "..".
    folder = _LEADING_DOTS_AND_SPACE.sub('', folder).strip()
    if not folder or folder.startswith('.'):
        return None
    return folder


def resolve_upload_directory(root, folder):
    """The directory an upload into `folder` is saved in, under the media root, or
    None when it would be anywhere else.

    Every upload route builds its directory here, whether the folder came from the
    client (through sanitize_upload_folder) or from the configured default, so a
    gap in either can never put a file outside the library.
    """
    resolved = resolve_media_subfolder(root, folder)
    return resolved[0] if resolved else None


def requested_upload_folder(default, allowed=True):
    """The folder an upload goes in: the one its form names when choosing is
    allowed and the name is usable (see sanitize_upload_folder), otherwise default."""
    if allowed:
        requested = sanitize_upload_folder(request.form.get('folder'))
        if requested:
            return requested
    return default


def with_default_folder(folders, default_folder):
    """folders, for an upload form's folder picker, with the default upload folder
    among them in order: it is offered before anything has been put in it."""
    if default_folder and default_folder not in folders:
        folders.append(default_folder)
        folders.sort()
    return folders


def resolve_media_subfolder(root, folder):
    """Join a client-supplied folder onto a media root without letting it escape.

    The move endpoints accept nested folders, so the single-level
    sanitize_upload_folder() above is too strict for them; what has to hold is only
    that the result stays inside the root. Both ways out need closing: pathlib's `/`
    operator discards the root entirely when the right-hand side is absolute
    ("/etc"), and a relative "../" walks out of it just as effectively.

    The comparison is deliberately lexical. Resolving symlinks would also reject a
    folder the operator symlinked into their media directory, which is a supported
    way to lay a library out, and nothing reachable over the API can create a
    symlink inside the root for an attacker to aim at.

    Returns (absolute_path, folder_relative_to_root) with the folder normalised, or
    None when it escapes the root.
    """
    if folder is None:
        return None
    root_str = os.path.normpath(str(root))
    candidate = os.path.normpath(os.path.join(root_str, str(folder)))
    if candidate != root_str and not candidate.startswith(root_str + os.sep):
        return None
    relative = os.path.relpath(candidate, root_str)
    if TRASH_DIR in Path(relative).parts:
        # Only trash.py puts anything there.
        return None
    return Path(candidate), ('' if relative == '.' else Path(relative).as_posix())


# A media folder can't be judged from the disk alone. With S3 storage on, a video's
# or image's file moves to the bucket and leaves nothing at its path, yet its record
# still holds the path and its folder still holds the record. The helpers below ask
# the database as well as the disk.

def _media_model(media_type):
    return Video if media_type == 'video' else Image


def media_path_taken(media_type, root, rel_path):
    """Whether rel_path, relative to the media root, is unavailable for a new file:
    something is on disk there, or a record already has that path.

    A second file at a path whose first file is in the bucket would be taken for
    the first by every later move, delete and offload of it."""
    if os.path.lexists(os.path.join(str(root), rel_path)):
        return True
    model = _media_model(media_type)
    return db.session.query(model.id).filter(model.path == rel_path).first() is not None


def unique_media_path(media_type, root, directory, filename):
    """An absolute path in directory for a new file called filename: that name
    when it is free (see media_path_taken), otherwise the name with a random
    suffix before its extension."""
    stem, dot, ext = filename.rpartition('.')
    if not dot:
        stem, ext = filename, ''
    candidate = os.path.join(str(directory), filename)
    while media_path_taken(media_type, root, os.path.relpath(candidate, str(root))):
        uid = ''.join(secrets.choice('abcdefghijklmnopqrstuvwxyz0123456789') for _ in range(6))
        candidate = os.path.join(str(directory), f"{stem}-{uid}.{ext}" if dot else f"{stem}-{uid}")
    return candidate


def folder_has_media(media_type, folder):
    """Whether any available video (or image) lives in folder or below it,
    including those whose files are in the bucket."""
    model = _media_model(media_type)
    folder = folder.strip('/')
    return db.session.query(model.id).filter(
        model.available.is_(True),
        model.path.startswith(f"{folder}/", autoescape=True),
    ).first() is not None


def media_folder_names(media_type, root):
    """The top-level folders of a media directory, sorted: the directories on disk,
    and the folders available records live in. A folder can be missing from disk
    while it still holds media in the bucket, for instance when something on the
    host prunes empty directories."""
    names = set()
    try:
        for entry in os.scandir(root):
            if entry.is_dir() and not entry.name.startswith('.'):
                names.add(entry.name)
    except OSError:
        pass
    model = _media_model(media_type)
    for (path,) in db.session.query(model.path).filter(model.available.is_(True), model.path.contains('/')):
        top = path.split('/', 1)[0]
        if top and not top.startswith('.'):
            names.add(top)
    return sorted(names)


def ensure_media_folder(media_type, folder_path, folder):
    """Whether a folder (from resolve_media_subfolder) can take files. A folder
    missing from disk that records still live in is made again; any other missing
    folder is refused, as before."""
    if folder_path.is_dir():
        return True
    if not folder or not folder_has_media(media_type, folder):
        return False
    try:
        folder_path.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        logger.warning(f"Could not recreate folder {folder_path}: {e}")
        return False
    logger.info(f"Recreated folder {folder_path}, which still holds media in the database")
    return True


def get_or_create_media_folder(dirname, media_type):
    folder = MediaFolder.query.filter_by(path=dirname, media_type=media_type).first()
    if folder:
        return folder
    now = datetime.utcnow()
    folder = MediaFolder(path=dirname, media_type=media_type, private=True, created_at=now, updated_at=now)
    db.session.add(folder)
    db.session.flush()
    return folder


class MoveRefused(Exception):
    """A move that can't be made, with a message fit to show the person who asked."""

    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def move_image_file(img, image_root, target_folder_path, target_folder, processed_path):
    """Move one image into an existing folder under the image directory.

    target_folder_path and target_folder come from resolve_media_subfolder(). The file
    moves, its image_links symlink follows it, and the row's path and folder change to
    match. A game rule on the target folder links the image to that game, as a scan of
    that folder would. Raises MoveRefused when the image is already there or the name
    is taken; the caller commits.
    """
    old_file_path = Path(image_root) / img.path
    filename = Path(img.path).name
    new_path = f"{target_folder}/{filename}" if target_folder else filename
    new_file_path = target_folder_path / filename

    if old_file_path.resolve() == new_file_path.resolve():
        raise MoveRefused('Already in that folder.')
    if media_path_taken('image', image_root, new_path):
        raise MoveRefused(f"A file named '{filename}' already exists in '{target_folder}'.", status=409)

    from .. import remote_storage
    remote_storage.move_original(old_file_path, new_file_path, 'image', img.image_id)

    link_path = Path(processed_path) / 'image_links' / f"{img.image_id}{img.extension}"
    if link_path.exists() or link_path.is_symlink():
        link_path.unlink()
    os.symlink(new_file_path.absolute(), link_path)

    img.path = new_path
    img.folder_id = get_or_create_media_folder(target_folder.split('/')[0], "image").id if target_folder else None

    folder_rule = folder_rules.rule_for(ImageFolderRule, new_path)
    if folder_rule:
        existing_link = ImageGameLink.query.filter_by(image_id=img.image_id).first()
        if existing_link:
            existing_link.game_id = folder_rule.game_id
        else:
            db.session.add(ImageGameLink(image_id=img.image_id, game_id=folder_rule.game_id, created_at=datetime.utcnow()))


def remove_derived_dir(derived_path, attempts=4, delay=0.25):
    """Remove a derived/<id> directory, tolerating jobs that are still writing into it.

    Poster generation and ffmpeg transcodes create files under derived/<id> while a
    delete is in flight, so a plain rmtree can lose the race between its final rmdir
    and a file created just after the directory was listed, failing with ENOTEMPTY.
    Retry a few times, then move the tree aside so the original path is freed either
    way. Anything left behind is reported by the orphaned-derived cleanup in the
    admin file manager.

    Returns None on success, or an error string when the directory could not be
    removed or moved aside.
    """
    if not derived_path.exists():
        return None

    last_error = None
    for attempt in range(attempts):
        try:
            shutil.rmtree(derived_path)
            return None
        except OSError as e:
            last_error = e
            if attempt < attempts - 1:
                time.sleep(delay)

    staged_path = derived_path.with_name(f"{derived_path.name}.deleting-{secrets.token_hex(4)}")
    try:
        derived_path.rename(staged_path)
    except OSError as e:
        return f"derived directory {derived_path}: {last_error or e}"

    shutil.rmtree(staged_path, ignore_errors=True)
    if staged_path.exists():
        logger.warning(
            f"Derived directory {derived_path} was still being written to ({last_error}); "
            f"moved it to {staged_path}, which can be removed via the orphaned derived cleanup"
        )
    return None


def delete_video_files(video_id, file_path, link_path, derived_path, media_type='video'):
    """Remove every on-disk artifact for a video, or for an image (media_type).

    Only trash.purge calls this: deleting goes through trash.delete.

    Each target is deleted independently so that a failure on one - most often the
    derived directory, which background jobs may still be writing into - does not
    skip the others. Returns a list of error strings (empty when everything was
    removed).
    """
    errors = []

    try:
        if file_path.exists():
            from .. import remote_storage
            if remote_storage.is_own_original(media_type, video_id, file_path):
                file_path.unlink()
                logger.info(f"Deleted {media_type} file: {file_path}")
            else:
                logger.warning(f"Left {file_path} in place: it is another {media_type}'s file, not {video_id}'s")
    except OSError as e:
        errors.append(f"{media_type} file {file_path}: {e}")

    try:
        if link_path.exists() or link_path.is_symlink():
            link_path.unlink()
            logger.info(f"Deleted link file: {link_path}")
    except OSError as e:
        errors.append(f"link file {link_path}: {e}")

    had_derived = derived_path.exists()
    derived_error = remove_derived_dir(derived_path)
    if derived_error:
        errors.append(derived_error)
    elif had_derived:
        logger.info(f"Deleted derived directory: {derived_path}")

    if media_type == 'video':
        # The editor's files, which are kept beside derived/ rather than in it.
        from .. import editor_files
        editor_files.remove_video(derived_path.parent.parent, video_id)
        from .. import audio_tracks
        audio_tracks.remove_video(derived_path.parent.parent, video_id)

        try:
            # Its live-transcoded segments, and any running ffmpeg making more.
            from .. import live_transcode
            live_transcode.purge_video(video_id)
        except Exception as e:
            errors.append(f"live transcodes: {e}")

    for error in errors:
        logger.error(f"Error deleting files for {media_type} {video_id}: {error}")
    return errors


def cancel_pending_transcode_jobs(video_id):
    """Drop any queued transcode job for a video that is being deleted.

    A job left in the queue would start ffmpeg for a video that no longer exists,
    recreating the derived directory we just removed. Left uncommitted so it lands
    with the caller's own delete transaction.
    """
    removed = TranscodeJob.query.filter(
        TranscodeJob.video_id == video_id,
        TranscodeJob.status == 'pending',
    ).delete(synchronize_session=False)
    if removed:
        logger.info(f"Clearing {removed} queued transcode job(s) for deleted video {video_id}")


def delete_response(row):
    """Delete a video or image for the signed-in user (trash.delete), as the response:
    whether it went to the trash, and for how many days."""
    from flask_login import current_user
    from .. import trash
    try:
        trashed = trash.delete(row, by=current_user)
    except trash.TrashError as e:
        return Response(status=500, response=str(e))
    return jsonify({'trashed': trashed, 'retention_days': trash.retention_days() if trashed else 0})


def delete_all(videos):
    """Delete these videos for the signed-in user. A Response when one couldn't be, with
    those before it already deleted, else None."""
    from flask_login import current_user
    from .. import trash
    for video in videos:
        try:
            trash.delete(video, by=current_user)
        except trash.TrashError as e:
            return Response(status=500, response=str(e))
    return None


def refuse_unless_can_delete_all(videos, owner_label):
    """A 403 if the current user may not delete every one of these videos, else None.

    Deleting a tag or game together with its videos deletes each video, so it is
    held to the same per-video rule as DELETE /api/video/delete/<id>:
    manage_tags and manage_games let a user put anyone's clips under a tag or
    game, and must not double as a way to delete them. Callers check before
    removing anything, so a refusal leaves the library as it was.
    """
    from flask_login import current_user

    blocked = [v for v in videos if not current_user.can_modify(v, 'delete')]
    if not blocked:
        return None
    logger.warning(
        f"Refused to delete {owner_label} with its videos for user {current_user.id}: "
        f"{len(blocked)} of {len(videos)} video(s) are not theirs to delete"
    )
    noun = 'video' if len(blocked) == 1 else 'videos'
    return Response(
        status=403,
        response=(
            f"{len(blocked)} {noun} in this {owner_label} can't be deleted by you. "
            f"Nothing was deleted. You can delete the {owner_label} and keep its videos."
        ),
    )


def add_cache_headers(response, cache_key, max_age=604800):
    """Add cache headers for static assets (default: 7 days)."""
    response.headers['Cache-Control'] = f'public, max-age={max_age}, must-revalidate'
    response.headers['ETag'] = f'"{cache_key}"'
    return response


def add_poster_cache_headers(response, etag):
    """Add cache headers for poster images: always revalidate so custom/generated switches are picked up."""
    response.headers['Cache-Control'] = 'no-cache, must-revalidate'
    response.headers['ETag'] = f'"{etag}"'
    return response


def config_file_path():
    """Where the settings are kept: config.json in the data directory."""
    return current_app.config['PATHS']['data'] / 'config.json'


def load_config():
    """config.json with the values the locking environment variables hold applied
    (see env_settings.py): the settings as the app runs with them.

    Raises what open() and json.load() raise, so each caller keeps its own answer
    to a file that is missing or damaged.
    """
    return env_settings.read_config(config_file_path())


def get_steamgriddb_api_key():
    """
    The SteamGridDB API key: STEAMGRIDDB_API_KEY when it is set (it locks the
    setting, see env_settings.py), otherwise the one saved in Settings.
    """
    try:
        api_key = load_config().get('integrations', {}).get('steamgriddb_api_key', '')
        if api_key:
            return api_key
    except Exception:
        pass

    # No config.json yet, or one that can't be read.
    return os.environ.get('STEAMGRIDDB_API_KEY', '').strip()


def public_game_tagging_enabled():
    """Whether "Allow Public Game Tagging" is on in config.json."""
    try:
        config = load_config()
    except (OSError, ValueError):
        return False
    return bool(config.get('app_config', {}).get('allow_public_game_tag', False))


def home_feed_own_uploads_only(feed):
    """Whether this list request is the Home feed narrowed to the requester's uploads.

    The Home page asks for feed=home; when "Home Shows Only Your Own Uploads" is
    on in config.json, the server answers with the signed-in user's uploads only.
    Media without an uploader (public uploads, cleared owners) belongs to nobody,
    so it drops out too. Other pages never send the parameter and stay unchanged.

    An account that cannot upload has no uploads of its own to show, so it keeps
    the normal feed rather than an empty Home it can never fill.
    """
    from flask_login import current_user
    from .. import permissions as P

    if feed != 'home' or not current_user.is_authenticated or not current_user.can(P.UPLOAD):
        return False
    try:
        config = load_config()
    except (OSError, ValueError):
        return False
    ui_config = config.get('ui_config') if isinstance(config, dict) else None
    if not isinstance(ui_config, dict):
        return False
    return ui_config.get('home_own_uploads_only') is True


def login_required_unless_public_game_tag(func):
    """
    Decorator that requires login unless public game tagging is enabled in config.

    It only decides who may reach the route. What the caller may then change is
    up to video_game_link_access.
    """
    from flask_login import current_user

    @wraps(func)
    def decorated_view(*args, **kwargs):
        if not current_user.is_authenticated and not public_game_tagging_enabled():
            return current_app.login_manager.unauthorized()
        return func(*args, **kwargs)
    return decorated_view


def video_game_link_access(video):
    """How far the current visitor may change which game a video is linked to.

    'full'   - link, relink or unlink: manage_games, or edit rights on the video.
    'public' - only give a game to a video that has none yet. This is all that
               "Allow Public Game Tagging" grants to everyone else, signed in or
               not, so a visitor can fill in a missing game but cannot overwrite
               or remove the one its owner chose.
    None     - nothing.
    """
    from flask_login import current_user
    from .. import permissions as P

    if current_user.is_authenticated and (
        current_user.can(P.MANAGE_GAMES) or current_user.can_modify(video, 'edit')
    ):
        return 'full'
    if public_game_tagging_enabled():
        return 'public'
    return None


def get_video_path(id, subid=None, quality=None):
    """The file to serve for a video.

    quality None is the uncut original, which only the crop editor and the code that
    makes the derived files should get. Any other quality is something a viewer plays,
    and the crop stands in for the original wherever there is one: the SDR copy and the
    transcodes are made from it, so one that is missing falls back to the crop before
    the uncut file. Falling straight back to the original handed out what the owner had
    cut, for example while a new crop's transcodes were still being made.
    """
    video = Video.query.filter_by(video_id=id).first()
    if not video:
        raise Exception(f"No video found for {id}")
    paths = current_app.config['PATHS']
    derived_dir = paths["processed"] / "derived" / id

    if quality in ('sdr', '480p', '720p', '1080p'):
        derived_path = derived_dir / f"{id}-{quality}.mp4"
        if derived_path.exists():
            return str(derived_path)
        logger.warning(f"Requested {quality} version of video {id} not found, falling back")
        quality = 'cropped'

    # A video with no crop has no file here, and plays the original.
    if quality == 'cropped':
        cropped_path = derived_dir / f"{id}-cropped.mp4"
        if cropped_path.exists():
            return str(cropped_path)

    subid_suffix = f"-{subid}" if subid else ""
    ext = ".mp4" if subid else video.extension
    video_path = paths["processed"] / "video_links" / f"{id}{subid_suffix}{ext}"
    return str(video_path)


def viewer_sees_private():
    """Whether the current requester may see private media in listings.

    This governs *discovery* — feeds, folder and tag listings, game pages, and
    profiles. Direct access by id is deliberately not gated on it: "private" in
    Fireshare means link-only, so anyone holding a share link can still open that
    one item. Without the view_private permission a signed-in account simply sees
    the same listings an anonymous visitor does.
    """
    from flask_login import current_user
    from .. import permissions as P

    return current_user.is_authenticated and current_user.can(P.VIEW_PRIVATE)


def lists_chat_only():
    """Whether this request's lists hold what was sent to a room only (chat_only):
    Hearth's do for whoever may use the rooms, and the website's don't, whoever asks."""
    from flask_login import current_user
    from .. import permissions as P

    return g.get('app_session') is not None and current_user.is_authenticated and current_user.can(P.USE_ROOMS)


def in_library(*infos):
    """The filters that keep a list to the library, for each of infos (VideoInfo or
    ImageInfo) that its query has. Like viewer_sees_private, for lists only."""
    return () if lists_chat_only() else tuple(info.chat_only.isnot(True) for info in infos)


def is_listed(info):
    """in_library, for one row's info."""
    return lists_chat_only() or info is None or not info.chat_only


def wants_chat_only():
    """Whether the upload in this request asked to be kept to the room it is sent to."""
    from flask_login import current_user

    return current_user.is_authenticated and request.form.get('chat_only', '').strip().lower() in ('1', 'true')


def wants_private():
    """Whether the video or image starts out private, for an upload that says so. None leaves
    it to the server's own setting, as an upload that says nothing always did, and so does a
    visitor's. Showing it to everyone takes the right to change one's uploads, as it does
    after the upload."""
    from flask_login import current_user
    from .. import permissions as P

    if not current_user.is_authenticated:
        return None
    wanted = {'true': True, 'false': False}.get((request.form.get('private') or '').strip().lower())
    if wanted is False and not (current_user.can(P.EDIT_OWN) or current_user.can(P.EDIT_ANY)):
        return None
    return wanted


def put_in_library(item, user):
    """Someone uploaded to the library what is there already, sent to a room only. If it is
    theirs to edit it joins the library, or they would be told it is there and not find it."""
    if item.info is None or not item.info.chat_only or not user.is_authenticated or not user.can_modify(item, 'edit'):
        return
    item.info.chat_only = False
    db.session.commit()
    if isinstance(item, Video):
        post_held_webhooks([item.video_id])


# ---------------------------------------------------------------------------
# Per-item extras for list responses, fetched for the whole list at once
# ---------------------------------------------------------------------------
# The list endpoints used to ask for each item's view count, tags and game one item
# at a time: four queries or more per video, 8,000 for a 2,000-video library on
# every page load. These take every id in the list and answer in a query or two.

_IN_CHUNK = 900  # below the 999 host parameters older SQLite builds allow


def _id_chunks(ids):
    ids = list(dict.fromkeys(i for i in ids if i is not None))
    for start in range(0, len(ids), _IN_CHUNK):
        yield ids[start:start + _IN_CHUNK]


def _view_counts(id_column, ids):
    from sqlalchemy import func
    counts = {}
    for chunk in _id_chunks(ids):
        counts.update(db.session.query(id_column, func.count())
                      .filter(id_column.in_(chunk))
                      .group_by(id_column).all())
    return counts


def _tags_by_id(link_model, id_column, ids):
    from ..models import CustomTag
    tags = {}
    for chunk in _id_chunks(ids):
        rows = (db.session.query(id_column, CustomTag)
                .join(CustomTag, CustomTag.id == link_model.tag_id)
                .filter(id_column.in_(chunk))
                # Tag id order, as the per-item query returned them off the
                # (media id, tag id) unique index.
                .order_by(id_column, link_model.tag_id).all())
        for media_id, tag in rows:
            tags.setdefault(media_id, []).append(tag.json())
    return tags


def video_view_counts(video_ids):
    """{video id: view count}; a video nobody has viewed is left out."""
    from ..models import VideoView
    return _view_counts(VideoView.video_id, video_ids)


def image_view_counts(image_ids):
    """{image id: view count}; an image nobody has viewed is left out."""
    from ..models import ImageView
    return _view_counts(ImageView.image_id, image_ids)


def video_tags(video_ids):
    """{video id: [tag json]}; a video without tags is left out."""
    from ..models import VideoTagLink
    return _tags_by_id(VideoTagLink, VideoTagLink.video_id, video_ids)


def image_tags(image_ids):
    """{image id: [tag json]}; an image without tags is left out."""
    from ..models import ImageTagLink
    return _tags_by_id(ImageTagLink, ImageTagLink.image_id, image_ids)


def video_games(video_ids):
    """{video id: {"game_id", "game_name", "game"}}, for a listed video's json; all are None
    for a video with no game. "game" is as GET /api/videos/<id>/game has it, so that a page
    of cards doesn't ask for each."""
    from ..models import GameMetadata, VideoGameLink
    from .game import game_json_with_assets
    games, found = {}, {}
    for chunk in _id_chunks(video_ids):
        rows = (db.session.query(VideoGameLink.video_id, GameMetadata)
                .join(GameMetadata, GameMetadata.id == VideoGameLink.game_id)
                .filter(VideoGameLink.video_id.in_(chunk))
                .order_by(VideoGameLink.id).all())
        for video_id, game in rows:
            if game.id not in found:
                found[game.id] = game_json_with_assets(game)
            games.setdefault(video_id, {"game_id": game.id, "game_name": game.name, "game": found[game.id]})
    none = {"game_id": None, "game_name": None, "game": None}
    return {video_id: games.get(video_id, none) for video_id in video_ids}


def image_games(image_ids):
    """{image id: game json or None} for each image's first game link, the one
    ImageGameLink.query.filter_by(image_id=...).first() found; an image with no
    link is left out."""
    from ..models import GameMetadata
    games = {}
    for chunk in _id_chunks(image_ids):
        rows = (db.session.query(ImageGameLink.image_id, GameMetadata)
                .outerjoin(GameMetadata, GameMetadata.id == ImageGameLink.game_id)
                .filter(ImageGameLink.image_id.in_(chunk))
                .order_by(ImageGameLink.image_id, ImageGameLink.game_id).all())
        for image_id, game in rows:
            if image_id not in games:
                games[image_id] = game.json() if game else None
    return games


def public_base_url():
    """The scheme and host a share page's links start with, for the Open Graph tags
    Discord and other apps read to build a preview. They have to be absolute: an app
    fetching the page can't resolve /_content/... against it. DOMAIN when it is set;
    otherwise the address the page was asked for, which is the one being shared,
    with the scheme a reverse proxy in front reports (it ends TLS, so the request
    reaching Fireshare itself is plain http)."""
    domain = current_app.config.get('DOMAIN')
    if domain:
        return f"https://{domain}"
    proto = (request.headers.get('X-Forwarded-Proto') or request.scheme).split(',')[0].strip().lower()
    if proto not in ('http', 'https'):
        proto = 'https'
    host = (request.headers.get('X-Forwarded-Host') or request.host).split(',')[0].strip()
    return f"{proto}://{host}"


# The type of a file as an app previewing a share link is told it, by extension.
VIDEO_MIME_TYPES = {'.mp4': 'video/mp4', '.m4v': 'video/mp4', '.webm': 'video/webm',
                    '.mov': 'video/quicktime', '.mkv': 'video/x-matroska'}


# What a Discord embed plays. Anything else (HEVC above all) shows the poster only.
EMBEDDABLE_CODECS = ('h264', 'vp8', 'vp9')


def _video_codec(vi):
    """The codec of a video's first video stream, from the probe sync-metadata keeps,
    or None when it hasn't been probed."""
    if not vi or not vi.info:
        return None
    try:
        streams = json.loads(vi.info)
    except (TypeError, ValueError):
        return None
    for stream in streams if isinstance(streams, list) else []:
        if isinstance(stream, dict) and stream.get('codec_type') == 'video':
            return (stream.get('codec_name') or '').lower() or None
    return None


def share_video_source(video):
    """(path, MIME type, width, height) of the file a video's share card points to.

    The file the page plays (the crop, else the original) when an embed can play it:
    an H.264 or VP8/9 MP4 or WebM that isn't HDR. Discord can't play an HEVC or HDR
    original, nor a QuickTime or Matroska one, so for those it is the largest H.264 transcode made, if
    any. Width and height are None when they aren't known."""
    vi = video.info
    vid = video.video_id
    width, height = vi.played_size if vi else (None, None)
    container = '.mp4' if vi and vi.has_crop else video.extension.lower()
    # The crop is re-encoded as H.264; the original keeps the codec it was recorded in.
    codec = 'h264' if vi and vi.has_crop else _video_codec(vi)
    if vi and (vi.is_hdr or container not in ('.mp4', '.m4v', '.webm') or codec not in (None, *EMBEDDABLE_CODECS)):
        for h in (1080, 720, 480):
            if getattr(vi, f'has_{h}p', False):
                scaled_w = round(width * h / height / 2) * 2 if width and height else None
                return f"/_content/derived/{vid}/{vid}-{h}p.mp4", 'video/mp4', scaled_w, h
    mime = 'video/mp4' if vi and vi.has_crop else VIDEO_MIME_TYPES.get(video.extension.lower(), 'video/mp4')
    return f"/_content/video/{vid}{video.extension}", mime, width, height
