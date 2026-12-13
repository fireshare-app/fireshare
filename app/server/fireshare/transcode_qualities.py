"""The transcode qualities a server may make.

Settings → Transcoding turns each quality on or off (transcoding.enable_1080p,
enable_720p and enable_480p in config.json). TRANSCODE_QUALITIES lets a deployment
restrict that list without a code change: a quality it leaves out is never made,
whatever config.json says, and Settings shows it as unavailable. Unset, every quality
is available as before.
"""

# Highest first: the order transcodes are made in.
TRANSCODE_HEIGHTS = (1080, 720, 480)


def parse_transcode_qualities(value):
    """The heights TRANSCODE_QUALITIES allows, highest first.

    A comma-separated list of 1080p, 720p and 480p (the "p" is optional, case and
    spaces are ignored). Unset or blank allows all of them; "none" allows none.
    Raises ValueError naming the first entry that is none of these.
    """
    entries = [e.strip().lower() for e in (value or '').split(',') if e.strip()]
    if not entries:
        return TRANSCODE_HEIGHTS
    if entries == ['none']:
        return ()
    allowed = set()
    for entry in entries:
        digits = entry[:-1] if entry.endswith('p') else entry
        if not digits.isdigit() or int(digits) not in TRANSCODE_HEIGHTS:
            raise ValueError(entry)
        allowed.add(int(digits))
    return tuple(h for h in TRANSCODE_HEIGHTS if h in allowed)


def allowed_heights():
    """The heights this server may transcode to (TRANSCODE_QUALITIES), highest first."""
    from flask import current_app
    return current_app.config.get('TRANSCODE_QUALITIES', TRANSCODE_HEIGHTS)


def enabled_heights(transcoding_config, allowed=None):
    """The heights to make: switched on in Settings and allowed by TRANSCODE_QUALITIES,
    highest first. transcoding_config is config.json's "transcoding" section."""
    if allowed is None:
        allowed = allowed_heights()
    return [h for h in TRANSCODE_HEIGHTS
            if h in allowed and transcoding_config.get(f'enable_{h}p', True)]


def locked_keys(allowed=None):
    """The config.json keys TRANSCODE_QUALITIES holds off (enable_480p, say)."""
    if allowed is None:
        allowed = allowed_heights()
    return [f'enable_{h}p' for h in TRANSCODE_HEIGHTS if h not in allowed]


def effective_transcoding_config(transcoding_config, on_disk=None, allowed=None):
    """transcoding_config with the qualities TRANSCODE_QUALITIES leaves out switched off,
    as Settings shows them.

    With on_disk (the section as it is in config.json), those keys get their stored
    value instead: a save from Settings or the API cannot switch one on, and removing
    TRANSCODE_QUALITIES later brings back the choice made before it was set.
    """
    result = dict(transcoding_config or {})
    for key in locked_keys(allowed):
        if on_disk is None:
            result[key] = False
        elif key in on_disk:
            result[key] = on_disk[key]
        else:
            result.pop(key, None)
    return result
