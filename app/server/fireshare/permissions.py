"""Capability keys, presets, and the validators shared by every user-facing route.

Permissions are stored on User.permissions as a JSON array of *granted* keys, so an
unknown or newly-added key degrades to "not granted" rather than accidentally
authorizing something. The admin flag short-circuits every check.
"""
import json
import re
import unicodedata

# Grantable to a non-admin user.
VIEW_PRIVATE   = 'view_private'
UPLOAD         = 'upload'
EDIT_OWN       = 'edit_own'
DELETE_OWN     = 'delete_own'
EDIT_ANY       = 'edit_any'
DELETE_ANY     = 'delete_any'
MANAGE_TAGS    = 'manage_tags'
MANAGE_GAMES   = 'manage_games'
TRANSCODE      = 'transcode'
MANAGE_LIBRARY = 'manage_library'
MANAGE_COLLECTIONS = 'manage_collections'
MODERATE_LIVE_CHAT = 'moderate_live_chat'
LIVE_STREAM = 'live_stream'
MODERATE_COMMENTS = 'moderate_comments'
# Hearth, the desktop app (hearth.py).
USE_ROOMS = 'use_rooms'
WRITE_IN_ROOMS = 'write_in_rooms'
USE_VOICE = 'use_voice'
SHARE_SCREEN = 'share_screen'
PRIVATE_MESSAGES = 'private_messages'
MODERATE_ROOMS = 'moderate_rooms'
MANAGE_ROOMS = 'manage_rooms'
MANAGE_HEARTH = 'manage_hearth'
# Making links that create accounts (server_invites.py).
INVITE_PEOPLE = 'invite_people'
PERMANENT_INVITES = 'permanent_invites'

# In the groups they are shown in, here and in the app: (key, name, permissions).
PERMISSION_GROUPS = (
    ('library', 'Library', (
        VIEW_PRIVATE, UPLOAD, EDIT_OWN, DELETE_OWN, EDIT_ANY, DELETE_ANY, MANAGE_TAGS,
        MANAGE_GAMES, TRANSCODE, MANAGE_LIBRARY, MANAGE_COLLECTIONS, MODERATE_COMMENTS,
    )),
    ('hearth', 'Hearth', (
        USE_ROOMS, WRITE_IN_ROOMS, USE_VOICE, SHARE_SCREEN, PRIVATE_MESSAGES,
        MODERATE_ROOMS, MANAGE_ROOMS, MANAGE_HEARTH, INVITE_PEOPLE, PERMANENT_INVITES,
    )),
    ('live', 'Live', (LIVE_STREAM, MODERATE_LIVE_CHAT)),
)

GRANTABLE_PERMISSIONS = tuple(p for _, _, group in PERMISSION_GROUPS for p in group)

# What a permission does nothing without. User.can() asks for both.
NEEDS = {
    WRITE_IN_ROOMS: USE_ROOMS,
    USE_VOICE: USE_ROOMS,
    SHARE_SCREEN: USE_VOICE,
    PRIVATE_MESSAGES: USE_ROOMS,
    MODERATE_ROOMS: USE_ROOMS,
    MANAGE_ROOMS: USE_ROOMS,
    PERMANENT_INVITES: INVITE_PEOPLE,
}

# Everything an admin can do that cannot be handed out individually. Kept as
# named constants so route decorators read the same way as the grantable ones,
# but User.can() always returns False for these unless the user is an admin.
MANAGE_SETTINGS = 'manage_settings'
MANAGE_USERS    = 'manage_users'

ADMIN_ONLY_PERMISSIONS = (MANAGE_SETTINGS, MANAGE_USERS)

# What the Users screen offers to pick at once, for the library and for Hearth apart. Not
# persisted: an account is at the level its permissions in that group match exactly.
HEARTH_MEMBER = (USE_ROOMS, WRITE_IN_ROOMS, USE_VOICE, SHARE_SCREEN, PRIVATE_MESSAGES)
OWN_UPLOADS = (UPLOAD, EDIT_OWN, DELETE_OWN)
CONTRIBUTOR = (VIEW_PRIVATE, *OWN_UPLOADS, MANAGE_TAGS)
CURATOR = (*CONTRIBUTOR, EDIT_ANY, DELETE_ANY, MANAGE_GAMES, TRANSCODE, MANAGE_LIBRARY, MANAGE_COLLECTIONS)
LEVELS = {
    'library': (
        ('none', 'Basic', ()),
        ('viewer', 'Viewer', (VIEW_PRIVATE,)),
        ('uploader', 'Uploader', OWN_UPLOADS),
        ('contributor', 'Contributor', CONTRIBUTOR),
        ('curator', 'Curator', CURATOR),
    ),
    'hearth': (
        ('none', 'No rooms', ()),
        ('member', 'Member', HEARTH_MEMBER),
        ('moderator', 'Moderator', (*HEARTH_MEMBER, MODERATE_ROOMS)),
        ('manager', 'Manager', (*HEARTH_MEMBER, MODERATE_ROOMS, MANAGE_ROOMS, MANAGE_HEARTH, INVITE_PEOPLE, PERMANENT_INVITES)),
    ),
}

# Whole sets of permissions, for the add-user command, the API and new accounts from an
# invite. These are not persisted: an account is labelled with a preset's name when it
# matches exactly. Order matters: most privileged last.
PRESETS = {
    'viewer': (VIEW_PRIVATE,),
    'hearth': (*OWN_UPLOADS, *HEARTH_MEMBER),
    'contributor': CONTRIBUTOR,
    'curator': CURATOR,
}

PRESET_LABELS = {
    'viewer': 'Viewer',
    'hearth': 'Hearth',
    'contributor': 'Contributor',
    'curator': 'Curator',
}

PERMISSION_LABELS = {
    USE_ROOMS: 'Use rooms',
    WRITE_IN_ROOMS: 'Write in rooms',
    USE_VOICE: 'Talk in voice',
    SHARE_SCREEN: 'Share their screen',
    PRIVATE_MESSAGES: 'Private messages',
    MODERATE_ROOMS: 'Moderate rooms',
    MANAGE_ROOMS: 'Manage rooms',
    MANAGE_HEARTH: 'Change Hearth\'s limits',
    INVITE_PEOPLE: 'Invite people',
    PERMANENT_INVITES: 'Make permanent links',
    VIEW_PRIVATE:   'View private media',
    UPLOAD:         'Upload',
    EDIT_OWN:       'Edit own uploads',
    DELETE_OWN:     'Delete own uploads',
    EDIT_ANY:       'Edit any media',
    DELETE_ANY:     'Delete any media',
    MANAGE_TAGS:    'Manage tags',
    MANAGE_GAMES:   'Manage games',
    TRANSCODE:      'Transcode',
    MANAGE_LIBRARY: 'Manage library',
    MANAGE_COLLECTIONS: 'Manage collections',
    MODERATE_COMMENTS: 'Moderate comments',
    LIVE_STREAM: 'Go live',
    MODERATE_LIVE_CHAT: 'Moderate live chat',
}

PERMISSION_ABOUT = {
    USE_ROOMS: 'See the rooms and who is there, and read',
    WRITE_IN_ROOMS: 'Send messages, reply and react',
    USE_VOICE: 'Join voice rooms, talk and watch screens',
    SHARE_SCREEN: 'Show a game, a window or a whole screen in voice',
    PRIVATE_MESSAGES: 'Send them to people here, and get them',
    MODERATE_ROOMS: 'Delete and pin messages, time out, ban, and remove from voice',
    MANAGE_ROOMS: 'Make, rename, reorder and delete rooms',
    MANAGE_HEARTH: 'Shared screen quality, how many fit in voice, and how long messages are kept',
    INVITE_PEOPLE: 'Make links that create accounts, for a few days and people',
    PERMANENT_INVITES: 'Links that work until they are turned off, and can be guessed',
    VIEW_PRIVATE: 'Also videos and images that others keep private',
    UPLOAD: 'Add videos and images',
    EDIT_OWN: 'Titles, games, and who can see them',
    DELETE_OWN: 'Only what they uploaded themselves',
    EDIT_ANY: 'Everyone\'s, and those without an uploader',
    DELETE_ANY: 'Everyone\'s, and those without an uploader',
    MANAGE_TAGS: 'Make, change, delete and assign tags',
    MANAGE_GAMES: 'Game details and artwork, custom games and folder rules',
    TRANSCODE: 'Start and cancel transcoding',
    MANAGE_LIBRARY: 'The File Manager and library scans',
    MANAGE_COLLECTIONS: 'Make, change and delete collections',
    MODERATE_COMMENTS: 'Delete comments on every video, time out and ban',
    LIVE_STREAM: 'A live room and a stream key of their own',
    MODERATE_LIVE_CHAT: 'Delete messages in every live chat, time out and ban',
}


def permission_json(key):
    """One permission as the website and the app show it."""
    group = next(g for g, _, keys in PERMISSION_GROUPS if key in keys)
    return {'key': key, 'label': PERMISSION_LABELS[key], 'about': PERMISSION_ABOUT[key], 'group': group, 'needs': NEEDS.get(key)}


def working(permissions):
    """The ones of these that do something: with what each needs, and what that needs."""
    held = set(permissions)

    def works(p):
        return p in held and (p not in NEEDS or works(NEEDS[p]))
    return {p for p in held if works(p)}


def levels_of(permissions):
    """{'library': …, 'hearth': …}: the level these permissions are, or None for a mix of
    their own."""
    held = working(permissions)
    return {group: next((key for key, _, level in LEVELS[group] if set(level) == held.intersection(own)), None)
            for group, _, own in PERMISSION_GROUPS if group in LEVELS}


def parse_permissions(raw):
    """Decode a stored permissions column into a set of known, granted keys."""
    if not raw:
        return set()
    try:
        decoded = json.loads(raw)
    except (TypeError, ValueError):
        return set()
    if not isinstance(decoded, list):
        return set()
    return {p for p in decoded if isinstance(p, str) and p in GRANTABLE_PERMISSIONS}


def clean_permissions(values):
    """Reduce caller-supplied permissions to a sorted list of known keys.

    Anything unrecognised is dropped rather than rejected so a client on an older
    build cannot fail the whole request, and so an admin-only key smuggled into
    the list can never be persisted as though it were grantable.
    """
    if not isinstance(values, (list, tuple, set)):
        return []
    return sorted({v for v in values if isinstance(v, str) and v in GRANTABLE_PERMISSIONS})


def serialize_permissions(values):
    return json.dumps(clean_permissions(values))


def preset_for(permissions):
    """Return the preset key whose permission set matches exactly, else None."""
    granted = set(permissions)
    for key, perms in PRESETS.items():
        if granted == set(perms):
            return key
    return None


def describe_permissions(admin, permissions):
    """Human-readable summary used by the admin user list."""
    if admin:
        return 'Administrator'
    granted = set(permissions)
    if not granted:
        return 'No access'
    preset = preset_for(granted)
    if preset:
        return PRESET_LABELS[preset]
    return ' · '.join(PERMISSION_LABELS[p] for p in GRANTABLE_PERMISSIONS if p in granted)


# ---------------------------------------------------------------------------
# Input validators
#
# Usernames appear in URLs (/u/<username>), in generated file paths, and in
# rendered Open Graph metadata, so the accepted character set is deliberately
# narrow: ASCII letters, digits, and the three separators that read naturally in
# a URL. That rules out path traversal, NUL bytes, RTL overrides, homoglyph
# impersonation, and anything needing escaping in HTML, JS, or a shell.
# ---------------------------------------------------------------------------

# What a new account may be called. Short enough for every place that shows a name.
USERNAME_MIN_LENGTH = 5
USERNAME_MAX_LENGTH = 20
# Accounts from before those limits had 2 to 32 characters, and keep their names.
_USERNAME_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_.-]{0,30}[A-Za-z0-9]$')

# Names that would collide with an existing route segment or read as a system
# account. Compared case-insensitively against the normalized username.
RESERVED_USERNAMES = frozenset({
    'admin', 'administrator', 'root', 'system', 'fireshare', 'api', 'static',
    'login', 'logout', 'signup', 'settings', 'account', 'users', 'user', 'u',
    'watch', 'images', 'image', 'videos', 'video', 'games', 'game', 'tags',
    'tag', 'folders', 'folder', 'files', 'public', 'private', 'null', 'undefined',
    'me', 'anonymous', 'deleted',
})

DISPLAY_NAME_MIN_LENGTH = 3
DISPLAY_NAME_MAX_LENGTH = 32
BIO_MAX_LENGTH = 280


def normalize_username(value):
    """Return the canonical form of a username, or None if no account could have it.

    For looking accounts up, also those from before the limits new ones have:
    username_error says whether a new account may have a name.

    NFKC folds the compatibility variants that let two visually identical names
    map to different strings; the result still has to satisfy the ASCII-only
    pattern, so this narrows the input rather than widening it.
    """
    if not isinstance(value, str):
        return None
    candidate = unicodedata.normalize('NFKC', value).strip()
    return candidate if _USERNAME_RE.match(candidate) else None


def is_valid_username(value):
    return normalize_username(value) is not None


def username_error(value):
    """Return a message explaining why a new account can't have a username, or None."""
    normalized = normalize_username(value)
    if normalized is None or not USERNAME_MIN_LENGTH <= len(normalized) <= USERNAME_MAX_LENGTH:
        return (
            f'Usernames must be {USERNAME_MIN_LENGTH}-{USERNAME_MAX_LENGTH} characters, '
            'use only letters, numbers, dots, dashes, and underscores, and start and '
            'end with a letter or number.'
        )
    if normalized.lower() in RESERVED_USERNAMES:
        return f'"{normalized}" is reserved and cannot be used as a username.'
    return None


# Stripped from free-text profile fields: C0/C1 control characters, the
# zero-width joiners, and the bidi overrides that can reorder rendered text to
# disguise what a name actually says. Values are escaped at render time by React
# and by Jinja, so this is about storing clean data, not about output safety.
_CONTROL_CHARS = re.compile(
    '['
    '\x00-\x1F'      # C0 controls, incl. NUL
    '\x7F-\x9F'      # DEL and C1 controls
    '\u200B-\u200F'  # zero-width space/joiners, LRM/RLM
    '\u202A-\u202E'  # bidi embedding and overrides
    '\u2060-\u2064'  # word joiner, invisible operators
    '\u2066-\u2069'  # bidi isolates
    '\uFEFF'          # zero-width no-break space / BOM
    ']'
)


def clean_text_field(value, max_length):
    """Normalize and length-cap a free-text profile field. Returns None if empty."""
    if not isinstance(value, str):
        return None
    cleaned = unicodedata.normalize('NFKC', value)
    cleaned = _CONTROL_CHARS.sub('', cleaned).strip()
    if not cleaned:
        return None
    return cleaned[:max_length]


def clean_display_name(value):
    return clean_text_field(value, DISPLAY_NAME_MAX_LENGTH)


def display_name_error(value, now=None):
    """Return a message explaining why a display name is unacceptable, or None. Going
    without one is fine, and so is keeping the one an account has `now`, which may be from
    before these limits."""
    name = clean_text_field(value, DISPLAY_NAME_MAX_LENGTH + 1)
    if name is None or DISPLAY_NAME_MIN_LENGTH <= len(name) <= DISPLAY_NAME_MAX_LENGTH:
        return None
    if now and isinstance(value, str) and value.strip() == now:
        return None
    return f'Display names must be {DISPLAY_NAME_MIN_LENGTH}-{DISPLAY_NAME_MAX_LENGTH} characters.'


def changed_display_name(value, now):
    """The display name to store for one that passed display_name_error."""
    return now if now and isinstance(value, str) and value.strip() == now else clean_display_name(value)


def clean_bio(value):
    return clean_text_field(value, BIO_MAX_LENGTH)


PASSWORD_MIN_LENGTH = 8
PASSWORD_MAX_LENGTH = 1024


def password_error(value):
    """Return a message explaining why a password is unacceptable, or None.

    The upper bound matters: pbkdf2 will happily hash a 10MB string and burn the
    worker doing it, so an unbounded password field is a cheap denial of service.
    """
    if not isinstance(value, str) or not value:
        return 'A password is required.'
    if len(value) < PASSWORD_MIN_LENGTH:
        return f'Passwords must be at least {PASSWORD_MIN_LENGTH} characters.'
    if len(value) > PASSWORD_MAX_LENGTH:
        return f'Passwords cannot be longer than {PASSWORD_MAX_LENGTH} characters.'
    return None
