import os
import fcntl
import tempfile
from contextlib import contextmanager
from pathlib import Path
import json
import subprocess as sp
import xxhash
from fireshare import logger
from fireshare.constants import TONEMAP_OPERATORS, TONEMAP_PLACEBO_ONLY, TONEMAP_OFF  # noqa: F401 (re-exported)
from fireshare.render_limits import MemoryWatch
import time
import glob
import shutil
import re
import threading
from datetime import datetime

# Corruption indicators to detect during video validation
# These are ffmpeg error messages that indicate file corruption
VIDEO_CORRUPTION_INDICATORS = [
    "Corrupt frame detected",
    "No sequence header",
    "Error submitting packet to decoder",
    "Invalid data found when processing input",
    "Decode error rate",
    "moov atom not found",
    "Invalid NAL unit size",
    "non-existing PPS",
    "Could not find codec parameters",
]

# Corruption indicators that are known false positives for AV1 files
# These warnings can occur during initial frame decoding of valid AV1 files
# and should be ignored if the decode test succeeds (returncode 0)
# Note: Values are lowercase for consistent case-insensitive matching
AV1_FALSE_POSITIVE_INDICATORS = frozenset([
    "corrupt frame detected",
    "no sequence header",
    "error submitting packet to decoder",
    "decode error rate",
    "invalid nal unit size",
    "non-existing pps",
])

# Known AV1 codec names as reported by ffprobe (lowercase for matching)
# These are used to detect AV1-encoded source files for special handling
AV1_CODEC_NAMES = frozenset([
    'av1',
    'libaom-av1',
    'libsvtav1',
    'av1_nvenc',
    'av1_qsv',
])

def lock_exists(path: Path, filename: str = "fireshare.lock"):
    """
    Checks if a lockfile exists and the owning process is still alive.
    Automatically removes stale locks left by crashed processes.
    """
    lockfile = path / filename
    if not lockfile.exists():
        return False
    try:
        with open(lockfile, 'r') as f:
            pid = int(f.read().strip())
        os.kill(pid, 0)  # signal 0 just checks liveness, sends nothing
        return True
    except (ValueError, ProcessLookupError, OSError):
        logger.debug(f"Removing stale lockfile at {str(lockfile)}")
        try:
            os.remove(lockfile)
        except Exception:
            pass
        return False

# Held by `fireshare transcode` (the scan) while it runs, with its pid in it.
TRANSCODE_LOCK = "fireshare_transcode.lock"


def lock_pid(path: Path, filename: str = "fireshare.lock"):
    """The pid of the live process holding this lock file, or None (see lock_exists)."""
    if not lock_exists(path, filename):
        return None
    try:
        return int((path / filename).read_text().strip())
    except (OSError, ValueError):
        return None


def create_lock(path: Path, filename: str = "fireshare.lock"):
    """
    Creates the lock file, writing the current PID so stale locks can be detected.
    """
    lockfile = path / filename
    if not lockfile.exists():
        logger.debug(f"A lockfile has been created at {str(lockfile)}")
        with open(lockfile, 'w') as f:
            f.write(str(os.getpid()))

def remove_lock(path: Path, filename: str = "fireshare.lock"):
    """
    Deletes the lock file
    """
    lockfile = path / filename
    if lockfile.exists():
        logger.debug(f"A lockfile has been removed at {str(lockfile)}")
        os.remove(lockfile)

def remove_lock_if_mine(path: Path, filename: str = "fireshare.lock"):
    """
    Deletes the lock file only when this process created it. Once a process has
    released its lock, another one may have taken it.
    """
    try:
        with open(path / filename, 'r') as f:
            mine = int(f.read().strip()) == os.getpid()
    except (OSError, ValueError):
        return
    if mine:
        remove_lock(path, filename)


_VIDEO_LOCK_DIR = Path(tempfile.gettempdir()) / "fireshare-video-locks"

def _open_video_lock_file(video_id):
    # The web process and a `fireshare` command run by hand through `docker exec` are
    # different users, so the directory is left open to everyone, like /tmp itself.
    try:
        _VIDEO_LOCK_DIR.mkdir()
        os.chmod(_VIDEO_LOCK_DIR, 0o1777)
    except FileExistsError:
        pass
    path = _VIDEO_LOCK_DIR / f"{video_id}.lock"
    # Read-only is enough for flock. O_CREAT only ever runs with O_EXCL, because Linux
    # refuses O_CREAT on another user's file in a sticky directory (protected_regular).
    try:
        return os.open(path, os.O_RDONLY)
    except FileNotFoundError:
        pass
    try:
        return os.open(path, os.O_RDONLY | os.O_CREAT | os.O_EXCL, 0o644)
    except FileExistsError:
        return os.open(path, os.O_RDONLY)

@contextmanager
def video_lock(video_id, wait=True):
    """
    Hold the lock on one video's crop and transcodes for the length of the block.

    Saving a crop rebuilds them in a thread of the web process while the scheduled
    scan transcodes in a process of its own, and the two used to write the same files
    at once. Yields True once the lock is held, or False straight away when wait is
    False and someone else holds it. flock is released by the kernel when its holder
    exits, so a crash can never leave a video locked. The files live in the local
    temp dir because every process that takes the lock runs in the same container.
    """
    try:
        fd = _open_video_lock_file(video_id)
    except OSError as ex:
        logger.warning(f"Could not open the lock for video {video_id}, continuing without it: {ex}")
        yield True
        return
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX if wait else fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            held = False
        else:
            held = True
        yield held
    finally:
        os.close(fd)  # releases the lock


# How long a rebuild marker counts while nothing holds the video's lock: the time a
# save's thread takes to start and take the lock. Past it, the worker that wrote the
# marker has died with its thread.
_REBUILD_START_GRACE_SECONDS = 10


def _rebuild_markers(video_id):
    """The markers of this video's unfinished rebuilds, one per save."""
    return list(_VIDEO_LOCK_DIR.glob(f"{video_id}.rebuilding.*"))


def mark_video_rebuilding(video_id):
    """Record that a save's rebuild of this video (api.video._rebuild_derived_async)
    has been started, for the editor to follow (video_rebuilding). Returns the token
    to pass to unmark_video_rebuilding when it is done. Each save has a marker of its
    own, so one replaced part-way never ends a newer one's."""
    token = f"{os.getpid()}-{threading.get_ident()}-{time.time_ns()}"
    try:
        os.close(_open_video_lock_file(video_id))  # makes the shared directory
        (_VIDEO_LOCK_DIR / f"{video_id}.rebuilding.{token}").touch()
    except OSError as e:
        logger.warning(f"Could not mark video {video_id} as rebuilding: {e}")
    return token


def unmark_video_rebuilding(video_id, token):
    try:
        (_VIDEO_LOCK_DIR / f"{video_id}.rebuilding.{token}").unlink()
    except OSError:
        pass


def video_rebuilding(video_id):
    """Whether a save's rebuild of this video is still running or waiting to run.

    A rebuild holds the video's lock while it runs, and waits on whoever holds it
    before that. A marker with the lock free has only just been written, or its
    worker died with the thread (the kernel frees a dead process's flock), and is
    removed once it is older than that.
    """
    markers = _rebuild_markers(video_id)
    if not markers:
        return False
    with video_lock(video_id, wait=False) as free:
        if not free:
            return True
    now = time.time()
    live = False
    for marker in markers:
        try:
            if now - marker.stat().st_mtime < _REBUILD_START_GRACE_SECONDS:
                live = True
            else:
                marker.unlink()
        except OSError:
            pass
    return live


@contextmanager
def data_file_lock(filename):
    """
    Hold the lock on one file in the data directory while it is read, changed and
    written back, so two processes doing that at once don't drop each other's change.
    Waits for it. It is a video_lock under a name no video id can have.
    """
    with video_lock(f"data-{filename}"):
        yield


# Transcoding status file functions
TRANSCODING_STATUS_FILE = "transcoding_status.json"

def write_transcoding_status(data_path: Path, current: int, total: int, current_video: str = None, pid: int = None, percent: float = None, eta_seconds: float = None, resolution: str = None, editor: bool = False):
    """
    Writes the current transcoding progress to a status file.
    Called by the CLI during transcoding to report progress.
    If pid is provided, it will be included. Otherwise, uses the current process PID.
    percent and eta_seconds are optional per-video progress info from ffmpeg.
    resolution is the target resolution (e.g., "1080p").
    editor marks an editor's rebuild, which runs in a web worker under the worker's
    pid: cancelling asks it to stop rather than killing that pid.
    """
    status_file = data_path / TRANSCODING_STATUS_FILE

    # Always include a concrete PID for liveness checks in SSE/API consumers.
    # CLI calls omit pid, so stamp the current process PID in that case.
    if pid is None:
        pid = os.getpid()

    status = {
        "is_running": True,
        "current": current,
        "total": total,
        "current_video": current_video,
        "pid": pid
    }
    # Include progress data if available
    if percent is not None:
        status["percent"] = round(percent, 1)
    if eta_seconds is not None:
        status["eta_seconds"] = round(eta_seconds)
    if resolution is not None:
        status["resolution"] = resolution
    if editor:
        status["editor"] = True
    tmp_file = status_file.with_suffix(f"{status_file.suffix}.tmp")
    try:
        with open(tmp_file, 'w') as f:
            json.dump(status, f)
        # Atomic replace prevents readers from seeing partial JSON.
        os.replace(tmp_file, status_file)
    except Exception as e:
        logger.warning(f"Failed to write transcoding status: {e}")
        try:
            if tmp_file.exists():
                os.remove(tmp_file)
        except Exception:
            pass

def read_transcoding_status(data_path: Path) -> dict:
    """
    Reads the current transcoding progress from the status file.
    Returns default values if file doesn't exist or is invalid.
    """
    status_file = data_path / TRANSCODING_STATUS_FILE
    default_status = {"is_running": False, "current": 0, "total": 0, "current_video": None, "pid": None}

    if not status_file.exists():
        return default_status

    try:
        with open(status_file, 'r') as f:
            return json.load(f)
    except Exception as e:
        logger.warning(f"Failed to read transcoding status: {e}")
        return default_status

def clear_transcoding_status(data_path: Path):
    """
    Removes the transcoding status file when transcoding completes or is cancelled.
    """
    status_file = data_path / TRANSCODING_STATUS_FILE
    if status_file.exists():
        try:
            os.remove(status_file)
        except Exception as e:
            logger.warning(f"Failed to remove transcoding status file: {e}")

def clear_transcoding_status_if_mine(data_path: Path):
    """
    Removes the status file only when this process wrote it last. An editor's rebuild
    thread reports through the same file as the scheduled scan, which runs in its own
    process; whichever finishes first must not wipe the other's progress.
    """
    if read_transcoding_status(data_path).get('pid') == os.getpid():
        clear_transcoding_status(data_path)


TRANSCODE_CANCEL_FILE = "transcoding_cancelled_at"


def request_transcode_cancel(data_path: Path):
    """
    Ask the editors' rebuilds to stop: the SDR copy and transcodes a saved crop or tone
    map makes in a thread of a web worker. A worker can't be killed for that the way the
    scan's own process is, so the time of the request is written down for each rebuild
    to find (see transcode_cancel_requested_since); every worker reads the same file.
    """
    path = data_path / TRANSCODE_CANCEL_FILE
    tmp = path.with_name(path.name + '.tmp')
    try:
        tmp.write_text(repr(time.time()))
        os.replace(tmp, path)
    except OSError as e:
        logger.warning(f"Failed to record the transcode cancel: {e}")


def transcode_cancel_requested_since(data_path: Path, since: float) -> bool:
    """Whether a cancel came in at or after `since`, a time.time()."""
    try:
        return float((data_path / TRANSCODE_CANCEL_FILE).read_text()) >= since
    except (OSError, ValueError):
        return False


def video_id(path: Path, mb=16):
    """
    Calculates the id of a video by using xxhash on the first 16mb (or the whole file if it's less than that)
    """
    with path.open('rb', 0) as f:
        file_header = f.read(int(1024*1024*mb))
    return xxhash.xxh3_128_hexdigest(file_header)

def get_media_info(path, formats=None):
    """The streams of a media file as ffprobe reports them, or None. `formats` limits what
    ffprobe may open the file as, e.g. 'mov,matroska' for MP4/MOV/WebM, so a file whose
    name lies about its type (an ffconcat/HLS/DASH playlist named .mp4) is refused instead
    of followed to the files it points at (GHSA-ccq4-hh84-9v79)."""
    try:
        cmd = ['ffprobe', '-v', 'quiet', '-print_format', 'json', '-show_entries', 'stream']
        if formats:
            cmd += ['-format_whitelist', formats]
        cmd.append(str(path))
        logger.debug(f"$ {' '.join(cmd)}")
        data = json.loads(sp.check_output(cmd).decode('utf-8'))
        return data['streams']
    except Exception as ex:
        logger.warning('Could not extract video info')
        return None

def get_video_duration(path, formats=None):
    """
    Get the duration of a video file in seconds.
    
    Args:
        path: Path to the video file
        formats: What it may be opened as (see get_media_info)
    
    Returns:
        float: Duration in seconds, or None if unable to determine
    """
    try:
        cmd = ['ffprobe', '-v', 'quiet', '-print_format', 'json', '-show_entries', 'format=duration',
               *(['-format_whitelist', formats] if formats else []), str(path)]
        logger.debug(f"$ {' '.join(cmd)}")
        data = json.loads(sp.check_output(cmd).decode('utf-8'))
        if 'format' in data and 'duration' in data['format']:
            return float(data['format']['duration'])
    except Exception as ex:
        logger.debug(f'Could not extract video duration: {ex}')
    return None

def get_video_framerate(path):
    """
    Get the average frame rate of a video file's first video stream.

    Returns:
        float: Frames per second, or None if unable to determine
    """
    try:
        cmd = ['ffprobe', '-v', 'quiet', '-print_format', 'json', '-select_streams', 'v:0',
               '-show_entries', 'stream=avg_frame_rate,r_frame_rate', str(path)]
        logger.debug(f"$ {' '.join(cmd)}")
        stream = json.loads(sp.check_output(cmd).decode('utf-8'))['streams'][0]
        for key in ('avg_frame_rate', 'r_frame_rate'):
            num, _, den = stream.get(key, '').partition('/')
            if num and den and float(den) > 0 and float(num) > 0:
                return float(num) / float(den)
    except Exception as ex:
        logger.debug(f'Could not extract video frame rate: {ex}')
    return None

def validate_video_file(path, timeout=30):
    """
    Validate that a video file is not corrupt and can be decoded.
    
    This function performs a quick decode test on the first few seconds of the video
    to detect corruption issues like missing sequence headers, corrupt frames, etc.
    
    For AV1 files, validation is more lenient as some AV1 encoders produce files
    that generate warnings during initial frame decoding but play back correctly.
    
    Args:
        path: Path to the video file
        timeout: Maximum time in seconds to wait for validation (default: 30)
    
    Returns:
        tuple: (is_valid: bool, error_message: str or None, preferred_decoder: str or None)
            - (True, None, None) if the video is valid with the default decoder
            - (True, None, 'libdav1d') if valid only with the dav1d fallback decoder
            - (False, error_message, None) if the video is corrupt or unreadable
    """
    # Check if ffprobe and ffmpeg are available using shutil.which
    if not shutil.which('ffprobe'):
        return False, "ffprobe command not found - ensure ffmpeg is installed", None
    if not shutil.which('ffmpeg'):
        return False, "ffmpeg command not found - ensure ffmpeg is installed", None

    try:
        # First, check if ffprobe can read the stream information
        probe_cmd = [
            'ffprobe', '-v', 'error', '-select_streams', 'v:0',
            '-show_entries', 'stream=codec_name,width,height',
            '-of', 'json', str(path)
        ]
        logger.debug(f"Validating video file: {' '.join(probe_cmd)}")

        probe_result = sp.run(probe_cmd, capture_output=True, text=True, timeout=timeout)

        if probe_result.returncode != 0:
            error_msg = probe_result.stderr.strip() if probe_result.stderr else "Unknown error reading video metadata"
            return False, f"ffprobe failed: {error_msg}", None

        # Check if we got valid stream data
        # Note: -select_streams v:0 in probe_cmd ensures only video streams are returned
        try:
            probe_data = json.loads(probe_result.stdout)
            streams = probe_data.get('streams', [])
            if not streams:
                return False, "No video streams found in file", None
        except json.JSONDecodeError:
            return False, "Failed to parse video metadata", None

        # Get the codec name from the video stream
        # Safe to access streams[0] because we checked for empty streams above
        video_stream = streams[0]
        codec_name = video_stream.get('codec_name', '').lower()

        # Detect if the source file is AV1-encoded
        # AV1 files may produce false positive corruption warnings during initial frame decoding
        is_av1_source = codec_name in AV1_CODEC_NAMES

        def _run_decode_test(decoder=None):
            """Run the 2-second decode test, optionally with an explicit input decoder."""
            cmd = ['ffmpeg', '-v', 'error', '-t', '2']
            if decoder:
                cmd.extend(['-c:v', decoder])
            cmd.extend(['-i', str(path), '-f', 'null', '-'])
            logger.debug(f"Decode test: {' '.join(cmd)}")
            return sp.run(cmd, capture_output=True, text=True, timeout=timeout)

        decode_result = _run_decode_test()

        # Check for decode errors - only treat as error if return code is non-zero
        # or if stderr contains known corruption indicators
        stderr = decode_result.stderr.strip() if decode_result.stderr else ""
        stderr_lower = stderr.lower()

        # For AV1 files, be more lenient about certain error messages
        # Some AV1 encoders produce files that generate warnings/errors during initial
        # frame decoding (e.g., "Corrupt frame detected", "No sequence header") but
        # play back correctly. This is especially common with files that use temporal
        # scalability or have non-standard sequence header placement.
        if is_av1_source:
            # Check if the only errors are known false positives for AV1
            found_real_error = False
            found_false_positive = False
            libaom_unsupported = False

            for indicator in VIDEO_CORRUPTION_INDICATORS:
                indicator_lower = indicator.lower()
                if indicator_lower in stderr_lower:
                    if indicator_lower in AV1_FALSE_POSITIVE_INDICATORS:
                        found_false_positive = True
                    else:
                        found_real_error = True
                        if indicator_lower == "invalid data found when processing input":
                            libaom_unsupported = True
                        else:
                            return False, f"Video file appears to be corrupt: {indicator}", None

            # If libaom can't handle this bitstream, try dav1d as a fallback
            if libaom_unsupported:
                if check_dav1d_available():
                    logger.debug("libaom cannot decode this AV1 bitstream, retrying with dav1d...")
                    dav1d_result = _run_decode_test(decoder='libdav1d')
                    if dav1d_result.returncode == 0:
                        logger.debug("AV1 file validated successfully with dav1d decoder")
                        return True, None, 'libdav1d'
                    dav1d_stderr = dav1d_result.stderr.strip() if dav1d_result.stderr else ""
                    return False, f"AV1 decode failed with both libaom and dav1d: {dav1d_stderr[:200]}", None
                return False, "AV1 file uses features unsupported by the libaom decoder (dav1d not available)", None

            # If we only found false positives (no real errors), the file is valid
            if found_false_positive and not found_real_error:
                logger.debug(f"AV1 file had known false positive warnings during validation (ignoring): {stderr[:200]}")
                return True, None, None

            # If returncode is non-zero, fail (either with stderr message or generic failure)
            if decode_result.returncode != 0:
                if stderr:
                    return False, f"Decode test failed: {stderr[:200]}", None
                else:
                    return False, "Decode test failed with no error message", None

            return True, None, None
        else:
            # For non-AV1 files, use strict validation
            if decode_result.returncode != 0:
                # Decode failed - check for specific corruption indicators
                for indicator in VIDEO_CORRUPTION_INDICATORS:
                    if indicator.lower() in stderr_lower:
                        return False, f"Video file appears to be corrupt: {indicator}", None
                # Generic decode failure
                return False, f"Decode test failed: {stderr[:200] if stderr else 'Unknown error'}", None

            # Return code is 0 (success), but check for corruption indicators in warnings
            for indicator in VIDEO_CORRUPTION_INDICATORS:
                if indicator.lower() in stderr_lower:
                    return False, f"Video file appears to be corrupt: {indicator}", None

        return True, None, None

    except sp.TimeoutExpired:
        return False, f"Validation timed out after {timeout} seconds", None
    except FileNotFoundError:
        return False, "Video file not found", None
    except Exception as ex:
        return False, f"Validation error: {str(ex)}", None


def calculate_transcode_timeout(video_path, base_timeout=7200):
    """
    Calculate a smart timeout for video transcoding based on video duration.
    
    For CPU encoding, a reasonable estimate is:
    - Real-time encoding takes duration * 1x
    - Slow CPU encoding can take 10-20x the duration
    - We add a safety margin of 3x on top
    
    Args:
        video_path: Path to the video file
        base_timeout: Base timeout in seconds (used if duration can't be determined)
    
    Returns:
        int: Timeout in seconds
    """
    duration = get_video_duration(video_path)
    
    if duration:
        # Use 60x the video duration as timeout (assumes worst case 20x encoding + 3x safety margin)
        # Minimum of 600 seconds (10 minutes) for very short videos
        calculated_timeout = max(int(duration * 60), 600)
        # Cap at 8 hours to prevent truly stuck processes
        calculated_timeout = min(calculated_timeout, 28800)
        logger.debug(f"Calculated transcode timeout: {calculated_timeout}s for video duration {duration}s")
        return calculated_timeout
    else:
        logger.debug(f"Could not determine video duration, using base timeout: {base_timeout}s")
        return base_timeout

def create_video_crop(source_path, out_path, start_time=None, end_time=None, extra=()):
    """
    Stream-copy a segment of source_path into out_path using FFmpeg.
    start_time / end_time are in seconds (float). None means file start/end.
    Uses -c copy (no re-encode) so this is fast even for large files.
    extra are output options to add, such as library_video.unique_args().
    Returns True on success, False on failure.
    """
    out_path = Path(out_path)
    # Written beside the final path and renamed in on success. nginx serves the crop in
    # place of the original as soon as it exists, and +faststart rewrites the whole file
    # in a second pass, so a crop still being written must never appear under its name.
    tmp_path = out_path.parent / (out_path.stem + '.tmp.mp4')
    cmd = ['ffmpeg', '-y']
    if start_time:
        cmd += ['-ss', str(start_time)]
    if end_time:
        cmd += ['-to', str(end_time)]
    cmd += ['-i', str(source_path), '-c', 'copy', *extra, '-movflags', '+faststart', str(tmp_path)]
    logger.debug(f"$ {' '.join(cmd)}")
    result = sp.call(background_priority(cmd))
    if result == 0:
        os.replace(tmp_path, out_path)
        logger.info(f'Created crop {str(out_path)} (start={start_time}, end={end_time})')
    else:
        tmp_path.unlink(missing_ok=True)
        logger.error(f'Failed to create crop {str(out_path)} (exit code {result})')
    return result == 0


# How long making a filmstrip may take in all, in seconds.
_FILMSTRIP_TIMEOUT = 180


def create_filmstrip(source, out, duration, frames, size, tonemap=None, assume_pq=False):
    """Write a JPEG of `frames` frames of a video side by side, each `size` (width,
    height) and taken at the middle of each equal stretch of its `duration` seconds.
    `tonemap` is the operator an HDR video's frames are tone mapped with, and `assume_pq`
    is as in tonemap_filter. Returns whether it was made.

    The frames are taken one at a time, each by an ffmpeg that opens the video once and
    decodes on one thread, and are joined afterwards at the strip's size. One ffmpeg
    with the video opened once per frame holds a decoder's frames for every one of them
    at once: gigabytes for a 1440p video, more than a small server has.
    """
    out = Path(out)
    width, height = size
    input_args, tonemap_vf = ([], None)
    if tonemap:
        try:
            input_args, tonemap_vf = tonemap_filter(tonemap, assume_pq)
        except ValueError:
            tonemap_vf = None
    pixel = 'yuv420p10le' if tonemap_vf else 'yuv420p'
    if tonemap_vf and not assume_pq:
        # The frames come to the tone mapping by way of files, which don't reliably keep
        # the tags that say how the video's colours are stored. It is told them again.
        tonemap_vf = _colour_tags_filter(source) + tonemap_vf
    # The keyframe's time is before the one asked for, so below zero once ffmpeg counts
    # from there, and ffmpeg drops such a frame and decodes on to the first that isn't.
    # setpts counts from the keyframe instead.
    shape = (f'setpts=PTS-STARTPTS,scale={width}:{height}:force_original_aspect_ratio=increase,'
             f'crop={width}:{height},setsar=1,format={pixel}')
    deadline = time.monotonic() + _FILMSTRIP_TIMEOUT
    tmp = out.with_name(f'filmstrip.{os.urandom(4).hex()}.jpg')
    try:
        with tempfile.TemporaryDirectory(prefix='filmstrip-') as folder:
            pieces = []
            for number in range(frames):
                at = duration * (number + 0.5) / frames
                # Lossless, at the depth the tone mapping below reads.
                piece = Path(folder) / f'{number:03d}.mkv'
                # Without accurate seeking the input starts on the keyframe before the
                # time, which is close enough for a strip, and decodes nothing it does
                # not show.
                cmd = ['ffmpeg', '-v', 'error', '-y', '-threads', '1', '-noaccurate_seek', '-ss', f'{at:.3f}',
                       '-i', str(source), '-map', '0:v:0', '-frames:v', '1', '-vf', shape,
                       '-c:v', 'ffv1', str(piece)]
                error = _filmstrip_step(cmd, deadline)
                if error is None and not (piece.exists() and piece.stat().st_size):
                    error = f'no frame at {at:.3f}s'
                if error is not None:
                    logger.warning(f'Could not make the filmstrip {out.name}: {error}')
                    return False
                pieces.append(piece)
            cmd = ['ffmpeg', '-v', 'error', '-y', *input_args]
            for piece in pieces:
                cmd += ['-i', str(piece)]
            graph = (''.join(f'[{n}:v:0]' for n in range(frames)) + f'hstack=inputs={frames}'
                     + (f',{tonemap_vf}' if tonemap_vf else '') + ',format=yuvj420p[strip]')
            cmd += ['-filter_complex', graph, '-map', '[strip]', '-frames:v', '1', '-q:v', '4', str(tmp)]
            error = _filmstrip_step(cmd, deadline)
            if error is None and not tmp.exists():
                error = 'ffmpeg wrote no strip'
            if error is not None:
                logger.warning(f'Could not make the filmstrip {out.name}: {error}')
                return False
        os.replace(tmp, out)
        return True
    finally:
        tmp.unlink(missing_ok=True)


# ffprobe's name for each colour tag of a video stream, and setparams' name for it.
_COLOUR_TAGS = (('color_primaries', 'color_primaries'), ('color_transfer', 'color_trc'),
                ('color_space', 'colorspace'), ('color_range', 'range'))


def _colour_tags_filter(source):
    """A setparams filter, with its comma, that puts a video's colour tags on frames
    which lost them. Empty when the video has none or ffprobe could not read it."""
    try:
        cmd = ['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries',
               'stream=' + ','.join(name for name, _ in _COLOUR_TAGS), '-of', 'json', str(source)]
        logger.debug(f"$ {' '.join(cmd)}")
        stream = json.loads(sp.run(cmd, capture_output=True, text=True, timeout=60).stdout)['streams'][0]
    except (OSError, sp.SubprocessError, ValueError, KeyError, IndexError):
        return ''
    tags = [f'{option}={stream[name]}' for name, option in _COLOUR_TAGS
            if re.fullmatch(r'[a-z0-9-]+', str(stream.get(name) or '')) and stream[name] != 'unknown']
    return f"setparams={':'.join(tags)}," if tags else ''


def _filmstrip_step(cmd, deadline):
    """Run one of a filmstrip's ffmpeg commands. Returns what went wrong, or None."""
    logger.debug(f"$ {' '.join(cmd)}")
    left = deadline - time.monotonic()
    if left <= 0:
        return 'it timed out'
    try:
        result = sp.run(background_priority(cmd), capture_output=True, text=True, timeout=left)
    except sp.TimeoutExpired:
        return 'it timed out'
    if result.returncode != 0:
        return result.stderr.strip()[-500:] or f'ffmpeg exit code {result.returncode}'
    return None


def has_audio_stream(path):
    """True when the file has an audio stream, False when it has none, None when
    ffprobe could not tell."""
    try:
        cmd = ['ffprobe', '-v', 'quiet', '-select_streams', 'a', '-show_entries', 'stream=index',
               '-of', 'csv=p=0', str(path)]
        logger.debug(f"$ {' '.join(cmd)}")
        return bool(sp.check_output(cmd).decode('utf-8').strip())
    except Exception as ex:
        logger.debug(f'Could not probe {path} for audio: {ex}')
        return None


# How far below the web server ffmpeg runs for work nobody is waiting on: transcodes,
# SDR copies, posters, hover previews, crops. Under load the kernel then serves the
# site's requests first, so a transcode never makes pages slow to answer; on an idle
# machine it runs at full speed all the same.
BACKGROUND_NICENESS = 10


def background_priority(cmd):
    """cmd prefixed to run at BACKGROUND_NICENESS.

    The fireshare commands behind the scheduled scans lower their own priority (see
    cli.cli), and the ffmpeg runs they start inherit it, so this only adds `nice` for a
    process still at a higher priority: a web worker's background thread.
    """
    try:
        current = os.nice(0)
    except OSError:
        return cmd
    if current >= BACKGROUND_NICENESS or not shutil.which('nice'):
        return cmd
    return ['nice', '-n', str(BACKGROUND_NICENESS - current), *cmd]


# The containers faststart_in_place rewrites, by extension, with the format ffmpeg is
# told to write (the temp file's name doesn't end in a video extension, see below).
FASTSTART_FORMATS = {'.mp4': 'mp4', '.m4v': 'mp4', '.mov': 'mov'}
# Room left on the disk beyond the copy itself, so the remux never fills it.
FASTSTART_SPARE_BYTES = 256 * 1024 * 1024
# A stream copy reads and writes the file twice; this is far longer than that takes.
FASTSTART_TIMEOUT = 3600
# A timecode track, which video editors add: one sample, the time the video starts at.
TIMECODE_TAG = 'tmcd'


def moov_before_mdat_at(read_at, size):
    """moov_before_mdat for a file read through read_at(offset, length) -> bytes, of
    `size` bytes: a local file, or an object in the S3 bucket read by range.

    Reads only the top-level atom headers, 16 bytes each, usually two or three.
    """
    offset = 0
    reads = 0
    while offset + 8 <= size and reads < 64:
        reads += 1
        header = read_at(offset, 16)
        if len(header) < 8:
            return None
        atom_size = int.from_bytes(header[0:4], 'big')
        atom_type = header[4:8]
        if atom_size == 1:  # a 64-bit size follows the type
            if len(header) < 16:
                return None
            atom_size = int.from_bytes(header[8:16], 'big')
            if atom_size < 16:
                return None
        elif atom_size == 0:  # runs to the end of the file
            atom_size = size - offset
        elif atom_size < 8:
            return None
        if atom_type == b'moov':
            return True
        if atom_type == b'mdat':
            return False
        offset += atom_size
    return None


def moov_before_mdat(path):
    """Whether an MP4 or MOV file's index (its moov atom) comes before its media data.

    True when it does (the file is already "faststart", or fragmented), False when the
    media data comes first, None when the file's top-level atoms can't be read. Only
    the atom headers are read, so it costs a few small reads whatever the file's size.
    """
    try:
        size = Path(path).stat().st_size
        with Path(path).open('rb') as f:
            def read_at(offset, length):
                f.seek(offset)
                return f.read(length)
            return moov_before_mdat_at(read_at, size)
    except OSError:
        return None


def _stream_signature(path, formats=None):
    """The streams of a file (type, codec and codec tag of each, in order) and its
    duration in seconds, from ffprobe; None when ffprobe can't read it. `formats` limits what
    it may be opened as (see get_media_info)."""
    cmd = ['ffprobe', '-v', 'error', '-show_entries',
           'stream=codec_type,codec_name,codec_tag_string:format=duration', '-of', 'json',
           *(['-format_whitelist', formats] if formats else []), str(path)]
    try:
        out = sp.run(cmd, stdout=sp.PIPE, stderr=sp.DEVNULL, timeout=60, check=True).stdout
        info = json.loads(out)
    except (OSError, sp.SubprocessError, ValueError):
        return None
    streams = [(s.get('codec_type'), s.get('codec_name'), s.get('codec_tag_string'))
               for s in info.get('streams', [])]
    try:
        duration = float(info.get('format', {}).get('duration'))
    except (TypeError, ValueError):
        duration = None
    return streams, duration


def _timecode_last(signature):
    """A _stream_signature with its timecode tracks after the other streams, where
    ffmpeg puts the one it writes."""
    streams, duration = signature
    return sorted(streams, key=lambda s: s[2] == TIMECODE_TAG), duration


def faststart_in_place(path, formats=None):
    """Move an MP4 or MOV file's index to the front, so a browser can start playing it
    and seek in it without first fetching the end of the file. Returns True when the
    file was rewritten.

    It's a remux (ffmpeg -c copy): every stream is kept as it is, nothing is decoded,
    so it costs disk reads and writes, not CPU. An MP4's timecode track is the one
    exception: ffmpeg can't copy it, and writes it anew. The file is left alone when it's
    already faststart, isn't an MP4 or MOV, the disk hasn't room for a second copy,
    ffmpeg fails, or the new file's streams or length differ from the old one's. The
    new file keeps the old one's modified time.

    This changes the file's bytes, and so the id video_id() gives it. Uploads call it
    before the file is first hashed (api/upload.py), so the id is the new file's. For
    a video already in the library, faststart_library keeps the id it has and records
    the new file's size and time, so scans don't hash it again.

    `formats` limits what the file may be opened as (see get_media_info).
    """
    path = Path(path)
    fmt = FASTSTART_FORMATS.get(path.suffix.lower())
    if fmt is None or moov_before_mdat(path) is not False:
        return False
    try:
        st = path.stat()
        free = shutil.disk_usage(path.parent).free
    except OSError as e:
        logger.warning(f'Faststart skipped for {path}: {e}')
        return False
    if free < st.st_size + FASTSTART_SPARE_BYTES:
        logger.warning(f'Faststart skipped for {path}: not enough free disk for a second copy')
        return False
    before = _stream_signature(path, formats)
    if before is None:
        logger.warning(f'Faststart skipped for {path}: ffprobe could not read it')
        return False
    # ffmpeg refuses to copy a timecode track into an MP4 ("Could not find tag for codec
    # none"). Left out, it writes one itself from the timecode it read with the video.
    # The check below still wants it there afterwards.
    left_out = []
    if fmt == 'mp4':
        for i, stream in enumerate(before[0]):
            if stream[2] == TIMECODE_TAG:
                left_out += ['-map', f'-0:{i}']
        before = _timecode_last(before)
    # Not a video extension, so a library scan never picks up a half-written copy.
    tmp_path = path.with_name(f'{path.name}.faststart.tmp')
    cmd = ['ffmpeg', '-nostdin', '-v', 'error', '-y',
           *(['-format_whitelist', formats] if formats else []), '-i', str(path),
           '-map', '0', *left_out, '-c', 'copy', '-map_metadata', '0',
           '-movflags', '+faststart', '-f', fmt, str(tmp_path)]
    logger.debug(f"$ {' '.join(cmd)}")
    try:
        result = sp.run(background_priority(cmd), stdout=sp.DEVNULL, stderr=sp.PIPE,
                        timeout=FASTSTART_TIMEOUT)
        if result.returncode != 0:
            err = result.stderr.decode('utf-8', 'replace').strip()[-500:]
            logger.warning(f'Faststart failed for {path} (exit code {result.returncode}): {err}')
            return False
        after = _stream_signature(tmp_path, formats)
        if (after is None or after[0] != before[0] or moov_before_mdat(tmp_path) is not True
                or (before[1] is not None and (after[1] is None or abs(after[1] - before[1]) > 1))):
            logger.warning(f'Faststart discarded for {path}: the remuxed copy does not match it '
                           f'({before} became {after})')
            return False
        shutil.copymode(path, tmp_path)
        os.utime(tmp_path, ns=(st.st_atime_ns, st.st_mtime_ns))
        os.replace(tmp_path, path)
    except (OSError, sp.SubprocessError) as e:
        logger.warning(f'Faststart failed for {path}: {e}')
        return False
    finally:
        try:
            tmp_path.unlink()
        except FileNotFoundError:
            pass
        except OSError as e:
            logger.warning(f'Could not remove {tmp_path}: {e}')
    logger.info(f'Moved the index of {path} to the front of the file')
    return True


def _unique_tmp_path(out_path):
    """A path beside out_path for ffmpeg to write to before it is renamed into place.

    Unique per call, so two runs for the same file (two tags added at once, two
    first requests for an audio extract) can't write into each other's output.
    Named <stem>.<random>.tmp<suffix> like the other temp files under derived/, so
    ffmpeg still picks the format from the extension.
    """
    return out_path.parent / f'{out_path.stem}.{os.urandom(4).hex()}.tmp{out_path.suffix}'


def _move_into_place(tmp_path, out_path, ok):
    """Rename a finished temp file over out_path, or drop it when the run failed.

    Returns whether out_path now holds the new file.
    """
    try:
        if ok:
            os.replace(tmp_path, out_path)
            return True
    except OSError as ex:
        # The transcoder's sweep of leftover *.tmp.mp4 files can remove one that
        # isn't written under the video lock; the old file stays in place.
        logger.warning(f'Could not move {tmp_path} to {out_path}: {ex}')
    finally:
        tmp_path.unlink(missing_ok=True)
    return False


def create_audio_extract(source_path, out_path, track=None):
    """
    Extract a tiny mono audio-only MP3 from source_path for waveform display.
    Low bitrate + mono keeps the file small so WaveSurfer loads/decodes quickly.
    Returns True on success, False on failure.

    A video with no audio track (a screen capture, an AI render) gets silence of the
    same length instead. ffmpeg has nothing to extract from it, and without an extract
    the editor had no timeline to set a crop on.
    """
    out_path = Path(out_path)
    # Written beside the final path and renamed in on success. The audio route serves
    # whatever file is at out_path, so a partial extract from a failed run, or one still
    # being written for another request, would otherwise be served from then on.
    tmp_path = _unique_tmp_path(out_path)
    encode = [
        '-ac', '1',      # mono
        '-ar', '22050',  # 22 kHz sample rate (plenty for a waveform visual)
        '-b:a', '32k',   # 32 kbps — keeps file tiny
        str(tmp_path),
    ]
    if has_audio_stream(source_path) is False:
        duration = get_video_duration(source_path)
        if not duration:
            logger.error(f'Failed to create audio extract {str(out_path)}: {source_path} has no audio '
                         f'and its duration is unknown')
            return False
        cmd = ['ffmpeg', '-v', 'quiet', '-y', '-f', 'lavfi', '-i', 'anullsrc',
               '-t', f'{duration:.3f}', *encode]
    else:
        # One audio track by its number among them (the editor's audio lanes), else the
        # one ffmpeg picks, as the video plays it.
        pick = ['-map', f'0:a:{int(track)}'] if track is not None else []
        cmd = ['ffmpeg', '-v', 'quiet', '-y', '-i', str(source_path), *pick, '-vn', *encode]
    logger.debug(f"$ {' '.join(cmd)}")
    result = sp.call(cmd)
    created = _move_into_place(tmp_path, out_path, result == 0)
    if created:
        logger.info(f'Created audio extract {str(out_path)}')
    else:
        logger.error(f'Failed to create audio extract {str(out_path)} (exit code {result})')
    return created


def thumbnail_skip_fraction(setting):
    """THUMBNAIL_VIDEO_LOCATION as a fraction of the duration: a percentage from 1 to 100, else 0."""
    skip = setting or 0
    return skip / 100 if 0 < skip <= 100 else 0


def playback_source(video_info, processed_root):
    """The file a video plays from, and its length in seconds.

    The SDR copy where one exists, else the crop, else the original. Posters and hover
    previews are taken from this, so a tone-mapped or cropped video's thumbnail shows
    what plays rather than the washed-out HDR source or the uncut file.
    """
    processed_root = Path(processed_root)
    video_id = video_info.video_id
    derived = processed_root / "derived" / video_id
    path = processed_root / "video_links" / f"{video_id}{video_info.video.extension}"
    duration = video_info.duration or 0
    cropped = derived / f"{video_id}-cropped.mp4"
    if video_info.has_crop and cropped.exists():
        path = cropped
        duration = max(video_info._cropped_duration() or 0, 0)  # the crop's, or the edit's
    sdr = derived / f"{video_id}-sdr.mp4"
    if video_info.has_sdr and sdr.exists():
        path = sdr  # cut from the crop when there is one, so the length stands
    if not path.exists():
        # Moved to the S3 bucket: ffmpeg reads the same file from there.
        from . import remote_storage
        remote = remote_storage.remote_playback_source(video_info)
        if remote:
            if video_info.has_crop and not cropped.exists():
                duration = max(video_info._cropped_duration() or 0, 0)
            path = remote
    return path, duration


def create_poster(video_path, out_path, second=0, formats=None):
    """A frame of the video as a JPEG. `formats` limits what the file may be opened as, for
    one that is as it was uploaded (see get_media_info)."""
    s = time.time()
    out_path = Path(out_path)
    # Rendered beside the final path and renamed in, so a request for the poster never
    # reads one ffmpeg is still writing, and a failed attempt leaves the old one in place.
    tmp_path = out_path.parent / (out_path.stem + '.tmp' + out_path.suffix)
    # -ss before -i uses fast keyframe seek, reliable even for large high-bitrate files
    # -threads 1 for the same reason as render_tonemap_preview: FFmpeg 6.1.0 can abort
    # when a one-frame limit stops a threaded decode of a stream-copied file.
    def poster_command(at):
        return ['ffmpeg', '-v', 'quiet', '-y', '-threads', '1',
                *(['-format_whitelist', formats] if formats else []), '-ss', str(at), '-i', str(video_path), '-vframes', '1',
                '-vf', 'scale=iw:ih:force_original_aspect_ratio=decrease', str(tmp_path)]
    cmd = poster_command(second)
    logger.debug(f"$ {' '.join(cmd)}")
    ret = sp.call(background_priority(cmd))
    e = time.time()
    success = ret == 0 and tmp_path.exists() and tmp_path.stat().st_size > 0
    if not success and second != 0:
        # Fall back to first frame if the seek position failed
        logger.warning(f"Poster generation failed at {second}s (exit {ret}), retrying with first frame")
        ret = sp.call(background_priority(poster_command(0)))
        success = ret == 0 and tmp_path.exists() and tmp_path.stat().st_size > 0
    if success:
        os.replace(tmp_path, out_path)
    else:
        tmp_path.unlink(missing_ok=True)
    logger.debug(f'Generated poster {str(out_path)} in {e-s}s (success={success})')
    return success


# ---------------------------------------------------------------------------
# Image utilities
# ---------------------------------------------------------------------------

def _supported_image_extensions():
    """The image types the scan indexes and the upload routes accept. AVIF only when
    Pillow can decode it: its wheels bundle libavif, but a Pillow built without it
    would save the upload and then fail to make the thumbnail and full-size WebP."""
    extensions = {'.jpg', '.jpeg', '.png', '.webp', '.gif'}
    try:
        from PIL import features
        if features.check('avif'):
            extensions.add('.avif')
    except Exception:  # a Pillow too old to know the feature
        pass
    return frozenset(extensions)


SUPPORTED_IMAGE_EXTENSIONS = _supported_image_extensions()


def is_image_file(path: Path) -> bool:
    return path.suffix.lower() in SUPPORTED_IMAGE_EXTENSIONS


def image_id(path: Path, mb: int = 16) -> str:
    """Calculate a unique ID for an image using xxhash on the first 16 MB."""
    with path.open('rb', 0) as f:
        file_header = f.read(int(1024 * 1024 * mb))
    return xxhash.xxh3_128_hexdigest(file_header)


# libwebp refuses to encode an image wider or taller than this.
WEBP_MAX_DIMENSION = 16383


def _webp_ready(img):
    """img in a mode WebP can store. convert() copies even when the mode already
    matches, which for a very large image is hundreds of MB spent on nothing."""
    mode = 'RGBA' if img.mode in ('RGBA', 'LA', 'P') else 'RGB'
    return img if img.mode == mode else img.convert(mode)


def _too_large(img, src_path):
    """Whether img, as it would be decoded, is larger than is opened (MAX_IMAGE_PIXELS).
    Its card and page then show the image itself."""
    from . import upload_limits
    if not upload_limits.image_too_large(*img.size):
        return False
    logger.warning(f'Not opening {Path(src_path).name}, {img.width}x{img.height}: '
                   f'the largest image this server opens is {upload_limits.image_limit_label()}')
    return True


def create_image_webp(src_path: Path, out_path: Path, quality: int = 90) -> bool:
    """Convert an image to full-quality WebP for the detail/viewer page. One wider or
    taller than WebP allows is scaled down to fit, keeping its aspect ratio."""
    try:
        from PIL import Image as PILImage
        s = time.time()
        # One at a time, in every process: each upload is scanned in one of its own, and an
        # open image takes a few hundred MB.
        with data_file_lock('library-image'), PILImage.open(str(src_path)) as img:
            if _too_large(img, src_path):
                return False
            # Handle animated GIFs — use first frame only
            if hasattr(img, 'n_frames') and img.n_frames > 1:
                img.seek(0)
            img = _webp_ready(img)
            if max(img.size) > WEBP_MAX_DIMENSION:
                original_size = img.size
                img.thumbnail((WEBP_MAX_DIMENSION, WEBP_MAX_DIMENSION), PILImage.LANCZOS)
                logger.info(f'Scaled {src_path.name} from {original_size[0]}x{original_size[1]} to '
                            f'{img.width}x{img.height} to fit the WebP size limit')
            img.save(str(out_path), 'WEBP', quality=quality, method=4)
        e = time.time()
        logger.debug(f'Created full-quality WebP {str(out_path)} in {e - s:.2f}s')
        return True
    except Exception as ex:
        logger.error(f'Failed to create WebP {str(out_path)}: {ex}')
        return False


def create_image_thumbnail(src_path: Path, out_path: Path, max_width: int = 400, quality: int = 75) -> bool:
    """Create a low-resolution WebP thumbnail for card display."""
    try:
        from PIL import Image as PILImage
        s = time.time()
        with data_file_lock('library-image'), PILImage.open(str(src_path)) as img:
            if hasattr(img, 'n_frames') and img.n_frames > 1:
                img.seek(0)
            size = None
            if img.width > max_width:
                size = (max_width, max(1, int(img.height * max_width / img.width)))
                # A JPEG can decode straight to 1/2, 1/4 or 1/8 of its size, so a very
                # large photo never has to be held in memory at full resolution just to
                # make a 400px card. Other formats ignore this.
                img.draft(None, size)
            if _too_large(img, src_path):
                return False
            img = _webp_ready(img)
            if size and img.size != size:
                img = img.resize(size)
            img.save(str(out_path), 'WEBP', quality=quality, method=4)
        e = time.time()
        logger.debug(f'Created thumbnail {str(out_path)} in {e - s:.2f}s')
        return True
    except Exception as ex:
        logger.error(f'Failed to create thumbnail {str(out_path)}: {ex}')
        return False


def get_image_dimensions(path: Path):
    """Return (width, height) of an image, or (None, None) on failure."""
    try:
        from PIL import Image as PILImage
        with PILImage.open(str(path)) as img:
            return img.width, img.height
    except Exception as ex:
        logger.warning(f'Could not get image dimensions for {path}: {ex}')
        return None, None


# Cache for NVENC availability check to avoid repeated subprocess calls
_nvenc_availability_cache = {}

# Cache for dav1d decoder availability (None = unchecked, True/False = result)
_dav1d_available_cache = None

def check_dav1d_available():
    """Check if the libdav1d AV1 decoder is available in ffmpeg. Result is cached."""
    global _dav1d_available_cache
    if _dav1d_available_cache is not None:
        return _dav1d_available_cache
    try:
        result = sp.run(
            ['ffmpeg', '-hide_banner', '-decoders'],
            capture_output=True, text=True, timeout=10
        )
        _dav1d_available_cache = 'libdav1d' in result.stdout
    except Exception:
        _dav1d_available_cache = False
    return _dav1d_available_cache

# Cache for the working encoder to avoid trying failed encoders repeatedly
# Format: {'gpu': encoder_dict, 'cpu': encoder_dict}
# where encoder_dict contains 'name', 'video_codec', 'audio_codec', 'extra_args'
_working_encoder_cache = {'gpu': None, 'cpu': None}

def clear_nvenc_cache():
    """Clear the NVENC availability cache to force a re-check."""
    global _nvenc_availability_cache
    _nvenc_availability_cache = {}

def clear_encoder_cache():
    """Clear the working encoder cache to force encoder re-detection."""
    global _working_encoder_cache
    _working_encoder_cache = {'gpu': None, 'cpu': None}
    logger.info("Encoder cache cleared - will re-detect working encoders on next transcode")

def diagnose_nvenc_setup():
    """
    Diagnose NVENC setup issues and log helpful information.
    Returns diagnostic information about the NVENC setup.
    """
    diagnostics = {
        'nvidia_smi_available': False,
        'libnvidia_encode_found': False,
        'library_paths': [],
        'ffmpeg_has_nvenc': False,
        'driver_capabilities': os.environ.get('NVIDIA_DRIVER_CAPABILITIES', ''),
        'driver_capabilities_has_video': False,
    }
    
    # The NVIDIA Container Toolkit only mounts libnvidia-encode.so.1 (NVENC) when the
    # 'video' driver capability is requested, or when the value is 'all'. An unset
    # variable falls back to the toolkit default of 'utility,compute', which has no video.
    caps = {c.strip() for c in diagnostics['driver_capabilities'].split(',') if c.strip()}
    diagnostics['driver_capabilities_has_video'] = bool(caps & {'all', 'video'})
    logger.debug(f"NVIDIA_DRIVER_CAPABILITIES: {diagnostics['driver_capabilities'] or '(unset)'}")
    
    # Check if nvidia-smi is available
    try:
        result = sp.run(['nvidia-smi'], capture_output=True, timeout=5)
        diagnostics['nvidia_smi_available'] = result.returncode == 0
        if result.returncode == 0:
            logger.debug("nvidia-smi is available - GPU is accessible")
    except Exception:
        logger.debug("nvidia-smi not available")
    
    # Check for libnvidia-encode.so.1
    search_paths = [
        '/usr/lib/x86_64-linux-gnu',
        '/usr/lib64',
        '/usr/local/nvidia/lib',
        '/usr/local/nvidia/lib64',
        '/usr/lib',
    ]
    
    for path in search_paths:
        matches = glob.glob(f"{path}/*nvidia-encode*.so*")
        if matches:
            diagnostics['libnvidia_encode_found'] = True
            diagnostics['library_paths'].extend(matches)
    
    # Check current LD_LIBRARY_PATH
    ld_path = os.environ.get('LD_LIBRARY_PATH', '')
    logger.debug(f"LD_LIBRARY_PATH: {ld_path}")
    
    # Check if ffmpeg has nvenc
    try:
        result = sp.run(
            ['ffmpeg', '-hide_banner', '-encoders'],
            capture_output=True,
            text=True,
            timeout=5
        )
        if result.returncode == 0:
            diagnostics['ffmpeg_has_nvenc'] = 'h264_nvenc' in result.stdout
    except Exception:
        pass
    
    return diagnostics

def check_nvenc_available(encoder=None):
    """
    Check if NVENC (NVIDIA GPU encoding) is available.
    
    Args:
        encoder: Optional specific encoder to check ('h264_nvenc' or 'av1_nvenc').
                 If None, checks if any NVENC encoder is available.
    
    Returns:
        bool: True if the specified NVENC encoder (or any NVENC encoder) is available, False otherwise
    """
    cache_key = encoder or 'any_nvenc'
    
    # Return cached result if available
    if cache_key in _nvenc_availability_cache:
        return _nvenc_availability_cache[cache_key]
    
    try:
        # Try to get the list of encoders from ffmpeg
        result = sp.run(
            ['ffmpeg', '-hide_banner', '-encoders'],
            capture_output=True,
            text=True,
            timeout=5
        )
        
        if result.returncode == 0:
            if encoder:
                # Check for specific encoder
                available = encoder in result.stdout
            else:
                # Check if any NVENC encoder is available (h264_nvenc is the baseline)
                available = 'h264_nvenc' in result.stdout
            
            _nvenc_availability_cache[cache_key] = available
            return available
        
        _nvenc_availability_cache[cache_key] = False
        return False
    except Exception as ex:
        logger.debug(f"Could not check for NVENC availability: {ex}")
        _nvenc_availability_cache[cache_key] = False
        return False



# ---------------------------------------------------------------------------
# HDR detection and HDR -> SDR tone mapping
# ---------------------------------------------------------------------------

# ffprobe's names for the HDR transfer functions: PQ (HDR10) and HLG.
HDR_TRANSFERS = ('smpte2084', 'arib-std-b67')

# Vulkan devices that are really the CPU. libplacebo runs on them, but many times slower
# than the zscale chain, so they do not make bt2390 the automatic default.
_SOFTWARE_VULKAN_DEVICES = ('llvmpipe', 'lavapipe', 'swiftshader')


def _stream_bit_depth(stream):
    match = re.search(r'p(\d+)(le|be)?$', stream.get('pix_fmt') or '')
    return int(match.group(1)) if match else 8


def is_hdr_stream(stream):
    """Whether an ffprobe video stream is HDR, from its colour tags.

    PQ and HLG are HDR by definition. A 10-bit BT.2020 stream with no transfer tag at
    all is, in practice, an HDR capture that lost its metadata; it is flagged too, and
    the tone map then assumes PQ (see `stream_needs_pq_assumed`).
    """
    if not stream:
        return False
    transfer = (stream.get('color_transfer') or '').lower()
    if transfer in HDR_TRANSFERS:
        return True
    if transfer and transfer != 'unknown':
        return False
    primaries = (stream.get('color_primaries') or '').lower()
    return primaries == 'bt2020' and _stream_bit_depth(stream) >= 10


def stream_needs_pq_assumed(stream):
    """An HDR stream with no transfer tag, which the tone map has to treat as PQ."""
    transfer = (stream.get('color_transfer') or '').lower() if stream else ''
    return is_hdr_stream(stream) and transfer not in HDR_TRANSFERS


# libplacebo's names for the curves, where they differ from the ids.
_PLACEBO_CURVES = {'bt2390': 'bt.2390', 'bt2446a': 'bt.2446a'}


def tonemap_device(operator):
    """'gpu' or 'cpu': where `operator` would run here. The libplacebo-only curves run
    wherever libplacebo does; the other curves go through libplacebo as well when it
    has a real GPU, and through zscale + the built-in tonemap filter (CPU) otherwise."""
    if operator in TONEMAP_PLACEBO_ONLY:
        return 'gpu' if vulkan_device() == 'hardware' else 'cpu'
    return 'gpu' if 'libplacebo' in ffmpeg_filters() and vulkan_device() == 'hardware' else 'cpu'


def _uses_libplacebo(operator):
    return operator in TONEMAP_PLACEBO_ONLY or tonemap_device(operator) == 'gpu'


def tonemap_filter(operator, assume_pq=False):
    """The ffmpeg input arguments and video filter that turn HDR frames into BT.709 SDR.

    Both chains end in 8-bit 4:2:0 limited range tagged BT.709, which every encoder the
    transcodes use accepts. Returns (input_args, filter).
    """
    if operator not in TONEMAP_OPERATORS:
        raise ValueError(f"Unknown tone map operator: {operator}")
    # A stream with no transfer tag is treated as HDR10. The tags are set on the decoded
    # frames so the conversion reads them; the file is not touched.
    prefix = 'setparams=color_primaries=bt2020:color_trc=smpte2084:colorspace=bt2020nc,' if assume_pq else ''
    if _uses_libplacebo(operator):
        curve = _PLACEBO_CURVES.get(operator, operator)
        vf = (f"{prefix}format=yuv420p10le,hwupload,"
              f"libplacebo=tonemapping={curve}:colorspace=bt709:color_primaries=bt709:color_trc=bt709:range=tv:format=yuv420p,"
              "hwdownload,format=yuv420p")
        return vulkan_device_args(), vf
    # PQ/HLG to linear light with 100 nits at 1.0, float RGB in BT.709 primaries, the
    # curve, then back to BT.709 gamma. desat=0 keeps bright colours from greying out.
    vf = (f"{prefix}zscale=t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,"
          f"tonemap=tonemap={operator}:desat=0,"
          "zscale=t=bt709:m=bt709:r=tv,format=yuv420p")
    return [], vf


_ffmpeg_filters_cache = None
# ('checked', kind, name, index) once probed: kind is 'hardware', 'software' or None,
# index the loader-order device to pass to ffmpeg when the GPU is not the first one.
_vulkan_device_cache = ('unchecked', None, None, None)
_VULKAN_ICD_DIRS = ('/etc/vulkan/icd.d', '/usr/share/vulkan/icd.d')


def ffmpeg_filters():
    """The names of the filters this ffmpeg build has. Cached for the process."""
    global _ffmpeg_filters_cache
    if _ffmpeg_filters_cache is None:
        names = set()
        try:
            result = sp.run(['ffmpeg', '-hide_banner', '-filters'], capture_output=True, text=True, timeout=30)
            for line in result.stdout.splitlines():
                parts = line.split()
                # " .S. tonemap  V->V  Conversion to/from different dynamic ranges."
                if len(parts) >= 3 and '->' in parts[2]:
                    names.add(parts[1])
        except (OSError, sp.SubprocessError) as ex:
            logger.warning(f"Could not list ffmpeg filters: {ex}")
        _ffmpeg_filters_cache = names
    return _ffmpeg_filters_cache


def _is_software_vulkan(name):
    return any(m in name.lower() for m in _SOFTWARE_VULKAN_DEVICES)


def _probe_vulkan(index=None):
    """Bring up Vulkan device `index` (loader order; None for the loader's first) in
    ffmpeg. Returns (device name or None, loader error lines)."""
    device = f'vulkan=vk:{index}' if index is not None else 'vulkan=vk'
    cmd = ['ffmpeg', '-hide_banner', '-v', 'verbose', '-init_hw_device', device, '-filter_hw_device', 'vk',
           '-f', 'lavfi', '-i', 'color=black:s=64x64:d=1:r=1',
           '-vf', 'format=yuv420p,hwupload,hwdownload,format=yuv420p', '-frames:v', '1', '-f', 'null', '-']
    # The loader says why a driver it found could not be used (a missing library, most
    # often); that is the one line worth having when the GPU is not picked up.
    env = dict(os.environ, VK_LOADER_DEBUG='error')
    try:
        result = sp.run(cmd, capture_output=True, text=True, timeout=60, env=env)
    except (OSError, sp.SubprocessError) as ex:
        return None, [str(ex)]
    # e.g. "ERROR: libGLdispatch.so.0: cannot open shared object file", once per attempt.
    errors = list(dict.fromkeys(line.strip() for line in result.stderr.splitlines() if line.startswith('ERROR')))
    if result.returncode != 0:
        return None, errors or [result.stderr.strip()[-300:]]
    match = re.search(r'Using device:\s*(.+)', result.stderr)
    return (match.group(1).strip() if match else 'unnamed'), errors


def _vulkan_icd_manifests():
    """The driver manifests the Vulkan loader will find, as 'dir/name' strings."""
    found = []
    for d in _VULKAN_ICD_DIRS:
        try:
            found.extend(os.path.join(d, n) for n in sorted(os.listdir(d)) if n.endswith('.json'))
        except OSError:
            continue
    return found


_nvidia_driver_cache = None


def _nvidia_driver_present():
    """Whether the NVIDIA Vulkan driver library is in this container, i.e. the container
    toolkit mounted the driver for the graphics capability. The manifest that names it
    ships with the image, so it says nothing on its own."""
    global _nvidia_driver_cache
    if _nvidia_driver_cache is None:
        try:
            result = sp.run(['ldconfig', '-p'], capture_output=True, text=True, timeout=30)
            _nvidia_driver_cache = 'libGLX_nvidia.so.0' in result.stdout
        except (OSError, sp.SubprocessError):
            _nvidia_driver_cache = False
    return _nvidia_driver_cache


def vulkan_device():
    """'hardware', 'software' or None: what libplacebo would run on here. Cached.

    The loader lists devices in its own order, so when the first is a software one the
    next few are tried and a GPU among them is remembered by index for the filter.
    """
    global _vulkan_device_cache
    if _vulkan_device_cache[0] == 'unchecked':
        kind, index = None, None
        name, errors = _probe_vulkan()
        if name and _is_software_vulkan(name):
            for candidate in range(1, 4):
                other, _ = _probe_vulkan(candidate)
                if not other:
                    break
                if not _is_software_vulkan(other):
                    name, index = other, candidate
                    break
        manifests = _vulkan_icd_manifests()
        if name:
            # Unknown names are treated as software: the only cost is that bt2390
            # is not picked automatically.
            kind = 'software' if _is_software_vulkan(name) else 'hardware'
            logger.info(f"Vulkan device for tone mapping: {name} ({kind}{f', device {index}' if index else ''}); "
                        f"driver manifests: {', '.join(manifests) or 'none'}")
        else:
            logger.info(f"No usable Vulkan device for tone mapping: {' | '.join(errors)[-300:]}; "
                        f"driver manifests: {', '.join(manifests) or 'none'}")
        if kind != 'hardware':
            if _nvidia_driver_present():
                logger.warning("The NVIDIA Vulkan driver is in this container but the GPU was not picked up; "
                               "the loader said: " + (' | '.join(errors) or 'nothing'))
            elif any(c in os.environ.get('NVIDIA_DRIVER_CAPABILITIES', '') for c in ('graphics', 'all')):
                logger.warning("NVIDIA_DRIVER_CAPABILITIES asks for graphics, but no NVIDIA driver libraries were "
                               "mounted into this container (libGLX_nvidia.so.0 is missing); is the GPU exposed "
                               "with --gpus or the nvidia runtime?")
        _vulkan_device_cache = ('checked', kind, name, index)
    return _vulkan_device_cache[1]


def vulkan_device_args():
    """The ffmpeg input arguments that put libplacebo on the device vulkan_device() chose."""
    vulkan_device()
    index = _vulkan_device_cache[3]
    device = f'vulkan=vk:{index}' if index is not None else 'vulkan=vk'
    return ['-init_hw_device', device, '-filter_hw_device', 'vk']


def tonemap_capabilities():
    """Which operators this ffmpeg build can run, and what `auto` resolves to."""
    filters = ffmpeg_filters()
    cpu_ok = 'zscale' in filters and 'tonemap' in filters
    has_placebo = 'libplacebo' in filters
    vulkan = vulkan_device() if has_placebo else None
    operators = []
    for op in TONEMAP_OPERATORS:
        # device says where the work runs ('gpu' or 'cpu', None when the operator is
        # unavailable); note is the explanation the UI shows next to it, when any.
        if op in TONEMAP_PLACEBO_ONLY:
            if not has_placebo:
                available, device, note = False, None, 'ffmpeg was built without libplacebo'
            elif vulkan is None:
                available, device, note = False, None, 'no Vulkan device: install a Vulkan driver (mesa-vulkan-drivers) or expose the GPU'
            elif vulkan == 'hardware':
                available, device, note = True, 'gpu', None
            elif _nvidia_driver_present():
                available, device, note = True, 'cpu', ('software Vulkan: the NVIDIA driver is in the container but the '
                                                        'GPU was not picked up, see the server log')
            else:
                caps_env = os.environ.get('NVIDIA_DRIVER_CAPABILITIES', '')
                hint = ('' if any(c in caps_env for c in ('graphics', 'all'))
                        else '; add graphics to NVIDIA_DRIVER_CAPABILITIES for the GPU')
                available, device, note = True, 'cpu', f'software Vulkan, several times slower than hable{hint}'
        elif has_placebo and vulkan == 'hardware':
            # libplacebo has these curves too, and runs them on the GPU.
            available, device, note = True, 'gpu', None
        elif cpu_ok:
            # zscale and the built-in tonemap filter are CPU filters whatever the host has.
            available, device, note = True, 'cpu', None
        else:
            available, device, note = False, None, 'ffmpeg was built without libzimg (zscale)'
        operators.append({'id': op, 'available': available, 'device': device, 'note': note})
    caps = {'operators': operators, 'vulkan': vulkan}
    caps['auto_default'] = resolve_tonemap_default('auto', caps)
    return caps


def resolve_tonemap_default(configured, caps=None):
    """The operator `auto` (or an unavailable explicit choice) falls back to.

    bt2390 when it runs on a real GPU, otherwise hable, which is the best of the CPU
    curves and runs everywhere libzimg does. None when the build cannot tone map.
    """
    caps = caps or tonemap_capabilities()
    available = [o['id'] for o in caps['operators'] if o['available']]
    if configured and configured != 'auto' and configured in available:
        return configured
    if 'bt2390' in available and caps.get('vulkan') == 'hardware':
        return 'bt2390'
    for op in ('hable', 'bt2390', 'spline', 'bt2446a', 'mobius', 'reinhard'):
        if op in available:
            return op
    return None


def sdr_failure_message(failure_reason):
    """What the editor is shown when an SDR copy could not be made."""
    if failure_reason == 'corruption':
        return 'The video could not be read'
    if failure_reason == 'cancelled':
        return 'Cancelled before it finished. Apply to make it again'
    return 'No encoder could make the SDR copy; see the server log'


# What the SDR copy is tagged as, so players read it as ordinary BT.709 video.
_SDR_OUTPUT_ARGS = ['-color_primaries', 'bt709', '-color_trc', 'bt709', '-colorspace', 'bt709']


def create_sdr_video(video_path, out_path, operator, use_gpu=False, encoder_preference='auto', data_path=None, assume_pq=False,
                     should_stop=None):
    """Tone map an HDR video into an SDR copy at its own resolution.

    Encodes with the same encoder chain as the transcodes, so the result plays wherever
    they do. Returns (success, failure_reason) exactly like transcode_video_quality,
    should_stop included.
    """
    input_args, vf = tonemap_filter(operator, assume_pq)
    # The encoders want even dimensions; a source with an odd edge loses one line.
    vf += ',scale=trunc(iw/2)*2:trunc(ih/2)*2'
    return transcode_video_quality(
        video_path, out_path, None, use_gpu, None, encoder_preference, data_path=data_path,
        video_filter=vf, input_args=input_args, output_args=_SDR_OUTPUT_ARGS, label=f'SDR ({operator})',
        should_stop=should_stop,
    )


def render_tonemap_preview(video_path, seconds, operator, out_dir, width=1280, zoom=(900, 540), assume_pq=False):
    """One frame of video_path at `seconds`, tone mapped with `operator` (or left as
    stored when operator is None), as two WebP files in out_dir: the frame scaled to
    `width`, and a centre crop of `zoom` size at native pixels. Returns their paths, or
    None when ffmpeg failed.
    """
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    name = f"{seconds:.1f}-{operator or 'as_stored'}" + (f"-{tonemap_device(operator)}" if operator else '')
    tile, crop = out_dir / f"{name}.webp", out_dir / f"{name}-zoom.webp"
    if tile.exists() and crop.exists():
        return tile, crop
    if operator:
        input_args, vf = tonemap_filter(operator, assume_pq)
    else:
        input_args, vf = [], 'format=yuv420p'
    zw, zh = zoom
    graph = (f"[0:v]{vf},split[a][b];[a]scale={width}:-2[tile];"
             f"[b]crop=min(iw\\,{zw}):min(ih\\,{zh}):(iw-ow)/2:(ih-oh)/2[zoom]")
    tile_tmp, crop_tmp = out_dir / f"{name}.tmp.webp", out_dir / f"{name}-zoom.tmp.webp"
    # -threads 1: FFmpeg 6.1.0 aborts on an assertion when a frame limit stops a
    # frame-threaded decode of a stream-copied file (which is what a crop is); a
    # single frame does not need the threads anyway.
    cmd = ['ffmpeg', '-v', 'error', '-y', '-threads', '1', *input_args, '-ss', f'{seconds:.3f}', '-i', str(video_path),
           '-filter_complex', graph,
           '-map', '[tile]', '-frames:v', '1', '-c:v', 'libwebp', '-quality', '85', str(tile_tmp),
           '-map', '[zoom]', '-frames:v', '1', '-c:v', 'libwebp', '-quality', '85', str(crop_tmp)]
    # One short line per tile; the full command only matters when it fails.
    logger.debug(f"Rendering tone map preview {name} for {Path(video_path).name}")
    try:
        result = sp.run(cmd, capture_output=True, text=True, timeout=180)
    except (OSError, sp.SubprocessError) as ex:
        logger.warning(f"Tone map preview failed for {video_path} at {seconds}s ({operator}): {ex}\n$ {' '.join(cmd)}")
        result = None
    if result is None or result.returncode != 0 or not tile_tmp.exists() or not crop_tmp.exists():
        if result is not None:
            logger.warning(f"Tone map preview failed for {video_path} at {seconds}s ({operator}): "
                           f"{result.stderr.strip()[-400:]}\n$ {' '.join(cmd)}")
        tile_tmp.unlink(missing_ok=True)
        crop_tmp.unlink(missing_ok=True)
        return None
    try:
        os.replace(tile_tmp, tile)
        os.replace(crop_tmp, crop)
    except OSError as ex:
        # A save that resets the derived files removes the preview directory; the
        # request that lost the race simply fails and the modal retries.
        logger.warning(f"Tone map preview for {video_path} at {seconds}s ({operator}) could not be kept: {ex}")
        tile_tmp.unlink(missing_ok=True)
        crop_tmp.unlink(missing_ok=True)
        return None
    return tile, crop


def transcode_video(video_path, out_path):
    s = time.time()
    logger.debug(f"Transcoding video")
    cmd = ['ffmpeg', '-v', 'quiet', '-y', '-i', str(video_path), '-c:v', 'libx264', '-c:a', 'aac', str(out_path)]
    logger.debug(f"$: {' '.join(cmd)}")
    sp.call(cmd)
    e = time.time()
    logger.debug(f'Transcoded {str(out_path)} in {e-s}s')

def _get_encoder_candidates(use_gpu=False, encoder_preference='auto'):
    """
    Get the list of encoder configurations to try in priority order.

    Args:
        use_gpu: Whether to include GPU encoders in the list
        encoder_preference: 'auto', 'h264', or 'av1'

    Returns:
        list: List of encoder configurations to try in order

    The H.264 encoders are held to 8-bit 4:2:0 (pix_fmt), the High profile the player
    describes every transcode as (avc1.640033). Left to follow the source, a 10-bit
    one (an HDR video with no SDR copy) came out as High 10, which not every H.264
    decoder plays: Firefox on Windows failed on it with a WMF decode error. AV1 keeps
    10-bit, which browsers decode.
    """
    # veryfast at CRF 21 rather than fast at 23: on a 1440p60 game clip to 1080p it took
    # about half the CPU time (147 against 276 CPU-seconds) for files 4% larger and the
    # same picture quality by SSIM. The quality target is held a little higher to make
    # up for the quicker preset's coarser choices, and the bitrate ceilings still apply.
    h264_cpu = {
        'name': 'H.264 CPU',
        'video_codec': 'libx264',
        'audio_codec': 'aac',
        'audio_bitrate': '128k',
        'extra_args': ['-preset', 'veryfast', '-crf', '21'],
        'cap_bitrate': True,
        'pix_fmt': 'yuv420p',
    }
    av1_cpu = {
        'name': 'AV1 CPU',
        'video_codec': 'libsvtav1',
        'audio_codec': 'libopus',
        'audio_bitrate': '96k',
        'extra_args': ['-preset', '6', '-crf', '30', '-b:v', '0']
    }
    h264_nvenc = {
        'name': 'H.264 NVENC',
        'video_codec': 'h264_nvenc',
        'audio_codec': 'aac',
        'audio_bitrate': '128k',
        'extra_args': ['-preset', 'p4', '-cq:v', '23'],
        'cap_bitrate': True,
        'pix_fmt': 'yuv420p',
    }
    av1_nvenc = {
        'name': 'AV1 NVENC',
        'video_codec': 'av1_nvenc',
        'audio_codec': 'libopus',
        'audio_bitrate': '96k',
        'extra_args': ['-preset', 'p4', '-cq:v', '30']
    }

    if encoder_preference == 'h264':
        if use_gpu:
            return [h264_nvenc, h264_cpu]
        return [h264_cpu]
    elif encoder_preference == 'av1':
        if use_gpu:
            return [av1_nvenc, av1_cpu]
        return [av1_cpu]
    else:  # auto - H.264 first (faster), AV1 as fallback
        if use_gpu:
            return [h264_nvenc, av1_nvenc, h264_cpu, av1_cpu]
        return [h264_cpu, av1_cpu]

class TranscodeCancelled(Exception):
    """A transcode was stopped because its should_stop said to."""


# Who in this thread wants to hear how the ffmpeg runs of run_ffmpeg_with_progress go:
# the editor's render job follows its steps' progress, and keeps the end of a failed
# run's output for its log, through whichever helper started the run.
_ffmpeg_listener = threading.local()


@contextmanager
def ffmpeg_listener(on_progress=None, on_finish=None):
    """For the block, in this thread: on_progress({percent, seconds, speed, fps, frame,
    eta}) about twice a second while an ffmpeg run of run_ffmpeg_with_progress goes,
    and on_finish(returncode, stderr_lines) when each run ends."""
    previous = getattr(_ffmpeg_listener, 'value', None)
    _ffmpeg_listener.value = (on_progress, on_finish)
    try:
        yield
    finally:
        _ffmpeg_listener.value = previous


def run_ffmpeg_with_progress(cmd, total_duration, timeout_seconds=None, data_path=None, should_stop=None):
    """
    Run an FFmpeg command with real-time progress tracking via -progress flag.

    If data_path is provided, reads the existing status file and updates it with
    percent/speed. Progress is throttled to every 0.5 seconds to avoid I/O overhead.
    stderr is drained in a background thread to prevent pipe buffer deadlock and
    is logged at warning level if the process exits with a non-zero code.

    should_stop, when given, is asked every few seconds while ffmpeg runs; once it
    returns true ffmpeg is killed and TranscodeCancelled raised.

    ffmpeg is also stopped, and fails, when the container is about to run out of memory
    (render_limits.MemoryWatch): the last line of its output then says so.
    """
    # Insert -progress pipe:1 before output file (last arg)
    cmd_with_progress = cmd[:-1] + ['-progress', 'pipe:1'] + [cmd[-1]]

    # Snapshot the stable status fields (current, total, current_video, pid, resolution, editor)
    # once before ffmpeg starts. Using a snapshot prevents a concurrent write (e.g. from
    # an upload scan resetting total=0) from being silently preserved through the
    # read-modify-write that happens on every progress tick.
    status_snapshot = {}
    if data_path:
        existing = read_transcoding_status(data_path)
        status_snapshot = {
            'current': existing.get('current', 0),
            'total': existing.get('total', 0),
            'current_video': existing.get('current_video'),
            'pid': existing.get('pid'),
            'resolution': existing.get('resolution'),
            'editor': existing.get('editor', False),
        }

    on_progress, on_finish = getattr(_ffmpeg_listener, 'value', None) or (None, None)
    process = sp.Popen(background_priority(cmd_with_progress), stdout=sp.PIPE, stderr=sp.PIPE, text=True)
    last_update = 0
    last_listened = 0
    last_stop_check = time.time()
    speed = None
    percent = None
    current_seconds = 0
    fps = None
    frame = None
    size = None

    # Drain stderr in a background thread to prevent pipe buffer from filling
    # and blocking ffmpeg. Collected lines are logged on failure.
    stderr_lines = []
    def _drain_stderr():
        for line in process.stderr:
            stderr_lines.append(line.rstrip())
    stderr_thread = threading.Thread(target=_drain_stderr, daemon=True)
    stderr_thread.start()
    watch = MemoryWatch(process)
    watch.start()

    # -progress outputs clean key=value lines:
    # out_time_us=83450000
    # speed=1.5x
    # progress=continue
    try:
        for line in process.stdout:
            line = line.strip()
            if '=' not in line:
                continue

            key, value = line.split('=', 1)

            if key == 'out_time_us' and total_duration:
                try:
                    current_us = int(value)
                    current_seconds = current_us / 1_000_000
                    percent = min(100, (current_seconds / total_duration) * 100)
                except ValueError:
                    pass

            elif key == 'speed' and value.endswith('x'):
                try:
                    speed = float(value.rstrip('x'))
                except ValueError:
                    pass

            elif key == 'fps':
                try:
                    fps = float(value)
                except ValueError:
                    pass

            elif key == 'frame':
                try:
                    frame = int(value)
                except ValueError:
                    pass

            elif key == 'total_size':
                try:
                    size = int(value)
                except ValueError:
                    pass

            elif key == 'progress':
                # 'continue' or 'end' - good time to update status
                now = time.time()
                if should_stop and value == 'continue' and now - last_stop_check >= 3:
                    last_stop_check = now
                    if should_stop():
                        process.kill()
                        process.wait()
                        raise TranscodeCancelled()
                if on_progress and percent is not None and (now - last_listened >= 0.5 or value == 'end'):
                    last_listened = now
                    remaining = (total_duration - current_seconds) / speed if speed and total_duration else None
                    try:
                        on_progress({'percent': percent, 'seconds': current_seconds, 'speed': speed,
                                     'fps': fps, 'frame': frame, 'size': size, 'eta': remaining})
                    except Exception as ex:
                        logger.debug(f'ffmpeg progress listener failed: {ex}')
                if now - last_update >= 0.5 and data_path and percent is not None:
                    # Calculate ETA: remaining time / encoding speed
                    eta_seconds = None
                    if speed and speed > 0 and total_duration:
                        remaining_seconds = total_duration - current_seconds
                        eta_seconds = remaining_seconds / speed

                    # Update status using the snapshot captured before ffmpeg started.
                    # This prevents a concurrent write (e.g. an upload scan resetting
                    # total=0 mid-transcode) from corrupting task count or PID.
                    write_transcoding_status(
                        data_path,
                        status_snapshot.get('current', 0),
                        status_snapshot.get('total', 0),
                        status_snapshot.get('current_video'),
                        status_snapshot.get('pid'),
                        percent,
                        eta_seconds,
                        status_snapshot.get('resolution'),
                        editor=status_snapshot.get('editor', False),
                    )
                    last_update = now

        process.wait(timeout=timeout_seconds)
    except sp.TimeoutExpired:
        process.kill()
        process.wait()
        raise
    finally:
        watch.stop()
        stderr_thread.join(timeout=5)
    if watch.tripped:
        stderr_lines.append(watch.message)

    if process.returncode != 0 and stderr_lines:
        logger.warning(f"FFmpeg exited with code {process.returncode}. stderr output:")
        for line in stderr_lines[-100:]:
            logger.warning(f"  ffmpeg: {line}")
    if on_finish:
        try:
            on_finish(process.returncode, stderr_lines[-80:])
        except Exception as ex:
            logger.debug(f'ffmpeg finish listener failed: {ex}')

    return process


# Ceilings (maxrate, bufsize) for the H.264 transcodes, on top of their quality target.
# Quality alone let a busy 1080p60 clip come out as heavy as its 1440p source, so moving
# a viewer down to it did nothing for a slow connection. These are YouTube's recommended
# upload bitrates, which it treats as good enough to re-encode from, so ordinary footage
# stays under them and only the busiest is held back. Past 30 fps the same bitrate is
# spread over up to twice the frames, so those get the higher set, as does an unknown
# frame rate.
TRANSCODE_BITRATE_CAPS = {
    #      up to 30 fps       above 30 fps
    1080: (('8M', '16M'),    ('12M', '24M')),
    720:  (('5M', '10M'),    ('7500k', '15M')),
    480:  (('2500k', '5M'),  ('4M', '8M')),
}

def _build_transcode_command(video_path, out_path, height, encoder, input_decoder=None, framerate=None,
                             video_filter=None, input_args=None, output_args=None):
    """Build an ffmpeg command for transcoding with the given encoder.

    height is the target height to scale to, or None to keep the source size, in
    which case video_filter (e.g. a tone map chain) does any conversion. input_args
    go before -i (hardware device setup); output_args before the output path.
    """
    cmd = ['ffmpeg', '-v', 'warning', '-stats', '-y']
    if input_args:
        cmd.extend(input_args)
    if input_decoder:
        cmd.extend(['-c:v', input_decoder])
    cmd.append('-i')
    cmd.append(str(video_path))
    cmd.extend(_transcode_output_args(height, encoder, framerate, video_filter, output_args))
    cmd.append(str(out_path))
    return cmd


def _transcode_output_args(height, encoder, framerate=None, video_filter=None, output_args=None):
    """The options for one transcode output, from its encoder up to its file name."""
    cmd = ['-c:v', encoder['video_codec']]

    if 'extra_args' in encoder:
        cmd.extend(encoder['extra_args'])

    if encoder.get('cap_bitrate') and height in TRANSCODE_BITRATE_CAPS:
        # 31 so that 29.97 fps, and 30 fps recordings a little variable, count as 30
        high_fps = framerate is None or framerate > 31
        maxrate, bufsize = TRANSCODE_BITRATE_CAPS[height][1 if high_fps else 0]
        cmd.extend(['-maxrate', maxrate, '-bufsize', bufsize])
    
    cmd.extend(['-vf', video_filter or f'scale=-2:{height}'])
    if output_args:
        cmd.extend(output_args)
    if encoder.get('pix_fmt'):
        cmd.extend(['-pix_fmt', encoder['pix_fmt']])
    cmd.extend(['-c:a', encoder['audio_codec'], '-b:a', encoder.get('audio_bitrate', '128k')])
    # The index goes at the front, so the player can start without first fetching the
    # end of the file, and again every time it switches quality.
    cmd.extend(['-movflags', '+faststart'])
    return cmd

def transcode_video_quality(video_path, out_path, height, use_gpu=False, timeout_seconds=None, encoder_preference='auto', data_path=None,
                            video_filter=None, input_args=None, output_args=None, label=None, should_stop=None):
    """
    Transcode a video to a specific height (e.g., 720, 1080) while maintaining aspect ratio.
    
    Tries encoders in priority order during actual transcoding, then caches the first
    successful encoder for all subsequent transcodes until the application is restarted.
    
    Fallback chain when GPU is enabled:
    1. AV1 with GPU (av1_nvenc) - RTX 40 series or newer
    2. H.264 with GPU (h264_nvenc) - GTX 1050+ / Pascal or newer
    3. AV1 with CPU (libaom-av1) - Excellent compression
    4. H.264 with CPU (libx264) - Universal fallback
    
    Args:
        video_path: Path to the source video
        out_path: Path for the transcoded output
        height: Target height in pixels (e.g., 720, 1080), or None to keep the source size
        video_filter, input_args, output_args: see _build_transcode_command
        label: what to call the output in logs when height is None
        use_gpu: Whether to use GPU acceleration (NVENC if available)
        timeout_seconds: Maximum time allowed for encoding (default: calculated based on video duration)
        should_stop: asked every few seconds while ffmpeg runs (see run_ffmpeg_with_progress);
            once it returns true the transcode stops, and no other encoder is tried
    
    Returns:
        tuple: (success: bool, failure_reason: str or None)
            - (True, None) if transcoding succeeded
            - (False, 'corruption') if source file appears corrupt
            - (False, 'encoders') if all encoders failed
            - (False, 'cancelled') if should_stop stopped it
    """
    global _working_encoder_cache
    s = time.time()
    target = f'{height}p' if height else (label or 'source resolution')
    
    # Validate the source video file before attempting transcoding
    # This catches corrupt files early instead of trying all encoders
    is_valid, error_msg, preferred_decoder = validate_video_file(video_path)
    if not is_valid:
        logger.error(f"Source video validation failed: {error_msg}")
        logger.warning("Skipping transcoding for this video due to file corruption or read errors")
        return (False, 'corruption')
    if preferred_decoder:
        logger.debug(f"Using {preferred_decoder} as input decoder for this source file")

    # Get video duration for progress logging
    total_duration = get_video_duration(video_path) or 0
    # Picks which set of bitrate ceilings applies
    framerate = get_video_framerate(video_path)

    # Calculate smart timeout based on video duration if not provided
    if timeout_seconds is None:
        timeout_seconds = calculate_transcode_timeout(video_path)

    logger.debug(f"Using transcode timeout of {timeout_seconds}s ({timeout_seconds/60:.1f} minutes)")
    
    # Determine output container based on codec
    out_path_str = str(out_path)

    # Write to a temp path during transcoding; only rename to the final path on
    # success. This ensures a partially-written file from a crashed ffmpeg process
    # is never picked up and served as a valid transcode output.
    tmp_path = out_path.parent / (out_path.stem + '.tmp.mp4')
    tmp_path_str = str(tmp_path)
    if tmp_path.exists():
        try:
            tmp_path.unlink()
            logger.debug(f"Cleaned up leftover temp file: {tmp_path_str}")
        except OSError as ex:
            logger.debug(f"Could not remove leftover temp file: {ex}")

    mode = 'gpu' if use_gpu else 'cpu'

    # Use cached encoder if available to avoid redundant encoder detection during bulk transcoding.
    if _working_encoder_cache[mode] is not None:
        encoder = _working_encoder_cache[mode]
        logger.debug(f"Using cached {mode.upper()} encoder: {encoder['name']}")

        # Build ffmpeg command using the cached encoder
        logger.info(f"Transcoding video to {target} using {encoder['name']}")
        cmd = _build_transcode_command(video_path, tmp_path, height, encoder, input_decoder=preferred_decoder, framerate=framerate,
                                       video_filter=video_filter, input_args=input_args, output_args=output_args)

        logger.debug(f"$: {' '.join(cmd)}")

        try:
            result = run_ffmpeg_with_progress(cmd, total_duration, timeout_seconds, data_path, should_stop=should_stop)
            if result.returncode == 0:
                tmp_path.rename(out_path)
                e = time.time()
                logger.info(f'Transcoded {str(out_path)} to {target} in {e-s:.2f}s')
                return (True, None)
            else:
                # Cached encoder failed - clear cache and fall through to try all encoders
                logger.warning(f"Cached encoder {encoder['name']} failed with exit code {result.returncode}")
                logger.info("Clearing encoder cache and retrying with all available encoders...")
                _working_encoder_cache[mode] = None
                if tmp_path.exists():
                    try:
                        tmp_path.unlink()
                    except OSError as cleanup_ex:
                        logger.debug(f"Could not clean up temp file: {cleanup_ex}")
        except TranscodeCancelled:
            # Stopped on purpose: not the encoder's fault, so the cache stays.
            tmp_path.unlink(missing_ok=True)
            logger.info(f"Stopped transcoding {str(out_path)} to {target}")
            return (False, 'cancelled')
        except sp.TimeoutExpired:
            logger.warning(f"Cached encoder {encoder['name']} timed out after {timeout_seconds} seconds")
            logger.info("Clearing encoder cache and retrying with all available encoders...")
            _working_encoder_cache[mode] = None
            # Clean up the process and any partial output
            if tmp_path.exists():
                try:
                    tmp_path.unlink()
                    logger.debug(f"Cleaned up timed out temp file: {tmp_path_str}")
                except OSError as cleanup_ex:
                    logger.debug(f"Could not clean up timed out temp file: {cleanup_ex}")
        except Exception as ex:
            # Cached encoder failed - clear cache and fall through to try all encoders
            logger.warning(f"Cached encoder {encoder['name']} failed: {ex}")
            logger.info("Clearing encoder cache and retrying with all available encoders...")
            _working_encoder_cache[mode] = None
            if tmp_path.exists():
                try:
                    tmp_path.unlink()
                except OSError as cleanup_ex:
                    logger.debug(f"Could not clean up temp file: {cleanup_ex}")
    
    # No cached encoder - need to detect a working encoder
    # Check if GPU is requested but NVENC is not available in ffmpeg
    if use_gpu and not check_nvenc_available():
        logger.warning("GPU transcoding requested but NVENC not available in ffmpeg")
        
        # Run diagnostics to help user understand the issue
        diag = diagnose_nvenc_setup()
        
        if diag['nvidia_smi_available']:
            logger.warning("✓ GPU is accessible (nvidia-smi works)")
            logger.warning("✗ But NVENC encoder is not available to ffmpeg")
            logger.warning("")
            
            if not diag['driver_capabilities_has_video']:
                caps = diag['driver_capabilities'] or '(unset)'
                logger.warning(f"NVIDIA_DRIVER_CAPABILITIES is {caps}, which does not include 'video'")
                logger.warning("  The NVIDIA Container Toolkit only mounts libnvidia-encode.so.1 (NVENC) when")
                logger.warning("  'video' is included. Set NVIDIA_DRIVER_CAPABILITIES=compute,utility,video")
                logger.warning("  (or 'all') on the container, or remove your override to use the image default.")
                logger.warning("")
            
            # Try to automatically fix the library path issue
            if diag['libnvidia_encode_found'] and diag['library_paths'] and len(diag['library_paths']) > 0:
                library_dir = str(Path(diag['library_paths'][0]).parent)
                current_ld_path = os.environ.get('LD_LIBRARY_PATH', '')
                current_paths = current_ld_path.split(':') if current_ld_path else []
                
                # Add the library directory to LD_LIBRARY_PATH if not already present
                if library_dir not in current_paths:
                    new_ld_path = f"{library_dir}:{current_ld_path}" if current_ld_path else library_dir
                    os.environ['LD_LIBRARY_PATH'] = new_ld_path
                    logger.info(f"Automatically added {library_dir} to LD_LIBRARY_PATH")
                    
                    # Clear the cache and retry the check
                    clear_nvenc_cache()
                    
                    if check_nvenc_available():
                        logger.info("✓ NVENC is now available! Continuing with GPU transcoding")
                        # Don't set use_gpu to False, let it continue
                    else:
                        logger.warning("✗ NVENC still not available after adding library path")
                        logger.warning("Common causes on Unraid/Docker:")
                        logger.warning("  1. NVIDIA driver libraries not mounted in container")
                        logger.warning("     Solution: Add to docker run or docker-compose:")
                        logger.warning("       --gpus all")
                        logger.warning("       or")
                        logger.warning("       runtime: nvidia")
                        logger.warning("")
                        logger.warning("  2. FFmpeg not compiled with NVENC support")
                        logger.warning("     (This shouldn't happen with the official image)")
                        logger.warning("")
                        logger.warning("See: https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/install-guide.html")
                        logger.info("Will attempt GPU transcoding anyway and fall back to CPU if needed")
                else:
                    logger.warning(f"Library found at: {diag['library_paths'][0]}")
                    logger.warning(f"But {library_dir} is already in LD_LIBRARY_PATH")
                    logger.warning("Common causes on Unraid/Docker:")
                    logger.warning("  1. NVIDIA driver libraries not mounted in container")
                    logger.warning("     Solution: Add to docker run or docker-compose:")
                    logger.warning("       --gpus all")
                    logger.warning("       or")
                    logger.warning("       runtime: nvidia")
                    logger.warning("")
                    logger.warning("  2. FFmpeg not compiled with NVENC support")
                    logger.warning("     (This shouldn't happen with the official image)")
                    logger.warning("")
                    logger.warning("See: https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/install-guide.html")
                    logger.info("Will attempt GPU transcoding anyway and fall back to CPU if needed")
            else:
                logger.warning("Common causes on Unraid/Docker:")
                logger.warning("  1. NVIDIA driver libraries not mounted in container")
                logger.warning("     Solution: Add to docker run or docker-compose:")
                logger.warning("       --gpus all")
                logger.warning("       or")
                logger.warning("       runtime: nvidia")
                logger.warning("")
                logger.warning("  2. Missing libnvidia-encode.so.1 library")
                logger.warning("     ✗ Library not found in standard paths")
                logger.warning("     Ensure NVIDIA Container Toolkit is installed on host")
                logger.warning("")
                logger.warning("See: https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/install-guide.html")
                logger.info("Will attempt GPU transcoding anyway and fall back to CPU if needed")
        else:
            logger.warning("Common causes:")
            logger.warning("  1. NVIDIA drivers are not installed on the host")
            logger.warning("  2. NVIDIA Container Toolkit is not installed")
            logger.warning("  3. Docker is not configured with the nvidia runtime")
            logger.warning("  4. The GPU does not support NVENC")
            logger.warning("")
            logger.warning("See: https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/install-guide.html")
            logger.info("Will attempt GPU transcoding anyway and fall back to CPU if needed")
    
    # Try encoders in priority order with actual transcoding
    # When use_gpu=True, the candidate list includes GPU encoders first, then CPU encoders
    # as fallback, so CPU transcoding will be attempted automatically if GPU fails
    logger.info(f"Detecting working {mode.upper()} encoder by attempting transcode...")
    encoders = _get_encoder_candidates(use_gpu, encoder_preference)

    last_exception = None
    for encoder in encoders:
        logger.debug(f"Trying {encoder['name']}...")

        # Build ffmpeg command targeting the temp path
        cmd = _build_transcode_command(video_path, tmp_path, height, encoder, input_decoder=preferred_decoder, framerate=framerate,
                                       video_filter=video_filter, input_args=input_args, output_args=output_args)

        logger.debug(f"$: {' '.join(cmd)}")

        try:
            result = run_ffmpeg_with_progress(cmd, total_duration, timeout_seconds, data_path, should_stop=should_stop)
            if result.returncode == 0:
                # Success! Move temp file to final location, cache encoder, and return.
                tmp_path.rename(out_path)
                logger.info(f"✓ {encoder['name']} works! Using it for all transcodes this session.")
                _working_encoder_cache[mode] = encoder
                e = time.time()
                logger.info(f'Transcoded {str(out_path)} to {target} in {e-s:.2f}s')
                return (True, None)
            else:
                logger.warning(f"✗ {encoder['name']} failed with exit code {result.returncode}")
                last_exception = Exception(f"Transcode failed with exit code {result.returncode}")
                # Clean up temp file before trying next encoder
                if tmp_path.exists():
                    try:
                        tmp_path.unlink()
                        logger.debug(f"Cleaned up failed temp file: {tmp_path_str}")
                    except OSError as cleanup_ex:
                        logger.debug(f"Could not clean up failed temp file: {cleanup_ex}")
        except TranscodeCancelled:
            tmp_path.unlink(missing_ok=True)
            logger.info(f"Stopped transcoding {str(out_path)} to {target}")
            return (False, 'cancelled')
        except sp.TimeoutExpired:
            logger.warning(f"✗ {encoder['name']} timed out after {timeout_seconds} seconds")
            last_exception = Exception(f"Transcode timed out after {timeout_seconds} seconds")
            # Clean up temp file before trying next encoder
            if tmp_path.exists():
                try:
                    tmp_path.unlink()
                    logger.debug(f"Cleaned up timed out temp file: {tmp_path_str}")
                except OSError as cleanup_ex:
                    logger.debug(f"Could not clean up timed out temp file: {cleanup_ex}")
        except Exception as ex:
            logger.warning(f"✗ {encoder['name']} failed: {ex}")
            last_exception = ex
            # Clean up temp file before trying next encoder
            if tmp_path.exists():
                try:
                    tmp_path.unlink()
                    logger.debug(f"Cleaned up failed temp file: {tmp_path_str}")
                except OSError as cleanup_ex:
                    logger.debug(f"Could not clean up failed temp file: {cleanup_ex}")
    
    # If we get here, no encoder worked
    error_msg = f"No working {mode.upper()} encoder found for video. Tried: {', '.join([e['name'] for e in encoders])}"
    logger.error(error_msg)
    if last_exception:
        logger.error(f"Last error was: {last_exception}")
    
    # Return failure with 'encoders' reason to indicate encoder failure (not corruption)
    # This allows the calling code to continue processing other videos
    return (False, 'encoders')


def _default_stream_indexes(path):
    """The video and audio streams ffmpeg would pick for an output on its own, as
    (video index, audio index or None), or None when ffprobe can't read the file.

    An output given any -map picks nothing by itself, so the one-pass transcode names
    these. The choice is ffmpeg's: the video stream with the most pixels, a default one
    ahead of the rest and cover art last; the audio stream with the most channels, a
    default one ahead; the first of any tie.
    """
    return default_stream_indexes(get_media_info(path))


def default_stream_indexes(streams):
    """_default_stream_indexes for streams ffprobe has already listed."""
    if not streams:
        return None
    best = {'video': (0, None), 'audio': (0, None)}
    for stream in streams:
        kind = stream.get('codec_type')
        if kind not in best:
            continue
        disposition = stream.get('disposition') or {}
        default = 5_000_000 if disposition.get('default') else 0
        if kind == 'video':
            score = (stream.get('width') or 0) * (stream.get('height') or 0) + default
            if disposition.get('attached_pic'):
                score = 1
        else:
            score = (stream.get('channels') or 0) + default
        if score > best[kind][0]:
            best[kind] = (score, stream.get('index'))
    if best['video'][1] is None:
        return None
    return best['video'][1], best['audio'][1]


# Encoders a one-pass run has failed with in this process. Each failure is followed by
# one run per quality, which works within a consumer GPU's limit on NVENC sessions
# where three at once may not, so the shared run is not tried with them again.
_one_pass_refused = set()


def transcode_video_qualities(video_path, targets, use_gpu=False, encoder_preference='auto', data_path=None,
                              should_stop=None):
    """Transcode one source to several heights, reading and decoding it once for all.

    targets is a list of (height, out_path). Returns {height: (success, failure_reason)}
    with each result as transcode_video_quality gives it, and (False, 'cancelled') for
    each one left unmade once should_stop() returned true.

    One ffmpeg run hands every decoded frame to one encoder per height. Decoding a
    high-resolution source is a large part of a transcode's work: a 1440p60 clip made
    into 1080p, 720p and 480p took a fifth less CPU time this way than in three runs,
    and the source is validated and probed once instead of three times. Should the
    shared run not work out (no encoder known to work, the streams unreadable, ffmpeg
    failing) each height is made on its own by transcode_video_quality, which finds a
    working encoder and reports corruption as it always has.
    """
    targets = [(height, Path(out_path)) for height, out_path in targets]
    if len(targets) > 1 and not (should_stop and should_stop()):
        results = _transcode_in_one_pass(video_path, targets, use_gpu, encoder_preference, data_path, should_stop)
        if results is not None:
            return results

    results = {}
    for height, out_path in targets:
        if height in results:
            continue
        if should_stop and should_stop():
            results[height] = (False, 'cancelled')
            continue
        if len(targets) > 1:
            _set_status_resolution(data_path, f'{height}p')
        results[height] = transcode_video_quality(video_path, out_path, height, use_gpu, None, encoder_preference,
                                                  data_path=data_path)
        if results[height][1] == 'corruption':
            # Every height reads the same source, which just failed validation.
            for other, _ in targets:
                results.setdefault(other, (False, 'corruption'))
    return results


def _set_status_resolution(data_path, resolution):
    """Point the transcoding status at another output of the same video."""
    if not data_path:
        return
    status = read_transcoding_status(data_path)
    write_transcoding_status(data_path, status.get('current', 0), status.get('total', 0), status.get('current_video'),
                             status.get('pid'), resolution=resolution, editor=status.get('editor', False))


def _transcode_in_one_pass(video_path, targets, use_gpu, encoder_preference, data_path, should_stop):
    """transcode_video_qualities' shared run: its results, or None to make each height on its own."""
    mode = 'gpu' if use_gpu else 'cpu'
    encoder = _working_encoder_cache[mode]
    if encoder is None:
        if use_gpu and not check_nvenc_available():
            return None  # the per-height path says why, and finds what does work
        encoder = _get_encoder_candidates(use_gpu, encoder_preference)[0]
    if encoder['name'] in _one_pass_refused:
        return None

    s = time.time()
    is_valid, error_msg, preferred_decoder = validate_video_file(video_path)
    if not is_valid:
        logger.error(f"Source video validation failed: {error_msg}")
        logger.warning("Skipping transcoding for this video due to file corruption or read errors")
        return {height: (False, 'corruption') for height, _ in targets}
    streams = _default_stream_indexes(video_path)
    if streams is None:
        return None
    video_index, audio_index = streams
    total_duration = get_video_duration(video_path) or 0
    framerate = get_video_framerate(video_path)
    # The run does every height's encoding, so it gets every height's time.
    timeout_seconds = calculate_transcode_timeout(video_path) * len(targets)

    tmp_paths = [out_path.parent / (out_path.stem + '.tmp.mp4') for _, out_path in targets]

    def remove_tmp_files():
        for tmp_path in tmp_paths:
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError as ex:
                logger.debug(f"Could not remove temp file {tmp_path}: {ex}")

    remove_tmp_files()
    cmd = ['ffmpeg', '-v', 'warning', '-stats', '-y']
    if preferred_decoder:
        cmd.extend(['-c:v', preferred_decoder])
    cmd.extend(['-i', str(video_path)])
    for (height, _), tmp_path in zip(targets, tmp_paths):
        cmd.extend(['-map', f'0:{video_index}'])
        if audio_index is not None:
            cmd.extend(['-map', f'0:{audio_index}'])
        cmd.extend(_transcode_output_args(height, encoder, framerate))
        cmd.append(str(tmp_path))

    label = ', '.join(f'{height}p' for height, _ in targets)
    logger.info(f"Transcoding video to {label} in one pass using {encoder['name']}")
    logger.debug(f"$: {' '.join(cmd)}")
    failure = None
    try:
        result = run_ffmpeg_with_progress(cmd, total_duration, timeout_seconds, data_path, should_stop=should_stop)
        if result.returncode != 0:
            failure = f"exited with code {result.returncode}"
    except TranscodeCancelled:
        remove_tmp_files()
        logger.info(f"Stopped transcoding {video_path} to {label}")
        return {height: (False, 'cancelled') for height, _ in targets}
    except sp.TimeoutExpired:
        failure = f"timed out after {timeout_seconds} seconds"
    except Exception as ex:
        failure = str(ex)
    if failure:
        remove_tmp_files()
        _one_pass_refused.add(encoder['name'])
        logger.warning(f"One-pass transcode with {encoder['name']} {failure}; making each quality on its own")
        return None

    for (_, out_path), tmp_path in zip(targets, tmp_paths):
        tmp_path.rename(out_path)
    if _working_encoder_cache[mode] is None:
        logger.info(f"✓ {encoder['name']} works! Using it for all transcodes this session.")
        _working_encoder_cache[mode] = encoder
    logger.info(f"Transcoded {video_path} to {label} in {time.time() - s:.2f}s")
    return {height: (True, None) for height, _ in targets}

def create_boomerang_preview(video_path, out_path, clip_duration=5):
    s = time.time()
    out_path = Path(out_path)
    # Written beside the final path and renamed in on success. Adding a tag rebuilds the
    # clip, and the poster route sends it with a week-long cache, so a clip still being
    # written must never appear under its name, and a failed run keeps the old one.
    tmp_path = _unique_tmp_path(out_path)
    duration = get_video_duration(video_path) or 0
    start = max(0, duration / 2 - clip_duration / 2)
    cmd = ['ffmpeg', '-v', 'quiet', '-ss', str(start), '-t', str(clip_duration),
        '-i', str(video_path), '-y', '-vf', 'scale=-2:480',
        '-c:v', 'libx264', '-preset', 'ultrafast', '-crf', '28',
        '-an', '-movflags', '+faststart', str(tmp_path)]
    logger.debug(f"Creating boomerang preview")
    logger.debug(f"$: {' '.join(cmd)}")
    result = sp.call(background_priority(cmd))
    created = _move_into_place(tmp_path, out_path, result == 0)
    e = time.time()
    logger.debug(f'Generated boomerang preview {str(out_path)} in {e-s}s (success={created})')

def dur_string_to_seconds(dur: str) -> float:
    if type(dur) == int: return float(dur)
    num_parts = len(dur.split(':'))
    if num_parts == 1:
        return int(dur)
    elif num_parts == 2:
        m, s = dur.split(':')
        m, s = int(m), int(s)
        return s + m*60
    elif num_parts == 3:
        h, m, s = dur.split(':')
        h, m, s = int(h), int(m), int(s.split('.')[0])
        return s + m*60 + h*60*60
    else:
        logger.warn(f'Could not parse duration in to total seconds from {dur}')
        return None

def seconds_to_dur_string(sec):
    sec = int(round(sec))
    hours = sec // 60 // 60
    mins = (sec - hours*60*60) // 60
    s = (sec-hours*60*60-mins*60) % 60
    if hours:
        return ':'.join([str(hours), str(mins).zfill(2), str(s).zfill(2)])
    else:
        return ':'.join([str(mins), str(s).zfill(2)])

def _case_affinity(candidate, query):
    """How strongly a candidate's own casing is echoed by the query.

    Only ever used to break a tie. Folding case away is what lets a filename match
    a game at all, but it also makes "RUMBLE" and "rumble" — two different games —
    score identically against a clip named "RUMBLE clip". The casing the query
    itself used is the only signal left to separate them.
    """
    if candidate and candidate in query:
        return len(candidate)
    return sum(1 for a, b in zip(candidate, query) if a == b)


def _match_game_by_name(query, games, score_cutoff):
    """Pick the local game a name refers to, preferring an exact match to a fuzzy one.

    Three things this has to get right, none of which the previous inline
    process.extractOne() call did:

    * It was handed a list of (name, game) tuples as the choices, so rapidfuzz
      scored the query against the tuple rather than the name and returned 0 for
      everything — no local match could ever clear the cutoff, and every lookup
      fell through to a SteamGridDB search. It also read the game back out of
      result[2], which for a list of choices is the index, not the element.
    * Scoring is case-insensitive, because a filename's casing rarely matches the
      publisher's. An exact, case-sensitive hit is still taken first, so a name
      that matches outright is never talked out of by a fuzzy score.
    * Once case is folded away, names differing only in case tie. extractOne
      resolves a tie by returning whichever it reached first, which is row order —
      so which of two real games got suggested came down to which was added first.
      Ties are broken on case instead.

    Returns (game, score_out_of_100), or (None, 0) when nothing clears the cutoff.
    """
    from rapidfuzz import fuzz, process

    stripped = (query or '').strip()
    if not stripped or not games:
        return None, 0

    for game in games:
        if game.name == stripped:
            return game, 100

    names = [g.name or '' for g in games]
    scored = process.extract(
        stripped,
        names,
        scorer=fuzz.token_set_ratio,
        processor=str.lower,
        score_cutoff=score_cutoff,
        limit=None,
    )
    if not scored:
        return None, 0

    best_score = max(entry[1] for entry in scored)
    tied = [entry for entry in scored if entry[1] == best_score]
    best = max(tied, key=lambda entry: (_case_affinity(entry[0], stripped), entry[0]))
    return games[best[2]], best_score


def _pick_steamgrid_result(query, results):
    """Choose among SteamGridDB hits, preferring an exact name match to the top hit.

    The autocomplete endpoint orders by its own relevance, which does not separate
    two games whose names differ only in case, so taking results[0] on faith is how
    a clip of "RUMBLE" ends up labelled "rumble".
    """
    stripped = (query or '').strip()
    for result in results:
        if (result.get('name') or '') == stripped:
            return result
    case_variants = [r for r in results if (r.get('name') or '').lower() == stripped.lower()]
    if case_variants:
        # Same tie-break as the local lookup: nearest on case, rather than trusting
        # an ordering that does not distinguish these at all.
        return max(
            case_variants,
            key=lambda r: (_case_affinity(r.get('name') or '', stripped), r.get('name') or ''),
        )
    return results[0]


# What recording software puts in a clip's name besides the game: OBS names replay
# buffer saves "Replay <date> <time>", ShadowPlay ends its names in ".DVR", and
# many recorders use words like these. None of them says which game it is.
_RECORDER_WORDS = re.compile(
    r'\b(screen recording|gameplay|clip|highlights?|match|game|recording|video|replay|capture|dvr)\b',
    re.IGNORECASE)
# A date, with any separator or none: 2024-01-14, 2024_01_14, 2024.01.14, 20240114,
# and the "at" macOS puts between the date and time of a screen recording.
_DATE_IN_NAME = re.compile(r'(?<!\d)\d{4}[-_.]?\d{2}[-_.]?\d{2}(?!\d)(?:\s+at\b)?')
# A time of day after a date: 23-42-34, 20.31.22.01 (ShadowPlay adds hundredths),
# 23_42_34, 234234.
_TIME_IN_NAME = re.compile(r'(?<!\d)\d{2}[-_.:]?\d{2}[-_.:]?\d{2}(?:[-_.]\d{1,3})?(?!\d)')


def clean_filename_for_game_match(filename):
    """What is left of a clip's name to look a game up by: without the dates, times
    and words recording software adds. The casing is kept: it is what tells "RUMBLE"
    from "rumble" when matching. Empty when nothing is left, as for OBS's
    "Replay_2026-12-16_23-42-34", which names no game at all."""
    name = filename or ''
    had_date = bool(_DATE_IN_NAME.search(name))
    name = _DATE_IN_NAME.sub(' ', name)
    # Only after a date, so a game whose name has six digits in it keeps them.
    if had_date:
        name = _TIME_IN_NAME.sub(' ', name)
    # Separators become spaces before the words go: "_" counts as part of a word,
    # so "Replay_" would not match.
    name = re.sub(r'[_\-.]+', ' ', name)
    name = _RECORDER_WORDS.sub(' ', name)
    return re.sub(r'\s+', ' ', name).strip()


def game_suggestion_allowed(suggestion, config):
    """Whether a game suggestion may be made or shown under the library's settings:
    app_config.game_suggestions turns them all off, and ignored_suggestion_games
    names games never to suggest, whatever their case."""
    app_config = (config or {}).get('app_config', {})
    if app_config.get('game_suggestions', True) is False or not suggestion:
        return False
    ignored = {name.strip().lower() for name in app_config.get('ignored_suggestion_games') or []
               if isinstance(name, str)}
    return (suggestion.get('game_name') or '').strip().lower() not in ignored


def game_suggestions_enabled(config):
    """Whether scans should look for games to suggest at all."""
    return (config or {}).get('app_config', {}).get('game_suggestions', True) is not False


def detect_game_from_filename(filename: str, steamgriddb_api_key: str = None, path: str = None):
    """
    Fuzzy match a video filename against existing games in database using RapidFuzz.
    Falls back to SteamGridDB search if no local match found.

    Args:
        filename: Video filename without extension
        steamgriddb_api_key: Optional API key for SteamGridDB fallback
        path: Optional relative path (e.g. "Game Name/clip.mp4") - folder name is tried first

    Returns:
        dict with 'game_id', 'game_name', 'steamgriddb_id', 'confidence', 'source' or None
    """
    from fireshare.models import GameMetadata
    import re

    # Step 0: Try folder name first (highest confidence source)
    # Skip folder-based detection for upload folders (they're not game names)
    from fireshare.folder_rules import DISCORD_FOLDER, may_name_a_game

    if path:
        normalized_path = path.replace('\\', '/')
        parts = [part for part in normalized_path.split('/') if part]
        if len(parts) > 1:  # Has at least one folder
            folder_name = parts[0]  # Top-level folder
            # Beneath it is a folder for each channel. Some are named for a game, but most
            # aren't, so those are only looked for among the library's own games.
            is_channel = folder_name.lower() == DISCORD_FOLDER and len(parts) > 2
            if is_channel:
                folder_name = parts[1]

            # Skip folder-based detection for upload folders
            if is_channel or may_name_a_game(folder_name):
                # Try matching folder name against local game database
                games = GameMetadata.query.all()
                if games:
                    matched_game, score = _match_game_by_name(
                        folder_name, games, score_cutoff=80  # Higher threshold for folder match
                    )

                    if matched_game:
                        best_match = {
                            'game_id': matched_game.id,
                            'game_name': matched_game.name,
                            'steamgriddb_id': matched_game.steamgriddb_id,
                            'confidence': score / 100,
                            'source': 'folder_local'
                        }
                        logger.info(f"Folder-based game match: {best_match['game_name']} (confidence: {score:.0f}%)")
                        return best_match

                # Try SteamGridDB with folder name
                if steamgriddb_api_key and not is_channel:
                    logger.debug(f"No local folder match, searching SteamGridDB for folder: '{folder_name}'")
                    from fireshare.steamgrid import SteamGridDBClient
                    client = SteamGridDBClient(steamgriddb_api_key)

                    try:
                        results = client.search_games(folder_name)
                        if results and len(results) > 0:
                            top_result = _pick_steamgrid_result(folder_name, results)
                            # Use higher confidence for folder-based SteamGridDB match
                            detected = {
                                'game_id': None,
                                'game_name': top_result.get('name'),
                                'steamgriddb_id': top_result.get('id'),
                                'confidence': 0.85,  # Higher than filename-based
                                'source': 'folder_steamgriddb',
                                'release_date': top_result.get('release_date')
                            }
                            logger.info(f"Folder-based SteamGridDB match: {detected['game_name']} (id: {detected['steamgriddb_id']})")
                            return detected
                    except Exception as ex:
                        logger.warning(f"SteamGridDB folder search failed: {ex}")
            else:
                logger.debug(f"Skipping folder-based detection for upload folder: '{folder_name}'")

    clean_name = clean_filename_for_game_match(filename)

    if not clean_name:
        logger.debug("Filename cleaned to empty string, cannot detect game")
        return None

    # Step 1: Try local database first
    games = GameMetadata.query.all()

    if not games:
        logger.debug("No games in database to match against")
    else:
        # token_set_ratio ignores word order and extra words
        matched_game, score = _match_game_by_name(
            clean_name, games, score_cutoff=65  # Minimum confidence (0-100 scale)
        )

        if matched_game:
            best_match = {
                'game_id': matched_game.id,
                'game_name': matched_game.name,
                'steamgriddb_id': matched_game.steamgriddb_id,
                'confidence': score / 100,  # Convert to 0-1 scale
                'source': 'local'
            }
            logger.info(f"Local game match: {best_match['game_name']} (confidence: {score:.0f}%)")
            return best_match

    # Step 2: Fallback to SteamGridDB search
    if steamgriddb_api_key:
        logger.debug(f"No local match found, searching SteamGridDB for: '{clean_name}'")
        from fireshare.steamgrid import SteamGridDBClient
        client = SteamGridDBClient(steamgriddb_api_key)

        try:
            results = client.search_games(clean_name)
            if results and len(results) > 0:
                # SteamGridDB returns best matches first, but cannot tell two names
                # apart that differ only in case, so prefer an exact hit if there is one.
                top_result = _pick_steamgrid_result(clean_name, results)
                detected = {
                    'game_id': None,  # Not in our DB yet
                    'game_name': top_result.get('name'),
                    'steamgriddb_id': top_result.get('id'),
                    'confidence': 0.75,  # Assume SteamGridDB results are good
                    'source': 'steamgriddb',
                    'release_date': top_result.get('release_date')
                }
                logger.info(f"SteamGridDB match: {detected['game_name']} (id: {detected['steamgriddb_id']})")
                return detected
        except Exception as ex:
            logger.warning(f"SteamGridDB search failed: {ex}")

    logger.debug(f"No game match found for filename: '{clean_name}'")
    return None

def _extract_date_from_filename(filename: str):
    """
    Extract a recording date from a video filename using regex patterns.

    Supports formats from common screen recording software:
    - 2024-01-14, 2024_01_14, 2024.01.14
    - 20240114
    - 01-14-2024, 01_14_2024

    Args:
        filename: Video filename (with or without extension)

    Returns:
        datetime object if a valid date was found, None otherwise
    """
    name = Path(filename).stem

    # Pattern 1: YYYY-MM-DD or YYYY_MM_DD or YYYY.MM.DD (with optional time)
    match = re.search(r'(\d{4})[-_.](\d{2})[-_.](\d{2})(?:[-_.\s]+(\d{2})[-_.](\d{2})[-_.](\d{2}))?', name)
    if match:
        y, m, d = int(match.group(1)), int(match.group(2)), int(match.group(3))
        hr = int(match.group(4)) if match.group(4) else 0
        mi = int(match.group(5)) if match.group(5) else 0
        se = int(match.group(6)) if match.group(6) else 0
        try:
            if 2000 <= y <= datetime.now().year + 1:
                return datetime(y, m, d, hr, mi, se)
        except ValueError:
            pass

    # Pattern 2: YYYYMMDD (compact, with optional time HHMMSS)
    match = re.search(r'(\d{4})(\d{2})(\d{2})(?:[-_]?(\d{2})(\d{2})(\d{2}))?', name)
    if match:
        y, m, d = int(match.group(1)), int(match.group(2)), int(match.group(3))
        hr = int(match.group(4)) if match.group(4) else 0
        mi = int(match.group(5)) if match.group(5) else 0
        se = int(match.group(6)) if match.group(6) else 0
        try:
            if 2000 <= y <= datetime.now().year + 1:
                return datetime(y, m, d, hr, mi, se)
        except ValueError:
            pass

    # Pattern 3: MM-DD-YYYY or MM_DD_YYYY (US format)
    match = re.search(r'(\d{2})[-_](\d{2})[-_](\d{4})', name)
    if match:
        m, d, y = int(match.group(1)), int(match.group(2)), int(match.group(3))
        try:
            if 2000 <= y <= datetime.now().year + 1:
                return datetime(y, m, d)
        except ValueError:
            pass

    return None


def _extract_date_from_metadata(file_path: Path):
    """
    Extract creation date from video file metadata using ffprobe.

    Looks for common metadata tags like creation_time, date, etc.

    Args:
        file_path: Path to the video file

    Returns:
        datetime object if a valid date was found in metadata, None otherwise
    """
    try:
        cmd = ['ffprobe', '-v', 'quiet', '-print_format', 'json', '-show_entries', 'format_tags', str(file_path)]
        logger.debug(f"$ {' '.join(cmd)}")
        data = json.loads(sp.check_output(cmd).decode('utf-8'))
        
        tags = data.get('format', {}).get('tags', {})
        if not tags:
            return None
        
        # Common metadata date tags (case-insensitive check)
        date_tags = ['creation_time', 'date', 'date_recorded', 'recorded_date', 
                     'com.apple.quicktime.creationdate', 'creation_date']
        
        for tag in date_tags:
            # Try both original case and lowercase
            value = tags.get(tag) or tags.get(tag.upper()) or tags.get(tag.lower())
            if value:
                # Every other date here (a filename's, a file's own time, a photo's) is in
                # the server's time zone, so one that names its zone, as creation_time does
                # (UTC), is turned to that.
                zone = re.search(r'(?<=:\d{2})(?:\.\d+)?(Z|[+-]\d{2}:?\d{2})$', value)
                clean_value = value[:zone.start(1)] if zone else value
                date_formats = [
                    '%Y-%m-%dT%H:%M:%S.%f',    # ISO format with microseconds
                    '%Y-%m-%dT%H:%M:%S',       # ISO format
                    '%Y-%m-%d %H:%M:%S',       # Standard datetime
                    '%Y-%m-%d',                # Date only
                    '%Y:%m:%d %H:%M:%S',       # EXIF style
                ]
                
                for fmt in date_formats:
                    try:
                        parsed = datetime.strptime(clean_value, fmt)
                        if 2000 <= parsed.year <= datetime.now().year + 1:
                            if zone:
                                offset = datetime.strptime(zone.group(1), '%z').tzinfo
                                parsed = parsed.replace(tzinfo=offset).astimezone().replace(tzinfo=None)
                            # To the second: a fraction is how a file's own time is told
                            # apart (media_context._began).
                            parsed = parsed.replace(microsecond=0)
                            logger.debug(f"Extracted date {parsed} from metadata tag '{tag}'")
                            return parsed
                    except ValueError:
                        continue
        
        return None
    except Exception as ex:
        logger.debug(f"Failed to extract date from metadata: {ex}")
        return None


def _extract_date_from_image_exif(file_path: Path):
    """
    Extract creation date from image EXIF metadata using PIL.

    Checks DateTimeOriginal (36867), DateTimeDigitized (36868), and DateTime (306).
    """
    try:
        from PIL import Image as PILImage
        with PILImage.open(str(file_path)) as img:
            exif_data = img._getexif()
            if not exif_data:
                return None
        # EXIF tag IDs for date fields in priority order
        for tag_id in (36867, 36868, 306):
            value = exif_data.get(tag_id)
            if value:
                try:
                    parsed = datetime.strptime(value, '%Y:%m:%d %H:%M:%S')
                    if 2000 <= parsed.year <= datetime.now().year + 1:
                        logger.debug(f"Extracted date {parsed} from image EXIF tag {tag_id}")
                        return parsed
                except ValueError:
                    continue
        return None
    except Exception as ex:
        logger.debug(f"Failed to extract EXIF date from image: {ex}")
        return None


def _fallback_file_date(file_path: Path, fallback_timestamp=None):
    """The last-resort date for a file with no date of its own.

    fallback_timestamp, when given, is the modified time the file had on the
    uploader's machine. An upload's own mtime is only the moment it finished
    uploading, so that time is a better guess. Otherwise use the file's mtime.
    """
    if fallback_timestamp is not None:
        created_date = datetime.fromtimestamp(fallback_timestamp)
        logger.debug(f"Using the uploader's file time for {file_path.name}: {created_date}")
        return created_date
    try:
        created_date = datetime.fromtimestamp(os.path.getmtime(file_path))
        logger.debug(f"Using file mtime for {file_path.name}: {created_date}")
        return created_date
    except Exception as ex:
        logger.warning(f"Failed to get file mtime for {file_path}: {ex}")
        return None


def extract_date_from_image_file(file_path: Path, fallback_timestamp=None):
    """
    Extract a creation date from an image file.

    Tries in order:
    1. EXIF metadata (DateTimeOriginal, DateTimeDigitized, DateTime)
    2. Filename date patterns
    3. fallback_timestamp when given, else the file modification time
    """
    file_path = Path(file_path)

    if not file_path.exists():
        logger.warning(f"Cannot extract date from non-existent file: {file_path}")
        return None

    exif_date = _extract_date_from_image_exif(file_path)
    if exif_date:
        return exif_date

    filename_date = _extract_date_from_filename(file_path.name)
    if filename_date:
        logger.debug(f"Using filename date for {file_path.name}: {filename_date}")
        return filename_date

    return _fallback_file_date(file_path, fallback_timestamp)


def extract_date_from_file(file_path: Path, fallback_timestamp=None):
    """
    Extract a recording date from a video file.

    Tries the following sources in order:
    1. Video metadata (creation_time, date tags via ffprobe)
    2. Filename patterns (common screen recording software formats)
    3. fallback_timestamp when given, else the file modification time

    Args:
        file_path: Path to the video file
        fallback_timestamp: the uploader's original modified time (seconds since
            the epoch), used in place of an upload's own mtime

    Returns:
        datetime object with the best available date, or None if file doesn't exist
    """
    file_path = Path(file_path)
    
    if not file_path.exists():
        logger.warning(f"Cannot extract date from non-existent file: {file_path}")
        return None
    
    # 1. Try metadata first (most accurate)
    metadata_date = _extract_date_from_metadata(file_path)
    if metadata_date:
        logger.debug(f"Using metadata date for {file_path.name}: {metadata_date}")
        return metadata_date
    
    # 2. Try filename patterns
    filename_date = _extract_date_from_filename(file_path.name)
    if filename_date:
        logger.debug(f"Using filename date for {file_path.name}: {filename_date}")
        return filename_date
    
    # 3. Fall back to the uploader's file time, else the modification time
    # (mtime is stable; ctime changes on move/chmod)
    return _fallback_file_date(file_path, fallback_timestamp)
