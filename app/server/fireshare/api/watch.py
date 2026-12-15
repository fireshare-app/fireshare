"""How far each account has watched each video.

Collections show which episodes a viewer has already seen and pick up where
they left off. For a signed-in account that lives here, so it follows them to
any device; anonymous visitors keep it in their browser instead.
"""
import math
from datetime import datetime

from flask import jsonify, request
from flask_login import current_user, login_required
from sqlalchemy.exc import IntegrityError

from .. import db
from ..models import Video, VideoWatch, WATCHED_FRACTION
from . import api
from .decorators import json_body

# A position or duration past this is not a real video (a little over a day).
MAX_SECONDS = 100_000


def _seconds(value):
    """A finite, non-negative number of seconds, or None."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if not math.isfinite(value) or value < 0 or value > MAX_SECONDS:
        return None
    return float(value)


def watch_states(user_id, video_ids):
    """{video_id: watch json} for one account, for the videos that have any."""
    if not user_id or not video_ids:
        return {}
    rows = VideoWatch.query.filter(
        VideoWatch.user_id == user_id,
        VideoWatch.video_id.in_(list(video_ids)),
    ).all()
    return {row.video_id: row.json() for row in rows}


def _apply(row, body):
    now = datetime.utcnow()
    duration = _seconds(body.get('duration'))
    if duration:
        row.duration = duration

    if 'watched' in body:
        # Marked by hand from a menu.
        if body['watched']:
            if not row.watched:
                row.watched_at = now
            row.watched = True
            row.position = row.duration or row.position or 0
        else:
            row.watched = False
            row.watched_at = None
            row.position = 0
        return

    position = _seconds(body.get('position'))
    if position is not None:
        if row.duration:
            position = min(position, row.duration)
        row.position = position
    finished = bool(body.get('ended')) or (
        row.duration and (row.position or 0) / row.duration >= WATCHED_FRACTION
    )
    if finished and not row.watched:
        row.watched = True
        row.watched_at = now


@api.route('/api/video/<video_id>/watch', methods=['POST'])
@login_required
@json_body
def record_watch(video_id):
    """Record how far the signed-in account has got through a video.

    Body: {position, duration} while playing (`ended: true` when it finishes),
    or {watched: true|false} to mark it by hand. Answers with the stored state.
    """
    if not db.session.query(Video.query.filter_by(video_id=video_id).exists()).scalar():
        return jsonify({'error': 'Video not found.'}), 404
    return record_watch_for(video_id, request.json_body)


def record_watch_for(video_id, body):
    """record_watch for a video the caller has found: the signed-in account's
    record of it, updated from `body`, as the response."""
    if 'watched' in body and not isinstance(body['watched'], bool):
        return jsonify({'error': 'watched must be true or false.'}), 400

    for attempt in range(2):
        row = VideoWatch.query.filter_by(user_id=current_user.id, video_id=video_id).first()
        if row is None:
            row = VideoWatch(user_id=current_user.id, video_id=video_id, position=0, watched=False)
            db.session.add(row)
        _apply(row, body)
        try:
            db.session.commit()
            return jsonify(row.json())
        except IntegrityError:
            # Two reports for a video not seen before raced to create its row.
            db.session.rollback()
            if attempt:
                raise
