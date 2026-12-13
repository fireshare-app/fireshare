import copy
import os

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
    # Visitors who are not signed in can still open a direct link to a video, an
    # image or a shared folder, but the pages that list media (Videos, Images,
    # Games, Tags, Folders, Collections, profiles, the RSS feed) ask them to sign
    # in first.
    "require_login_to_browse": False,
    "public_upload_folder_name": "public uploads",
    "admin_upload_folder_name": "uploads"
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
    # Home lists only the signed-in user's own uploads instead of everyone's.
    "home_own_uploads_only": False,
    # The quality the player starts on: "source", or a transcode such as "720p".
    "default_quality": "source",
    # Start on a transcode the device decodes in hardware when the browser says it
    # would decode the source in software. Off: start on default_quality unless the
    # browser cannot play it at all.
    "hardware_decode_fallback": True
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
  }
}

# The video files Fireshare takes, and the Content-Type each is served with. The player
# demuxes with FFmpeg, so these are the containers it reads, not only the ones a
# browser's own <video> can open. MPEG-TS goes by three names: .ts from recorders and
# streams, .m2ts and .mts from Blu-ray and AVCHD cameras.
# Lower case. Compare a file's extension with .lower(): Steam's exporter and many
# cameras name their files .MP4.
VIDEO_MIME_TYPES = {
    '.mp4': 'video/mp4',
    '.m4v': 'video/mp4',
    '.mov': 'video/quicktime',
    '.webm': 'video/webm',
    '.mkv': 'video/x-matroska',
    '.avi': 'video/x-msvideo',
    '.ts': 'video/mp2t',
    '.m2ts': 'video/mp2t',
    '.mts': 'video/mp2t',
}
SUPPORTED_FILE_EXTENSIONS = list(VIDEO_MIME_TYPES)
SUPPORTED_FILE_TYPES = [ext[1:] for ext in SUPPORTED_FILE_EXTENSIONS]

# The containers a browser's own <video> plays. The rest play only through the player's
# FFmpeg, or from a transcode where the player can't run (see the README).
BROWSER_VIDEO_EXTENSIONS = ('.mp4', '.m4v', '.mov', '.webm')


def video_mimetype(path):
    """The Content-Type to serve a video file with, from its path or a bare extension
    ('.mkv', as Video.extension stores it). Transcodes, crops and SDR copies are all MP4,
    and so is anything unrecognised: the player reads the bytes, not the header."""
    name = str(path)
    # splitext takes a bare '.mkv' for a hidden file with no extension.
    ext = name if name.startswith('.') and '/' not in name and name.count('.') == 1 else os.path.splitext(name)[1]
    return VIDEO_MIME_TYPES.get(ext.lower(), 'video/mp4')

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
    config = copy.deepcopy(DEFAULT_CONFIG)
    config['transcoding']['auto_transcode'] = auto_transcode_default()
    return config
