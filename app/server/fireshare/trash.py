"""The trash: how a video or image is deleted, brought back, and deleted for good.

Every delete goes through delete(). With a retention of 0 days that is purge(), and the
item is gone at once. Otherwise it is trash(): the row is marked (deleted_at), which
hides it and everything about it from every query (models._hide_trashed), and its files
move out of the way:

  <library>/.fireshare-trash/<id>/<file name>     the original
  <processed>/.fireshare-trash/<kind>-<id>/       its derived/<id> folder

Both are renames on the same volume, so a large file goes at once. The derived folder
moves too because nginx serves derived/ itself, posters without asking anyone. A file
that is only in the S3 bucket stays there until the purge; nothing links to it, since
every link is made from a row that is now hidden.

restore() undoes all of it. The rows about the item (title, edits, tags, collections,
views, comments) were never touched, so they come back with it.

purge_due() deletes what has waited longer than the retention. It runs on a
timer (schedule.py), never when the setting is saved.
"""
import math
import os
import secrets
import shutil
from collections import namedtuple
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path

from flask import current_app

from . import db, logger
from .constants import DEFAULT_CONFIG, TRASH_DIR


class TrashError(Exception):
    """Something that couldn't be moved, with a message fit to show whoever asked."""


Kind = namedtuple('Kind', 'name model id_name rows links')


def kind(name):
    """The tables and folders of 'video' or 'image'."""
    from . import models
    if name == 'video':
        return Kind('video', models.Video, 'video_id', models.VIDEO_ROWS, 'video_links')
    if name == 'image':
        return Kind('image', models.Image, 'image_id', models.IMAGE_ROWS, 'image_links')
    raise ValueError(f"unknown kind {name!r}")


def _kind_of(row):
    from .models import Video
    return kind('video' if isinstance(row, Video) else 'image')


def _id(row):
    return getattr(row, _kind_of(row).id_name)


@contextmanager
def included():
    """Queries inside this block see what is in the trash too. For the trash itself, and
    for any code that treats "no row" as "nothing needs this"."""
    from .models import TRASH_INCLUDED
    info = db.session.info
    info[TRASH_INCLUDED] = info.get(TRASH_INCLUDED, 0) + 1
    try:
        yield
    finally:
        info[TRASH_INCLUDED] -= 1


# ---------------------------------------------------------------------------
# The setting
# ---------------------------------------------------------------------------

DEFAULT_RETENTION_DAYS = DEFAULT_CONFIG['app_config']['trash_retention_days']


def _saved_retention_days():
    """The setting, or None when config.json can't be read or holds something else."""
    from .api.helpers import load_config
    try:
        days = load_config().get('app_config', {}).get('trash_retention_days', DEFAULT_RETENTION_DAYS)
        days = int(days)
    except Exception:
        return None
    return days if days >= 0 else None


def retention_days():
    """How long the trash keeps things, in days. 0: there is no trash. A setting that
    can't be read counts as the default, never as 0, which deletes for good."""
    days = _saved_retention_days()
    return DEFAULT_RETENTION_DAYS if days is None else days


# ---------------------------------------------------------------------------
# Finding things
# ---------------------------------------------------------------------------

def holds(media_id):
    """Whether a video or image with this id is in the trash."""
    return any(
        db.session.execute(
            db.select(k.model.__table__.c.id)
            .where(k.model.__table__.c[k.id_name] == media_id, k.model.__table__.c.deleted_at.isnot(None))
            .limit(1)).first() is not None
        for k in (kind('video'), kind('image')))


def find(kind_name, media_id):
    """The trashed video or image with this id, or None."""
    k = kind(kind_name)
    with included():
        return k.model.query.filter(getattr(k.model, k.id_name) == media_id, k.model.deleted_at.isnot(None)) \
            .order_by(k.model.id).first()


def find_by_hash(file_hash):
    """The trashed video a file with this hash is, or None: video_hashes.find for the trash."""
    from . import video_hashes
    if not file_hash:
        return None
    with included():
        video = video_hashes.find(file_hash)
    return video if video is not None and video.deleted_at is not None else None


def items(kind_name, deleted_by=None):
    """What is in the trash, newest first, for one account or for everyone (None). Each
    row's info and uploader are loaded with it."""
    model = kind(kind_name).model
    with included():
        query = model.query.filter(model.deleted_at.isnot(None))
        if deleted_by is not None:
            query = query.filter(model.deleted_by == deleted_by)
        return query.order_by(model.deleted_at.desc(), model.id.desc()).all()


def file_of(row):
    """Where a trashed item's original waits, or None when it has no local file."""
    root = _library_root(_kind_of(row))
    return root / row.trash_path if root is not None and row.trash_path else None


def derived_of(row):
    """The folder a trashed item's posters and transcodes wait in."""
    return _trashed_derived(_kind_of(row), _id(row))


def in_trash_folder(path, root):
    """Whether a path under root is inside a trash folder, for anything that walks the
    library or takes a folder name from a request."""
    try:
        return TRASH_DIR in Path(path).relative_to(root).parts
    except ValueError:
        return False


def _library_root(k):
    paths = current_app.config['PATHS']
    root = paths['video'] if k.name == 'video' else paths.get('images')
    return Path(root) if root else None


def _derived(media_id):
    return Path(current_app.config['PATHS']['processed']) / 'derived' / media_id


def _trashed_derived(k, media_id):
    return Path(current_app.config['PATHS']['processed']) / TRASH_DIR / f'{k.name}-{media_id}'


def _links(k, row):
    return Path(current_app.config['PATHS']['processed']) / k.links / f'{_id(row)}{row.extension}'


# ---------------------------------------------------------------------------
# Deleting
# ---------------------------------------------------------------------------

def delete(row, by=None):
    """Delete a video or image: into the trash, or for good when the trash is off.
    `by` is the account deleting it. Commits. True when it went to the trash."""
    if retention_days() > 0:
        trash(row, by)
        return True
    purge(row)
    return False


def trash(row, by=None):
    """Move a video or image to the trash, and commit. Raises TrashError, with the item
    as it was, when its files can't be moved."""
    from .api.helpers import cancel_pending_transcode_jobs
    from .models import MediaFolder
    k = _kind_of(row)
    media_id, folder_id = _id(row), row.folder_id
    table = k.model.__table__
    undo = []
    try:
        # Marked first: this takes the database's write lock, so two requests deleting
        # the same item can't both move its files. By id, for a library that still
        # lists it twice (duplicates.py).
        marked = db.session.execute(
            db.update(table)
            .where(table.c[k.id_name] == media_id, table.c.deleted_at.is_(None))
            .values(deleted_at=datetime.utcnow(), deleted_by=by.id if by is not None else None,
                    trash_path=None, folder_id=None)).rowcount
        if not marked:
            db.session.rollback()
            return
        if k.name == 'video':
            cancel_pending_transcode_jobs(media_id)
        trash_path = _move_original_out(k, row, undo)
        if trash_path:
            db.session.execute(db.update(table).where(table.c.id == row.id).values(trash_path=trash_path))
        _move_derived_out(k, media_id, undo)
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        for put_back in reversed(undo):
            try:
                put_back()
            except OSError as failed:
                logger.error(f"Could not put {k.name} {media_id} back after a failed delete: {failed}")
        if isinstance(e, OSError):
            logger.error(f"Could not move {k.name} {media_id} to the trash: {e}")
            raise TrashError("Its file couldn't be moved to the trash.") from e
        raise

    logger.info(f"Moved {k.name} {media_id} to the trash" + (f" for '{by.username}'" if by is not None else ''))
    _unlink(_links(k, row))
    if k.name == 'video':
        _stop_streaming(media_id)
    MediaFolder.cleanup_if_orphaned(folder_id, k.model)


def _move_original_out(k, row, undo):
    """Move the original into the trash folder. Returns its new path from the library
    root, or None when there is no local file of its own to move."""
    from . import remote_storage
    root = _library_root(k)
    if root is None:
        return None
    source = root / row.path
    if not os.path.lexists(source):
        return None
    if not remote_storage.is_own_original(k.name, _id(row), source):
        logger.warning(f"Left {source} in place: it is another {k.name}'s file, not {_id(row)}'s")
        return None
    # In the library's own root when that is the same volume. A folder mounted or linked
    # in from another disk gets a trash folder of its own, so nothing is ever copied.
    for base in dict.fromkeys((root, source.parent)):
        folder = base / TRASH_DIR / _id(row)
        if folder.exists():
            folder = folder.with_name(f'{_id(row)}-{secrets.token_hex(4)}')
        target = folder / source.name
        try:
            folder.mkdir(parents=True)
            os.rename(source, target)
        except OSError as e:
            _remove_empty(folder)
            error = e
            continue
        undo.append(lambda: (os.rename(target, source), _remove_empty(folder)))
        return target.relative_to(root).as_posix()
    raise error


def _move_derived_out(k, media_id, undo):
    source, target = _derived(media_id), _trashed_derived(k, media_id)
    if not source.exists():
        return
    if target.exists():
        # Left by a purge that couldn't finish.
        shutil.rmtree(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    os.rename(source, target)
    undo.append(lambda: os.rename(target, source))


def _remove_empty(folder):
    """Remove an item's folder in the trash, and the trash folder once it is empty."""
    for path in (folder, folder.parent):
        try:
            path.rmdir()
        except FileNotFoundError:
            continue
        except OSError:
            return


def _unlink(path):
    try:
        path.unlink()
    except FileNotFoundError:
        pass
    except OSError as e:
        logger.warning(f"Could not remove {path}: {e}")


def _stop_streaming(video_id):
    """Drop a video's live transcode, and any ffmpeg still making it."""
    from . import live_transcode
    try:
        live_transcode.purge_video(video_id)
    except Exception as e:
        logger.error(f"Could not remove the live transcodes of video {video_id}: {e}")


# ---------------------------------------------------------------------------
# Restoring
# ---------------------------------------------------------------------------

def restore(row, found=None):
    """Bring a trashed video or image back, and commit. It returns to its own folder and
    name, or beside whatever has taken that name since.

    `found` is a library path where the same file has turned up again (a scan found it,
    put back by hand): the item takes that file, and the trash's copy is dropped."""
    from . import remote_storage
    from .api.helpers import get_or_create_media_folder, unique_media_path
    k = _kind_of(row)
    media_id, root, table = _id(row), _library_root(k), k.model.__table__
    waiting = file_of(row)
    if waiting is not None and not waiting.is_file():
        logger.warning(f"The file of {k.name} {media_id} is no longer in the trash: {waiting}")
        waiting = None
    undo = []
    try:
        claimed = db.session.execute(
            db.update(table).where(table.c[k.id_name] == media_id, table.c.deleted_at.isnot(None))
            .values(deleted_at=None, deleted_by=None, trash_path=None)).rowcount
        if not claimed:
            db.session.rollback()
            return
        path = row.path
        if found is not None:
            path = Path(found).as_posix()
        elif waiting is not None:
            home = root / row.path
            home.parent.mkdir(parents=True, exist_ok=True)
            home = _free_path(k, row, root, home, unique_media_path)
            os.rename(waiting, home)
            undo.append(lambda: (waiting.parent.mkdir(parents=True, exist_ok=True), os.rename(home, waiting)))
            path = home.relative_to(root).as_posix()
        top_level = path.split('/', 1)[0] if '/' in path else None
        folder = get_or_create_media_folder(top_level, k.name) if top_level else None
        here = (found is not None or waiting is not None or remote_storage.has_original(k.name, media_id)
                or (root is not None and (root / path).is_file()))
        db.session.execute(db.update(table).where(table.c.id == row.id).values(
            path=path, folder_id=folder.id if folder else None, available=here))
        _move_derived_back(k, media_id, undo)
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        for put_back in reversed(undo):
            try:
                put_back()
            except OSError as failed:
                logger.error(f"Could not return {k.name} {media_id} to the trash after a failed restore: {failed}")
        if isinstance(e, OSError):
            logger.error(f"Could not restore {k.name} {media_id}: {e}")
            raise TrashError("Its file couldn't be moved back to the library.") from e
        raise

    db.session.refresh(row)
    logger.info(f"Restored {k.name} {media_id} from the trash to {row.path}")
    if waiting is not None:
        if found is not None:
            _drop_or_return(k, waiting, root, root / found)
        _remove_empty(waiting.parent)
    if here:
        _link(k, row, root)
        remote_storage.queue(k.name, media_id)


def _free_path(k, row, root, home, unique_media_path):
    """home, or a free name beside it. The item's own row still holds the path, so the
    other rows are asked here."""
    model = k.model
    taken = os.path.lexists(home) or db.session.query(model.id).filter(
        model.path == row.path, model.id != row.id).first() is not None
    if not taken:
        return home
    return Path(unique_media_path(k.name, root, home.parent, home.name))


def _move_derived_back(k, media_id, undo):
    from .api.helpers import remove_derived_dir
    source, target = _trashed_derived(k, media_id), _derived(media_id)
    if not source.exists():
        return
    # A job that was running when it was deleted can have made the folder again.
    error = remove_derived_dir(target)
    if error:
        raise OSError(error)
    os.rename(source, target)
    _remove_empty(source)
    undo.append(lambda: (source.parent.mkdir(parents=True, exist_ok=True), os.rename(target, source)))


def _drop_or_return(k, waiting, root, found):
    """The trash's copy of an item that took another file. The same size as that file, it
    is the same file, and goes. An id covers a file's first 16 MB only, so a copy of
    another size goes back into the library rather than being lost."""
    try:
        if waiting.stat().st_size == found.stat().st_size:
            waiting.unlink()
            return
        from .api.helpers import unique_media_path
        kept = unique_media_path(k.name, root, found.parent, waiting.name)
        os.rename(waiting, kept)
        logger.warning(f"Kept {kept}: it starts the same as {found}, but is another size")
    except OSError as e:
        logger.error(f"Could not clear {waiting} from the trash: {e}")


def _link(k, row, root):
    link = _links(k, row)
    try:
        link.parent.mkdir(parents=True, exist_ok=True)
        if os.path.lexists(link):
            link.unlink()
        os.symlink((root / row.path).absolute(), link)
    except OSError as e:
        logger.error(f"Could not link {k.name} {_id(row)}: {e}")


# ---------------------------------------------------------------------------
# For good
# ---------------------------------------------------------------------------

def purge(row, deleted_before=None):
    """Delete a video or image for good, trashed or not, and commit. False when it was
    gone already or, with deleted_before, was restored or trashed again since."""
    from . import storage_usage, video_hashes
    from .api.helpers import cancel_pending_transcode_jobs, delete_video_files, remove_derived_dir
    from .models import MediaFolder
    k = _kind_of(row)
    model = k.model
    media_id, folder_id, trashed = _id(row), row.folder_id, row.deleted_at is not None
    root = _library_root(k)
    original = file_of(row) if trashed else (root / row.path if root is not None else None)
    link = _links(k, row)
    derived = _trashed_derived(k, media_id) if trashed else _derived(media_id)

    with included():
        mine = [getattr(model, k.id_name) == media_id,
                model.deleted_at.isnot(None) if trashed else model.deleted_at.is_(None)]
        if deleted_before is not None:
            mine.append(model.deleted_at < deleted_before)
        # The row first, by what it was just seen as: a restore in between wins. Through
        # the model, so the S3 tidy-up hears of it (remote_storage._watch_deletions).
        if not model.query.filter(*mine).delete(synchronize_session=False):
            db.session.rollback()
            return False
        for child in k.rows:
            child.query.filter(getattr(child, k.id_name) == media_id).delete(synchronize_session=False)
        if k.name == 'video':
            cancel_pending_transcode_jobs(media_id)
            video_hashes.forget(media_id)
        db.session.commit()
    db.session.expunge(row)

    if not trashed:
        MediaFolder.cleanup_if_orphaned(folder_id, model)
    if original is not None and trashed:
        _unlink(original)
        _remove_empty(original.parent)
        original = None
    # delete_video_files does everything else a video or an image leaves on disk. It is
    # given a path that isn't there when the original is already gone.
    delete_video_files(media_id, original or link.parent / '.none', link, derived, media_type=k.name)
    if trashed:
        _remove_empty(derived)
        # A job that was running when it was deleted can have made its folder again.
        error = remove_derived_dir(_derived(media_id))
        if error:
            logger.error(f"Could not remove what a late job made for {k.name} {media_id}: {error}")
    if k.name == 'video':
        # The MP4 made beside an .mkv's link for browsers to play.
        for web_copy in link.parent.glob(f'{media_id}-*.mp4'):
            _unlink(web_copy)
    storage_usage.invalidate()
    logger.info(f"Deleted {k.name} {media_id}")
    return True


def count_due(rows, days, now=None):
    """How many of these trashed rows a retention of `days` would delete now."""
    before = (now or datetime.utcnow()) - timedelta(days=days)
    return sum(1 for row in rows if row.deleted_at < before)


def purge_due(now=None):
    """Delete for good everything that has been in the trash longer than the setting
    keeps it. Returns how many items went."""
    days = _saved_retention_days()
    if days is None:
        # Not a guess to make: it could be shorter than what was chosen.
        logger.warning("Skipped emptying the trash: the setting could not be read")
        return 0
    before = (now or datetime.utcnow()) - timedelta(days=days)
    gone = 0
    for name in ('video', 'image'):
        for row in [r for r in items(name) if r.deleted_at < before]:
            try:
                gone += bool(purge(row, deleted_before=before))
            except Exception as e:
                db.session.rollback()
                logger.error(f"Could not delete a {name} from the trash: {e}")
    if gone:
        logger.info(f"Deleted {gone} item(s) that had been in the trash for more than {days} day(s)")
    return gone


# ---------------------------------------------------------------------------
# What people are told
# ---------------------------------------------------------------------------

def may_see(row, user):
    """Whether this user finds an item in the trash, and may restore it: administrators,
    everything; anyone else, what they deleted themselves. Not everything they uploaded:
    an administrator may have removed it on purpose."""
    if not user.is_authenticated:
        return False
    return bool(user.admin) or (row.deleted_by is not None and row.deleted_by == user.id)


def size_of(row):
    """The bytes an item's original takes up."""
    if row.scan_size is not None:
        return row.scan_size
    path = file_of(row)
    try:
        return path.stat().st_size if path is not None else 0
    except OSError:
        return 0


def trash_json(row, users=None):
    """An item as the Trash page shows it. users is {id: User}, for who deleted it, when
    the caller has many to look up."""
    from .models import User
    k = _kind_of(row)
    media_id, info = _id(row), row.info
    days = retention_days()
    due = row.deleted_at + timedelta(days=days)
    left = (due - datetime.utcnow()).total_seconds() / 86400
    if row.deleted_by is None:
        deleter = None
    else:
        deleter = users.get(row.deleted_by) if users is not None else db.session.get(User, row.deleted_by)
    data = {
        'type': k.name,
        'id': media_id,
        'title': (info.title if info else None) or Path(row.path).stem,
        'filename': Path(row.path).name,
        'folder': Path(row.path).parent.as_posix() if '/' in row.path else '',
        'size': size_of(row),
        'width': info.width if info else None,
        'height': info.height if info else None,
        'private': bool(info.private) if info else True,
        'deleted_at': row.deleted_at.isoformat() + 'Z',
        # The days left, rounded up: "1" until the moment it goes.
        'days_left': max(0, math.ceil(left)),
        'deleted_by': deleter.mention_json() if deleter else None,
        'uploader': row.uploader.mention_json() if row.uploader else None,
        'poster_url': f'/api/trash/{k.name}/{media_id}/poster',
    }
    if k.name == 'video':
        data['duration'] = round(info._cropped_duration()) if info and info.duration else 0
    return data


def in_trash_json(rows, user):
    """The answer to an upload of files that are in the trash. Whoever may restore them is
    told what they are, and offered that. Anyone else learns only that they were deleted,
    and can't put them back by uploading them."""
    noun = kind_label(rows)
    if all(may_see(row, user) for row in rows):
        return {
            'error': 'in_trash', 'can_restore': True,
            'message': f"{noun} in the trash. Restore {'it' if len(rows) == 1 else 'them'} instead of uploading again.",
            'items': [trash_json(row) for row in rows],
        }
    return {
        'error': 'in_trash', 'can_restore': False, 'items': [trash_json(row) for row in rows if may_see(row, user)],
        'message': f"{noun.replace(' is', ' was').replace(' are', ' were')} deleted from this server. "
                   "An administrator can restore " + ('it.' if len(rows) == 1 else 'them.'),
    }


def kind_label(rows):
    name = _kind_of(rows[0]).name
    return f'This {name} is' if len(rows) == 1 else f'These {len(rows)} {name}s are'
