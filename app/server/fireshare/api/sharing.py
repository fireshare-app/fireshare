"""Share links that end, and "Only links I create" (see access.py).

A link is /s/<token>. It opens the video's Watch page, with the token in ?share=, until it
expires or is turned off. Whoever may edit a video makes and sees all of its links.
"""
import secrets
from datetime import datetime, timedelta, timezone

from flask import jsonify, redirect, request
from flask_login import current_user, login_required

from .. import access, db, features, live_clips
from ..models import ShareLink, Video
from . import api
from .helpers import post_held_webhooks, withhold_collection_links
from .misc import share_card

# About 60 bits: short enough to read out, far too many to guess at.
TOKEN_LENGTH = 10
_ALPHABET = 'ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789'
MAX_LINKS = 50
MAX_NAME = 100
MAX_LIFE = timedelta(days=5 * 366)


def _new_token():
    return ''.join(secrets.choice(_ALPHABET) for _ in range(TOKEN_LENGTH))


def _own_video(video_id):
    video = Video.query.filter_by(video_id=video_id).first()
    if video is None or video.info is None:
        return None, (jsonify({'message': 'Video not found'}), 404)
    if not current_user.can_modify(video, 'edit'):
        return None, (jsonify({'message': 'You can only share your own uploads this way.'}), 403)
    return video, None


def _off():
    """The answer while share links are off for the server (ENABLE_SHARE_LINKS)."""
    return jsonify({'message': 'Share links are turned off on this server.', 'code': 'off'}), 403


def _link_json(link):
    state = 'off' if link.revoked_at else 'expired' if link.expires_at <= datetime.utcnow() else 'on'
    return {
        'id': link.id, 'name': link.name, 'path': f'/s/{link.token}', 'state': state, 'views': link.views,
        # UTC, and saying so, for the browser to tell the time left by.
        'created_at': link.created_at.isoformat() + 'Z',
        'ended_at': min(link.revoked_at or link.expires_at, link.expires_at).isoformat() + 'Z',
    }


def _sharing_json(video):
    """The links still working first, newest first in each part."""
    links = ShareLink.query.filter_by(video_id=video.video_id).order_by(ShareLink.id.desc()).all()
    links = sorted((_link_json(link) for link in links), key=lambda link: link['state'] != 'on')
    return {'links': links, 'links_only': video.info.links_only, 'private': bool(video.info.private),
            # False with ENABLE_SHARE_LINKS=false: no new links, and no switching to them only.
            'allowed': features.enabled('share_links')}


@api.route('/s/<token>')
def open_share_link(token):
    link = access.live_share(token)
    video = Video.query.filter_by(video_id=link.video_id).first() if link else None
    if video is None or video.info is None:
        # The same for one that never was, so that trying tokens tells nothing.
        return redirect('/link-ended', code=302)
    access.remember_share(link)
    response = share_card(video, share=link.token)
    # Asked again each time, or it would open from the browser's cache after it ended.
    return response, 200, {'Cache-Control': 'no-store', 'Referrer-Policy': 'same-origin'}


@api.route('/api/video/<video_id>/share-links', methods=['GET'])
@login_required
def share_links(video_id):
    video, error = _own_video(video_id)
    return error or jsonify(_sharing_json(video))


@api.route('/api/video/<video_id>/share-links', methods=['POST'])
@login_required
def create_share_link(video_id):
    """{hours} or {until} (an ISO time), and a {name} only those who edit the video see."""
    video, error = _own_video(video_id)
    if error:
        return error
    if not features.enabled('share_links'):
        return _off()
    body = request.get_json(silent=True) or {}
    now = datetime.utcnow()
    try:
        if body.get('until'):
            until = datetime.fromisoformat(str(body['until']).replace('Z', '+00:00'))
            expires = until.astimezone(timezone.utc).replace(tzinfo=None) if until.tzinfo else until
        else:
            expires = now + timedelta(hours=float(body.get('hours')))
    except (TypeError, ValueError, OverflowError):
        return jsonify({'message': 'Choose how long the link works for.'}), 400
    if expires <= now:
        return jsonify({'message': 'That time has already passed.'}), 400
    if expires > now + MAX_LIFE:
        return jsonify({'message': 'A link can work for five years at most.'}), 400
    working = ShareLink.query.filter(ShareLink.video_id == video_id, ShareLink.revoked_at.is_(None),
                                     ShareLink.expires_at > now).count()
    if working >= MAX_LINKS:
        return jsonify({'message': f'A video can have {MAX_LINKS} links at a time. Turn one off first.'}), 409
    link = ShareLink(token=_new_token(), video_id=video_id, created_by=current_user.id, created_at=now,
                     expires_at=expires, name=str(body.get('name') or '').strip()[:MAX_NAME] or None)
    db.session.add(link)
    db.session.commit()
    return jsonify({'link': _link_json(link), **_sharing_json(video)}), 201


@api.route('/api/video/<video_id>/share-links/<int:link_id>', methods=['DELETE'])
@login_required
def end_share_link(video_id, link_id):
    """Turn a link off for good; one that has ended already is taken off the list."""
    video, error = _own_video(video_id)
    if error:
        return error
    link = ShareLink.query.filter_by(id=link_id, video_id=video_id).first()
    if link is not None:
        if link.revoked_at is None and link.expires_at > datetime.utcnow():
            link.revoked_at = datetime.utcnow()
        else:
            db.session.delete(link)
        db.session.commit()
    return jsonify(_sharing_json(video))


@api.route('/api/video/<video_id>/link-access', methods=['PUT'])
@login_required
def set_link_access(video_id):
    """{access}: 'links' closes the video's own link and takes it off the feed; 'anyone'
    opens it again, and puts it back on the feed if that is where it was."""
    video, error = _own_video(video_id)
    if error:
        return error
    wanted = (request.get_json(silent=True) or {}).get('access')
    if wanted not in ('links', 'anyone'):
        return jsonify({'message': 'access must be links or anyone'}), 400
    # Opening a video again always works: nobody is left with one they can't reach.
    if wanted == 'links' and not video.info.links_only and not features.enabled('share_links'):
        return _off()
    info, published = video.info, False
    if wanted == 'links' and not info.links_only:
        info.link_access = 'links-p' if info.private else 'links'
        if not info.private:
            withhold_collection_links([video_id])
        info.private = True
    elif wanted == 'anyone' and info.links_only:
        published = info.link_access == 'links' and not live_clips.must_stay_private(current_user, video)
        info.link_access = None
        info.private = not published
    db.session.commit()
    access.lock_poster(video_id, info.links_only)
    if published:
        post_held_webhooks([video_id])
    return jsonify(_sharing_json(video))
