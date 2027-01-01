"""Who can use the website, and what everyone else sees.

access: `everyone`, `accounts` (people with one), or `admins` (administrators only, with
Hearth, the desktop app, for everybody else). front: what the others get instead of the
library: the sign-in page (`login`), the upload page (`quick_share`) or how to get Hearth
(`hearth`).

Direct links (a video, an image, a shared folder, a live room) open for anyone whatever this
says, and so does Quick Share while it is on.

Before these two there were "Require sign-in to browse" (app_config.require_login_to_browse) and
"Visitors only see Quick Share" (quick_share.only). A config.json that has only those goes by
them, as do their variables (env_settings.apply), and saving the new ones writes the old ones
as well (keep_old), so an older version started on the same data isn't opened up.

With `admins` a cookie is worth something for administrators only. Everyone else's request is a
visitor's, on the routes in VISITORS, and refused on any that isn't there. Signed in, they also
have OWN_ACCOUNT, as Hearth can't change a password. What Hearth sends has a device's token, and
is not touched by any of this (device_tokens.py).
"""
from flask import current_app, g, jsonify, request
from flask_login import current_user

from . import hearth, quick_share

ACCESS = EVERYONE, ACCOUNTS, ADMINS = ('everyone', 'accounts', 'admins')
FRONTS = LOGIN, QUICK_SHARE, HEARTH = ('login', 'quick_share', 'hearth')


def read(config):
    """(access, front) by this config, as read with the variables applied. front is never one
    that is turned off."""
    from .constants import DEFAULT_CONFIG
    config = config if isinstance(config, dict) else {}
    app = config.get('app_config') if isinstance(config.get('app_config'), dict) else {}
    quick = quick_share.clean(config.get(quick_share.SECTION))
    access, front = app.get('website_access'), app.get('website_front_page')
    if access not in ACCESS:
        old = app.get('require_login_to_browse', DEFAULT_CONFIG['app_config']['require_login_to_browse'])
        access = ACCOUNTS if old or (quick['enabled'] and quick['only']) else EVERYONE
    if front not in FRONTS:
        front = QUICK_SHARE if quick['only'] else LOGIN
    if (front == QUICK_SHARE and not quick['enabled']) or (front == HEARTH and hearth.refused()):
        front = LOGIN
    return access, front


def now():
    """(access, front) as config.json has them, parsed again only when the file changes: every
    request asks.

    While it can't be read (damaged, or caught as something else writes it) the last answer
    stands, or administrators only before there has been one: a gate that opened whenever a
    read failed would show a private library to anyone who asked at that moment. A failed read
    isn't kept, so the next request tries again."""
    from . import env_settings
    cache = current_app.extensions.setdefault('fireshare_website', {'file': None, 'value': None})
    path = current_app.config['PATHS']['data'] / 'config.json'
    try:
        stat = path.stat()
        file = (stat.st_mtime_ns, stat.st_ino, stat.st_size)
        if cache['file'] != file:
            cache.update(value=read(env_settings.read_config(path)), file=file)
    except (OSError, ValueError, AttributeError):
        return cache['value'] or (ADMINS, LOGIN)
    return cache['value']


def admins_only():
    return now()[0] == ADMINS


def shows_visitors_library(config):
    """Whether people without an account can be let upload to the library, by this config: not
    where all they see is a page of its own, nor on a website for administrators."""
    access, front = read(config)
    return access == EVERYONE or (access == ACCOUNTS and front == LOGIN)


def wrong(config):
    """What is wrong with these settings in a config about to be saved, or None."""
    from .server_invites import clean_link
    app = config.get('app_config')
    if not isinstance(app, dict):
        return None
    if app.get('website_access') not in (None, *ACCESS):
        return f'website_access must be one of {", ".join(ACCESS)}.'
    if app.get('website_front_page') not in (None, *FRONTS):
        return f'website_front_page must be one of {", ".join(FRONTS)}.'
    link = app.get('hearth_page_invite')
    if link and clean_link(link) != link:
        return 'hearth_page_invite must be the end of a permanent invite link.'
    return None


def keep_old(config):
    """config (what a settings save writes) with the settings these two replaced set to match."""
    app = config.get('app_config')
    if not isinstance(app, dict):
        return config
    if app.get('website_access') in ACCESS:
        app['require_login_to_browse'] = app['website_access'] != EVERYONE
    if app.get('website_front_page') in FRONTS:
        quick = config.get(quick_share.SECTION)
        config[quick_share.SECTION] = {**(quick if isinstance(quick, dict) else {}),
                                       'only': app['website_front_page'] == QUICK_SHARE and app.get('website_access') != EVERYONE}
    return config


# ---------------------------------------------------------------------------
# Administrators only: what is left for everyone else
# ---------------------------------------------------------------------------

# By endpoint. None: every method the route takes. Otherwise only these.
VISITORS = {
    # The pages themselves, and what they ask first
    'static': None, 'main.index': None, 'api.config': None, 'api.health': None, 'auth.loggedin': None,
    # Signing in, and an account's setup link
    'auth.login': None, 'auth.login_mfa': None, 'auth.logout': None,
    'api.check_setup_password_token': None, 'api.redeem_setup_password': None, 'api.request_account': None,
    # Hearth: its page, invites, and signing in, which it does before it has a token
    'api.hearth_page': None, 'api.join_page': None, 'api.look_at_invite': None, 'api.accept_invite': None,
    'api.app_info': None, 'api.app_login': None, 'api.app_login_mfa': None,
    'api.app_signup': None, 'api.app_signup_check': None,
    # Quick Share, each a no while it is off
    'api.quick_share_page': None, 'api.quick_share_card': None, 'api.quick_share_file': None,
    'api.quick_share_info': None, 'api.quick_share_lookup': None, 'api.quick_share_details': None,
    'api.quick_share_begin': None, 'api.quick_share_part': None, 'api.quick_share_finish': None,
    'api.quick_share_rename': None, 'api.quick_share_delete': None, 'api.quick_share_view': None,
    'api.quick_share_report': None,
    # A link to a video
    'api.video_metadata': None, 'api.open_share_link': None, 'api.handle_video_details': ('GET',),
    'api.get_video': None, 'api.get_video_poster': None, 'api.get_original_video': None,
    'api.remote_video_content': None, 'api.get_video_audio': None, 'api.get_video_views': None,
    'api.add_video_view': None, 'api.record_watch': None, 'api.unlock_video': None,
    'api.get_audio_track': None, 'api.ask_audio_track': None,
    'api.nginx_video_auth': None, 'api.nginx_audio_track_auth': None,
    'api.live_playlist': None, 'api.live_media_playlist': None, 'api.live_segment': None,
    'api.get_video_game': None, 'api.get_video_tags': None, 'api.get_game_asset': None,
    # Nothing for a visitor here: the page asks, and goes without
    'api.get_video_suggestions': None,
    # Comments, where guests may write them. Nobody is signed in on these pages.
    'api.list_comments': None, 'api.add_comment': None, 'api.edit_comment': None, 'api.delete_comment': None,
    'api.react': None, 'api.list_moments': None, 'api.video_context': None,
    # To an image
    'api.image_metadata': None, 'api.get_image_details': None, 'api.serve_image': None,
    'api.serve_image_original': None, 'api.serve_image_thumbnail': None, 'api.get_image_views': None,
    'api.add_image_view': None, 'api.get_image_game': None,
    'api.image_context': None,
    # To a shared folder or collection
    'api.get_folder': None, 'api.get_folder_videos': None, 'api.get_folder_images': None,
    'api.get_collection': None, 'api.get_collection_thumbnail': None, 'api.unlock_collection': None,
    'api.collection_video_media': None, 'api.collection_video_poster': None, 'api.collection_video_view': None,
    'api.collection_video_watch': None, 'api.collection_video_unlock': None, 'api.collection_media_nginx_auth': None,
    'api.collection_video_live_playlist': None, 'api.collection_video_live_media_playlist': None,
    'api.collection_video_live_segment': None,
    'api.list_collection_comments': None, 'api.add_collection_comment': None,
    'api.edit_collection_comment': None, 'api.delete_collection_comment': None,
    # To a live room or a saved stream, with chat where guests may
    'api.live_stream_status': None, 'api.ask_for_quality': None, 'api.chat_ticket': None,
    'api.get_vod': None, 'api.get_vod_chat': None, 'api.vod_video': None, 'api.vod_poster': None,
    'api.get_emotes': None, 'api.emote_image': None, 'api.room_clips': None, 'api.list_vods': None,
    # The people on those pages. A link to someone's page only sends a visitor on.
    'api.profile_metadata': None,
    'api.get_user_avatar': ('GET',), 'api.get_user_banner': ('GET',),
}

# For whoever is signed in, as themselves.
OWN_ACCOUNT = frozenset({
    'auth.loggedin', 'auth.logout', 'api.change_own_password',
    'auth.mfa_status', 'auth.mfa_setup', 'auth.mfa_confirm', 'auth.mfa_disable',
})

# These look at a key of their own and never at a cookie, but for usage, which takes an
# administrator's as well.
OWN_KEY = frozenset({
    'api.token_upload', 'api.token_upload_check', 'api.token_upload_chunked', 'api.token_upload_exists',
    'api.token_upload_options', 'api.usage', 'api.mediamtx_auth',
    'api.integration_info', 'api.start_import', 'api.import_status', 'api.list_accounts', 'api.put_profile',
    'api.remove_profile', 'api.link_account', 'api.unlink_account', 'api.remove_import', 'api.remove_credit',
    'api.what_is_gone',
})


def open_to_visitors(endpoint, method):
    if endpoint not in VISITORS:
        return False
    methods = VISITORS[endpoint]
    return methods is None or method in methods or (method in ('HEAD', 'OPTIONS') and 'GET' in methods)


def init_app(app, login_manager):
    """After device_tokens.init_app, which says whether a device sent this."""

    @app.before_request
    def _administrators_only():
        # No endpoint: there is no such route, which it goes on to say.
        if g.app_session is not None or request.endpoint is None or request.endpoint in OWN_KEY or not admins_only():
            return None
        signed_in = current_user.is_authenticated
        if signed_in and (current_user.admin or request.endpoint in OWN_ACCOUNT):
            return None
        if open_to_visitors(request.endpoint, request.method):
            if signed_in:
                g._login_user = login_manager.anonymous_user()
            return None
        return jsonify({'error': 'Only administrators can use this website. Use Hearth, the desktop app.',
                        'website_closed': True}), 403 if signed_in else 401
