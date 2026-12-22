"""Features a deployment can turn off for the whole server.

Each is on unless its environment variable is set to false, 0, no or off, the way
ENABLE_LIVE_VODS is read (live_streaming.vods_allowed). They are for the features that
have no switch in Settings because every install wants them, but that a deployment may
not want to pay for: a clip is a file and an ffmpeg run, an audio track is a copy of the
video. No Settings page, account or room can turn one back on.

Turning one off stops new use of it and hides it. What was made while it was on stays:
clips remain videos in the library, a share link works until it expires, a finished
poll is still in a saved stream's chat, and the tracks an owner ticked are kept for when
the feature returns.

The settings that do have a switch in Settings are locked from the environment instead
(env_settings.py): live qualities with LIVE_QUALITIES, comments with COMMENTS_ENABLED,
the trash with TRASH_RETENTION_DAYS.
"""
import os

# name -> variable. The name is what /api/config's "features" calls it.
VARIABLES = {
    # Clipping a stream that is on, and a saved one (live_clips.py).
    'live_clips': 'ENABLE_LIVE_CLIPS',
    # Polls in live chat (live_polls.py).
    'live_polls': 'ENABLE_LIVE_POLLS',
    # Letting viewers pick one of a video's audio tracks (audio_tracks.py).
    'audio_tracks': 'ENABLE_AUDIO_TRACKS',
    # Share links that expire, and "Only links I create" (api/sharing.py).
    'share_links': 'ENABLE_SHARE_LINKS',
}

_OFF = ('false', '0', 'no', 'off')


def enabled(name, environ=None):
    """Whether the feature is on. A name that isn't one of VARIABLES is a KeyError."""
    env = os.environ if environ is None else environ
    return str(env.get(VARIABLES[name]) or '').strip().lower() not in _OFF


def all_features(environ=None):
    """{name: whether it is on}, for the pages to hide what is off."""
    return {name: enabled(name, environ) for name in VARIABLES}
