"""Clips of live streams and saved ones (live_clips.py): capturing the last moments of a
stream, making a clip, and the clips in a room."""
from datetime import datetime, timedelta

from flask import current_app, g, jsonify, request, Response, send_file
from flask_login import current_user, login_required

from .. import access, db, live_clips, live_streaming as live, library_video, remote_storage
from ..models import LiveBroadcast, LiveChatMessage, Video, VideoInfo
from . import api
from .decorators import json_body
from .helpers import video_view_counts, viewer_sees_private
from .live_stream import (_browse_closed, _open_broadcast, _pick_game, _requires_live, _requires_room,
                          _requires_vod, _token, _user)

PAGE = 60


def _refused(answer):
    if answer == 'signin':
        return Response(status=401, response='Sign in to clip this.')
    return Response(status=403, response="This room's streams can't be clipped.")


def _error(e):
    return Response(status=e.status, response=str(e))


def _moment(body):
    """The time of the frame the viewer had on screen: `at`, from the stream itself, or
    `behind`, how many seconds behind the stream their player was."""
    now = datetime.utcnow()
    moment = live.parse_mediamtx_time(body.get('at'))
    if moment is None:
        try:
            moment = now - timedelta(seconds=min(600.0, max(0.0, float(body.get('behind') or 0))))
        except (TypeError, ValueError, OverflowError):
            moment = now
    # A player's clock can be off; the stream goes back no further than the recording.
    return min(moment, now)


def _chat_times(capture):
    """When people chatted during a capture, in seconds from its start: a busy chat is
    usually where the moment is."""
    start = int(capture['start'] * 1000)
    rows = (db.session.query(LiveChatMessage.offset_ms)
            .filter(LiveChatMessage.broadcast_id == capture['broadcast_id'], LiveChatMessage.deleted.is_(False),
                    LiveChatMessage.offset_ms.between(start, start + int(capture['duration'] * 1000)))
            .order_by(LiveChatMessage.offset_ms).limit(5000))
    return [(at - start) / 1000 for at, in rows]


def _capture_json(capture):
    return {'id': capture['id'], 'duration': capture['duration'], 'size': capture['size'],
            'start': capture['start'], 'chat': _chat_times(capture), 'video_url': f"/api/live-stream/captures/{capture['id']}/video",
            'strip': {'url': f"/api/live-stream/captures/{capture['id']}/strip", 'frames': live_clips.STRIP_FRAMES}}


@api.route('/api/live-stream/captures', methods=['POST'])
@_requires_live
@_requires_room
@json_body
def make_capture():
    """Keep the last 90 seconds of the stream that is on, before the moment the viewer
    saw, for them to make a clip of."""
    b = _open_broadcast(g.channel.user_id)
    if b is None:
        return Response(status=409, response='The stream has ended.')
    allowed = live_clips.may_clip(_user(), g.channel, b)
    if allowed != 'yes':
        return _refused(allowed)
    try:
        return jsonify(_capture_json(live_clips.capture(current_user, b, _moment(request.json_body)))), 201
    except live_clips.ClipError as e:
        return _error(e)


@api.route('/api/live-stream/captures/<capture_id>/video')
@_requires_live
@login_required
def capture_video(capture_id):
    capture = live_clips.find_capture(capture_id, current_user)
    if capture is None:
        return Response(status=404)
    path = live_clips.capture_file(capture)
    if current_app.config.get('ENVIRONMENT') == 'production':
        resp = Response(status=200)
        resp.headers['X-Accel-Redirect'] = f'/_internal/live-captures/{path.name}'
        resp.headers['Content-Type'] = 'video/mp4'
        return resp
    resp = send_file(path, mimetype='video/mp4', conditional=True)
    resp.headers['Cache-Control'] = 'private, no-store'
    return resp


@api.route('/api/live-stream/captures/<capture_id>/strip')
@_requires_live
@login_required
def capture_strip(capture_id):
    """Frames from across a capture, side by side in one JPEG, for the trim bar."""
    capture = live_clips.find_capture(capture_id, current_user)
    path = live_clips.strip_file(capture) if capture is not None else None
    if path is None:
        return Response(status=404)
    resp = send_file(path, mimetype='image/jpeg')
    resp.headers['Cache-Control'] = 'private, no-store'
    return resp


@api.route('/api/live-stream/captures/<capture_id>', methods=['DELETE'])
@_requires_live
@login_required
def delete_capture(capture_id):
    if live_clips.find_capture(capture_id, current_user) is not None:
        live_clips.drop_capture(capture_id)
    return Response(status=204)


def _make_clip(b, ch, source, duration, size, *, kind, stream_start):
    """Make the clip the request's body describes, and answer with it."""
    body = request.json_body
    start, end = live_clips.read_range(body, duration)
    _, game = _pick_game(body)
    # A private room's clips are private whatever the request says.
    private = (ch is not None and ch.access == 'private') or bool(body.get('private'))
    title = str(body.get('title') or '').strip()[:256] or b.title or 'Untitled stream'
    video_id = live_clips.make(
        current_user, b, source, start, end, title=title, private=private, kind=kind, stream_start=stream_start,
        game_id=game.id if game is not None else None,
        size=int(size * (end - start) / duration) if size and duration else None)
    video = Video.query.filter_by(video_id=video_id).first()
    return jsonify({'video_id': video_id, 'title': title, 'private': private, 'duration': end - start,
                    'can_edit': bool(video and current_user.can_modify(video, 'edit'))}), 201


@api.route('/api/live-stream/captures/<capture_id>/clip', methods=['POST'])
@_requires_live
@login_required
@json_body
def clip_capture(capture_id):
    """Save part of a capture. It works after the stream has ended, and after whoever
    captured it lost the right to clip: they had it when they pressed the button."""
    capture = live_clips.find_capture(capture_id, current_user)
    if capture is None:
        return Response(status=404, response='This moment was kept for an hour, and is gone now.')
    b = db.session.get(LiveBroadcast, capture['broadcast_id'])
    if b is None:
        return Response(status=404, response='The stream was deleted.')
    try:
        made = _make_clip(b, live.channel_of(b.user_id), live_clips.capture_file(capture), capture['duration'],
                          capture['size'], kind='live', stream_start=capture['start'])
    except live_clips.ClipError as e:
        return _error(e)
    live_clips.drop_capture(capture_id)
    return made


@api.route('/api/live-stream/vods/<broadcast_id>/clip', methods=['POST'])
@_requires_live
@_requires_vod
@json_body
def clip_vod(broadcast_id):
    b, ch = g.vod, g.channel
    allowed = live_clips.may_clip(_user(), ch)
    if allowed != 'yes':
        return _refused(allowed)
    source = remote_storage.media_source(remote_storage.vod_local_path(b.id), 'vod', b.id, 'video')
    try:
        return _make_clip(b, ch, source, b.duration, b.file_size, kind='vod', stream_start=0.0)
    except live_clips.ClipError as e:
        return _error(e)


@api.route('/api/live-stream/clip-room')
@_requires_live
@login_required
def clip_room():
    """How many bytes a new clip of this account's may take; null for any number."""
    return jsonify({'free_bytes': library_video.room(current_user)})


# ---------------------------------------------------------------------------
# A room's clips
# ---------------------------------------------------------------------------

@api.route('/api/live-stream/clips')
@_requires_live
@_requires_room
def room_clips():
    """The clips of a room's streams: ?sort=newest or views, a page at a time (?offset=).

    A public room lists the public ones, as the library does, and to each account its
    own private ones too. In a private room every clip is private, and is listed to those
    the room is open to, who are who the stream was for. Behind "Require login to browse"
    a visitor who isn't signed in gets none of a public room's, as with its past streams."""
    ch, user = g.channel, _user()
    manages = live.can_manage_room(user, ch)
    if ch.access != 'private' and _browse_closed(user) and not manages:
        return jsonify({'clips': [], 'total': 0})
    query = live_clips.clips_of(ch).join(VideoInfo, VideoInfo.video_id == Video.video_id)
    if ch.access != 'private' and not manages and not viewer_sees_private():
        mine = Video.uploaded_by == user.id if user is not None else db.false()
        query = query.filter(db.or_(VideoInfo.private.is_(False), mine))
    # One that opens only by its owner's links isn't listed to anyone else.
    rows = [v for v in query.order_by(Video.created_at.desc(), Video.id.desc()).all() if access.may_open(v.info)]
    views = video_view_counts([v.video_id for v in rows])
    if request.args.get('sort') == 'views':
        rows.sort(key=lambda v: -views.get(v.video_id, 0))
    offset = max(0, request.args.get('offset', 0, type=int) or 0)
    clips = []
    for v in rows[offset:offset + PAGE]:
        out = {**v.json(), 'view_count': views.get(v.video_id, 0),
               'source': live_clips.source_json(v, user, _token()),
               'can_edit': bool(user is not None and user.can_modify(v, 'edit')),
               'can_delete': live_clips.may_delete(user, v)}
        if v.info.password_hash:
            out['info']['session_unlocked'] = access.past_password(v.info)
        clips.append(out)
    return jsonify({'clips': clips, 'total': len(rows)})
