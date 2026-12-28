"""Announcing a stream on Discord.

With Settings > Live streaming > Announce streams on Discord on, and a Discord
webhook set under Settings > Integrations, a stream that is still live
ANNOUNCE_DELAY seconds after it started is posted to the webhook: who is live, the
stream's title and game, a link to the room, and a frame of the stream taken at
that moment.

The frame is attached to the message rather than left for Discord to fetch from a
link, so the post looks right whether or not this server can be reached from the
internet.

A private room is never announced: its link carries the token that opens it.
A stream that drops and comes back within the live service's grace period is the
same broadcast, and is announced once.
"""
import json
import re
import subprocess
import threading
from datetime import datetime
from urllib.parse import quote

from . import db, logger, live_streaming as live
from .webhook_post import post_webhook

ANNOUNCE_DELAY = 15
FRAME_TIMEOUT = 20
POST_TIMEOUT = 15
FRAME_NAME = 'live.jpg'
# Discord's embed colour bar: the red of the LIVE tag.
EMBED_COLOR = 0xE53935
BOT_NAME = 'Fireshare'
BOT_AVATAR = 'https://github.com/fireshare-app/fireshare/raw/develop/app/client/src/assets/logo_square.png'


# Discord reads message content as Markdown, so a display name such as
# "[Free Nitro](https://…)" would post a clickable link. Embed titles and author
# names aren't Markdown, and are left as they are.
_MARKDOWN = re.compile(r'([\\*_~`|\[\]()<>#:-])')


def escape_markdown(text):
    return _MARKDOWN.sub(r'\\\1', text)


def discord_webhook(config):
    return str(((config or {}).get('integrations') or {}).get('discord_webhook_url') or '').strip()


def site_url(app, config):
    """Where this Fireshare is reached from outside: the shareable link domain,
    else DOMAIN, as the new-video posts use. None when neither is set."""
    domain = str(((config or {}).get('ui_config') or {}).get('shareable_link_domain') or '').strip()
    domain = domain or str(app.config.get('DOMAIN') or '').strip()
    if not domain:
        return None
    if not domain.startswith(('http://', 'https://')):
        domain = f'https://{domain}'
    return domain.rstrip('/')


def grab_frame(uid, app=None):
    """One JPEG frame of the room's stream, read from MediaMTX over RTMP on loopback
    with the relay key, as the bucket packager does. None if it can't be read."""
    cmd = [
        'ffmpeg', '-hide_banner', '-nostdin', '-loglevel', 'error',
        '-rtmp_app', live.RTMP_APP,
        '-rtmp_playpath', f'{live.stream_name_for(uid)}?key={live.relay_key(app)}',
        '-rtmp_live', 'live', '-i', f'rtmp://127.0.0.1:{live.RTMP_PORT}',
        '-map', '0:v:0', '-frames:v', '1', '-vf', "scale='min(1280,iw)':-2",
        '-q:v', '3', '-f', 'image2', '-c:v', 'mjpeg', 'pipe:1',
    ]
    try:
        out = subprocess.run(cmd, capture_output=True, timeout=FRAME_TIMEOUT)
    except (OSError, subprocess.SubprocessError):
        return None
    return out.stdout if out.returncode == 0 and out.stdout else None


def message(broadcast, user, site, has_frame):
    """The webhook's JSON: a line of text and one embed."""
    name = live.display_name(user)
    embed = {
        'title': (broadcast.title or f'{name} is live')[:256],
        'color': EMBED_COLOR,
        'timestamp': (broadcast.started_at or datetime.utcnow()).isoformat() + 'Z',
        'footer': {'text': 'Fireshare Live'},
    }
    author = {'name': f'{name} is live'[:256]}
    if site:
        url = f'{site}/live/{quote(user.username)}'
        embed['url'] = url
        author['url'] = url
        avatar = user.avatar_url() if hasattr(user, 'avatar_url') else None
        if avatar:
            author['icon_url'] = f'{site}{avatar}'
    embed['author'] = author
    if broadcast.game:
        embed['fields'] = [{'name': 'Playing', 'value': broadcast.game[:1024], 'inline': True}]
    if has_frame:
        embed['image'] = {'url': f'attachment://{FRAME_NAME}'}
    return {
        'content': f'**{escape_markdown(name)}** is live now',
        'username': BOT_NAME,
        'avatar_url': BOT_AVATAR,
        'embeds': [embed],
        'allowed_mentions': {'parse': []},
    }


def post(webhook, payload, frame):
    if frame:
        files = {'files[0]': (FRAME_NAME, frame, 'image/jpeg')}
        r = post_webhook(webhook, data={'payload_json': json.dumps(payload)}, files=files, timeout=POST_TIMEOUT)
    else:
        r = post_webhook(webhook, json=payload, timeout=POST_TIMEOUT)
    r.raise_for_status()


def _skip(uid, why):
    logger.info(f"Live: not announcing room u{uid} on Discord: {why}")
    return False


def announce(app, uid, broadcast_id):
    """Post the broadcast to Discord if it should be, now. Returns whether it was.
    Every reason it isn't is logged, since nothing else shows it."""
    from .api.helpers import load_config
    from .models import LiveBroadcast
    with app.app_context():
        try:
            try:
                config = load_config()
            except (OSError, ValueError) as e:
                return _skip(uid, f"the settings couldn't be read ({e})")
            webhook = discord_webhook(config)
            if not webhook:
                return _skip(uid, 'no Discord webhook is set under Settings > Integrations')
            if not live.settings(config).get('announce_discord'):
                return _skip(uid, 'Announce streams on Discord was turned off')
            b = db.session.get(LiveBroadcast, broadcast_id)
            if b is None or b.status != 'live':
                return _skip(uid, f'the stream ended before the {ANNOUNCE_DELAY} seconds were up')
            ch = live.channel_of(uid)
            if ch is None:
                return _skip(uid, 'the room is gone')
            if ch.access == 'private':
                return _skip(uid, 'the room is private, and its link would let anyone in')
            if not live.can_stream(ch.user):
                return _skip(uid, 'the account may no longer go live')
            user = ch.user
            frame = grab_frame(uid, app)
            if frame is None:
                logger.info(f"Live: no frame of room u{uid} could be read; announcing it without one")
            # The frame can take a few seconds: the stream may have ended meanwhile.
            db.session.refresh(b)
            if b.status != 'live':
                return _skip(uid, 'the stream ended while its picture was being taken')
            post(webhook, message(b, user, site_url(app, config), bool(frame)), frame)
            logger.info(f"Live: announced room u{uid} on Discord")
            return True
        except Exception as e:
            logger.warning(f"Live: announcing room u{uid} on Discord failed: {e}")
            return False
        finally:
            db.session.remove()


def schedule(app, uid, broadcast_id, delay=ANNOUNCE_DELAY):
    """Announce the broadcast in `delay` seconds, on a thread of its own, so the
    live service's loop never waits on ffmpeg or Discord."""
    t = threading.Timer(delay, announce, args=(app, uid, broadcast_id))
    t.daemon = True
    t.start()
    logger.info(f"Live: announcing room u{uid} on Discord in {delay} seconds")
    return t
