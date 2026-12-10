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
