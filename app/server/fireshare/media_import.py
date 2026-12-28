"""Fetching a video or image another service points at, and keeping it in the library.

A chat bot that saves one posted in Discord sends its address here
(api/integration.py). start() answers at once with a MediaImport row, and a thread does
the rest:

  1. downloads the file into <processed>/imports/, which nginx serves nothing from;
  2. checks it as an upload is checked: its size, its picture, the room for it, whether
     it is a video or image at all, and whether the library has it already;
  3. hands it to library_video.add() or library_image.add(), so it is scanned like any upload.

Only addresses on HOSTS are fetched, over HTTPS and without following redirects, so
whoever holds the token can't make this server read anything else on its network.

An address carries a signature that opens the file to anyone. It is never stored or
logged: a row keeps a hash of the address without it.
"""
import hashlib
import threading
import time
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import unquote, urlsplit

import requests
from flask import current_app

from . import (
    db, library_image, library_video, logger, poster_profiles, storage_usage, trash, upload_limits, user_storage, util,
    worker_hold,
)
from .constants import SUPPORTED_FILE_TYPES
from .models import Image, MediaImport, User, Video

HOSTS = frozenset(('cdn.discordapp.com', 'media.discordapp.net'))
# What source_kind says of an imported video or image.
SOURCE = 'import'

ACTIVE = ('downloading', 'saving')
# Each holds a file on the disk and a thread of the web worker.
MOST_AT_ONCE = 2
# An import still going after this has lost its thread.
LONGEST = timedelta(minutes=15)
DOWNLOAD_SECONDS = 10 * 60
KEEP_ROWS = timedelta(days=1)
# How long a finished import waits for its poster or thumbnail, which a link's preview shows.
POSTER_SECONDS = 45

CHUNK = 1024 * 1024
# How often the room left is looked at again, when the size wasn't said beforehand.
CHECK_EVERY = 16 * CHUNK
MAX_CREDIT = 80
MAX_TITLE = 256
# How long one folder's name may be, in bytes: file systems stop at 255.
MAX_FOLDER_NAME = 200


class ImportRefused(Exception):
    """Why a file wasn't saved: a word for the service that asked, and a sentence fit to
    show whoever asked it."""

    def __init__(self, error, message, status=400):
        super().__init__(message)
        self.error = error
        self.status = status


# ---------------------------------------------------------------------------
# Asking
# ---------------------------------------------------------------------------

def owner():
    """The account imports belong to: the first administrator that may sign in."""
    return User.query.filter_by(admin=True, disabled=False).order_by(User.id).first()


def gone(ids):
    """Those of these videos and images that were imported here and were deleted for good
    since. One in the trash isn't: it can be restored."""
    with trash.included():
        here = {found for model, its_id in ((Video, Video.video_id), (Image, Image.image_id)) for found, in
                db.session.query(its_id).filter(its_id.in_(ids), model.source_kind == SOURCE)}
    return [i for i in ids if i not in here]


def clean_url(value):
    """The address to fetch, put together again from its checked parts, so nothing can
    read it as pointing anywhere else. Raises ImportRefused."""
    refused = ImportRefused('bad_address', 'That address is not a file on Discord.')
    if not isinstance(value, str) or len(value) > 4096 or not value.isascii() or not value.isprintable():
        raise refused
    if any(c in value for c in ' \\@#'):
        raise refused
    try:
        parts = urlsplit(value)
        port = parts.port
    except ValueError:
        raise refused from None
    if parts.scheme != 'https' or parts.hostname not in HOSTS or port not in (None, 443) or len(parts.path) < 2:
        raise refused
    return f'https://{parts.hostname}{parts.path}' + (f'?{parts.query}' if parts.query else '')


def picture_url(value):
    """The address of a poster's picture, or None: a file isn't refused over it."""
    try:
        return clean_url(value)
    except ImportRefused:
        return None


def clean_text(value, length):
    """One line of text from another service, without control or direction marks, or None."""
    if not isinstance(value, str):
        return None
    kept = ''.join(c if c.isprintable() or c == '\u200d' else ' ' for c in value)
    return ' '.join(kept.split())[:length].strip() or None


def clean_folder(value):
    """The folder to save in, from the library's root, as 'discord/clips', or None when it
    names none. At most two deep, and each name is made safe as an upload's is."""
    from .api.helpers import sanitize_upload_folder
    if not isinstance(value, str):
        return None
    names = []
    for part in value.split('/')[:2]:
        short = (clean_text(part, len(part)) or '').encode('utf-8', 'ignore')[:MAX_FOLDER_NAME].decode('utf-8', 'ignore')
        name = sanitize_upload_folder(short.rstrip('. '))
        if name:
            names.append(name)
    return '/'.join(names) or None


def _usable(kind, folder):
    """The folder asked for, made if it is gone, or None when it can't be: a file has its name,
    say. The file isn't refused over where it goes."""
    from .api.helpers import resolve_media_subfolder
    resolved = resolve_media_subfolder(current_app.config['PATHS']['images' if kind == 'image' else 'video'], folder)
    if resolved is None:
        return None
    try:
        resolved[0].mkdir(parents=True, exist_ok=True)
        return folder
    except OSError as e:
        logger.warning(f'Saving an import in the upload folder instead of its own: {type(e).__name__}')
        return None


def takes_images():
    """Whether there is a folder for images."""
    return bool(current_app.config['PATHS'].get('images'))


def _name_and_type(url, filename):
    """(name without its extension, extension with its dot, 'video' or 'image') of the file.
    Raises ImportRefused."""
    name = clean_text(filename, 1024) or unquote(urlsplit(url).path.rsplit('/', 1)[-1])
    stem, dot, extension = name.rpartition('.')
    extension = f'.{extension.lower()}'
    images = sorted(util.SUPPORTED_IMAGE_EXTENSIONS) if takes_images() else []
    if dot and extension[1:] in SUPPORTED_FILE_TYPES:
        kind = 'video'
    elif dot and extension in images:
        kind = 'image'
    else:
        supported = ', '.join(t.lstrip('.').upper() for t in (*SUPPORTED_FILE_TYPES, *images))
        raise ImportRefused('unsupported_type', f"That kind of file can't be saved. Fireshare takes {supported}.")
    return clean_text(stem, MAX_TITLE) or kind, extension, kind


def start(url, *, filename=None, title=None, credited_to=None, poster_key=None, poster_avatar=None,
          poster_source=None, make_profile=True, client_mtime=None, folder=None):
    """Start fetching a video or image, and return its MediaImport. With poster_key it goes
    under that person's profile (poster_profiles.py), named credited_to, with the picture
    at poster_avatar, or under the account linked to them. Without make_profile only such an
    account gets it, and the owner when there is none. It is saved in `folder`, or the upload folder. The same file asked for again is the same import while it runs, and
    while what it became is still in the library. Raises ImportRefused."""
    url = clean_url(url)
    stem, extension, kind = _name_and_type(url, filename)
    if poster_key is not None and not poster_profiles.is_key(poster_key):
        raise ImportRefused('bad_poster', "That isn't a key for whoever posted it.")
    user = owner()
    if user is None:
        raise ImportRefused('not_set_up', "This Fireshare hasn't been set up yet.", status=409)
    source = hashlib.sha256(urlsplit(url).path.encode()).hexdigest()
    # Two requests at once, in either worker, mustn't both see no import.
    with util.video_lock('import-start'):
        _tidy()
        again = _same(source)
        if again is not None:
            return again
        if MediaImport.query.filter(MediaImport.status.in_(ACTIVE)).count() >= MOST_AT_ONCE:
            raise ImportRefused('busy', 'Other files are being saved right now. Try again in a minute.', status=429)
        row = MediaImport(id=uuid.uuid4().hex, source=source, kind=kind, status='downloading', already_there=False,
                          created_at=datetime.utcnow())
        db.session.add(row)
        db.session.commit()
    app = current_app._get_current_object()
    threading.Thread(target=worker_hold.held(_run), daemon=True, args=(app, row.id, url, extension, kind), kwargs={
        'user_id': user.id, 'title': clean_text(title, MAX_TITLE) or stem,
        'credited_to': clean_text(credited_to, MAX_CREDIT), 'poster_key': poster_key,
        'poster_avatar': picture_url(poster_avatar), 'poster_source': clean_text(poster_source, 32),
        'make_profile': make_profile is not False, 'client_mtime': client_mtime, 'folder': clean_folder(folder)}).start()
    return row


def _same(source):
    for row in MediaImport.query.filter_by(source=source).order_by(MediaImport.created_at.desc()):
        if row.status in ACTIVE:
            return row
        if row.status == 'done' and _may_name(_media(row)):
            return row
    return None


def _tidy():
    """Drop what is too old to ask about, and fail what has stopped without saying so."""
    now = datetime.utcnow()
    MediaImport.query.filter(MediaImport.created_at < now - KEEP_ROWS).delete()
    _fail_stopped(now - LONGEST)
    db.session.commit()


def _fail_stopped(before):
    """Fail the imports started before this that aren't finished. Returns how many."""
    return MediaImport.query.filter(MediaImport.status.in_(ACTIVE), MediaImport.created_at < before).update(
        {'status': 'failed', 'error': 'interrupted', 'message': 'Saving that was interrupted. Try again.'})


def recover_interrupted(before):
    """At server start: fail what the last run left unfinished, and delete its files."""
    stopped = _fail_stopped(before)
    db.session.commit()
    if stopped:
        logger.info(f'Failed {stopped} import(s) the last server run left unfinished')
    # Another worker can have started one already: its file is left alone.
    going = {row.id for row in MediaImport.query.filter(MediaImport.status.in_(ACTIVE))}
    for file in _folder().glob('*'):
        if file.stem not in going:
            file.unlink(missing_ok=True)


def find(import_id):
    """The import with this id, or None."""
    row = db.session.get(MediaImport, import_id)
    if row is not None and row.status in ACTIVE and row.created_at < datetime.utcnow() - LONGEST:
        _tidy()
        db.session.refresh(row)
    return row


def to_json(row):
    out = {'id': row.id, 'status': row.status}
    if row.status == 'done':
        media = _media(row)
        out.update(kind=row.kind, media_id=row.media_id, url=f"/{'i' if row.kind == 'image' else 'w'}/{row.media_id}",
                   opens=_opens(media), already_there=row.already_there, profile=_profile_json(media))
    elif row.status == 'failed':
        out.update(error=row.error, message=row.message)
    return out


def _media(row):
    """The video or image an import became, or None once it is gone."""
    if row.kind == 'image':
        return Image.query.filter_by(image_id=row.media_id).first()
    return Video.query.filter_by(video_id=row.media_id).first()


def _opens(media):
    """Whether its link opens it for anyone. A private video's does; a private image's
    only for someone signed in."""
    if media is None or media.info is None:
        return False
    return not media.info.private if isinstance(media, Image) else _may_name(media)


def _profile_json(media):
    """The poster's profile a video or image is under, and whether everyone finds it there.
    None when it is under none. One that says who posted it is under none: it is the owner's,
    who can be linked to an account as well, as another person."""
    from .api.decorators import browse_requires_login
    user = media.uploader if media is not None else None
    if user is None or not user.poster_key or media.credited_to:
        return None
    return {'url': f'/u/{user.username}',
            'listed': bool(user.profile_public and not user.disabled and media.info and not media.info.private
                           and not browse_requires_login())}


# ---------------------------------------------------------------------------
# Fetching
# ---------------------------------------------------------------------------

def _folder():
    return Path(current_app.config['PATHS']['processed']) / 'imports'


def _run(app, import_id, url, extension, kind, **about):
    with app.app_context():
        file = _folder() / f'{import_id}{extension}'
        try:
            media_id, already_there = _bring_in(import_id, url, file, kind, **about)
            _set(import_id, status='done', media_id=media_id, already_there=already_there)
            logger.info(f"Import {import_id}: {'already had' if already_there else 'saved'} {kind} {media_id}")
        except ImportRefused as e:
            db.session.rollback()
            _set(import_id, status='failed', error=e.error, message=str(e)[:512])
            logger.info(f'Import {import_id} was refused: {e.error}')
        except Exception:
            db.session.rollback()
            logger.exception(f'Import {import_id} failed')
            _set(import_id, status='failed', error='failed', message=f"The {kind} couldn't be saved.")
        finally:
            file.unlink(missing_ok=True)


def _set(import_id, **values):
    MediaImport.query.filter_by(id=import_id).update(values)
    db.session.commit()


def _bring_in(import_id, url, file, kind, *, user_id, title, credited_to, poster_key, poster_avatar,
              poster_source, make_profile, client_mtime, folder):
    """Fetch the file and add it to the library: (its id, whether it was there already)."""
    from .api.helpers import load_config
    user = db.session.get(User, user_id)
    file.parent.mkdir(parents=True, exist_ok=True)
    if not make_profile and not poster_profiles.has_account(poster_key):
        poster_key = None
    _download(url, file, kind, poster_profiles.find(poster_key) or user)
    _set(import_id, status='saving')

    received = _check_image(file) if kind == 'image' else _check_video(file)
    # One at a time from here until it is listed, so two copies of one file can't both
    # find that the library doesn't have it.
    with util.video_lock('import-add'):
        there = _image_there(file) if kind == 'image' else _video_there(file, user, received)
        if there is not None:
            return there, True
        made = False
        # Asked again: the account can have gone while the file was fetched.
        if poster_key and not make_profile and not poster_profiles.has_account(poster_key):
            poster_key = None
        if poster_key:
            # The profile says whose it is, so the video or image doesn't.
            user, made = poster_profiles.for_poster(poster_key, credited_to, poster_source)
            credited_to = None
        user_id = user.id
        try:
            # A profile can have less room than its owner, whose was looked at before there was one.
            _refuse_if_no_room(kind, user, file.stat().st_size, 0, file.parent)
            about = {'user': user, 'title': title,
                     'folder': _usable(kind, folder) or load_config()['app_config']['admin_upload_folder_name'],
                     'source_kind': SOURCE, 'credited_to': credited_to, 'client_mtime': client_mtime}
            media_id = library_image.add(file, **about) if kind == 'image' else library_video.add(file, source_id=import_id, **about)
        except Exception as e:
            if made:
                poster_profiles.drop(user_id)
            if isinstance(e, library_video.LibraryVideoError):
                raise ImportRefused('no_room' if e.status == 507 else 'failed', str(e)) from e
            raise
    # Measured again at the next check, rather than a minute from now.
    storage_usage.invalidate()
    if poster_key:
        poster_profiles.set_picture(user_id, poster_avatar)
    _wait_for_poster(media_id, 'thumbnail.webp' if kind == 'image' else 'poster.jpg')
    return media_id, False


def _text(response):
    return response.get_data(as_text=True)


def _check_video(file):
    """Refuse what isn't a video, or is a larger one than is taken. Returns the hash it
    arrived with, when making it ready to stream changed the file."""
    from .api.upload import _faststart_upload, _reject_unreadable
    refused = _reject_unreadable(str(file))
    if refused is not None:
        raise ImportRefused('resolution' if refused.status_code == 413 else 'not_a_video', _text(refused))
    return _faststart_upload(str(file))


def _check_image(file):
    """Refuse what isn't a whole image, or is a larger one than is taken."""
    from PIL import Image as PILImage
    too_large = upload_limits.check_image(file)
    if too_large:
        raise ImportRefused('resolution', _text(too_large))
    try:
        with PILImage.open(file) as image:
            image.verify()
    except Exception as e:
        logger.info(f'An import is not an image Pillow reads: {type(e).__name__}')
        raise ImportRefused('not_an_image', "That file isn't an image Fireshare can read.") from None


def _deleted(kind):
    return ImportRefused('deleted', f'This {kind} was deleted from the library. Its owner can restore it from the trash.')


def _image_there(file):
    """The id of the image in the library this file is a copy of, or None."""
    from .api.image import _duplicate_of
    if trash.find('image', util.image_id(file)) is not None:
        raise _deleted('image')
    image = _duplicate_of(str(file), current_app.config['PATHS']['images'])
    return image.image_id if image is not None else None


def _video_there(file, user, received):
    """The id of the video in the library this file is a copy of, or None."""
    from .api.upload import _reject_duplicate
    duplicate = _reject_duplicate(str(file), uploader=user, received=received)
    if duplicate is None:
        return None
    answer = duplicate.get_json()
    if answer.get('error') == 'in_trash':
        raise _deleted('video')
    video = Video.query.filter_by(video_id=answer.get('video_id')).first()
    if not _may_name(video):
        raise ImportRefused('closed', "This video is already in the library, but its owner hasn't opened it to links.")
    return video.video_id


def _may_name(media):
    """Whether to say that this is in the library: not of a video whose own link its owner
    has closed, with a password or to all but the links they make."""
    if media is None or media.info is None:
        return False
    return isinstance(media, Image) or not (media.info.password_hash or media.info.links_only)


def _wait_for_poster(media_id, name):
    poster = Path(current_app.config['PATHS']['processed']) / 'derived' / media_id / name
    until = time.monotonic() + POSTER_SECONDS
    while time.monotonic() < until:
        try:
            if poster.stat().st_size:
                return
        except OSError:
            pass
        time.sleep(0.25)


def _refuse_if_no_room(kind, user, size, to_come, folder):
    """Raise ImportRefused when a file of `size` bytes, `to_come` of them not on the disk
    yet, is more than an upload may be or than there is room for."""
    for error, refused in (
            ('too_large', upload_limits.check_size(size, f'This {kind}')),
            ('no_room', upload_limits.check_disk(to_come, folder)),
            ('no_room', storage_usage.check_room(size))):
        if refused is not None:
            raise ImportRefused(error, _text(refused))
    if user_storage.check_room(size, user=user) is not None:
        # Whoever reads this may be neither that person nor signed in here.
        where = 'General' if user.profile_only else 'Users'
        raise ImportRefused('no_room', f"{user.name} has reached the storage limit of their account in this library. "
                                       f"An administrator can raise it in Settings > {where}.")


def _download(url, file, kind, user):
    """Fetch url into file. What goes wrong is said without the address, which is a secret."""
    try:
        with requests.get(url, stream=True, allow_redirects=False, timeout=(10, 30),
                          headers={'Accept-Encoding': 'identity'}) as response:
            if response.status_code != 200:
                logger.warning(f'An import was answered with {response.status_code}')
                if response.status_code in (403, 404, 410):
                    raise ImportRefused('gone', f'Discord no longer has that {kind}.')
                raise ImportRefused('unreachable', f"The {kind} couldn't be downloaded from Discord.")
            _save_body(response, file, kind, user)
    except requests.RequestException as e:
        logger.warning(f'An import could not be downloaded: {type(e).__name__}')
        raise ImportRefused('unreachable', f"The {kind} couldn't be downloaded from Discord.") from None


def _save_body(response, file, kind, user):
    declared = response.headers.get('Content-Length', '')
    declared = int(declared) if declared.isascii() and declared.isdigit() else None
    if declared is not None:
        _refuse_if_no_room(kind, user, declared, declared, file.parent)
    until = time.monotonic() + DOWNLOAD_SECONDS
    got = checked = 0
    with open(file, 'wb') as out:
        for chunk in response.iter_content(CHUNK):
            got += len(chunk)
            if declared is None and (checked == 0 or got - checked >= CHECK_EVERY):
                _refuse_if_no_room(kind, user, got, CHECK_EVERY, file.parent)
                checked = got
            if (declared is not None and got > declared) or time.monotonic() > until:
                raise ImportRefused('unreachable', f"The {kind} couldn't be downloaded from Discord.")
            out.write(chunk)
    if not got or (declared is not None and got != declared):
        raise ImportRefused('unreachable', f"The {kind} couldn't be downloaded from Discord.")
    if declared is None:
        _refuse_if_no_room(kind, user, got, 0, file.parent)
