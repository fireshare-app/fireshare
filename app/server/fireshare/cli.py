#!/usr/bin/env python3
import os
import json
import signal
import sys
import click
from datetime import datetime
from contextlib import nullcontext
from flask import current_app, has_app_context, request
from fireshare import access, create_app, db, util, logger, permissions, remote_storage, trash, upload_claims
from fireshare import env_settings, folder_rules, processed_repair, video_hashes
from fireshare.models import User, Video, VideoInfo, FolderRule, VideoGameLink, VideoTagLink, Image, ImageInfo, ImageGameLink, ImageTagLink, ImageFolderRule, MediaFolder, Collection, LiveBroadcast
from werkzeug.security import generate_password_hash
from pathlib import Path
from sqlalchemy import func
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import InvalidRequestError
import time
import requests
import re

from .constants import SUPPORTED_FILE_EXTENSIONS, auto_transcode_default
from .transcode_qualities import enabled_heights
from .webhook_post import post_webhook
from .jsonfile import write_json_atomic

def _write_json_file(path, data):
    """Replace a JSON file in the data directory in one step. A reader sees the old
    contents or the new, never a half-written file, which it would take for an empty
    one and then write back with nothing but its own entry."""
    path.parent.mkdir(parents=True, exist_ok=True)
    write_json_atomic(path, data)

# The game suggestions and corrupt video files are read, changed and written back
# by every scan-video, and each finished upload runs one of its own. Two that did so
# at the same moment both read the file before either wrote, so the second write
# dropped the first one's entry. These locks make the read-change-write one step.
def _suggestions_lock():
    return util.data_file_lock('game_suggestions.json')

def _corrupt_videos_lock():
    return util.data_file_lock('corrupt_videos.json')

# Helper functions for persistent game suggestions storage
def _get_suggestions_file():
    """Get path to the suggestions JSON file"""
    from flask import current_app
    data_dir = Path(current_app.config.get('DATA_DIRECTORY', '/data'))
    return data_dir / 'game_suggestions.json'

def _load_suggestions():
    """Load suggestions from JSON file"""
    suggestions_file = _get_suggestions_file()
    if suggestions_file.exists():
        try:
            with open(suggestions_file, 'r') as f:
                return json.load(f)
        except (json.JSONDecodeError, IOError):
            return {}
    return {}

def _save_suggestions(suggestions):
    """Save suggestions to JSON file"""
    try:
        _write_json_file(_get_suggestions_file(), suggestions)
    except IOError as e:
        logger.error(f"Failed to save game suggestions: {e}")

def get_game_suggestion(video_id):
    """Get a game suggestion for a video"""
    suggestions = _load_suggestions()
    return suggestions.get(video_id)

def save_game_suggestion(video_id, suggestion):
    """Save a game suggestion for a video"""
    with _suggestions_lock():
        suggestions = _load_suggestions()
        suggestions[video_id] = suggestion
        _save_suggestions(suggestions)

def save_game_suggestions_batch(new_suggestions):
    """Save multiple game suggestions at once"""
    if not new_suggestions:
        return
    with _suggestions_lock():
        suggestions = _load_suggestions()
        suggestions.update(new_suggestions)
        _save_suggestions(suggestions)

def delete_game_suggestion(video_id):
    """Delete a game suggestion for a video"""
    with _suggestions_lock():
        suggestions = _load_suggestions()
        if video_id in suggestions:
            del suggestions[video_id]
            _save_suggestions(suggestions)
            return True
    return False

# Helper functions for persistent corrupt video tracking
def _get_corrupt_videos_file():
    """Get path to the corrupt videos JSON file"""
    from flask import current_app
    data_dir = Path(current_app.config.get('DATA_DIRECTORY', '/data'))
    return data_dir / 'corrupt_videos.json'

def _load_corrupt_videos():
    """Load corrupt videos list from JSON file"""
    corrupt_file = _get_corrupt_videos_file()
    if corrupt_file.exists():
        try:
            with open(corrupt_file, 'r') as f:
                return json.load(f)
        except (json.JSONDecodeError, IOError):
            return []
    return []

def _save_corrupt_videos(corrupt_list):
    """Save corrupt videos list to JSON file"""
    try:
        _write_json_file(_get_corrupt_videos_file(), corrupt_list)
    except IOError as e:
        logger.error(f"Failed to save corrupt videos list: {e}")

def is_video_corrupt(video_id):
    """Check if a video is marked as corrupt"""
    corrupt_list = _load_corrupt_videos()
    return video_id in corrupt_list

def mark_video_corrupt(video_id):
    """Mark a video as corrupt"""
    with _corrupt_videos_lock():
        corrupt_list = _load_corrupt_videos()
        if video_id not in corrupt_list:
            corrupt_list.append(video_id)
            _save_corrupt_videos(corrupt_list)
            logger.info(f"Marked video {video_id} as corrupt")

def clear_video_corrupt(video_id):
    """Clear the corrupt status for a video"""
    with _corrupt_videos_lock():
        corrupt_list = _load_corrupt_videos()
        if video_id in corrupt_list:
            corrupt_list.remove(video_id)
            _save_corrupt_videos(corrupt_list)
            logger.info(f"Cleared corrupt status for video {video_id}")
            return True
    return False

def get_all_corrupt_videos():
    """Get list of all corrupt video IDs"""
    return _load_corrupt_videos()

def clear_all_corrupt_videos():
    """Clear all corrupt video statuses"""
    with _corrupt_videos_lock():
        count = len(_load_corrupt_videos())
        _save_corrupt_videos([])
    logger.info(f"Cleared corrupt status for {count} video(s)")
    return count

def send_discord_webhook(webhook_url=None, video_url=None):
    payload = {
        "content": video_url,
        "username": "Fireshare",
        "avatar_url": "https://github.com/fireshare-app/fireshare/raw/develop/app/client/src/assets/logo_square.png",
    }
    try:
        response = post_webhook(webhook_url, json=payload, timeout=15)
        response.raise_for_status()
        print("Webhook sent successfully.")
        return {"status": "success", "message": "Webhook sent successfully."} 
    except requests.exceptions.RequestException as e:
        print(f"Failed to send webhook: {e}")
        return {"status": "error", "message": str(e)}

def send_generic_webhook(webhook_url, video_url=None, custom_payload=None):
    payload = custom_payload if custom_payload is not None else {}
    if not payload and video_url:
        payload["content"] = video_url
    try:
        response = post_webhook(webhook_url, json=payload, timeout=15)
        response.raise_for_status()
        return {"status": "success", "code": response.status_code}  
    except requests.exceptions.RequestException as e:
        return {"status": "error", "message": str(e)}

def get_public_watch_url(video_id, config, host):
    shareable_link_domain = config.get("ui_config", {}).get("shareable_link_domain", "")
    if shareable_link_domain:
        if not shareable_link_domain.startswith("https://") and not shareable_link_domain.startswith("http://"):
            shareable_link_domain = f"https://{shareable_link_domain}"
        return f"{shareable_link_domain}/w/{video_id}"
    elif host:
        if not host.startswith("https://") and not host.startswith("http://"):
            host = f"https://{host}"
        return f"{host}/w/{video_id}"
    else:
        return print("--Unable to post to Discord--\nPlease check that your DOMAIN env variable is set correctly or that you have a shareable link domain set in your Admin settings.")

def _read_config():
    return env_settings.read_config(current_app.config['PATHS']['data'] / 'config.json')

def _has_webhook(config):
    integrations = config.get("integrations", {})
    return bool(integrations.get("discord_webhook_url") or integrations.get("generic_webhook_url"))

def _webhooks_wait_for_transcodes(config):
    """Whether new-video webhooks are held until the video's transcodes are made.

    Only when transcodes are actually coming: with transcoding or automatic
    transcoding off there is nothing to wait for, and the webhooks go out at once.
    """
    return bool(
        config.get("integrations", {}).get("webhook_wait_for_transcodes", False)
        and current_app.config.get('ENABLE_TRANSCODING')
        and config.get("transcoding", {}).get("auto_transcode", auto_transcode_default())
    )

_WEBHOOK_PLACEHOLDER = re.compile(r"\[\[(\w+)\]\]")

# What the Test Webhook button fills the placeholders with, one per placeholder
# that _generic_webhook_values fills for a real video.
GENERIC_WEBHOOK_SAMPLE_VALUES = {
    "video_url": "https://fireshare.test.worked",
    "video_title": "Fireshare Test Video",
    "video_description": "A test notification from Fireshare",
    "uploader_name": "Fireshare",
    "game_name": "Test Game",
    "tags": "Test, Fireshare",
}

def fill_webhook_placeholders(payload, values):
    """Substitute the [[placeholders]] in a generic webhook payload with values.

    Done on the payload's JSON text so a placeholder can sit anywhere in a string.
    Each value is JSON-escaped first, so a title with quotes or backslashes can't
    break the payload, and all are substituted in one pass, so a value that itself
    contains [[...]] is left as it is. Unknown placeholders are kept.
    """
    escaped = {name: json.dumps(str(value))[1:-1] for name, value in values.items()}
    payload_str = json.dumps(payload or {})
    payload_str = _WEBHOOK_PLACEHOLDER.sub(lambda m: escaped.get(m.group(1), m.group(0)), payload_str)
    return json.loads(payload_str)

def _generic_webhook_values(video_id, video_url):
    """The generic webhook placeholder values for a video, "" for any it lacks."""
    video = Video.query.filter_by(video_id=video_id).first()
    info = video.info if video else None
    games = [link.game.name for link in
             VideoGameLink.query.filter_by(video_id=video_id).order_by(VideoGameLink.id).all() if link.game]
    tags = [link.tag.name for link in
            VideoTagLink.query.filter_by(video_id=video_id).order_by(VideoTagLink.id).all() if link.tag]
    return {
        "video_url": video_url or "",
        "video_title": (info.title if info else None) or "",
        "video_description": (info.description if info else None) or "",
        "uploader_name": video.uploader.name if video and video.uploader else "",
        "game_name": ", ".join(games),
        "tags": ", ".join(tags),
    }

def _post_new_video_webhooks(video_id, config, domain):
    integrations = config.get("integrations", {})
    discord_webhook_url = integrations.get("discord_webhook_url")
    generic_webhook_url = integrations.get("generic_webhook_url")
    video_url = get_public_watch_url(video_id, config, domain)
    if discord_webhook_url:
        logger.info(f"Posting to Discord webhook for {video_id}")
        send_discord_webhook(webhook_url=discord_webhook_url, video_url=video_url)
    if generic_webhook_url:
        logger.info(f"Posting to Generic webhook for {video_id}")
        final_payload = fill_webhook_placeholders(
            integrations.get("generic_webhook_payload"),
            _generic_webhook_values(video_id, video_url),
        )
        send_generic_webhook(
            webhook_url=generic_webhook_url,
            video_url=video_url,
            custom_payload=final_payload
        )

def _notify_new_video(video_id, config):
    """Post a newly added video to the webhooks, or hold them until it is due.

    A private video is held until it is made public: the webhooks would hand its
    link to everyone they reach. "Announce private videos" turns that off for
    instances that share link-only videos through their webhooks. One sent to a room
    in Hearth only is held until it is put in the library. With the wait
    for transcodes on, a video is also held until the transcode run is done with
    it. Whichever comes last posts it.
    """
    if not _has_webhook(config):
        return
    info = VideoInfo.query.filter_by(video_id=video_id).first()
    if info is None:
        return
    wait = _webhooks_wait_for_transcodes(config)
    held_private = info.private is not False and not _webhooks_announce_private(config)
    held_for = [reason for reason, applies in
                (("it is made public", held_private), ("it is put in the library", info.chat_only),
                 ("its transcodes are made", wait))
                if applies]
    if held_for:
        logger.info(f"Holding webhooks for {video_id} until {' and '.join(held_for)}")
    VideoInfo.query.filter_by(video_id=video_id).update(
        {"webhook_pending": True, "webhook_awaiting_transcodes": wait}, synchronize_session=False)
    db.session.commit()
    # Posted through the claim even when nothing holds it, so a video made public
    # while it was being added is posted once, here or by the request that did it.
    _post_pending_webhooks({video_id})

def _webhooks_announce_private(config):
    """Whether private (link-only) videos are announced like public ones, rather
    than held until they are made public. Off by default: an announcement hands the
    video's link to everyone the webhook reaches."""
    return bool(config.get("integrations", {}).get("webhook_announce_private", False))

def _webhooks_due(config):
    """The held videos whose webhooks can go out: done waiting for transcodes, in the
    library, and public unless private videos are announced too."""
    due = [
        VideoInfo.webhook_pending.is_(True),
        VideoInfo.webhook_awaiting_transcodes.isnot(True),
        VideoInfo.chat_only.isnot(True),
    ]
    if not _webhooks_announce_private(config):
        due.append(VideoInfo.private.is_(False))
    return tuple(due)

def _post_pending_webhooks(video_ids=None):
    """Post the held webhooks that are now due, for video_ids or for every held
    video when None. A video that is still private (unless private videos are
    announced too), or still waiting for its transcodes, stays held.

    Each one is claimed with a conditional update before posting, so two processes
    that make the same video due at once (an upload's own transcode run and a
    scheduled one, or a transcode run and the request that makes it public) post
    it only once.
    """
    # Read now rather than when the video was added: the webhooks and whether
    # private videos are announced may have changed while it waited.
    config = _read_config()
    due = _webhooks_due(config)
    pending = [row.video_id for row in db.session.query(VideoInfo.video_id).filter(*due).all()]
    if video_ids is not None:
        pending = [vid for vid in pending if vid in video_ids]
    if not pending:
        return
    domain = current_app.config['DOMAIN']
    for video_id in pending:
        claimed = (VideoInfo.query
                   .filter(VideoInfo.video_id == video_id, *due)
                   .update({"webhook_pending": False}, synchronize_session=False))
        db.session.commit()
        if claimed and _has_webhook(config):
            _post_new_video_webhooks(video_id, config, domain)

def _transcodes_done(video_ids=None):
    """The transcode run is done with video_ids, or with every video when None.

    Their held webhooks stop waiting for transcodes, and go out unless the video is
    still private and private videos are not announced.
    """
    waiting = [row.video_id for row in db.session.query(VideoInfo.video_id)
               .filter(VideoInfo.webhook_awaiting_transcodes.is_(True)).all()]
    if video_ids is not None:
        waiting = [vid for vid in waiting if vid in video_ids]
    if waiting:
        (VideoInfo.query
         .filter(VideoInfo.video_id.in_(waiting))
         .update({"webhook_awaiting_transcodes": False}, synchronize_session=False))
        db.session.commit()
    _post_pending_webhooks(video_ids)

def _unchanged_media_id(rows_at_path, st, id_attr):
    """The id hashed from this file by an earlier scan, when the row recorded at its
    path saw the same size and modified time; None when the file has to be hashed.
    Rows from before the stats were recorded, or a path with more than one matching
    row, are hashed as before."""
    matches = [r for r in rows_at_path or ()
               if r.scan_size == st.st_size and r.scan_mtime_ns == st.st_mtime_ns]
    return getattr(matches[0], id_attr) if len(matches) == 1 else None


def _lost_insert_race(model, id_attr, row):
    """Whether another scan listed the same file before this one did. Each upload
    runs a scan of its own, so two copies of one file uploaded together each found
    no row and each added one. The database orders the commits: the scan whose row
    came second gives way, so the file is listed once."""
    first = (model.query.filter(getattr(model, id_attr) == getattr(row, id_attr))
             .order_by(model.id).first())
    return first is not None and first.id != row.id


def _listed_just_now(row, path, st):
    """Whether row was made by a scheduled scan that came across this very file, just saved
    by an upload, before the upload's own scan did. A restored file's row, or that of a copy
    of it elsewhere, was made from a file saved at another time."""
    return row.path == path and row.scan_mtime_ns == st.st_mtime_ns

def _asked_of_upload(row, path, st, chat_only, private):
    """What an upload asked for its video or image, that the scheduled scan which listed it
    first couldn't know of. Nothing for one that was in the library before."""
    if not _listed_just_now(row, path, st):
        return {}
    return {**({"chat_only": True} if chat_only else {}), **({"private": private} if private is not None else {})}

def _record_scan_stats(model, row, st):
    """Remember the size and modified time of the file this row's id was hashed
    from, so the next scan can skip hashing it while it stays unchanged."""
    if row.scan_size != st.st_size or row.scan_mtime_ns != st.st_mtime_ns:
        db.session.query(model).filter_by(id=row.id).update(
            {"scan_size": st.st_size, "scan_mtime_ns": st.st_mtime_ns})


def _get_or_create_media_folder(folder_cache, dirname, media_type):
    """Get or create a MediaFolder for (dirname, media_type), using folder_cache to avoid duplicate queries/inserts."""
    key = (dirname, media_type)
    folder = folder_cache.get(key)
    if folder:
        return folder
    folder = MediaFolder.query.filter_by(path=dirname, media_type=media_type).first()
    if not folder:
        # Every finished upload runs a scan-video of its own, so two uploads into a
        # folder the library doesn't have yet can both get here. With a plain insert
        # the second failed on the (path, media_type) constraint, which aborted the
        # scan of its video. ON CONFLICT DO NOTHING lets it use the row the first made.
        now = datetime.utcnow()
        created = db.session.execute(
            sqlite_insert(MediaFolder.__table__)
            .values(path=dirname, media_type=media_type, private=True, available=True,
                    created_at=now, updated_at=now)
            .on_conflict_do_nothing()
        ).rowcount
        folder = MediaFolder.query.filter_by(path=dirname, media_type=media_type).one()
        if created:
            logger.info(f"Created MediaFolder '{dirname}' (media_type={media_type})")
        else:
            logger.info(f"MediaFolder '{dirname}' (media_type={media_type}) was just created by another scan")
    if not folder.available:
        # A folder emptied by a previous scan is marked unavailable and never
        # revived elsewhere, which would hide it again as soon as new media lands in it.
        folder.available = True
        folder.updated_at = datetime.utcnow()
        db.session.flush()
        logger.info(f"Reactivated MediaFolder '{dirname}' (media_type={media_type})")
    folder_cache[key] = folder
    return folder


def _reconcile_media_folders(media_type, model, snapshot):
    """
    Reconcile MediaFolder records after a scan.

    snapshot: dict mapping row id -> previous folder_id (before this scan's reassignments)
    """
    folders = MediaFolder.query.filter_by(media_type=media_type).all()
    folders_by_id = {f.id: f for f in folders}

    for folder in folders:
        has_available_member = db.session.query(model.id).filter(
            model.folder_id == folder.id, model.available == True  # noqa: E712
        ).first() is not None
        if has_available_member:
            continue

        # Folder lost all available members. Determine where its previous members went.
        prev_member_ids = [rid for rid, prev_fid in snapshot.items() if prev_fid == folder.id]
        if not prev_member_ids:
            if folder.available and folder.on_disk():
                # Nothing left it: it was made empty and is waiting for its first file.
                continue
            folder.available = False
            folder.updated_at = datetime.utcnow()
            continue

        new_folder_ids = set()
        for rid in prev_member_ids:
            row = model.query.get(rid)
            if row is None:
                continue
            if row.folder_id is not None and row.folder_id != folder.id:
                new_folder_ids.add(row.folder_id)

        if len(new_folder_ids) == 1:
            new_folder_id = next(iter(new_folder_ids))
            new_folder = folders_by_id.get(new_folder_id)
            if new_folder and new_folder.id != folder.id:
                # Re-point all rows currently pointing at the new folder to the old folder
                model.query.filter_by(folder_id=new_folder.id).update({"folder_id": folder.id})
                folder.path = new_folder.path
                folder.updated_at = datetime.utcnow()
                db.session.flush()
                db.session.delete(new_folder)
                folders_by_id.pop(new_folder_id, None)
                continue

        # Zero or multiple destination folders, or couldn't resolve - mark unavailable
        folder.available = False
        folder.updated_at = datetime.utcnow()


def _back_from_trash(kind, media_id, path):
    """A scan found the file of something in the trash, put back by hand or as another
    copy: the item takes that file and returns, as itself rather than as a second, new
    one. Returns its row, or None when it isn't in the trash."""
    row = trash.find(kind, media_id)
    if row is None:
        return None
    logger.info(f"{kind.capitalize()} {media_id} was in the trash and is at {path} again")
    trash.restore(row, found=path)
    return row


def _streamer_of(source_kind, source_id):
    """Whose stream a new video is a clip of, or None when it isn't one."""
    if source_kind not in ('vod', 'live') or not source_id:
        return None
    broadcast = db.session.get(LiveBroadcast, source_id)
    return broadcast.user_id if broadcast is not None else None


def _resolve_uploader(user_id):
    """Validate an --uploaded-by id against the user table.

    The value originates server-side from current_user.id, but this runs as its
    own process, so a stale or bogus id is checked rather than trusted: writing
    an unknown id would leave media pointing at an account that never existed.
    """
    if user_id is None:
        return None
    try:
        user_id = int(user_id)
    except (TypeError, ValueError):
        return None
    exists = db.session.query(User.id).filter(User.id == user_id).first()
    if not exists:
        logger.warning(f"Ignoring --uploaded-by={user_id}: no such user")
        return None
    return user_id


def _move_off_bucket_path(media_type, root, file_path, claimant):
    """Give a newly found file a free name beside it, when its path belongs to a
    record whose file is in the S3 bucket. Left where it is, the new file would
    share that record's path and be taken for its original by every later move,
    delete and offload. Returns the new path, or None when the rename failed."""
    from fireshare.api.helpers import unique_media_path
    new_path = Path(unique_media_path(media_type, root, file_path.parent, file_path.name))
    try:
        os.rename(file_path, new_path)
    except OSError as e:
        logger.warning(f"{file_path} is at the path of {media_type} {claimant}, whose file is in the S3 bucket, "
                       f"and could not be renamed ({e}); skipping it")
        return None
    logger.warning(f"{file_path} is at the path of {media_type} {claimant}, whose file is in the S3 bucket; "
                   f"renamed it to {new_path.name}")
    return new_path


def _root_admin():
    """The account that adopts media a library scan finds on disk.

    A file that appeared in the media directory was put there by whoever runs
    the server, so it is attributed to the bootstrap administrator: the
    env-managed account, or on an install that predates that pin the lowest-id
    local administrator, mirroring how create_app identifies it. None when no
    administrator exists yet, in which case the media stays unowned and can be
    adopted later from File Manager -> Uploader.
    """
    admin = User.query.filter_by(env_managed=True).first()
    if not admin:
        admin = (User.query
                 .filter(User.admin.is_(True), User.password.isnot(None))
                 .order_by(User.id)
                 .first())
    return admin


def _app_context():
    """The app context a command runs in. A command that another one invokes, as
    bulk-import invokes scan-videos, sync-metadata, detect-hdr, create-posters and
    transcode-videos, runs in its caller's rather than building the app again: each
    build cost a password hash and config.json rewrites, several times per scan."""
    if has_app_context():
        return nullcontext()
    return create_app(cli=True).app_context()


# The commands that do the media work nobody waits on: the scheduled scans, the
# transcoder, uploads' processing. They run below the web server's priority, and so
# does every ffmpeg they start (see util.background_priority).
_BACKGROUND_COMMANDS = {
    'bulk-import', 'scan-videos', 'scan-video', 'scan-images', 'scan-image', 'sync-metadata', 'detect-hdr',
    'create-web-videos', 'create-posters', 'create-boomerang-posters', 'transcode-videos', 'offload',
    'relink-scan', 'repair-symlinks', 'migrate-game-assets',
}


@click.group()
@click.pass_context
def cli(ctx):
    if ctx.invoked_subcommand in _BACKGROUND_COMMANDS:
        try:
            current = os.nice(0)
            if current < util.BACKGROUND_NICENESS:
                os.nice(util.BACKGROUND_NICENESS - current)
        except OSError as ex:
            logger.debug(f"Could not lower this process's priority: {ex}")

@cli.command()
def init_db():
    with _app_context():
        db.create_all()
        logger.info(f"Created database file at {current_app.config['SQLALCHEMY_DATABASE_URI']}")

@cli.command()
@click.option("--username", "-u", help="Username", required=True)
@click.option("--password", "-p", help="Password", prompt=True, hide_input=True)
@click.option("--admin", is_flag=True, default=False, help="Create the account as an administrator.")
@click.option("--preset", type=click.Choice(sorted(permissions.PRESETS)), default='contributor',
              show_default=True, help="Permission preset for a non-admin account.")
@click.option("--permissions", "permission_keys", default=None,
              help="Comma-separated permission keys, overriding --preset. "
                   f"Available: {', '.join(permissions.GRANTABLE_PERMISSIONS)}")
def add_user(username, password, admin, preset, permission_keys):
    """Create a local user account.

    Accounts are non-admin by default. Prior to permissions being introduced this
    command created administrators, because User.admin defaulted to True.
    """
    with _app_context():
        error = permissions.username_error(username)
        if error:
            click.echo(f"Error: {error}", err=True)
            raise SystemExit(1)
        username = permissions.normalize_username(username)

        error = permissions.password_error(password)
        if error:
            click.echo(f"Error: {error}", err=True)
            raise SystemExit(1)

        if User.query.filter(func.lower(User.username) == username.lower()).first():
            click.echo(f"Error: a user named {username} already exists.", err=True)
            raise SystemExit(1)

        if admin:
            granted = []
        elif permission_keys is not None:
            requested = [k.strip() for k in permission_keys.split(',') if k.strip()]
            granted = permissions.clean_permissions(requested)
            unknown = sorted(set(requested) - set(granted))
            if unknown:
                click.echo(f"Error: unknown permission(s): {', '.join(unknown)}", err=True)
                raise SystemExit(1)
        else:
            granted = list(permissions.PRESETS[preset])

        new_user = User(
            username=username,
            password=generate_password_hash(password, method='pbkdf2:sha256'),
            admin=admin,
            permissions=permissions.serialize_permissions(granted),
            created_at=datetime.utcnow(),
        )
        db.session.add(new_user)
        db.session.commit()
        summary = 'administrator' if admin else permissions.describe_permissions(False, granted)
        click.echo(f"Created user {username} ({summary})")


@cli.command()
def list_users():
    """List local and directory accounts with their access level."""
    with _app_context():
        users = User.query.order_by(User.id).all()
        if not users:
            click.echo("No users found.")
            return
        width = max(len(u.username or '') for u in users)
        for u in users:
            flags = []
            if u.disabled:
                flags.append('disabled')
            if u.env_managed:
                flags.append('env-managed')
            if u.mfa_enabled:
                flags.append('mfa')
            if u.invite_token_hash:
                flags.append('invite pending')
            suffix = f"  [{', '.join(flags)}]" if flags else ''
            access = permissions.describe_permissions(u.admin, u.granted_permissions)
            click.echo(f"{(u.username or ''):<{width}}  {access}{suffix}")

@cli.command()
@click.option("--username", "-u", help="Username", required=True)
def disable_mfa(username):
    """Disable two-factor authentication for a user (lockout recovery)."""
    with _app_context():
        user = User.query.filter_by(username=username).first()
        if not user:
            click.echo(f"No user found with username {username}")
            return
        user.totp_secret = None
        user.mfa_enabled = False
        user.totp_last_used = None
        db.session.commit()
        click.echo(f"Disabled two-factor authentication for {username}")

@cli.command()
@click.option("--root", "-r", help="root video path to scan", required=False)
def scan_videos(root):
    with _app_context():
        paths = current_app.config['PATHS']
        videos_path = paths["video"]
        video_links = paths["processed"] / "video_links"

        config = _read_config()
        video_config = config["app_config"]["video_defaults"]

        if not video_links.is_dir():
            video_links.mkdir()

        logger.info(f"Scanning {str(videos_path)} for {', '.join(SUPPORTED_FILE_EXTENSIONS)} video files")
        CHUNK_FILE_PATTERN = re.compile(r'\.part\d{4,}$')
        TRANSCODE_PATTERN = re.compile(r'-(?:720p|1080p)\.mp4$', re.IGNORECASE)
        
        # Collect all video files and filter out transcoded versions
        all_files = [f for f in (videos_path / root if root else videos_path).glob('**/*') 
                     if f.is_file() and f.suffix.lower() in SUPPORTED_FILE_EXTENSIONS
                     and not trash.in_trash_folder(f, videos_path)]
        
        video_files = []
        skipped_count = 0
        for f in all_files:
            if CHUNK_FILE_PATTERN.search(f.name):
                continue  # Skip chunk files silently
            elif f.name.startswith('._'):
                continue  # Skip macOS sidecar files silently
            elif TRANSCODE_PATTERN.search(f.name):
                logger.debug(f"Skipping transcoded file: {f.name}")
                skipped_count += 1
            else:
                video_files.append(f)
        
        if skipped_count > 0:
            logger.info(f"Skipped {skipped_count} transcoded video file(s)")
        
        video_rows = Video.query.all()
        trashed_ids = {v.video_id for v in trash.items('video')}
        owner = _root_admin()
        # Paths whose video is in the S3 bucket: nothing is on disk there, but the
        # path is still that video's.
        in_bucket = remote_storage.remote_original_ids('video')
        bucket_paths = {vr.path: vr.video_id for vr in video_rows if vr.video_id in in_bucket}

        # Snapshot existing folder assignments before reassigning, for reconciliation
        folder_snapshot = {vr.id: vr.folder_id for vr in video_rows}
        folder_cache = {}

        # Looked up by id and by path once per file, so dicts rather than a pass over
        # every row each time. The first row for an id wins, as the scan always took.
        rows_by_id = {}
        rows_by_path = {}
        for vr in video_rows:
            rows_by_id.setdefault(vr.video_id, vr)
            rows_by_path.setdefault(vr.path, []).append(vr)

        new_videos = []
        # Rows without their VideoInfo, which no list shows. A scan stopped halfway used to
        # leave them, and later ones took them for videos already added.
        half_added = []
        new_ids = set()
        hashed = 0
        # The files whose hash is not their video's id (video_hashes).
        other_hashes = video_hashes.known()
        for vf in video_files:
            path = str(vf.relative_to(videos_path))
            try:
                st = vf.stat()
            except OSError:
                logger.debug(f"{path} went away during the scan, skipping")
                continue
            video_id = _unchanged_media_id(rows_by_path.get(path), st, 'video_id')
            if video_id is None:
                video_id = util.video_id(vf)
                hashed += 1
                if video_id not in rows_by_id and (other_hashes.get(video_id) in rows_by_id
                                                   or other_hashes.get(video_id) in trashed_ids):
                    video_id = other_hashes[video_id]
            dirname = os.path.dirname(path)
            top_level = dirname.split(os.sep)[0] if dirname else None
            if video_id in trashed_ids and not upload_claims.is_claimed(vf):
                rows_by_id[video_id] = _back_from_trash('video', video_id, path)
                trashed_ids.discard(video_id)
            existing = rows_by_id.get(video_id)
            if video_id in new_ids:
                logger.debug(f"Found duplicate video {video_id} as {str(path)}, skipping...")
            elif existing:
                if path == existing.path:
                    if existing.info is None:
                        half_added.append(existing)
                    _record_scan_stats(Video, existing, st)
                    folder = _get_or_create_media_folder(folder_cache, top_level, "video") if top_level else None
                    folder_id = folder.id if folder else None
                    if existing.folder_id != folder_id:
                        db.session.query(Video).filter_by(video_id=existing.video_id).update({ "folder_id": folder_id })
                if not existing.available:
                    logger.debug(f"Updating Video {video_id}, available=True")
                    db.session.query(Video).filter_by(video_id=existing.video_id).update({ "available": True })
                if not existing.created_at:
                    created_at = datetime.fromtimestamp(os.path.getmtime(f"{videos_path}/{path}"))
                    logger.debug(f"Updating Video {video_id}, created_at={created_at}")
                    db.session.query(Video).filter_by(video_id=existing.video_id).update({ "created_at": created_at })
                if not existing.updated_at:
                    updated_at = datetime.fromtimestamp(os.path.getmtime(f"{videos_path}/{path}"))
                    logger.debug(f"Updating Video {video_id}, updated_at={updated_at}")
                    db.session.query(Video).filter_by(video_id=existing.video_id).update({ "updated_at": updated_at })
            elif upload_claims.is_claimed(vf):
                # An upload that its own scan-video is about to index, with the
                # uploader, collection and privacy it asked for.
                logger.debug(f"Skipping {path}: an upload's own scan is indexing it")
            else:
                claimant = bucket_paths.get(path)
                if claimant:
                    vf = _move_off_bucket_path('video', videos_path, vf, claimant)
                    if vf is None:
                        continue
                    path = str(vf.relative_to(videos_path))
                    st = vf.stat()
                folder = _get_or_create_media_folder(folder_cache, top_level, "video") if top_level else None
                created_at = datetime.fromtimestamp(os.path.getmtime(f"{videos_path}/{path}"))
                updated_at = datetime.fromtimestamp(os.path.getmtime(f"{videos_path}/{path}"))
                recorded_at = util.extract_date_from_file(vf)
                v = Video(video_id=video_id, extension=vf.suffix, path=path, available=True, created_at=created_at, updated_at=updated_at, recorded_at=recorded_at, folder_id=folder.id if folder else None, uploaded_by=owner.id if owner else None,
                          scan_size=st.st_size, scan_mtime_ns=st.st_mtime_ns)
                logger.info(f"Adding new Video {video_id} at {str(path)} (created {created_at.isoformat()}, updated {updated_at.isoformat()}, recorded {recorded_at.isoformat() if recorded_at else 'N/A'})")
                new_videos.append(v)
                new_ids.add(video_id)

        logger.debug(f"Hashed {hashed:,} of {len(video_files):,} video file(s); the rest were unchanged since the last scan")
        if new_videos:
            db.session.add_all(new_videos)
            if owner:
                logger.info(f"Attributed {len(new_videos)} newly indexed video(s) to '{owner.username}'")
        else:
            logger.info(f"No new videos found, checked {len(video_files)} files.")
        if half_added:
            logger.info(f"Finishing {len(half_added)} video(s) that an earlier scan had only half added")
            new_videos = half_added + new_videos

        # Committed together with the infos below, so a scan that is stopped adds nothing.
        fd = os.open(str(video_links.absolute()), os.O_DIRECTORY)
        for nv in new_videos:
            src = Path((paths["video"] / nv.path).absolute())
            dst = Path(paths["processed"] / "video_links" / (nv.video_id + nv.extension))
            common_root = Path(*os.path.commonprefix([src.parts, dst.parts]))
            num_up = len(dst.parts)-1 - len(common_root.parts)
            prefix = "../" * num_up
            rel_src = Path(prefix + str(src).replace(str(common_root), ''))
            if not dst.exists():
                logger.debug(f"Linking {str(rel_src)} --> {str(dst)}")
                try:
                    os.symlink(src, dst, dir_fd=fd)
                except FileExistsError:
                    logger.info(f"{dst} exists already")
            info = VideoInfo(video_id=nv.video_id, title=Path(nv.path).stem, private=video_config["private"])
            db.session.add(info)
        db.session.commit()

        # Auto-tag new videos based on folder rules, before the webhooks below so
        # they can name the game
        auto_tagged = set()
        if new_videos:
            rules = {rule.folder_path: rule.game_id for rule in FolderRule.query.all()}
            if rules:
                logger.info(f"Checking {len(new_videos)} new video(s) against {len(rules)} folder rule(s)")
            for nv in new_videos:
                folder = folder_rules.closest(rules, nv.path)
                if folder is not None:
                    game_id = rules[folder]
                    existing = VideoGameLink.query.filter_by(video_id=nv.video_id, game_id=game_id).first()
                    if not existing:
                        link = VideoGameLink(video_id=nv.video_id, game_id=game_id, created_at=datetime.utcnow())
                        db.session.add(link)
                    auto_tagged.add(nv.video_id)
                    logger.info(f"[Folder Rule] Auto-tagged {nv.video_id} to game {game_id} (folder: {folder})")
            if auto_tagged:
                db.session.commit()
                logger.info(f"Auto-tagged {len(auto_tagged)} video(s) via folder rules")

        # Generate metadata and posters for new videos, then fire webhooks
        thumbnail_skip = util.thumbnail_skip_fraction(current_app.config['THUMBNAIL_VIDEO_LOCATION'])
        processed_root = Path(current_app.config['PROCESSED_DIRECTORY'])
        for nv in new_videos:
            video_link_path = video_links / (nv.video_id + nv.extension)
            if not video_link_path.exists():
                continue
            nv_info = VideoInfo.query.filter_by(video_id=nv.video_id).first()
            if nv_info and not nv_info.duration:
                media_info = util.get_media_info(video_link_path)
                if media_info:
                    video_codecs = [s for s in media_info if s.get('codec_type') == 'video']
                    if video_codecs:
                        vc = video_codecs[0]
                        nv_info.width = int(vc.get('width', 0)) or None
                        nv_info.height = int(vc.get('height', 0)) or None
                        duration = 0
                        if 'duration' in vc:
                            duration = float(vc['duration'])
                        elif 'tags' in vc and 'DURATION' in vc['tags']:
                            duration = util.dur_string_to_seconds(vc['tags']['DURATION'])
                        nv_info.duration = duration or None
                        db.session.commit()
            derived_path = processed_root / "derived" / nv.video_id
            poster_path = derived_path / "poster.jpg"
            if not poster_path.exists():
                if not derived_path.exists():
                    derived_path.mkdir(parents=True)
                source_path, source_duration = util.playback_source(nv_info, processed_root) if nv_info else (video_link_path, 0)
                util.create_poster(source_path, poster_path, int(source_duration * thumbnail_skip))
            poster_ready = poster_path.exists() and poster_path.stat().st_size > 0
            if not poster_ready:
                logger.warning(f"Skipping webhook for {nv.video_id}: poster not ready")
                continue
            _notify_new_video(nv.video_id, config)

        # Automatic game detection for new videos (skip already tagged)
        steamgriddb_api_key = config.get("integrations", {}).get("steamgriddb_api_key")
        if new_videos and util.game_suggestions_enabled(config):
            videos_needing_detection = [nv for nv in new_videos if nv.video_id not in auto_tagged]
            logger.info(f"Running game detection for {len(videos_needing_detection)} new video(s)...")
            pending_suggestions = {}
            for nv in videos_needing_detection:
                filename = Path(nv.path).stem
                logger.debug(f"[Game Detection] Video: {nv.video_id}, Path: {nv.path}, Filename: {filename}")
                detected_game = util.detect_game_from_filename(filename, steamgriddb_api_key, path=nv.path)

                if detected_game:
                    logger.debug(f"[Game Detection] Result: {detected_game['game_name']} (confidence: {detected_game['confidence']:.2f}, source: {detected_game['source']})")
                    if not util.game_suggestion_allowed(detected_game, config):
                        logger.debug(f"[Game Detection] {detected_game['game_name']} is never suggested, skipping")
                    elif detected_game['confidence'] >= 0.65:
                        pending_suggestions[nv.video_id] = detected_game
                        logger.debug(f"[Game Detection] Queued suggestion for {nv.video_id}")
                    else:
                        logger.debug(f"[Game Detection] Confidence too low, skipping suggestion")
                else:
                    logger.debug(f"[Game Detection] No match found for {nv.video_id}")
            # Batch save all suggestions at once
            if pending_suggestions:
                save_game_suggestions_batch(pending_suggestions)
                logger.info(f"[Game Detection] Saved {len(pending_suggestions)} suggestion(s) in batch")

        existing_videos = Video.query.filter_by(available=True).all()
        logger.debug(f"Verifying {len(existing_videos):,} video files still exist...")
        # Originals moved to the S3 bucket are meant to be missing from disk.
        in_bucket = remote_storage.remote_original_ids('video')
        for ev in existing_videos:
            file_path = Path((paths["video"] / ev.path).absolute())
            logger.debug(f"Verifying video {ev.video_id} at {file_path} is available")
            if not file_path.exists() and ev.video_id not in in_bucket:
                logger.warning(f"Video {ev.video_id} at {file_path} was not found")
                db.session.query(Video).filter_by(video_id=ev.video_id).update({ "available": False})
        # A video marked missing whose original is in the bucket was marked by a
        # scan that couldn't see the bucket's rows; bring it back.
        for mv in Video.query.filter_by(available=False).all():
            if mv.video_id in in_bucket:
                logger.info(f"Video {mv.video_id} is in the S3 bucket, marking it available again")
                db.session.query(Video).filter_by(video_id=mv.video_id).update({ "available": True})
        db.session.commit()

        # Reconcile MediaFolder records (handle renamed/moved/removed folders)
        _reconcile_media_folders("video", Video, folder_snapshot)
        db.session.commit()

@cli.command()
@click.pass_context
@click.option("--path", "-p", help="path to video to scan", required=False)
@click.option("--tag-ids", help="comma-separated custom tag IDs to apply", required=False, default=None)
@click.option("--game-id", type=int, help="game ID to apply", required=False, default=None)
@click.option("--title", help="initial title for the video (defaults to filename stem)", required=False, default=None)
@click.option("--uploaded-by", type=int, help="id of the user who uploaded this video", required=False, default=None)
@click.option("--client-mtime", type=float, help="the file's modified time on the uploader's machine, in seconds since the epoch; the recorded date when the file carries none of its own", required=False, default=None)
@click.option("--collection-id", type=int, help="id of the collection to add this video to", required=False, default=None)
@click.option("--credited-to", help="who posted the video where it was imported from", required=False, default=None)
@click.option("--source-kind", help="what the video was made from: video, vod or live, or import for one another service saved here", required=False, default=None)
@click.option("--source-id", help="id of the video or stream it was made from", required=False, default=None)
@click.option("--source-start", type=float, help="where in that it starts, in seconds", required=False, default=None)
@click.option("--copy-from", help="id of a video whose privacy, password, game and tags the new one starts with", required=False, default=None)
@click.option("--private/--public", "set_private", default=None, help="whether the video starts private, whatever the default is or the video it copies says")
@click.option("--tonemap", help="tone map operator for its SDR version, or off; the server's default when left out", required=False, default=None)
@click.option("--chat-only", is_flag=True, help="sent to a room in Hearth: keep it out of the website's lists")
def scan_video(ctx, path, tag_ids, game_id, title, uploaded_by, client_mtime, collection_id,
               credited_to, source_kind, source_id, source_start, copy_from, set_private, tonemap, chat_only):
    with _app_context():
        paths = current_app.config['PATHS']
        videos_path = paths["video"]
        if path:
            # The upload that launched this claimed the path; let scheduled scans
            # have it again once this run ends, however it ends.
            ctx.call_on_close(lambda claimed=videos_path / path: upload_claims.release(claimed))
        video_links = paths["processed"] / "video_links"
        thumbnail_skip = util.thumbnail_skip_fraction(current_app.config['THUMBNAIL_VIDEO_LOCATION'])
        
        config = _read_config()
        video_config = config["app_config"]["video_defaults"]
        
        if not video_links.is_dir():
            video_links.mkdir()
        
        CHUNK_FILE_PATTERN = re.compile(r'\.part\d{4,}$')
        TRANSCODE_PATTERN = re.compile(r'-(?:720p|1080p)\.mp4$', re.IGNORECASE)
        
        # Check if the file is a transcoded version and skip it
        if (videos_path / path).is_file() and TRANSCODE_PATTERN.search((videos_path / path).name):
            logger.warning(f"Skipping transcoded file: {path}. Transcoded files should not be scanned.")
            return
        
        video_file = ((videos_path / path) if (videos_path / path).is_file()
                     and (videos_path / path).suffix.lower() in SUPPORTED_FILE_EXTENSIONS
                     and not CHUNK_FILE_PATTERN.search((videos_path / path).name)
                     and not TRANSCODE_PATTERN.search((videos_path / path).name)
                     and not (videos_path / path).name.startswith('._') else None)
        if video_file:
            logger.info(f"Scanning {str(video_file)}")

            path = str(video_file.relative_to(videos_path)) 
            st = video_file.stat()
            video_id = util.video_id(video_file)
            existing = video_hashes.find(video_id)
            if existing is None:
                trashed = trash.find_by_hash(video_id)
                existing = _back_from_trash('video', trashed.video_id, path) if trashed else None
            if existing:
                video_id = existing.video_id
                asked = _asked_of_upload(existing, path, st, chat_only, set_private)
                if asked:
                    VideoInfo.query.filter_by(video_id=video_id).update(asked)
                if path == existing.path:
                    _record_scan_stats(Video, existing, st)
                if not existing.available:
                    logger.debug(f"Updating Video {video_id}, available=True")
                    db.session.query(Video).filter_by(video_id=existing.video_id).update({ "available": True })
                if not existing.created_at:
                    created_at = datetime.fromtimestamp(os.path.getmtime(f"{videos_path}/{path}"))
                    logger.debug(f"Updating Video {video_id}, created_at={created_at}")
                    db.session.query(Video).filter_by(video_id=existing.video_id).update({ "created_at": created_at })
                if not existing.updated_at:
                    updated_at = datetime.fromtimestamp(os.path.getmtime(f"{videos_path}/{path}"))
                    logger.debug(f"Updating Video {video_id}, updated_at={updated_at}")
                    db.session.query(Video).filter_by(video_id=existing.video_id).update({ "updated_at": updated_at })
                # A scheduled scan can index an upload in the moment before this
                # command runs. It then dates the file by the time the upload
                # finished writing, which is exactly this file's own mtime, so that
                # match identifies it. A metadata or filename date never lands on
                # the same microsecond, and a restored file's row keeps its date.
                if (client_mtime is not None and existing.recorded_at is not None
                        and existing.recorded_at == datetime.fromtimestamp(os.path.getmtime(video_file))):
                    recorded_at = datetime.fromtimestamp(client_mtime)
                    logger.debug(f"Updating Video {video_id}, recorded_at={recorded_at} from the uploader's file time")
                    db.session.query(Video).filter_by(video_id=existing.video_id).update({ "recorded_at": recorded_at })
                db.session.commit()
                if asked.get("private") is False:
                    # That scan held them back, as for any video that is private.
                    _post_pending_webhooks({video_id})
            else:
                created_at = datetime.fromtimestamp(os.path.getmtime(f"{videos_path}/{path}"))
                updated_at = datetime.fromtimestamp(os.path.getmtime(f"{videos_path}/{path}"))
                recorded_at = util.extract_date_from_file(video_file, fallback_timestamp=client_mtime)
                # Assign the containing folder the same way scan_videos does, so an
                # upload sorted into a game folder shows up under that folder right
                # away instead of waiting for the next full scan.
                dirname = os.path.dirname(path)
                top_level = dirname.split(os.sep)[0] if dirname else None
                folder = _get_or_create_media_folder({}, top_level, "video") if top_level else None
                v = Video(video_id=video_id, extension=video_file.suffix, path=path, available=True, created_at=created_at, updated_at=updated_at, recorded_at=recorded_at, folder_id=folder.id if folder else None, uploaded_by=_resolve_uploader(uploaded_by),
                          scan_size=st.st_size, scan_mtime_ns=st.st_mtime_ns,
                          credited_to=credited_to,
                          source_kind=source_kind, source_id=source_id, source_start=source_start,
                          source_user_id=_streamer_of(source_kind, source_id))
                logger.info(f"Adding new Video {video_id} at {str(path)} (created {created_at.isoformat()}, updated {updated_at.isoformat()}, recorded {recorded_at.isoformat() if recorded_at else 'N/A'})")
                db.session.add(v)
                fd = os.open(str(video_links.absolute()), os.O_DIRECTORY)
                src = Path((paths["video"] / v.path).absolute())
                dst = Path(paths["processed"] / "video_links" / (video_id + video_file.suffix))
                common_root = Path(*os.path.commonprefix([src.parts, dst.parts]))
                num_up = len(dst.parts)-1 - len(common_root.parts)
                prefix = "../" * num_up
                rel_src = Path(prefix + str(src).replace(str(common_root), ''))
                if not dst.exists():
                    logger.debug(f"Linking {str(rel_src)} --> {str(dst)}")
                    try:
                        os.symlink(src, dst, dir_fd=fd)
                    except FileExistsError:
                        logger.debug(f"{dst} exists already")
                # An upload into a collection that isn't public starts private, so
                # it doesn't show up in the public feeds the collection keeps it out of.
                collection = db.session.get(Collection, collection_id) if collection_id else None
                private = bool(video_config["private"]) or (collection is not None and collection.access != 'public')
                # One made from another video is as open as that one, whatever the default
                # is, and never without its password, not even for a moment.
                like = VideoInfo.query.filter_by(video_id=copy_from).first() if copy_from else None
                if like is not None:
                    private = bool(like.private)
                if set_private is not None:
                    private = set_private
                info = VideoInfo(video_id=v.video_id, title=title or Path(v.path).stem, private=private, tonemap=tonemap,
                                 chat_only=chat_only,
                                 password_hash=like.password_hash if like is not None else None,
                                 link_access=like.link_access if like is not None and private else None)
                db.session.add(info)
                db.session.commit()
                if info.links_only:
                    access.lock_poster(v.video_id, True)
                if _lost_insert_race(Video, 'video_id', v):
                    db.session.delete(info)
                    db.session.delete(v)
                    db.session.commit()
                    logger.info(f"Video {video_id} at {path} was listed by another scan at the same moment; keeping that one")
                    return

                if collection is not None:
                    from fireshare.api.collection import add_video_to_collection
                    add_video_to_collection(collection, v.video_id, added_by=v.uploaded_by)
                    db.session.commit()
                    logger.info(f"Added {v.video_id} to collection {collection.uuid}")

                if like is not None:
                    like_game = VideoGameLink.query.filter_by(video_id=copy_from).first()
                    game_id = game_id or (like_game.game_id if like_game else None)
                    if tag_ids is None:
                        tag_ids = ','.join(str(link.tag_id) for link in
                                           VideoTagLink.query.filter_by(video_id=copy_from).order_by(VideoTagLink.id))

                # Apply pre-upload metadata (tags and game) passed from the upload endpoint
                if tag_ids:
                    for tid in [int(t) for t in tag_ids.split(',') if t.strip().isdigit()]:
                        if not VideoTagLink.query.filter_by(video_id=v.video_id, tag_id=tid).first():
                            db.session.add(VideoTagLink(video_id=v.video_id, tag_id=tid, created_at=datetime.utcnow()))
                    db.session.commit()
                if game_id and not VideoGameLink.query.filter_by(video_id=v.video_id).first():
                    db.session.add(VideoGameLink(video_id=v.video_id, game_id=game_id, created_at=datetime.utcnow()))
                    db.session.commit()

                # Check folder rules for auto-tagging
                auto_tagged = False
                folder_rule = folder_rules.rule_for(FolderRule, v.path)
                if folder_rule:
                    existing = VideoGameLink.query.filter_by(video_id=v.video_id, game_id=folder_rule.game_id).first()
                    if not existing:
                        link = VideoGameLink(video_id=v.video_id, game_id=folder_rule.game_id, created_at=datetime.utcnow())
                        db.session.add(link)
                        db.session.commit()
                    auto_tagged = True
                    logger.info(f"[Folder Rule] Auto-tagged {v.video_id} to game {folder_rule.game_id} (folder: {folder_rule.folder_path})")

                # Automatic game detection (skip if already auto-tagged)
                if not auto_tagged and util.game_suggestions_enabled(config):
                    logger.debug("Attempting automatic game detection...")
                    steamgriddb_api_key = config.get("integrations", {}).get("steamgriddb_api_key")
                    filename = Path(v.path).stem
                    detected_game = util.detect_game_from_filename(filename, steamgriddb_api_key, path=v.path)

                    if (detected_game and detected_game['confidence'] >= 0.65
                            and util.game_suggestion_allowed(detected_game, config)):
                        save_game_suggestion(v.video_id, detected_game)
                        logger.info(f"Created game suggestion for video {v.video_id}: {detected_game['game_name']} (confidence: {detected_game['confidence']:.2f}, source: {detected_game['source']})")
                    else:
                        logger.debug(f"No confident game match found for video {v.video_id}")

                logger.debug("Syncing metadata")
                ctx.invoke(sync_metadata, video=video_id)
                info = VideoInfo.query.filter(VideoInfo.video_id==video_id).one()

                processed_root = Path(current_app.config['PROCESSED_DIRECTORY'])
                logger.debug(f"Checking for videos with missing posters...")
                derived_path = Path(processed_root, "derived", info.video_id)
                video_path = Path(processed_root, "video_links", info.video_id + video_file.suffix)
                if video_path.exists():
                    source_path, source_duration = util.playback_source(info, processed_root)
                    poster_path = Path(derived_path, "poster.jpg")
                    should_create_poster = not poster_path.exists()
                    if should_create_poster:
                        if not derived_path.exists():
                            derived_path.mkdir(parents=True)
                        poster_ok = util.create_poster(source_path, derived_path / "poster.jpg", int(source_duration * thumbnail_skip))
                        if not poster_ok:
                            logger.warning(f"Could not generate poster for video {info.video_id}")
                    else:
                        logger.debug(f"Skipping creation of poster for video {info.video_id} because it exists at {str(poster_path)}")
                    db.session.commit()

                    if tag_ids:
                        boomerang_path = derived_path / "boomerang-preview.mp4"
                        if not boomerang_path.exists():
                            util.create_boomerang_preview(source_path, boomerang_path)

                    poster_ready = poster_path.exists() and poster_path.stat().st_size > 0
                    if poster_ready:
                        _notify_new_video(video_id, config)
                    elif _has_webhook(config):
                        logger.warning(f"Skipping webhooks for {video_id}: poster not ready")

                    if current_app.config.get('ENABLE_TRANSCODING'):
                        auto_transcode = config.get('transcoding', {}).get('auto_transcode', auto_transcode_default())
                        if auto_transcode:
                            logger.info(f"Auto-transcoding uploaded video {video_id}")
                            ctx.invoke(transcode_videos, video=video_id)
                    # Processed: on the list to move to the S3 bucket, if there is one.
                    remote_storage.queue('video', video_id)
                else:
                    logger.warning(f"Skipping creation of poster for video {info.video_id} because the video at {str(video_path)} does not exist or is not accessible")
        else:
            logger.info(f"Invalid video file, unable to scan: {str(videos_path / path)}")

@cli.command()
def repair_symlinks():
    with _app_context():
        paths = current_app.config['PATHS']
        video_links = paths["processed"] / "video_links"

        if not video_links.is_dir():
            video_links.mkdir()

        fd = os.open(str(video_links.absolute()), os.O_DIRECTORY)
        all_videos = Video.query.all()
        for nv in all_videos:
            src = Path((paths["video"] / nv.path).absolute())
            dst = Path(paths["processed"] / "video_links" / (nv.video_id + nv.extension))
            common_root = Path(*os.path.commonprefix([src.parts, dst.parts]))
            num_up = len(dst.parts)-1 - len(common_root.parts)
            prefix = "../" * num_up
            rel_src = Path(prefix + str(src).replace(str(common_root), ''))
            if not dst.exists():
                logger.debug(f"Linking {str(rel_src)} --> {str(dst)}")
                try:
                    os.symlink(src, dst, dir_fd=fd)
                except FileExistsError:
                    logger.info(f"{dst} exists already")

@cli.command()
@click.option("--video", "-v", help="The video to sync metadata from", default=None)
def sync_metadata(video):
    with _app_context():
        paths = current_app.config['PATHS']
        videos = VideoInfo.query.filter(VideoInfo.video_id==video).all() if video else VideoInfo.query.filter(VideoInfo.info==None).all()
        logger.info(f'Found {len(videos):,} videos without metadata')
        for v in videos:
            vpath = paths["processed"] / "video_links" / str(v.video_id + v.video.extension)
            if Path(vpath).is_file():
                info = None
                while info == None:
                    info = util.get_media_info(vpath)
                    if info == None:
                        corruptVideoWarning = "There may be a corrupt video in your video Directory. See your logs for more info!"
                        if not corruptVideoWarning in current_app.config['WARNINGS']:
                            current_app.config['WARNINGS'].append(corruptVideoWarning)
                        logger.warning(f"[{v.video.path}] - There may be a corrupt file in your video directory. Or, you may be recording to the video directory and haven't finished yet.")
                        logger.warning(f"For more info and to find the offending file, run this command in your container: \"stat {vpath}\"")
                        logger.warning("I'll try to process this file again in 60 seconds...")
                        time.sleep(60)
                
                corruptVideoWarning = "There may be a corrupt video in your video Directory. See your logs for more info!"
                if corruptVideoWarning in current_app.config['WARNINGS']:
                    position = current_app.config['WARNINGS'].index(corruptVideoWarning)
                    current_app.config['WARNINGS'].pop(position)

                video_codecs = [i for i in info if i['codec_type'] == 'video']
                if not video_codecs:
                    logger.warning(f"No video stream found in {v.video.path} (video_id={v.video_id}). Skipping metadata sync.")
                    mark_video_corrupt(v.video_id)
                    continue
                vcodec = video_codecs[0]
                duration = 0
                if 'duration' in vcodec:
                    duration = float(vcodec['duration'])
                elif 'tags' in vcodec:
                    if 'DURATION' in vcodec['tags']:
                        duration = util.dur_string_to_seconds(vcodec['tags']['DURATION'])
                    else:
                        duration = 0
                width, height = int(vcodec['width']), int(vcodec['height'])
                logger.debug(f'Scanned {v.video_id} duration={duration}s, resolution={width}x{height}: {v.video.path}')
                v.info = json.dumps(info)
                v.duration = duration
                v.width = width
                v.height = height
                v.is_hdr = util.is_hdr_stream(vcodec)
                db.session.add(v)
                db.session.commit()
            else:
                logger.warning(f"Missing or invalid symlink at {vpath} to video {v.video_id} (original location: {v.video.path})")

@cli.command()
@click.option("--all", "all_videos", is_flag=True, help="Re-check every video, not only those never checked")
def detect_hdr(all_videos):
    """Flag HDR videos from the colour tags sync-metadata already stored."""
    with _app_context():
        query = VideoInfo.query.filter(VideoInfo.info != None)
        if not all_videos:
            query = query.filter(VideoInfo.is_hdr == None)
        videos = query.all()
        flagged = 0
        for v in videos:
            try:
                v.is_hdr = util.is_hdr_stream(v.vcodec)
            except (IndexError, TypeError, ValueError):
                v.is_hdr = False
            flagged += 1 if v.is_hdr else 0
        if videos:
            db.session.commit()
            logger.info(f"Checked {len(videos):,} video(s) for HDR, {flagged:,} flagged")

@cli.command()
def create_web_videos():
    with _app_context():
        paths = current_app.config['PATHS']
        video_links = paths["processed"] / "video_links"
        videos = Video.query.filter(func.lower(Video.extension)=='.mkv').all()
        fd = os.open(str(video_links.absolute()), os.O_DIRECTORY)
        for v in videos:
            vpath = paths["processed"] / "video_links" / str(v.video_id + v.extension)
            if Path(vpath).is_file():
                logger.info(f"Found mkv video to process {v.video_id}: {v.path}")
                out_mp4_fn = paths["processed"] / "derived" / v.video_id / f"{v.video_id}-1.mp4"
                if not out_mp4_fn.exists():
                    # TODO check video codec and if it's h264 already, just do a simple ffmpeg -i input.mkv -c copy output.mp4
                    # Otherwise, transcode it
                    util.transcode_video(vpath, out_mp4_fn)

                    dst = Path(paths["processed"] / "video_links" / f"{v.video_id}-1.mp4")
                    common_root = Path(*os.path.commonprefix([out_mp4_fn.parts, dst.parts]))
                    num_up = len(dst.parts)-1 - len(common_root.parts)
                    prefix = "../" * num_up
                    rel_src = Path(prefix + str(out_mp4_fn).replace(str(common_root), ''))
                    if not dst.exists():
                        logger.debug(f"Linking {str(rel_src)} --> {str(dst)}")
                        try:
                            os.symlink(out_mp4_fn, dst, dir_fd=fd)
                        except FileExistsError:
                            logger.debug(f"{dst} exists already")
                else:
                    logger.debug(f"Skipping {v.video_id} because {str(out_mp4_fn)} already exists")

            else:
                logger.warning(f"Missing or invalid symlink at {vpath} to video {v.video_id} (original location: {v.video.path})")
        

def _preview_source(vi, processed_root):
    """What a poster or boomerang preview of a video is taken from, and its length:
    the local file, or its copy in the S3 bucket once the offload has moved it
    there (which leaves the video_links symlink dangling). None when the video is
    in neither place."""
    source, duration = util.playback_source(vi, processed_root)
    if isinstance(source, Path) and not source.exists():
        return None
    return source, duration


@cli.command()
@click.option("--regenerate", "-r", help="Overwrite existing posters", is_flag=True)
@click.option("--skip", "-s", help="Amount to skip into the video before extracting a poster image, as a %, e.g. 0.05 for 5%", type=float, default=0)
def create_posters(regenerate, skip):
    with _app_context():
        processed_root = Path(current_app.config['PROCESSED_DIRECTORY'])
        vinfos = VideoInfo.query.all()
        logger.debug(f"Checking for videos with missing posters...")
        for vi in vinfos:
            # The scan logs a video once when its file goes missing and marks it unavailable.
            if vi.video is None or vi.video.available is False:
                continue
            derived_path = Path(processed_root, "derived", vi.video_id)
            poster_path = Path(derived_path, "poster.jpg")
            if poster_path.exists() and not regenerate:
                logger.debug(f"Skipping creation of poster for video {vi.video_id} because it exists at {str(poster_path)}")
                continue
            source = _preview_source(vi, processed_root)
            if source is None:
                video_path = Path(processed_root, "video_links", vi.video_id + vi.video.extension)
                logger.warning(f"Skipping creation of poster for video {vi.video_id} because the video at {str(video_path)} does not exist or is not accessible")
                continue
            source_path, source_duration = source
            derived_path.mkdir(parents=True, exist_ok=True)
            util.create_poster(source_path, poster_path, int(source_duration * skip))

@cli.command()
@click.option("--regenerate", "-r", help="Overwrite existing posters", is_flag=True)
def create_boomerang_posters(regenerate):
    with _app_context():
        processed_root = Path(current_app.config['PROCESSED_DIRECTORY'])
        vinfos = (
            VideoInfo.query
            .join(VideoTagLink, VideoTagLink.video_id == VideoInfo.video_id)
            .distinct()
            .all()
        )
        for vi in vinfos:
            if vi.video is None or vi.video.available is False:
                continue
            derived_path = Path(processed_root, "derived", vi.video_id)
            poster_path = Path(derived_path, "boomerang-preview.mp4")
            if poster_path.exists() and not regenerate:
                logger.debug(f"Skipping creation of boomerang poster for video {vi.video_id} because it already exists")
                continue
            source = _preview_source(vi, processed_root)
            if source is None:
                video_path = Path(processed_root, "video_links", vi.video_id + vi.video.extension)
                logger.info(f"Skipping creation of boomerang poster for video {vi.video_id} because the video at {str(video_path)} does not exist or is not accessible")
                continue
            derived_path.mkdir(parents=True, exist_ok=True)
            util.create_boomerang_preview(source[0], poster_path)

@cli.command()
@click.option("--regenerate", "-r", help="Overwrite existing transcoded videos", is_flag=True)
@click.option("--video", "-v", help="Transcode a specific video by id", default=None)
@click.option("--include-corrupt", help="Include videos previously marked as corrupt", is_flag=True)
@click.option("--asked", help="Someone asked for this video's copies: they are made even with live "
              "transcoding on", is_flag=True)
def transcode_videos(regenerate, video, include_corrupt, asked):
    """Transcode videos to the enabled resolutions (1080p, 720p, 480p; see TRANSCODE_QUALITIES)"""

    _TRANSCODE_LOCK = util.TRANSCODE_LOCK

    # Store data_path for signal handler access, and the video whose SDR copy is being
    # made while it is
    _transcode_state = {'data_path': None, 'sdr_video_id': None}

    def handle_cancel(signum, frame):
        logger.info("Transcoding cancelled by user")
        # The copy is recorded as cancelled, so the editor offers to make it again rather
        # than waiting on it, and the next scan leaves it alone as it does a failed one.
        sdr_video_id = _transcode_state['sdr_video_id']
        if sdr_video_id:
            try:
                db.session.rollback()
                vi = VideoInfo.query.filter_by(video_id=sdr_video_id).first()
                if vi and not vi.has_sdr:
                    vi.sdr_error = util.sdr_failure_message('cancelled')
                    db.session.commit()
            except Exception as ex:
                logger.warning(f"Could not record the cancelled SDR copy of {sdr_video_id}: {ex}")
        if _transcode_state['data_path']:
            util.clear_transcoding_status(_transcode_state['data_path'])
            util.remove_lock(_transcode_state['data_path'], _TRANSCODE_LOCK)
        sys.exit(0)

    signal.signal(signal.SIGTERM, handle_cancel)

    with _app_context():
        if not current_app.config.get('ENABLE_TRANSCODING'):
            logger.info("Transcoding is disabled. Set ENABLE_TRANSCODING=true to enable.")
            return

        paths = current_app.config['PATHS']
        _transcode_state['data_path'] = paths['data']

        if util.lock_exists(paths['data'], _TRANSCODE_LOCK):
            logger.info("A transcode process is already running. Aborting.")
            return
        util.create_lock(paths['data'], _TRANSCODE_LOCK)
        try:
            processed_root = Path(current_app.config['PROCESSED_DIRECTORY'])
            use_gpu = current_app.config.get('TRANSCODE_GPU', False)
            base_timeout = current_app.config.get('TRANSCODE_TIMEOUT', 7200)

            # Read transcoding settings from config
            config_path = paths['data'] / 'config.json'
            transcoding_config = {}
            if config_path.exists():
                transcoding_config = env_settings.read_config(config_path).get('transcoding', {})

            encoder_preference = transcoding_config.get('encoder_preference', 'auto')

            # The resolutions switched on in Settings that TRANSCODE_QUALITIES allows,
            # highest to lowest
            resolutions = enabled_heights(transcoding_config)

            # Get videos to transcode
            vinfos = VideoInfo.query.filter(VideoInfo.video_id==video).all() if video else VideoInfo.query.all()

            # Webhooks held for these videos are posted once this run is done with
            # them. A video added after this point waits for the run that covers it.
            covered_ids = {vi.video_id for vi in vinfos}

            # Filter out corrupt videos unless explicitly included
            corrupt_videos = set(get_all_corrupt_videos())
            if not include_corrupt and not video:
                original_count = len(vinfos)
                vinfos = [vi for vi in vinfos if vi.video_id not in corrupt_videos]
                skipped_count = original_count - len(vinfos)
                if skipped_count > 0:
                    logger.info(f"Skipping {skipped_count} video(s) previously marked as corrupt. Use --include-corrupt to retry them.")

            # Videos whose files are in the S3 bucket have nothing on local disk to
            # transcode from. Those with work to do get their sources back first.
            if remote_storage.enabled():
                _fetch_sources_for_transcode(vinfos, processed_root, resolutions, regenerate, transcoding_config)

            # HDR videos get their SDR copy first, and the transcodes are then made from
            # it: one with an operator chosen but no copy yet (an interrupted save, or a
            # server that lacked the filters at the time), and, with automatic tone
            # mapping on, any HDR video nothing has been chosen for yet.
            auto_tonemap = transcoding_config.get('auto_tonemap', False)
            thumbnail_skip = util.thumbnail_skip_fraction(current_app.config['THUMBNAIL_VIDEO_LOCATION'])
            tonemap_default = None
            if auto_tonemap:
                tonemap_default = util.resolve_tonemap_default(transcoding_config.get('tonemap_default', 'auto'))
                if not tonemap_default:
                    logger.warning("Automatic tone mapping is on, but this ffmpeg build has no tone map filters")
            sdr_items = []
            for vi in vinfos:
                if not vi.is_hdr:
                    continue
                video_path = Path(processed_root, "video_links", vi.video_id + vi.video.extension)
                if not video_path.exists():
                    continue
                derived_path = Path(processed_root, "derived", vi.video_id)
                sdr_path = derived_path / f"{vi.video_id}-sdr.mp4"
                if vi.tonemap_operator:
                    if sdr_path.exists():
                        if not vi.has_sdr:
                            vi.has_sdr = True
                            db.session.commit()
                        continue
                    if vi.sdr_error and not regenerate:
                        continue  # failed before; saving the video again retries it
                    sdr_items.append((vi, video_path, derived_path, sdr_path))
                elif tonemap_default and vi.tonemap is None and not vi.has_sdr and not vi.sdr_error:
                    # Never chosen for this video. A tone map removed on purpose is stored
                    # as an explicit 'none' and is left alone.
                    vi.tonemap = tonemap_default
                    db.session.commit()
                    sdr_items.append((vi, video_path, derived_path, sdr_path))
            for idx, (vi, video_path, derived_path, sdr_path) in enumerate(sdr_items, 1):
                util.write_transcoding_status(paths['data'], idx, len(sdr_items), vi.title, resolution='SDR')
                derived_path.mkdir(parents=True, exist_ok=True)
                with util.video_lock(vi.video_id, wait=False) as locked:
                    if not locked:
                        logger.info(f"Skipping SDR copy of {vi.video_id} - the video is being edited")
                        continue
                    try:
                        db.session.refresh(vi)
                    except InvalidRequestError:
                        continue
                    if not vi.tonemap_operator or sdr_path.exists():
                        continue
                    cropped_path = derived_path / f"{vi.video_id}-cropped.mp4"
                    source_path = cropped_path if vi.has_crop and cropped_path.exists() else video_path
                    logger.info(f"[{idx}/{len(sdr_items)}] Tone mapping {vi.video_id} to SDR with {vi.tonemap_operator} ({vi.video.path})")
                    _transcode_state['sdr_video_id'] = vi.video_id
                    try:
                        success, failure_reason = util.create_sdr_video(
                            source_path, sdr_path, vi.tonemap_operator, use_gpu, encoder_preference,
                            data_path=paths['data'], assume_pq=util.stream_needs_pq_assumed(vi.vcodec),
                        )
                    finally:
                        _transcode_state['sdr_video_id'] = None
                    if success:
                        vi.has_sdr = True
                        vi.sdr_error = None
                        # Whatever transcodes exist were made from the HDR source; they
                        # are remade from the SDR copy below.
                        for height in resolutions:
                            transcode_path = derived_path / f"{vi.video_id}-{height}p.mp4"
                            if transcode_path.exists():
                                transcode_path.unlink()
                            setattr(vi, f'has_{height}p', False)
                        # The poster and hover preview were taken from the HDR source;
                        # retake them from the copy that now plays.
                        source_path, source_duration = util.playback_source(vi, processed_root)
                        util.create_poster(source_path, derived_path / "poster.jpg", int(source_duration * thumbnail_skip))
                        boomerang_path = derived_path / "boomerang-preview.mp4"
                        if boomerang_path.exists():
                            util.create_boomerang_preview(source_path, boomerang_path)
                    else:
                        vi.sdr_error = util.sdr_failure_message(failure_reason)
                        logger.warning(f"SDR copy of {vi.video_id} failed: {vi.sdr_error}")
                    db.session.add(vi)
                    db.session.commit()

            # Build work queue: list of (video_info, height) tuples that actually need transcoding
            # Also reconcile has_* flags if outputs already exist on disk.
            # With live transcoding on, the qualities are made as they're watched: no copy
            # is made here, and the ones already made stay and keep playing. A video's
            # Transcode action still makes its copies: someone asked for them.
            from . import live_transcode
            live_mode = live_transcode.mode()
            if live_mode and asked and video:
                logger.info(f"Live transcoding is on, but {video}'s copies were asked for: making them")
                live_mode = None
            elif live_mode:
                logger.info(f"Live transcoding is on ({live_mode.upper()}): no quality copies are made")
            remote_names = remote_storage.remote_names_by_id('video')
            work_items = []
            skipped_missing_source = 0
            skipped_source_too_small = 0
            skipped_existing_output = 0
            reconciled_flag_updates = 0
            reconciled_videos = set()
            for vi in vinfos:
                video_path = Path(processed_root, "video_links", vi.video_id + vi.video.extension)
                if not video_path.exists():
                    skipped_missing_source += 1
                    if video:
                        logger.warning(f"Skipping video {vi.video_id}: source file not found at {video_path}")
                    continue
                derived_path = Path(processed_root, "derived", vi.video_id)
                original_height = vi.played_size[1] or 0
                for height in resolutions:
                    if original_height > 0 and original_height <= height:
                        skipped_source_too_small += 1
                        if video:
                            logger.debug(
                                f"Skipping {vi.video_id} {height}p: source height ({original_height}p) "
                                f"is not greater than target"
                            )
                        continue
                    transcode_path = derived_path / f"{vi.video_id}-{height}p.mp4"
                    has_attr = f'has_{height}p'
                    # A transcode moved to the S3 bucket is still made.
                    output_exists = transcode_path.exists() or (
                        getattr(vi, has_attr, False) is True
                        and transcode_path.name in remote_names.get(vi.video_id, ()))

                    if output_exists and getattr(vi, has_attr, False) is not True:
                        setattr(vi, has_attr, True)
                        reconciled_flag_updates += 1
                        reconciled_videos.add(vi.video_id)
                        if video:
                            logger.debug(f"Detected existing {height}p output on disk; updating {has_attr}=True for {vi.video_id}")

                    if output_exists and not regenerate:
                        skipped_existing_output += 1
                        if video:
                            logger.debug(f"Skipping {vi.video_id} {height}p: output already exists at {transcode_path}")
                        continue

                    if live_mode:
                        continue

                    work_items.append((vi, height, video_path, derived_path, transcode_path))

            if reconciled_flag_updates > 0:
                db.session.commit()
                logger.info(
                    f"Reconciled transcode flags from disk for {len(reconciled_videos)} video(s), "
                    f"updated {reconciled_flag_updates} flag value(s)."
                )

            total_jobs = len(work_items)
            logger.info(f'Processing {total_jobs:,} transcode job(s) (GPU: {use_gpu}, Encoder: {encoder_preference})')

            # Claim ownership of the status file immediately so the SSE poller has a
            # stable is_running=True signal to detect regardless of how we were invoked
            # (upload auto-transcode, bulk-import, or manual queue).  We overwrite any
            # earlier placeholder written by _launch_scan_video or bulk_import so that
            # our own PID is authoritative for the duration of this function.
            util.write_transcoding_status(paths['data'], 0, total_jobs, pid=os.getpid())

            if total_jobs == 0:
                if video:
                    vi = vinfos[0] if vinfos else None
                    logger.info(
                        f"Single-video planner summary for {video}: "
                        f"found_video_info={bool(vi)}, source_height={vi.height if vi else None}, "
                        f"enabled_targets={','.join(f'{h}p' for h in resolutions) if resolutions else 'none'}, "
                        f"regenerate={regenerate}, include_corrupt={include_corrupt}"
                    )
                    logger.info(
                        "Single-video planner breakdown: "
                        f"missing_source={skipped_missing_source}, "
                        f"source_too_small={skipped_source_too_small}, "
                        f"already_exists={skipped_existing_output}"
                    )
                logger.info("No videos need transcoding")
                util.clear_transcoding_status(paths['data'])
                _transcodes_done(covered_ids)
                return

            # Remove any leftover *.tmp.mp4 files from a previous run that crashed
            # before the temp file could be renamed to its final location. One whose
            # video is locked is a crop or transcode being written right now.
            derived_root = Path(processed_root, "derived")
            if derived_root.exists():
                for tmp_file in derived_root.glob('**/*.tmp.mp4'):
                    with util.video_lock(tmp_file.parent.name, wait=False) as locked:
                        if not locked:
                            continue
                        try:
                            tmp_file.unlink()
                            logger.info(f"Removed stale temp transcode file: {tmp_file}")
                        except OSError as ex:
                            logger.warning(f"Could not remove stale temp file {tmp_file}: {ex}")

            # A video's qualities are queued together and made together, in one ffmpeg
            # run that decodes the source once for all of them.
            groups = []
            for item in work_items:
                if groups and groups[-1][0][0].video_id == item[0].video_id:
                    groups[-1].append(item)
                else:
                    groups.append([item])

            done = 0
            for group in groups:
                first_idx = done + 1
                done += len(group)
                vi = group[0][0]
                _transcode_video_group(group, first_idx, total_jobs, regenerate, use_gpu, encoder_preference, paths['data'])
                # Its webhooks can go out now, whether or not every transcode succeeded.
                _transcodes_done({vi.video_id})

            util.clear_transcoding_status(paths['data'])
            logger.info("Transcoding complete")
            _transcodes_done(covered_ids)
        finally:
            util.remove_lock(paths['data'], _TRANSCODE_LOCK)

def _transcode_video_group(group, first_idx, total_jobs, regenerate, use_gpu, encoder_preference, data_path):
    """Make one video's missing transcodes: group is its work items, highest first."""
    vi, _, video_path, derived_path, _ = group[0]
    label = ', '.join(f'{height}p' for _, height, _, _, _ in group)
    util.write_transcoding_status(data_path, first_idx, total_jobs, vi.title, resolution=label)
    derived_path.mkdir(parents=True, exist_ok=True)

    with util.video_lock(vi.video_id, wait=False) as locked:
        if not locked:
            # Its crop is being saved, which makes its own transcodes. Anything
            # still missing afterwards is picked up by the next run.
            logger.info(f"[{first_idx}/{total_jobs}] Skipping {vi.video_id} {label} - its crop is being processed")
            return

        # Re-read now the lock is held: a crop may have been saved, and its
        # transcodes made, since the work list was built.
        try:
            db.session.refresh(vi)
        except InvalidRequestError:
            return  # deleted since the work list was built
        targets = [(height, transcode_path) for _, height, _, _, transcode_path in group
                   if regenerate or not transcode_path.exists()]
        if not targets:
            return
        # A cropped video's transcodes are made from the crop, as the crop
        # pipeline makes them. From the original they would play the whole
        # uncut video to anyone moved down to a lower quality.
        # Likewise a tone-mapped video's transcodes come from its SDR copy,
        # or every quality but the source would still play washed out.
        sdr_path = derived_path / f"{vi.video_id}-sdr.mp4"
        cropped_path = derived_path / f"{vi.video_id}-cropped.mp4"
        if vi.has_sdr and sdr_path.exists():
            source_path = sdr_path
        elif vi.has_crop and cropped_path.exists():
            source_path = cropped_path
        else:
            source_path = video_path

        label = ', '.join(f'{height}p' for height, _ in targets)
        logger.info(f"[{first_idx}/{total_jobs}] Transcoding {vi.video_id} to {label} ({vi.video.path})")
        results = util.transcode_video_qualities(source_path, targets, use_gpu, encoder_preference, data_path=data_path)
        made = [height for height, _ in targets if results[height][0]]
        for height in made:
            setattr(vi, f'has_{height}p', True)
        if made:
            if is_video_corrupt(vi.video_id):
                clear_video_corrupt(vi.video_id)
            db.session.add(vi)
            db.session.commit()
            remote_storage.queue('video', vi.video_id)
        if any(reason == 'corruption' for _, reason in results.values()):
            logger.warning(f"Skipping video {vi.video_id} transcodes - source file appears corrupt")
            mark_video_corrupt(vi.video_id)
        for height, _ in targets:
            if results[height][1] == 'encoders':
                logger.warning(f"Skipping video {vi.video_id} {height}p transcode - all encoders failed")


def _fetch_sources_for_transcode(vinfos, processed_root, resolutions, regenerate, transcoding_config):
    """Bring back from the S3 bucket the sources of every video this run has work
    for: a transcode it lacks, or an SDR copy it is due. Videos with nothing to do
    stay in the bucket.

    Sources stay on local disk until the offload after the run, so a run over a
    large bucket could fill the disk. Each video is fetched only while the disk
    keeps remote_storage.FETCH_RESERVE_BYTES free; the rest have no source this
    run, are skipped by it, and are picked up by a later run once the offload has
    freed the space again."""
    auto_tonemap = transcoding_config.get('auto_tonemap', False)
    left_in_bucket = 0
    for vi in vinfos:
        if Path(processed_root, "video_links", vi.video_id + vi.video.extension).exists():
            continue
        if not remote_storage.has_original('video', vi.video_id):
            continue
        source_height = vi.played_size[1] or 0
        needs = any(
            regenerate or not getattr(vi, f'has_{h}p', False)
            for h in resolutions if not (source_height > 0 and source_height <= h)
        )
        if vi.is_hdr and not vi.has_sdr and (
                (vi.tonemap_operator and (regenerate or not vi.sdr_error))
                or (auto_tonemap and vi.tonemap is None and not vi.sdr_error)):
            needs = True
        if not needs:
            continue
        if not remote_storage.room_to_fetch(vi.video):
            left_in_bucket += 1
            continue
        remote_storage.ensure_local_video(vi.video)
    if left_in_bucket:
        logger.warning(f"S3: left {left_in_bucket} video(s) in the bucket this run: fetching them back would leave "
                       f"less than {remote_storage.FETCH_RESERVE_BYTES // 1024 ** 3} GB free. A later run "
                       f"transcodes them once the offload has freed space.")


@cli.command()
def live_sweep():
    """Clean up after live transcoding and keep its cache under its size."""
    from . import live_transcode
    with _app_context():
        live_transcode.run_sweep()


@cli.command()
@click.option("--due", is_flag=True, help="only what the list says is due (what the web app runs)")
def offload(due):
    """Move processed videos' and images' large files to the S3 bucket (S3_BUCKET):
    every one that is ready, or with --due only those on the list (see
    remote_storage.queue)."""
    with _app_context():
        if not remote_storage.enabled():
            logger.info("S3 storage is not configured (S3_BUCKET is unset); nothing to offload.")
            return
        if due:
            remote_storage.offload_due()
        else:
            remote_storage.offload_pass()


@cli.command("faststart-library")
def faststart_library_command():
    """Move the index of every video in the library whose index is at the end of its
    file to the front (a remux: nothing is re-encoded), keeping each video's id. The
    Library tools button in Settings runs this in the background. See
    faststart_library.py."""
    from . import faststart_library
    with _app_context():
        faststart_library.run()


@cli.command("live-service")
def live_service_command():
    """Run live streaming's service: it follows the stream, keeps each broadcast
    as a VOD, and serves the chat. entrypoint.sh starts it with MediaMTX when
    live streaming is on (it is unless ENABLE_LIVE_STREAMING is false)."""
    from . import live_service, live_streaming
    if not live_streaming.enabled():
        logger.info("Live streaming is off (ENABLE_LIVE_STREAMING); nothing to run.")
        return
    app = create_app(cli=True)
    live_service.run(app)


@cli.command("hearth-service")
def hearth_service_command():
    """Run Hearth's rooms: messages, who is online, and who may stay in voice.
    entrypoint.sh starts it with LiveKit when Hearth is on, by ENABLE_HEARTH or Settings."""
    from . import hearth, hearth_service
    app = create_app(cli=True)
    with app.app_context():
        on = hearth.enabled()
    if not on:
        logger.info("Hearth is off (ENABLE_HEARTH, or Settings); nothing to run.")
        return
    hearth_service.run(app)


@cli.command("livekit-config")
@click.argument("path")
def livekit_config_command(path):
    """Write the configuration LiveKit runs with, making its key at the first start. The
    file holds the key, so only its owner may read it."""
    from . import hearth
    with _app_context():
        text = hearth.livekit_config(current_app)
    fd = os.open(path, os.O_CREAT | os.O_WRONLY | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w') as f:
        os.fchmod(f.fileno(), 0o600)
        f.write(text)


@cli.command()
@click.pass_context
@click.option("--root", "-r", help="root video path to scan", required=False)
def bulk_import(ctx, root):
    with _app_context():
        paths = current_app.config['PATHS']
        if util.lock_exists(paths["data"]):
            logger.info(f"A scan process is currently active... Aborting. (Remove {paths['data']/'fireshare.lock'} to continue anyway)")
            return
        util.create_lock(paths["data"])
        try:
            thumbnail_skip = util.thumbnail_skip_fraction(current_app.config['THUMBNAIL_VIDEO_LOCATION'])

            timing = {}
            s = time.time()
            ctx.invoke(scan_videos, root=root)
            timing['scan_videos'] = time.time() - s
            # Put back what an emptied processed directory lost, so the steps below
            # make the posters, metadata and transcodes again.
            processed_repair.relink_videos()
            processed_repair.forget_missing_transcodes()
            s = time.time()
            ctx.invoke(sync_metadata)
            timing['sync_metadata'] = time.time() - s
            s = time.time()
            ctx.invoke(detect_hdr)
            timing['detect_hdr'] = time.time() - s
            s = time.time()
            ctx.invoke(create_posters, skip=thumbnail_skip)
            timing['create_posters'] = time.time() - s

            # Release the scan lock before transcoding — scanning and transcoding are
            # independent, and holding the lock across a long transcode would cause
            # every scheduled scan during that window to abort unnecessarily.
            util.remove_lock(paths["data"])

            # Transcode videos if transcoding is enabled and auto_transcode is on
            if current_app.config.get('ENABLE_TRANSCODING'):
                # Check if auto_transcode is enabled in config.json
                config_path = paths['data'] / 'config.json'
                auto_transcode = auto_transcode_default()
                if config_path.exists():
                    config = env_settings.read_config(config_path)
                    auto_transcode = config.get('transcoding', {}).get('auto_transcode', auto_transcode_default())

                if auto_transcode:
                    util.write_transcoding_status(paths['data'], 0, 0, None, os.getpid())
                    s = time.time()
                    ctx.invoke(transcode_videos)
                    timing['transcode_videos'] = time.time() - s
                else:
                    logger.info("Skipping automatic transcoding (auto_transcode is disabled in settings)")

            # Webhooks held for transcodes that are no longer coming go out now, unless
            # the video is still private: the wait, transcoding or automatic transcoding
            # was turned off since.
            if not _webhooks_wait_for_transcodes(_read_config()):
                _transcodes_done()

            logger.info(f"Finished bulk import. Timing info: {json.dumps(timing)}")
            util.clear_transcoding_status(paths['data'])
        except Exception:
            # A failed scan still ends with the offload, so a scan that keeps failing
            # can't hold up moving files. The error is raised again afterwards.
            db.session.rollback()
            _offload_after_scan(paths)
            raise
        _offload_after_scan(paths)

def _offload_after_scan(paths):
    """Move the files that are due to the S3 bucket. Every scan ends with this, so
    the offload never collides with a scan, however long the scan takes."""
    # A scan that failed before releasing its lock still holds it, and the offload
    # would wait on it. Only this process's lock goes: once released, a newer scan
    # may hold it.
    util.remove_lock_if_mine(paths["data"])
    util.clear_transcoding_status_if_mine(paths["data"])
    if not remote_storage.enabled():
        return
    try:
        remote_storage.offload_pass()
    except Exception as e:
        db.session.rollback()
        logger.error(f"S3: the offload after the scan failed: {e}")

@cli.command()
def relink_scan():
    """Hash unindexed media for the relink dialog. Started by POST /api/manual/relink/scan,
    which has already marked the scan running; progress goes to the shared state file."""
    from .api.relink import run_scan
    run_scan(create_app(cli=True))

@cli.command()
@click.option("--root", "-r", help="subdirectory of IMAGE_DIRECTORY to scan", required=False)
def scan_images(root):
    """Scan IMAGE_DIRECTORY for new image files and index them."""
    with _app_context():
        image_directory = current_app.config.get('IMAGE_DIRECTORY')
        if not image_directory:
            logger.error("IMAGE_DIRECTORY is not configured. Set the IMAGE_DIRECTORY environment variable.")
            return
        images_path = Path(image_directory)
        if not images_path.is_dir():
            logger.error(f"IMAGE_DIRECTORY does not exist: {images_path}")
            return

        paths = current_app.config['PATHS']
        image_links = paths["processed"] / "image_links"
        if not image_links.is_dir():
            image_links.mkdir(parents=True)

        image_config = _read_config()["app_config"].get("image_defaults", {"private": True})

        search_root = images_path / root if root else images_path
        logger.info(f"Scanning {search_root} for image files")

        image_files = [
            f for f in search_root.glob('**/*')
            if f.is_file() and util.is_image_file(f) and not f.name.startswith('._')
            and not trash.in_trash_folder(f, images_path)
        ]
        logger.info(f"Found {len(image_files)} image file(s)")

        image_rows = Image.query.all()
        trashed_ids = {i.image_id for i in trash.items('image')}
        owner = _root_admin()
        in_bucket = remote_storage.remote_original_ids('image')
        bucket_paths = {ir.path: ir.image_id for ir in image_rows if ir.image_id in in_bucket}

        # Snapshot existing folder assignments before reassigning, for reconciliation
        folder_snapshot = {ir.id: ir.folder_id for ir in image_rows}
        folder_cache = {}

        rows_by_id = {}
        rows_by_path = {}
        for ir in image_rows:
            rows_by_id.setdefault(ir.image_id, ir)
            rows_by_path.setdefault(ir.path, []).append(ir)
        # Only the images still missing a WebP or thumbnail need their info row,
        # so those are loaded once rather than queried for every image on disk.
        # Previews deleted from disk are made again below, as missing ones are.
        processed_repair.forget_missing_image_files()
        incomplete_infos = {ii.image_id: ii for ii in ImageInfo.query.filter(
            db.or_(ImageInfo.has_webp.isnot(True), ImageInfo.has_thumbnail.isnot(True))).all()}

        new_images = []
        half_added = []  # rows without their ImageInfo, as in scan_videos
        new_ids = set()
        hashed = 0
        for img_file in image_files:
            rel_path = str(img_file.relative_to(images_path))
            try:
                st = img_file.stat()
            except OSError:
                logger.debug(f"{rel_path} went away during the scan, skipping")
                continue
            iid = _unchanged_media_id(rows_by_path.get(rel_path), st, 'image_id')
            if iid is None:
                iid = util.image_id(img_file)
                hashed += 1
            dirname = os.path.dirname(rel_path)
            top_level = dirname.split(os.sep)[0] if dirname else None
            folder = _get_or_create_media_folder(folder_cache, top_level, "image") if top_level else None
            folder_id = folder.id if folder else None
            if iid in trashed_ids:
                if upload_claims.is_claimed(img_file):
                    # An upload being turned away because of it (api/image.py).
                    continue
                rows_by_id[iid] = _back_from_trash('image', iid, rel_path)
                trashed_ids.discard(iid)
            existing = rows_by_id.get(iid)
            if iid in new_ids:
                logger.debug(f"Found duplicate image {iid} at {rel_path}, skipping...")
            elif existing:
                if rel_path == existing.path:
                    if existing.info is None:
                        half_added.append(existing)
                    _record_scan_stats(Image, existing, st)
                if not existing.available:
                    db.session.query(Image).filter_by(image_id=iid).update({"available": True})
                if existing.folder_id != folder_id:
                    db.session.query(Image).filter_by(image_id=iid).update({"folder_id": folder_id})
                # Regenerate missing WebP/thumbnail for existing images
                info = incomplete_infos.get(iid)
                if info and (not info.has_webp or not info.has_thumbnail):
                    derived_path = Path(current_app.config['PROCESSED_DIRECTORY']) / "derived" / iid
                    if not derived_path.exists():
                        derived_path.mkdir(parents=True)
                    src = images_path / rel_path
                    webp_path = derived_path / "image.webp"
                    thumb_path = derived_path / "thumbnail.webp"
                    # The thumbnail first: it is what the card shows, and a very large image's
                    # full-size WebP is slow to encode and the likeliest step to fail.
                    if not thumb_path.exists():
                        ok = util.create_image_thumbnail(src, thumb_path)
                        if ok:
                            info.has_thumbnail = True
                    if not webp_path.exists():
                        ok = util.create_image_webp(src, webp_path)
                        if ok:
                            info.has_webp = True
                    if not info.width or not info.height:
                        w, h = util.get_image_dimensions(src)
                        info.width = w
                        info.height = h
                    if not info.file_size:
                        info.file_size = src.stat().st_size
                    db.session.commit()
                    logger.debug(f"Regenerated derived data for existing image {iid}")
            else:
                claimant = bucket_paths.get(rel_path)
                if claimant:
                    img_file = _move_off_bucket_path('image', images_path, img_file, claimant)
                    if img_file is None:
                        continue
                    rel_path = str(img_file.relative_to(images_path))
                    st = img_file.stat()
                created_at = util.extract_date_from_image_file(img_file)
                updated_at = datetime.fromtimestamp(os.path.getmtime(str(img_file)))
                source_folder = rel_path.split('/')[0] if '/' in rel_path else None
                img = Image(image_id=iid, extension=img_file.suffix, path=rel_path,
                            available=True, created_at=created_at, updated_at=updated_at,
                            source_folder=source_folder, folder_id=folder_id,
                            uploaded_by=owner.id if owner else None,
                            scan_size=st.st_size, scan_mtime_ns=st.st_mtime_ns)
                logger.info(f"Adding new Image {iid} at {rel_path}")
                new_images.append(img)
                new_ids.add(iid)

        logger.debug(f"Hashed {hashed:,} of {len(image_files):,} image file(s); the rest were unchanged since the last scan")

        if new_images:
            db.session.add_all(new_images)
            if owner:
                logger.info(f"Attributed {len(new_images)} newly indexed image(s) to '{owner.username}'")
        if half_added:
            logger.info(f"Finishing {len(half_added)} image(s) that an earlier scan had only half added")
            new_images = half_added + new_images

        # Committed together with the infos below, so a scan that is stopped adds nothing.
        fd = os.open(str(image_links.absolute()), os.O_DIRECTORY)
        for ni in new_images:
            src = Path((images_path / ni.path).absolute())
            dst = image_links / (ni.image_id + ni.extension)
            if not dst.exists():
                logger.debug(f"Linking {src} --> {dst}")
                try:
                    os.symlink(src, dst, dir_fd=fd)
                except FileExistsError:
                    logger.debug(f"{dst} exists already")
            info = ImageInfo(image_id=ni.image_id, title=Path(ni.path).stem,
                             private=image_config.get("private", True))
            db.session.add(info)
        db.session.commit()
        processed_repair.relink_images()

        # Auto-tag new images based on image folder rules
        if new_images:
            img_folder_rules = {rule.folder_path: rule.game_id for rule in ImageFolderRule.query.all()}
            if img_folder_rules:
                logger.info(f"Checking {len(new_images)} new image(s) against {len(img_folder_rules)} image folder rule(s)")
                auto_tagged = 0
                for ni in new_images:
                    folder = folder_rules.closest(img_folder_rules, ni.path)
                    if folder is not None:
                        game_id = img_folder_rules[folder]
                        link = ImageGameLink(image_id=ni.image_id, game_id=game_id, created_at=datetime.utcnow())
                        db.session.add(link)
                        auto_tagged += 1
                        logger.debug(f"[Image Folder Rule] Auto-tagged {ni.image_id} to game {game_id} (folder: {folder})")
                if auto_tagged:
                    db.session.commit()
                    logger.info(f"Auto-tagged {auto_tagged} image(s) via image folder rules")

        # Generate derived data (webp + thumbnail) for new images
        processed_root = Path(current_app.config['PROCESSED_DIRECTORY'])
        for ni in new_images:
            derived_path = processed_root / "derived" / ni.image_id
            if not derived_path.exists():
                derived_path.mkdir(parents=True)
            src = images_path / ni.path
            webp_path = derived_path / "image.webp"
            thumb_path = derived_path / "thumbnail.webp"
            info = ImageInfo.query.filter_by(image_id=ni.image_id).first()
            # The thumbnail first: it is what the card shows, and a very large image's
            # full-size WebP is slow to encode and the likeliest step to fail.
            if not thumb_path.exists():
                ok = util.create_image_thumbnail(src, thumb_path)
                if ok and info:
                    info.has_thumbnail = True
            if not webp_path.exists():
                ok = util.create_image_webp(src, webp_path)
                if ok and info:
                    info.has_webp = True
            if info:
                w, h = util.get_image_dimensions(src)
                info.width = w
                info.height = h
                info.file_size = src.stat().st_size
        db.session.commit()

        # Verify existing images still exist. Originals moved to the S3 bucket are
        # meant to be missing from disk.
        in_bucket = remote_storage.remote_original_ids('image')
        for ei in Image.query.filter_by(available=True).all():
            file_path = images_path / ei.path
            if not file_path.exists() and ei.image_id not in in_bucket:
                logger.warning(f"Image {ei.image_id} at {file_path} not found, marking unavailable")
                db.session.query(Image).filter_by(image_id=ei.image_id).update({"available": False})
        for mi in Image.query.filter_by(available=False).all():
            if mi.image_id in in_bucket:
                logger.info(f"Image {mi.image_id} is in the S3 bucket, marking it available again")
                db.session.query(Image).filter_by(image_id=mi.image_id).update({"available": True})
        db.session.commit()

        # Reconcile MediaFolder records (handle renamed/moved/removed folders)
        _reconcile_media_folders("image", Image, folder_snapshot)
        db.session.commit()

        logger.info("Image scan complete")


@cli.command()
@click.pass_context
@click.option("--path", "-p", help="Path to image file (relative to IMAGE_DIRECTORY)", required=True)
@click.option("--game-id", type=int, help="Game ID to apply", required=False, default=None)
@click.option("--tag-ids", help="Comma-separated custom tag IDs to apply", required=False, default=None)
@click.option("--title", help="Initial title for the image", required=False, default=None)
@click.option("--uploaded-by", type=int, help="id of the user who uploaded this image", required=False, default=None)
@click.option("--client-mtime", type=float, help="the file's modified time on the uploader's machine, in seconds since the epoch; the image's date when it carries none of its own", required=False, default=None)
@click.option("--source-kind", help="import for an image another service saved here", required=False, default=None)
@click.option("--credited-to", help="who posted the image where it was imported from", required=False, default=None)
@click.option("--private/--public", "set_private", default=None, help="whether the image starts private, whatever the default is")
@click.option("--chat-only", is_flag=True, help="sent to a room in Hearth: keep it out of the website's lists")
def scan_image(ctx, path, game_id, tag_ids, title, uploaded_by, client_mtime, source_kind, credited_to, set_private, chat_only):
    """Scan a single image file and index it."""
    with _app_context():
        image_directory = current_app.config.get('IMAGE_DIRECTORY')
        if not image_directory:
            logger.error("IMAGE_DIRECTORY is not configured.")
            return
        images_path = Path(image_directory)
        img_file = images_path / path
        if not img_file.is_file() or not util.is_image_file(img_file):
            logger.error(f"Invalid image file: {img_file}")
            return

        paths = current_app.config['PATHS']
        image_links = paths["processed"] / "image_links"
        if not image_links.is_dir():
            image_links.mkdir(parents=True)

        image_config = _read_config()["app_config"].get("image_defaults", {"private": True})

        rel_path = str(img_file.relative_to(images_path))
        st = img_file.stat()
        iid = util.image_id(img_file)

        existing = Image.query.filter_by(image_id=iid).first() or _back_from_trash('image', iid, rel_path)
        if existing:
            asked = _asked_of_upload(existing, rel_path, st, chat_only, set_private)
            if asked:
                ImageInfo.query.filter_by(image_id=iid).update(asked)
            if rel_path == existing.path:
                _record_scan_stats(Image, existing, st)
                db.session.commit()
            if not existing.available:
                db.session.query(Image).filter_by(image_id=iid).update({"available": True})
                db.session.commit()
            # A scheduled scan that got to this upload first dated it by its own
            # mtime, the moment the upload finished; see scan_video.
            if (client_mtime is not None and existing.created_at is not None
                    and existing.created_at == datetime.fromtimestamp(os.path.getmtime(img_file))):
                client_date = datetime.fromtimestamp(client_mtime)
                logger.debug(f"Updating Image {iid}, created_at={client_date} from the uploader's file time")
                db.session.query(Image).filter_by(image_id=iid).update({"created_at": client_date, "updated_at": client_date})
                db.session.commit()
            # Regenerate missing WebP/thumbnail for existing images
            info = ImageInfo.query.filter_by(image_id=iid).first()
            if info and (not info.has_webp or not info.has_thumbnail):
                processed_root = Path(current_app.config['PROCESSED_DIRECTORY'])
                derived_path = processed_root / "derived" / iid
                if not derived_path.exists():
                    derived_path.mkdir(parents=True)
                src = images_path / rel_path
                webp_path = derived_path / "image.webp"
                thumb_path = derived_path / "thumbnail.webp"
                # The thumbnail first: it is what the card shows, and a very large image's
                # full-size WebP is slow to encode and the likeliest step to fail.
                if not thumb_path.exists():
                    ok = util.create_image_thumbnail(src, thumb_path)
                    if ok:
                        info.has_thumbnail = True
                if not webp_path.exists():
                    ok = util.create_image_webp(src, webp_path)
                    if ok:
                        info.has_webp = True
                if not info.width or not info.height:
                    w, h = util.get_image_dimensions(src)
                    info.width = w
                    info.height = h
                if not info.file_size:
                    info.file_size = src.stat().st_size
                db.session.commit()
                logger.info(f"Regenerated derived data for existing image {iid}")
            else:
                logger.debug(f"Image {iid} already indexed")
        else:
            created_at = util.extract_date_from_image_file(img_file, fallback_timestamp=client_mtime)
            updated_at = created_at
            source_folder = rel_path.split('/')[0] if '/' in rel_path else None
            img = Image(image_id=iid, extension=img_file.suffix, path=rel_path,
                        available=True, created_at=created_at, updated_at=updated_at,
                        source_folder=source_folder, uploaded_by=_resolve_uploader(uploaded_by),
                        source_kind=source_kind, credited_to=credited_to,
                        scan_size=st.st_size, scan_mtime_ns=st.st_mtime_ns)
            db.session.add(img)
            src = images_path / rel_path
            dst = image_links / (iid + img_file.suffix)
            if not dst.exists():
                try:
                    os.symlink(src.absolute(), dst)
                except FileExistsError:
                    pass

            info = ImageInfo(image_id=iid, title=title or Path(rel_path).stem,
                             private=image_config.get("private", True) if set_private is None else set_private,
                             chat_only=chat_only)
            db.session.add(info)
            db.session.commit()
            if _lost_insert_race(Image, 'image_id', img):
                db.session.delete(info)
                db.session.delete(img)
                db.session.commit()
                logger.info(f"Image {iid} at {rel_path} was listed by another scan at the same moment; keeping that one")
                return

            # Apply tags and game
            if tag_ids:
                for tid in [int(t) for t in tag_ids.split(',') if t.strip().isdigit()]:
                    if not ImageTagLink.query.filter_by(image_id=iid, tag_id=tid).first():
                        db.session.add(ImageTagLink(image_id=iid, tag_id=tid, created_at=datetime.utcnow()))
                db.session.commit()
            # The game picked for the upload, or else its folder's.
            folder_rule = None if game_id else folder_rules.rule_for(ImageFolderRule, rel_path)
            game_id = game_id or (folder_rule.game_id if folder_rule else None)
            if game_id and not ImageGameLink.query.filter_by(image_id=iid).first():
                db.session.add(ImageGameLink(image_id=iid, game_id=game_id, created_at=datetime.utcnow()))
                db.session.commit()

            # Generate derived data
            processed_root = Path(current_app.config['PROCESSED_DIRECTORY'])
            derived_path = processed_root / "derived" / iid
            if not derived_path.exists():
                derived_path.mkdir(parents=True)
            webp_path = derived_path / "image.webp"
            thumb_path = derived_path / "thumbnail.webp"
            info = ImageInfo.query.filter_by(image_id=iid).first()
            # The thumbnail first: it is what the card shows, and a very large image's
            # full-size WebP is slow to encode and the likeliest step to fail.
            if not thumb_path.exists():
                ok = util.create_image_thumbnail(src, thumb_path)
                if ok and info:
                    info.has_thumbnail = True
            if not webp_path.exists():
                ok = util.create_image_webp(src, webp_path)
                if ok and info:
                    info.has_webp = True
            w, h = util.get_image_dimensions(src)
            if info:
                info.width = w
                info.height = h
                info.file_size = src.stat().st_size
            db.session.commit()
            logger.info(f"Image {iid} indexed successfully")
            # On the list to move to the S3 bucket, if there is one.
            remote_storage.queue('image', iid)


@cli.command()
def migrate_game_assets():
    """Convert any non-webp game assets to webp at 100% quality, and make
    sure every asset directory is readable by nginx."""
    import stat
    from PIL import Image as PILImage

    _ASSET_SLOTS = ['hero_1', 'hero_2', 'logo_1', 'icon_1']
    _NON_WEBP_EXTENSIONS = ['.png', '.jpg', '.jpeg']
    # Same as api/custom_games.py. nginx serves these as its own user, so a
    # directory only its owner can enter means every image in it 403s.
    _WORLD_TRAVERSABLE = stat.S_IROTH | stat.S_IXOTH

    with _app_context():
        paths = current_app.config['PATHS']
        game_assets_base = paths['data'] / 'game_assets'

        if not game_assets_base.exists():
            logger.info("migrate-game-assets: no game_assets directory found, nothing to do")
            return

        converted = 0
        skipped = 0
        errors = 0

        fixed_modes = 0
        for game_dir in sorted(game_assets_base.iterdir()):
            if not game_dir.is_dir():
                continue
            # Custom-game directories made before the fix were created 0700.
            if (game_dir.stat().st_mode & _WORLD_TRAVERSABLE) != _WORLD_TRAVERSABLE:
                try:
                    os.chmod(game_dir, 0o755)
                    fixed_modes += 1
                    logger.info(f"migrate-game-assets: made {game_dir.name} readable by the web server")
                except OSError as e:
                    logger.error(f"migrate-game-assets: could not chmod {game_dir}: {e}")
                    errors += 1
            for slot in _ASSET_SLOTS:
                webp_path = game_dir / f'{slot}.webp'
                if webp_path.exists():
                    skipped += 1
                    continue
                for ext in _NON_WEBP_EXTENSIONS:
                    src = game_dir / f'{slot}{ext}'
                    if src.exists():
                        try:
                            with PILImage.open(src) as img:
                                img.save(webp_path, 'WEBP', quality=100, method=6)
                            src.unlink()
                            logger.info(f"migrate-game-assets: converted {src.name} -> {webp_path.name} in {game_dir.name}")
                            converted += 1
                        except Exception as e:
                            logger.error(f"migrate-game-assets: failed to convert {src}: {e}")
                            errors += 1
                        break

        logger.info(
            f"migrate-game-assets: complete — {converted} converted, {skipped} already webp, "
            f"{fixed_modes} directories made readable, {errors} errors"
        )


@cli.command()
def purge_trash():
    """Delete for good what has been in the trash longer than the setting keeps it."""
    with _app_context():
        gone = trash.purge_due()
        click.echo(f"Deleted {gone} item(s) from the trash")


@cli.command()
def sweep_quick_shares():
    """Delete the quick shares that have expired, and those whose files are gone, and move
    to the S3 bucket those that belong there."""
    from . import quick_share
    with _app_context():
        click.echo(f"Deleted {quick_share.sweep()} quick share(s)")
        # The web app's timer doesn't know what this put on the list.
        remote_storage.offload_due()


if __name__=="__main__":
    cli()
