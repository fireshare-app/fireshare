"""Smaller sizes of a live stream, for viewers whose connection can't carry it.

With Settings > Live streaming > "Offer lower qualities" on, a room's player lists the
sizes below the stream's own. A size is made only while someone wants it: the first
viewer to pick it has Flask ask the live service (live_service.py, /size/), which starts
an ffmpeg that reads the stream over RTMP on loopback, as bucket delivery's does, and
encodes that one size. It ends when nobody has watched for IDLE_SECONDS.

Where it goes depends on the delivery:

- low latency: back to MediaMTX, on a path of its own (live.size_path), which serves it
  as it does the stream. Those paths are never recorded and are no one's room, and only
  this machine, with the relay key, may publish to them (mediamtx_auth);
- large audience: to the bucket beside the stream's own segments, by an Edge with a height.

Two limits hold it back: Settings' own ("At the same time", every room together), and,
while live transcoding of videos is on, that one's too, since both use the same encoder.
"""
import json
import secrets
import subprocess
import threading
import time

from . import live_streaming as live, live_transcode, logger

# height: (picture, sound, most frames a second). The first two add up to about what
# HINTS tells viewers the size takes.
ENCODES = {720: ('2850k', '128k', 60), 480: ('1100k', '96k', 30)}
BITRATES = {720: 3_000_000, 480: 1_200_000}

# How long a size is kept with nobody watching, counted from when it was last asked for
# or watched: long enough for a viewer who asked to arrive, or to reload the page.
IDLE_SECONDS = 20
RESTART_SECONDS = 3
# Runs that end this soon after they start are failures; this many in a row, and the size
# isn't tried again for a while.
SHORT_RUN_SECONDS = 10
MAX_FAILURES = 3
FAILED_SECONDS = 60

LOG_DIR = 'sizes'


def offered(conf, source_height=None):
    """The heights on offer, tallest first: Settings' own, smaller than the stream when its
    height is known."""
    if not conf.get('qualities'):
        return []
    return [h for h in sorted(conf.get('quality_sizes') or [], reverse=True)
            if h in ENCODES and (not source_height or h < source_height)]


def wants_gpu(app):
    """Whether the server is set up to encode on its graphics card, working or not."""
    return bool(app.config.get('TRANSCODE_GPU')) or live_transcode.encoders(app=app)[0]


def encoder(app):
    return 'gpu' if wants_gpu(app) and live_transcode.gpu_works() else 'cpu'


def encode_args(height, enc, key_seconds):
    """ffmpeg's options for one size: a fixed rate, since it is for a connection that
    can't take more, and a keyframe at least every `key_seconds`, where segments start."""
    video, audio, fps = ENCODES[height]
    if enc == 'gpu':
        args = ['-c:v', 'h264_nvenc', '-preset', 'p4', '-tune', 'll', '-forced-idr', '1']
    else:
        args = ['-c:v', 'libx264', '-preset', 'veryfast', '-sc_threshold', '0']
    return ['-map', '0:v:0', '-map', '0:a:0?', '-sn', '-dn',
            '-vf', f'scale=-2:{height}', '-fpsmax', str(fps), '-pix_fmt', 'yuv420p',
            *args, '-profile:v', 'high', '-bf', '0',
            '-b:v', video, '-maxrate', video, '-bufsize', video,
            '-force_key_frames', f'expr:gte(t,n_forced*{key_seconds})',
            '-c:a', 'aac', '-b:a', audio, '-ac', '2']


def direct_command(uid, height, relay_key, enc):
    """The stream, read from MediaMTX and published back to it in one size."""
    return ['ffmpeg', '-hide_banner', '-nostdin', '-loglevel', 'error',
            *(['-hwaccel', 'cuda'] if enc == 'gpu' else []),
            *live.relay_input(uid, relay_key),
            *encode_args(height, enc, 1),
            '-f', 'flv', '-flvflags', 'no_duration_filesize',
            '-rtmp_app', live.SIZES_APP, '-rtmp_playpath', f'{live.size_name(uid, height)}?key={relay_key}',
            f'rtmp://127.0.0.1:{live.RTMP_PORT}']


class Size:
    """One size being made for one room."""

    def __init__(self, height, edge=None):
        self.height = height
        # Bucket delivery: the packager that encodes, uploads and serves it.
        self.edge = edge
        self.proc = None
        self.log = None
        self.enc = None
        self.started_at = None
        self.used_at = time.monotonic()
        self.failures = 0
        self.failed_at = None
        self.ready = False
        self.run_id = f'live-{secrets.token_hex(6)}'

    @property
    def running(self):
        proc = self.edge.proc if self.edge is not None else self.proc
        return proc is not None and proc.poll() is None


class Ladder:
    """The sizes being made for one room."""

    def __init__(self, app, uid, new_edge, pool):
        self.app = app
        self.uid = uid
        # new_edge(height, command) -> an Edge for that size of this room.
        self.new_edge = new_edge
        self.pool = pool
        self.sizes = {}
        self.source_height = None

    def heights(self):
        """The sizes that take a place in the limit: not one given up on for now."""
        return [h for h, s in self.sizes.items() if s.failed_at is None]

    # -- asking for one -------------------------------------------------------

    def ask(self, height, broadcast_id, conf, mode, full):
        """A viewer picked `height`: 'ready', 'starting', 'full', 'failed' or 'off'.
        Asked again every second or so until it is ready."""
        if broadcast_id is None or height not in offered(conf, self.source_height):
            return 'off'
        size = self.sizes.get(height)
        if size is None:
            if full:
                return 'full'
            size = self.sizes[height] = Size(height)
            if mode == 'bucket':
                size.edge = self.new_edge(height, lambda workdir, relay, name: self._edge_command(size, workdir, relay))
            logger.info(f"Live: making {height}p of the stream in room u{self.uid}")
            # Finding out what the graphics card can do takes ffmpeg a moment, the first time.
            self.pool.submit(self._choose_encoder, size)
        size.used_at = time.monotonic()
        if size.failed_at is not None:
            return 'failed'
        return 'ready' if size.ready else 'starting'

    def _choose_encoder(self, size):
        with self.app.app_context():
            size.enc = encoder(self.app)

    def _edge_command(self, size, workdir, relay_key):
        from . import live_edge
        return live_edge.ffmpeg_command(workdir, relay_key, live.stream_name_for(self.uid),
                                        encode=encode_args(size.height, size.enc, live_edge.SEGMENT_SECONDS),
                                        hwaccel=size.enc == 'gpu')

    # -- every tick -----------------------------------------------------------

    def tick(self, broadcast_id, conf, mode, source_ready, source_height=None, sessions=(), ready_paths=()):
        """Called every tick of the live service. `sessions` are MediaMTX's viewers and
        `ready_paths` the size paths it has a stream on, both for low latency only."""
        if source_height:
            self.source_height = source_height
        if broadcast_id is None:
            self.source_height = None
        for height, size in list(self.sizes.items()):
            if (broadcast_id is None or height not in offered(conf, self.source_height)
                    or (size.edge is not None) != (mode == 'bucket')):
                self._stop(size)
                continue
            now = time.monotonic()
            if size.failed_at is not None:
                if now - size.failed_at >= FAILED_SECONDS:
                    self._stop(size)
                continue
            path = live.size_path(self.uid, height)
            watching = size.edge.viewer_count() if size.edge is not None else \
                sum(1 for s in sessions if s.get('path') == path)
            if watching:
                size.used_at = now
            elif now - size.used_at > IDLE_SECONDS:
                logger.info(f"Live: stopped making {height}p in room u{self.uid}: nobody is watching it")
                self._stop(size)
                continue
            if size.enc is None:
                continue
            self._keep_running(size, broadcast_id, source_ready)
            size.ready = size.edge.playlist is not None if size.edge is not None else path in ready_paths

    def _keep_running(self, size, broadcast_id, source_ready):
        was = size.edge.proc if size.edge is not None else size.proc
        ended = was is not None and was.poll() is not None
        if ended:
            live_transcode._unregister(size.run_id)
            if source_ready:
                short = time.monotonic() - size.started_at < SHORT_RUN_SECONDS
                size.failures = size.failures + 1 if short else 0
        if size.failures >= MAX_FAILURES:
            logger.warning(f"Live: giving up on {size.height}p in room u{self.uid} for now: ffmpeg keeps stopping")
            self._stop(size)
            size.failed_at = time.monotonic()
            self.sizes[size.height] = size
            return
        if size.edge is not None:
            size.edge.sync(broadcast_id, True, source_ready)
        else:
            self._sync_direct(size, ended, source_ready)
        proc = size.edge.proc if size.edge is not None else size.proc
        if proc is not None and proc is not was:
            size.started_at = time.monotonic()
            # Counted with the videos being transcoded, for the limit they share.
            live_transcode._register(size.run_id, proc.pid, '')

    def _sync_direct(self, size, ended, source_ready):
        if ended:
            self._log_exit(size)
        if size.proc is not None or not source_ready:
            return
        if size.started_at is not None and time.monotonic() - size.started_at < RESTART_SECONDS:
            return
        from .live_edge import _die_with_parent
        folder = live.live_root(self.app) / LOG_DIR
        folder.mkdir(parents=True, exist_ok=True)
        try:
            size.log = open(folder / f'{live.size_name(self.uid, size.height)}.log', 'w+b')
            size.proc = subprocess.Popen(
                direct_command(self.uid, size.height, live.relay_key(self.app), size.enc), stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL, stderr=size.log, preexec_fn=_die_with_parent)
        except OSError as e:
            size.proc = None
            size.started_at = time.monotonic()
            size.failures += 1
            logger.error(f"Live: could not start ffmpeg for {size.height}p: {e}")

    def _log_exit(self, size):
        code, size.proc = size.proc.returncode, None
        if size.log is None:
            return
        size.log.seek(0)
        tail = size.log.read().decode(errors='replace').strip().splitlines()[-3:]
        size.log.close()
        size.log = None
        if code:
            logger.warning(f"Live: ffmpeg for {size.height}p stopped ({code})" + (f": {' | '.join(tail)}" if tail else ''))

    def _stop(self, size):
        self.sizes.pop(size.height, None)
        size.ready = False
        live_transcode._unregister(size.run_id)
        if size.edge is not None:
            if size.edge.running:
                size.edge.stop()
            return
        proc, size.proc = size.proc, None
        if size.log is not None:
            size.log.close()
            size.log = None
        if proc is not None and proc.poll() is None:
            proc.terminate()
            # Off the tick, which every room shares.
            threading.Thread(target=_reap, args=(proc,), daemon=True).start()

    def stop(self):
        for size in list(self.sizes.values()):
            self._stop(size)


def _reap(proc):
    try:
        proc.wait(timeout=3)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()


def full(app, conf, making):
    """Whether another size is one too many. `making`: how many are made now, in every
    room together."""
    if making >= conf['quality_max']:
        return True
    enc = live_transcode.mode(app)
    return bool(enc) and live_transcode.active_run_count() >= live_transcode.max_streams(enc, app)


def ask_service(uid, height, app=None, timeout=3):
    """Flask's side: have the live service make a size. Its answer (Ladder.ask), or None
    when the service can't be reached."""
    import requests
    try:
        r = requests.get(f'http://127.0.0.1:{live.CHAT_PORT}/size/{live.size_name(uid, height)}',
                         params={'key': live.relay_key(app)}, timeout=timeout)
        r.raise_for_status()
        return json.loads(r.text).get('state')
    except (requests.RequestException, ValueError, AttributeError):
        return None
