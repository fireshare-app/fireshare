import json
import time
from datetime import datetime
from pathlib import Path

import requests as http_requests
from flask import current_app, jsonify, request, Response, render_template, redirect
from flask_login import login_required, current_user
from sqlalchemy import func, text

from .. import access, db, logger, moderation, quick_share, signup, storage_usage, upload_limits, website
from ..models import Image, ImageView, Video, VideoInfo, VideoView
from ..cli import send_discord_webhook, send_generic_webhook, fill_webhook_placeholders, GENERIC_WEBHOOK_SAMPLE_VALUES
from . import api
from .decorators import admin_required, browse_login_required
from .helpers import bearer_token_is, get_steamgriddb_api_key, in_library, load_config, public_base_url, share_video_source


# Cache for local app version and release list (persists until server restart)
_local_version_cache = {'version': None}
_release_cache = {'releases': None, 'fetched_at': 0}


def _get_local_version():
    """Get the locally installed app version from package.json. Cached until server restart."""
    if _local_version_cache['version']:
        return _local_version_cache['version']

    try:
        environment = current_app.config['ENVIRONMENT']
        package_json_path = '/app/package.json'
        if environment == "dev":
            # Find package.json relative to this file: app/server/fireshare/api/ -> app/client/package.json
            api_dir = Path(__file__).parent
            package_json_path = api_dir.parent.parent.parent / 'client' / 'package.json'

        with open(package_json_path, 'r') as f:
            package_data = json.load(f)
            _local_version_cache['version'] = package_data.get('version', '')
            return _local_version_cache['version']
    except Exception as e:
        logger.error(f"Failed to read local version from package.json: {e}")
        return None


def _fetch_releases():
    """Fetch and cache GitHub releases (up to 10). Cache expires after 12 hours."""
    cache_ttl = 12 * 60 * 60  # 12 hours
    if _release_cache['releases'] and (time.time() - _release_cache['fetched_at']) < cache_ttl:
        return _release_cache['releases']

    try:
        response = http_requests.get(
            'https://api.github.com/repos/fireshare-app/fireshare/releases',
            headers={'Accept': 'application/vnd.github.v3+json'},
            params={'per_page': 10},
            timeout=10
        )
        response.raise_for_status()
        releases = response.json()

        if not releases:
            return []

        _release_cache['releases'] = [
            {
                'version': r.get('tag_name', '').lstrip('v'),
                'name': r.get('name', ''),
                'body': r.get('body', ''),
                'published_at': r.get('published_at', ''),
                'html_url': r.get('html_url', '')
            }
            for r in releases
        ]
        _release_cache['fetched_at'] = time.time()
        return _release_cache['releases']

    except http_requests.RequestException as e:
        logger.error(f"Failed to fetch GitHub releases: {e}")
        return []


def _fetch_release_notes():
    """Return the latest release as a single dict (used by auth endpoint)."""
    releases = _fetch_releases()
    return releases[0] if releases else None


@api.route('/w/<video_id>')
def video_metadata(video_id):
    video = Video.query.filter_by(video_id=video_id).first()
    domain = f"https://{current_app.config['DOMAIN']}" if current_app.config['DOMAIN'] else ""
    # The page says why, for one whose own link is closed (access.may_open).
    if video and (video.info is None or access.may_open(video.info)):
        return share_card(video)
    else:
        return redirect('{}/watch/{}'.format(domain, video_id), code=302)


def share_card(video, share=None):
    """The page a shared link opens: what other sites make its card from, and the way on to
    the Watch page. With `share`, the ShareLink's token, the card's own addresses carry it."""
    derived_dir = Path(current_app.config["PROCESSED_DIRECTORY"], "derived", video.video_id)
    poster_file = "custom_poster.webp" if (derived_dir / "custom_poster.webp").exists() else "poster.jpg"
    password_protected = bool(video.info and video.info.password_hash)
    src, src_type, src_width, src_height = share_video_source(video)
    return render_template('metadata.html', video=video.json(), domain=public_base_url(), poster_file=poster_file,
                           password_protected=password_protected, video_src=src, video_type=src_type,
                           video_width=src_width, video_height=src_height, share=share)


@api.route('/api/config')
def config():
    config = load_config()
    # Return ui_config plus specific app_config settings that are needed publicly
    public_config = config["ui_config"].copy()
    public_config["allow_public_game_tag"] = config.get("app_config", {}).get("allow_public_game_tag", False)
    public_config["allow_public_upload"] = (config.get("app_config", {}).get("allow_public_upload", False)
                                            and website.shows_visitors_library(config))
    # Whether the login page offers a form for an account: "off", "approval" or "open" (signup.py).
    public_config["account_signup"] = signup.mode(config)
    public_config["account_requests"] = public_config["account_signup"] != signup.OFF
    # Who can use the website, and what the others see (website.py).
    access, front = website.read(config)
    public_config["website"] = {"access": access, "front": front}
    # Whether people without an account can upload here, and whether they do it on another site.
    quick = quick_share.settings(config)
    public_config["quick_share"] = {"enabled": quick["enabled"], **quick_share.elsewhere(quick)}
    public_config["allow_public_folder_selection"] = config.get("app_config", {}).get("allow_public_folder_selection", False)
    public_config["transcoding_enabled"] = current_app.config.get('ENABLE_TRANSCODING', False)
    # The heights live transcoding offers, for the player to list the ones a video
    # has no copy of. None when it is off.
    from .. import live_transcode
    live_heights = live_transcode.offered_heights(config.get('transcoding') or {})
    public_config["live_transcode"] = {"heights": live_heights} if live_heights else None
    # Whether a key is set (config.json or the env var), never the key itself:
    # the Games page uses it to tell an admin to add one when it has nothing to show.
    public_config["steamgriddb_configured"] = bool(get_steamgriddb_api_key())
    # Whether the server streams live (not with ENABLE_LIVE_STREAMING=false). Without it the
    # Live page only says so, with the operator's reason if they gave one. Whether someone is streaming comes from /api/live-stream/status.
    from .. import live_streaming
    public_config["live_streaming_enabled"] = live_streaming.enabled()
    public_config["live_streaming_off_message"] = live_streaming.off_message()
    # Whether Hearth, the desktop app, is "on", "off", or "unset" while nobody has turned it on:
    # what the setup wizard and Settings show of it, and whether administrators have a page
    # for what is sent there.
    from .. import hearth
    public_config["hearth"] = hearth.state(config)
    # Whether streams may be kept as VODs (ENABLE_LIVE_VODS): Settings hides the
    # VOD options when they may not.
    public_config["live_vods_allowed"] = live_streaming.vods_allowed()
    # The features a deployment turned off (features.py): the pages hide them.
    from .. import features
    public_config["features"] = features.all_features()
    # How many days deleted media stays in the trash; 0 when it is deleted for good.
    # Deleting asks first only then.
    from .. import trash
    public_config["comments_enabled"] = moderation.settings(config)['comments']
    public_config["trash_days"] = trash.retention_days()
    # The largest file an upload may be, for the upload dialogs to say so before sending
    # one that would be refused. None is any size.
    public_config["max_upload_bytes"] = upload_limits.max_bytes()
    # The largest picture an uploaded video may have: {width, height, label}. None is any.
    public_config["max_upload_resolution"] = upload_limits.resolution_limit()
    # The largest video that edits well on this server, for the upload dialog to recommend.
    # None when any does.
    public_config["best_for_editing"] = upload_limits.best_for_editing()
    public_config["share_site_name"] = current_app.config['SHARE_SITE_NAME']
    return public_config


@api.route('/api/release-notes')
def get_release_notes():
    """
    Fetch latest release notes from GitHub, with 24-hour caching.
    Also returns whether the current user should see the dialog.
    """
    release_data = _fetch_release_notes()

    if not release_data:
        return jsonify({'error': 'No releases found'}), 404

    # Check if user should see the dialog (server-side decision)
    show_dialog = False
    if current_user.is_authenticated:
        show_dialog = current_user.last_seen_version != release_data['version']

    return jsonify({
        **release_data,
        'show_dialog': show_dialog
    })


@api.route('/api/releases')
def get_releases():
    """Return a paginated list of GitHub releases from cache."""
    try:
        limit = min(int(request.args.get('limit', 3)), 10)
        offset = max(int(request.args.get('offset', 0)), 0)
    except (ValueError, TypeError):
        return jsonify({'error': 'Invalid parameters'}), 400

    releases = _fetch_releases()
    total = len(releases)
    page = releases[offset:offset + limit]

    return jsonify({
        'releases': page,
        'total': total,
        'offset': offset,
        'limit': limit,
        'has_more': offset + limit < total,
    })


@api.route('/api/user/last-seen-version', methods=["PUT"])
@login_required
def user_last_seen_version():
    """
    Update the last seen version for the current user.
    Called when user dismisses the release notes dialog.
    """
    data = request.get_json()
    version = data.get('version') if data else None
    if not version:
        return Response(status=400, response='Version is required.')

    old_version = current_user.last_seen_version
    current_user.last_seen_version = version
    db.session.commit()
    logger.info(f"User '{current_user.username}' last_seen_version updated: {old_version} -> {version}")
    return jsonify({'last_seen_version': version})


@api.route('/api/feed/rss')
@browse_login_required()
def rss_feed():
    # Base URL for API calls (backend)
    backend_domain = f"https://{current_app.config['DOMAIN']}" if current_app.config['DOMAIN'] else request.host_url.rstrip('/')

    # URL for viewing (frontend)
    # If we are on localhost:5000, the user wants both the link and video to point to the public dev port (3000)
    frontend_domain = backend_domain
    if "localhost:3001" in frontend_domain:
        frontend_domain = frontend_domain.replace("localhost:3001", "localhost:3000")
    elif "127.0.0.1:3001" in frontend_domain:
        frontend_domain = frontend_domain.replace("127.0.0.1:3001", "localhost:3000")

    # Load custom RSS config if it exists
    rss_title = "Fireshare Feed"
    rss_description = "Latest videos from Fireshare"
    try:
        rss_config = load_config().get("rss_config", {})
        rss_title = rss_config.get("title", rss_title)
        rss_description = rss_config.get("description", rss_description)
    except Exception:
        pass

    # Only show public and available videos
    videos = Video.query.join(VideoInfo).filter(
        VideoInfo.private.is_(False),
        Video.available.is_(True),
        *in_library(VideoInfo),
    ).order_by(Video.created_at.desc()).limit(50).all()

    rss_items = []
    for video in videos:
        # Construct URLs
        link = f"{frontend_domain}/w/{video.video_id}"
        # Point both player link and video stream to the frontend port (3000) as requested
        video_url = f"{frontend_domain}/api/video?id={video.video_id}"
        poster_url = f"{frontend_domain}/api/video/poster?id={video.video_id}"

        # XML escaping for description and title is handled by Jinja2 by default,
        # but we should ensure dates are in RFC 822 format.
        item = {
            'title': video.info.title if video.info else video.video_id,
            'link': link,
            'description': video.info.description if video.info and video.info.description else f"Video: {video.info.title if video.info else video.video_id}",
            'pubDate': video.created_at.strftime('%a, %d %b %Y %H:%M:%S +0000') if video.created_at else '',
            'guid': video.video_id,
            'enclosure': {
                'url': video_url,
                'type': 'video/mp4'  # Or appropriate mimetype
            },
            'media_thumbnail': poster_url
        }
        rss_items.append(item)

    now_str = datetime.utcnow().strftime('%a, %d %b %Y %H:%M:%S +0000')

    return Response(
        render_template('rss.xml', items=rss_items, domain=frontend_domain, now=now_str, feed_title=rss_title, feed_description=rss_description),
        mimetype='application/rss+xml'
    )


@api.route('/api/test-discord-webhook', methods=['POST'])
@admin_required
def test_discord_webhook():
    data = request.get_json()
    webhook_url = data.get('webhook_url')
    video_url = data.get('video_url', 'https://fireshare.test.worked')

    if not webhook_url:
        return jsonify({"error": "No Discord Webhook URL provided"}), 400
    try:
        result = send_discord_webhook(webhook_url, video_url)
        if result and isinstance(result, dict):
            if result.get("status") == "success":
                return jsonify({"message": "Discord Webhook sent successfully!"}), 200
            else:
                return jsonify({"error": result.get("message", "Unknown discord error")}), 500
        else:
            return jsonify({"error": "Webhook function did not return a valid response object"}), 500
    except Exception as e:
        print(f"DEBUG ERROR: {str(e)}")
        return jsonify({"error": f"Internal Server Error: {str(e)}"}), 500


@api.route('/api/test-webhook', methods=['POST'])
@admin_required
def test_webhook():
    data = request.get_json()
    webhook_url = data.get('webhook_url')
    video_url = data.get('video_url') or GENERIC_WEBHOOK_SAMPLE_VALUES['video_url']

    if not webhook_url:
        return jsonify({"error": "No Webhook URL provided"}), 400
    try:
        # Sample values stand in for a real video's, so the test shows each
        # placeholder filled
        payload = fill_webhook_placeholders(
            data.get('payload'),
            {**GENERIC_WEBHOOK_SAMPLE_VALUES, 'video_url': video_url},
        )
        result = send_generic_webhook(webhook_url, video_url, payload)
        if result.get("status") == "success":
            return jsonify({"message": "Webhook sent successfully!"}), 200
        else:
            return jsonify({"error": result.get("message")}), 500
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@api.route('/api/health')
def health():
    """Liveness and readiness check for container orchestrators and uptime monitors.

    200 when the API can reach its database, 503 when it cannot. Needs no login and
    says nothing about the library, so it is safe to leave open.
    """
    try:
        db.session.execute(text('SELECT 1'))
    except Exception as e:
        logger.warning(f"Health check failed: {e}")
        return jsonify({'status': 'error'}), 503
    return jsonify({'status': 'ok'})


def _usage_token_ok():
    """True when the request carries the USAGE_API_TOKEN as a bearer token."""
    return bearer_token_is(current_app.config.get('USAGE_API_TOKEN'))


@api.route('/api/usage')
def usage():
    """Storage, library size and view counts, for monitoring and hosting dashboards.

    Open to a signed-in admin, or to a request with
    "Authorization: Bearer <USAGE_API_TOKEN>" when that variable is set.
    Bytes served to viewers are not counted here; measure them at the proxy. With
    live streaming on, `live` has the streams on the air now and the last 7 and 30
    days' streams, streaming time and watching time (live_streaming.usage_summary).
    """
    is_admin = current_user.is_authenticated and current_user.admin
    if not is_admin and not _usage_token_ok():
        return Response(status=401, response='Admin login or usage token required.')
    storage = storage_usage.summary(refresh=request.args.get('refresh') == '1')
    out = {
        'storage': {k: storage[k] for k in (
            'used_bytes', 'limit_bytes', 'videos_bytes', 'derived_bytes', 'images_bytes',
            'vods_bytes', 'quick_bytes', 'private_bytes', 'remote_bytes', 'used_percent')},
        'library': {
            'videos': Video.query.filter_by(available=True).count(),
            'images': Image.query.filter_by(available=True).count(),
        },
        'views': {
            'videos': db.session.query(func.count(VideoView.id)).scalar() or 0,
            'images': db.session.query(func.count(ImageView.id)).scalar() or 0,
        },
    }
    from .. import live_streaming
    if live_streaming.enabled():
        # Streams on the air now, and how much was streamed and watched lately.
        out['live'] = live_streaming.usage_summary()
    return jsonify(out)


@api.after_request
def after_request(response):
    response.headers.add('Accept-Ranges', 'bytes')
    return response
