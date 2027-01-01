"""Comments and reactions under videos, on their own pages and in collections (comments.py), and the list of who is timed out or
banned, which they share with live chat."""
from functools import wraps

from flask import g, jsonify, request, Response, session
from flask_login import current_user

from .. import access, comments, db, live_streaming as live, moderation
from ..ip_whitelist import get_client_ip
from ..models import LiveChatRestriction, Video
from . import api
from .collection import link_unlocked
from .collection_media import _open


def _user():
    return current_user._get_current_object() if current_user.is_authenticated else None


# A guest has no account to own a comment, so their browser's session remembers the ones
# it wrote: they can edit and delete those until the session ends or they clear cookies.
# The two kinds are numbered apart, so each is remembered apart.
_GUEST_COMMENTS = {comments.VideoPlace: 'guest_comments', comments.CollectionPlace: 'guest_collection_comments'}
_GUEST_COMMENTS_KEPT = 100


def _own():
    """The ids of the comments of this kind that this browser wrote as a guest; none for an
    account."""
    if current_user.is_authenticated:
        return frozenset()
    kept = session.get(_GUEST_COMMENTS[type(g.place)])
    return frozenset(n for n in kept if isinstance(n, int)) if isinstance(kept, list) else frozenset()


def _remember_own(comment):
    if comment.user_id is None:
        session[_GUEST_COMMENTS[type(g.place)]] = (sorted(_own()) + [comment.id])[-_GUEST_COMMENTS_KEPT:]


def _refusals(f):
    """Say why something was refused, for the page to show where it happened."""
    @wraps(f)
    def decorated(*args, **kwargs):
        try:
            return f(*args, **kwargs)
        except (comments.CommentError, moderation.NameRefused) as e:
            db.session.rollback()
            return jsonify({'message': str(e), 'code': e.code}), e.status
    return decorated


def _find(video_id):
    """The video, or the answer for one this visitor may not see."""
    video = Video.query.filter_by(video_id=video_id).first()
    if video is None:
        return None, Response(status=404)
    if not access.may_watch(video_id):
        return None, Response(status=403)
    return video, None


def _on_video(f):
    """g.video and g.place from the address, for people who may watch it."""
    @wraps(f)
    def decorated(video_id, *args, **kwargs):
        g.video, refused = _find(video_id)
        if refused:
            return refused
        g.place = comments.VideoPlace(g.video)
        return f(*args, **kwargs)
    return decorated


def _in_collection(f):
    """g.place from the address of a video in a collection, and g.comment from that of a
    comment under it, for people who may watch it there. The video goes by its link's id, as
    everything a collection's page asks for does (collection_media.py)."""
    @wraps(f)
    def decorated(uuid, link_id, comment_id=None):
        link, refused = _open(uuid, link_id)
        if refused:
            return refused
        if not link_unlocked(link):
            return Response(status=403)
        g.place = comments.CollectionPlace(link)
        if comment_id is not None:
            g.comment = g.place.model.query.filter_by(id=comment_id, deleted=False, **g.place.keys).first()
            if g.comment is None:
                return Response(status=404)
        return f()
    return decorated


def _on_comment(f):
    """g.comment and g.place from a comment's id, for people who may watch the video."""
    @wraps(f)
    def decorated(comment_id, *args, **kwargs):
        g.comment = db.session.get(comments.VideoPlace.model, comment_id)
        if g.comment is None or g.comment.deleted:
            return Response(status=404)
        video, refused = _find(g.comment.video_id)
        if refused:
            return refused
        g.place = comments.VideoPlace(video)
        return f(*args, **kwargs)
    return decorated


def _body():
    body = request.get_json(silent=True)
    return body if isinstance(body, dict) else {}


def _page():
    """A page of a place's comments, and with the first one what the page needs to know:
    how many there are, and what this visitor may do."""
    user, place = _user(), g.place
    state = comments.state_of(place)
    after = request.args.get('after', type=int)
    out = {'state': state, 'comments': [], 'more': False}
    if state == 'on':
        out['comments'], out['more'] = comments.page(place, user, request.args.get('sort') == 'oldest', after, _own())
        out['total'] = comments.count(place)
        out['stopped'] = comments.writer_state(user, get_client_ip())
    if after is None:
        out['me'] = {'name': live.display_name(user), 'avatar_url': user.avatar_url()} if user else None
    return out, after is None


@api.route('/api/video/<video_id>/comments')
@_on_video
def list_comments():
    """A page of a video's comments, and with the first one its reactions."""
    out, first = _page()
    if first:
        user, ip = _user(), get_client_ip()
        out['reactions'] = comments.reactions(g.video.video_id, user, ip)
        out['can_react'] = comments.may_react(user, ip)
    return jsonify(out)


def _add():
    body, user = _body(), _user()
    c = comments.add(g.place, user, get_client_ip(), body.get('text'), body.get('parent_id'), body.get('name'),
                     body.get('at'))
    _remember_own(c)
    return jsonify(comments.one_json(c, g.place, user, _own())), 201


def _edit():
    comments.edit(g.comment, g.place, _user(), _body().get('text'), get_client_ip(), _own())
    return jsonify(comments.one_json(g.comment, g.place, _user(), _own()))


def _delete():
    if not comments.may_delete(_user(), g.comment, g.place, comments.author_of(g.comment), _own()):
        return Response(status=403, response="You can't delete that comment.")
    comments.remove(g.comment)
    return Response(status=204)


def _restrict():
    body, user = _body(), _user()
    if not comments.may_restrict(user, g.comment, g.place, comments.author_of(g.comment)):
        raise comments.CommentError("You can't moderate that person.", 'rank', 403)
    seconds = None if body.get('ban') is True else body.get('seconds')
    if body.get('ban') is not True and seconds not in comments.TIMEOUTS:
        raise comments.CommentError('Unknown timeout.')
    r, removed = comments.restrict(g.comment, g.place, user, seconds)
    return jsonify({'id': r.id, 'removed': removed})


@api.route('/api/video/<video_id>/comments', methods=['POST'])
@_on_video
@_refusals
def add_comment():
    return _add()


@api.route('/api/comments/<int:comment_id>', methods=['PUT'])
@_on_comment
@_refusals
def edit_comment():
    return _edit()


@api.route('/api/comments/<int:comment_id>', methods=['DELETE'])
@_on_comment
def delete_comment():
    return _delete()


@api.route('/api/comments/<int:comment_id>/restrict', methods=['POST'])
@_on_comment
@_refusals
def restrict_commenter():
    """Time out ({seconds}) or ban ({ban: true}) a comment's writer, here and in live chat."""
    return _restrict()


# The same in a collection: only for those who may open the video there, and never on the
# video's own page.
_COLLECTION = '/api/collections/<uuid>/videos/<link_id>/comments'


@api.route(_COLLECTION)
@_in_collection
def list_collection_comments():
    return jsonify(_page()[0])


@api.route(_COLLECTION, methods=['POST'])
@_in_collection
@_refusals
def add_collection_comment():
    return _add()


@api.route(f'{_COLLECTION}/<int:comment_id>', methods=['PUT'])
@_in_collection
@_refusals
def edit_collection_comment():
    return _edit()


@api.route(f'{_COLLECTION}/<int:comment_id>', methods=['DELETE'])
@_in_collection
def delete_collection_comment():
    return _delete()


@api.route(f'{_COLLECTION}/<int:comment_id>/restrict', methods=['POST'])
@_in_collection
@_refusals
def restrict_collection_commenter():
    return _restrict()


@api.route('/api/video/<video_id>/reactions', methods=['PUT'])
@_on_video
@_refusals
def react():
    """{kind, on}: put this visitor's reaction on the video or take it off."""
    body, user, ip = _body(), _user(), get_client_ip()
    comments.react(g.video.video_id, user, ip, body.get('kind'), body.get('on') is not False)
    return jsonify(comments.reactions(g.video.video_id, user, ip))


# ---------------------------------------------------------------------------
# Timeouts and bans, in force under every video and in every chat
# ---------------------------------------------------------------------------

@api.route('/api/restrictions')
def list_restrictions():
    """Everyone timed out or banned, for moderators and streamers. Anyone else sees the
    ones they made: an uploader moderates their own videos."""
    user = _user()
    if user is None:
        return Response(status=403)
    rows = sorted(moderation.active_restrictions(), key=lambda r: r.created_at, reverse=True)
    if not moderation.sees_all(user):
        rows = [r for r in rows if r.created_by == user.id]
    return jsonify([{
        'id': r.id, 'kind': r.kind, 'name': r.name, 'guest': r.user_id is None,
        'until': r.until.isoformat() + 'Z' if r.until else None, 'created_at': r.created_at.isoformat() + 'Z',
        # A streamer sees every one (they hold in every room) but lifts only their own.
        'can_lift': moderation.may_lift(user, r),
    } for r in rows])


@api.route('/api/restrictions/<int:rid>', methods=['DELETE'])
def lift_restriction(rid):
    """Lift a timeout or ban. The live service tells a chatter on its next look
    (live_service.py _check_restrictions), a couple of seconds on."""
    user, r = _user(), db.session.get(LiveChatRestriction, rid)
    if user is None or (r is not None and not moderation.may_lift(user, r)):
        return Response(status=403, response="You can't lift that one.")
    if r is not None:
        db.session.delete(r)
        db.session.commit()
    return Response(status=204)
