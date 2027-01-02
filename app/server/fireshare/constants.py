import copy
import os

# Where deleted media waits, inside the library and processed folders (trash.py). The
# dot keeps it out of folder lists; everything that walks a library skips it by name.
TRASH_DIR = '.fireshare-trash'

DEFAULT_CONFIG = {
  "app_config": {
    "video_defaults": {
      "private": True
    },
    "image_defaults": {
      "private": True
    },
    "allow_public_upload": True,
    "allow_public_folder_selection": True,
    "allow_public_game_tag": True,
    # Who can use the website: "everyone", "accounts" or "admins", and what the others
    # see: "login", "quick_share" or "hearth" (website.py). Direct links to a video, an
    # image or a shared folder open for anyone either way. None: as the two settings from
    # before say, require_login_to_browse here and quick_share.only. Saving these keeps
    # those two in step.
    "website_access": None,
    "website_front_page": None,
    # The permanent invite link the Hearth page shows, by its end. Blank: none.
    "hearth_page_invite": "",
    "require_login_to_browse": False,
    # Who can create an account: "off" (administrators and invites only), "approval" (an
    # administrator answers each one under Settings > Users) or "open" (signup.py). None: as
    # allow_account_requests says, the setting from before, which saving this keeps in step.
    "account_signup": None,
    "allow_account_requests": False,
    # What an account made that way may do, and while it is open, how many one address can
    # make in how many days, and how many there can be in an hour, before they wait.
    "signup_permissions": ["upload", "edit_own", "delete_own", "use_rooms", "write_in_rooms", "use_voice",
                           "share_screen", "private_messages", "live_stream"],
    "signup_per_address": 1,
    "signup_days": 7,
    "signup_per_hour": 20,
    "public_upload_folder_name": "public uploads",
    "admin_upload_folder_name": "uploads",
    # How much each account's uploads may take up, in GiB, unless a limit is set on
    # the account itself (Settings > Users). 0: no limit. Administrators are
    # outside it.
    "default_user_storage_limit_gb": 0,
    # How many days deleted videos and images stay in the trash, where they can be
    # restored. 0: there is no trash, and deleting is for good.
    "trash_retention_days": 30,
    "audio_track_cache_gb": 10,
    # How many proxies in front of the app to trust for a visitor's address, counting the
    # bundled nginx (ip_whitelist.py). None: just that one, or none outside the container.
    "trusted_proxies": None,
    # Suggest a game for videos with none, from the folder or file name. Off: scans
    # make no suggestions and the ones already made aren't shown.
    "game_suggestions": True,
    # Games never to suggest, by name, whatever their case.
    "ignored_suggestion_games": []
  },
  "ui_config": {
    "shareable_link_domain": "",
    "show_admin_upload": True,
    "show_folder_dropdown": True,
    "show_games": True,
    "show_my_videos": True,
    "show_public_upload": False,
    "show_public_videos": True,
    "show_images": True,
    "autoplay": False,
    "show_suggestions": True,
    # The colors of the interface: one of the themes of the client's common/themes.js.
    "theme": "navy",
    # Home lists only the signed-in user's own uploads instead of everyone's.
    "home_own_uploads_only": False,
    # How the cards on Home are laid out: "waterfall" runs them all together, "sections"
    # gives each day a waterfall of its own.
    "home_layout": "waterfall",
    # How a new date looks among the cards on Home: one of the values of HOME_DATE_CARDS.
    "home_date_cards": "poster-small",
    # The quality the player starts on: "source", or a transcode such as "720p".
    "default_quality": "source",
    # Start on a transcode the device decodes in hardware when the browser says it
    # would decode the source in software. Off: start on default_quality unless the
    # browser cannot play it at all.
    "hardware_decode_fallback": True,
    # The Live page shows in the sidebar only while someone is streaming.
    "live_only_while_streaming": False
  },
  "integrations": {
    "discord_webhook_url": "",
    "generic_webhook_url": "",
    "generic_webhook_payload": {},
    # Hold new-video webhooks until the video's transcodes are made.
    "webhook_wait_for_transcodes": False,
    # Announce private (link-only) videos when they are added, as public ones are.
    # Off: they are announced once they are made public.
    "webhook_announce_private": False,
    "steamgriddb_api_key": "",
  },
  "rss_config": {
    "title": "Fireshare Feed",
    "description": "Latest videos from Fireshare"
  },
  "transcoding": {
    "encoder_preference": "auto",
    "auto_transcode": True,
    "enable_480p": True,
    "enable_720p": True,
    "enable_1080p": True,
    # HDR -> SDR tone mapping. "auto" is bt.2390 on a GPU and hable otherwise; the
    # automatic conversion of every HDR video stays off until an admin turns it on.
    "tonemap_default": "auto",
    "auto_tonemap": False,
    # Live transcoding (see live_transcode.py): the encoders it may use, how many
    # streams at once (None picks for the server), and its cache of finished segments.
    # Each LIVE_TRANSCODE_* variable that is set overrides its setting here.
    "live_gpu": False,
    "live_cpu": False,
    "live_max_streams": None,
    "live_cache": True,
    "live_cache_size_gb": 10,
    "live_cache_storage": "local",
  },
  # What people may say here: comments under videos, and live chat (moderation.py).
  "community": {
    "comments": True,
    "guests_can_comment": False,
    # Words and phrases neither comments nor live chat take.
    "blocked_words": [],
  },
  # Live streaming (ENABLE_LIVE_STREAMING, see api/live_stream.py). What every room
  # shares. Each streamer's room (title, game, public or private, its link) and
  # stream key are kept on its LiveChannel row instead.
  "live_streaming": {
    # Each stream is kept as a VOD when it ends. VODs are not library videos and
    # never appear in Videos, search or folders.
    "save_vods": True,
    "keep_chat": True,
    # Delete VODs older than this many days. 0 keeps them.
    "vod_retention_days": 0,
    "chat_enabled": True,
    "guests_can_chat": True,
    "emoji_only": False,
    # Seconds each viewer waits between messages. 0 is off.
    "slow_mode": 0,
    # The most people who may watch at once, in every room together. 0: no limit.
    # A room's streamer, administrators and moderators always get in.
    "max_viewers": 0,
    # The most streams live at once. 0: no limit. One more is refused when OBS connects.
    "max_streams": 0,
    # How viewers get the video: "direct" (low-latency HLS from this server) or
    # "bucket" (segments played from the S3 bucket; needs S3_BUCKET).
    "delivery": "direct",
  },
  # Hearth, the desktop app (hearth.py).
  "hearth": {
    # Whether it has rooms, voice and screen sharing. ENABLE_HEARTH decides where it is set.
    "enabled": False,
    # What Hearth calls this server. Blank: SHARE_SITE_NAME. The website never shows it.
    "server_name": "",
    # What it has. Without voice there is no screen sharing either.
    "voice": True,
    "screen_share": True,
    "invites": True,
    # The most people in a voice room at once.
    "max_people": 10,
    # Screens shared at once, in every room together. 0: no limit.
    "max_shares": 0,
    # The most a shared screen may send, which the app keeps to: 720p, 1080p, 1440p, 2160p
    # or source.
    "share_size": "1080p",
    "share_fps": 60,
    "share_mbps": 8,
    # Messages older than this many days are deleted. 0 keeps them.
    "keep_messages_days": 0,
    # Private messages between two people, which this server can't read. They wait here until
    # they are picked up: at most this much of what one person sent, for this many days.
    # A file may be this large, or with 0 there are none, and someone can send this much of
    # them in a day.
    "private_messages": True,
    "private_upload_mb": 100,
    "private_waiting_mb": 500,
    "private_daily_mb": 1000,
    "private_keep_days": 14,
    # The address voice reaches this server on. Blank: found at the start.
    "public_ip": "",
  },
  # Uploads from people without an account, each with a short link (quick_share.py). They
  # are not library videos and never appear in Videos, search or folders.
  "quick_share": {
    "enabled": False,
    # From before app_config.website_front_page, which says it now: signed-out visitors
    # get only the upload page.
    "only": False,
    # The login button on that page. /login itself always works.
    "show_login": True,
    "accept": "both",
    "max_size_mb": 250,
    # 0 turns any of these off.
    "max_minutes": 10,
    "expire_days": 14,
    # By IP address.
    "uploads_per_hour": 10,
    # Where the files are kept: "local" (the quick share folder) or "s3" (the S3 bucket,
    # once they are ready; the same as "local" without S3_BUCKET).
    "storage": "local",
    "storage_gb": 20,
    # What one upload may send in a day, and all of them together in a month.
    "daily_gb": 20,
    "monthly_gb": 500,
    # The sites that may show the upload box in their pages: "https://blog.example.com",
    # or "https://*.example.com" for every subdomain.
    "embed_sites": [],
    # Only the upload box on those sites takes uploads. The Quick Share page lists the
    # visitor's own.
    "embed_only": False,
    # CSS for the upload box on those sites, and nowhere else.
    "embed_css": "",
  }
}

# Lower case. Compare a file's extension with .lower(): Steam's exporter and many
# cameras name their files .MP4.
SUPPORTED_FILE_TYPES = ['mp4', 'm4v', 'mov', 'webm']
SUPPORTED_FILE_EXTENSIONS = ['.mp4', '.m4v', '.mov', '.webm']

# HDR -> SDR tone map operators, in the order the UI lists them. All run through
# libplacebo when it has a GPU; hable, mobius and reinhard can also run through the
# built-in tonemap filter (which needs zscale/libzimg) on the CPU.
TONEMAP_OPERATORS = ('bt2390', 'spline', 'bt2446a', 'hable', 'mobius', 'reinhard')
# The curves only libplacebo has; the rest also exist in the built-in tonemap filter.
TONEMAP_PLACEBO_ONLY = ('bt2390', 'spline', 'bt2446a')
# Stored in VideoInfo.tonemap when the tone map was removed on purpose, so the
# automatic scan does not put the default back. NULL means nothing was ever chosen.
TONEMAP_OFF = 'none'


def parse_auto_transcode_default(value):
    """AUTO_TRANSCODE_DEFAULT as True or False, or None when it's unset or blank.

    Raises ValueError, with the value, for anything but true/false, 1/0, yes/no or on/off.
    """
    cleaned = (value or '').strip().lower()
    if not cleaned:
        return None
    if cleaned in ('true', '1', 'yes', 'on'):
        return True
    if cleaned in ('false', '0', 'no', 'off'):
        return False
    raise ValueError(value.strip())


def auto_transcode_default():
    """What "Transcode new videos automatically" starts as where config.json doesn't say:
    AUTO_TRANSCODE_DEFAULT, or on when it's unset. create_app refuses to start on a bad value."""
    chosen = parse_auto_transcode_default(os.getenv('AUTO_TRANSCODE_DEFAULT'))
    return DEFAULT_CONFIG['transcoding']['auto_transcode'] if chosen is None else chosen


def default_config():
    """DEFAULT_CONFIG with the defaults the environment sets. config.json is written from this
    on a new install, and keys missing from an existing one are filled in from it."""
    from .env_settings import apply_defaults
    config = copy.deepcopy(DEFAULT_CONFIG)
    config['transcoding']['auto_transcode'] = auto_transcode_default()
    # VIDEO_DEFAULTS_PRIVATE and IMAGE_DEFAULTS_PRIVATE. The variables that lock a
    # setting are applied where config.json is read instead, so they never reach it.
    return apply_defaults(config)
