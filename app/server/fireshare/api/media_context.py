"""Moments in a video (moments.py), and what surrounds a video or an image (media_context.py)."""
from functools import wraps

from flask import g, jsonify, Response
from flask_login import current_user

from .. import db, media_context, moments
from ..models import Image, VideoMoment
from . import api
from .comments import _body, _find, _on_video, _own, _refusals, _user


@api.route('/api/video/<video_id>/moments')
@_on_video
def list_moments():
    user = _user()
    return jsonify({'moments': moments.of(g.video, user, _own()), 'can_add': moments.may_edit(user, g.video)})


@api.route('/api/video/<video_id>/moments', methods=['POST'])
@_on_video
@_refusals
def add_moment():
    """{at, text}: a moment of the video's own, by someone who may edit it. A comment that
    starts with a time makes one too, by anyone who may comment."""
    user, body = _user(), _body()
    if not moments.may_edit(user, g.video):
        raise moments.MomentError('Only someone who can edit this video can add moments to it.', 'forbidden', 403)
    m = moments.add(g.video, user, body.get('at'), body.get('text'))
    return jsonify(moments.one_json(m, g.video, user)), 201


def _on_moment(f):
    """g.moment and g.video from a moment's id, for people who may edit the video."""
    @wraps(f)
    def decorated(moment_id):
        g.moment = db.session.get(VideoMoment, moment_id)
        if g.moment is None:
            return Response(status=404)
        g.video, refused = _find(g.moment.video_id)
        if refused:
            return refused
        if not moments.may_edit(_user(), g.video):
            raise moments.MomentError('Only someone who can edit this video can change its moments.', 'forbidden', 403)
        return f()
    return decorated


@api.route('/api/moments/<int:moment_id>', methods=['PUT'])
@_refusals
@_on_moment
def change_moment():
    moments.change(g.moment, g.video, _body())
    return jsonify(moments.one_json(g.moment, g.video, _user()))


@api.route('/api/moments/<int:moment_id>', methods=['DELETE'])
@_refusals
@_on_moment
def delete_moment():
    db.session.delete(g.moment)
    db.session.commit()
    return Response(status=204)


@api.route('/api/video/<video_id>/context')
@_on_video
def video_context():
    """{session, game, collections, file}, as this visitor may see them."""
    if g.video.info is None:
        return Response(status=404)
    return jsonify(media_context.of_video(g.video))


@api.route('/api/image/<image_id>/context')
def image_context(image_id):
    """{session, game, recording, colors}, for whoever may open the image."""
    image = Image.query.filter_by(image_id=image_id).first()
    if image is None or image.info is None:
        return Response(status=404)
    if image.info.private and not current_user.is_authenticated:
        return Response(status=401)
    return jsonify(media_context.of_image(image))
