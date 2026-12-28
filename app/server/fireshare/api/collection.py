"""Collections: hand-picked, ordered sets of videos with their own access rules.

A collection is not a folder. Its videos stay wherever they live on disk; the
collection only links to them, so one video can sit in several collections and
removing it from one leaves the video alone.

Access is exactly one of the modes in models.COLLECTION_ACCESS_MODES. It governs
the collection itself: who finds it in the list, and who can open it and see what
it holds. A video in a collection keeps its own settings. Its share link works as
it always did, and a video with its own password still asks for it, unless the
collection's own password opens it (see password_opens_link).

Managing collections takes manage_collections. Linking a private (link-only)
video additionally takes edit rights on that video, so a collection can never be
used to publish someone else's private video. For the same reason a collection
is made public only by someone who could have linked every private video in it,
and a video made private after it was added (its link is then "withheld") is no
longer listed in a public collection to visitors who can't see private media.
"""
import hashlib
import re
import shutil
import threading
import time
import unicodedata
from datetime import datetime
from pathlib import Path

from flask import current_app, jsonify, make_response, request, Response, send_file, session
from flask_login import current_user
from sqlalchemy import and_, false, func, or_, true
from sqlalchemy.orm import joinedload
from werkzeug.security import check_password_hash, generate_password_hash

from .. import access, db, logger, trash, upload_body
from .. import permissions as P
from ..models import (
    COLLECTION_ACCESS_MODES,
    COLLECTION_AUDIENCES,
    Collection,
    CollectionMember,
    CollectionVideo,
    User,
    Video,
    VideoInfo,
    VideoView,
)
from . import api
from ..ip_whitelist import get_client_ip
from .custom_games import MAX_UPLOAD_BYTES, AssetError, asset_too_big, process_asset_upload
from .decorators import browse_login_required, browse_requires_login, json_body, require_perm
from .helpers import add_poster_cache_headers, viewer_sees_private
from .watch import watch_states

TITLE_MAX_LENGTH = 128
DESCRIPTION_MAX_LENGTH = 2048
PASSWORD_MAX_LENGTH = 1024
# How long one correct password keeps a collection open in this browser. Long
# enough to get through a series in one sitting, or over a couple of evenings.
UNLOCK_SECONDS = 24 * 60 * 60
# One request can link a whole library's worth of videos, but not an unbounded list.
MAX_VIDEOS_PER_REQUEST = 1000

# Stored as data/collections/<id>/thumbnail.webp. 4:3, matching the cards.
THUMBNAIL_SPEC = {'slot': 'thumbnail', 'size': (1200, 900), 'aspect': 4 / 3, 'mode': 'RGB', 'required': False}

_UUID_RE = re.compile(r'^[0-9a-f]{32}$')

# As permissions.clean_text_field, but a description keeps its line breaks.
_CONTROL_CHARS = re.compile(
    '['
    '\x00-\x09\x0B-\x1F'
    '\x7F-\x9F'
    '​-‏'
    '‪-‮'
    '⁠-⁤'
    '⁦-⁩'
    '﻿'
    ']'
)


class SettingsError(ValueError):
    """A collection setting that can't be saved, with a message for the person saving it."""


# ---------------------------------------------------------------------------
# Password throttle
#
# Kept apart from login_throttle, as the upload token throttle is: a shared
# per-address bucket would let a mistyped collection password lock someone out
# of signing in, and a correct one would wipe a login lockout. Each address gets
# a few tries per collection and a ceiling across all of them.
# ---------------------------------------------------------------------------

_THROTTLE_WINDOW_SECONDS = 300
_THROTTLE_MAX_PER_COLLECTION = 10
_THROTTLE_MAX_PER_ADDRESS = 30
_THROTTLE_MAX_TRACKED_KEYS = 4096

_throttle_lock = threading.Lock()
_throttle_failures = {}


def _throttle_keys(ip, uuid):
    return ((f'ip:{ip}', _THROTTLE_MAX_PER_ADDRESS), (f'collection:{ip}|{uuid}', _THROTTLE_MAX_PER_COLLECTION))


def _throttle_recent(key, now):
    stamps = [t for t in _throttle_failures.get(key, ()) if t > now - _THROTTLE_WINDOW_SECONDS]
    if stamps:
        _throttle_failures[key] = stamps
    else:
        _throttle_failures.pop(key, None)
    return stamps


def _throttle_retry_after(ip, uuid):
    """Seconds this address must wait before another password is checked, or 0."""
    now = time.time()
    with _throttle_lock:
        wait = 0
        for key, limit in _throttle_keys(ip, uuid):
            stamps = _throttle_recent(key, now)
            if len(stamps) >= limit:
                wait = max(wait, int(stamps[0] + _THROTTLE_WINDOW_SECONDS - now) + 1)
        return wait


def _throttle_record_failure(ip, uuid):
    now = time.time()
    with _throttle_lock:
        for key, limit in _throttle_keys(ip, uuid):
            stamps = _throttle_recent(key, now)
            stamps.append(now)
            del stamps[: max(0, len(stamps) - limit)]
            _throttle_failures[key] = stamps
        if len(_throttle_failures) > _THROTTLE_MAX_TRACKED_KEYS:
            for key in [k for k in _throttle_failures if not _throttle_recent(k, now)]:
                _throttle_failures.pop(key, None)
            stale = sorted(_throttle_failures, key=lambda k: _throttle_failures[k][-1])
            for key in stale[: max(0, len(_throttle_failures) - _THROTTLE_MAX_TRACKED_KEYS)]:
                del _throttle_failures[key]


# ---------------------------------------------------------------------------
# Access
# ---------------------------------------------------------------------------

def can_manage_collections():
    return current_user.is_authenticated and current_user.can(P.MANAGE_COLLECTIONS)


def find_collection(uuid):
    """The collection with this public id, or None. Anything that isn't a uuid is None."""
    if not isinstance(uuid, str) or not _UUID_RE.match(uuid):
        return None
    return Collection.query.filter_by(uuid=uuid).first()


def _password_fingerprint(collection):
    """Changes whenever the password does, so a new password locks out old unlocks."""
    return hashlib.sha256((collection.password_hash or '').encode()).hexdigest()[:16]


def _session_unlocked(collection):
    unlocked = session.get('unlocked_collections')
    if not isinstance(unlocked, dict):
        return False
    entry = unlocked.get(collection.uuid)
    if not isinstance(entry, dict):
        return False
    at = entry.get('at')
    return bool(
        isinstance(at, (int, float))
        and time.time() - at < UNLOCK_SECONDS
        and entry.get('fp') == _password_fingerprint(collection)
    )


def access_state(collection, member_of=None):
    """None when the current visitor may open the collection, else why not.

    'password'  - a visitor without an account who has not entered the password.
    'login'     - the collection is for signed-in accounts and nobody is signed in.
    'forbidden' - signed in, but not one of the accounts the collection is for.

    The password is for the people a link is shared with, as a media password
    is: signed-in accounts never need it. member_of is the set of collection ids
    the current user is a member of, when the caller has already loaded it.
    """
    if can_manage_collections():
        return None
    mode = collection.access
    if mode in ('public', 'private'):
        return None
    if mode == 'password':
        if current_user.is_authenticated or _session_unlocked(collection):
            return None
        return 'password'
    if mode == 'users':
        if not current_user.is_authenticated:
            return 'login'
        if collection.audience == 'all':
            return None
        if member_of is None:
            member_of = _memberships()
        return None if collection.id in member_of else 'forbidden'
    return 'forbidden'


def _memberships():
    if not current_user.is_authenticated:
        return set()
    return {cid for (cid,) in db.session.query(CollectionMember.collection_id)
            .filter(CollectionMember.user_id == current_user.id).all()}


def _listed(collection, state):
    """Whether the collection shows in the current visitor's collection list."""
    if can_manage_collections():
        return True
    if collection.access in ('public', 'password'):
        return True
    if collection.access == 'private':
        return viewer_sees_private()
    return state is None


def may_link_video(video, user=None):
    """Whether the user may put this video into a collection: the signed-in one,
    or `user` when the request is made as someone else (an upload token's owner).

    A public video can go anywhere. A private one is link-only, and a public
    collection would hand it to everyone, so only someone who could edit the
    video (and so could make it public anyway) may add it.
    """
    user = user if user is not None else current_user
    if user.can_modify(video, 'edit'):
        return True
    return video.info is not None and not video.info.private


def _sees_withheld():
    """Whether the current visitor is shown withheld links: private videos made
    private after they were added to a public collection. Those who manage
    collections see them, to tidy up, and so does anyone who sees private media
    in the library's own listings."""
    return can_manage_collections() or viewer_sees_private()


def _withheld_link(collection, link):
    """Whether this link is kept from visitors who don't see withheld links."""
    info = link.video.info if link.video is not None else None
    return bool(collection.access == 'public' and link.withheld and info is not None and info.private)


def _shown_links_filter():
    """The links the current visitor is shown, as a condition on a query of
    CollectionVideo joined to Collection and (outer) VideoInfo."""
    # As link_shown: a links-only video is shown only to those who may open it.
    if current_user.is_authenticated and (viewer_sees_private() or current_user.can(P.EDIT_ANY)):
        opens = true()
    else:
        mine = false()
        if current_user.is_authenticated:
            mine = CollectionVideo.video_id.in_(
                Video.query.filter_by(uploaded_by=current_user.id).with_entities(Video.video_id))
        opens = or_(VideoInfo.link_access.is_(None), VideoInfo.private.isnot(True), mine)
    if _sees_withheld():
        return opens
    return and_(opens, or_(
        Collection.access != 'public',
        CollectionVideo.withheld.isnot(True),
        VideoInfo.private.isnot(True),
    ))


def _private_links_refused(collection):
    """The link ids of the private videos in this collection the current user could
    not link, leaving out withheld ones, which a public collection doesn't show.
    Link ids, not video ids: someone who manages collections but may not edit these
    videos is not otherwise given their ids."""
    links = (CollectionVideo.query.options(joinedload(CollectionVideo.video))
             .filter(CollectionVideo.collection_id == collection.id).all())
    return [
        link.uuid for link in links
        if link.video is not None and link.video.info is not None and link.video.info.private
        and not link.withheld and not may_link_video(link.video)
    ]


# ---------------------------------------------------------------------------
# Serialization
# ---------------------------------------------------------------------------

def _thumbnail_dir(collection):
    return Path(current_app.config['PATHS']['data']) / 'collections' / str(int(collection.id))


def _thumbnail_path(collection):
    return _thumbnail_dir(collection) / f"{THUMBNAIL_SPEC['slot']}.webp"


def _first_added_links(collection_ids):
    """{collection id: the link of the first video added to it} for these
    collections, of those the current visitor is shown."""
    if not collection_ids:
        return {}
    first_link_ids = (
        db.session.query(func.min(CollectionVideo.id))
        .join(Collection, Collection.id == CollectionVideo.collection_id)
        .outerjoin(VideoInfo, VideoInfo.video_id == CollectionVideo.video_id)
        .filter(CollectionVideo.collection_id.in_(collection_ids), _shown_links_filter())
        .group_by(CollectionVideo.collection_id)
    )
    return {
        link.collection_id: link
        for link in CollectionVideo.query.filter(CollectionVideo.id.in_(first_link_ids)).all()
    }


def _video_counts(collection_ids):
    if not collection_ids:
        return {}
    rows = (
        db.session.query(CollectionVideo.collection_id, func.count(CollectionVideo.id))
        .join(Video, Video.video_id == CollectionVideo.video_id)
        .join(Collection, Collection.id == CollectionVideo.collection_id)
        .outerjoin(VideoInfo, VideoInfo.video_id == CollectionVideo.video_id)
        .filter(CollectionVideo.collection_id.in_(collection_ids), Video.available.is_(True),
                _shown_links_filter())
        .group_by(CollectionVideo.collection_id)
        .all()
    )
    return dict(rows)


def _thumbnail_url(collection, first_link):
    """Where the card's image is, or None for an empty collection with no upload.

    Always the collection's own route, even when it stands in the first video's
    poster: naming that video here would hand out the id of a link-only video to
    anyone who can see a locked collection in the list. The version comes from the
    link's own id for the same reason: a hash of the video's id could be matched
    against the ids of videos someone already knows.
    """
    if collection.thumbnail_version:
        version = f"c{collection.thumbnail_version}"
    elif first_link is not None:
        version = 'v' + hashlib.sha256(first_link.uuid.encode()).hexdigest()[:10]
    else:
        return None
    return f"/api/collections/{collection.uuid}/thumbnail?v={version}"


def _member_json(user):
    return {**user.mention_json(), 'id': user.id}


def collection_json(collection, state=None, video_count=0, first_link=None, include_members=False):
    manage = can_manage_collections()
    data = {
        'uuid': collection.uuid,
        'title': collection.title,
        'description': collection.description,
        'access': collection.access,
        'audience': collection.audience if collection.access == 'users' else None,
        'manual_order': bool(collection.manual_order),
        'video_count': video_count,
        'thumbnail_url': _thumbnail_url(collection, first_link),
        'has_custom_thumbnail': bool(collection.thumbnail_version),
        'creator': collection.creator.mention_json() if collection.creator else None,
        'created_at': collection.created_at.isoformat() if collection.created_at else None,
        'updated_at': collection.updated_at.isoformat() if collection.updated_at else None,
        'locked': state is not None,
        'lock_reason': state,
        'can_manage': manage,
    }
    if include_members and manage and collection.access == 'users' and collection.audience == 'specific':
        members = [m.user for m in collection.members if m.user is not None]
        data['members'] = [_member_json(u) for u in sorted(members, key=lambda u: u.name.lower())]
    return data


def _locked_json(collection, state, video_count, first_link):
    """What a visitor who can't open the collection is told about it.

    Behind a password the title and picture are shown, as a locked video shows
    its poster. A collection for particular accounts says nothing about itself.
    """
    if state == 'password':
        return {
            'uuid': collection.uuid,
            'title': collection.title,
            'access': collection.access,
            'video_count': video_count,
            'thumbnail_url': _thumbnail_url(collection, first_link),
        }
    return {'uuid': collection.uuid, 'access': collection.access}


def _date_key(link):
    video = link.video
    return (video.recorded_at or video.created_at or datetime.min, link.id)


def ordered_links(collection, include_unavailable=False, include_withheld=False):
    """The collection's links in its own order: by hand, or by date, oldest first."""
    links = [
        link for link in (
            CollectionVideo.query.options(joinedload(CollectionVideo.video))
            .filter(CollectionVideo.collection_id == collection.id)
            .all()
        )
        if link.video is not None and link.video.info is not None
        and (include_unavailable or link.video.available)
        and (include_withheld or not _withheld_link(collection, link))
        and (link.video.info is None or access.may_open(link.video.info))
    ]
    if collection.manual_order:
        links.sort(key=lambda link: (link.position, link.id))
    else:
        links.sort(key=_date_key)
    return links


# ---------------------------------------------------------------------------
# A video as the collection gives it out
#
# Everything a collection page has of a video goes by its link's id (see
# CollectionVideo.uuid): the server looks the video up from that, so the page
# never learns the video's own id, which would open it at /w/ for anyone.
# ---------------------------------------------------------------------------

# What the page is told about a video. Listed, not filtered out, so a field added
# to VideoInfo.json() later doesn't reach collection pages unless it is added here.
_INFO_FIELDS = (
    'title', 'description', 'width', 'height', 'duration', 'framerate', 'codec', 'bitrate',
    'has_480p', 'has_720p', 'has_1080p', 'start_time', 'end_time', 'has_crop',
    # The version of an edit's render, which the page's player keys its URLs on.
    'edit_summary',
    'is_hdr', 'hdr_format', 'tonemap', 'has_sdr', 'has_password',
)

# How long a video password entered on a collection page keeps that video open
# there, as its own page does (access.session_unlocked).
LINK_UNLOCK_SECONDS = 60 * 60
# The most of those kept at once. Each is a few dozen bytes of the session cookie,
# which a browser drops whole past 4 KB, taking every other unlock with it.
LINK_UNLOCKS_KEPT = 20


def find_link(collection, link_id, by_video_id=False):
    """The collection's link with this id, with its video, or None. Anything that
    isn't a uuid is None.

    by_video_id: also take the video's own id, as these routes did before links
    had ids, from someone who is told that id anyway (_reveals_video_id).
    """
    if not isinstance(link_id, str) or not _UUID_RE.match(link_id):
        return None
    query = CollectionVideo.query.options(joinedload(CollectionVideo.video))
    link = query.filter_by(collection_id=collection.id, uuid=link_id).first()
    if link is None and by_video_id:
        link = query.filter_by(collection_id=collection.id, video_id=link_id).first()
        if link is not None and (link.video is None or not _reveals_video_id(link.video)):
            return None
    return link


def link_shown(collection, link):
    """Whether the current visitor, who may open the collection, is shown this link."""
    if link is None or link.video is None or link.video.info is None:
        return False
    # A collection isn't one of the "links I create" for a video that opens only by those.
    if not access.may_open(link.video.info):
        return False
    return _sees_withheld() or not _withheld_link(collection, link)


def _link_password_fingerprint(link):
    """Changes whenever the video's password does, so a new one locks out old unlocks.

    Made from the link's id as well: the session cookie can be read, and a value
    from the password alone would be the same in every collection the video is in,
    matching up links that are meant to look unrelated.
    """
    secret = f"{link.uuid}|{link.video.info.password_hash or ''}"
    return hashlib.sha256(secret.encode()).hexdigest()[:16]


def password_opens_link(link):
    """Whether the collection's own password opens this link's video when the
    video has a password of its own.

    A password-protected collection is a gate for the people its password is
    given to, as a video's password is, so once past it they aren't asked again
    for each video in it. Only for a video whoever added it can edit, and so
    could have taken its password off: anyone who manages collections may add
    someone else's public video, and could otherwise swap its password for one
    of their own. Asked on every request, so it follows that person's rights.
    """
    if link.collection.access != 'password' or not link.added_by:
        return False
    adder = db.session.get(User, link.added_by)
    return adder is not None and adder.can_modify(link.video, 'edit')


def link_unlocked(link):
    """Whether the current visitor is past the video's own password, if it has one.

    Signed-in accounts never need it. Nor does a visitor let into a password-
    protected collection whose password opens the video (password_opens_link).
    Anyone else needs to have entered it on this collection's page, by the link's
    id, so the video's own id never goes into the session cookie, which the
    browser can read. One who unlocked it on the video's own page knows that id
    already, and gets past it here too.
    """
    info = link.video.info
    if current_user.is_authenticated or not info.password_hash:
        return True
    if _session_unlocked(link.collection) and password_opens_link(link):
        return True
    if access.session_unlocked(link.video_id):
        return True
    unlocked = session.get('unlocked_collection_videos')
    entry = unlocked.get(link.uuid) if isinstance(unlocked, dict) else None
    return bool(
        isinstance(entry, dict)
        and isinstance(entry.get('at'), (int, float))
        and time.time() - entry['at'] < LINK_UNLOCK_SECONDS
        and entry.get('fp') == _link_password_fingerprint(link)
    )


def remember_link_unlock(link):
    """Keep this link open in the session, with the newest others, up to
    LINK_UNLOCKS_KEPT, that haven't run out."""
    session.permanent = True
    unlocked = session.get('unlocked_collection_videos')
    now = time.time()
    live = [
        (k, v) for k, v in (unlocked.items() if isinstance(unlocked, dict) else ())
        if k != link.uuid and isinstance(v, dict) and isinstance(v.get('at'), (int, float))
        and now - v['at'] < LINK_UNLOCK_SECONDS
    ]
    live.sort(key=lambda item: item[1]['at'])
    unlocked = dict(live[-(LINK_UNLOCKS_KEPT - 1):])
    unlocked[link.uuid] = {'at': now, 'fp': _link_password_fingerprint(link)}
    session['unlocked_collection_videos'] = unlocked


def _reveals_video_id(video):
    """Whether the current visitor is told the video's own id, for the links to
    its page: only one who could find the video in the library anyway. That is
    a public video, for anyone who may browse the library, or any video, for an
    account that sees private media or may edit this one."""
    info = video.info
    if (info is not None and not info.private and video.available
            and (current_user.is_authenticated or not browse_requires_login())):
        return True
    if not current_user.is_authenticated:
        return False
    return viewer_sees_private() or current_user.can_modify(video, 'edit')


def _videos_json(collection, links):
    ids = [link.video_id for link in links]
    views = dict(
        db.session.query(VideoView.video_id, func.count(VideoView.id))
        .filter(VideoView.video_id.in_(ids))
        .group_by(VideoView.video_id)
        .all()
    ) if ids else {}
    # How far this account has got through each one; anonymous visitors keep
    # that in their browser.
    watches = watch_states(current_user.id, ids) if current_user.is_authenticated else {}
    manage = can_manage_collections()
    result = []
    for link in links:
        video = link.video
        full_info = video.info.json()
        info = {key: full_info.get(key) for key in _INFO_FIELDS}
        if info['has_password']:
            info['session_unlocked'] = link_unlocked(link)
        vjson = {
            'id': link.uuid,
            'extension': video.extension,
            'available': video.available,
            'recorded_at': video.recorded_at.isoformat() if video.recorded_at else None,
            'created_at': video.created_at.isoformat() if video.created_at else None,
            'added_at': link.added_at.isoformat() if link.added_at else None,
            'uploader': video.uploader.mention_json() if video.uploader else None,
            'info': info,
            'view_count': views.get(video.video_id, 0),
            'watch': watches.get(video.video_id),
            # Only those who see withheld links get them, flagged so the page can say
            # the public no longer sees it.
            'withheld': _withheld_link(collection, link),
        }
        if manage and info['has_password']:
            # Those who manage the collection never need a video's password, so
            # they are told whether visitors are asked for it here. Never in a
            # collection for accounts only, which no visitor can open.
            vjson['asks_password'] = (collection.access != 'users'
                                      and not password_opens_link(link))
        if _reveals_video_id(video):
            vjson['video_id'] = video.video_id
        result.append(vjson)
    return result


def _detail_json(collection):
    """The collection as its page shows it, for someone who may open it."""
    links = ordered_links(collection, include_unavailable=can_manage_collections(),
                          include_withheld=_sees_withheld())
    first = _first_added_links([collection.id]).get(collection.id)
    available = sum(1 for link in links if link.video.available)
    return {
        'collection': collection_json(collection, None, available, first, include_members=True),
        'videos': _videos_json(collection, links),
    }


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------

def _clean_description(value):
    if value is None:
        return None
    if not isinstance(value, str):
        raise SettingsError('The description must be text.')
    cleaned = _CONTROL_CHARS.sub('', unicodedata.normalize('NFKC', value)).strip()
    return cleaned[:DESCRIPTION_MAX_LENGTH] or None


def apply_settings(collection, data, creating=False):
    """Write the title, description and access fields in data onto the collection.

    Only the fields present are changed, except that the access mode always
    leaves the collection consistent with itself: a password belongs to the
    password mode alone, and an audience and member list to the users mode.
    Raises SettingsError.
    """
    if creating or 'title' in data:
        title = P.clean_text_field(data.get('title'), TITLE_MAX_LENGTH)
        if not title:
            raise SettingsError('A collection needs a title.')
        collection.title = title

    if 'description' in data:
        collection.description = _clean_description(data.get('description'))

    if creating or 'access' in data:
        access = data.get('access', 'private')
        if access not in COLLECTION_ACCESS_MODES:
            raise SettingsError(f"Access must be one of: {', '.join(COLLECTION_ACCESS_MODES)}.")
        collection.access = access

    if collection.access == 'password':
        password = data.get('password')
        if password is not None and password != '':
            if not isinstance(password, str):
                raise SettingsError('The password must be text.')
            if len(password) > PASSWORD_MAX_LENGTH:
                raise SettingsError(f'Passwords cannot be longer than {PASSWORD_MAX_LENGTH} characters.')
            collection.password_hash = generate_password_hash(password, method='pbkdf2:sha256')
        elif not collection.password_hash:
            raise SettingsError('Choose a password for a password-protected collection.')
    else:
        collection.password_hash = None

    if collection.access == 'users':
        audience = data.get('audience', collection.audience or 'all')
        if audience not in COLLECTION_AUDIENCES:
            raise SettingsError("The audience must be 'all' or 'specific'.")
        collection.audience = audience
        if audience == 'specific':
            if 'member_ids' in data:
                _set_members(collection, data.get('member_ids'))
        else:
            collection.members = []
    else:
        collection.audience = None
        collection.members = []

    collection.updated_at = datetime.utcnow()


def _set_members(collection, member_ids):
    if not isinstance(member_ids, list):
        raise SettingsError('member_ids must be a list of user ids.')
    wanted = set()
    for value in member_ids:
        if isinstance(value, bool) or not isinstance(value, int):
            raise SettingsError('member_ids must be a list of user ids.')
        wanted.add(value)
    users = User.query.filter(User.id.in_(wanted)).all() if wanted else []
    found = {u.id for u in users}
    kept = [m for m in collection.members if m.user_id in found]
    have = {m.user_id for m in kept}
    collection.members = kept + [CollectionMember(user_id=uid) for uid in sorted(found - have)]


def _settings_error(error):
    return jsonify({'error': str(error)}), 400


def _next_position(collection):
    current = db.session.query(func.max(CollectionVideo.position)).filter(
        CollectionVideo.collection_id == collection.id
    ).scalar()
    return (current or 0) + 1


def add_video_to_collection(collection, video_id, added_by=None):
    """Link one video at the end of a collection, unless it is there already.

    Used by the upload path, which has already checked who may add to it. Left
    uncommitted so it lands with the caller's transaction.
    """
    if CollectionVideo.query.filter_by(collection_id=collection.id, video_id=video_id).first():
        return
    db.session.add(CollectionVideo(
        collection_id=collection.id,
        video_id=video_id,
        position=_next_position(collection),
        added_at=datetime.utcnow(),
        added_by=added_by,
    ))
    collection.updated_at = datetime.utcnow()


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

def _not_found():
    return jsonify({'error': 'Collection not found.'}), 404


@api.route('/api/collections', methods=['GET'])
@browse_login_required()
def list_collections():
    """The collections the current visitor can find.

    ?manageable=1 lists every collection for someone who manages them, which is
    what the pickers in the upload dialog and elsewhere offer.
    """
    manageable = request.args.get('manageable') in ('1', 'true')
    if manageable and not can_manage_collections():
        return Response(status=403, response='Permission denied.')

    collections = Collection.query.order_by(func.lower(Collection.title), Collection.id).all()
    member_of = _memberships()
    visible = []
    for collection in collections:
        state = access_state(collection, member_of)
        if manageable or _listed(collection, state):
            visible.append((collection, state))

    ids = [c.id for c, _ in visible]
    counts = _video_counts(ids)
    firsts = _first_added_links(ids)
    return jsonify([
        collection_json(c, state, counts.get(c.id, 0), firsts.get(c.id))
        for c, state in visible
    ])


@api.route('/api/collections', methods=['POST'])
@require_perm(P.MANAGE_COLLECTIONS)
@json_body
def create_collection():
    now = datetime.utcnow()
    collection = Collection(created_by=current_user.id, created_at=now, updated_at=now)
    try:
        apply_settings(collection, request.json_body, creating=True)
    except SettingsError as e:
        return _settings_error(e)
    db.session.add(collection)
    db.session.commit()
    logger.info(f"User '{current_user.username}' created collection {collection.uuid} ({collection.access})")
    return jsonify(_detail_json(collection)), 201


@api.route('/api/collections/member-options', methods=['GET'])
@require_perm(P.MANAGE_COLLECTIONS)
def collection_member_options():
    """The accounts a collection can be limited to."""
    users = User.query.filter(User.disabled.is_(False)).order_by(func.lower(User.username)).all()
    # Not the profiles nobody can sign in to: a collection can't be opened as one.
    return jsonify([_member_json(u) for u in users if not u.profile_only])


@api.route('/api/collections/<uuid>', methods=['GET'])
def get_collection(uuid):
    collection = find_collection(uuid)
    if not collection:
        return _not_found()
    state = access_state(collection)
    if state:
        first = _first_added_links([collection.id]).get(collection.id)
        count = _video_counts([collection.id]).get(collection.id, 0)
        body = {'locked': state, 'collection': _locked_json(collection, state, count, first)}
        return jsonify(body), (403 if state == 'forbidden' else 401)
    return jsonify(_detail_json(collection))


@api.route('/api/collections/<uuid>', methods=['PUT'])
@require_perm(P.MANAGE_COLLECTIONS)
@json_body
def update_collection(uuid):
    collection = find_collection(uuid)
    if not collection:
        return _not_found()
    was_public = collection.access == 'public'
    try:
        apply_settings(collection, request.json_body)
    except SettingsError as e:
        db.session.rollback()
        return _settings_error(e)
    # Making it public lists every video in it to everyone. A private one needs
    # the same edit rights it takes to link it, or this would publish it.
    if collection.access == 'public' and not was_public:
        refused = _private_links_refused(collection)
        if refused:
            db.session.rollback()
            noun = 'video in it is' if len(refused) == 1 else 'videos in it are'
            return jsonify({
                'error': f"{len(refused)} {noun} private and not yours to edit, so it can't be made public.",
                'refused': refused,
            }), 403
    db.session.commit()
    return jsonify(_detail_json(collection))


@api.route('/api/collections/<uuid>', methods=['DELETE'])
@require_perm(P.MANAGE_COLLECTIONS)
def delete_collection(uuid):
    """Delete the collection. Its videos stay in the library."""
    collection = find_collection(uuid)
    if not collection:
        return _not_found()
    thumbnail_dir = _thumbnail_dir(collection)
    # With its links to videos in the trash: this collection's id goes to the next one made.
    # By query: the collection was loaded without them, so its own cascade misses them.
    with trash.included():
        CollectionVideo.query.filter_by(collection_id=collection.id).delete(synchronize_session=False)
    db.session.expire(collection, ['links'])
    db.session.delete(collection)
    db.session.commit()
    shutil.rmtree(thumbnail_dir, ignore_errors=True)
    logger.info(f"User '{current_user.username}' deleted collection {uuid}")
    return Response(status=204)


@api.route('/api/collections/<uuid>/unlock', methods=['POST'])
@json_body
def unlock_collection(uuid):
    collection = find_collection(uuid)
    if not collection:
        return _not_found()
    if collection.access != 'password' or not collection.password_hash:
        return jsonify({'error': 'This collection is not password protected.'}), 400

    # Throttled, so a shared link can't be used to guess the password. The hash
    # check is skipped while blocked, so a blocked caller costs no pbkdf2 work.
    ip = get_client_ip()
    wait = _throttle_retry_after(ip, collection.uuid)
    if wait:
        response = jsonify({'error': 'Too many attempts. Try again in a few minutes.'})
        response.headers['Retry-After'] = str(wait)
        return response, 429

    submitted = request.json_body.get('password')
    if (not isinstance(submitted, str) or len(submitted) > PASSWORD_MAX_LENGTH
            or not check_password_hash(collection.password_hash, submitted)):
        _throttle_record_failure(ip, collection.uuid)
        return jsonify({'error': 'Incorrect password.'}), 403

    session.permanent = True
    unlocked = session.get('unlocked_collections')
    if not isinstance(unlocked, dict):
        unlocked = {}
    # Drop expired entries so the cookie doesn't grow with every collection ever opened.
    now = time.time()
    unlocked = {
        k: v for k, v in unlocked.items()
        if isinstance(v, dict) and isinstance(v.get('at'), (int, float)) and now - v['at'] < UNLOCK_SECONDS
    }
    unlocked[collection.uuid] = {'at': now, 'fp': _password_fingerprint(collection)}
    session['unlocked_collections'] = unlocked
    return jsonify({'unlocked': True})


@api.route('/api/collections/<uuid>/videos', methods=['POST'])
@require_perm(P.MANAGE_COLLECTIONS)
@json_body
def add_collection_videos(uuid):
    """Link existing videos to the end of the collection, in the order given."""
    collection = find_collection(uuid)
    if not collection:
        return _not_found()
    raw_ids = request.json_body.get('video_ids')
    if not isinstance(raw_ids, list) or not raw_ids or not all(isinstance(v, str) for v in raw_ids):
        return jsonify({'error': 'video_ids must be a non-empty list of video ids.'}), 400
    if len(raw_ids) > MAX_VIDEOS_PER_REQUEST:
        return jsonify({'error': f'Add at most {MAX_VIDEOS_PER_REQUEST} videos at a time.'}), 400

    requested = list(dict.fromkeys(raw_ids))
    videos = {v.video_id: v for v in Video.query.filter(Video.video_id.in_(requested)).all()}
    linked = {link.video_id: link for link in collection.links}
    position = _next_position(collection)
    now = datetime.utcnow()
    added, refused, missing = [], [], []
    for video_id in requested:
        video = videos.get(video_id)
        if video is None:
            missing.append(video_id)
            continue
        if video_id in linked and not linked[video_id].withheld:
            continue
        if not may_link_video(video):
            refused.append(video_id)
            continue
        if video_id in linked:
            # Withheld since it was made private: adding it again, with the rights
            # it takes to link a private video, puts it back in front of everyone.
            linked[video_id].withheld = False
            added.append(video_id)
            continue
        db.session.add(CollectionVideo(
            collection_id=collection.id, video_id=video_id, position=position,
            added_at=now, added_by=current_user.id,
        ))
        position += 1
        added.append(video_id)

    if refused and not added:
        db.session.rollback()
        noun = 'video is' if len(refused) == 1 else 'videos are'
        return jsonify({
            'error': f"{len(refused)} {noun} private and not yours to edit, so they can't be added.",
            'refused': refused,
        }), 403

    if added:
        collection.updated_at = now
    db.session.commit()
    return jsonify({
        'added': added,
        'refused': refused,
        'missing': missing,
        **_detail_json(collection),
    })


@api.route('/api/collections/<uuid>/videos/<link_id>', methods=['DELETE'])
@require_perm(P.MANAGE_COLLECTIONS)
def remove_collection_video(uuid, link_id):
    """Take a video, by its link's id, out of the collection. The video itself is untouched."""
    collection = find_collection(uuid)
    if not collection:
        return _not_found()
    link = find_link(collection, link_id, by_video_id=True)
    if not link:
        return jsonify({'error': 'That video is not in this collection.'}), 404
    db.session.delete(link)
    collection.updated_at = datetime.utcnow()
    db.session.commit()
    return Response(status=204)


@api.route('/api/collections/<uuid>/order', methods=['PUT'])
@require_perm(P.MANAGE_COLLECTIONS)
@json_body
def order_collection(uuid):
    """Arrange the collection by hand, or put it back in date order.

    {"ids": [...]} sets the order, by the videos' link ids; any video left out
    keeps its place relative to the others, after the ones listed. {"manual": false} goes back to
    date order and forgets the arrangement. The older {"video_ids": [...]}, by the
    videos' own ids, still works for the videos whose ids the caller is told.
    """
    collection = find_collection(uuid)
    if not collection:
        return _not_found()
    data = request.json_body

    if data.get('manual') is False:
        collection.manual_order = False
    else:
        by_video_id = 'ids' not in data and 'video_ids' in data
        ids = data.get('video_ids') if by_video_id else data.get('ids')
        if not isinstance(ids, list) or not all(isinstance(v, str) for v in ids):
            return jsonify({'error': 'ids must be a list of the collection\'s video ids.'}), 400
        # Start from what the viewer saw, so a partial list moves only those videos.
        current = ordered_links(collection, include_unavailable=True, include_withheld=True)
        if by_video_id:
            by_id = {link.video_id: link for link in current if _reveals_video_id(link.video)}
        else:
            by_id = {link.uuid: link for link in current}
        listed = [by_id[v] for v in dict.fromkeys(ids) if v in by_id]
        listed_ids = {link.id for link in listed}
        rest = [link for link in current if link.id not in listed_ids]
        # Links whose video is gone or has no info sort after everything else.
        current_ids = {link.id for link in current}
        orphans = [link for link in collection.links if link.id not in current_ids]
        for position, link in enumerate(listed + rest + orphans, start=1):
            link.position = position
        collection.manual_order = True

    collection.updated_at = datetime.utcnow()
    db.session.commit()
    return jsonify(_detail_json(collection))


@api.route('/api/collections/<uuid>/thumbnail', methods=['GET'])
def get_collection_thumbnail(uuid):
    """The collection's uploaded thumbnail, or the first added video's poster in its place."""
    collection = find_collection(uuid)
    if not collection:
        return Response(status=404)
    # Collections for particular accounts aren't shown to anyone else at all.
    # Every other mode shows its card (and its picture) to whoever finds it.
    if collection.access == 'users' and access_state(collection) is not None:
        return Response(status=404)

    if collection.thumbnail_version:
        path = _thumbnail_path(collection)
        if path.is_file():
            response = send_file(str(path), mimetype='image/webp', conditional=True)
            # The URL carries the version, so the bytes behind it never change.
            response.headers['Cache-Control'] = 'public, max-age=31536000, immutable'
            response.headers['X-Content-Type-Options'] = 'nosniff'
            return response

    first = _first_added_links([collection.id]).get(collection.id)
    if first is not None:
        path, mimetype = poster_file(first.video_id)
        if path:
            # The ETag names the link, not the video: the browser can read it. It is
            # set after the file is sent, so it is checked here: Werkzeug's own
            # check would compare against the ETag it made, which never matches.
            etag = f'collection-{collection.uuid}-{first.uuid}-{path.name}'
            if request.if_none_match.contains(etag):
                return add_poster_cache_headers(Response(status=304), etag)
            response = send_file(str(path), mimetype=mimetype, etag=False, conditional=False)
            return add_poster_cache_headers(response, etag)
    return Response(status=404)


def poster_file(video_id):
    """(path, mimetype) of a video's poster, its own upload before the generated
    one, or (None, None)."""
    derived_dir = Path(current_app.config['PATHS']['processed']) / 'derived' / video_id
    for name, mimetype in (('custom_poster.webp', 'image/webp'), ('poster.jpg', 'image/jpeg')):
        path = derived_dir / name
        if path.is_file():
            return path, mimetype
    return None, None


@api.route('/api/collections/<uuid>/thumbnail', methods=['POST'])
@require_perm(P.MANAGE_COLLECTIONS)
def upload_collection_thumbnail(uuid):
    """Store an uploaded image as the thumbnail, cropped to 4:3.

    The optional `crop` field is the rectangle from the crop tool, as the custom
    game artwork takes it; without one the image is centred.
    """
    collection = find_collection(uuid)
    if not collection:
        return _not_found()
    upload_body.at_most(MAX_UPLOAD_BYTES, lambda: make_response(jsonify({'error': asset_too_big('The thumbnail')}), 400))
    upload = request.files.get('file')
    if upload is None or not upload.filename:
        return jsonify({'error': 'Choose an image to upload.'}), 400
    try:
        process_asset_upload(upload, 'thumbnail', request.form.get('crop'), _thumbnail_dir(collection),
                             spec=THUMBNAIL_SPEC)
    except AssetError as e:
        return jsonify({'error': str(e)}), 400
    collection.thumbnail_version = (collection.thumbnail_version or 0) + 1
    collection.updated_at = datetime.utcnow()
    db.session.commit()
    return jsonify(_detail_json(collection))


@api.route('/api/collections/<uuid>/thumbnail', methods=['DELETE'])
@require_perm(P.MANAGE_COLLECTIONS)
def delete_collection_thumbnail(uuid):
    """Remove the uploaded thumbnail, so the first video added stands in again."""
    collection = find_collection(uuid)
    if not collection:
        return _not_found()
    path = _thumbnail_path(collection)
    try:
        path.unlink(missing_ok=True)
    except OSError as e:
        logger.warning(f"Could not remove collection thumbnail {path}: {e}")
    collection.thumbnail_version = 0
    collection.updated_at = datetime.utcnow()
    db.session.commit()
    return jsonify(_detail_json(collection))
