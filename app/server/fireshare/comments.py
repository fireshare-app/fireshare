"""Comments and reactions under videos: who may read, write and moderate them.

A video also has comments of their own in each collection it is in, kept apart from the ones
on its page: they are only ever shown in that collection. What is the same for both is here,
and a Place says which of the two it is about.

Only people who may watch a video (access.may_watch) read its comments. Signed-in accounts
write them, and guests under a nickname when the administrator allows it. The video's
uploader, administrators and accounts with "Moderate comments" may delete any comment
under it and time out or ban its writer; those hold in live chat too, as the blocked words
do (moderation.py).

A comment is plain text. Replies are one level deep: a reply to a reply joins the same
thread.
"""
import hashlib
import hmac
import re
from datetime import datetime, timedelta

from flask import current_app
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError

from . import db, live_streaming as live, moderation, permissions
from .models import CollectionComment, User, VideoComment, VideoReaction

MAX_TEXT = 1000
PAGE = 20
# How many comments one person may send in how many seconds.
RATE = ((3, 20), (30, 60 * 60))

# The reactions, in the order they are offered.
KINDS = ('fire', 'laugh', 'wow', 'clap', 'heart', 'skull')

TIMEOUTS = (600, 3600, 86400)


class CommentError(Exception):
    """Why something was refused, in words for the person, with a code and a status."""
    def __init__(self, text, code='comment', status=400):
        super().__init__(text)
        self.code = code
        self.status = status


class VideoPlace:
    """Under a video, on its own page."""
    model = VideoComment
    # What a comment that starts with a time is here: one of the video's moments (moments.py).
    moments = True
    off = 'Comments are off for this video.'

    def __init__(self, video):
        self.video = video
        self.keys = {'video_id': video.video_id}
        # Who moderates here, beside those who moderate everywhere.
        self.run_by = video.uploaded_by
        self.comments_off = bool(video.info and video.info.comments_off)


class CollectionPlace:
    """Under a video in one collection, for the people who may open it there."""
    model = CollectionComment
    moments = False
    off = 'Comments are off in this collection.'

    def __init__(self, link):
        self.video = link.video
        # By the video and not by its link, so they are still there when it is taken out of
        # the collection and put back.
        self.keys = {'collection_id': link.collection_id, 'video_id': link.video_id}
        self.run_by = link.collection.created_by
        self.comments_off = bool(link.collection.comments_off)


def _here(place):
    return place.model.query.filter_by(**place.keys)


def _iso(at):
    return at.isoformat() + 'Z' if at else None


def clean_text(value):
    """A comment's text as it is kept: no control characters, at most one empty line in a
    row. None when nothing is left."""
    text = str(value or '').replace('\r\n', '\n').replace('\r', '\n').replace('\t', ' ')
    text = '\n'.join(permissions.clean_text_field(line, MAX_TEXT + 1) or '' for line in text.split('\n'))
    return re.sub(r'\n{3,}', '\n\n', text).strip() or None


# ---------------------------------------------------------------------------
# Who may do what
# ---------------------------------------------------------------------------

def state_of_collection(collection):
    return _state(collection.comments_off)


def _state(off):
    if not moderation.settings()['comments']:
        return 'disabled'
    return 'off' if off else 'on'


def state_of(place):
    """'on'; 'off' when they were turned off for this video, or this collection; 'disabled'
    when the server has none at all."""
    return _state(place.comments_off)


def moderates(user, place):
    """Whether this account moderates the comments here: the video's uploader does on its
    page, and whoever made the collection does in it."""
    return user is not None and (moderation.is_moderator(user, permissions.MODERATE_COMMENTS)
                                 or place.run_by == user.id)


def is_own(user, comment, own=()):
    """Whether this visitor wrote the comment: the account that did, or the guest whose
    browser did (`own`, the ids its session remembers writing)."""
    if user is not None:
        return comment.user_id == user.id
    return comment.user_id is None and comment.id in own


def may_delete(user, comment, place, author, own=()):
    """Their own, or any as a moderator; but only an administrator or whoever runs the place
    deletes an administrator's."""
    if is_own(user, comment, own):
        return True
    if user is None:
        return False
    if not moderates(user, place):
        return False
    return user.admin or place.run_by == user.id or not (author is not None and author.admin)


def may_restrict(user, comment, place, author):
    """Whether they may time out or ban the comment's writer. It holds everywhere, so
    nobody does it to an administrator, and only an administrator to a moderator."""
    if user is None or not moderates(user, place) or comment.user_id == user.id:
        return False
    if comment.user_id is None:
        return bool(comment.ip)
    return moderation.may_restrict_account(user, author)


def writer_state(user, ip):
    """What stops this visitor from commenting: None, 'signin', or their timeout or ban
    as {kind, until}."""
    if user is None and not moderation.settings()['guests_can_comment']:
        return 'signin'
    if user is not None and moderation.is_moderator(user):
        return None
    return moderation.restriction_for(user.id if user else None, ip)


def _check_rate(user, ip):
    def sent(model, since):
        who = model.user_id == user.id if user else db.and_(model.user_id.is_(None), model.ip == ip)
        return model.query.filter(who, model.created_at > since).count()

    now = datetime.utcnow()
    for most, seconds in RATE:
        since = now - timedelta(seconds=seconds)
        if sum(sent(model, since) for model in (VideoComment, CollectionComment)) >= most:
            raise CommentError('You’re commenting too fast. Wait a moment and try again.', 'rate', 429)


def _check_words(user, place, text):
    if moderates(user, place):
        return
    if moderation.blocked(text, moderation.settings()['blocked_words']):
        raise CommentError('That comment has a word this server blocks. Change it and try again.', 'blocked')


def _checked_text(user, place, value):
    text = clean_text(value)
    if text is None:
        raise CommentError('Write something first.')
    if len(text) > MAX_TEXT:
        raise CommentError(f'A comment can be at most {MAX_TEXT} characters.')
    _check_words(user, place, text)
    return text


def _tagged(video, value, at):
    """The text with the time it is about in front, unless it starts with one already."""
    text = clean_text(value)
    if at is None or text is None:
        return value
    from . import moments
    length = moments.length_of(video)
    at = moments.clean_at(at, length)
    return text if moments.split(text, length)[0] is not None else f'{moments.clock(at)} {text}'


# ---------------------------------------------------------------------------
# Comments
# ---------------------------------------------------------------------------

def add(place, user, ip, text, parent_id=None, guest_name=None, at=None):
    """A new comment by this account, or by a guest under `guest_name`. `at` tags it to that
    second of the video, which is the same as starting the text with the time (moments.py)."""
    if state_of(place) != 'on':
        raise CommentError(place.off, 'off', 409)
    stopped = writer_state(user, ip)
    if stopped == 'signin':
        raise CommentError('Sign in to comment.', 'signin', 401)
    if stopped:
        raise CommentError('You can’t comment right now.', stopped['kind'], 403)
    name = live.display_name(user) if user else moderation.guest_name(guest_name)
    text = _checked_text(user, place, _tagged(place.video, text, at))
    parent = None
    if parent_id is not None:
        parent = _here(place).filter_by(id=parent_id).first() if isinstance(parent_id, int) else None
        if parent is None:
            raise CommentError('The comment you’re replying to is gone.', 'gone', 409)
        if parent.parent_id is not None:
            parent = db.session.get(place.model, parent.parent_id)
        if parent is None or parent.deleted:
            raise CommentError('The comment you’re replying to is gone.', 'gone', 409)
    _check_rate(user, ip)
    c = place.model(**place.keys, parent_id=parent.id if parent else None, user_id=user.id if user else None,
                    name=name[:64], ip=None if user else ip, text=text, created_at=datetime.utcnow())
    db.session.add(c)
    db.session.commit()
    return c


def edit(comment, place, user, text, ip=None, own=()):
    """Change one's own comment. A guest changes the ones their browser wrote (`own`),
    while guests may still comment."""
    if not is_own(user, comment, own):
        raise CommentError('You can only edit your own comments.', 'forbidden', 403)
    if state_of(place) != 'on':
        raise CommentError(place.off, 'off', 409)
    if writer_state(user, None if user else ip):
        raise CommentError('You can’t comment right now.', 'restricted', 403)
    text = _checked_text(user, place, text)
    if text != comment.text:
        comment.text = text
        comment.edited_at = datetime.utcnow()
        db.session.commit()


def remove(comment):
    """Delete a comment. One with replies keeps its place, empty, until they are gone."""
    model = type(comment)
    if model.query.filter_by(parent_id=comment.id).count():
        comment.deleted = True
        comment.text = ''
        comment.name = ''
        comment.user_id = comment.ip = None
    else:
        parent = db.session.get(model, comment.parent_id) if comment.parent_id else None
        db.session.delete(comment)
        db.session.flush()
        if parent is not None and parent.deleted and not model.query.filter_by(parent_id=parent.id).count():
            db.session.delete(parent)
    db.session.commit()


def restrict(comment, place, user, seconds=None):
    """Time out a comment's writer, or ban them without `seconds`. A ban takes what they
    said here with it, as in live chat. Returns the restriction, and how many
    comments went."""
    r = moderation.restrict(comment.user_id, comment.ip, comment.name, seconds, by=user.id)
    if seconds is not None:
        return r, 0
    model = place.model
    who = (model.user_id == comment.user_id if comment.user_id is not None
           else db.and_(model.user_id.is_(None), model.ip == comment.ip))
    # Replies first, so a thread of only theirs goes whole.
    ids = [c.id for c in _here(place).filter(who).order_by(model.parent_id.is_(None), model.id)]
    for cid in ids:
        c = db.session.get(model, cid)
        if c is not None:
            remove(c)
    return r, len(ids)


def count(place):
    return _here(place).filter_by(deleted=False).count()


def collection_counts(collection):
    """{video id: how many comments it has in this collection}, for those with any."""
    return dict(db.session.query(CollectionComment.video_id, func.count(CollectionComment.id))
                .filter_by(collection_id=collection.id, deleted=False).group_by(CollectionComment.video_id).all())


def _as_json(c, place, user, authors, own=()):
    out = {'id': c.id, 'parent_id': c.parent_id, 'at': _iso(c.created_at)}
    if c.deleted:
        return {**out, 'deleted': True}
    from . import moments
    author = authors.get(c.user_id)
    role = ('guest' if c.ip else 'user') if author is None else moderation.badge(author)
    return {
        **out, 'text': c.text, 'edited': c.edited_at is not None,
        # The second of the video it is about, when it starts with a time: such a comment
        # is one of the video's moments.
        'moment': (moments.split(c.text, moments.length_of(place.video))[0]
                   if place.moments and c.parent_id is None else None),
        'name': live.display_name(author) if author else c.name,
        'username': author.username if author else None,
        'avatar_url': author.avatar_url() if author else None,
        'role': role,
        'uploader': author is not None and author.id == place.run_by,
        'can_edit': is_own(user, c, own),
        'can_delete': may_delete(user, c, place, author, own),
        'can_restrict': may_restrict(user, c, place, author),
    }


def _with_authors(rows):
    ids = {c.user_id for c in rows if c.user_id is not None}
    return {u.id: u for u in User.query.filter(User.id.in_(ids))} if ids else {}


def author_of(comment):
    """The account that wrote it, or None for a guest's or a deleted account's."""
    return _with_authors([comment]).get(comment.user_id)


def one_json(c, place, user, own=()):
    return _as_json(c, place, user, _with_authors([c]), own)


def page(place, user, oldest=False, after=None, own=()):
    """A page of a place's threads, newest first unless `oldest`, each with its replies
    in the order they were written. `after` is the last thread of the page before.
    Returns (threads, whether there are more)."""
    model = place.model
    q = _here(place).filter_by(parent_id=None)
    if after is not None:
        q = q.filter(model.id > after if oldest else model.id < after)
    rows = q.order_by(model.id.asc() if oldest else model.id.desc()).limit(PAGE + 1).all()
    more, rows = len(rows) > PAGE, rows[:PAGE]
    replies = model.query.filter(model.parent_id.in_([c.id for c in rows])).order_by(model.id).all() if rows else []
    authors = _with_authors(rows + replies)
    threads = {c.id: {**_as_json(c, place, user, authors, own), 'replies': []} for c in rows}
    for r in replies:
        threads[r.parent_id]['replies'].append(_as_json(r, place, user, authors, own))
    return list(threads.values()), more


# ---------------------------------------------------------------------------
# Reactions
# ---------------------------------------------------------------------------

def visitor_id(ip):
    """What a guest's reactions are kept under: their address, scrambled with the server's
    key, so that clearing cookies doesn't make them somebody new."""
    key = str(current_app.config['SECRET_KEY']).encode()
    return hmac.new(key, f'reaction:{ip}'.encode(), hashlib.sha256).hexdigest()[:32]


def _mine(user, ip):
    return VideoReaction.user_id == user.id if user else VideoReaction.visitor == visitor_id(ip)


def may_react(user, ip):
    """Signed-in accounts, and guests where they may comment; not while banned."""
    if user is None:
        conf = moderation.settings()
        if not (conf['comments'] and conf['guests_can_comment']):
            return False
    r = None if user is not None and moderation.is_moderator(user) else \
        moderation.restriction_for(user.id if user else None, ip)
    return not (r and r['kind'] == 'ban')


def reactions(video_id, user, ip):
    """{kind: [how many, whether one is this visitor's]}, for those anyone used."""
    counts = db.session.query(VideoReaction.kind, func.count()).filter_by(video_id=video_id) \
        .group_by(VideoReaction.kind).all()
    mine = {r.kind for r in VideoReaction.query.filter(VideoReaction.video_id == video_id, _mine(user, ip))}
    got = dict(counts)
    return {k: [got[k], k in mine] for k in KINDS if got.get(k)}


def react(video_id, user, ip, kind, on):
    """Put this visitor's reaction on a video, or take it off."""
    if kind not in KINDS:
        raise CommentError('Unknown reaction.')
    if not may_react(user, ip):
        raise CommentError('Sign in to react.' if user is None else 'You can’t react right now.', 'signin', 403)
    row = VideoReaction.query.filter(VideoReaction.video_id == video_id, VideoReaction.kind == kind,
                                     _mine(user, ip)).first()
    if on and row is None:
        db.session.add(VideoReaction(video_id=video_id, kind=kind, user_id=user.id if user else None,
                                     visitor=None if user else visitor_id(ip)))
    elif not on and row is not None:
        db.session.delete(row)
    try:
        db.session.commit()
    except IntegrityError:
        # Pressed twice at once: it is there, which is what was asked.
        db.session.rollback()
