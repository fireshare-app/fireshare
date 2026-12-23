"""Live transcoding: the lower qualities of a video made while it is watched.

LIVE_TRANSCODE_GPU and LIVE_TRANSCODE_CPU turn it on. A GPU that works wins over the
CPU; with only the CPU allowed, the CPU does it. While it is on, the transcode run
makes no quality copies (an HDR video's SDR copy is still made), and a video plays
any copy it already has rather than having it made again.

A quality is an HLS stream of MPEG-TS segments SEGMENT_SECONDS long. The playlist
lists every segment up front, worked out from the video's length, so the player can
seek anywhere at once. A request for a segment that isn't made yet starts ffmpeg at
that segment, unless a run already under way will reach it soon. Each run forces a
keyframe at every segment boundary and offsets its timestamps to where it starts, so
segments from separate runs line up and can be mixed freely.

Everything shared lives on disk, because any web worker can serve any request:

    <PROCESSED_DIRECTORY>/live/
        <video id>/<height>p-<gpu|cpu>-<source hash>/   one rendition
            lock          flock'd around every read-modify-write of state.json
            state.json    its runs, its viewers, when it was last asked for, and
                          the segments the cache holds in the bucket
            <n>.ts        finished segments
            run-<id>/     one ffmpeg run's output; finished segments move up
        .runs/<run id>    one file per running ffmpeg, for the stream limit

The worker that starts a run watches it from a thread: it moves finished segments up,
pauses ffmpeg (SIGSTOP) once it is far enough ahead of the viewer and lets it go on
as the viewer catches up, and stops it when no one has asked for anything it makes
for a while. A run whose worker has gone is stopped by the next request or sweep.

The cache keeps finished segments after they stop being watched, up to a size,
dropping the renditions watched longest ago first: on local disk, or in the S3
bucket when that is set up and chosen. Without the cache, a rendition is deleted
once no one has asked for it for RENDITION_IDLE_SECONDS. LIVE_TRANSCODE_CACHE,
LIVE_TRANSCODE_CACHE_SIZE_GB and LIVE_TRANSCODE_CACHE_STORAGE override the
settings of the same names in config.json.
"""
import atexit
import fcntl
import hashlib
import json
import math
import os
import queue
import re
import secrets
import shutil
import signal
import subprocess
import threading
import time
from contextlib import contextmanager
from pathlib import Path

from flask import current_app

from . import logger, remote_storage
from .jsonfile import write_json_atomic
from .transcode_qualities import enabled_heights

SEGMENT_SECONDS = 4
# Added to every timestamp so the AAC encoder's priming samples never go below zero.
# A run starting at zero would otherwise be shifted a frame or two from every other.
TS_BASE_SECONDS = 10
# Changes the rendition hash, so segments made with older settings are never mixed in.
ENCODE_VERSION = 3

# ffmpeg is paused this many segments ahead of the furthest one its viewers have asked
# for, and goes on once they are within RESUME_SEGMENTS of where it stopped.
AHEAD_SEGMENTS = 8
RESUME_SEGMENTS = 4
# A request at most this far past a run's last finished segment waits for that run.
# One further away starts a new run where it is: encoding the gap would take longer.
RESTART_GAP_SEGMENTS = 3
# A run none of whose viewers has asked for anything in its reach for this long stops.
RUN_IDLE_SECONDS = 60
# A rendition no one has asked for in this long is idle: deleted without the cache,
# and only then eligible to be evicted from it.
RENDITION_IDLE_SECONDS = 10 * 60
# How long a segment request waits for ffmpeg before giving up.
WAIT_SECONDS = 30
# The sweep runs only when it has something to do (see sweep_at): just after the
# first rendition still in use goes idle, a minute after a web worker starts, and
# again this long after the bucket wouldn't delete something.
SWEEP_MARGIN_SECONDS = 5
SWEEP_RETRY_SECONDS = 10 * 60
START_SWEEP_SECONDS = 60
MIN_SWEEP_GAP_SECONDS = 30
# A run that fails stops new ones for this rendition for this long, so a source
# ffmpeg can't read isn't retried on every request.
FAILURE_BACKOFF_SECONDS = 30

DEFAULT_CACHE_SIZE_GB = 10
CACHE_STORAGES = ('local', 's3')

_SESSION_RE = re.compile(r'^[A-Za-z0-9_-]{6,64}$')
_RENDITION_RE = re.compile(r'^(\d+)p-(gpu|cpu)-([0-9a-f]{12})$')


class LiveError(Exception):
    """A request that can't be answered with a segment: status is the HTTP status."""

    def __init__(self, status, message=''):
        super().__init__(message or str(status))
        self.status = status
        self.message = message


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

def _env_bool(name):
    """True or False for a variable that is set, None for one that isn't. Raises
    ValueError for anything else."""
    value = (os.getenv(name) or '').strip().lower()
    if not value:
        return None
    if value in ('true', '1', 'yes', 'on'):
        return True
    if value in ('false', '0', 'no', 'off'):
        return False
    raise ValueError(f"{name} must be true or false, not {value!r}")


# The settings, as config.json's transcoding section names them, and the variables
# that override them. A setting whose variable is set can't be changed in Settings.
SETTING_ENV = {
    'live_gpu': 'LIVE_TRANSCODE_GPU',
    'live_cpu': 'LIVE_TRANSCODE_CPU',
    'live_max_streams': 'LIVE_TRANSCODE_MAX_STREAMS',
    'live_cache': 'LIVE_TRANSCODE_CACHE',
    'live_cache_size_gb': 'LIVE_TRANSCODE_CACHE_SIZE_GB',
    'live_cache_storage': 'LIVE_TRANSCODE_CACHE_STORAGE',
}
CACHE_KEYS = ('live_cache', 'live_cache_size_gb', 'live_cache_storage')


def load_env_config(app):
    """Read the LIVE_TRANSCODE_* variables into app.config: None for each one that isn't
    set, so its setting in config.json applies. Raises ValueError naming the variable
    that is wrong, which create_app turns into a refusal to start."""
    # The lite image has no GPU encoder, whatever is asked for.
    app.config['LIVE_TRANSCODE_LITE'] = (os.getenv('FIRESHARE_LITE') or '').lower() in ('true', '1', 'yes')
    app.config['LIVE_TRANSCODE_GPU'] = _env_bool('LIVE_TRANSCODE_GPU')
    app.config['LIVE_TRANSCODE_CPU'] = _env_bool('LIVE_TRANSCODE_CPU')

    streams = (os.getenv('LIVE_TRANSCODE_MAX_STREAMS') or '').strip()
    if streams:
        if not streams.isdigit() or int(streams) < 1:
            raise ValueError(f"LIVE_TRANSCODE_MAX_STREAMS must be a whole number of 1 or more, not {streams!r}")
        app.config['LIVE_TRANSCODE_MAX_STREAMS'] = int(streams)
    else:
        app.config['LIVE_TRANSCODE_MAX_STREAMS'] = None

    app.config['LIVE_TRANSCODE_CACHE'] = _env_bool('LIVE_TRANSCODE_CACHE')
    size = (os.getenv('LIVE_TRANSCODE_CACHE_SIZE_GB') or '').strip()
    if size:
        try:
            size_gb = float(size)
        except ValueError:
            size_gb = -1
        if size_gb <= 0:
            raise ValueError(f"LIVE_TRANSCODE_CACHE_SIZE_GB must be a number of gigabytes above 0, not {size!r}")
        app.config['LIVE_TRANSCODE_CACHE_SIZE_GB'] = size_gb
    else:
        app.config['LIVE_TRANSCODE_CACHE_SIZE_GB'] = None
    storage = (os.getenv('LIVE_TRANSCODE_CACHE_STORAGE') or '').strip().lower()
    if storage and storage not in CACHE_STORAGES:
        raise ValueError(f"LIVE_TRANSCODE_CACHE_STORAGE must be local or s3, not {storage!r}")
    app.config['LIVE_TRANSCODE_CACHE_STORAGE'] = storage or None


def locked_keys(app=None):
    """The settings an environment variable holds."""
    app = app or current_app
    return [key for key, env in SETTING_ENV.items() if app.config.get(env) is not None]


def keep_locked_keys(new_tc, on_disk_tc):
    """new_tc with the settings an environment variable holds put back to what
    config.json has, so a save from Settings can't change them under the variable."""
    for key, env in SETTING_ENV.items():
        if current_app.config.get(env) is None:
            continue
        if key in on_disk_tc:
            new_tc[key] = on_disk_tc[key]
        else:
            new_tc.pop(key, None)
    return new_tc


_config_cache = {'at': 0.0, 'path': None, 'value': {}}
_config_lock = threading.Lock()


def transcoding_config(app=None):
    """config.json's transcoding section, read again at most every two seconds."""
    app = app or current_app
    with _config_lock:
        now = time.monotonic()
        path = app.config['PATHS']['data'] / 'config.json'
        if now - _config_cache['at'] > 2 or _config_cache['path'] != path:
            try:
                value = json.loads(path.read_text()).get('transcoding') or {}
            except (OSError, ValueError, AttributeError):
                value = {}
            _config_cache['value'] = value if isinstance(value, dict) else {}
            _config_cache['at'] = now
            _config_cache['path'] = path
        return _config_cache['value']


def forget_config():
    """Read config.json again on the next call: Settings has just saved it. Other
    workers take it up within two seconds."""
    with _config_lock:
        _config_cache['at'] = 0.0


def encoders(tc=None, app=None):
    """(gpu, cpu): whether each kind of live transcoding is turned on, working or not,
    the environment over Settings."""
    app = app or current_app
    tc = transcoding_config(app) if tc is None else tc
    gpu = app.config.get('LIVE_TRANSCODE_GPU')
    if gpu is None:
        gpu = tc.get('live_gpu') is True
    cpu = app.config.get('LIVE_TRANSCODE_CPU')
    if cpu is None:
        cpu = tc.get('live_cpu') is True
    return bool(gpu) and not app.config.get('LIVE_TRANSCODE_LITE'), bool(cpu)


def requested(app=None, tc=None):
    """Whether either kind of live transcoding is turned on, working or not."""
    return any(encoders(tc, app))


_gpu_state = {'works': None}
_gpu_lock = threading.Lock()


def gpu_works():
    """Whether h264_nvenc can encode on this machine: once per process. A build with
    NVENC compiled in says nothing about a GPU being there, so this encodes a few
    frames to find out."""
    with _gpu_lock:
        if _gpu_state['works'] is None:
            try:
                result = subprocess.run(
                    ['ffmpeg', '-hide_banner', '-v', 'error', '-f', 'lavfi',
                     '-i', 'color=c=black:s=256x144:r=30:d=0.2', '-c:v', 'h264_nvenc', '-f', 'null', '-'],
                    capture_output=True, text=True, timeout=30)
                works = result.returncode == 0
                if not works:
                    logger.warning("Live transcoding: the GPU is turned on, but NVENC can't encode here: "
                                   f"{(result.stderr or '').strip()[-300:]}")
            except Exception as e:
                logger.warning(f"Live transcoding: could not test NVENC: {e}")
                works = False
            _gpu_state['works'] = works
        return _gpu_state['works']


def probe_gpu_in_background(app):
    """Start the NVENC test now when the GPU is turned on, so the first page load
    doesn't wait on it."""
    try:
        gpu = encoders(app=app)[0]
    except Exception:
        return
    if gpu and _gpu_state['works'] is None:
        threading.Thread(target=gpu_works, name='live-gpu-probe', daemon=True).start()


def mode(app=None, tc=None):
    """'gpu', 'cpu', or None when live transcoding is off or can't run here."""
    gpu, cpu = encoders(tc, app)
    if gpu and gpu_works():
        return 'gpu'
    if cpu:
        return 'cpu'
    return None


def auto_max_streams(enc):
    """How many runs may go at once when nothing says."""
    if enc == 'gpu':
        # GeForce drivers cap the encode sessions open at once, and the transcode run
        # and tone mapping use the same ones.
        return 4
    return max(1, (os.cpu_count() or 4) // 4)


def _whole_number(value):
    """value as a whole number of 1 or more, else None."""
    if isinstance(value, bool):
        return None
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number if number >= 1 and number == value else None


def max_streams(enc, app=None, tc=None):
    """How many ffmpeg runs may go at once, across every viewer and video."""
    app = app or current_app
    chosen = app.config.get('LIVE_TRANSCODE_MAX_STREAMS')
    if chosen is None:
        chosen = _whole_number((transcoding_config(app) if tc is None else tc).get('live_max_streams'))
    return chosen or auto_max_streams(enc)


def offered_heights(tc=None):
    """The heights live transcoding offers: those switched on in Settings that
    TRANSCODE_QUALITIES allows. None when live transcoding is off."""
    tc = transcoding_config() if tc is None else tc
    if not mode(tc=tc):
        return []
    return enabled_heights(tc)


def video_heights(info, tc=None):
    """The heights one video is offered live: below its own height, and none for an
    HDR video with no SDR copy, which would come out washed out. The player leaves
    out any it has a copy of."""
    if not info or (info.is_hdr and not info.has_sdr):
        return []
    height = info.played_size[1] or 0
    return [h for h in offered_heights(tc) if height > h]


def cache_settings(tc=None, app=None):
    """{'enabled', 'size_gb', 'size_bytes', 'storage', 'locked'}: the cache as it
    applies, with the environment over config.json. locked lists the config.json keys
    an environment variable holds. storage is 'local' whenever the bucket isn't set
    up, whatever was chosen."""
    app = app or current_app
    tc = transcoding_config(app) if tc is None else tc
    locked = [key for key in locked_keys(app) if key in CACHE_KEYS]

    enabled = app.config.get('LIVE_TRANSCODE_CACHE')
    if enabled is None:
        enabled = tc.get('live_cache', True) is not False

    size_gb = app.config.get('LIVE_TRANSCODE_CACHE_SIZE_GB')
    if size_gb is None:
        try:
            size_gb = float(tc.get('live_cache_size_gb', DEFAULT_CACHE_SIZE_GB))
        except (TypeError, ValueError):
            size_gb = DEFAULT_CACHE_SIZE_GB
        if size_gb <= 0:
            size_gb = DEFAULT_CACHE_SIZE_GB

    storage = app.config.get('LIVE_TRANSCODE_CACHE_STORAGE') or tc.get('live_cache_storage') or 'local'
    if storage not in CACHE_STORAGES or (storage == 's3' and not remote_storage.enabled(app)):
        storage = 'local'
    return {'enabled': enabled, 'size_gb': size_gb, 'size_bytes': int(size_gb * 1024 ** 3),
            'storage': storage, 'locked': locked}


def status():
    """What Settings shows about live transcoding. env holds the values of the
    settings an environment variable sets, which Settings shows instead of its own."""
    tc = transcoding_config()
    gpu, cpu = encoders(tc)
    enc = mode(tc=tc)
    locked = locked_keys()
    return {
        'mode': enc,
        'gpu_requested': gpu,
        'cpu_requested': cpu,
        'gpu_available': not current_app.config.get('LIVE_TRANSCODE_LITE'),
        'gpu_works': _gpu_state['works'] if gpu else None,
        'max_streams': max_streams(enc, tc=tc) if enc else None,
        'auto_max_streams': {'gpu': auto_max_streams('gpu'), 'cpu': auto_max_streams('cpu')},
        'active_streams': active_run_count() if enc else 0,
        's3_available': remote_storage.enabled(),
        'cache': cache_settings(tc),
        'locked': locked,
        'env': {key: current_app.config.get(SETTING_ENV[key]) for key in locked},
    }


# ---------------------------------------------------------------------------
# Sources and renditions
# ---------------------------------------------------------------------------

def root(app=None):
    app = app or current_app
    return Path(app.config['PROCESSED_DIRECTORY']) / 'live'


def _duration(info):
    """How long the video plays: the crop's or the edit's length when it has one."""
    if info.has_crop:
        return max(info._cropped_duration() or 0, 0)
    return info.duration or 0


def _source(video):
    """(what ffmpeg reads, a token that changes whenever that file does) for the file
    the live qualities are made from: the SDR copy, else the crop, else the original,
    from local disk or from the bucket. (None, None) when none of them can be found."""
    info = video.info
    vid = video.video_id
    processed = Path(current_app.config['PROCESSED_DIRECTORY'])
    derived = processed / 'derived' / vid
    chain = []
    if info.has_sdr:
        chain.append((f'{vid}-sdr.mp4', derived / f'{vid}-sdr.mp4'))
    if info.has_crop:
        chain.append((f'{vid}-cropped.mp4', derived / f'{vid}-cropped.mp4'))
    chain.append(('original', processed / 'video_links' / f'{vid}{video.extension}'))
    rows = remote_storage.rows_for('video', vid) if remote_storage.enabled() else {}
    for name, path in chain:
        try:
            st = path.stat()
        except OSError:
            st = None
        if st is not None:
            # A file brought back from the bucket gets its old modified time back, so
            # it keeps the token it had there.
            return str(path), f'{name}:{st.st_size}:{int(st.st_mtime)}'
        row = rows.get(name)
        if row is not None:
            return remote_storage.presigned_input_url(row.key), f'{name}:{row.size}:{int(row.mtime or 0)}'
    return None, None


def _source_hash(token, enc):
    return hashlib.sha1(f'{ENCODE_VERSION}:{enc}:{token}'.encode()).hexdigest()[:12]


def segment_count(duration):
    """How many segments a video of `duration` seconds has. A last bit shorter than
    a few frames goes with the segment before: ffmpeg may not cut one for it."""
    return max(1, math.ceil((max(duration, 0) - 0.05) / SEGMENT_SECONDS))


def clean_session(session):
    return session if session and _SESSION_RE.match(session) else 'anonymous'


# What the streams are declared as, for a player to set up its decoder before the first
# segment: High profile (both encoders are told to make it), at a level any of them fits.
STREAM_CODECS = 'avc1.640033,mp4a.40.2'


def _rendition(video, height):
    """(encoder, source path, source hash) of a live quality of a video, or LiveError."""
    enc = mode()
    if not enc or height not in video_heights(video.info):
        raise LiveError(404, 'not offered')
    source, token = _source(video)
    if source is None:
        raise LiveError(404, 'no source')
    return enc, source, _source_hash(token, enc)


def playlist(video, height, session):
    """The multivariant playlist of one live quality of a video: one stream, at the media
    playlist of what it is made from now. Players such as Video.js's own engine only
    start from one of these. Raises LiveError when that quality isn't offered."""
    from .util import TRANSCODE_BITRATE_CAPS
    _, _, rendition = _rendition(video, height)
    info = video.info
    framerate = min(info.framerate or 60, 60)
    full_width, full_height = info.played_size
    width = round((full_width or height * 16 / 9) * height / (full_height or height) / 2) * 2
    caps = TRANSCODE_BITRATE_CAPS.get(height)
    maxrate = caps[1 if framerate > 31 else 0][0] if caps else '8M'
    bandwidth = int(float(maxrate.rstrip('MmKk')) * (1_000_000 if maxrate[-1] in 'Mm' else 1000)) + 128_000
    return '\n'.join([
        '#EXTM3U',
        '#EXT-X-VERSION:3',
        '#EXT-X-INDEPENDENT-SEGMENTS',
        f'#EXT-X-STREAM-INF:BANDWIDTH={bandwidth},RESOLUTION={width}x{height},'
        f'CODECS="{STREAM_CODECS}",FRAME-RATE={framerate:.3f}',
        f'{height}p/{rendition}/index.m3u8?s={clean_session(session)}',
    ]) + '\n'


def media_playlist(video, height, source_hash, session):
    """The HLS media playlist of one live quality of a video, made from the source with
    `source_hash`. Raises LiveError when that quality isn't offered, or the source has
    changed since the player was given the hash."""
    _, _, rendition = _rendition(video, height)
    if rendition != source_hash:
        raise LiveError(404, 'the video has changed')
    duration = _duration(video.info)
    count = segment_count(duration)
    lines = ['#EXTM3U', '#EXT-X-VERSION:3', f'#EXT-X-TARGETDURATION:{SEGMENT_SECONDS + 1}',
             '#EXT-X-MEDIA-SEQUENCE:0', '#EXT-X-PLAYLIST-TYPE:VOD', '#EXT-X-INDEPENDENT-SEGMENTS']
    session = clean_session(session)
    for n in range(count):
        length = SEGMENT_SECONDS if n < count - 1 else max(duration - SEGMENT_SECONDS * n, 0.001)
        lines.append(f'#EXTINF:{length:.3f},')
        lines.append(f'{n}.ts?s={session}')
    lines.append('#EXT-X-ENDLIST')
    return '\n'.join(lines) + '\n'


# ---------------------------------------------------------------------------
# Rendition state, shared between workers
# ---------------------------------------------------------------------------

def _empty_state():
    return {'runs': {}, 'viewers': {}, 'last_access': 0, 'remote': {}, 'end': None, 'failed_at': None}


def _load(rdir):
    try:
        state = json.loads((rdir / 'state.json').read_text())
        if isinstance(state, dict):
            base = _empty_state()
            base.update(state)
            return base
    except (OSError, ValueError):
        pass
    return _empty_state()


def _save(rdir, state):
    write_json_atomic(rdir / 'state.json', state)


class Gone(Exception):
    """The rendition was deleted while waiting for it, or (with blocking=False) its
    lock is held."""


@contextmanager
def _locked(rdir, create=True, blocking=True):
    """Hold a rendition's lock and yield its state, saved again on the way out.

    A sweep may delete the rendition while this waits for the lock. The lock file
    then held is no longer the one at its path, which is checked once it is held:
    with create, the rendition is made again and locked afresh; without, Gone.
    """
    while True:
        if create:
            rdir.mkdir(parents=True, exist_ok=True)
        elif not rdir.is_dir():
            raise Gone()
        try:
            fd = os.open(rdir / 'lock', os.O_RDWR | (os.O_CREAT if create else 0), 0o644)
        except FileNotFoundError:
            if create:
                continue
            raise Gone()
        try:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | (0 if blocking else fcntl.LOCK_NB))
            except BlockingIOError:
                raise Gone()
            try:
                same = os.stat(rdir / 'lock').st_ino == os.fstat(fd).st_ino
            except FileNotFoundError:
                same = False
            if not same:
                if create:
                    continue
                raise Gone()
            state = _load(rdir)
            yield state
            # Not when what was done under the lock was deleting the rendition.
            if rdir.is_dir():
                _save(rdir, state)
            return
        finally:
            os.close(fd)


def _pid_alive(pid):
    try:
        os.kill(int(pid), 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except (TypeError, ValueError):
        return False


def _is_run_process(pid, run_dir):
    """Whether pid is still the ffmpeg writing to run_dir, and not an unrelated
    process that has since been given the same number."""
    marker = str(run_dir)
    try:
        with open(f'/proc/{int(pid)}/cmdline', 'rb') as f:
            return marker in f.read().decode(errors='replace')
    except FileNotFoundError:
        if Path('/proc/self').exists():
            return False  # Linux, and the process is gone
    except (OSError, ValueError):
        return False
    try:  # no /proc (a Mac running the dev server)
        out = subprocess.run(['ps', '-o', 'command=', '-p', str(int(pid))], capture_output=True, text=True, timeout=5)
        return marker in out.stdout
    except Exception:
        return False


def _kill(pid, run_dir):
    """Stop a run's ffmpeg, paused or not."""
    if pid and _is_run_process(pid, run_dir):
        try:
            os.kill(int(pid), signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass


def _runs_dir():
    return root() / '.runs'


def _register(run_id, pid, rdir):
    d = _runs_dir()
    d.mkdir(parents=True, exist_ok=True)
    (d / run_id).write_text(json.dumps({'pid': pid, 'owner': os.getpid(), 'rdir': str(rdir)}))


def _unregister(run_id, live_root=None):
    try:
        ((live_root / '.runs') if live_root else _runs_dir()).joinpath(run_id).unlink()
    except FileNotFoundError:
        pass


def active_run_count():
    """How many ffmpeg runs are going, on every worker. Forgets any whose ffmpeg
    has gone."""
    d = _runs_dir()
    count = 0
    try:
        entries = list(d.iterdir())
    except FileNotFoundError:
        return 0
    for entry in entries:
        try:
            pid = json.loads(entry.read_text()).get('pid')
        except (OSError, ValueError, AttributeError):
            continue
        if _pid_alive(pid):
            count += 1
        else:
            _unregister(entry.name)
    return count


# ---------------------------------------------------------------------------
# Runs
# ---------------------------------------------------------------------------

_own_runs = {}           # run id -> _Run, for the runs this process started
_own_runs_lock = threading.Lock()


class _Run:
    def __init__(self, run_id, rdir, start, proc, video_id, rendition):
        self.id = run_id
        self.rdir = rdir
        self.dir = rdir / f'run-{run_id}'
        self.start = start
        self.proc = proc
        self.video_id = video_id
        self.rendition = rendition
        self.frontier = start - 1   # the last segment this run has finished
        self.paused = False


def _encoder_args(enc, height, framerate):
    from .util import TRANSCODE_BITRATE_CAPS
    if enc == 'gpu':
        # forced-idr: NVENC makes a forced keyframe a plain I-frame otherwise, and a
        # segment has to start where a decoder can.
        args = ['-c:v', 'h264_nvenc', '-preset', 'p4', '-cq:v', '23', '-forced-idr', '1']
    else:
        # One step below the stored copies' CRF 21 (util's h264_cpu): on a 1440p60 game
        # clip, 11-13% fewer bits for each viewer and in the cache, with SSIM between
        # CRF 21's and 23's, and the same CPU time.
        args = ['-c:v', 'libx264', '-preset', 'veryfast', '-crf', '22', '-sc_threshold', '0']
    # What the playlist declares (STREAM_CODECS). NVENC makes Main otherwise.
    args += ['-profile:v', 'high']
    caps = TRANSCODE_BITRATE_CAPS.get(height)
    if caps:
        maxrate, bufsize = caps[1 if (framerate or 60) > 31 else 0]
        args += ['-maxrate', maxrate, '-bufsize', bufsize]
    return args


def _command(source, run_dir, start, height, enc, framerate):
    """The ffmpeg command for one run, starting at segment `start`."""
    offset = start * SEGMENT_SECONDS
    cmd = ['ffmpeg', '-nostdin', '-hide_banner', '-v', 'warning', '-y']
    if enc == 'gpu':
        # Decoded on the GPU (in software when it can't: ffmpeg falls back by itself),
        # then scaled in system memory, which works with any build.
        cmd += ['-hwaccel', 'cuda']
    if isinstance(source, str) and source.startswith(('http://', 'https://')):
        cmd += ['-reconnect', '1', '-reconnect_streamed', '1', '-reconnect_delay_max', '5']
    if offset:
        cmd += ['-ss', f'{offset:.3f}']
    cmd += ['-i', str(source),
            '-map', '0:v:0', '-map', '0:a:0?', '-map_metadata', '-1', '-sn', '-dn',
            '-vf', f'scale=-2:{height}', '-fpsmax', '60', '-pix_fmt', 'yuv420p']
    cmd += _encoder_args(enc, height, framerate)
    cmd += ['-force_key_frames', f'expr:gte(t,n_forced*{SEGMENT_SECONDS})',
            '-c:a', 'aac', '-b:a', '128k', '-ac', '2',
            '-output_ts_offset', f'{offset + TS_BASE_SECONDS:.3f}',
            '-f', 'hls', '-hls_time', str(SEGMENT_SECONDS), '-hls_list_size', '0',
            '-hls_segment_type', 'mpegts', '-hls_flags', 'temp_file+independent_segments',
            '-start_number', str(start),
            '-hls_segment_filename', str(run_dir / '%d.ts'), str(run_dir / 'run.m3u8')]
    return cmd


def _start_run(app, rdir, state, video, height, enc, start, session, source):
    run_id = secrets.token_hex(6)
    run_dir = rdir / f'run-{run_id}'
    run_dir.mkdir(parents=True, exist_ok=True)
    cmd = _command(source, run_dir, start, height, enc, video.info.framerate)
    logger.debug(f"Live transcoding {video.video_id} {height}p from segment {start} ({enc}): {' '.join(cmd)}")
    with open(run_dir / 'ffmpeg.log', 'wb') as log:
        proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=log,
                                start_new_session=True)
    run = _Run(run_id, rdir, start, proc, video.video_id, rdir.name)
    now = time.time()
    state['runs'][run_id] = {'pid': proc.pid, 'owner': os.getpid(), 'dir': str(run_dir), 'start': start,
                             'frontier': start - 1, 'session': session, 'started': now, 'wanted_at': now,
                             'paused': False}
    state['end'] = None
    _register(run_id, proc.pid, rdir)
    with _own_runs_lock:
        _own_runs[run_id] = run
    threading.Thread(target=_watch, args=(app, run), name=f'live-{run_id}', daemon=True).start()
    return run_id


def _finished_segments(run):
    """The segments ffmpeg has listed in its playlist, which it does once each is
    written in full."""
    try:
        text = (run.dir / 'run.m3u8').read_text()
    except OSError:
        return []
    found = []
    for line in text.splitlines():
        line = line.strip()
        if line and not line.startswith('#') and line.endswith('.ts'):
            try:
                found.append(int(line[:-3]))
            except ValueError:
                pass
    return found


def _move_finished(run):
    """Move the segments ffmpeg has finished up into the rendition. Returns those moved."""
    moved = []
    for n in _finished_segments(run):
        if n <= run.frontier:
            continue
        src = run.dir / f'{n}.ts'
        if src.exists():
            os.replace(src, run.rdir / f'{n}.ts')
            moved.append(n)
        run.frontier = max(run.frontier, n)
    return moved


def _signal(run, sig):
    try:
        run.proc.send_signal(sig)
    except (ProcessLookupError, OSError):
        pass


def _watch(app, run):
    """Look after one run this process started, until it ends."""
    last_check = 0.0
    with app.app_context():
        try:
            while True:
                exited = run.proc.poll() is not None
                moved = _move_finished(run)
                if moved:
                    _cache_new_segments(app, run, moved)
                now = time.time()
                if exited or moved or now - last_check >= 1:
                    last_check = now
                    if _check_run(run, exited, now):
                        break
                time.sleep(0.15)
        except Exception as e:
            logger.error(f"Live transcoding: watching run {run.id} failed: {e}")
            _signal(run, signal.SIGKILL)
        finally:
            if run.proc.poll() is None:
                _signal(run, signal.SIGKILL)
            try:
                run.proc.wait(timeout=10)
            except Exception:
                pass
            shutil.rmtree(run.dir, ignore_errors=True)
            _unregister(run.id, root(app))
            with _own_runs_lock:
                _own_runs.pop(run.id, None)


def _check_run(run, exited, now):
    """Bring the run's entry in state.json up to date and act on what its viewers want.
    Returns True when the run is over."""
    try:
        with _locked(run.rdir, create=False) as state:
            entry = state['runs'].get(run.id)
            if entry is None:
                # Stopped by another request: a viewer seeked away, or the stream limit.
                _signal(run, signal.SIGKILL)
                return True
            entry['frontier'] = run.frontier
            if exited:
                state['runs'].pop(run.id, None)
                code = run.proc.returncode
                if code == 0:
                    # It reached the end of the video: there is nothing past this.
                    state['end'] = run.frontier
                elif code not in (-signal.SIGKILL, -signal.SIGTERM):
                    state['failed_at'] = now
                    try:
                        tail = (run.dir / 'ffmpeg.log').read_text(errors='replace').strip()[-500:]
                    except OSError:
                        tail = ''
                    logger.warning(f"Live transcoding: ffmpeg failed for {run.video_id} ({run.rendition}) "
                                   f"from segment {run.start}, exit {code}: {tail}")
                return True

            wants = [v['want'] for v in state['viewers'].values()
                     if now - v.get('at', 0) < RUN_IDLE_SECONDS
                     and run.start <= v['want'] <= run.frontier + RESTART_GAP_SEGMENTS + 1]
            if not wants:
                if now - entry.get('wanted_at', entry.get('started', now)) > RUN_IDLE_SECONDS:
                    state['runs'].pop(run.id, None)
                    _signal(run, signal.SIGKILL)
                    return True
            else:
                entry['wanted_at'] = now
                want = max(wants)
                if not run.paused and run.frontier - want >= AHEAD_SEGMENTS:
                    _signal(run, signal.SIGSTOP)
                    run.paused = True
                elif run.paused and run.frontier - want < RESUME_SEGMENTS:
                    _signal(run, signal.SIGCONT)
                    run.paused = False
            entry['paused'] = run.paused
    except Gone:
        _signal(run, signal.SIGKILL)
        return True
    return False


def _live_runs(state):
    """state's runs whose ffmpeg is still going, after stopping any whose worker has
    gone (nothing looks after those) and forgetting those that have ended."""
    for run_id, entry in list(state['runs'].items()):
        if not _pid_alive(entry.get('pid')):
            state['runs'].pop(run_id, None)
            _unregister(run_id)
            if not _pid_alive(entry.get('owner')) and entry.get('dir'):
                shutil.rmtree(entry['dir'], ignore_errors=True)
        elif not _pid_alive(entry.get('owner')):
            _stop_entry(state, run_id, entry)
    return state['runs']


def _stop_entry(state, run_id, entry):
    """Stop a run from any process, with its rendition's lock held. The worker that
    started it notices and cleans up after it; when that worker has gone, this does."""
    state['runs'].pop(run_id, None)
    run_dir = Path(entry['dir']) if entry.get('dir') else None
    if run_dir is not None:
        _kill(entry.get('pid'), run_dir)
    if not _pid_alive(entry.get('owner')):
        if run_dir is not None:
            shutil.rmtree(run_dir, ignore_errors=True)
        _unregister(run_id)


def _covers(entry, n):
    return entry['start'] <= n <= entry.get('frontier', entry['start'] - 1) + RESTART_GAP_SEGMENTS + 1


def _ensure_run(app, rdir, state, video, height, enc, n, session, source):
    """Make sure some run will make segment n, starting one if none will. Raises
    LiveError(503) at the stream limit."""
    runs = _live_runs(state)
    for entry in runs.values():
        if _covers(entry, n):
            return
    if state.get('end') is not None and n > state['end']:
        raise LiveError(404, 'past the end')
    failed_at = state.get('failed_at')
    if failed_at and time.time() - failed_at < FAILURE_BACKOFF_SECONDS:
        raise LiveError(503, 'ffmpeg failed for this video a moment ago')
    # The viewer has seeked away from what their own run is making.
    for run_id, entry in list(runs.items()):
        if entry.get('session') == session:
            _stop_entry(state, run_id, entry)
    if active_run_count() >= max_streams(enc, app) and not _free_a_stream(rdir, state):
        raise LiveError(503, 'every live transcoding stream is busy')
    _start_run(app, rdir, state, video, height, enc, n, session, source)


# A paused run whose viewers have asked for nothing in this long gives its stream up to
# a new one at the limit, rather than the new viewer being turned away.
_YIELD_AFTER_SECONDS = 15


def _free_a_stream(own_rdir, own_state):
    """At the stream limit, stop one run that is only waiting: paused, ahead of
    viewers who have stopped asking for more. Returns whether one was stopped.

    Other renditions are only tried without waiting for their locks: a request there
    could be doing this very thing the other way round."""
    now = time.time()
    try:
        entries = list(_runs_dir().iterdir())
    except FileNotFoundError:
        return False

    def idle(entry):
        return entry and entry.get('paused') and now - entry.get('wanted_at', now) > _YIELD_AFTER_SECONDS

    for entry_file in entries:
        try:
            rdir = json.loads(entry_file.read_text()).get('rdir')
        except (OSError, ValueError, AttributeError):
            continue
        if not rdir:
            # A size of a live stream (live_ladder.py), which stops by itself.
            continue
        rdir = Path(rdir)
        run_id = entry_file.name
        if rdir == own_rdir:
            entry = own_state['runs'].get(run_id)
            if idle(entry):
                _stop_entry(own_state, run_id, entry)
                return True
            continue
        try:
            with _locked(rdir, create=False, blocking=False) as state:
                entry = state['runs'].get(run_id)
                if idle(entry):
                    _stop_entry(state, run_id, entry)
                    return True
        except (Gone, OSError):
            continue
    return False


def _rendition_dir(video_id, height, enc, source_hash):
    return root() / video_id / f'{height}p-{enc}-{source_hash}'


def segment(video, height, source_hash, n, session):
    """The path of segment n of a live quality, made if need be. Waits up to
    WAIT_SECONDS for it. Raises LiveError when it can't be had."""
    app = current_app._get_current_object()
    enc, source, rendition = _rendition(video, height)
    if rendition != source_hash:
        raise LiveError(404, 'the video has changed')  # the player loads the playlist again
    if n < 0 or n >= segment_count(_duration(video.info)):
        raise LiveError(404, 'no such segment')
    session = clean_session(session)
    rdir = _rendition_dir(video.video_id, height, enc, source_hash)
    path = rdir / f'{n}.ts'
    deadline = time.time() + WAIT_SECONDS
    fetched = False
    # Whatever this leaves behind is the sweep's once no one has asked for it in a while.
    sweep_at(time.time() + RENDITION_IDLE_SECONDS + SWEEP_MARGIN_SECONDS, app)
    while True:
        fetch_key = None
        with _locked(rdir) as state:
            now = time.time()
            state['viewers'][session] = {'want': n, 'at': now}
            state['viewers'] = {s: v for s, v in state['viewers'].items()
                                if now - v.get('at', 0) < RUN_IDLE_SECONDS * 2}
            state['last_access'] = now
            if not path.exists():
                cached = state['remote'].get(str(n))
                if isinstance(cached, dict) and cached.get('key') and not fetched:
                    fetch_key = cached['key']
                else:
                    _ensure_run(app, rdir, state, video, height, enc, n, session, source)
        if path.exists():
            return path
        if fetch_key:
            fetched = True
            try:
                remote_storage.download(fetch_key, path)
                return path
            except Exception as e:
                logger.warning(f"Live transcoding: could not fetch cached segment {fetch_key}: {e}")
                continue
        # Wait for it, looking again at the runs every second in case the one making
        # it stops.
        until = min(time.time() + 1, deadline)
        while time.time() < until:
            if path.exists():
                return path
            time.sleep(0.1)
        if time.time() >= deadline:
            raise LiveError(504, 'timed out waiting for ffmpeg')


def _stop_own_runs():
    with _own_runs_lock:
        runs = list(_own_runs.values())
    for run in runs:
        _signal(run, signal.SIGKILL)


atexit.register(_stop_own_runs)


# ---------------------------------------------------------------------------
# The cache
# ---------------------------------------------------------------------------

def remote_key(video_id, rendition, n, app=None):
    app = app or current_app
    prefix = (app.config.get('S3_PREFIX') or '').strip('/')
    base = f'live/{video_id}/{rendition}/{n}.ts'
    return f'{prefix}/{base}' if prefix else base


def remote_prefix(video_id=None, app=None):
    app = app or current_app
    prefix = (app.config.get('S3_PREFIX') or '').strip('/')
    base = f'live/{video_id}/' if video_id else 'live/'
    return f'{prefix}/{base}' if prefix else base


_uploads = queue.Queue()
_uploader = {'thread': None}
_uploader_lock = threading.Lock()


def _cache_new_segments(app, run, moved):
    """Copy newly finished segments to the bucket, when that is where the cache is."""
    cache = cache_settings(app=app)
    if not (cache['enabled'] and cache['storage'] == 's3'):
        return
    for n in moved:
        _uploads.put((app, run.rdir, run.video_id, run.rendition, n))
    with _uploader_lock:
        if _uploader['thread'] is None or not _uploader['thread'].is_alive():
            _uploader['thread'] = threading.Thread(target=_upload_loop, name='live-uploads', daemon=True)
            _uploader['thread'].start()


def _upload_loop():
    while True:
        app, rdir, video_id, rendition, n = _uploads.get()
        path = rdir / f'{n}.ts'
        with app.app_context():
            try:
                if not path.exists():
                    continue
                key = remote_key(video_id, rendition, n, app=app)
                size = path.stat().st_size
                remote_storage.upload(path, key, app=app)
                try:
                    with _locked(rdir, create=False) as state:
                        state['remote'][str(n)] = {'key': key, 'size': size}
                except Gone:
                    # Evicted while uploading: what was just uploaded goes too.
                    remote_storage.delete_keys([key], app=app)
            except Exception as e:
                logger.warning(f"Live transcoding: could not copy {path} to the bucket: {e}")


def _local_segments(rdir):
    total = 0
    found = []
    try:
        for entry in os.scandir(rdir):
            if entry.name.endswith('.ts') and entry.is_file():
                size = entry.stat().st_size
                total += size
                found.append((entry.name, size))
    except FileNotFoundError:
        pass
    return found, total


def purge_video(video_id, app=None):
    """Delete every live rendition of a video, local and in the bucket: for a video
    that has been deleted."""
    app = app or current_app
    vdir = root(app) / video_id
    keys = []
    if vdir.exists():
        for rdir in vdir.iterdir():
            if not rdir.is_dir():
                continue
            try:
                with _locked(rdir, create=False) as state:
                    for run_id, entry in list(_live_runs(state).items()):
                        _stop_entry(state, run_id, entry)
                    keys += [v['key'] for v in state['remote'].values() if isinstance(v, dict) and v.get('key')]
                    shutil.rmtree(rdir, ignore_errors=True)
            except Gone:
                continue
        shutil.rmtree(vdir, ignore_errors=True)
    if keys and remote_storage.enabled(app):
        remote_storage.delete_keys(keys, app=app)


def _drop_rendition(rdir, state, delete_remote=True):
    """Delete a rendition: its local files, and with delete_remote its segments in the
    bucket. Called with its lock held."""
    keys = [v['key'] for v in state['remote'].values() if isinstance(v, dict) and v.get('key')]
    if delete_remote and keys and remote_storage.enabled():
        failed = remote_storage.delete_keys(keys)
        state['remote'] = {n: v for n, v in state['remote'].items()
                           if isinstance(v, dict) and v.get('key') in failed}
        if state['remote']:
            return False  # try again on the next sweep
    shutil.rmtree(rdir, ignore_errors=True)
    return True


def _rendition_dirs(live_root):
    """(video dir, [its rendition dirs]) for every video under live_root."""
    try:
        vdirs = list(live_root.iterdir())
    except FileNotFoundError:
        return []
    found = []
    for vdir in vdirs:
        if not vdir.is_dir() or vdir.name.startswith('.'):
            continue
        try:
            found.append((vdir, [rdir for rdir in vdir.iterdir() if rdir.is_dir()]))
        except FileNotFoundError:
            continue
    return found


def cache_usage(app=None):
    """{'used_bytes', 'videos'}: how much the cache holds now, on local disk and in the
    bucket together, and of how many videos. A segment kept in both places counts once,
    as it does toward the cache size."""
    app = app or current_app
    used = 0
    videos = 0
    for _, rdirs in _rendition_dirs(root(app)):
        held = 0
        for rdir in rdirs:
            remote = _load(rdir)['remote']
            held += sum(v.get('size', 0) for v in remote.values() if isinstance(v, dict))
            local, _ = _local_segments(rdir)
            held += sum(size for name, size in local if name[:-3] not in remote)
        used += held
        videos += 1 if held else 0
    return {'used_bytes': used, 'videos': videos}


def clear_cache(app=None):
    """Delete what the cache holds, local and in the bucket, except the qualities being
    streamed right now: deleting those would stop playback. Returns {'cleared', 'in_use',
    'failed'}, counted in qualities of a video; failed ones kept segments the bucket
    wouldn't delete, which the sweep tries again."""
    app = app or current_app
    cleared = in_use = failed = 0
    for vdir, rdirs in _rendition_dirs(root(app)):
        for rdir in rdirs:
            try:
                with _locked(rdir, create=False) as state:
                    if _live_runs(state):
                        in_use += 1
                    elif _drop_rendition(rdir, state):
                        cleared += 1
                    else:
                        failed += 1
            except Gone:
                continue
        try:
            vdir.rmdir()  # only when empty
        except OSError:
            pass
    logger.info(f"Live transcoding: cache cleared ({cleared} cleared, {in_use} being streamed, {failed} failed)")
    if failed:
        sweep_at(time.time() + SWEEP_RETRY_SECONDS)
    return {'cleared': cleared, 'in_use': in_use, 'failed': failed}


def sweep(app=None):
    """Clean up: stop runs whose worker has gone, delete what is idle without the
    cache, delete renditions of deleted or changed videos, and bring the cache back
    under its size. Returns when it next has something to do (epoch seconds): just
    after the first rendition still in use goes idle, or a retry for what the bucket
    wouldn't delete; None when nothing is left until someone streams again."""
    from .models import Video
    app = app or current_app
    live_root = root(app)
    if not live_root.exists():
        return None
    now = time.time()
    next_at = None

    def again(at):
        nonlocal next_at
        next_at = at if next_at is None else min(next_at, at)

    def when_idle(state):
        # Just past the moment `idle` below turns true for it.
        return max(state.get('last_access') or 0, now) + RENDITION_IDLE_SECONDS + SWEEP_MARGIN_SECONDS
    enc_now = mode(app)
    cache = cache_settings(app=app)

    # Registry entries for runs that are gone, or whose worker is.
    try:
        for entry_file in list((live_root / '.runs').iterdir()):
            try:
                info = json.loads(entry_file.read_text())
            except (OSError, ValueError):
                continue
            if not _pid_alive(info.get('pid')):
                _unregister(entry_file.name, live_root)
    except FileNotFoundError:
        pass

    candidates = []  # (last access, size, rdir) of idle renditions the cache keeps
    for vdir in live_root.iterdir():
        if not vdir.is_dir() or vdir.name.startswith('.'):
            continue
        video = Video.query.filter_by(video_id=vdir.name).first()
        current = None
        if video is not None and video.info is not None and enc_now:
            _, token = _source(video)
            current = _source_hash(token, enc_now) if token else None
        for rdir in list(vdir.iterdir()):
            if not rdir.is_dir():
                continue
            match = _RENDITION_RE.match(rdir.name)
            try:
                with _locked(rdir, create=False) as state:
                    running = _live_runs(state)
                    for run_dir in rdir.glob('run-*'):
                        if run_dir.name[4:] not in running:
                            shutil.rmtree(run_dir, ignore_errors=True)
                    if running:
                        again(when_idle(state))
                        continue
                    idle = now - (state.get('last_access') or 0) > RENDITION_IDLE_SECONDS
                    stale = (video is None or not match or match.group(2) != enc_now
                             or match.group(3) != current)
                    if stale and (idle or video is None):
                        if not _drop_rendition(rdir, state):
                            again(now + SWEEP_RETRY_SECONDS)
                        continue
                    if not idle:
                        again((state.get('last_access') or 0) + RENDITION_IDLE_SECONDS + SWEEP_MARGIN_SECONDS)
                        continue
                    if not cache['enabled']:
                        if not _drop_rendition(rdir, state):
                            again(now + SWEEP_RETRY_SECONDS)
                        continue
                    if cache['storage'] == 's3':
                        # The bucket holds it: the local copies go, except any that never
                        # made it there.
                        for name, _ in _local_segments(rdir)[0]:
                            if name[:-3] in state['remote']:
                                (rdir / name).unlink(missing_ok=True)
                        size = sum(v.get('size', 0) for v in state['remote'].values() if isinstance(v, dict))
                        size += _local_segments(rdir)[1]
                    else:
                        if state['remote'] and remote_storage.enabled(app):
                            # Kept in the bucket before the cache moved to local disk.
                            failed = remote_storage.delete_keys(
                                [v['key'] for v in state['remote'].values() if isinstance(v, dict)], app=app)
                            state['remote'] = {n: v for n, v in state['remote'].items()
                                               if isinstance(v, dict) and v.get('key') in failed}
                            if state['remote']:
                                again(now + SWEEP_RETRY_SECONDS)
                        size = _local_segments(rdir)[1]
                    candidates.append((state.get('last_access') or 0, size, rdir))
            except Gone:
                continue
        try:
            vdir.rmdir()  # only when empty
        except OSError:
            pass

    if cache['enabled']:
        total = sum(size for _, size, _ in candidates)
        # Not-idle renditions count toward the size too.
        for vdir in live_root.iterdir():
            if vdir.is_dir() and not vdir.name.startswith('.'):
                for rdir in vdir.iterdir():
                    if rdir.is_dir() and rdir not in {c[2] for c in candidates}:
                        total += _local_segments(rdir)[1]
        for _, size, rdir in sorted(candidates, key=lambda c: c[0]):
            if total <= cache['size_bytes']:
                break
            try:
                with _locked(rdir, create=False) as state:
                    if _live_runs(state) or now - (state.get('last_access') or 0) <= RENDITION_IDLE_SECONDS:
                        continue
                    if _drop_rendition(rdir, state):
                        total -= size
                    else:
                        again(now + SWEEP_RETRY_SECONDS)
            except Gone:
                continue
    return next_at


def run_sweep(app=None):
    """sweep(), unless another process is sweeping right now: then a minute from now,
    to look again."""
    app = app or current_app._get_current_object()
    live_root = root(app)
    if not live_root.exists():
        return None
    fd = os.open(live_root / '.sweep.lock', os.O_RDWR | os.O_CREAT, 0o644)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return time.time() + MIN_SWEEP_GAP_SECONDS * 2
        return sweep(app)
    finally:
        os.close(fd)


# Each web worker keeps at most one timer for the sweep, armed for when it next has
# something to do, and only then: nothing runs while no one streams. It is armed by
# a segment request (for when that rendition goes idle), by the sweep itself (for
# what it left), by a settings change, and a minute after the worker starts, which
# also covers anything a recycled worker's timer would have done. The sweep runs in
# the worker's own thread rather than a new process; a lock keeps two workers from
# sweeping at once.

_sweeper_lock = threading.Lock()
_sweeper = {'app': None, 'timer': None, 'at': None, 'last': 0.0}


def start_sweeping(app):
    """In a web worker that serves requests: sweep once soon after it starts, if
    anything has ever been streamed, and from then on only when there's work."""
    _sweeper['app'] = app
    if root(app).exists():
        sweep_at(time.time() + START_SWEEP_SECONDS, app)


def sweep_soon():
    """After a settings change: the cache may have been turned off or made smaller."""
    sweep_at(time.time() + SWEEP_MARGIN_SECONDS)


def sweep_at(at, app=None):
    """Arm this worker's sweep for `at` (epoch seconds), unless it's already armed
    sooner. Only in a web worker (start_sweeping); a CLI command leaves it alone."""
    if _sweeper['app'] is None:
        return
    app = app or _sweeper['app']
    with _sweeper_lock:
        at = max(at, _sweeper['last'] + MIN_SWEEP_GAP_SECONDS)
        if _sweeper['timer'] is not None:
            if _sweeper['at'] <= at:
                return
            _sweeper['timer'].cancel()
        timer = threading.Timer(max(0.0, at - time.time()), _sweep_now, args=[app])
        timer.daemon = True
        _sweeper['timer'], _sweeper['at'] = timer, at
        timer.start()


def _sweep_now(app):
    from . import db
    with _sweeper_lock:
        _sweeper['timer'] = _sweeper['at'] = None
        _sweeper['last'] = time.time()
    next_at = None
    with app.app_context():
        try:
            next_at = run_sweep(app)
        except Exception as e:
            logger.error(f"Live transcoding: the sweep failed: {e}")
            next_at = time.time() + SWEEP_RETRY_SECONDS
        finally:
            db.session.remove()
    if next_at is not None:
        sweep_at(next_at, app)


def _reset_sweeper():
    """Cancel the timer and forget the app: for tests."""
    with _sweeper_lock:
        if _sweeper['timer'] is not None:
            _sweeper['timer'].cancel()
        _sweeper.update(app=None, timer=None, at=None, last=0.0)
