"""May this visitor watch this video?

One answer, asked by everything that hands out a video's files: the API's own routes,
live transcoding, collections, and nginx before it serves a file (nginx_video_auth).

"Private" is not part of it: a private video is link-only, so whoever has its link may
watch it. Its media password is, and so is the trash, and so is "Only links I create"
(VideoInfo.links_only), which closes the video's own link: then a visitor needs a
ShareLink that still works, or an account that could find the video in the library.

A ShareLink arrives as its token in ?share=, on a page's requests or on a file's address
in a share card, and is remembered in the session, so the player's own requests carry it.

The media password is for visitors without an account: the people an owner shares a link
with. Signed-in accounts never need it, so one playing a protected video is expected, not
a bypass.
"""
import re
import time
from datetime import datetime
from pathlib import Path

from flask import current_app, request, session
from flask_login import current_user

from . import permissions as P
from . import trash
from .models import ShareLink, VideoInfo

# How long a password entered keeps a video open, in seconds.
UNLOCK_SECONDS = 60 * 60

# The share links a browser holds, the newest of them: each is a few dozen bytes of a
# cookie that browsers drop whole past 4 KB.
SHARES_KEPT = 15

# In a video's derived folder while it is links-only, for nginx: thumbnails are served
# without asking the app, unless this is there.
POSTER_LOCK = '.links-only'

# A video's web copy is <id>-1.mp4 beside its link, and is asked for by that name.
_WEB_COPY_RE = re.compile(r'^(.+)-\d+$')


def session_unlocked(video_id):
    """Whether this browser entered the video's password in the last hour."""
    unlocked = session.get('unlocked_videos', {})
    if not isinstance(unlocked, dict):
        return False
    at = unlocked.get(video_id)
    return isinstance(at, (int, float)) and time.time() - at < UNLOCK_SECONDS


def remember_unlock(video_id):
    """Keep the video open in this browser, once its password was entered."""
    session.permanent = True
    unlocked = session.get('unlocked_videos', {})
    if not isinstance(unlocked, dict):
        unlocked = {}
    unlocked[video_id] = time.time()
    session['unlocked_videos'] = unlocked


def past_password(info):
    """Whether the visitor is past this video's own password, if it has one."""
    return not info.password_hash or current_user.is_authenticated or session_unlocked(info.video_id)


def live_share(token, video_id=None):
    """The ShareLink with this token if it still works (and is to this video), else None."""
    if not isinstance(token, str) or not token:
        return None
    link = ShareLink.query.filter_by(token=token[:64]).first()
    if link is None or link.revoked_at is not None or link.expires_at <= datetime.utcnow():
        return None
    return link if video_id is None or link.video_id == video_id else None


def remember_share(link):
    """Keep the share link in this browser, so all it asks for of the video is opened."""
    held = session.get('shares')
    held = {k: v for k, v in held.items() if k != link.video_id} if isinstance(held, dict) else {}
    session.permanent = True
    session['shares'] = dict(list(held.items())[-(SHARES_KEPT - 1):]) | {link.video_id: link.token}


def share_of(video_id, token=None):
    """The working ShareLink the visitor has come to this video with, or None."""
    held = session.get('shares')
    for candidate in (token, request.args.get('share'), held.get(video_id) if isinstance(held, dict) else None):
        link = live_share(candidate, video_id)
        if link is not None:
            return link
    return None


def _finds_private(info):
    return current_user.is_authenticated and (
        current_user.can(P.VIEW_PRIVATE) or (info.video is not None and (
            info.video.uploaded_by == current_user.id or current_user.can_modify(info.video, 'edit'))))


def may_open(info, token=None):
    """Whether the visitor is past "Only links I create", if the video has that on."""
    return not info.links_only or _finds_private(info) or share_of(info.video_id, token) is not None


def seconds_left(info):
    """How long the visitor has the video for: until their share link ends when that is
    all that opens it, else None. For addresses that go on working by themselves."""
    if info is None or not info.links_only or _finds_private(info):
        return None
    link = share_of(info.video_id)
    return max(1, int((link.expires_at - datetime.utcnow()).total_seconds())) if link else None


def lock_poster(video_id, locked, app=None):
    """Have nginx ask before it serves the video's thumbnail, or stop it asking."""
    path = Path((app or current_app).config['PROCESSED_DIRECTORY'], 'derived', video_id, POSTER_LOCK)
    if locked:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
    else:
        path.unlink(missing_ok=True)


def lock_posters(app):
    """At startup: every links-only video has its lock, whatever became of its folder."""
    for info in VideoInfo.query.filter(VideoInfo.link_access.isnot(None)).all():
        lock_poster(info.video_id, info.links_only, app)


def may_watch(video_id, token=None):
    """Whether the visitor may have this video's files. `token` is that of a share link
    that came some other way than in ?share=.

    An id no video has is let through, as nginx also asks this for images' files, which
    share the derived folder; there is nothing to serve for one that is neither.

    Ids are lower-case hex. One in any other case is refused: no video has it, but a
    mount that ignores case (Docker Desktop's on macOS and Windows) would still open the
    video's file by it, past its password (GHSA-5jx5-r2q5-fp3h)."""
    if not video_id or video_id != video_id.lower():
        return False
    info = VideoInfo.query.filter_by(video_id=video_id).first()
    if info is None:
        copy = _WEB_COPY_RE.match(video_id or '')
        if copy:
            return may_watch(copy.group(1), token)
        return not trash.holds(video_id)
    return may_open(info, token) and past_password(info)
