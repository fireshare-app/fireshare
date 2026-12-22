"""Choosing the audio track while watching.

A recording can hold several: the game, the microphone, a voice call. A video plays one of
them, and a viewer may be offered the others its owner ticked (VideoInfo.viewer_tracks).
None is ever offered before that: a voice track is often something its owner doesn't
realize is in the file.

Most browsers can't change tracks inside a file. Picking one plays a copy of the same
picture with that track instead, copied stream by stream, not encoded, the first time
someone asks for it:

    <PROCESSED_DIRECTORY>/audio-tracks/<video id>/<quality>-<track>-<hash>.mp4

The hash changes with everything the copy is made from: a new crop, edit or tone map makes
new copies, and an old name is no longer served (current_path). Copies are dropped, the one
watched longest ago first, once they take more than app_config's audio_track_cache_gb.
"""
import hashlib
import json
import os
import shutil
import subprocess as sp
import threading
import time
from pathlib import Path

from flask import current_app

from . import features, logger, remote_storage, util, video_edit
from .constants import DEFAULT_CONFIG

DIR = 'audio-tracks'
QUALITIES = ('source', 'sdr', '1080p', '720p', '480p')
# Copied as they are, since every browser plays them in an MP4. Others become AAC.
_PLAYABLE = ('aac', 'mp3', 'opus')

# A copy being made has a file beside it, touched this often while ffmpeg runs, so any
# worker can tell one under way from one whose worker is gone.
_BEAT_SECONDS = 2
_STALE_SECONDS = 20
_MAX_AT_ONCE = 2
# A copy that couldn't be made isn't tried again for this long.
_FAILED_SECONDS = 60
# One watched this recently is not dropped to make room.
_IN_USE_SECONDS = 10 * 60
_SPARE_BYTES = 512 * 1024 * 1024
_TIMEOUT = 3600
# The edit's own mix, among the tracks of a rendered edit that kept the originals.
MIX = 'mix'


def tracks(info):
    """The recording's audio tracks: [{index, name, channels, layout, codec, bitrate, default}]."""
    try:
        picked = util.default_stream_indexes(json.loads(info.info) if info.info else None)
    except ValueError:
        picked = None
    found = []
    for number, stream in enumerate(info.audio_streams):
        try:
            bitrate = int(stream.get('bit_rate')) if stream.get('bit_rate') else None
        except ValueError:
            bitrate = None
        found.append({
            'index': number,
            'name': video_edit.track_label(stream, number),
            'channels': stream.get('channels'),
            'layout': stream.get('channel_layout'),
            'codec': stream.get('codec_name'),
            'bitrate': bitrate,
            'default': picked is not None and stream.get('index') == picked[1],
        })
    if found and not any(t['default'] for t in found):
        found[0]['default'] = True
    return found


def ticked(info):
    """The tracks the owner lets viewers pick, by number, or None while that is off."""
    if not info.viewer_tracks:
        return None
    try:
        value = json.loads(info.viewer_tracks)
    except ValueError:
        return None
    return [n for n in value if isinstance(n, int)] if isinstance(value, list) else None


def clean(value, info):
    """What to store for a request's viewer_tracks: None (off) or a list of track numbers.
    Raises ValueError."""
    if value is None or value is False:
        return None
    count = len(info.audio_streams)
    if not isinstance(value, list) or any(
            isinstance(n, bool) or not isinstance(n, int) or not 0 <= n < count for n in value):
        raise ValueError('viewer_tracks must be a list of the recording’s track numbers')
    return json.dumps(sorted(set(value)))


def offered(info):
    """What the player's Audio menu lists: [{index, name, default}], the one that plays by
    itself first. Empty when there is nothing to choose."""
    picks = ticked(info)
    if not picks or not features.enabled('audio_tracks'):
        return []
    every = tracks(info)
    edit = info.edit_spec if info.has_crop else None
    if edit:
        # A rendered edit holds its mix, and the recording's tracks only if it kept them.
        if not (edit.get('audio') or {}).get('keep_originals'):
            return []
        first, rest = {'index': MIX, 'name': 'Mix'}, [t for t in every if t['index'] in picks]
    else:
        first = next((t for t in every if t['default']), None)
        rest = [t for t in every if t['index'] in picks and not t['default']]
    if not first or not rest:
        return []
    return [{'index': t['index'], 'name': t['name'], 'default': t is first} for t in [first, *rest]]


def _file(video, name):
    """(what ffmpeg reads, a token that changes with the file, its size) of one of the
    video's files, on disk or in the bucket, or None."""
    processed = Path(current_app.config['PROCESSED_DIRECTORY'])
    path = (processed / 'video_links' / f'{video.video_id}{video.extension}' if name == 'original'
            else processed / 'derived' / video.video_id / name)
    try:
        st = path.stat()
        return str(path), f'{name}:{st.st_size}:{int(st.st_mtime)}', st.st_size
    except OSError:
        pass
    row = remote_storage.rows_for('video', video.video_id).get(name) if remote_storage.enabled() else None
    if row is None:
        return None
    return remote_storage.presigned_input_url(row.key), f'{name}:{row.size}:{int(row.mtime or 0)}', row.size


def _plan(video, track, quality):
    """How to make the copy: {name, args, size}, or None when the video has no such file."""
    info, vid = video.info, video.video_id
    edit = info.edit_spec if info.has_crop else None
    whole = _file(video, 'original')
    crop = _file(video, f'{vid}-cropped.mp4') if info.has_crop else None
    copy = _file(video, f'{vid}-{quality}.mp4') if quality != 'source' else None
    if quality != 'source' and copy is None:
        return None
    if info.has_crop and crop is None and (edit or copy is None):
        return None
    codec = info.audio_streams[track].get('codec_name')
    if edit:
        # The render holds its mix first, then each of the recording's tracks, cut alike.
        sound, cut, number, codec = crop, [], track + 1, 'aac'
    else:
        # A crop holds only the track it plays, so the others are cut from the original,
        # by the same times.
        sound, number = whole, track
        cut = ([] if not info.has_crop else
               [*(['-ss', str(info.start_time)] if info.start_time else []),
                *(['-to', str(info.end_time)] if info.end_time else [])])
    if sound is None:
        return None
    if copy is not None:
        inputs = ['-i', copy[0], *cut, '-i', sound[0]]
        maps = ['-map', '0:v:0', '-map', f'1:a:{number}']
        parts, size = (copy, sound), copy[2]
    else:
        # The picture as the crop has it, being cut the same way from the same file.
        inputs = [*cut, '-i', sound[0]]
        maps = ['-map', '0:v:0', '-map', f'0:a:{number}']
        parts, size = (sound,), (crop or sound)[2]
    encode = ['-c:v', 'copy', '-c:a', 'copy'] if codec in _PLAYABLE else ['-c:v', 'copy', '-c:a', 'aac', '-b:a', '192k']
    token = '|'.join([*(p[1] for p in parts), *cut, str(number), json.dumps(info.edit_summary_version if edit else None)])
    digest = hashlib.sha1(token.encode()).hexdigest()[:12]
    return {'name': f'{quality}-{track}-{digest}.mp4', 'args': [*inputs, *maps, *encode], 'size': size}


def _may_pick(info, track):
    return any(t['index'] == track and not t['default'] for t in offered(info))


def _root(app=None):
    return Path((app or current_app).config['PROCESSED_DIRECTORY'], DIR)


def _age(path):
    """Seconds since the file was last written or touched, or None when it isn't there."""
    try:
        return time.time() - path.stat().st_mtime
    except OSError:
        return None


def current_path(video, name):
    """The copy's path when the name is one the video's viewers may have now, and it is
    made; else None. Asked for every file served, so a track that was unticked, or a
    copy of what has since been cut out, stops at once."""
    parts = name[:-4].split('-') if isinstance(name, str) and name.endswith('.mp4') else []
    if len(parts) != 3 or parts[0] not in QUALITIES or not parts[1].isdigit():
        return None
    track = int(parts[1])
    if video.info is None or not _may_pick(video.info, track):
        return None
    plan = _plan(video, track, parts[0])
    if plan is None or plan['name'] != name:
        return None
    path = _root() / video.video_id / name
    return path if path.exists() else None


def ask(video, track, quality):
    """Where the copy with this track stands, starting on it if nobody has: {'state':
    'ready' (with its name), 'making' or 'failed'}. None when it isn't offered."""
    if quality not in QUALITIES or not _may_pick(video.info, track):
        return None
    plan = _plan(video, track, quality)
    if plan is None:
        return None
    folder = _root() / video.video_id
    path = folder / plan['name']
    if path.exists():
        # When it was last watched, for deciding which to drop.
        os.utime(path)
        return {'state': 'ready', 'name': plan['name']}
    failed, beat = path.with_suffix('.failed'), path.with_suffix('.making')
    age = _age(failed)
    if age is not None and age < _FAILED_SECONDS:
        return {'state': 'failed'}
    age = _age(beat)
    if age is not None and age < _STALE_SECONDS:
        return {'state': 'making'}
    if sum(1 for f in _root().glob('*/*.making') if (_age(f) or 0) < _STALE_SECONDS) >= _MAX_AT_ONCE:
        # It starts once one of those is done: the player goes on asking.
        return {'state': 'making'}
    folder.mkdir(parents=True, exist_ok=True)
    beat.unlink(missing_ok=True)
    try:
        beat.touch(exist_ok=False)
    except FileExistsError:
        return {'state': 'making'}
    failed.unlink(missing_ok=True)
    threading.Thread(target=_make, args=(current_app._get_current_object(), path, plan), daemon=True).start()
    return {'state': 'making'}


def _make(app, path, plan):
    from . import worker_hold
    beat, tmp = path.with_suffix('.making'), path.with_suffix('.tmp')
    ok = False
    try:
        with app.app_context(), worker_hold.hold():
            ok = _room_for(plan['size']) and _run(plan['args'], tmp, beat)
            if ok:
                os.replace(tmp, path)
                _evict(keep=path)
    except Exception as e:
        ok = False
        logger.error(f'Could not make {path.name} for {path.parent.name}: {e}')
    finally:
        tmp.unlink(missing_ok=True)
        if not ok and path.parent.exists():
            path.with_suffix('.failed').touch()
        beat.unlink(missing_ok=True)


def _run(args, tmp, beat):
    cmd = ['ffmpeg', '-v', 'error', '-y', *args, '-map_metadata', '-1', '-movflags', '+faststart', '-f', 'mp4', str(tmp)]
    proc = sp.Popen(util.background_priority(cmd), stdin=sp.DEVNULL, stdout=sp.DEVNULL, stderr=sp.PIPE, text=True)
    end = time.monotonic() + _TIMEOUT
    while True:
        try:
            _, error = proc.communicate(timeout=_BEAT_SECONDS)
            break
        except sp.TimeoutExpired:
            # The video was deleted meanwhile, or this is taking far too long.
            if not beat.exists() or time.monotonic() > end:
                proc.kill()
                proc.communicate()
                return False
            beat.touch()
    if proc.returncode != 0 or not tmp.exists() or not tmp.stat().st_size:
        # The last line only, which names no address in the bucket.
        logger.error(f"ffmpeg could not copy {tmp.stem}: {(error or '').strip().splitlines()[-1:]}")
        return False
    return True


def limit_bytes():
    from .api.helpers import load_config
    default = DEFAULT_CONFIG['app_config']['audio_track_cache_gb']
    try:
        size = float(load_config().get('app_config', {}).get('audio_track_cache_gb', default))
    except (OSError, TypeError, ValueError):
        size = default
    return int(max(size, 0) * 1024 ** 3)


def _copies():
    """[(last watched, size, path)] of every copy, the one watched longest ago first."""
    found = []
    for path in _root().glob('*/*.mp4'):
        try:
            st = path.stat()
        except OSError:
            continue
        found.append((st.st_mtime, st.st_size, path))
    return sorted(found)


def _evict(needed=0, keep=None):
    """Drop copies until they fit the limit with `needed` more bytes. 0 is no limit."""
    limit = limit_bytes()
    copies = _copies()
    total = sum(size for _, size, _ in copies) + needed
    for watched, size, path in copies:
        if not limit or total <= limit:
            return
        if path != keep and time.time() - watched > _IN_USE_SECONDS:
            path.unlink(missing_ok=True)
            total -= size


def _room_for(size):
    _evict(needed=size)
    free = shutil.disk_usage(_root()).free
    if free < size + _SPARE_BYTES:
        logger.warning('Not enough free disk space for a copy with another audio track')
        return False
    return True


def remove_video(processed, video_id):
    """Delete a video's copies, for when it is deleted or its owner changes what is offered."""
    shutil.rmtree(Path(processed, DIR, video_id), ignore_errors=True)
