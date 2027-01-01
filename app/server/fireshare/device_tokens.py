"""Signing in from Hearth, and what a signed-in device may do.

The app holds a bearer token, "fsd_" and 256 random bits, one for each device
(models.AppSession). It isn't a cookie, so no website can have a browser send it.

A token works only on the routes in ALLOWED. Every other route refuses it, whoever's it
is: the ones that run the server (settings, accounts, files, stream keys, upload tokens,
two-factor) stay on the website, so a token taken from an administrator's PC can't take
the server over. REFUSED names every one of those, and a test fails while a route is in
neither list, so one added later is a decision and not an accident.
"""
import hashlib
import re
import secrets
from datetime import datetime, timedelta

from flask import g, jsonify, request

from . import db
from . import permissions as perms

PREFIX = 'fsd_'
TOKEN_RE = re.compile(r'^fsd_[A-Za-z0-9_-]{43}$')
# A device not used for this long is signed out, and every device after a year.
IDLE = timedelta(days=60)
LIFETIME = timedelta(days=365)
# last_used_at is written at most this often: it is on every request.
TOUCH = timedelta(minutes=5)
MAX_DEVICES = 25
DEVICE_NAME_MAX = 64


def _now():
    return datetime.utcnow()


def hash_token(token):
    return hashlib.sha256(token.encode('utf-8')).hexdigest()


def issue(user, name, ip):
    """Sign a device in: its AppSession and the raw token, which is never kept. The
    account's least recently used device is signed out past MAX_DEVICES."""
    from .models import AppSession
    token = PREFIX + secrets.token_urlsafe(32)
    now = _now()
    session = AppSession(user_id=user.id, name=perms.clean_text_field(name, DEVICE_NAME_MAX) or 'Hearth',
                         token_hash=hash_token(token), created_at=now, last_used_at=now,
                         last_ip=(ip or '')[:64], expires_at=now + LIFETIME)
    db.session.add(session)
    db.session.flush()
    extra = (AppSession.query.filter_by(user_id=user.id)
             .order_by(AppSession.last_used_at.desc(), AppSession.id.desc()).offset(MAX_DEVICES).all())
    for old in extra:
        db.session.delete(old)
    return session, token


def bearer(header):
    """The device token in an Authorization header; None when it holds something else."""
    scheme, _, token = (header or '').partition(' ')
    token = token.strip()
    return token if scheme.lower() == 'bearer' and token.startswith(PREFIX) else None


def session_for(token):
    """The AppSession this token is for, while it and its account are good."""
    from .models import AppSession, User
    if not isinstance(token, str) or not TOKEN_RE.match(token):
        return None, None
    session = AppSession.query.filter_by(token_hash=hash_token(token)).first()
    if session is None or not is_current(session):
        return None, None
    user = db.session.get(User, session.user_id)
    if user is None or user.disabled:
        return None, None
    return session, user


def is_current(session, now=None):
    now = now or _now()
    return session.expires_at > now and session.last_used_at > now - IDLE


def touch(session, ip):
    now = _now()
    if now - session.last_used_at >= TOUCH:
        session.last_used_at = now
        session.last_ip = (ip or '')[:64]
        db.session.commit()


# ---------------------------------------------------------------------------
# Which routes a device token opens
# ---------------------------------------------------------------------------

# By endpoint. None: every method the route takes. Otherwise only these.
ALLOWED = {
    # The app's own
    'api.app_info': None, 'api.app_login': None, 'api.app_login_mfa': None, 'api.app_me': None,
    'api.app_server_name': None, 'api.app_server_picture': None, 'api.app_own_picture': None,
    'api.app_capture': None, 'api.app_logout': None, 'api.app_sessions': None, 'api.app_end_session': None,
    'api.look_at_invite': None, 'api.accept_invite': None, 'api.app_signup': None, 'api.app_signup_check': None,
    'api.server_invites': None, 'api.revoke_server_invite': None, 'api.switch_server_invite': None,
    'api.list_rooms': None, 'api.create_room': None, 'api.change_room': None, 'api.order_rooms': None,
    'api.hearth_settings': None,
    'api.room_messages': None, 'api.room_pins': None, 'api.join_voice': None, 'api.share_to_room': None, 'api.watch_room': None,
    'api.remove_from_voice': None, 'api.check_voice': None,
    'api.private_about': None, 'api.private_register': None, 'api.private_remove': None, 'api.private_devices': None,
    'api.private_claim': None, 'api.private_approve': None, 'api.private_who': None, 'api.private_block': None,
    'api.private_file_begin': None, 'api.private_file': None, 'api.private_file_data': None, 'api.private_file_got': None,
    # Browsing
    'api.config': ('GET',), 'api.health': None,
    'api.get_videos': None, 'api.get_public_videos': None, 'api.get_video_dates': None,
    'api.get_videos_by_date': None, 'api.get_video_suggestions': None,
    'api.get_random_video': None, 'api.get_random_public_video': None,
    'api.get_images': None, 'api.get_public_images': None,
    'api.get_games': ('GET',), 'api.get_game_videos': None, 'api.get_game_images': None, 'api.get_game_asset': None,
    'api.get_tags': None, 'api.get_tag_videos': None, 'api.get_tag_images': None,
    'api.get_folders': None, 'api.get_folder': None, 'api.get_folder_videos': None, 'api.get_folder_images': None,
    'api.get_folder_by_path': None,
    'api.list_collections': None, 'api.get_collection': None, 'api.get_collection_thumbnail': None,
    'api.collection_video_media': None, 'api.collection_video_poster': None, 'api.collection_video_view': None,
    'api.collection_video_watch': None, 'api.unlock_collection': None, 'api.collection_video_unlock': None,
    'api.collection_media_nginx_auth': None,
    # Watching
    'api.handle_video_details': None, 'api.get_video': None, 'api.get_video_poster': None,
    'api.get_original_video': None, 'api.remote_video_content': None, 'api.get_video_views': None,
    'api.add_video_view': None, 'api.record_watch': None, 'api.unlock_video': None,
    'api.get_audio_track': None, 'api.ask_audio_track': None, 'api.get_video_audio': None,
    'api.nginx_video_auth': None, 'api.nginx_audio_track_auth': None,
    'api.live_playlist': None, 'api.live_media_playlist': None, 'api.live_segment': None,
    'api.list_comments': None, 'api.add_comment': None, 'api.edit_comment': None, 'api.delete_comment': None,
    'api.react': None, 'api.list_moments': None, 'api.add_moment': None, 'api.change_moment': None,
    'api.delete_moment': None, 'api.video_context': None, 'api.image_context': None,
    'api.serve_image': None, 'api.serve_image_original': None, 'api.serve_image_thumbnail': None,
    'api.get_image_details': None, 'api.get_image_views': None, 'api.add_image_view': None,
    # Changing what the account may change; each route checks whose it is
    'api.update_image_details': None, 'api.delete_video': None, 'api.delete_image': None,
    'api.get_video_game': None, 'api.link_video_to_game': None, 'api.unlink_video_from_game': None,
    'api.get_image_game': None, 'api.link_image_game': None, 'api.unlink_image_game': None,
    'api.get_video_tags': None, 'api.add_tag_to_video': None, 'api.remove_tag_from_video': None,
    'api.add_image_tag': None, 'api.remove_image_tag': None, 'api.search_steamgrid': None,
    'api.get_steamgrid_assets': None, 'api.create_game': None, 'api.create_tag': None,
    # Uploading
    'api.upload_video': None, 'api.upload_videoChunked': None, 'api.upload_image': None, 'api.app_upload_parts': None, 'api.app_known_file': None,
    'api.get_upload_folders': None, 'api.get_image_upload_folders': None, 'api.upload_room': None,
    # Profiles
    'api.get_user_profile': None, 'api.get_user_videos': None, 'api.get_user_images': None,
    'api.get_user_games': None, 'api.get_user_avatar': ('GET',), 'api.get_user_banner': ('GET',),
    'api.update_own_profile': None, 'api.upload_own_avatar': None, 'api.delete_own_avatar': None,
    'api.upload_own_banner': None, 'api.delete_own_banner': None,
    # Moderating: the same timeouts and bans as live chat and comments
    'api.list_restrictions': None, 'api.lift_restriction': None,
}

# By prefix of the path, then by endpoint for what is left.
REFUSED_PATHS = ('/api/admin/', '/api/manual/', '/api/integration', '/api/live-stream/', '/api/mfa/',
                 '/api/account/upload-tokens', '/api/upload/token', '/api/quick', '/api/trash',
                 '/api/folder-rules', '/api/image-folder-rules', '/api/folder-suggestions',
                 '/api/editor/', '/api/renders', '/quick', '/q/')
REFUSED = frozenset({
    'static', 'main.index', 'auth.login', 'auth.login_mfa', 'auth.logout', 'auth.loggedin',
    'api.change_own_password', 'api.request_account', 'api.check_setup_password_token', 'api.redeem_setup_password',
    'api.join_page', 'api.hearth_page', 'api.image_metadata', 'api.video_metadata', 'api.profile_metadata', 'api.open_share_link',
    'api.create_collection', 'api.update_collection', 'api.delete_collection', 'api.order_collection',
    'api.upload_collection_thumbnail', 'api.delete_collection_thumbnail', 'api.add_collection_videos',
    'api.remove_collection_video', 'api.collection_member_options', 'api.collection_video_live_playlist',
    'api.collection_video_live_segment', 'api.collection_video_live_media_playlist',
    'api.restrict_commenter', 'api.rss_feed', 'api.folder_size', 'api.update_folder',
    'api.delete_game', 'api.update_game_asset', 'api.create_custom_game', 'api.update_custom_game',
    'api.ignore_suggested_game', 'api.get_image_folder_rules', 'api.move_image', 'api.move_video', 'api.delete_media',
    'api.get_release_notes', 'api.get_releases', 'api.get_game_scan_status', 'api.get_steamgrid_asset_options',
    'api.storage', 'api.usage', 'api.update_tag', 'api.delete_tag', 'api.bulk_assign_tag', 'api.bulk_remove_tag',
    'api.test_discord_webhook', 'api.test_webhook', 'api.get_public_upload_folders',
    'api.get_public_image_upload_folders', 'api.upload_image_public', 'api.public_upload_video',
    'api.public_upload_videoChunked', 'api.user_last_seen_version', 'api.delete_user_avatar',
    'api.delete_user_banner', 'api.clip_source', 'api.crop_tonemap', 'api.editor_state', 'api.filmstrip',
    'api.set_link_access', 'api.audio_peaks', 'api.upload_custom_poster', 'api.delete_custom_poster',
    'api.start_render', 'api.check_render', 'api.revert_edit', 'api.share_links', 'api.create_share_link',
    'api.end_share_link', 'api.tonemap_frames', 'api.tonemap_preview', 'api.nginx_video_auth_admin',
    'api.tonemap_capabilities', 'api.clear_corrupt_status', 'api.get_video_game_suggestion',
    'api.reject_game_suggestion', 'api.get_corrupt_videos', 'api.clear_all_corrupt_status',
})


def refused(rule):
    """Whether this route (a werkzeug Rule) is on the list of the ones no device token opens."""
    return rule.endpoint in REFUSED or rule.rule.startswith(REFUSED_PATHS)


def allows(endpoint, method):
    if endpoint not in ALLOWED:
        return False
    methods = ALLOWED[endpoint]
    return methods is None or method in methods or (method == 'HEAD' and 'GET' in methods)


# What the app asks before it has a token. With ENABLE_HEARTH=false these are refused too.
SIGNING_IN = frozenset({'api.app_login', 'api.app_login_mfa', 'api.look_at_invite', 'api.accept_invite',
                        'api.app_signup', 'api.app_signup_check'})


def init_app(app, login_manager):
    """Have a device token say who a request is from. A request that carries one is only
    ever from that device: a login cookie sent with it counts for nothing, and a token
    that is no longer good is refused and not treated as a visitor's."""
    from . import hearth
    from .ip_whitelist import get_client_ip

    @app.before_request
    def _device_token():
        token = bearer(request.headers.get('Authorization'))
        g.app_session = None
        # Not a 401, which has the app forget its sign-in: it works again once Hearth does.
        if (token is not None or request.endpoint in SIGNING_IN) and hearth.refused():
            # 404 for signing in, which the page an invite opens takes for one that doesn't work.
            return jsonify({'error': 'Hearth is turned off on this server.'}), 403 if token is not None else 404
        if token is None:
            return None
        session, user = session_for(token)
        if session is None:
            return jsonify({'error': 'This device is signed out. Sign in again.', 'signed_out': True}), 401
        if not allows(request.endpoint, request.method):
            return jsonify({'error': 'Hearth can\'t do that. Use the website.'}), 403
        g.app_session = session
        # Flask-Login keeps who the request is from here; set, it reads no cookie.
        g._login_user = user
        touch(session, get_client_ip())
        return None
