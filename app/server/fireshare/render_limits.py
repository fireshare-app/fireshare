"""What this server can render, from the memory and CPU it has.

An edit a plain crop can't express is decoded and encoded again, which holds a lot of
frames in memory: about 2 GB for a 5120x2160 clip with one transition. In a container
with less, the kernel ends ffmpeg, and Kubernetes then ends the whole container with it.
Three things keep that from happening:

* check() estimates a render before it is queued. It gives the threads to run it with
  (fewer hold fewer frames), and refuses it when none would fit.
* MemoryWatch looks at what the container really uses while any ffmpeg with progress
  runs, and stops ffmpeg just before the limit. An estimate can be wrong.
* recommended() is the largest video that edits comfortably here, for the upload dialog.

A container's memory limit is firm: going past it ends the container. Without one the
machine's own memory is used, which other programs share and swap adds to, so a render
is then only warned about, never refused or stopped.
"""
import os
import threading
from collections import namedtuple
from pathlib import Path

from . import logger, video_edit
from .storage_usage import GIB, pretty_size

MIB = 1024 ** 2

_CGROUP = Path('/sys/fs/cgroup')
_MEMINFO = Path('/proc/meminfo')

# Kept for the web workers, nginx and whatever else runs beside a render.
APP_BYTES = 200 * MIB

# A render's memory, in frames of the video, measured with ffmpeg on clips from 1080p to
# 5120x2160 at the settings of video_edit.render_encoders. An encoder holds its lookahead
# and reference frames, and more with every thread; a decoder its reference frames and
# one or two a thread; a transition, frames of both segments while they overlap.
_BASE_BYTES = 60 * MIB
_ENCODER_FRAMES = {'libx264': 50, 'libx265': 72}
_ENCODER_THREAD_FRAMES = 6.6
_GPU_ENCODER_FRAMES = 12  # the rest is in the GPU's own memory
_DECODER_FRAMES = 7
_DECODER_THREAD_FRAMES = 2
_TRANSITION_FRAMES = 40
_TONEMAP_FRAMES = 30  # its filters work in 32-bit floats

# The thread counts to try, most first. None leaves it to ffmpeg, which goes by the
# machine's cores.
_THREADS = (None, 4, 2, 1)

# For recommended(): an edit of this many segments, joined with transitions, should fit
# with this many threads, and a minute of 60 fps video render in this many minutes.
_COMFORT_SEGMENTS = 4
_COMFORT_THREADS = 2
_COMFORT_MINUTES = 10
# Megapixels of 60 fps video one CPU renders for each second of work, times its seconds.
_CPU_SPEED = 0.3
_SIZES = ((3840, 2160, '4K'), (2560, 1440, '1440p'), (1920, 1080, '1080p'), (1280, 720, '720p'))

Memory = namedtuple('Memory', 'total firm')
Verdict = namedtuple('Verdict', 'threads needed fits refused message')


# ── What the server has ───────────────────────────────────────────────────────

def _read(path):
    try:
        return Path(path).read_text().strip()
    except (OSError, ValueError):
        return None


def _number(text):
    """A cgroup file's value, or None for no limit ("max", or v1's huge number)."""
    try:
        value = int(text)
    except (TypeError, ValueError):
        return None
    return value if 0 <= value < 2 ** 60 else None


def _fields(path, unit=1):
    """A file of "name value" lines as a dict."""
    found = {}
    for line in (_read(path) or '').splitlines():
        parts = line.replace(':', ' ').split()
        if len(parts) >= 2 and parts[1].isdigit():
            found[parts[0]] = int(parts[1]) * unit
    return found


def memory():
    """The memory renders have to fit in: the container's limit (with the swap it may
    use), which is firm, or the machine's own. None when neither can be read."""
    machine = _fields(_MEMINFO, unit=1024)
    total = machine.get('MemTotal')
    limit = _number(_read(_CGROUP / 'memory.max'))
    if limit is not None:
        swap = _number(_read(_CGROUP / 'memory.swap.max'))
        free_swap = machine.get('SwapTotal', 0)
        limit += free_swap if swap is None else min(swap, free_swap)
    else:
        limit = _number(_read(_CGROUP / 'memory' / 'memory.limit_in_bytes'))
        if limit is not None and machine.get('SwapTotal'):
            limit = max(limit, _number(_read(_CGROUP / 'memory' / 'memory.memsw.limit_in_bytes')) or limit)
    if limit and (not total or limit < total + machine.get('SwapTotal', 0)):
        return Memory(limit, True)
    return Memory(total, False) if total else None


def memory_used():
    """What the container uses that can't be given back when it runs short, so not the
    files the kernel keeps cached. None outside a container with cgroup files."""
    stat = _fields(_CGROUP / 'memory.stat')
    if 'anon' in stat:
        return stat['anon'] + stat.get('shmem', 0) + (_number(_read(_CGROUP / 'memory.swap.current')) or 0)
    stat = _fields(_CGROUP / 'memory' / 'memory.stat')
    if 'total_rss' in stat:
        return stat['total_rss'] + stat.get('total_shmem', 0) + stat.get('total_swap', 0)
    return None


def cpus():
    """The CPUs the container may use, 0.5 for half of one; the machine's without a limit."""
    count = os.cpu_count() or 1
    quota, period = None, None
    parts = (_read(_CGROUP / 'cpu.max') or '').split()
    if len(parts) == 2:
        quota, period = _number(parts[0]), _number(parts[1])
    else:
        quota = _number(_read(_CGROUP / 'cpu' / 'cpu.cfs_quota_us'))
        period = _number(_read(_CGROUP / 'cpu' / 'cpu.cfs_period_us'))
    return min(count, quota / period) if quota and period else count


# ── What a render needs ───────────────────────────────────────────────────────

def _frame_bytes(size, ten_bit):
    return size[0] * size[1] * 1.5 * (2 if ten_bit else 1)


def estimate(sizes, out_size, *, transitions=0, codec='libx264', ten_bit=False, threads=None, tonemapped=False):
    """About how many bytes ffmpeg needs to render an edit: sizes is the (width, height)
    each segment is decoded at, out_size what they come out at."""
    cores = os.cpu_count() or 1
    decode_threads = threads or min(cores + 1, 16)
    encode_threads = threads or max(1, cores * 3 // 2)
    out = _frame_bytes(out_size, ten_bit)
    if codec in _ENCODER_FRAMES:
        frames = _ENCODER_FRAMES[codec] + _ENCODER_THREAD_FRAMES * encode_threads
    else:
        frames = _GPU_ENCODER_FRAMES
    if transitions:
        frames += _TRANSITION_FRAMES
    if tonemapped:
        frames += _TONEMAP_FRAMES
    decoding = sum(_frame_bytes(size, ten_bit) for size in sizes) * (_DECODER_FRAMES + _DECODER_THREAD_FRAMES * decode_threads)
    return round(_BASE_BYTES + frames * out + decoding)


def check(edit, size, *, others=None, codec='libx264', ten_bit=False, tonemapped=False):
    """Whether the edit of a video of this (width, height) can be rendered here, and with
    how many threads: a Verdict. others are the sizes of a montage's other videos, by id.

    message is for the user, when it doesn't fit. refused only under a firm limit."""
    have = memory()
    if have is None or not size or not all(size):
        return Verdict(None, None, True, False, None)
    sizes = [(others or {}).get(s.get('source')) or size for s in edit['segments']]
    transitions = sum(1 for t in edit['transitions'] if t['type'] != 'cut')
    needed = None
    for threads in _THREADS:
        needed = estimate(sizes, video_edit.frame_size(edit, size), transitions=transitions, codec=codec,
                          ten_bit=ten_bit, threads=threads, tonemapped=tonemapped)
        if needed <= have.total - APP_BYTES:
            return Verdict(threads, needed, True, False, None)
    message = f'This edit needs about {pretty_size(needed)} of memory to render, and this server has {pretty_size(have.total)}'
    if have.firm:
        message += ' in all. A plain trim still works, as does editing a smaller video'
        best = recommended()
        message += f": {best['label']} or smaller is best here." if best else ', or using fewer segments.'
    else:
        message += '. It may be very slow or fail.'
    return Verdict(_THREADS[-1], needed, False, have.firm, message)


def recommended(gpu=False, disk_total=None):
    """The largest video that edits well on this server, as {label, width, height,
    max_bytes}, or None when 4K does and its size doesn't matter.

    disk_total is the size of the disk, when the library is kept in an S3 bucket: the disk
    is then only for work in progress, and an edit needs room on it for the original, the
    new video and a margin. max_bytes is None without it."""
    have = memory()
    if have is None:
        return None
    codec = 'h264_nvenc' if gpu else 'libx264'
    budget = cpus() * _CPU_SPEED * _COMFORT_MINUTES
    best = None
    for width, height, label in _SIZES:
        best = {'label': label, 'width': width, 'height': height}
        fits = estimate([(width, height)] * _COMFORT_SEGMENTS, (width, height), transitions=_COMFORT_SEGMENTS - 1,
                        codec=codec, threads=_COMFORT_THREADS) <= have.total - APP_BYTES
        if fits and (gpu or width * height / 1e6 <= budget):
            break
    max_bytes = _round_down(disk_total / 3) if disk_total else None
    if best['label'] == _SIZES[0][2] and max_bytes is None:
        return None
    return {**best, 'max_bytes': max_bytes}


def _round_down(size):
    """A size as people say it: whole GB, or hundreds of MB."""
    if size >= GIB:
        return int(size // GIB) * GIB
    return max(int(size // (100 * MIB)), 1) * 100 * MIB


# ── While it runs ─────────────────────────────────────────────────────────────

class MemoryWatch:
    """From start() to stop(), kills process when the container is about to run out of
    memory; tripped then says so. Does nothing without a firm limit."""

    INTERVAL = 0.05

    def __init__(self, process):
        self.process = process
        self.tripped = False
        self.message = None
        self._stop_at = None
        self._done = threading.Event()
        self._thread = None

    def start(self):
        have = memory()
        if have and have.firm and memory_used() is not None:
            # Room for what is allocated between two looks: a twelfth, up to 256 MB.
            self._stop_at = have.total - min(have.total // 12, 256 * MIB)
            self.message = (f'Stopped: it was about to use all of the {pretty_size(have.total)} of memory this server has. '
                            'A smaller video or fewer segments need less.')
            self._thread = threading.Thread(target=self._run, daemon=True)
            self._thread.start()

    def _run(self):
        while not self._done.wait(self.INTERVAL):
            used = memory_used()
            if used is None or used < self._stop_at:
                continue
            if self.process.poll() is None:
                self.tripped = True
                logger.error(f'Stopping ffmpeg: the container uses {pretty_size(used)} of its memory limit')
                self.process.kill()
            return

    def stop(self):
        self._done.set()
        if self._thread:
            self._thread.join(timeout=5)
