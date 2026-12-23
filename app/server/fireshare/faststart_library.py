"""Faststart for the videos already in the library (Settings, Library tools).

Uploads are made faststart as they come in (util.faststart_in_place, with
FASTSTART_UPLOADS on). This job does the same for every video in the library whose
index is still at the end of its file, one at a time, in `fireshare
faststart-library`, which the Settings button starts in the background. Progress is
kept in a file in shared memory, as the game scan's is, so any worker can report it.

A video keeps its id, though its file's first 16 MB (which the id is the hash of)
change: the job records the new file's size and modified time on the video's row,
so scans recognise the file without hashing it again, and the new file's hash
(video_hashes), so a scan that does hash it (its modified time changed, or it was
moved) still finds the video it is. A database rebuilt from scratch by scanning the
files would give these videos new ids, and new links.

An original in the S3 bucket is checked there with a few small range reads; only
one that needs the change is fetched back, rewritten, and moved to the bucket again
straight away, over its old object, before the next video is fetched.
"""
import fcntl
import json
import os
import shutil
import tempfile
import time
from contextlib import contextmanager

from flask import current_app

from . import db, logger, remote_storage, upload_claims, util, video_hashes
from .jsonfile import write_json_atomic

_SHM_DIR = "/dev/shm" if os.path.isdir("/dev/shm") else tempfile.gettempdir()
STATE_PATH = os.path.join(_SHM_DIR, "fireshare_faststart_state.json")
LOCK_PATH = os.path.join(_SHM_DIR, "fireshare_faststart.lock")

# What each video came to, counted in the state.
OUTCOMES = ('remuxed', 'already', 'skipped', 'failed')

DEFAULT_STATE = {
    'is_running': False,
    'current': 0,
    'total': 0,
    **{k: 0 for k in OUTCOMES},
    'finished_at': None,
    'pid': None,
}


def _process_alive(pid):
    if not pid:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def read_state():
    """Progress of the run going on, or the last one, the same from every worker."""
    try:
        with open(STATE_PATH) as f:
            state = {**DEFAULT_STATE, **json.load(f)}
    except (OSError, ValueError):
        return dict(DEFAULT_STATE)
    if state['is_running'] and not _process_alive(state['pid']):
        state['is_running'] = False  # the run was killed, or the container restarted
    return state


def _write_state(state):
    write_json_atomic(STATE_PATH, state)


@contextmanager
def run_lock():
    """Held for the length of a run. Yields False straight away when another run
    holds it. The kernel lets it go when the process ends, however it ends."""
    fd = os.open(LOCK_PATH, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
            return
        yield True
    finally:
        os.close(fd)


def is_running():
    with run_lock() as free:
        return not free


def _remote_moov_before_mdat(row):
    """util.moov_before_mdat for an original in the bucket, read by range."""
    if not row.size:
        return None

    def read_at(offset, length):
        stream = remote_storage.open_range(row.key, offset, min(offset + length, row.size) - 1)
        try:
            return b''.join(stream)
        finally:
            stream.close()

    try:
        return util.moov_before_mdat_at(read_at, row.size)
    except Exception as e:
        logger.warning(f"Faststart: could not read {row.key} from the bucket: {e}")
        return None


def remux_video(video):
    """Make one video's original faststart, keeping its id. Returns one of OUTCOMES:
    `already` when it was faststart already, `skipped` when it can't be done here
    (not an MP4 or MOV, its file missing or unreadable, its path shared with another
    video, or no room on the disk to bring it back from the bucket)."""
    from .models import Video
    vid = video.video_id
    if util.FASTSTART_FORMATS.get((video.extension or '').lower()) is None:
        return 'skipped'
    local = current_app.config['PATHS']['video'] / video.path
    row = remote_storage.rows_for('video', vid).get('original')
    if local.is_file():
        if not remote_storage.is_own_original('video', vid, local):
            return 'skipped'
        before = util.moov_before_mdat(local)
    elif row is not None and remote_storage.enabled():
        before = _remote_moov_before_mdat(row)
    else:
        return 'skipped'
    if before is True:
        return 'already'
    if before is None:
        return 'skipped'
    # Scans know a file by its path, size and time; two rows at one path would leave
    # them hashing it, and finding a "new" video under the new hash.
    if db.session.query(Video.id).filter(Video.path == video.path, Video.video_id != vid).first():
        return 'skipped'

    fetched = False
    outcome = 'failed'
    # The lock keeps a transcode, a crop or the offload off the file meanwhile; the
    # claim keeps a scheduled scan from hashing it before its row has the new stats.
    with util.video_lock(vid):
        upload_claims.claim(local)
        try:
            if not local.is_file():
                row = remote_storage.rows_for('video', vid).get('original')
                if row is None or not row.size:
                    return 'skipped'
                folder = local.parent
                while not folder.exists() and folder != folder.parent:
                    folder = folder.parent
                # Room for the copy fetched back and the remuxed one beside it.
                if shutil.disk_usage(folder).free < 2 * row.size + util.FASTSTART_SPARE_BYTES:
                    logger.warning(f"Faststart skipped video {vid}: not enough free disk to bring it back")
                    return 'skipped'
                logger.info(f"Faststart: fetching video {vid} back from the bucket")
                remote_storage.download(row.key, local, mtime=row.mtime)
                fetched = True
            if util.faststart_in_place(local):
                st = local.stat()
                video.scan_size, video.scan_mtime_ns = st.st_size, st.st_mtime_ns
                try:
                    video_hashes.remember(util.video_id(local), vid)
                except OSError as e:
                    logger.warning(f"Faststart: could not hash the new file of video {vid}: {e}")
                row = remote_storage.rows_for('video', vid).get('original')
                if row is not None:
                    # No longer the bucket's copy: the offload uploads the new file over it.
                    row.mtime = None
                db.session.commit()
                outcome = 'remuxed'
            elif util.moov_before_mdat(local) is True:
                outcome = 'already'
        finally:
            upload_claims.release(local)
    if fetched or (outcome == 'remuxed' and row is not None):
        # Back to the bucket now, rather than once the whole run is done.
        remote_storage.offload_video_now(video)
    return outcome


def run():
    """Go through every video in the library. Returns the final state, or None when
    another run is going on."""
    from .models import Video
    with run_lock() as held:
        if not held:
            logger.info("Faststart: a run is already going on")
            return None
        ids = [vid for (vid,) in db.session.query(Video.video_id).order_by(Video.id)]
        state = {**DEFAULT_STATE, 'is_running': True, 'total': len(ids), 'pid': os.getpid()}
        _write_state(state)
        logger.info(f"Faststart: checking {len(ids)} video(s)")
        try:
            for i, vid in enumerate(ids, 1):
                video = Video.query.filter_by(video_id=vid).first()
                if video is None:  # deleted since the list was made
                    outcome = 'skipped'
                else:
                    try:
                        outcome = remux_video(video)
                    except Exception as e:
                        db.session.rollback()
                        logger.error(f"Faststart failed for video {vid}: {e}")
                        outcome = 'failed'
                state[outcome] += 1
                state['current'] = i
                _write_state(state)
        finally:
            state['is_running'] = False
            state['finished_at'] = time.time()
            _write_state(state)
        logger.info("Faststart: done, " + ", ".join(f"{state[k]} {k}" for k in OUTCOMES))
        return state
