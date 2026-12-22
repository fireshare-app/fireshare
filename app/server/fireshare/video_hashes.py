"""The other hashes a video's file is known by.

A video's id is the hash of the first 16 MB of its file (util.video_id), and making a
file faststart rewrites those bytes. Two things then know the video by a hash that is
not its id:

- An upload is remuxed before it is hashed (api/upload.py), so its id is the kept
  file's. The file as the uploader has it hashes differently: a client that asks
  "have you got this?" by its own file's hash (/api/upload/token/exists), or uploads
  a file the library holds from before uploads were remuxed, has to be told yes.
- A video remuxed by the Library tool (faststart_library) keeps its id, and its file
  now hashes to something else. A scan that hashes it again (its modified time
  changed, or it was moved) has to find the video it is, not add a new one.

Each such hash is a row here pointing at the video's id. A row whose video is gone
finds nothing, so stale ones are harmless; forget() removes a deleted video's.
"""
from . import db
from .models import Video, VideoHash


def remember(file_hash, video_id):
    """Know the video by this hash of its file too. The caller commits."""
    if not file_hash or file_hash == video_id:
        return
    row = db.session.get(VideoHash, file_hash)
    if row is None:
        db.session.add(VideoHash(hash=file_hash, video_id=video_id))
    else:
        row.video_id = video_id


def find(file_hash):
    """The video a file with this hash is: the one with that id, else the one known by
    that hash. None when the library has neither."""
    if not file_hash:
        return None
    video = Video.query.filter_by(video_id=file_hash).order_by(Video.id).first()
    if video is None:
        row = db.session.get(VideoHash, file_hash)
        if row is not None:
            video = Video.query.filter_by(video_id=row.video_id).order_by(Video.id).first()
    return video


def known():
    """{hash: video id} of every row, for a scan to look hashes up in."""
    return {row.hash: row.video_id for row in VideoHash.query.all()}


def forget(video_id):
    """Drop a deleted video's hashes. The caller commits."""
    VideoHash.query.filter_by(video_id=video_id).delete()
