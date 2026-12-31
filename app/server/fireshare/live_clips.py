"""Clips: a few seconds of a live stream or a saved one, kept as a video in the library.

From a saved stream (a VOD), a clip is a stream copy of a range of its file, read from
the S3 bucket by range when that is where it is.

From a stream that is on now, pressing Clip first makes a capture: the last 90 seconds
of what the viewer saw, copied out of the recording MediaMTX is writing (fmp4.py), so
the moment is safe while they trim it and type a title. The clip is then a range of the
capture. A capture is one file under <processed>/streams/captures/ with a JSON file
beside it (and a filmstrip, once the dialog asks for it), belongs to whoever pressed
Clip, and is deleted after an hour, or once its clip is saved.

Either way the clip becomes a library video like any other (library_video.add). It
belongs to whoever made it, and Video.source_user_id keeps whose stream it was: they are
credited, and may delete it.

Who may clip is the room's setting (LiveChannel.clips_by), see may_clip.
"""
import json
import math
import re
import shutil
import subprocess
import time
import uuid
from datetime import datetime, timedelta
from urllib.parse import quote

from . import db, features, fmp4, library_video, live_streaming as live, logger, permissions as P, util, website
from .models import LiveBroadcast, Video

# Who may clip a room's streams: accounts that can upload (and the streamer), only the
# streamer, or nobody.
CLIPS_BY = ('uploaders', 'me', 'nobody')
CLIPS_BY_DEFAULT = 'uploaders'

MIN_SECONDS = 5
MAX_SECONDS = 180
CAPTURE_SECONDS = 90
# How long an unused capture is kept, and how many one account may have: each new one
# past that pushes out its oldest.
KEEP_CAPTURE_SECONDS = 3600
CAPTURES_PER_ACCOUNT = 3
# The frame a viewer sees can be ahead of what the recording has on disk, by the second
# MediaMTX is still filling. How long to wait for it.
CATCH_UP_SECONDS = 4.0
# Frames in a capture's filmstrip, and the size of each.
STRIP_FRAMES = 12
STRIP_SIZE = (160, 90)
# Kept free on the disk after a capture.
SPARE_BYTES = 200 * 1024 * 1024

CAPTURE_ID_RE = re.compile(r'^[0-9a-f]{32}$')
STREAM_KINDS = ('vod', 'live')


class ClipError(Exception):
    """A clip that couldn't be made, with a message fit to show whoever asked."""

    def __init__(self, message, status=409):
        super().__init__(message)
        self.status = status


# ---------------------------------------------------------------------------
# Who may
# ---------------------------------------------------------------------------

def clips_by(ch):
    return ch.clips_by if ch is not None and ch.clips_by in CLIPS_BY else CLIPS_BY_DEFAULT


def may_clip(user, ch, live_broadcast=None):
    """Whether this visitor may clip the room's streams: 'yes', 'signin' when an account
    is all they lack, or None, when no button is shown.

    `live_broadcast` is the stream that is on, for a clip of that one. It needs to be
    recorded at all, and while "Save stream" is off only the streamer may clip it: they
    chose not to keep it."""
    if not features.enabled('live_clips'):
        return None
    who = clips_by(ch)
    signed_in = user is not None and getattr(user, 'is_authenticated', False)
    host = signed_in and ch is not None and ch.user_id == user.id
    if who == 'nobody':
        return None
    if live_broadcast is not None:
        if not live.vods_allowed() or live_broadcast.recording_stopped_at is not None:
            return None
        if not live_broadcast.save and not host:
            return None
    if host:
        return 'yes'
    if who == 'me':
        return None
    if not signed_in:
        # Signing in to a website for administrators only gets nobody else further.
        return None if website.admins_only() else 'signin'
    return 'yes' if user.can(P.UPLOAD) else None


def is_streamer_of(user, video):
    """Whether the video is a clip of this account's stream."""
    return bool(user is not None and getattr(user, 'is_authenticated', False)
                and video.source_kind in STREAM_KINDS
                and video.source_user_id is not None and video.source_user_id == user.id)


def may_delete(user, video):
    """Whether this account may delete the video: as anyone may what is theirs, or as the
    streamer it is a clip of."""
    return bool(user is not None and getattr(user, 'is_authenticated', False)
                and (user.can_modify(video, 'delete') or is_streamer_of(user, video)))


def must_stay_private(user, video):
    """Whether this account may not make the video public: it is a clip from a room that
    is private, and they are neither its streamer nor an administrator."""
    if video.source_kind not in STREAM_KINDS or video.source_user_id is None:
        return False
    if user.admin or video.source_user_id == user.id:
        return False
    ch = live.channel_of(video.source_user_id)
    return ch is not None and ch.access == 'private'


# ---------------------------------------------------------------------------
# Captures
# ---------------------------------------------------------------------------

def captures_dir(app=None):
    return live.live_root(app) / 'captures'


def _read_capture(path):
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) and path.with_suffix('.mp4').is_file() else None


def find_capture(capture_id, user):
    """An account's own capture, or None."""
    if not CAPTURE_ID_RE.match(capture_id or ''):
        return None
    data = _read_capture(captures_dir() / f'{capture_id}.json')
    return data if data is not None and data.get('user_id') == user.id else None


def capture_file(capture):
    return captures_dir() / f"{capture['id']}.mp4"


def strip_file(capture):
    """The capture's filmstrip, made the first time it is asked for, or None. The dialog
    would otherwise draw it from a second copy of the video, whose download competes with
    the one being played."""
    out = captures_dir() / f"{capture['id']}.jpg"
    if not out.is_file() and not util.create_filmstrip(capture_file(capture), out, capture['duration'],
                                                       STRIP_FRAMES, STRIP_SIZE):
        return None
    return out


def drop_capture(capture_id, app=None):
    for suffix in ('.json', '.mp4', '.jpg'):
        (captures_dir(app) / f'{capture_id}{suffix}').unlink(missing_ok=True)


def tidy(app=None, now=None):
    """Delete the captures nobody used in an hour, and what a crash left behind."""
    now = now or time.time()
    try:
        old = [p for p in captures_dir(app).iterdir() if now - p.stat().st_mtime > KEEP_CAPTURE_SECONDS]
    except OSError:
        return 0
    for p in old:
        try:
            p.unlink(missing_ok=True)
        except OSError as e:
            logger.warning(f"Live: could not delete the unused capture {p.name}: {e}")
    return len(old)


def _make_space_for(user):
    """Leave room for one more capture of this account's."""
    mine = []
    for path in captures_dir().glob('*.json'):
        data = _read_capture(path)
        if data is not None and data.get('user_id') == user.id:
            mine.append((data.get('made_at') or 0, data['id']))
    for _, capture_id in sorted(mine)[:max(0, len(mine) - CAPTURES_PER_ACCOUNT + 1)]:
        drop_capture(capture_id)


def _recorded_until(files, moment):
    """The recorded files as [(when it started, Recording)], read once `moment` is in
    them, or as far as they go after CATCH_UP_SECONDS. Only those that can hold any of
    the capture are read."""
    until = time.monotonic() + CATCH_UP_SECONDS
    earliest = moment - timedelta(seconds=CAPTURE_SECONDS)
    while True:
        listed = files()
        starts = [live.segment_start(p) for p in listed]
        found = []
        for i, (path, began) in enumerate(zip(listed, starts)):
            if began > moment or (i + 1 < len(starts) and starts[i + 1] <= earliest):
                continue
            try:
                recording = fmp4.Recording(path)
            except (OSError, fmp4.Mp4Error) as e:
                logger.warning(f"Live: could not read the recording {path.name}: {e}")
                continue
            if recording.fragments:
                found.append((began, recording))
        if found and found[-1][0] + timedelta(seconds=found[-1][1].duration) >= moment:
            return found
        if time.monotonic() >= until:
            return found
        time.sleep(0.25)


def capture(user, b, moment):
    """Keep the 90 seconds before `moment` (naive UTC, the frame the viewer saw) of the
    stream that is on, and return the capture: {id, duration, size, start, …}."""
    moment = min(moment, datetime.utcnow())
    if moment <= b.started_at:
        raise ClipError("The stream only just started. Try again in a few seconds.")
    tidy()
    folder = captures_dir()
    folder.mkdir(parents=True, exist_ok=True)
    _make_space_for(user)
    path = live.broadcast_path(b)
    found = _recorded_until(lambda: live.recording_segments(path, b.started_at, None, exact=(b.part or 1) > 1),
                            moment)
    if not found:
        raise ClipError("This stream isn't being recorded, so it can't be clipped.")
    earliest = moment - timedelta(seconds=CAPTURE_SECONDS)
    capture_id = uuid.uuid4().hex
    pieces, first = [], None
    out = folder / f'{capture_id}.mp4'
    made = False
    try:
        for i, (began, recording) in enumerate(found):
            if shutil.disk_usage(folder).free < SPARE_BYTES:
                raise ClipError("The server is out of disk space, so this couldn't be clipped.", 507)
            piece = folder / f'{capture_id}.{i}.part.mp4'
            pieces.append(piece)
            got = fmp4.copy_range(recording, (earliest - began).total_seconds(),
                                  (moment - began).total_seconds(), piece)
            if got is None:
                pieces.pop()
                piece.unlink(missing_ok=True)
                continue
            if first is None:
                first = began + timedelta(seconds=got[0])
        if not pieces:
            raise ClipError("The stream only just started. Try again in a few seconds.")
        if not _join(pieces, out):
            raise ClipError("The last moments couldn't be read from the recording. Try again.", 500)
        duration = live._probe(out)[0]
        if not duration or duration < MIN_SECONDS:
            raise ClipError("The stream only just started. Try again in a few seconds.")
        data = {
            'id': capture_id, 'user_id': user.id, 'broadcast_id': b.id, 'made_at': time.time(),
            'duration': duration, 'size': out.stat().st_size,
            # Where in the stream it starts, on the clock its chat replays by.
            'start': max(0.0, (first - b.started_at).total_seconds() - (b.gap_ms or 0) / 1000),
            'at': first.isoformat(),
        }
        (folder / f'{capture_id}.json').write_text(json.dumps(data))
        made = True
        logger.info(f"Live: captured {duration:.0f} s of broadcast {b.id} for {user.username}")
        return data
    finally:
        for piece in pieces:
            piece.unlink(missing_ok=True)
        if not made:
            out.unlink(missing_ok=True)


def _join(pieces, out):
    """Make the pieces into one ordinary MP4 that starts playing before it is all there."""
    cmd = ['ffmpeg', '-hide_banner', '-loglevel', 'error', '-y']
    listing = None
    if len(pieces) == 1:
        cmd += ['-i', str(pieces[0])]
    else:
        # The streamer dropped out and came back, or MediaMTX started its next file.
        listing = out.with_suffix('.txt')
        listing.write_text(''.join("file '{}'\n".format(str(p).replace("'", "'\\''")) for p in pieces))
        cmd += ['-f', 'concat', '-safe', '0', '-i', str(listing)]
    cmd += ['-c', 'copy', '-movflags', '+faststart', str(out)]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError) as e:
        logger.error(f"Live: could not make a capture: {e}")
        return False
    finally:
        if listing is not None:
            listing.unlink(missing_ok=True)
    if result.returncode != 0 or not out.is_file():
        logger.error(f"Live: could not make a capture: {(result.stderr or '').strip()[-500:]}")
        return False
    return True


# ---------------------------------------------------------------------------
# Clips
# ---------------------------------------------------------------------------

def read_range(body, duration):
    """(start, end) in seconds from a request, checked against what it is a clip of."""
    try:
        start, end = float(body.get('start')), float(body.get('end'))
    except (TypeError, ValueError):
        raise ClipError('Say where the clip starts and ends.', 400)
    if not (math.isfinite(start) and math.isfinite(end)):
        raise ClipError('Say where the clip starts and ends.', 400)
    start = max(0.0, start)
    end = min(end, duration) if duration else end
    # A little over is a rounding error, not a longer clip.
    if end - start < MIN_SECONDS - 0.5:
        raise ClipError(f'A clip is at least {MIN_SECONDS} seconds.', 400)
    if end - start > MAX_SECONDS + 0.5:
        raise ClipError(f'A clip is at most {MAX_SECONDS // 60} minutes.', 400)
    return start, end


def make(user, b, source, start, end, *, title, private, kind, stream_start, size=None, game_id=None):
    """Cut `start` to `end` (seconds) out of `source`, a file or a URL, and add it to the
    library as this account's. `stream_start` is where in the stream `source` begins.
    Returns the new video's id."""
    from .api.helpers import load_config
    folder = live.live_root() / 'clips'
    folder.mkdir(parents=True, exist_ok=True)
    made = folder / f'{uuid.uuid4().hex}.mp4'
    try:
        if size:
            library_video.check_room(user, size)
        if not util.create_video_crop(source, made, start, end,
                                      extra=['-map', '0:v:0', '-map', '0:a?', *library_video.unique_args()]):
            raise ClipError("The clip couldn't be cut from the stream.", 500)
        at = stream_start + start
        # The moment it shows is its recorded date, not when someone got round to clipping it.
        moment = b.started_at + timedelta(seconds=at)
        video_id = library_video.add(
            made, user=user, title=title, folder=load_config()['app_config']['admin_upload_folder_name'],
            source_kind=kind, source_id=b.id, source_start=round(at, 3), private=private, game_id=game_id,
            client_mtime=(moment - datetime(1970, 1, 1)).total_seconds())
    except library_video.LibraryVideoError as e:
        raise ClipError(str(e), e.status) from e
    finally:
        made.unlink(missing_ok=True)
    logger.info(f"Live: {user.username} clipped {end - start:.0f} s of broadcast {b.id} as {video_id}")
    return video_id


def clips_of(ch):
    """The query for every clip of a room's streams."""
    return Video.query.filter(Video.source_kind.in_(STREAM_KINDS), Video.source_user_id == ch.user_id,
                              Video.available.is_(True))


def source_json(video, user, token=None):
    """Where a clip came from, for its Watch page, or None for a video that isn't one.

    state: 'vod' (the stream was saved: `url` opens it at the clip's moment), 'live' (it
    is still on), 'saving' (it just ended), or 'gone' (it was deleted or never saved, or
    this visitor may not open its room, whose title isn't given either)."""
    if video.source_kind not in STREAM_KINDS:
        return None
    from .models import User
    host = db.session.get(User, video.source_user_id) if video.source_user_id is not None else None
    out = {'streamer': live.streamer_json(host), 'state': 'gone'}
    b = db.session.get(LiveBroadcast, video.source_id) if video.source_id else None
    if b is None or host is None or not live.enabled():
        return out
    ch = live.channel_of(host.id)
    if ch is None or not live.room_access(user, ch, token):
        return out
    # A private room's link, for someone who came with it.
    key = f'?t={quote(token)}' if live.opens_private_room(ch, token) else ''
    room = f'/live/{host.username}{key}'
    if b.status == 'ready':
        at = max(0, int(video.source_start or 0))
        return {**out, 'state': 'vod', 'title': b.title or 'Untitled stream', 'at': at,
                'url': f"/live/vod/{b.id}{key}{'&' if key else '?'}at={at}",
                'poster_url': f'/api/live-stream/vods/{b.id}/poster{key}'}
    if b.status == 'live':
        return {**out, 'state': 'live', 'title': b.title or f'{live.display_name(host)} stream', 'url': room}
    if b.status == 'processing' and b.save:
        return {**out, 'state': 'saving', 'title': b.title or 'Untitled stream', 'url': room}
    return out
