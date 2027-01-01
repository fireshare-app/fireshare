"""Moments: points in a video worth going to, with a line about each.

There are two kinds. Whoever may edit the video adds their own (VideoMoment). And a comment
that starts with a time ("3:48 that dodge") is one too, under its writer's name. That one is
only ever the comment: nothing is kept for it, so editing or deleting the comment is all it
takes to change it, and comments from before there were moments count as well. Replies don't.

Times are seconds of the video as it plays, as the times in comments are. The time of one that
was added is kept as a second of the original, so it follows what it is about when the video is
cut, and is left out while that part is. A comment's is only what it says, and is left out when
it is past the end.
"""
import re
from datetime import datetime

from . import comments, db, live_streaming as live, permissions
from .models import User, VideoComment, VideoMoment

MAX_TEXT = 100
# How many an editor may add to one video, and how many comments are looked through.
MAX_PER_VIDEO = 200
MAX_COMMENTS = 1000

# "3:48 that dodge", "1:02:03 - the end". The rest must have something in it.
_LEADING = re.compile(r'\s*((?:\d{1,2}:)?\d{1,2}:[0-5]\d)(?=[\s.,!?:;)\-–—])[\s.,!?:;)\-–—]*(?![\s.,!?:;)\-–—])(.+)', re.DOTALL)


class MomentError(comments.CommentError):
    """Why a moment was refused, in words for the person."""


def clock(seconds):
    """228 -> '3:48'."""
    minutes, s = divmod(int(seconds), 60)
    hours, m = divmod(minutes, 60)
    return f'{hours}:{m:02}:{s:02}' if hours else f'{m}:{s:02}'


def length_of(video):
    """How long the video plays, in seconds, or None when it isn't known."""
    info = video.info
    return info._cropped_duration() if info is not None and info.duration else None


def split(text, length=None):
    """(seconds, the rest) of a comment that starts with a time in the video, else (None, text)."""
    m = _LEADING.fullmatch(text or '')
    if m is None:
        return None, text
    at = 0
    for part in m.group(1).split(':'):
        at = at * 60 + int(part)
    return (None, text) if length and at > length else (at, m.group(2))


def clean_at(value, length=None):
    """A time as sent, checked against the video's length."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value < 10 ** 7:
        raise MomentError('Send the time in seconds.')
    if length and value > length:
        raise MomentError(f'The video ends at {clock(length)}.')
    at = round(float(value), 2)
    return min(at, length) if length else at


def _clean_text(value):
    text = permissions.clean_text_field(' '.join(value.split()), MAX_TEXT + 1) if isinstance(value, str) else None
    if not text:
        raise MomentError('Say what happens there.')
    if len(text) > MAX_TEXT:
        raise MomentError(f'A moment can be at most {MAX_TEXT} characters.')
    return text


def may_edit(user, video):
    return user is not None and user.can_modify(video, 'edit')


def _shown_at(moment, video, length):
    """Where the moment is in the video as it plays, or None when that part was cut."""
    at = video.info.played_at(moment.at) if video.info is not None else moment.at
    if at is None or (length and at > length + 0.01):
        return None
    return min(round(at, 2), length) if length else round(at, 2)


def _original_at(video, at):
    return video.info.original_at(at) if video.info is not None else at


def add(video, user, at, text):
    if VideoMoment.query.filter_by(video_id=video.video_id).count() >= MAX_PER_VIDEO:
        raise MomentError(f'A video takes {MAX_PER_VIDEO} moments at most.')
    m = VideoMoment(video_id=video.video_id, at=_original_at(video, clean_at(at, length_of(video))),
                    text=_clean_text(text), user_id=user.id, created_at=datetime.utcnow())
    db.session.add(m)
    db.session.commit()
    return m


def change(moment, video, values):
    """Change what is in values: `at`, `text` or both."""
    if 'at' in values:
        length = length_of(video)
        at = clean_at(values['at'], length)
        # The one it has, sent back with other words, is left exactly as it is.
        if at != _shown_at(moment, video, length):
            moment.at = _original_at(video, at)
    if 'text' in values:
        moment.text = _clean_text(values['text'])
    db.session.commit()


def _json(kind, row, at, text, author, name, can_edit):
    return {
        # An id is unique among its kind: 'video' is changed at /api/moments/<id>, and
        # 'comment' is that comment, at /api/comments/<id>.
        'kind': kind, 'id': row.id, 'at': at, 'text': text,
        'name': live.display_name(author) if author else name,
        'username': author.username if author else None,
        'avatar_url': author.avatar_url() if author else None,
        'can_edit': can_edit,
    }


def one_json(moment, video, user):
    """The moment as in the list. Its `at` is None while its part of the video is cut."""
    author = db.session.get(User, moment.user_id) if moment.user_id is not None else None
    at = _shown_at(moment, video, length_of(video))
    return _json('video', moment, at, moment.text, author, None, may_edit(user, video))


def of(video, user, own=()):
    """Every moment of the video, in the order they come. `own` is as in comments.page."""
    length = length_of(video)
    added = [(m, _shown_at(m, video, length), m.text) for m in VideoMoment.query.filter_by(video_id=video.video_id)]
    found = [f for f in added if f[1] is not None]
    if comments.state_of(comments.VideoPlace(video)) == 'on':
        first = db.func.substr(VideoComment.text, 1, 1)
        said = (VideoComment.query.filter_by(video_id=video.video_id, parent_id=None, deleted=False)
                .filter(first.between('0', '9')).order_by(VideoComment.id).limit(MAX_COMMENTS))
        for c in said:
            at, text = split(c.text, length)
            if at is not None:
                found.append((c, at, text))
    ids = {row.user_id for row, _, _ in found if row.user_id is not None}
    authors = {u.id: u for u in User.query.filter(User.id.in_(ids))} if ids else {}
    editor = may_edit(user, video)
    out = []
    for row, at, text in sorted(found, key=lambda f: (f[1], f[0].created_at)):
        author = authors.get(row.user_id)
        if isinstance(row, VideoMoment):
            out.append(_json('video', row, at, text, author, None, editor))
        else:
            out.append(_json('comment', row, at, text, author, row.name, comments.is_own(user, row, own)))
    return out
