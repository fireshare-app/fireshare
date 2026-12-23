"""Large-audience delivery: the stream played from the S3 bucket.

With Settings > Live streaming > Delivery on "Large audience", the live service
(live_service.py) runs ffmpeg beside MediaMTX. ffmpeg reads the stream once, over
RTMP on loopback, and cuts it into 2-second fMP4 segments without re-encoding; the
service uploads each segment once to the bucket. Viewers fetch

- the playlist from Fireshare: nginx /_edge/u<id>/ -> the live service, which
  checks their ticket, counts them, and answers from memory;
- the segments from the bucket, with links signed once per segment and shared by
  every viewer.

So this server sends each viewer only the playlist, a few hundred bytes every two
seconds, and the bucket carries the video: how many can watch no longer depends
on this server's upload. It costs latency (about 8-12 s rather than 1-3 s), and
the bucket must let the site's pages read from it (CORS), since the player fetches
the segments with script.

Segments stay in the bucket only while someone might fetch them: a minute after
they leave the playlist they are deleted, and whatever a broadcast left is deleted
when it ends, when delivery is switched back, or when this service starts.

Each room that is live has an Edge of its own, with its own ffmpeg.
"""
import asyncio
import ctypes
import math
import shutil
import signal
import sys
import subprocess
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from urllib.parse import parse_qs

from . import logger, live_streaming as live, remote_storage

SEGMENT_SECONDS = 2
# Segments in the playlist. hls.js starts three back from the newest.
WINDOW = 6
# Before there are this many, the playlist isn't served yet: the player would
# start at the first and fall behind at once.
MIN_SEGMENTS = 3
# Segments ffmpeg keeps on disk, so a slow upload doesn't lose one.
LOCAL_LIST = 15
# How long a segment stays in the bucket after it leaves the playlist, for players
# a little behind.
RETIRE_AFTER = 60
SEGMENT_URL_TTL = 15 * 60
INIT_URL_TTL = 2 * 3600
# A viewer counts as watching while their player fetched the playlist this recently.
VIEWER_SEEN_SECONDS = 15
RESTART_SECONDS = 3
PUMP_SECONDS = 0.4

EDGE_DIR = 'edge'
KEY_DIR = 'live-edge'
INIT_FILE = 'init.mp4'
LOCAL_PLAYLIST = 'local.m3u8'
CONTENT_TYPES = {'.mp4': 'video/mp4', '.m4s': 'video/iso.segment'}


def key_root(app):
    prefix = (app.config.get('S3_PREFIX') or '').strip('/')
    return f'{prefix}/{KEY_DIR}' if prefix else KEY_DIR


def ffmpeg_command(workdir, relay_key, stream_name, encode=None, hwaccel=False):
    """ffmpeg reading a stream from MediaMTX (allowed on loopback with the relay
    key, api/live_stream.py mediamtx_auth) into fMP4 HLS in `workdir`, as it is, or with
    `encode`, the options that make a smaller size of it (live_ladder.py)."""
    return [
        'ffmpeg', '-hide_banner', '-nostdin', '-loglevel', 'error',
        *(['-hwaccel', 'cuda'] if hwaccel else []),
        '-rtmp_app', live.RTMP_APP, '-rtmp_playpath', f'{stream_name}?key={relay_key}',
        '-rtmp_live', 'live', '-i', f'rtmp://127.0.0.1:{live.RTMP_PORT}',
        *(encode or ['-map', '0:v?', '-map', '0:a?', '-c', 'copy']),
        '-f', 'hls', '-hls_time', str(SEGMENT_SECONDS), '-hls_list_size', str(LOCAL_LIST),
        '-hls_flags', 'independent_segments+delete_segments+temp_file',
        '-hls_segment_type', 'fmp4', '-hls_fmp4_init_filename', INIT_FILE,
        '-hls_segment_filename', str(workdir / 'seg_%06d.m4s'),
        str(workdir / LOCAL_PLAYLIST),
    ]


def _die_with_parent():
    """In the child, before exec: on Linux, end ffmpeg when the live service
    ends, however it ends, so a restarted service doesn't find one still reading."""
    if sys.platform.startswith('linux'):
        try:
            ctypes.CDLL('libc.so.6', use_errno=True).prctl(1, signal.SIGTERM)  # PR_SET_PDEATHSIG
        except OSError:
            pass


def parse_local_playlist(text):
    """[(segment file name, duration)] from ffmpeg's playlist, oldest first."""
    out = []
    duration = None
    for line in text.splitlines():
        line = line.strip()
        if line.startswith('#EXTINF:'):
            try:
                duration = float(line[8:].split(',', 1)[0])
            except ValueError:
                duration = None
        elif line and not line.startswith('#'):
            if duration is not None and '/' not in line:
                out.append((line, duration))
            duration = None
    return out


class Segment:
    __slots__ = ('seq', 'gen', 'key', 'url', 'duration', 'began')

    def __init__(self, seq, gen, key, url, duration, began=None):
        self.seq = seq
        self.gen = gen
        self.key = key
        self.url = url
        self.duration = duration
        # When its first frame was streamed, in seconds since the epoch.
        self.began = began


def new_pool():
    """The threads every room's uploads and deletes share."""
    return ThreadPoolExecutor(max_workers=4, thread_name_prefix='live-edge')


def sweep(app):
    """Delete what an earlier run left: local work folders, and every object under
    the bucket's live-edge/ folder. Called before anything starts."""
    shutil.rmtree(live.live_root(app) / EDGE_DIR, ignore_errors=True)
    if not remote_storage.enabled(app):
        return
    try:
        client = remote_storage._client(app=app)
        bucket = app.config['S3_BUCKET']
        keys = []
        for page in client.get_paginator('list_objects_v2').paginate(
                Bucket=bucket, Prefix=key_root(app) + '/'):
            keys.extend(o['Key'] for o in page.get('Contents') or [])
        if keys:
            failed = remote_storage.delete_keys(keys, app=app)
            logger.info(f"Live: deleted {len(keys) - len(failed)} leftover live segment(s) from the bucket")
    except Exception as e:
        logger.warning(f"Live: could not tidy live segments in the bucket: {e}")


class Edge:
    """The packager and the playlist for one room, one broadcast at a time.

    A `gen` is one run of ffmpeg: OBS reconnecting starts a new one, with its own
    init segment, and the playlist marks the join with a discontinuity.

    With `main`, the room's own Edge, this one delivers a smaller size of the same
    stream: `height`, made by `command(workdir, relay_key, stream_name)`. Its viewers
    are counted by the main one too, once each whichever size they watch.
    """

    def __init__(self, app, uid, pool=None, main=None, height=None, command=ffmpeg_command):
        self.app = app
        self.uid = uid
        self.main = main
        self.height = height
        self.command = command
        self.pool = pool or new_pool()
        self.broadcast_id = None
        self.proc = None
        self.proc_log = None
        self.started_proc_at = 0.0
        self.workdir = None
        self.gen = 0
        self._reset_stream()
        self.retired = deque()
        self.last_retire = 0.0
        self.viewers = {}
        self.seen = set()
        self.new_views = 0

    def _reset_stream(self):
        self.uploaded = set()
        self.inits = {}
        self.segments = deque()
        self.seq = 0
        self.disc_seq = 0
        self.target = SEGMENT_SECONDS
        self.keys = set()
        self.playlist = None

    @property
    def name(self):
        """What this broadcast's folders, here and in the bucket, are called."""
        return f'{self.broadcast_id}p{self.height}' if self.height else self.broadcast_id

    @property
    def running(self):
        return self.broadcast_id is not None

    # -- start and stop -----------------------------------------------------

    def sync(self, broadcast_id, wanted, ready):
        """Called every tick of the live service. `wanted`: delivery is on
        "Large audience" and the bucket is set up; `ready`: OBS is sending."""
        if not wanted or broadcast_id is None:
            if self.running:
                self.stop()
            return
        if self.broadcast_id != broadcast_id:
            if self.running:
                self.stop()
            self.broadcast_id = broadcast_id
            self.gen = 0
            self._reset_stream()
            logger.info(f"Live: delivering broadcast {self.name} from the S3 bucket")
        if not ready:
            # OBS dropped: ffmpeg ends with it, and a new run starts when it's back.
            return
        if self.proc is None or self.proc.poll() is not None:
            if self.proc is not None:
                self._log_exit()
            if time.monotonic() - self.started_proc_at >= RESTART_SECONDS:
                self._start_proc()

    def _start_proc(self):
        root = live.live_root(self.app) / EDGE_DIR
        for old in root.glob(f'{self.name}-*') if root.is_dir() else []:
            shutil.rmtree(old, ignore_errors=True)
        self.gen += 1
        self.workdir = root / f'{self.name}-{self.gen}'
        self.workdir.mkdir(parents=True, exist_ok=True)
        self.uploaded = set()
        relay = live.relay_key(self.app)
        self.started_proc_at = time.monotonic()
        try:
            self.proc_log = open(self.workdir / 'ffmpeg.log', 'wb')
            self.proc = subprocess.Popen(
                self.command(self.workdir, relay, live.stream_name_for(self.uid)), stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL, stderr=self.proc_log, preexec_fn=_die_with_parent)
        except OSError as e:
            self.proc = None
            logger.error(f"Live: could not start ffmpeg for bucket delivery: {e}")

    def _log_exit(self):
        code = self.proc.returncode
        self.proc = None
        if self.proc_log is not None:
            self.proc_log.close()
            self.proc_log = None
        if code not in (0, None) and self.workdir is not None:
            try:
                tail = (self.workdir / 'ffmpeg.log').read_text(errors='replace').strip().splitlines()[-3:]
            except OSError:
                tail = []
            logger.warning(f"Live: ffmpeg for bucket delivery stopped ({code})"
                           + (f": {' | '.join(tail)}" if tail else ''))

    def stop(self):
        """Stop ffmpeg and delete everything this broadcast put in the bucket."""
        name = self.name
        if self.proc is not None and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        if self.proc_log is not None:
            self.proc_log.close()
            self.proc_log = None
        self.proc = None
        keys = list(self.keys | {k for _, k in self.retired})
        self.retired.clear()
        self.broadcast_id = None
        self.workdir = None
        self._reset_stream()
        self.viewers.clear()
        self.seen.clear()
        self.new_views = 0
        root = live.live_root(self.app) / EDGE_DIR
        if name and root.is_dir():
            for old in root.glob(f'{name}-*'):
                shutil.rmtree(old, ignore_errors=True)
        if keys:
            self.pool.submit(self._delete, keys)
        logger.info(f"Live: bucket delivery of broadcast {name} stopped")

    # -- uploading ----------------------------------------------------------

    def _put(self, path, key):
        content_type = CONTENT_TYPES.get(path.suffix, 'application/octet-stream')
        with open(path, 'rb') as f:
            remote_storage._client(app=self.app).put_object(
                Bucket=self.app.config['S3_BUCKET'], Key=key, Body=f.read(),
                ContentType=content_type, CacheControl='private, max-age=600')

    def _delete(self, keys):
        failed = remote_storage.delete_keys(keys, app=self.app)
        if failed:
            logger.warning(f"Live: {len(failed)} live segment(s) left in the bucket; removed at the next start")

    def _presign(self, key, ttl):
        return remote_storage.presigned_url(key, app=self.app, ttl=ttl)

    def _local_segments(self):
        if self.workdir is None:
            return []
        try:
            text = (self.workdir / LOCAL_PLAYLIST).read_text()
        except OSError:
            return []
        return parse_local_playlist(text)

    async def pump(self):
        """Upload the segments ffmpeg finished since the last look, in order."""
        if not self.running:
            return
        loop = asyncio.get_running_loop()
        for name, duration in self._local_segments():
            if name in self.uploaded:
                continue
            bid, gen, workdir = self.broadcast_id, self.gen, self.workdir
            base = f'{key_root(self.app)}/{self.name}/{gen}'
            try:
                # ffmpeg closes a segment as its last frame arrives.
                began = (workdir / name).stat().st_mtime - duration
            except OSError:
                began = None
            try:
                if gen not in self.inits:
                    key = f'{base}/{INIT_FILE}'
                    await loop.run_in_executor(self.pool, self._put, workdir / INIT_FILE, key)
                    if (bid, gen) != (self.broadcast_id, self.gen):
                        self.pool.submit(self._delete, [key])
                        return
                    self.keys.add(key)
                    self.inits[gen] = {'key': key, 'url': self._presign(key, INIT_URL_TTL),
                                       'at': time.monotonic()}
                key = f'{base}/{name}'
                await loop.run_in_executor(self.pool, self._put, workdir / name, key)
            except FileNotFoundError:
                # ffmpeg already dropped it: the uploads are too slow to keep up.
                logger.warning(f"Live: segment {name} was gone before it reached the bucket")
                self.uploaded.add(name)
                continue
            except Exception as e:
                logger.warning(f"Live: uploading a live segment failed, retrying: {e}")
                return
            if (bid, gen) != (self.broadcast_id, self.gen):
                self.pool.submit(self._delete, [key])
                return
            self.uploaded.add(name)
            self.keys.add(key)
            self.add_segment(gen, key, self._presign(key, SEGMENT_URL_TTL), duration, began)
        self._retire()

    def add_segment(self, gen, key, url, duration, began=None):
        self.segments.append(Segment(self.seq, gen, key, url, duration, began))
        self.seq += 1
        self.target = max(self.target, math.ceil(duration))
        while len(self.segments) > WINDOW:
            old = self.segments.popleft()
            if self.segments[0].gen != old.gen:
                # The discontinuity in front of the new first segment left too.
                self.disc_seq += 1
            self.retired.append((time.monotonic(), old.key))
        self._build()

    def _retire(self):
        now = time.monotonic()
        if now - self.last_retire < 5:
            return
        self.last_retire = now
        due = []
        while self.retired and now - self.retired[0][0] >= RETIRE_AFTER:
            due.append(self.retired.popleft()[1])
        if due:
            self.keys.difference_update(due)
            self.pool.submit(self._delete, due)

    # -- the playlist ---------------------------------------------------------

    def _init_url(self, gen):
        init = self.inits[gen]
        if time.monotonic() - init['at'] > INIT_URL_TTL / 2:
            init['url'] = self._presign(init['key'], INIT_URL_TTL)
            init['at'] = time.monotonic()
        return init['url']

    def _build(self):
        if len(self.segments) < MIN_SEGMENTS:
            self.playlist = None
            return
        lines = [
            '#EXTM3U',
            '#EXT-X-VERSION:7',
            f'#EXT-X-TARGETDURATION:{self.target}',
            f'#EXT-X-MEDIA-SEQUENCE:{self.segments[0].seq}',
            f'#EXT-X-DISCONTINUITY-SEQUENCE:{self.disc_seq}',
            '#EXT-X-INDEPENDENT-SEGMENTS',
        ]
        prev = None
        for s in self.segments:
            if prev is None or s.gen != prev.gen:
                if prev is not None:
                    lines.append('#EXT-X-DISCONTINUITY')
                lines.append(f'#EXT-X-MAP:URI="{self._init_url(s.gen)}"')
            if s.began is not None:
                # The time of the frame on screen, which a viewer's clip is counted from.
                at = datetime.fromtimestamp(s.began, timezone.utc).isoformat(timespec='milliseconds')
                lines.append(f"#EXT-X-PROGRAM-DATE-TIME:{at.replace('+00:00', 'Z')}")
            lines.append(f'#EXTINF:{s.duration:.3f},')
            lines.append(s.url)
            prev = s
        self.playlist = '\n'.join(lines) + '\n'

    def serve(self, query, version):
        """(status, body) for a viewer's playlist request. `version` is the room's
        current ticket_version, which the live service keeps up to date."""
        ticket = (parse_qs(query or '').get('ticket') or [''])[0]
        data = live.read_viewer_ticket(ticket, self.uid, version, self.app) if ticket else None
        if data is None:
            return 403, 'Forbidden\n'
        if self.playlist is None:
            return 404, 'Not live yet\n'
        viewer = data.get('n') or ticket
        room = self.main or self
        if viewer not in room.seen:
            room.seen.add(viewer)
            room.new_views += 1
        room.viewers[viewer] = self.viewers[viewer] = time.monotonic()
        return 200, self.playlist

    def viewer_count(self):
        cutoff = time.monotonic() - VIEWER_SEEN_SECONDS
        for k in [k for k, t in self.viewers.items() if t < cutoff]:
            del self.viewers[k]
        return len(self.viewers)

    def take_new_views(self):
        n, self.new_views = self.new_views, 0
        return n
