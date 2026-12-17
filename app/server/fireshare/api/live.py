"""The HLS routes of live transcoding (see live_transcode.py).

Both answer to the same access check as the video's own files: anyone with the link,
once past the media password when the video has one. A collection streams its
videos through the same responses, by the id of each one's link in it (see
collection_media.py).
"""
from flask import Response, request, send_file

from .. import live_transcode, logger
from ..models import Video
from . import api
from .video import _passes_password_gate


def _video_or_error(video_id):
    video = Video.query.filter_by(video_id=video_id).first()
    if not video or not video.info:
        return None, Response(status=404)
    if not _passes_password_gate(video.video_id):
        return None, Response(status=403, response='Password required')
    return video, None


def playlist_response(video, height):
    try:
        text = live_transcode.playlist(video, height, request.args.get('s'))
    except live_transcode.LiveError as e:
        return Response(status=e.status, response=e.message)
    resp = Response(text, mimetype='application/vnd.apple.mpegurl')
    # It names the source file it is made from, which a crop or a new tone map changes.
    resp.headers['Cache-Control'] = 'no-store'
    return resp


def media_playlist_response(video, height, source_hash):
    try:
        text = live_transcode.media_playlist(video, height, source_hash, request.args.get('s'))
    except live_transcode.LiveError as e:
        return Response(status=e.status, response=e.message)
    resp = Response(text, mimetype='application/vnd.apple.mpegurl')
    resp.headers['Cache-Control'] = 'no-store'
    return resp


def segment_response(video, height, source_hash, n, etag=True):
    """etag False leaves out the ETag, which Werkzeug makes partly from a checksum
    of the file's path, and the path names the video."""
    try:
        path = live_transcode.segment(video, height, source_hash, n, request.args.get('s'))
    except live_transcode.LiveError as e:
        if e.status >= 500:
            logger.info(f"Live transcoding: segment {n} of {video.video_id} {height}p: {e.message}")
        return Response(status=e.status, response=e.message)
    # A segment never changes: a new source file gets a new hash in its path.
    return send_file(path, mimetype='video/mp2t', conditional=True, max_age=3600, etag=etag)


@api.route('/api/video/<video_id>/live/<int:height>p.m3u8')
def live_playlist(video_id, height):
    video, error = _video_or_error(video_id)
    if error:
        return error
    return playlist_response(video, height)


@api.route('/api/video/<video_id>/live/<int:height>p/<source_hash>/index.m3u8')
def live_media_playlist(video_id, height, source_hash):
    video, error = _video_or_error(video_id)
    if error:
        return error
    return media_playlist_response(video, height, source_hash)


@api.route('/api/video/<video_id>/live/<int:height>p/<source_hash>/<int:n>.ts')
def live_segment(video_id, height, source_hash, n):
    video, error = _video_or_error(video_id)
    if error:
        return error
    return segment_response(video, height, source_hash, n)
