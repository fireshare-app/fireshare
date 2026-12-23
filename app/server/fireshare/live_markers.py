"""Moments marked in a stream (LiveMarker): by the streamer and moderators while it is
live, with the flag on the player or `/marker name` in chat, and by whoever manages the
saved stream afterwards. They show on its seek bar and in a list under it.

offset_ms is on the clock of LiveChatMessage.offset_ms, so markers and the chat replay stay
in step with the video when the stream dropped and came back."""
from datetime import datetime

from . import db, live_streaming as live
from .models import LiveMarker, User

MAX_PER_STREAM = 200
MAX_LABEL = 100


class MarkerError(Exception):
    """A marker that couldn't be made, with a message fit to show whoever asked."""


def clean_label(value):
    return ' '.join(str(value or '').split())[:MAX_LABEL].strip() or None


def may_mark(role, b):
    """Whether someone with this role may mark the stream that is on. One that isn't
    being saved, or no longer recorded, has nothing to mark for."""
    return bool(role in live.MODERATOR_ROLES and b is not None and b.save and b.recording_stopped_at is None
                and live.vods_allowed())


def may_change(user, marker):
    """Whether this account may rename or remove it: whoever manages the saved stream,
    and while it is live the room's moderators."""
    from .models import LiveBroadcast
    b = db.session.get(LiveBroadcast, marker.broadcast_id)
    if b is None or user is None or not getattr(user, 'is_authenticated', False):
        return False
    if live.can_manage_vod(user, b):
        return True
    return b.status == 'live' and live.role_for(user, live.channel_of(b.user_id)) in live.MODERATOR_ROLES


def add(b, offset_ms, label=None, user_id=None):
    if LiveMarker.query.filter_by(broadcast_id=b.id).count() >= MAX_PER_STREAM:
        raise MarkerError(f'A stream takes {MAX_PER_STREAM} markers at most.')
    m = LiveMarker(broadcast_id=b.id, offset_ms=max(0, int(offset_ms)), label=clean_label(label),
                   user_id=user_id, created_at=datetime.utcnow())
    db.session.add(m)
    db.session.commit()
    return m


def of(broadcast_id):
    """A stream's markers, in order."""
    return (LiveMarker.query.filter_by(broadcast_id=broadcast_id)
            .order_by(LiveMarker.offset_ms, LiveMarker.id).all())


def as_json(m):
    """`at` is in seconds of the stream."""
    return {'id': m.id, 'at': m.offset_ms / 1000, 'label': m.label}


def chat_json(markers):
    """Markers as the live chat shows them to moderators, with who made each."""
    names = {u.id: live.display_name(u) for u in
             User.query.filter(User.id.in_({m.user_id for m in markers if m.user_id is not None})).all()} \
        if markers else {}
    return [{**as_json(m), 'by': names.get(m.user_id), 'sent': m.created_at.isoformat() + 'Z'} for m in markers]
