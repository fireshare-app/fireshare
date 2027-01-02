"""Settings an environment variable controls.

Every setting the Settings pages edit (the ones kept in config.json) can also be set
by an environment variable, so a deployment can fix it without opening the app. Most
variables *lock* their setting: the value they hold is the one the server uses,
whatever config.json says, Settings shows the setting as disabled, and a save cannot
change it. config.json keeps the value it had, so removing the variable brings back
whatever was chosen in the app.

A few variables only set the setting's *default*: the value a new install starts
with (or an existing one where config.json doesn't have the key). Admins can still
change those in the app. They are the settings people reasonably choose for
themselves rather than once for the whole server.

The variable is the setting's name in config.json in capitals
(allow_public_upload -> ALLOW_PUBLIC_UPLOAD). The RSS feed's settings take RSS_, the
transcode quality switches take TRANSCODE_, and the two privacy defaults join their
nested keys (video_defaults.private -> VIDEO_DEFAULTS_PRIVATE).

A blank variable counts as unset. create_app() refuses to start on a value a setting
can't take (see validate()), so the parsers below never see one at request time.
"""
import copy
import json
import os

# Sidebar pages, in their default order, and the ui_config flag each one used to be
# hidden by before ui_config.sidebar_pages existed (client: common/sidebarPages.js).
SIDEBAR_PAGES = (
    ('home', 'show_home'),
    # While ENABLE_LIVE_STREAMING is false the page only says so.
    ('live', 'show_live'),
    ('videos', 'show_videos'),
    ('images', 'show_images'),
    ('games', 'show_games'),
    ('tags', 'show_tags'),
    ('folders', 'show_folders'),
    ('collections', 'show_collections'),
    # Only there while Quick Share is on.
    ('quick', 'show_quick'),
)

SERVER_NAME_MAX = 48

_TRUE = ('true', '1', 'yes', 'on')
_FALSE = ('false', '0', 'no', 'off')


def parse_bool(raw):
    """true/false, 1/0, yes/no or on/off, any case. ValueError for anything else."""
    cleaned = raw.strip().lower()
    if cleaned in _TRUE:
        return True
    if cleaned in _FALSE:
        return False
    raise ValueError(f"'{raw.strip()}' is not true or false")


def _parse_text(raw):
    return raw.strip()


def clean_server_name(text):
    """A server's name in Hearth: one line, without characters that don't show."""
    return ' '.join(''.join(c for c in text if c.isspace() or c.isprintable()).split())


def _parse_server_name(raw):
    name = clean_server_name(raw)
    if not name or len(name) > SERVER_NAME_MAX:
        raise ValueError(f"'{raw.strip()}' is not a name of 1 to {SERVER_NAME_MAX} characters")
    return name


def _parse_folder_name(raw):
    name = raw.strip().strip('/\\')
    if not name or '/' in name or '\\' in name or name in ('.', '..'):
        raise ValueError(f"'{raw.strip()}' is not a folder name")
    return name


def _parse_live_sizes(raw):
    """A comma-separated list of the sizes live streams can be made in: "720p, 480p"."""
    from .live_streaming import QUALITY_SIZES
    names = {f'{h}p': h for h in QUALITY_SIZES}
    picked = [name.strip().lower() for name in raw.split(',') if name.strip()]
    unknown = [name for name in picked if name not in names]
    if unknown or not picked:
        raise ValueError(f"'{raw.strip()}' is not a list of {', '.join(names)}")
    return [h for name, h in names.items() if name in picked]


def _parse_live_quality_max(raw):
    try:
        count = int(raw.strip())
    except ValueError:
        raise ValueError(f"'{raw.strip()}' is not a whole number")
    if count < 1:
        raise ValueError(f"'{raw.strip()}' is less than 1")
    return count


def _parse_name_list(raw):
    """A comma-separated list of names, e.g. games: "Replay, Clip"."""
    return [name.strip() for name in raw.split(',') if name.strip()]


def _parse_sites(raw):
    """A comma-separated list of sites: "https://blog.example.com, *.example.org"."""
    from .quick_share import site
    sites = []
    for name in _parse_name_list(raw):
        if not site(name):
            raise ValueError(f"'{name}' is not a site, such as https://blog.example.com")
        sites.append(site(name))
    return sites


def _parse_invite_link(raw):
    """The end of a permanent invite's link: "friends" for https://example.com/join#friends."""
    from .server_invites import clean_link
    link = clean_link(raw.rsplit('#', 1)[-1])
    if link is None:
        raise ValueError(f"'{raw.strip()}' is not the end of a permanent invite link")
    return link


def _parse_signup_permissions(raw):
    """A comma-separated list of permissions new accounts get: "use_rooms, upload". "none" is none."""
    from .signup import MAY_GIVE
    names = [name.lower() for name in _parse_name_list(raw)]
    if names == ['none']:
        return []
    for name in names:
        if name not in MAY_GIVE:
            raise ValueError(f"'{name}' is not one of {', '.join(MAY_GIVE)}, or none")
    return [p for p in MAY_GIVE if p in names]


def _parse_embed_css(raw):
    from .quick_share import EMBED_CSS_MAX
    css = raw.strip()
    if len(css) > EMBED_CSS_MAX:
        raise ValueError(f'must be at most {EMBED_CSS_MAX} characters')
    return css


def _parse_json_object(raw):
    try:
        value = json.loads(raw)
    except ValueError:
        raise ValueError('is not valid JSON')
    if not isinstance(value, dict):
        raise ValueError('must be a JSON object')
    return value


def _parse_share_size(raw):
    """The largest picture a screen shared in Hearth may have: 1080p, 4k, source."""
    from .hearth import SHARE_SIZES
    size = raw.strip().lower()
    size = {'4k': '2160p'}.get(size, f'{size}p' if size.isdigit() else size)
    if size not in SHARE_SIZES:
        raise ValueError(f"'{raw.strip()}' is not one of {', '.join(SHARE_SIZES)}")
    return size


def _parse_ip(raw):
    from .hearth import clean_ip
    if clean_ip(raw) is None:
        raise ValueError(f"'{raw.strip()}' is not an IP address")
    return clean_ip(raw)


def _choice(*choices):
    def parse(raw):
        cleaned = raw.strip().lower()
        if cleaned not in choices:
            raise ValueError(f"'{raw.strip()}' is not one of {', '.join(choices)}")
        return cleaned
    parse.choices = choices
    return parse


def _number(low, high):
    """A whole number from `low` to `high`."""
    def parse(raw):
        value = _parse_whole(raw)
        if not low <= value <= high:
            raise ValueError(f"'{raw.strip()}' is not {low} to {high}")
        return value
    return parse


def _whole_choice(*choices):
    parse_choice = _choice(*map(str, choices))
    return lambda raw: int(parse_choice(raw))


def _parse_days(raw):
    """A whole number of days, 0 or more."""
    try:
        days = int(raw.strip())
    except ValueError:
        raise ValueError(f"'{raw.strip()}' is not a whole number of days")
    if days < 0:
        raise ValueError(f"'{raw.strip()}' is less than 0")
    return days


def _parse_gigabytes(raw):
    """A size in GiB, 0 (no limit) or more. Fractions are fine: 0.5 is 512 MB."""
    try:
        size = float(raw.strip())
    except ValueError:
        raise ValueError(f"'{raw.strip()}' is not a number of GB")
    if size < 0 or size != size or size == float('inf'):
        raise ValueError(f"'{raw.strip()}' is not 0 or more")
    return size


def _parse_whole(raw):
    """A whole number, 0 (no limit) or more."""
    try:
        count = int(raw.strip())
    except ValueError:
        raise ValueError(f"'{raw.strip()}' is not a whole number")
    if count < 0:
        raise ValueError(f"'{raw.strip()}' is less than 0")
    return count


def _parse_megabytes(raw):
    """A whole number of MB, 1 or more."""
    size = _parse_whole(raw)
    if size < 1:
        raise ValueError(f"'{raw.strip()}' is less than 1")
    return size


def _parse_slow_mode(raw):
    """Seconds between a viewer's chat messages: 0 (off), 3, 10, 30 or 60."""
    cleaned = raw.strip()
    if cleaned not in ('0', '3', '10', '30', '60'):
        raise ValueError(f"'{cleaned}' is not one of 0, 3, 10, 30, 60")
    return int(cleaned)


def _parse_streams(raw):
    """A whole number of streams live at once, 0 (no limit) or more."""
    try:
        count = int(raw.strip())
    except ValueError:
        raise ValueError(f"'{raw.strip()}' is not a whole number")
    if count < 0:
        raise ValueError(f"'{raw.strip()}' is less than 0")
    return count


def _parse_viewers(raw):
    """A whole number of viewers, 0 (no limit) or more."""
    try:
        count = int(raw.strip())
    except ValueError:
        raise ValueError(f"'{raw.strip()}' is not a whole number")
    if count < 0:
        raise ValueError(f"'{raw.strip()}' is less than 0")
    return count


def _parse_sidebar_pages(raw):
    """A comma-separated list of the pages to show, in order; the rest are hidden.
    "none" hides them all."""
    entries = [e.strip().lower() for e in raw.split(',') if e.strip()]
    if entries == ['none']:
        return []
    known = [key for key, _ in SIDEBAR_PAGES]
    shown = []
    for entry in entries:
        if entry not in known:
            raise ValueError(f"'{entry}' is not one of {', '.join(known)}, or none")
        if entry not in shown:
            shown.append(entry)
    return shown


def _tonemap_choices():
    from .constants import TONEMAP_OPERATORS
    return ('auto',) + TONEMAP_OPERATORS


class Setting:
    """One config.json setting and the variable that controls it.

    path is where it lives in config.json, e.g. ('app_config', 'allow_public_upload').
    default_only: the variable sets the default instead of locking the setting.
    old_var: the variable's name before it was renamed, used while var is unset or blank.
    """

    def __init__(self, path, var, parse, default_only=False, accepts='', old_var=None):
        self.path = path
        self.var = var
        self.parse = parse
        self.default_only = default_only
        self.accepts = accepts
        self.old_var = old_var

    @property
    def key(self):
        return '.'.join(self.path)

    def set_by(self, environ=None):
        """The name of the variable that holds the setting: old_var if only that is set."""
        env = os.environ if environ is None else environ
        if self.old_var and not (env.get(self.var) or '').strip() and (env.get(self.old_var) or '').strip():
            return self.old_var
        return self.var

    def read(self, environ=None):
        """The variable's value, parsed, or None when it is unset or blank."""
        env = os.environ if environ is None else environ
        raw = env.get(self.set_by(env))
        if raw is None or not raw.strip():
            return None
        return self.parse(raw)


SETTINGS = (
    # General
    Setting(('app_config', 'video_defaults', 'private'), 'VIDEO_DEFAULTS_PRIVATE', parse_bool, default_only=True),
    Setting(('app_config', 'image_defaults', 'private'), 'IMAGE_DEFAULTS_PRIVATE', parse_bool, default_only=True),
    # Who can use the website, and what the others see (website.py).
    Setting(('app_config', 'website_access'), 'WEBSITE_ACCESS', _choice('everyone', 'accounts', 'admins')),
    Setting(('app_config', 'website_front_page'), 'WEBSITE_FRONT_PAGE', _choice('login', 'quick_share', 'hearth')),
    Setting(('app_config', 'hearth_page_invite'), 'HEARTH_PAGE_INVITE', _parse_invite_link),
    # Settings before those two. Their variables still hold the new ones (_held_by_old).
    Setting(('app_config', 'require_login_to_browse'), 'REQUIRE_LOGIN_TO_BROWSE', parse_bool),
    # Who can create an account (signup.py). ALLOW_ACCOUNT_REQUESTS is from before, and still holds it.
    Setting(('app_config', 'account_signup'), 'ACCOUNT_SIGNUP', _choice('off', 'approval', 'open')),
    Setting(('app_config', 'allow_account_requests'), 'ALLOW_ACCOUNT_REQUESTS', parse_bool),
    Setting(('app_config', 'signup_permissions'), 'SIGNUP_PERMISSIONS', _parse_signup_permissions),
    Setting(('app_config', 'signup_per_address'), 'SIGNUP_PER_ADDRESS', _number(1, 100)),
    Setting(('app_config', 'signup_days'), 'SIGNUP_DAYS', _number(1, 365)),
    Setting(('app_config', 'signup_per_hour'), 'SIGNUP_PER_HOUR', _number(1, 1000)),
    Setting(('ui_config', 'shareable_link_domain'), 'SHAREABLE_LINK_DOMAIN', _parse_text),
    Setting(('ui_config', 'show_admin_upload'), 'SHOW_ADMIN_UPLOAD', parse_bool),
    Setting(('app_config', 'admin_upload_folder_name'), 'ADMIN_UPLOAD_FOLDER_NAME', _parse_folder_name),
    Setting(('app_config', 'default_user_storage_limit_gb'), 'DEFAULT_USER_STORAGE_LIMIT_GB', _parse_gigabytes),
    Setting(('app_config', 'trash_retention_days'), 'TRASH_RETENTION_DAYS', _parse_days),
    Setting(('app_config', 'audio_track_cache_gb'), 'AUDIO_TRACK_CACHE_GB', _parse_gigabytes),
    Setting(('app_config', 'trusted_proxies'), 'TRUSTED_PROXIES', _parse_whole,
            old_var='LOGIN_IP_WHITELIST_TRUSTED_PROXIES'),
    Setting(('app_config', 'allow_public_upload'), 'ALLOW_PUBLIC_UPLOAD', parse_bool),
    Setting(('app_config', 'public_upload_folder_name'), 'PUBLIC_UPLOAD_FOLDER_NAME', _parse_folder_name),
    Setting(('app_config', 'allow_public_folder_selection'), 'ALLOW_PUBLIC_FOLDER_SELECTION', parse_bool),
    Setting(('app_config', 'allow_public_game_tag'), 'ALLOW_PUBLIC_GAME_TAG', parse_bool),
    Setting(('ui_config', 'theme'), 'THEME', _choice('navy', 'slate', 'carbon', 'ember', 'dusk', 'win98', 'solarized')),
    Setting(('ui_config', 'home_own_uploads_only'), 'HOME_OWN_UPLOADS_ONLY', parse_bool),
    Setting(('ui_config', 'home_layout'), 'HOME_LAYOUT', _choice('waterfall', 'sections')),
    Setting(('ui_config', 'home_date_cards'), 'HOME_DATE_CARDS',
            _choice('cutout', 'poster', 'week', 'month', 'tearoff', 'cutout-small', 'poster-small', 'ticket')),
    # Sidebar
    Setting(('ui_config', 'sidebar_pages'), 'SIDEBAR_PAGES', _parse_sidebar_pages),
    Setting(('ui_config', 'show_folder_dropdown'), 'SHOW_FOLDER_DROPDOWN', parse_bool),
    Setting(('ui_config', 'live_only_while_streaming'), 'LIVE_ONLY_WHILE_STREAMING', parse_bool),
    # Integrations
    Setting(('integrations', 'discord_webhook_url'), 'DISCORD_WEBHOOK_URL', _parse_text),
    Setting(('integrations', 'generic_webhook_url'), 'GENERIC_WEBHOOK_URL', _parse_text),
    Setting(('integrations', 'generic_webhook_payload'), 'GENERIC_WEBHOOK_PAYLOAD', _parse_json_object),
    Setting(('integrations', 'webhook_wait_for_transcodes'), 'WEBHOOK_WAIT_FOR_TRANSCODES', parse_bool),
    Setting(('integrations', 'webhook_announce_private'), 'WEBHOOK_ANNOUNCE_PRIVATE', parse_bool),
    Setting(('integrations', 'steamgriddb_api_key'), 'STEAMGRIDDB_API_KEY', _parse_text),
    Setting(('app_config', 'game_suggestions'), 'GAME_SUGGESTIONS', parse_bool),
    Setting(('app_config', 'ignored_suggestion_games'), 'IGNORED_SUGGESTION_GAMES', _parse_name_list),
    Setting(('rss_config', 'title'), 'RSS_TITLE', _parse_text),
    Setting(('rss_config', 'description'), 'RSS_DESCRIPTION', _parse_text),
    # Playback
    Setting(('ui_config', 'autoplay'), 'AUTOPLAY', parse_bool),
    Setting(('ui_config', 'show_suggestions'), 'SHOW_SUGGESTIONS', parse_bool),
    Setting(('ui_config', 'default_quality'), 'DEFAULT_QUALITY', _choice('source', '1080p', '720p', '480p')),
    Setting(('ui_config', 'hardware_decode_fallback'), 'HARDWARE_DECODE_FALLBACK', parse_bool),
    # Transcoding
    Setting(('transcoding', 'encoder_preference'), 'ENCODER_PREFERENCE', _choice('auto', 'h264', 'av1')),
    Setting(('transcoding', 'enable_1080p'), 'TRANSCODE_ENABLE_1080P', parse_bool),
    Setting(('transcoding', 'enable_720p'), 'TRANSCODE_ENABLE_720P', parse_bool),
    Setting(('transcoding', 'enable_480p'), 'TRANSCODE_ENABLE_480P', parse_bool),
    Setting(('transcoding', 'auto_transcode'), 'AUTO_TRANSCODE', parse_bool),
    Setting(('transcoding', 'tonemap_default'), 'TONEMAP_DEFAULT',
            lambda raw: _choice(*_tonemap_choices())(raw)),
    Setting(('transcoding', 'auto_tonemap'), 'AUTO_TONEMAP', parse_bool),
    # Comments & chat
    Setting(('community', 'comments'), 'COMMENTS_ENABLED', parse_bool),
    Setting(('community', 'guests_can_comment'), 'GUESTS_CAN_COMMENT', parse_bool),
    Setting(('community', 'blocked_words'), 'BLOCKED_WORDS', _parse_name_list),
    # Hearth, the desktop app (hearth.py). ENABLE_HEARTH=false does more than turn the switch
    # off: the app is refused, and Settings has no such page.
    Setting(('hearth', 'enabled'), 'ENABLE_HEARTH', parse_bool),
    Setting(('hearth', 'server_name'), 'HEARTH_SERVER_NAME', _parse_server_name),
    Setting(('hearth', 'voice'), 'HEARTH_VOICE', parse_bool),
    Setting(('hearth', 'screen_share'), 'HEARTH_SCREEN_SHARE', parse_bool),
    Setting(('hearth', 'invites'), 'HEARTH_INVITES', parse_bool),
    Setting(('hearth', 'max_people'), 'HEARTH_MAX_PEOPLE', _number(2, 25)),
    Setting(('hearth', 'max_shares'), 'HEARTH_MAX_SHARES', _number(0, 100)),
    Setting(('hearth', 'share_size'), 'HEARTH_SHARE_MAX_SIZE', _parse_share_size),
    Setting(('hearth', 'share_fps'), 'HEARTH_SHARE_MAX_FPS', _whole_choice(15, 30, 60)),
    Setting(('hearth', 'share_mbps'), 'HEARTH_SHARE_MAX_MBPS', _number(1, 50)),
    Setting(('hearth', 'keep_messages_days'), 'HEARTH_KEEP_MESSAGES_DAYS', _number(0, 3650)),
    Setting(('hearth', 'private_messages'), 'HEARTH_PRIVATE_MESSAGES', parse_bool),
    Setting(('hearth', 'private_upload_mb'), 'HEARTH_MAX_PRIVATE_UPLOAD_MB', _number(0, 10_000)),
    Setting(('hearth', 'private_waiting_mb'), 'HEARTH_MAX_PRIVATE_WAITING_MB', _number(1, 100_000)),
    Setting(('hearth', 'private_daily_mb'), 'HEARTH_MAX_PRIVATE_DAILY_MB', _number(1, 1_000_000)),
    Setting(('hearth', 'private_keep_days'), 'HEARTH_PRIVATE_KEEP_DAYS', _number(1, 90)),
    Setting(('hearth', 'public_ip'), 'HEARTH_PUBLIC_IP', _parse_ip),
    # Live streaming (ENABLE_LIVE_STREAMING). Each streamer sets their own room's
    # title, game and privacy from the room; these are what every room shares.
    Setting(('live_streaming', 'save_vods'), 'LIVE_SAVE_VODS', parse_bool),
    Setting(('live_streaming', 'keep_chat'), 'LIVE_KEEP_CHAT', parse_bool),
    Setting(('live_streaming', 'vod_retention_days'), 'LIVE_VOD_RETENTION_DAYS', _parse_days),
    Setting(('live_streaming', 'chat_enabled'), 'LIVE_CHAT_ENABLED', parse_bool),
    Setting(('live_streaming', 'guests_can_chat'), 'LIVE_GUESTS_CAN_CHAT', parse_bool),
    Setting(('live_streaming', 'emoji_only'), 'LIVE_EMOJI_ONLY', parse_bool),
    Setting(('live_streaming', 'slow_mode'), 'LIVE_SLOW_MODE', _parse_slow_mode),
    Setting(('live_streaming', 'max_viewers'), 'LIVE_MAX_VIEWERS', _parse_viewers),
    Setting(('live_streaming', 'max_streams'), 'LIVE_MAX_STREAMS', _parse_streams),
    Setting(('live_streaming', 'delivery'), 'LIVE_DELIVERY', _choice('direct', 'bucket')),
    Setting(('live_streaming', 'announce_discord'), 'LIVE_ANNOUNCE_DISCORD', parse_bool),
    Setting(('live_streaming', 'qualities'), 'LIVE_QUALITIES', parse_bool),
    Setting(('live_streaming', 'quality_sizes'), 'LIVE_QUALITY_SIZES', _parse_live_sizes),
    Setting(('live_streaming', 'quality_max'), 'LIVE_QUALITY_MAX', _parse_live_quality_max),
    # Quick Share
    Setting(('quick_share', 'enabled'), 'ENABLE_QUICK_SHARE', parse_bool),
    Setting(('quick_share', 'only'), 'QUICK_SHARE_ONLY', parse_bool),
    Setting(('quick_share', 'show_login'), 'QUICK_SHARE_SHOW_LOGIN', parse_bool),
    Setting(('quick_share', 'accept'), 'QUICK_SHARE_ACCEPT', _choice('both', 'videos', 'images')),
    Setting(('quick_share', 'max_size_mb'), 'QUICK_SHARE_MAX_SIZE_MB', _parse_megabytes),
    Setting(('quick_share', 'max_minutes'), 'QUICK_SHARE_MAX_MINUTES', _parse_whole),
    Setting(('quick_share', 'expire_days'), 'QUICK_SHARE_EXPIRE_DAYS', _parse_days),
    Setting(('quick_share', 'uploads_per_hour'), 'QUICK_SHARE_UPLOADS_PER_HOUR', _parse_whole),
    Setting(('quick_share', 'storage'), 'QUICK_SHARE_STORAGE', _choice('local', 's3')),
    Setting(('quick_share', 'storage_gb'), 'QUICK_SHARE_STORAGE_GB', _parse_gigabytes),
    Setting(('quick_share', 'daily_gb'), 'QUICK_SHARE_DAILY_GB', _parse_gigabytes),
    Setting(('quick_share', 'monthly_gb'), 'QUICK_SHARE_MONTHLY_GB', _parse_gigabytes),
    Setting(('quick_share', 'embed_sites'), 'QUICK_SHARE_EMBED_SITES', _parse_sites),
    Setting(('quick_share', 'embed_only'), 'QUICK_SHARE_EMBED_ONLY', parse_bool),
    Setting(('quick_share', 'embed_css'), 'QUICK_SHARE_EMBED_CSS', _parse_embed_css),
)

BY_VAR = {s.var: s for s in SETTINGS}


def validate(environ=None):
    """Every set variable's value parsed, or a list of messages for the ones a setting
    can't take: ["ALLOW_PUBLIC_UPLOAD: 'ture' is not true or false"]."""
    errors = []
    for setting in SETTINGS:
        try:
            setting.read(environ)
        except ValueError as e:
            errors.append(f'{setting.set_by(environ)}: {e}')
    from .hearth import route_errors, turn_errors
    return errors + route_errors(environ) + turn_errors(environ)


def _get(config, path):
    node = config
    for part in path:
        if not isinstance(node, dict) or part not in node:
            return None, False
        node = node[part]
    return node, True


def _set(config, path, value):
    node = config
    for part in path[:-1]:
        if not isinstance(node.get(part), dict):
            node[part] = {}
        node = node[part]
    node[path[-1]] = value


def _remove(config, path):
    node = config
    for part in path[:-1]:
        node = node.get(part) if isinstance(node, dict) else None
        if node is None:
            return
    if isinstance(node, dict):
        node.pop(path[-1], None)


def _sidebar_values(shown):
    """The ui_config keys an arrangement is kept in: the ordered list, and each page's
    old show_* flag, written together as the client does."""
    shown_set = set(shown)
    values = {'sidebar_pages': [{'key': k, 'enabled': True} for k in shown]
              + [{'key': k, 'enabled': False} for k, _ in SIDEBAR_PAGES if k not in shown_set]}
    for key, flag in SIDEBAR_PAGES:
        values[flag] = key in shown_set
    return values


def _paths(setting):
    """Every config.json path a setting's variable holds."""
    if setting.var == 'SIDEBAR_PAGES':
        return [('ui_config', k) for k in _sidebar_values([])]
    return [setting.path]


ACCESS_PATH, FRONT_PATH = ('app_config', 'website_access'), ('app_config', 'website_front_page')
SIGNUP_PATH = ('app_config', 'account_signup')


def _held_by_old(environ=None):
    """{path: variable} for who can use the website, what the others see and who can create an
    account, where the variable of a setting they replaced holds them. The new variables win."""
    login, quick = BY_VAR['REQUIRE_LOGIN_TO_BROWSE'].read(environ), BY_VAR['QUICK_SHARE_ONLY'].read(environ)
    held = {}
    if BY_VAR['WEBSITE_ACCESS'].read(environ) is None:
        if login is not None:
            held[ACCESS_PATH] = 'REQUIRE_LOGIN_TO_BROWSE'
        elif quick:
            held[ACCESS_PATH] = 'QUICK_SHARE_ONLY'
    if quick is not None and BY_VAR['WEBSITE_FRONT_PAGE'].read(environ) is None:
        held[FRONT_PATH] = 'QUICK_SHARE_ONLY'
    if BY_VAR['ALLOW_ACCOUNT_REQUESTS'].read(environ) is not None and BY_VAR['ACCOUNT_SIGNUP'].read(environ) is None:
        held[SIGNUP_PATH] = 'ALLOW_ACCOUNT_REQUESTS'
    return held


def locks(environ=None):
    """The settings variables lock: {setting key: {'source': 'env', 'variable': name}}.

    The key is the config.json path joined with dots ("app_config.allow_public_upload"),
    as the Settings page looks it up. Default-only variables are not here."""
    result = {}
    for setting in SETTINGS:
        if setting.default_only or setting.read(environ) is None:
            continue
        for path in _paths(setting):
            result['.'.join(path)] = {'source': 'env', 'variable': setting.set_by(environ)}
    for path, variable in _held_by_old(environ).items():
        result['.'.join(path)] = {'source': 'env', 'variable': variable}
    return result


def apply(config, environ=None):
    """config (as read from config.json) with the values the locking variables hold.

    Returns a new dict; config is not changed. Anything that isn't a dict comes back
    as it is, so a caller's own handling of a damaged file still applies."""
    if not isinstance(config, dict):
        return config
    result = copy.deepcopy(config)
    for setting in SETTINGS:
        if setting.default_only:
            continue
        value = setting.read(environ)
        if value is None:
            continue
        if setting.var == 'SIDEBAR_PAGES':
            for key, flag_value in _sidebar_values(value).items():
                _set(result, ('ui_config', key), flag_value)
        else:
            _set(result, setting.path, copy.deepcopy(value))
    # Held by an old variable, they follow from the old settings (website.read, signup.mode). One that asks
    # for an account doesn't let anyone back in where it was administrators only.
    opened = BY_VAR['REQUIRE_LOGIN_TO_BROWSE'].read(environ) is False
    for path in _held_by_old(environ):
        if opened or _get(result, path)[0] != 'admins':
            _remove(result, path)
    return result


def keep_locked(submitted, on_disk, environ=None):
    """submitted (a settings save) with every locked setting put back to what config.json
    holds, so a save cannot change one, and removing the variable later brings back the
    choice made in the app before it was set. A key config.json doesn't have is left out."""
    if not isinstance(submitted, dict):
        return submitted
    on_disk = on_disk if isinstance(on_disk, dict) else {}
    result = copy.deepcopy(submitted)
    for key in locks(environ):
        path = tuple(key.split('.'))
        value, found = _get(on_disk, path)
        if found:
            _set(result, path, copy.deepcopy(value))
        else:
            _remove(result, path)
    return result


def apply_defaults(defaults, environ=None):
    """defaults (DEFAULT_CONFIG's copy) with the values the default-only variables set."""
    for setting in SETTINGS:
        if not setting.default_only:
            continue
        value = setting.read(environ)
        if value is not None:
            _set(defaults, setting.path, value)
    return defaults


def read_config(path, environ=None):
    """config.json at path, with the locking variables' values applied. Raises what
    open() and json.load() raise."""
    with open(path) as f:
        return apply(json.load(f), environ)
