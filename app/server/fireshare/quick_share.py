"""Quick Share: videos and images people upload without an account, each with a short link.

They are not part of the library. Each has a row (QuickShare) and a folder of its own
under <processed>/quick_share, and no scan, listing, search or feed ever sees one. Only
administrators can list them.

The folder. It is made when it is missing, with a marker file in it (MARKER). A row whose
file is gone is removed by the next sweep, but only when the marker is older than the row:
in a folder that was only just made again, nothing is there yet, and that is also what a
drive that failed to mount looks like. Those rows go after GRACE.

Limits. Uploads are counted by address, in the database, so every web worker sees the same
count. What each upload sends is counted from the log nginx keeps of just these files
(collect_traffic): nginx sends them, so nothing else knows how much of one a viewer took.
A transfer is logged when it ends, so a limit is passed by whatever was under way.

The bucket. With `storage` set to "s3" and S3 storage set up, an upload is made ready here
like any other, then goes on the list of files to move (remote_storage.queue) and is gone
from this disk about a minute later. Only its poster stays. Until then, and while the bucket
can't be reached, it is served from here. After that a browser is redirected to the bucket,
so nginx doesn't see what is sent: each time a file is opened from its start counts as all
of it (count_opened).
"""
import fcntl
import hashlib
import hmac
import ipaddress
import os
import re
import secrets
import shutil
import tempfile
import threading
import time
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path

from flask import current_app

from . import db, logger, util
from .constants import DEFAULT_CONFIG, SUPPORTED_FILE_TYPES

SECTION = 'quick_share'
FOLDER = 'quick_share'
MARKER = '.fireshare-quick-share'
STAGING = 'upload.part'

# Without the characters that are easy to mistake for one another (0 O, 1 l I).
CODE_ALPHABET = 'ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789'
CODE_LENGTH = 6
CODE_RE = re.compile(r'^[A-Za-z0-9]{4,12}$')
FOLDER_RE = re.compile(r'^[0-9a-f]{32}$')

# An upload nothing has arrived for in this long was given up on.
ABANDONED = timedelta(minutes=30)
GRACE = timedelta(hours=24)
# The largest image it opens, in pixels. A few hundred KB can hold a picture that takes
# gigabytes of memory to open.
MAX_IMAGE_PIXELS = 50_000_000
# How long after an address opened a bucket's file its jumps in it are part of that opening.
OPENED_SECONDS = 60 * 60
_OPENED_DIR = Path(tempfile.gettempdir()) / 'fireshare-quick-opened'

# How often the log is read, at most, by any one worker.
COLLECT_SECONDS = 10

VIDEO_TYPES = {ext: 'video/webm' if ext == 'webm' else 'video/mp4' for ext in SUPPORTED_FILE_TYPES}
IMAGE_FORMATS = {'JPEG': 'jpg', 'PNG': 'png', 'WEBP': 'webp', 'GIF': 'gif', 'AVIF': 'avif'}
MIME = {**VIDEO_TYPES, 'jpg': 'image/jpeg', 'png': 'image/png',
        'webp': 'image/webp', 'gif': 'image/gif', 'avif': 'image/avif'}

# Everyone who opens the upload box gets it.
EMBED_CSS_MAX = 20000

MB = 1024 ** 2
GB = 1024 ** 3


class Refused(Exception):
    """Why an upload isn't taken: a code the page knows, and a sentence for anyone else."""
    def __init__(self, code, message, status=400, **extra):
        super().__init__(message)
        self.code, self.message, self.status, self.extra = code, message, status, extra

    def json(self):
        return {'code': self.code, 'error': self.message, **self.extra}


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------

def _number(value, default, kind=float):
    try:
        value = kind(value)
    except (TypeError, ValueError, OverflowError):
        return default
    return value if 0 <= value < float('inf') else default


SITE_RE = re.compile(r'^(https?)://((?:\*\.)?[a-z0-9-]+(?:\.[a-z0-9-]+)*)(:[0-9]{1,5})?$')


def site(text):
    """A site as browsers name one in frame-ancestors: scheme and host, without a page.
    None for anything else, "*" too: approving a site means naming it."""
    text = str(text).strip().lower()
    if '://' not in text:
        text = f'https://{text}'
    match = SITE_RE.match('/'.join(text.split('/')[:3]))
    return match.group(0) if match else None


def frame_policy(path, chosen):
    """Which sites may show a Quick Share page inside theirs. Only the upload box is for
    others, and only the approved ones."""
    sites = chosen['embed_sites'] if path == 'embed' else []
    return ' '.join(['frame-ancestors', "'self'", *sites])


def clean(raw):
    """The quick_share section with every key there and usable, whatever was saved."""
    defaults = DEFAULT_CONFIG[SECTION]
    raw = raw if isinstance(raw, dict) else {}
    out = {**defaults, **{k: raw[k] for k in defaults if k in raw}}
    out['enabled'] = out['enabled'] is True
    out['only'] = out['only'] is True
    out['show_login'] = out['show_login'] is not False
    out['embed_only'] = out['embed_only'] is True
    if out['accept'] not in ('both', 'videos', 'images'):
        out['accept'] = defaults['accept']
    if out['storage'] not in ('local', 's3'):
        out['storage'] = defaults['storage']
    for key in ('max_minutes', 'expire_days', 'uploads_per_hour'):
        out[key] = min(_number(out[key], defaults[key], int), 100000)
    out['max_size_mb'] = max(1, _number(out['max_size_mb'], defaults['max_size_mb'], int))
    for key in ('storage_gb', 'daily_gb', 'monthly_gb'):
        out[key] = _number(out[key], defaults[key])
    listed = out['embed_sites'] if isinstance(out['embed_sites'], list) else []
    out['embed_sites'] = list(dict.fromkeys(filter(None, map(site, listed))))
    out['embed_css'] = out['embed_css'].strip()[:EMBED_CSS_MAX] if isinstance(out['embed_css'], str) else ''
    return out


def settings(config=None):
    if config is None:
        from .api.helpers import load_config
        try:
            config = load_config()
        except (OSError, ValueError):
            # Unreadable for a moment: off, rather than open with limits nobody chose.
            return {**DEFAULT_CONFIG[SECTION], 'enabled': False}
    return clean(config.get(SECTION) if isinstance(config, dict) else None)


def only(config):
    """Whether signed-out visitors get nothing but Quick Share, by this config."""
    chosen = settings(config)
    return chosen['enabled'] and chosen['only']


def elsewhere(chosen):
    """For the pages, when only the box on approved sites takes uploads: that it does, and
    the site to send people to. The first one named in full, or None."""
    if not chosen['embed_only']:
        return {}
    return {'embed_only': True, 'upload_site': next((s for s in chosen['embed_sites'] if '*' not in s), None)}


def max_bytes(chosen):
    """The largest file it takes: its own limit, or MAX_UPLOAD_SIZE_GB when that is less."""
    from . import upload_limits
    return min(chosen['max_size_mb'] * MB, upload_limits.max_bytes() or float('inf'))


# ---------------------------------------------------------------------------
# The folder
# ---------------------------------------------------------------------------

def root():
    return Path(current_app.config['PATHS']['processed']) / FOLDER


def ensure_root():
    """The folder, made again if it is missing."""
    folder = root()
    marker = folder / MARKER
    if not marker.is_file():
        folder.mkdir(parents=True, exist_ok=True)
        marker.write_text('Quick Share keeps its uploads here. Fireshare manages this folder.\n')
    return folder


def folder_of(share):
    return root() / share.folder


def media_path(share):
    return folder_of(share) / f'media.{share.extension}'


def poster_name(share):
    return 'poster.jpg' if share.kind == 'video' else 'poster.webp'


def poster_path(share):
    return folder_of(share) / poster_name(share)


def in_bucket(chosen):
    """Whether finished uploads go to the S3 bucket, by these settings."""
    from . import remote_storage
    return chosen['storage'] == 's3' and remote_storage.enabled()


def bucket_copy(share):
    """Its file's RemoteObject, or None while the file is only on this disk."""
    from . import remote_storage
    return remote_storage.rows_for('quick', share.folder).get('media')


def used_bytes():
    """What quick shares take up, counting what those still uploading said they would."""
    from .models import QuickShare
    return int(db.session.query(db.func.coalesce(db.func.sum(QuickShare.size), 0)).scalar() or 0)


# ---------------------------------------------------------------------------
# Who
# ---------------------------------------------------------------------------

def address():
    """The visitor's address, as limits and blocks count it. For IPv6 the /64: one
    connection is given that many, and could use a new one for each upload."""
    from .ip_whitelist import get_client_ip
    raw = get_client_ip()
    try:
        ip = ipaddress.ip_address(raw)
    except ValueError:
        return raw[:64]
    ip = getattr(ip, 'ipv4_mapped', None) or ip
    return str(ipaddress.ip_network(f'{ip}/64', strict=False)) if ip.version == 6 else str(ip)


def hash_key(key):
    return hashlib.sha256(str(key or '').encode()).hexdigest()


def holds_key(share, key):
    """Whether this is the key the uploader was given."""
    return bool(key) and hmac.compare_digest(share.key_hash, hash_key(key))


def is_blocked(ip):
    from .models import QuickShareBlock
    return db.session.get(QuickShareBlock, ip) is not None


def wait_minutes(ip, chosen):
    """How long until this address may upload again, or 0 when it may now."""
    from .models import QuickShareUpload as U
    limit = chosen['uploads_per_hour']
    if not limit:
        return 0
    since = datetime.utcnow() - timedelta(hours=1)
    times = [t for t, in db.session.query(U.created_at).filter(U.ip == ip, U.created_at > since)
             .order_by(U.created_at.desc()).limit(limit)]
    if len(times) < limit:
        return 0
    left = (times[-1] - since).total_seconds()
    return max(1, int(-(-left // 60)))


# ---------------------------------------------------------------------------
# Uploading
# ---------------------------------------------------------------------------

def _kind_of(extension, chosen):
    from .util import SUPPORTED_IMAGE_EXTENSIONS
    if extension in VIDEO_TYPES and chosen['accept'] != 'images':
        return 'video'
    if f'.{extension}' in SUPPORTED_IMAGE_EXTENSIONS and chosen['accept'] != 'videos':
        return 'image'
    takes = {'both': 'videos (MP4, MOV, WebM) and images', 'videos': 'videos: MP4, MOV or WebM',
             'images': 'images'}[chosen['accept']]
    raise Refused('type', f'This server takes {takes}.', 415)


def check_open(ip, chosen, unlimited=False):
    """Refused when this address can't start any upload now."""
    if not chosen['enabled']:
        raise Refused('off', 'Quick Share is turned off.', 403)
    if is_blocked(ip):
        raise Refused('blocked', 'You can’t upload to this server.', 403)
    if not unlimited:
        minutes = wait_minutes(ip, chosen)
        if minutes:
            raise Refused('limit', f'That’s the limit for now. Try again in {minutes} minutes.', 429, minutes=minutes)
    if chosen['storage_gb'] and used_bytes() >= chosen['storage_gb'] * GB:
        raise Refused('full', 'Quick Share is out of space. Try again later.', 507)


def clean_name(text):
    """A title as it may be kept, or '' when nothing is left of it."""
    return re.sub(r'[\x00-\x1f\x7f]', '', str(text or '')).strip()[:150].strip()


def rename(share, text):
    from .models import QuickShare
    name = clean_name(text)
    if not name:
        raise Refused('name', 'Give it a title.')
    # Only the title, whatever else is being written to its row while it uploads.
    QuickShare.query.filter_by(id=share.id).update({'name': name})
    db.session.commit()
    return share


def summary(share):
    """The line under its title on a card in another app."""
    if share.status != 'ready':
        doing = 'processed' if share.status == 'processing' else 'uploaded'
        return f'This {share.kind} is still being {doing}. It opens here when it’s ready.'
    stopped = paused(share)
    if stopped:
        return f'This {share.kind} has reached its limit for now. It’s back {"tomorrow" if stopped == "day" else "next month"}.'
    about = [share.kind.capitalize()]
    if share.duration:
        minutes, seconds = divmod(round(share.duration), 60)
        hours, minutes = divmod(minutes, 60)
        about.append(f'{hours}:{minutes:02}:{seconds:02}' if hours else f'{minutes}:{seconds:02}')
    if share.expires_at:
        about.append(f'Available until {share.expires_at:%B} {share.expires_at.day}, {share.expires_at.year}')
    return ' · '.join(about)


def begin(filename, size, ip, unlimited=False, embedded=False):
    """Take a new upload: (its row, the key that can delete it). Raises Refused. `embedded` is
    whether it comes from the box on another site, by the page's own word: embed_only decides
    where people upload, and isn't a lock."""
    from . import storage_usage, upload_limits
    from .models import QuickShare, QuickShareUpload
    chosen = settings()
    if chosen['enabled'] and chosen['embed_only'] and not embedded:
        raise Refused('elsewhere', 'Uploads are made on another site.', 403)
    filename = str(filename or '').replace('\\', '/').rsplit('/', 1)[-1]
    stem, _, extension = filename.rpartition('.')
    if isinstance(size, bool) or not isinstance(size, int) or size <= 0:
        raise Refused('empty', 'This file is empty.')
    # One at a time, or two that arrive together would both see the last place free.
    with util.data_file_lock('quick-share'):
        remove_abandoned()
        check_open(ip, chosen, unlimited)
        kind = _kind_of(extension.lower(), chosen)
        largest = max_bytes(chosen)
        if size > largest:
            raise Refused('size', f'This file is too large. The largest this server takes is {int(largest // MB)} MB.', 413)
        if chosen['storage_gb'] and used_bytes() + size > chosen['storage_gb'] * GB:
            raise Refused('full', 'Quick Share is out of space. Try again later.', 507)
        # Twice its size: the finished file is written beside the one that arrived.
        if upload_limits.check_disk(size * 2, root()) or storage_usage.check_room(size):
            raise Refused('full', 'This server is out of space. Try again later.', 507)
        key = secrets.token_urlsafe(24)
        name = clean_name(stem) or 'Untitled'
        now = datetime.utcnow()
        share = QuickShare(code=_new_code(), folder=secrets.token_hex(16), key_hash=hash_key(key), kind=kind,
                           status='uploading', name=name, extension=extension.lower(), size=size, ip=ip,
                           created_at=now, active_at=now, views=0, sent_total=0, sent_today=0)
        ensure_root()
        folder_of(share).mkdir()
        (folder_of(share) / STAGING).touch()
        db.session.add(share)
        db.session.add(QuickShareUpload(ip=ip, created_at=now))
        db.session.commit()
    return share, key


def _new_code():
    from .models import QuickShare
    while True:
        code = ''.join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LENGTH))
        if not db.session.query(QuickShare.id).filter_by(code=code).first():
            return code


def _hold(f, how):
    try:
        fcntl.flock(f, how | fcntl.LOCK_NB)
    except BlockingIOError:
        raise Refused('busy', 'A part is still arriving. Try again in a moment.', 409)


def write_part(share, offset, stream):
    """Add the next part. Returns how much has arrived. A part sent again after its answer
    was lost writes over itself; one that would leave a gap is refused, with where to
    carry on from."""
    if share.status != 'uploading':
        raise Refused('state', 'This upload is already finished.', 409)
    path = folder_of(share) / STAGING
    try:
        with open(path, 'r+b') as f:
            # Held while writing, so finish() never checks a file that can still change.
            _hold(f, fcntl.LOCK_SH)
            db.session.refresh(share)
            if share.status != 'uploading':
                raise Refused('state', 'This upload is already finished.', 409)
            there = os.fstat(f.fileno()).st_size
            if offset < 0 or offset > there:
                raise Refused('offset', 'A part is missing.', 409, received=there)
            f.seek(offset)
            while chunk := stream.read(MB):
                if f.tell() + len(chunk) > share.size:
                    raise Refused('size', 'This file is larger than it said it was.', 413)
                f.write(chunk)
            received = max(there, f.tell())
    except FileNotFoundError:
        raise Refused('gone', 'This upload was removed.', 404)
    share.active_at = datetime.utcnow()
    db.session.commit()
    return received


def finish(share):
    """Check what arrived and make it ready to open. Raises Refused, and then the upload is
    gone: nothing that failed a check stays on disk."""
    from .models import QuickShare
    staging = folder_of(share) / STAGING
    try:
        with open(staging, 'rb') as f:
            # No part may be on its way in. One that comes later finds the status changed.
            _hold(f, fcntl.LOCK_EX)
            there = os.fstat(f.fileno()).st_size
            if there != share.size:
                raise Refused('offset', 'A part is missing.', 409, received=there)
            # Only one request gets to do this.
            mine = QuickShare.query.filter_by(id=share.id, status='uploading').update({'status': 'processing'})
            db.session.commit()
    except FileNotFoundError:
        raise Refused('gone', 'This upload was removed.', 404)
    if not mine:
        raise Refused('state', 'This upload is already finished.', 409)
    chosen = settings()
    try:
        made = (_finish_video if share.kind == 'video' else _finish_image)(share, staging, chosen)
    except Refused:
        remove([share])
        raise
    except Exception:
        logger.exception(f'Quick Share could not process {share.code}')
        remove([share])
        raise Refused('unreadable', f'This {share.kind} couldn’t be read.', 422)
    now = datetime.utcnow()
    made.update(status='ready', active_at=now, size=util_size(folder_of(share)),
                expires_at=now + timedelta(days=chosen['expire_days']) if chosen['expire_days'] else None)
    # Deleted while it was being made: there is no row to update, and nothing may stay.
    kept = QuickShare.query.filter_by(id=share.id).update(made)
    db.session.commit()
    if not kept:
        shutil.rmtree(folder_of(share), ignore_errors=True)
        raise Refused('gone', 'This upload was removed.', 404)
    if in_bucket(chosen):
        from . import remote_storage
        remote_storage.queue('quick', share.folder, now=True)
        remote_storage.wake()
    return share


def util_size(folder):
    from .storage_usage import folder_size
    return folder_size(folder)


def _finish_video(share, staging, chosen):
    """Check that it is a video and how long it is, and take its poster. All that is done to
    the file is moving its index to the front, so it plays before it is fully downloaded."""
    from . import upload_limits
    # What it may be opened as. A playlist named .mp4 would lead to other files on this server.
    formats = 'matroska' if share.extension == 'webm' else 'mov'
    out = media_path(share)
    staging.rename(out)
    streams = util.get_media_info(out, formats=formats) or []
    video = next((s for s in streams if s.get('codec_type') == 'video'), None)
    duration = util.get_video_duration(out, formats=formats) if video else None
    if not duration:
        raise Refused('unreadable', 'This video couldn’t be read. It may be damaged, or not a video.', 422)
    width, height = video.get('width'), video.get('height')
    if upload_limits.check_resolution(width, height):
        raise Refused('resolution', 'This video’s picture is larger than this server takes.', 413)
    if chosen['max_minutes'] and duration > chosen['max_minutes'] * 60 + 1:
        raise Refused('length', f'This video is too long. The longest this server takes is {chosen["max_minutes"]} minutes.', 413)
    if current_app.config.get('FASTSTART_UPLOADS'):
        util.faststart_in_place(out, formats=formats)
    util.create_poster(out, poster_path(share), min(1, duration / 2), formats=formats)
    size = util.get_media_info(poster_path(share)) if poster_path(share).is_file() else None
    if size:
        # As it is shown: a phone's upright video is stored on its side.
        width, height = size[0].get('width') or width, size[0].get('height') or height
    return {'duration': duration, 'width': width, 'height': height}


def _finish_image(share, staging, chosen):
    """Served as it came. Only its name follows what it really is."""
    from PIL import Image, ImageOps
    too_large = Refused('resolution', 'This image’s picture is larger than this server takes. '
                                      f'The largest is {MAX_IMAGE_PIXELS // 1_000_000} megapixels.', 413)
    try:
        # One at a time, in every worker: each can take a few hundred MB while it is open.
        with util.data_file_lock('quick-share-image'), Image.open(staging, formats=list(IMAGE_FORMATS)) as img:
            extension = IMAGE_FORMATS[img.format]
            # Known before any of the picture is decoded.
            width, height = img.size
            if width * height > MAX_IMAGE_PIXELS:
                raise too_large
            img.load()
            # A phone's upright photo is stored on its side: measured and previewed as shown.
            # Changed in place where it can be, as every copy is as big as the picture.
            ImageOps.exif_transpose(img, in_place=True)
            width, height = img.size
            mode = 'RGBA' if img.mode in ('RGBA', 'LA', 'P') else 'RGB'
            preview = img if img.mode == mode else img.convert(mode)
            preview.thumbnail((1280, 4096))
            preview.save(poster_path(share), 'WEBP', quality=80)
    except Refused:
        raise
    except Image.DecompressionBombError:
        raise too_large
    except Exception as e:
        logger.warning(f'Quick Share could not read the image {share.code}: {e}')
        raise Refused('unreadable', 'This image couldn’t be read. It may be damaged, or not an image.', 422)
    staging.rename(folder_of(share) / f'media.{extension}')
    return {'extension': extension, 'width': width, 'height': height}


# ---------------------------------------------------------------------------
# Opening
# ---------------------------------------------------------------------------

def find(code):
    """The quick share with this code, or None when there is none, it has expired or its
    file is gone."""
    from .models import QuickShare
    if not CODE_RE.match(code or ''):
        return None
    share = QuickShare.query.filter_by(code=code).first()
    if share is None or (share.expires_at and share.expires_at <= datetime.utcnow()):
        return None
    if share.status == 'ready' and not media_path(share).is_file() and bucket_copy(share) is None:
        return None
    return share


def _day():
    return datetime.utcnow().strftime('%Y-%m-%d')


def paused(share, chosen=None):
    """Which bandwidth limit stops this from being sent now: 'day', 'month' or None."""
    from .models import QuickShareTraffic
    chosen = chosen or settings()
    if chosen['daily_gb'] and share.sent_day == _day() and share.sent_today >= chosen['daily_gb'] * GB:
        return 'day'
    if chosen['monthly_gb']:
        month = db.session.get(QuickShareTraffic, _day()[:7])
        if month and month.sent >= chosen['monthly_gb'] * GB:
            return 'month'
    return None


def count_sent(sent):
    """Add {folder: bytes} to what each has sent."""
    from .models import QuickShare as Q, QuickShareTraffic as T
    sent = {folder: n for folder, n in sent.items() if n > 0}
    if not sent:
        return
    day = _day()
    for folder, n in sent.items():
        Q.query.filter_by(folder=folder).update({
            'sent_total': Q.sent_total + n,
            'sent_today': db.case((Q.sent_day == day, Q.sent_today + n), else_=n),
            'sent_day': day,
        }, synchronize_session=False)
    total = sum(sent.values())
    db.session.execute(db.text(
        'INSERT INTO quick_share_traffic (month, sent) VALUES (:m, :n) '
        'ON CONFLICT (month) DO UPDATE SET sent = sent + :n'), {'m': day[:7], 'n': total})
    db.session.commit()
    db.session.expire_all()


def bucket_redirect(share, copy, download_name=None):
    """The browser's way to the bucket's copy, or None while the bucket isn't set up. The
    link works without asking again, so it doesn't outlast the upload."""
    from . import remote_storage
    if not remote_storage.enabled():
        return None
    ttl = remote_storage.video_url_ttl(share.duration) if share.kind == 'video' else remote_storage.IMAGE_URL_TTL
    if share.expires_at:
        ttl = min(ttl, max(1, int((share.expires_at - datetime.utcnow()).total_seconds())))
    return remote_storage._redirect_to(copy.key, ttl, download_name=download_name, content_type=MIME[share.extension])


def count_opened(share, size, asked):
    """Count a file the bucket sends. `asked` is the request's Range header. Opened from its
    start, it counts as the whole file. A player asks again for each jump in a video: that is
    part of the same opening, unless this address hasn't opened it lately."""
    opened = _OPENED_DIR / hashlib.sha256(f'{share.folder}|{address()}'.encode()).hexdigest()
    match = re.match(r'^bytes=(\d+)-(\d*)$', (asked or 'bytes=0-').strip())
    if match and not int(match.group(1)):
        end = min(int(match.group(2)) + 1, size) if match.group(2) else size
        # Safari asks for the first two bytes before it asks for the file.
        if end <= 2 < size:
            return
    elif _is_recent(opened):
        return
    else:
        end = size
    count_sent({share.folder: end})
    if end == size:
        try:
            _OPENED_DIR.mkdir(exist_ok=True)
            opened.touch()
        except OSError as e:
            logger.warning(f'Could not note that a quick share was opened: {e}')


def _is_recent(opened):
    try:
        return time.time() - opened.stat().st_mtime < OPENED_SECONDS
    except OSError:
        return False


def _forget_opened():
    """Drop the notes count_opened no longer needs."""
    for note in _OPENED_DIR.glob('*'):
        if not _is_recent(note):
            try:
                note.unlink(missing_ok=True)
            except OSError as e:
                logger.warning(f'Could not delete a note that a quick share was opened: {e}')


_collected = {'at': 0.0}
_collect_lock = threading.Lock()


def collect_traffic(force=False):
    """Count what nginx has logged since the last look, and empty the log.

    Each line is "<bytes> <address>". nginx adds to the end of the file whatever its length
    (O_APPEND), so it can be emptied under it. A line written between the read and that is
    lost, which is a transfer in thousands."""
    path = current_app.config.get('QUICK_SHARE_TRAFFIC_LOG')
    now = time.monotonic()
    with _collect_lock:
        if not path or (not force and now - _collected['at'] < COLLECT_SECONDS):
            return
        _collected['at'] = now
    try:
        if not os.path.getsize(path):
            return
        sent = defaultdict(int)
        with util.data_file_lock('quick-share-traffic'), open(path, 'r+', errors='replace') as f:
            for line in f:
                bytes_sent, _, uri = line.strip().partition(' ')
                folder = uri.rstrip('/').rsplit('/', 2)[-2] if uri.count('/') >= 2 else ''
                if bytes_sent.isdigit() and FOLDER_RE.match(folder):
                    sent[folder] += int(bytes_sent)
            f.truncate(0)
        count_sent(sent)
    except FileNotFoundError:
        pass
    except Exception as e:
        db.session.rollback()
        logger.warning(f'Could not count what quick shares have sent: {e}')


# ---------------------------------------------------------------------------
# Removing
# ---------------------------------------------------------------------------

def remove(shares):
    """Delete these, files and all. The rows go first: a link that opens nothing is worse
    than a folder the next sweep takes."""
    from .models import QuickShare, QuickShareReport
    ids, folders = [s.id for s in shares], [s.folder for s in shares]
    if not ids:
        return 0
    for i in range(0, len(ids), 500):
        QuickShareReport.query.filter(QuickShareReport.share_id.in_(ids[i:i + 500])).delete(synchronize_session=False)
        QuickShare.query.filter(QuickShare.id.in_(ids[i:i + 500])).delete(synchronize_session=False)
    db.session.commit()
    for folder in folders:
        if FOLDER_RE.match(folder):
            shutil.rmtree(root() / folder, ignore_errors=True)
    from . import remote_storage
    remote_storage.queue_tidy(now=True)
    return len(ids)


def remove_abandoned():
    from .models import QuickShare as Q
    now = datetime.utcnow()
    return remove(Q.query.filter(db.or_(
        db.and_(Q.status == 'uploading', Q.active_at < now - ABANDONED),
        # One whose server stopped while it was being made ready.
        db.and_(Q.status == 'processing', Q.active_at < now - timedelta(hours=6)))).all())


def sweep():
    """Delete what has expired or was given up on, rows whose file is gone, and folders
    without a row, and list what should be in the bucket and isn't: what was uploaded before
    that was chosen, or couldn't be moved. Returns how many quick shares went."""
    from . import remote_storage
    from .models import QuickShare as Q, QuickShareUpload as U
    now = datetime.utcnow()
    if not root().exists() and db.session.query(Q.id).first() is None:
        return 0
    folder = ensure_root()
    collect_traffic(force=True)
    _forget_opened()
    gone = remove(Q.query.filter(Q.expires_at <= now).all()) + remove_abandoned()
    U.query.filter(U.created_at < now - timedelta(days=1)).delete(synchronize_session=False)
    db.session.commit()

    made = datetime.utcfromtimestamp((folder / MARKER).stat().st_mtime)
    moved = remote_storage.remote_names_by_id('quick')
    missing = [s for s in Q.query.filter_by(status='ready').all() if not media_path(s).is_file()
               and s.folder not in moved and (s.created_at > made or now - made > GRACE)
               # Asked again now that its file is known to be gone from here: it may have been
               # moved to the bucket since `moved` was read.
               and bucket_copy(s) is None]
    if missing:
        logger.info(f'Removing {len(missing)} quick share(s) whose files are gone')
        gone += remove(missing)
    if in_bucket(settings()):
        waiting = [s for s in Q.query.filter_by(status='ready').all() if media_path(s).is_file()]
        for share in waiting:
            remote_storage.queue('quick', share.folder, now=True)
        if waiting:
            remote_storage.wake()

    known = {f for f, in db.session.query(Q.folder)}
    for entry in os.scandir(folder):
        # An hour, so one being made this moment isn't taken before its row is there.
        if entry.is_dir(follow_symlinks=False) and FOLDER_RE.match(entry.name) and entry.name not in known \
                and time.time() - entry.stat().st_mtime > 3600:
            shutil.rmtree(entry.path, ignore_errors=True)
    if gone:
        logger.info(f'Quick Share removed {gone} upload(s)')
    return gone
