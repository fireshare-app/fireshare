import hashlib
import json
import uuid as uuid_lib
from datetime import datetime
from flask_login import UserMixin
from sqlalchemy import event
from sqlalchemy.orm import with_loader_criteria
from . import db
from .constants import TONEMAP_OPERATORS
from . import permissions as perms
from . import media_codecs
from . import video_edit

class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(100), unique=True)
    password = db.Column(db.String(256), nullable=True)
    # Defaults to False: a user created without an explicit admin flag must not
    # inherit administrator rights (the old default=True silently minted admins
    # through /api/signup and `fireshare add-user`). Left nullable to match the
    # existing column — forcing NOT NULL would rebuild this table on upgrade, and
    # the migration normalizes the NULLs that older rows could carry.
    admin = db.Column(db.Boolean, default=False)
    last_seen_version = db.Column(db.String(32), nullable=True)
    totp_secret = db.Column(db.String(64), nullable=True)
    mfa_enabled = db.Column(db.Boolean, nullable=False, default=False, server_default='0')
    totp_last_used = db.Column(db.Integer, nullable=True)  # last accepted 30s TOTP timestep, blocks code replay

    # Granted capability keys as a JSON array. Ignored entirely when admin is set.
    permissions = db.Column(db.Text, nullable=True)
    disabled = db.Column(db.Boolean, nullable=False, default=False, server_default='0')
    # Marks the account ADMIN_USERNAME / ADMIN_PASSWORD manage at boot. Pinning it to
    # a specific row keeps that logic from rewriting an arbitrary administrator once
    # more than one exists.
    env_managed = db.Column(db.Boolean, nullable=False, default=False, server_default='0')
    # Hash of the ADMIN_PASSWORD value last applied to this account. Boot sets the
    # password only when ADMIN_PASSWORD no longer matches it, so a password changed
    # in Fireshare is kept until the operator picks a new ADMIN_PASSWORD.
    env_password_hash = db.Column(db.String(256), nullable=True)
    must_change_password = db.Column(db.Boolean, nullable=False, default=False, server_default='0')
    invite_token_hash = db.Column(db.String(64), nullable=True, index=True)  # sha256 hex, never the raw token
    invite_expires_at = db.Column(db.DateTime(), nullable=True)
    created_at = db.Column(db.DateTime(), nullable=True)
    last_login_at = db.Column(db.DateTime(), nullable=True)
    # How much this account's uploads may take up, in bytes (user_storage.py).
    # None: the server's default for accounts. 0: no limit, whatever the default.
    storage_limit_bytes = db.Column(db.BigInteger, nullable=True)

    # Profile
    display_name = db.Column(db.String(64), nullable=True)
    bio = db.Column(db.String(280), nullable=True)
    profile_public = db.Column(db.Boolean, nullable=False, default=True, server_default='1')
    # 0 = no avatar uploaded. Bumped on each upload so clients can cache the file
    # forever and still pick up a change.
    avatar_version = db.Column(db.Integer, nullable=False, default=0, server_default='0')
    # Whether that picture moves: there is an animation of it beside the still one.
    avatar_animated = db.Column(db.Boolean, nullable=False, default=False, server_default='0')
    # 0 = no uploaded banner, so the profile falls back to the most-uploaded
    # game's art and then to a generated gradient.
    banner_version = db.Column(db.Integer, nullable=False, default=0, server_default='0')
    # How they chose to be shown in Hearth while it is open: 'away', or
    # 'invisible' to look offline. None: online.
    presence = db.Column(db.String(16), nullable=True)
    # Who may write to them privately in Hearth: known, or None for everyone here.
    private_from = db.Column(db.String(8), nullable=True)

    # Set for someone whose posts another service saves here: its key for them
    # (poster_profiles.py).
    poster_key = db.Column(db.String(64), nullable=True, unique=True, index=True)
    # What made the profile, as a name to show ("Discord"), and a hash of the address
    # its picture came from.
    poster_source = db.Column(db.String(32), nullable=True)
    poster_avatar = db.Column(db.String(64), nullable=True)

    # Long-lived credentials for machine uploads. Deleted with the account: a
    # token outliving its owner would authenticate as a user that no longer exists.
    upload_tokens = db.relationship(
        "UploadToken", back_populates="user", cascade="all, delete-orphan", lazy="select"
    )

    @property
    def granted_permissions(self):
        """The set of grantable keys this user holds (empty for admins, who bypass)."""
        return perms.parse_permissions(self.permissions)

    def can(self, permission):
        """Whether this user may perform the named capability."""
        if self.disabled or self.profile_only:
            return False
        if self.admin:
            return True
        if permission not in perms.GRANTABLE_PERMISSIONS:
            return False  # admin-only capability, never grantable
        # Nor with only half of what it takes: sharing a screen without voice, say.
        return permission in perms.working(self.granted_permissions)

    def can_modify(self, media, action):
        """Whether this user may 'edit' or 'delete' a specific Video or Image.

        Ownership is only honoured for media that actually has an uploader: legacy
        rows scanned off disk carry uploaded_by=None, and `None == None` would
        otherwise hand every one of them to any user holding *_own.
        """
        if action not in ('edit', 'delete'):
            raise ValueError(f"unknown action {action!r}")
        if self.can(f'{action}_any'):
            return True
        owner_id = getattr(media, 'uploaded_by', None)
        return (
            self.can(f'{action}_own')
            and owner_id is not None
            and owner_id == self.id
        )

    @property
    def profile_only(self):
        """Whether this is a poster's profile that nobody can sign in to."""
        return bool(self.poster_key) and not (self.password or self.invite_token_hash or self.admin)

    @property
    def has_avatar(self):
        return bool(self.avatar_version)

    @property
    def has_banner(self):
        return bool(self.banner_version)

    @property
    def name(self):
        """The name to show for this user anywhere in the UI."""
        return self.display_name or self.username

    def avatar_url(self):
        """Where the picture is, standing still. One that has "animated=1" in its address
        moves at that address with "&play=1" added."""
        if not self.has_avatar:
            return None
        return f"/api/users/{self.username}/avatar?v={self.avatar_version}{'&animated=1' if self.avatar_animated else ''}"

    def banner_url(self):
        if not self.has_banner:
            return None
        return f"/api/users/{self.username}/banner?v={self.banner_version}"

    def mention_json(self):
        """The compact uploader reference embedded in video and image payloads."""
        return {
            "username": self.username,
            "display_name": self.display_name,
            "name": self.name,
            "avatar_url": self.avatar_url(),
        }

    def profile_json(self):
        """The public-facing profile payload."""
        return {
            "username": self.username,
            "display_name": self.display_name,
            "name": self.name,
            "bio": self.bio,
            "avatar_url": self.avatar_url(),
            "has_avatar": self.has_avatar,
            "banner_url": self.banner_url(),
            "has_banner": self.has_banner,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }

    def admin_json(self):
        """The privileged payload for the admin user list. Never leaves an admin route."""
        granted = sorted(self.granted_permissions)
        if self.invite_token_hash:
            status = 'invited'
        elif self.disabled:
            status = 'disabled'
        else:
            status = 'active'
        return {
            "id": self.id,
            "username": self.username,
            "display_name": self.display_name,
            "name": self.name,
            "admin": bool(self.admin),
            "permissions": granted,
            "permissions_label": perms.describe_permissions(self.admin, granted),
            "preset": perms.preset_for(granted) if not self.admin else 'admin',
            "levels": None if self.admin else perms.levels_of(granted),
            "disabled": bool(self.disabled),
            "env_managed": bool(self.env_managed),
            "mfa_enabled": bool(self.mfa_enabled),
            "must_change_password": bool(self.must_change_password),
            "profile_public": bool(self.profile_public),
            "avatar_url": self.avatar_url(),
            "status": status,
            "profile_only": self.profile_only,
            "created_by": self.poster_source,
            "invite_expires_at": self.invite_expires_at.isoformat() if self.invite_expires_at else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "last_login_at": self.last_login_at.isoformat() if self.last_login_at else None,
        }

    def __repr__(self):
        return "<User {} {}>".format(self.id, self.username)

class Video(db.Model):
    __tablename__ = "video"

    id        = db.Column(db.Integer, primary_key=True)
    video_id  = db.Column(db.String(32), index=True, nullable=False)
    extension = db.Column(db.String(8), nullable=False)
    path      = db.Column(db.String(2048), index=True, nullable=False)
    available = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime())
    updated_at = db.Column(db.DateTime())
    # The file's size and modified time when its id was last hashed from it. A scan
    # that finds the file at this path unchanged reuses video_id instead of reading
    # 16 MB of it again. None until a scan has recorded them.
    scan_size     = db.Column(db.BigInteger, nullable=True)
    scan_mtime_ns = db.Column(db.BigInteger, nullable=True)
    recorded_at = db.Column(db.DateTime(), nullable=True)  # Extracted from filename
    source_folder = db.Column(db.String(256), nullable=True)  # Original folder name for game detection
    folder_id = db.Column(db.Integer, db.ForeignKey("media_folder.id"), nullable=True)
    # None for anonymous public uploads and for anything scanned off disk before
    # profiles existed. Cleared (never cascaded) when the uploader is deleted.
    uploaded_by = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True, index=True)
    # Where a video made in Fireshare came from: 'video' (saved from another video in
    # the editor), 'vod' or 'live' (a clip of a stream); the id of that video or
    # broadcast; and where in it this one starts, in seconds. 'import' is one another
    # service saved here (media_import.py), with the import's id. None for the rest.
    source_kind  = db.Column(db.String(16), nullable=True)
    source_id    = db.Column(db.String(32), nullable=True, index=True)
    source_start = db.Column(db.Float, nullable=True)
    # Who posted an imported video where it came from, as a name to show, when its
    # uploader is the owner of the library. None when it is under a profile of theirs.
    credited_to  = db.Column(db.String(80), nullable=True)
    # Whose stream it is a clip of. Kept here so they are still credited, and can still
    # delete it, once the stream itself is gone.
    source_user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True, index=True)
    # Set while it is in the trash (trash.py): when, by whom, and where its file waits,
    # from the media folder (None: the file was in the bucket, or already missing).
    # Rows with deleted_at are left out of every query (_hide_trashed below).
    deleted_at = db.Column(db.DateTime(), nullable=True, index=True)
    deleted_by = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True)
    trash_path = db.Column(db.String(2048), nullable=True)

    info      = db.relationship("VideoInfo", back_populates="video", uselist=False, lazy="joined")
    uploader  = db.relationship("User", lazy="joined", foreign_keys=[uploaded_by])

    def json(self):
        j = {
            "video_id": self.video_id,
            "extension": self.extension,
            "path": self.path,
            "available": self.available,
            "recorded_at": self.recorded_at.isoformat() if self.recorded_at else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
            "info": self.info.json(),
            "uploader": self.uploader.mention_json() if self.uploader else None,
            "credited_to": self.credited_to,
        }
        return j

    def __repr__(self):
        return "<Video {}>".format(self.video_id)

class VideoInfo(db.Model):
    __tablename__ = "video_info"

    id          = db.Column(db.Integer, primary_key=True)
    video_id    = db.Column(db.String(32), db.ForeignKey("video.video_id"), index=True, nullable=False)
    title       = db.Column(db.String(256), index=True)
    description = db.Column(db.String(2048))
    info        = db.Column(db.Text)
    duration    = db.Column(db.Float)
    width       = db.Column(db.Integer)
    height      = db.Column(db.Integer)
    private     = db.Column(db.Boolean, default=True)
    has_480p    = db.Column(db.Boolean, default=False)
    has_720p    = db.Column(db.Boolean, default=False)
    has_1080p   = db.Column(db.Boolean, default=False)
    start_time    = db.Column(db.Float, nullable=True)
    end_time      = db.Column(db.Float, nullable=True)
    has_crop      = db.Column(db.Boolean, default=False)
    # The editor's edit list (video_edit), as JSON, for an edit a plain crop can't
    # express: several segments, transitions, or an audio mix. Its render is the
    # crop file (has_crop), with start_time and end_time left empty.
    edit          = db.Column(db.Text, nullable=True)
    # HDR sources. is_hdr is None until the stored stream tags have been checked.
    # tonemap is the operator the SDR copy is made with (None: none wanted), has_sdr
    # says the copy is in place, and sdr_error keeps the last failure for the editor.
    is_hdr        = db.Column(db.Boolean, nullable=True)
    tonemap       = db.Column(db.String(16), nullable=True)
    has_sdr       = db.Column(db.Boolean, default=False)
    sdr_error     = db.Column(db.String(512), nullable=True)
    password_hash = db.Column(db.String(256), nullable=True)
    # Set while the new-video webhooks are held back for this video: until it is
    # made public, and, when the admin has chosen to wait for them, until the
    # transcode run is done with it (webhook_awaiting_transcodes). Whichever of the
    # two comes last posts them and clears it.
    webhook_pending = db.Column(db.Boolean, default=False)
    webhook_awaiting_transcodes = db.Column(db.Boolean, default=False)
    # The owner turned comments off for this video.
    comments_off  = db.Column(db.Boolean, nullable=False, default=False, server_default='0')
    # The tracks of the recording its owner lets viewers pick, besides the one that plays
    # by itself: a JSON list of their numbers. None: no choice (audio_tracks).
    viewer_tracks = db.Column(db.String(200), nullable=True)
    # Set while only ShareLinks open it ("Only links I create"), besides those who may
    # edit it or see private media: 'links' when it was on the feed before, 'links-p'
    # when it was private already. Counts only with `private` (links_only).
    link_access   = db.Column(db.String(8), nullable=True)
    # Sent to a room in Hearth, and only meant to be seen there: the website's
    # lists leave it out (helpers.in_library). Its link, and the room, open it as ever.
    chat_only     = db.Column(db.Boolean, nullable=False, default=False, server_default='0')

    video       = db.relationship("Video", back_populates="info", uselist=False, lazy="joined")

    @property
    def edit_summary_version(self):
        return (_edit_summary(self.edit_spec) or {}).get('version')

    @property
    def offered_tracks(self):
        from . import audio_tracks
        return audio_tracks.offered(self) if self.viewer_tracks else []

    @property
    def links_only(self):
        """Whether its own link is closed, and only a ShareLink opens it to visitors. A
        video anyone finds on the feed never is, however it came to be public."""
        return bool(self.link_access and self.private)

    @property
    def vcodec(self):
        info = json.loads(self.info) if self.info else None
        vcodec = [i for i in info if i["codec_type"] == "video"][0] if info else None
        return vcodec

    @property
    def tonemap_operator(self):
        """The operator the SDR copy is made with, or None. The column also records an
        explicit 'none' when the tone map was removed, which only the scan cares about."""
        return self.tonemap if self.tonemap in TONEMAP_OPERATORS else None

    @property
    def hdr_format(self):
        """'pq' or 'hlg' for an HDR source (an untagged one is taken as PQ), else None."""
        if not self.is_hdr:
            return None
        try:
            transfer = (self.vcodec or {}).get('color_transfer') or ''
        except (IndexError, TypeError, ValueError):
            transfer = ''
        return 'hlg' if transfer.lower() == 'arib-std-b67' else 'pq'

    @property
    def framerate(self):
        if self.vcodec:
            frn, frd = self.vcodec.get("r_frame_rate", "").split("/")
            return round(float(frn)/float(frd))
        else:
            return None

    @property
    def edit_spec(self):
        """The editor's edit list (video_edit), or None for a plain crop or none."""
        return video_edit.load(self.edit)

    @property
    def audio_streams(self):
        """The original's audio streams as ffprobe described them, in order."""
        try:
            streams = json.loads(self.info) if self.info else []
        except ValueError:
            return []
        return [s for s in streams if isinstance(s, dict) and s.get("codec_type") == "audio"]

    def _cropped_duration(self):
        """Return the effective duration, accounting for crop start/end times, or the
        rendered edit's length."""
        if not self.has_crop:
            return self.duration
        edit = self.edit_spec
        if edit:
            return video_edit.output_duration(edit)
        start = self.start_time or 0
        end = self.end_time if self.end_time is not None else self.duration
        return end - start

    def played_at(self, at):
        """Where second `at` of the original is in what plays of it, or None when it was cut."""
        if not self.has_crop:
            return at
        edit = self.edit_spec
        if edit:
            return video_edit.played_at(edit, at)
        start = self.start_time or 0
        return at - start if at >= start and (self.end_time is None or at <= self.end_time) else None

    def original_at(self, at):
        """The second of the original that plays at `at`: played_at the other way."""
        if not self.has_crop:
            return at
        edit = self.edit_spec
        if edit:
            return video_edit.original_at(edit, at)
        at += self.start_time or 0
        return at if self.end_time is None else min(at, self.end_time)

    @property
    def played_size(self):
        """The (width, height) of what plays: the original's, unless an edit gave the
        video another shape."""
        edit = self.edit_spec if self.has_crop else None
        size = self.original_size
        return video_edit.frame_size(edit, size) if edit and edit.get('frame') and all(size) else (self.width, self.height)

    @property
    def original_size(self):
        """The original's (width, height), turned the way it plays."""
        try:
            size = video_edit.stream_size(self.vcodec)
        except (IndexError, TypeError, ValueError, KeyError):
            size = None
        return size or (self.width, self.height)

    def json(self):
        stream = self.vcodec
        width, height = self.played_size
        return {
            "title": self.title,
            "description": self.description,
            "private": self.private,
            "width": width,
            "height": height,
            # The original's own size, for the editor.
            "original_width": self.width,
            "original_height": self.height,
            "duration": round(self._cropped_duration()) if self.duration else 0,
            "framerate": self.framerate,
            # What the player needs to ask the browser whether the source will
            # play smoothly, before choosing it over a transcode.
            "codec": media_codecs.codec_string(stream),
            "bitrate": media_codecs.stream_bitrate(stream),
            "has_480p": self.has_480p,
            "has_720p": self.has_720p,
            "has_1080p": self.has_1080p,
            "start_time": self.start_time,
            "end_time": self.end_time,
            "has_crop": self.has_crop or False,
            # What the edit is, for the modal's summary: how many segments and joins.
            "edit_summary": _edit_summary(self.edit_spec) if self.has_crop else None,
            "is_hdr": bool(self.is_hdr),
            "hdr_format": self.hdr_format,
            "tonemap": self.tonemap_operator,
            "has_sdr": self.has_sdr or False,
            "sdr_error": self.sdr_error,
            "has_password": bool(self.password_hash),
            "comments_off": bool(self.comments_off),
            "links_only": self.links_only,
            "chat_only": bool(self.chat_only),
            # The tracks the player's Audio menu lists; none for most videos.
            "audio_tracks": self.offered_tracks,
        }

    def __repr__(self):
        return "<VideoInfo {} {}>".format(self.video_id, self.title)


def _edit_summary(edit):
    """What the modal says of a rendered edit, and a version that changes with the edit,
    for the URLs of its files: each render replaces the crop file under the same name."""
    if not edit:
        return None
    return {
        "segments": len(edit["segments"]),
        "transitions": sum(1 for t in edit["transitions"] if t["type"] != "cut"),
        "audio": (edit.get("audio") or {}).get("mode"),
        "version": hashlib.sha1(video_edit.dump(edit).encode()).hexdigest()[:10],
    }

# Public ids for custom games start here. steamgriddb_id doubles as the public
# game id everywhere (asset directory, /games/<id>, nginx alias), so a game that
# never came from SteamGridDB still needs one. SteamGridDB ids are a few million
# and climb slowly, so allocating ours at a billion plus the row id keeps the two
# namespaces apart without touching any of those routes.
CUSTOM_GAME_ID_BASE = 1_000_000_000


class GameMetadata(db.Model):
    __tablename__ = "game_metadata"

    id                  = db.Column(db.Integer, primary_key=True)
    steamgriddb_id      = db.Column(db.Integer, index=True, nullable=True)
    # True for a game a curator added by hand with uploaded artwork. Its
    # steamgriddb_id is CUSTOM_GAME_ID_BASE + id, never a real SteamGridDB id.
    is_custom           = db.Column(db.Boolean, nullable=False, default=False, server_default='0')
    name                = db.Column(db.String(256), index=True, nullable=False)
    release_date        = db.Column(db.String(64), nullable=True)
    hero_url            = db.Column(db.String(2048), nullable=True)
    logo_url            = db.Column(db.String(2048), nullable=True)
    icon_url            = db.Column(db.String(2048), nullable=True)
    created_at          = db.Column(db.DateTime())
    updated_at          = db.Column(db.DateTime())

    videos              = db.relationship("VideoGameLink", back_populates="game")

    def json(self):
        from flask import current_app

        hero_url = None
        banner_url = None
        logo_url = None
        icon_url = None

        if self.steamgriddb_id:
            if current_app.config.get('SERVE_GAME_ASSETS_NGINX'):
                domain = f"https://{current_app.config['DOMAIN']}" if current_app.config.get('DOMAIN') else ""
                base = f"{domain}/_content/game_assets/{self.steamgriddb_id}"
            else:
                base = f"/api/game/assets/{self.steamgriddb_id}"
            hero_url   = f"{base}/hero_1.webp"
            banner_url = f"{base}/hero_2.webp"
            logo_url   = f"{base}/logo_1.webp"
            icon_url   = f"{base}/icon_1.webp"

        return {
            "id": self.id,
            "steamgriddb_id": self.steamgriddb_id,
            "custom": bool(self.is_custom),
            "name": self.name,
            "release_date": self.release_date,
            "hero_url": hero_url,
            "banner_url": banner_url,
            "logo_url": logo_url,
            "icon_url": icon_url,
        }

    def __repr__(self):
        return "<GameMetadata {} {}>".format(self.id, self.name)

class VideoGameLink(db.Model):
    __tablename__ = "video_game_link"
    __table_args__ = (db.UniqueConstraint("video_id", "game_id"),)

    id          = db.Column(db.Integer, primary_key=True)
    video_id    = db.Column(db.String(32), db.ForeignKey("video.video_id"), nullable=False)
    game_id     = db.Column(db.Integer, db.ForeignKey("game_metadata.id"), nullable=False)
    created_at  = db.Column(db.DateTime())

    video       = db.relationship("Video")
    game        = db.relationship("GameMetadata", back_populates="videos")

    def json(self):
        return {
            "video_id": self.video_id,
            "game_id": self.game_id,
            "game": self.game.json() if self.game else None,
        }

    def __repr__(self):
        return "<VideoGameLink video:{} game:{}>".format(self.video_id, self.game_id)

class FolderRule(db.Model):
    __tablename__ = "folder_rule"

    id          = db.Column(db.Integer, primary_key=True)
    folder_path = db.Column(db.String(2048), unique=True, nullable=False)
    game_id     = db.Column(db.Integer, db.ForeignKey("game_metadata.id"), nullable=False)

    game        = db.relationship("GameMetadata")

    def json(self):
        return {
            "id": self.id,
            "folder_path": self.folder_path,
            "game_id": self.game_id,
            "game": self.game.json() if self.game else None,
        }

    def __repr__(self):
        return "<FolderRule {} -> game:{}>".format(self.folder_path, self.game_id)


class ImageFolderRule(db.Model):
    __tablename__ = "image_folder_rule"

    id          = db.Column(db.Integer, primary_key=True)
    folder_path = db.Column(db.String(2048), unique=True, nullable=False)
    game_id     = db.Column(db.Integer, db.ForeignKey("game_metadata.id"), nullable=False)

    game        = db.relationship("GameMetadata")

    def json(self):
        return {
            "id": self.id,
            "folder_path": self.folder_path,
            "game_id": self.game_id,
            "game": self.game.json() if self.game else None,
        }

    def __repr__(self):
        return "<ImageFolderRule {} -> game:{}>".format(self.folder_path, self.game_id)


class CustomTag(db.Model):
    __tablename__ = "custom_tag"

    id         = db.Column(db.Integer, primary_key=True)
    name       = db.Column(db.String(256), unique=True, nullable=False, index=True)
    color      = db.Column(db.String(7), nullable=True)   # hex, e.g. "#FF5733"
    # The game this tag belongs to, which tag pickers and the Tags page group it
    # under. None for a general tag. Cleared when the game is deleted.
    game_id    = db.Column(db.Integer, db.ForeignKey("game_metadata.id"), nullable=True, index=True)
    created_at = db.Column(db.DateTime())
    updated_at = db.Column(db.DateTime())

    videos     = db.relationship("VideoTagLink", back_populates="tag")
    game       = db.relationship("GameMetadata", lazy="joined")

    def json(self):
        # Left out for a viewer the Games list hides the game from.
        from .api.game import tag_game_visible
        game = self.game if self.game is not None and tag_game_visible(self.game) else None
        return {
            "id": self.id,
            "name": self.name,
            "color": self.color,
            "game_id": self.game_id if game else None,
            # Enough to group by and to label the group.
            "game": {"id": game.id, "name": game.name, "icon_url": game.json()["icon_url"]} if game else None,
        }

    def __repr__(self):
        return "<CustomTag {} {}>".format(self.id, self.name)


class VideoTagLink(db.Model):
    __tablename__ = "video_tag_link"
    __table_args__ = (db.UniqueConstraint("video_id", "tag_id"),)

    id         = db.Column(db.Integer, primary_key=True)
    video_id   = db.Column(db.String(32), db.ForeignKey("video.video_id"), nullable=False)
    tag_id     = db.Column(db.Integer, db.ForeignKey("custom_tag.id"), nullable=False)
    created_at = db.Column(db.DateTime())

    video      = db.relationship("Video")
    tag        = db.relationship("CustomTag", back_populates="videos")

    def json(self):
        return {
            "video_id": self.video_id,
            "tag_id": self.tag_id,
            "tag": self.tag.json() if self.tag else None,
        }

    def __repr__(self):
        return "<VideoTagLink video:{} tag:{}>".format(self.video_id, self.tag_id)


class VideoView(db.Model):
    __tablename__ = "video_view"
    __table_args__ = (
        db.UniqueConstraint('video_id', 'ip_address'),
    )

    id          = db.Column(db.Integer, primary_key=True)
    video_id    = db.Column(db.String(32), db.ForeignKey("video.video_id"), nullable=False)
    ip_address  = db.Column(db.String(256), nullable=False)

    def json(self):
        return {
            "video_id": self.video_id,
            "ip_address": self.ip_address,
        }

    @classmethod
    def count(cls, video_id):
        return cls.query.filter_by(video_id=video_id).count()

    @classmethod
    def add_view(cls, video_id, ip_address):
        exists = cls.query.filter_by(video_id=video_id, ip_address=ip_address).first()
        if not exists:
            db.session.add(cls(video_id=video_id, ip_address=ip_address))
            db.session.commit()

    def __repr__(self):
        return "<VideoViews {} {}>".format(self.video_id, self.ip_address)


# ---------------------------------------------------------------------------
# Image models
# ---------------------------------------------------------------------------

class Image(db.Model):
    __tablename__ = "image"

    id            = db.Column(db.Integer, primary_key=True)
    image_id      = db.Column(db.String(32), index=True, nullable=False)
    extension     = db.Column(db.String(8), nullable=False)
    path          = db.Column(db.String(2048), index=True, nullable=False)
    available     = db.Column(db.Boolean, default=True)
    created_at    = db.Column(db.DateTime())
    updated_at    = db.Column(db.DateTime())
    # As on Video: the file's size and modified time when image_id was last hashed.
    scan_size     = db.Column(db.BigInteger, nullable=True)
    scan_mtime_ns = db.Column(db.BigInteger, nullable=True)
    source_folder = db.Column(db.String(256), nullable=True)
    folder_id     = db.Column(db.Integer, db.ForeignKey("media_folder.id"), nullable=True)
    # See Video.uploaded_by.
    uploaded_by   = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True, index=True)
    # As on Video. source_kind is only ever 'import'.
    source_kind   = db.Column(db.String(16), nullable=True)
    credited_to   = db.Column(db.String(80), nullable=True)
    # See Video.deleted_at.
    deleted_at    = db.Column(db.DateTime(), nullable=True, index=True)
    deleted_by    = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True)
    trash_path    = db.Column(db.String(2048), nullable=True)

    info          = db.relationship("ImageInfo", back_populates="image", uselist=False, lazy="joined")
    uploader      = db.relationship("User", lazy="joined", foreign_keys=[uploaded_by])

    def json(self):
        return {
            "image_id": self.image_id,
            "extension": self.extension,
            "path": self.path,
            "available": self.available,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
            "info": self.info.json() if self.info else {},
            "uploader": self.uploader.mention_json() if self.uploader else None,
            "credited_to": self.credited_to,
        }

    def __repr__(self):
        return "<Image {}>".format(self.image_id)


class ImageInfo(db.Model):
    __tablename__ = "image_info"

    id            = db.Column(db.Integer, primary_key=True)
    image_id      = db.Column(db.String(32), db.ForeignKey("image.image_id"), index=True, nullable=False)
    title         = db.Column(db.String(256), index=True)
    description   = db.Column(db.String(2048))
    width         = db.Column(db.Integer)
    height        = db.Column(db.Integer)
    file_size     = db.Column(db.Integer)
    private       = db.Column(db.Boolean, default=True)
    has_webp      = db.Column(db.Boolean, default=False)
    has_thumbnail = db.Column(db.Boolean, default=False)
    # See VideoInfo.chat_only.
    chat_only     = db.Column(db.Boolean, nullable=False, default=False, server_default='0')

    image         = db.relationship("Image", back_populates="info", uselist=False, lazy="joined")

    def json(self):
        return {
            "title": self.title,
            "description": self.description,
            "private": self.private,
            "width": self.width,
            "height": self.height,
            "file_size": self.file_size,
            "has_webp": self.has_webp,
            "has_thumbnail": self.has_thumbnail,
            "chat_only": bool(self.chat_only),
        }

    def __repr__(self):
        return "<ImageInfo {} {}>".format(self.image_id, self.title)


class ImageGameLink(db.Model):
    __tablename__ = "image_game_link"
    __table_args__ = (db.UniqueConstraint("image_id", "game_id"),)

    id         = db.Column(db.Integer, primary_key=True)
    image_id   = db.Column(db.String(32), db.ForeignKey("image.image_id"), nullable=False)
    game_id    = db.Column(db.Integer, db.ForeignKey("game_metadata.id"), nullable=False)
    created_at = db.Column(db.DateTime())

    image      = db.relationship("Image")
    game       = db.relationship("GameMetadata")

    def json(self):
        return {
            "image_id": self.image_id,
            "game_id": self.game_id,
            "game": self.game.json() if self.game else None,
        }

    def __repr__(self):
        return "<ImageGameLink image:{} game:{}>".format(self.image_id, self.game_id)


class ImageTagLink(db.Model):
    __tablename__ = "image_tag_link"
    __table_args__ = (db.UniqueConstraint("image_id", "tag_id"),)

    id         = db.Column(db.Integer, primary_key=True)
    image_id   = db.Column(db.String(32), db.ForeignKey("image.image_id"), nullable=False)
    tag_id     = db.Column(db.Integer, db.ForeignKey("custom_tag.id"), nullable=False)
    created_at = db.Column(db.DateTime())

    image      = db.relationship("Image")
    tag        = db.relationship("CustomTag")

    def json(self):
        return {
            "image_id": self.image_id,
            "tag_id": self.tag_id,
            "tag": self.tag.json() if self.tag else None,
        }

    def __repr__(self):
        return "<ImageTagLink image:{} tag:{}>".format(self.image_id, self.tag_id)


class ImageView(db.Model):
    __tablename__ = "image_view"
    __table_args__ = (db.UniqueConstraint("image_id", "ip_address"),)

    id         = db.Column(db.Integer, primary_key=True)
    image_id   = db.Column(db.String(32), db.ForeignKey("image.image_id"), nullable=False)
    ip_address = db.Column(db.String(256), nullable=False)

    def json(self):
        return {
            "image_id": self.image_id,
            "ip_address": self.ip_address,
        }

    @classmethod
    def count(cls, image_id):
        return cls.query.filter_by(image_id=image_id).count()

    @classmethod
    def add_view(cls, image_id, ip_address):
        exists = cls.query.filter_by(image_id=image_id, ip_address=ip_address).first()
        if not exists:
            db.session.add(cls(image_id=image_id, ip_address=ip_address))
            db.session.commit()

    def __repr__(self):
        return "<ImageView {} {}>".format(self.image_id, self.ip_address)


class MediaFolder(db.Model):
    __tablename__ = "media_folder"
    __table_args__ = (
        db.UniqueConstraint("path", "media_type", name="uq_media_folder_path_media_type"),
    )

    id         = db.Column(db.Integer, primary_key=True)
    uuid       = db.Column(db.String(32), unique=True, index=True, nullable=False, default=lambda: uuid_lib.uuid4().hex)
    path       = db.Column(db.String(2048), index=True, nullable=False)
    media_type = db.Column(db.String(16), nullable=False)
    private    = db.Column(db.Boolean, default=True)
    available  = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime())
    updated_at = db.Column(db.DateTime())

    def json(self):
        import os
        name = os.path.basename(self.path.rstrip('/')) or self.path
        return {
            "uuid": self.uuid,
            "name": name,
            "media_type": self.media_type,
            "private": self.private,
            "available": self.available,
        }

    def on_disk(self):
        """Whether the folder's directory is in the library, with or without files in it."""
        import os
        from flask import current_app
        root = current_app.config['PATHS'].get('images' if self.media_type == 'image' else 'video')
        return bool(root) and os.path.isdir(os.path.join(root, self.path))

    @staticmethod
    def cleanup_if_orphaned(folder_id, model):
        """Delete a MediaFolder if it has no remaining members of the given model (Video or Image)."""
        if folder_id is None:
            return
        remaining = model.query.filter_by(folder_id=folder_id).count()
        if remaining == 0:
            MediaFolder.query.filter_by(id=folder_id).delete()
            db.session.commit()

    def __repr__(self):
        return "<MediaFolder {} {} ({})>".format(self.uuid, self.path, self.media_type)


# Who may open a collection. Exactly one applies, so a collection is never both
# password protected and limited to accounts.
#   public   - listed for everyone, and anyone can watch it.
#   private  - link-only, as private media is elsewhere: listed only for accounts
#              that may see private media, but anyone holding the link can watch.
#   password - listed with a lock; visitors without an account need the password.
#   users    - signed-in accounts only: every account (audience 'all') or the
#              accounts named in CollectionMember (audience 'specific').
COLLECTION_ACCESS_MODES = ('public', 'private', 'password', 'users')
COLLECTION_AUDIENCES = ('all', 'specific')


class Collection(db.Model):
    __tablename__ = "collection"

    id          = db.Column(db.Integer, primary_key=True)
    # The id in every URL. Random, so a link-only collection cannot be found by
    # counting through ids.
    uuid        = db.Column(db.String(32), unique=True, index=True, nullable=False, default=lambda: uuid_lib.uuid4().hex)
    title       = db.Column(db.String(128), nullable=False)
    description = db.Column(db.String(2048), nullable=True)
    access      = db.Column(db.String(16), nullable=False, default='private', server_default='private')
    password_hash = db.Column(db.String(256), nullable=True)
    audience    = db.Column(db.String(16), nullable=True)
    # False keeps the videos in date order, oldest first. Arranging them by hand
    # sets it, and CollectionVideo.position then decides the order.
    manual_order = db.Column(db.Boolean, nullable=False, default=False, server_default='0')
    # 0 = no uploaded thumbnail, so the first video added stands in. Bumped on
    # each upload so clients can cache the file and still pick up a change.
    thumbnail_version = db.Column(db.Integer, nullable=False, default=0, server_default='0')
    # Nobody comments on its videos here. Their own pages have their own switch.
    comments_off = db.Column(db.Boolean, nullable=False, default=False, server_default='0')
    created_by  = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True, index=True)
    created_at  = db.Column(db.DateTime())
    updated_at  = db.Column(db.DateTime())

    creator     = db.relationship("User", lazy="joined", foreign_keys=[created_by])
    links       = db.relationship("CollectionVideo", back_populates="collection", cascade="all, delete-orphan", lazy="select")
    members     = db.relationship("CollectionMember", back_populates="collection", cascade="all, delete-orphan", lazy="select")

    def __repr__(self):
        return "<Collection {} {}>".format(self.uuid, self.title)


class CollectionVideo(db.Model):
    __tablename__ = "collection_video"
    __table_args__ = (db.UniqueConstraint("collection_id", "video_id"),)

    id            = db.Column(db.Integer, primary_key=True)
    # The video's id within the collection: everything the collection page asks for
    # (the video's details, poster, files, streams, views and watch record) goes by
    # this, and the server looks the real video up from it. A viewer who may open a
    # collection is never given the video's own id, which on its own opens the video
    # at /w/ for anyone, outside the collection. Random, and one per link, so the
    # same video in two collections can't be matched up.
    uuid          = db.Column(db.String(32), unique=True, index=True, nullable=False, default=lambda: uuid_lib.uuid4().hex)
    collection_id = db.Column(db.Integer, db.ForeignKey("collection.id"), nullable=False, index=True)
    video_id      = db.Column(db.String(32), db.ForeignKey("video.video_id"), nullable=False, index=True)
    position      = db.Column(db.Integer, nullable=False, default=0, server_default='0')
    added_at      = db.Column(db.DateTime())
    added_by      = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True)
    # Set when the video is made private after it was added. A public collection
    # keeps a withheld private video from visitors who can't see private media;
    # adding the video again clears it.
    withheld      = db.Column(db.Boolean, nullable=False, default=False, server_default='0')

    collection    = db.relationship("Collection", back_populates="links")
    video         = db.relationship("Video")

    def __repr__(self):
        return "<CollectionVideo collection:{} video:{}>".format(self.collection_id, self.video_id)


class CollectionMember(db.Model):
    """An account allowed to open a collection whose audience is 'specific'."""
    __tablename__ = "collection_member"
    __table_args__ = (db.UniqueConstraint("collection_id", "user_id"),)

    id            = db.Column(db.Integer, primary_key=True)
    collection_id = db.Column(db.Integer, db.ForeignKey("collection.id"), nullable=False, index=True)
    user_id       = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, index=True)

    collection    = db.relationship("Collection", back_populates="members")
    user          = db.relationship("User")

    def __repr__(self):
        return "<CollectionMember collection:{} user:{}>".format(self.collection_id, self.user_id)


# Watched this far through counts as having watched the video.
WATCHED_FRACTION = 0.9


class VideoWatch(db.Model):
    """How far one account has watched one video, so collections can show what
    has been seen on any device. Anonymous visitors keep this in their browser.

    `watched` is sticky: going back to rewatch the opening does not unwatch an
    episode. Only marking it unwatched does.
    """
    __tablename__ = "video_watch"
    __table_args__ = (db.UniqueConstraint("user_id", "video_id"),)

    id         = db.Column(db.Integer, primary_key=True)
    user_id    = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, index=True)
    video_id   = db.Column(db.String(32), db.ForeignKey("video.video_id"), nullable=False, index=True)
    position   = db.Column(db.Float, nullable=False, default=0)
    duration   = db.Column(db.Float, nullable=True)
    watched    = db.Column(db.Boolean, nullable=False, default=False, server_default='0')
    watched_at = db.Column(db.DateTime, nullable=True)
    updated_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    def json(self):
        return {
            "position": self.position or 0,
            "duration": self.duration,
            "watched": bool(self.watched),
            "updated_at": self.updated_at.isoformat() + 'Z' if self.updated_at else None,
        }

    def __repr__(self):
        return "<VideoWatch user:{} video:{} watched:{}>".format(self.user_id, self.video_id, self.watched)


class TranscodeJob(db.Model):
    __tablename__ = "transcode_job"

    id           = db.Column(db.Integer, primary_key=True)
    video_id     = db.Column(db.String(64), nullable=True, index=True)  # None = bulk
    status       = db.Column(db.String(16), nullable=False, default='pending', index=True)
    task_count   = db.Column(db.Integer, nullable=False, default=0)
    created_at   = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    started_at   = db.Column(db.DateTime, nullable=True)
    completed_at = db.Column(db.DateTime, nullable=True)

    def __repr__(self):
        return "<TranscodeJob id={} video_id={} status={}>".format(self.id, self.video_id, self.status)



class UploadToken(db.Model):
    """A long-lived bearer credential that lets an external tool upload as its owner.

    Only the sha256 of the secret is stored, so a database copy cannot be replayed
    against the API and a lost token can only be replaced, never recovered. The
    token carries no permissions of its own: every request re-reads the owner's
    account, so revoking `upload` or disabling the user stops it immediately.
    """
    __tablename__ = "upload_token"

    id           = db.Column(db.Integer, primary_key=True)
    user_id      = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, index=True)
    name         = db.Column(db.String(64), nullable=False)
    # sha256 hex of the raw token. Unique so a hash collision cannot silently
    # shadow another user's credential.
    token_hash   = db.Column(db.String(64), unique=True, index=True, nullable=False)
    # The leading, non-secret part of the token, shown in the UI so an owner can
    # tell two tokens apart without the server ever holding the rest.
    prefix       = db.Column(db.String(24), nullable=False)
    created_at   = db.Column(db.DateTime(), nullable=True)
    last_used_at = db.Column(db.DateTime(), nullable=True)

    user         = db.relationship("User", back_populates="upload_tokens")

    def json(self):
        return {
            "id": self.id,
            "name": self.name,
            "prefix": self.prefix,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "last_used_at": self.last_used_at.isoformat() if self.last_used_at else None,
        }

    def __repr__(self):
        return "<UploadToken {} {} user:{}>".format(self.id, self.prefix, self.user_id)


class RemoteObject(db.Model):
    """One media file that lives in the S3 bucket instead of on local disk.

    `name` is "original" for a video's or image's original file, or the file's
    name inside derived/<id>/ (e.g. "720p.mp4", "<id>-cropped.mp4"). A row exists
    only once the upload has finished, and the local copy is removed only after
    that, so a file is never in neither place.
    """
    __tablename__ = "remote_object"
    __table_args__ = (db.UniqueConstraint('media_type', 'media_id', 'name', name='uq_remote_object_file'),)

    id          = db.Column(db.Integer, primary_key=True)
    # "video", "image", "vod" (a live stream's) or "quick" (a quick share's, whose
    # media_id is its folder and whose name is "media").
    media_type  = db.Column(db.String(8), nullable=False)
    media_id    = db.Column(db.String(32), nullable=False, index=True)
    name        = db.Column(db.String(256), nullable=False)
    key         = db.Column(db.String(1024), nullable=False)
    size        = db.Column(db.BigInteger, nullable=False, default=0)
    # The local file's modified time when it was copied, put back on a copy that is
    # downloaded again, so the next offload can tell it is unchanged and skip the upload.
    mtime       = db.Column(db.Float, nullable=True)
    uploaded_at = db.Column(db.DateTime(), nullable=False, default=datetime.utcnow)

    def __repr__(self):
        return "<RemoteObject {} {}/{}>".format(self.media_type, self.media_id, self.name)


class LiveChannel(db.Model):
    """An account's live room: its stream key, who may watch, and what its next
    stream is called. Made the first time an account that may stream (an
    administrator, or the live_stream permission) opens its room or its key.

    The stream key picks the account: OBS sends u<user id>?key=<stream_key>, so the
    stream's MediaMTX path is live/u<user id> (live_streaming.path_for)."""
    __tablename__ = "live_channel"

    user_id        = db.Column(db.Integer, db.ForeignKey('user.id', ondelete='CASCADE'), primary_key=True)
    stream_key     = db.Column(db.String(64), nullable=False, unique=True, index=True)
    # The private room's link (/live/<username>?t=<room_token>).
    room_token     = db.Column(db.String(32), nullable=False)
    # Moves when who may watch changes, so viewer tickets handed out before stop working.
    ticket_version = db.Column(db.Integer, nullable=False, default=1)
    access         = db.Column(db.String(8), nullable=False, default='public')  # public or private
    # What the next stream starts with. A live stream's own are on its broadcast.
    title          = db.Column(db.String(256), nullable=True)
    game           = db.Column(db.String(256), nullable=True)
    game_id        = db.Column(db.Integer, db.ForeignKey('game_metadata.id', ondelete='SET NULL'), nullable=True)
    # The streamer's choice for the next stream: keep it as a VOD or not. None
    # follows Settings.
    save_next      = db.Column(db.Boolean, nullable=True)
    # Whether signed-out viewers may chat in this room. None follows Settings.
    guests_can_chat = db.Column(db.Boolean, nullable=True)
    # Who may clip this room's streams: 'me', 'uploaders' or 'nobody'. None: uploaders.
    clips_by       = db.Column(db.String(12), nullable=True)
    created_at     = db.Column(db.DateTime(), nullable=True, default=datetime.utcnow)

    user           = db.relationship("User")
    game_meta      = db.relationship("GameMetadata")

    def __repr__(self):
        return "<LiveChannel {}>".format(self.user_id)


class LiveBroadcast(db.Model):
    """One live stream, from OBS connecting to it stopping, and the VOD kept of it.

    The live service (live_service.py) opens a row when MediaMTX says the stream is
    ready and closes it when the stream stops. The recording becomes a VOD under
    <processed>/streams/vods/<id>/ unless saving was off for that stream. VODs are not
    library videos: they live outside the video folders, so a library scan never
    finds them, and they are listed and played only from the live room.

    status: live -> processing -> ready, or discarded (not saved, or nothing was
    recorded), or failed (the recording could not be made into a VOD).
    """
    __tablename__ = "live_broadcast"

    id              = db.Column(db.String(32), primary_key=True)
    status          = db.Column(db.String(16), nullable=False, default='live', index=True)
    # Whose stream it was. Null once that account is deleted.
    user_id         = db.Column(db.Integer, db.ForeignKey('user.id', ondelete='SET NULL'), nullable=True, index=True)
    # The MediaMTX path it was published to, which its recording is found by. Kept
    # here because user_id, which it used to be worked out from, goes with the
    # account. None on rows from before it was kept (live_streaming.broadcast_path).
    path            = db.Column(db.String(64), nullable=True)
    title           = db.Column(db.String(256), nullable=True)
    game            = db.Column(db.String(256), nullable=True)
    game_id         = db.Column(db.Integer, db.ForeignKey('game_metadata.id', ondelete='SET NULL'), nullable=True)
    started_at      = db.Column(db.DateTime(), nullable=False)
    ended_at        = db.Column(db.DateTime(), nullable=True)
    duration        = db.Column(db.Float, nullable=True)
    save            = db.Column(db.Boolean, nullable=False, default=True)
    # How long the stream was gone and came back within the end grace, in all. The
    # VOD has no footage for those moments, so chat replay takes them off.
    gap_ms          = db.Column(db.Integer, nullable=False, default=0)
    # When the live service stopped recording it because there was no storage left. The
    # stream goes on, and its VOD ends here.
    recording_stopped_at = db.Column(db.DateTime(), nullable=True)
    # A long stream is saved as several VODs, each a row of its own (live_streaming.split):
    # the id of its first, and which one this is, from 1. Null for a stream in one piece.
    stream_id       = db.Column(db.String(32), nullable=True)
    part            = db.Column(db.Integer, nullable=True)
    # Room state while live, which moderators change from the chat.
    emoji_only      = db.Column(db.Boolean, nullable=False, default=False)
    slow_mode       = db.Column(db.Integer, nullable=False, default=0)
    guests_can_chat = db.Column(db.Boolean, nullable=False, default=True)
    views           = db.Column(db.Integer, nullable=False, default=0)
    peak_viewers    = db.Column(db.Integer, nullable=False, default=0)
    # Viewers times the seconds they watched, summed while live: the stream's
    # audience in all, for /api/usage.
    viewer_seconds  = db.Column(db.Float, nullable=False, default=0)
    file_size       = db.Column(db.BigInteger, nullable=True)
    width           = db.Column(db.Integer, nullable=True)
    height          = db.Column(db.Integer, nullable=True)
    # The chat message pinned above the chat, a LiveChatMessage's id.
    pinned_message_id = db.Column(db.Integer, nullable=True)
    # Who pinned it, by name.
    pinned_by       = db.Column(db.String(64), nullable=True)

    user            = db.relationship("User")
    game_meta       = db.relationship("GameMetadata")

    def __repr__(self):
        return "<LiveBroadcast {} {}>".format(self.id, self.status)


class LiveChatMessage(db.Model):
    """A chat message sent during a broadcast. `offset_ms` is how far into the
    broadcast it was sent, which is where the VOD's chat replay shows it."""
    __tablename__ = "live_chat_message"
    __table_args__ = (db.Index('ix_live_chat_message_broadcast_offset', 'broadcast_id', 'offset_ms'),)

    id           = db.Column(db.Integer, primary_key=True)
    broadcast_id = db.Column(db.String(32), db.ForeignKey('live_broadcast.id', ondelete='CASCADE'), nullable=False)
    offset_ms    = db.Column(db.Integer, nullable=False, default=0)
    created_at   = db.Column(db.DateTime(), nullable=False, default=datetime.utcnow)
    user_id      = db.Column(db.Integer, db.ForeignKey('user.id', ondelete='SET NULL'), nullable=True)
    name         = db.Column(db.String(64), nullable=False)
    role         = db.Column(db.String(8), nullable=False, default='user')  # host, admin, mod, user, guest
    # A guest's address, so a moderator can mute or ban them by it. Never sent to browsers.
    ip           = db.Column(db.String(64), nullable=True)
    text         = db.Column(db.String(500), nullable=False)
    deleted      = db.Column(db.Boolean, nullable=False, default=False)

    def __repr__(self):
        return "<LiveChatMessage {} {}>".format(self.id, self.name)


class LiveChatRestriction(db.Model):
    """A chat timeout or ban, on a signed-in account or, for a guest, an IP address.
    A timeout has an `until`; a ban has none and lasts until it is lifted."""
    __tablename__ = "live_chat_restriction"

    id         = db.Column(db.Integer, primary_key=True)
    kind       = db.Column(db.String(8), nullable=False)  # timeout or ban
    user_id    = db.Column(db.Integer, db.ForeignKey('user.id', ondelete='CASCADE'), nullable=True, index=True)
    ip         = db.Column(db.String(64), nullable=True, index=True)
    name       = db.Column(db.String(64), nullable=True)
    until      = db.Column(db.DateTime(), nullable=True)
    created_at = db.Column(db.DateTime(), nullable=False, default=datetime.utcnow)
    created_by = db.Column(db.Integer, db.ForeignKey('user.id', ondelete='SET NULL'), nullable=True)

    def __repr__(self):
        return "<LiveChatRestriction {} {}>".format(self.kind, self.user_id or self.ip)


class VideoHash(db.Model):
    """Another hash a video's file is known by, beside video.video_id: the hash an
    upload had before it was remuxed to faststart, or the hash of a file the Library
    tool remuxed, whose video keeps its old id (video_hashes.py)."""
    __tablename__ = "video_hash"

    hash     = db.Column(db.String(32), primary_key=True)
    video_id = db.Column(db.String(32), nullable=False, index=True)

    def __repr__(self):
        return "<VideoHash {} -> {}>".format(self.hash, self.video_id)


class MediaImport(db.Model):
    """One video or image another service asked this library to fetch and keep (media_import.py),
    and how that went. Kept for a day, for the service to ask about."""
    __tablename__ = "media_import"

    id         = db.Column(db.String(32), primary_key=True)
    # A hash of the file's address without its signature, so asking twice makes one import.
    source     = db.Column(db.String(64), nullable=False, index=True)
    # downloading, saving, done or failed
    status     = db.Column(db.String(16), nullable=False, default='downloading')
    # 'video' or 'image', and the id of the one it became, or was already.
    kind       = db.Column(db.String(8), nullable=False, default='video')
    media_id   = db.Column(db.String(32), nullable=True)
    already_there = db.Column(db.Boolean, nullable=False, default=False)
    # Why it failed: a word for the service, and a sentence for whoever asked.
    error      = db.Column(db.String(32), nullable=True)
    message    = db.Column(db.String(512), nullable=True)
    created_at = db.Column(db.DateTime(), nullable=False, default=datetime.utcnow)

    def __repr__(self):
        return "<MediaImport {} {}>".format(self.id, self.status)


class EditRender(db.Model):
    """One "Save & render" from the video editor: the edit it renders, and how far it
    has got. The editor, the renders tray and the video cards follow it from here; the
    live progress of the step running is kept beside it in a file (edit_render.py)."""
    __tablename__ = "edit_render"

    id          = db.Column(db.Integer, primary_key=True)
    video_id    = db.Column(db.String(32), nullable=False, index=True)
    user_id     = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True, index=True)
    # queued, running, done, failed or cancelled
    status      = db.Column(db.String(16), nullable=False, default="queued", server_default="queued")
    # The edit list rendered (video_edit), or None for the whole video.
    spec        = db.Column(db.Text, nullable=True)
    # The tone map operator the result plays with, or None to keep it HDR.
    tonemap     = db.Column(db.String(16), nullable=True)
    # auto, gpu or cpu: the encoder asked for (a retry on the CPU asks for cpu).
    encoder     = db.Column(db.String(8), nullable=True)
    # [{key, label, status, seconds, detail}], in the order they run.
    steps       = db.Column(db.Text, nullable=True)
    # The last progress of the render step: percent, fps, speed and frames.
    progress    = db.Column(db.Text, nullable=True)
    error       = db.Column(db.String(512), nullable=True)
    # The end of ffmpeg's output from a failed step, for the editor's log.
    log         = db.Column(db.Text, nullable=True)
    # What the finished edit is: length, size and codec before and after.
    summary     = db.Column(db.Text, nullable=True)
    # Cleared from the tray by whoever started it.
    dismissed   = db.Column(db.Boolean, nullable=False, default=False, server_default="0")
    # The pid of the web worker whose thread runs it. A worker that is recycled or
    # killed takes the thread with it; edit_render.reap finds the job that left behind.
    worker      = db.Column(db.Integer, nullable=True)
    # What the render becomes: 'replace' (this video's edit), 'new' (a new video) or
    # 'split' (a new video for each segment); and the videos to make, as JSON:
    # [{title, private, segment, status, duration, size, video_id, error}].
    output      = db.Column(db.String(8), nullable=False, default="replace", server_default="replace")
    results     = db.Column(db.Text, nullable=True)
    created_at  = db.Column(db.DateTime(), default=datetime.utcnow)
    started_at  = db.Column(db.DateTime(), nullable=True)
    finished_at = db.Column(db.DateTime(), nullable=True)

    ACTIVE = ("queued", "running")

    def __repr__(self):
        return "<EditRender {} {} {}>".format(self.id, self.video_id, self.status)


class VideoComment(db.Model):
    """A comment under a video, or a reply to one (parent_id; one level deep)."""
    __tablename__ = "video_comment"

    id         = db.Column(db.Integer, primary_key=True)
    video_id   = db.Column(db.String(32), db.ForeignKey("video.video_id"), nullable=False, index=True)
    parent_id  = db.Column(db.Integer, db.ForeignKey("video_comment.id"), nullable=True, index=True)
    # None for a guest, and once the account is deleted. The name it was sent under stays.
    user_id    = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True, index=True)
    name       = db.Column(db.String(64), nullable=False)
    # A guest's address, so a moderator can time out or ban them. Never sent to browsers.
    ip         = db.Column(db.String(64), nullable=True)
    text       = db.Column(db.String(2000), nullable=False)
    created_at = db.Column(db.DateTime(), nullable=False, default=datetime.utcnow)
    edited_at  = db.Column(db.DateTime(), nullable=True)
    # A deleted comment that has replies keeps its place, without its text.
    deleted    = db.Column(db.Boolean, nullable=False, default=False, server_default="0")

    def __repr__(self):
        return "<VideoComment {} on {}>".format(self.id, self.video_id)


class CollectionComment(db.Model):
    """A comment under a video in one collection, or a reply to one. They are shown only
    there, and never with the video's own (VideoComment), which is why they have a table of
    their own."""
    __tablename__ = "collection_comment"
    __table_args__ = (db.Index("ix_collection_comment_place", "collection_id", "video_id"),)

    id            = db.Column(db.Integer, primary_key=True)
    collection_id = db.Column(db.Integer, db.ForeignKey("collection.id"), nullable=False)
    video_id      = db.Column(db.String(32), db.ForeignKey("video.video_id"), nullable=False, index=True)
    # The rest is as in VideoComment.
    parent_id     = db.Column(db.Integer, db.ForeignKey("collection_comment.id"), nullable=True, index=True)
    user_id       = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True, index=True)
    name          = db.Column(db.String(64), nullable=False)
    ip            = db.Column(db.String(64), nullable=True)
    text          = db.Column(db.String(2000), nullable=False)
    created_at    = db.Column(db.DateTime(), nullable=False, default=datetime.utcnow)
    edited_at     = db.Column(db.DateTime(), nullable=True)
    deleted       = db.Column(db.Boolean, nullable=False, default=False, server_default="0")

    def __repr__(self):
        return "<CollectionComment {} on {} in {}>".format(self.id, self.video_id, self.collection_id)


class VideoMoment(db.Model):
    """A moment an editor marked in a video (moments.py). at is in seconds of the original,
    so it stays on what it is about however the video is cut."""
    __tablename__ = "video_moment"

    id         = db.Column(db.Integer, primary_key=True)
    video_id   = db.Column(db.String(32), db.ForeignKey("video.video_id"), nullable=False, index=True)
    at         = db.Column(db.Float, nullable=False)
    text       = db.Column(db.String(100), nullable=False)
    # Who added it. None once the account is deleted.
    user_id    = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True)
    created_at = db.Column(db.DateTime(), nullable=False, default=datetime.utcnow)

    def __repr__(self):
        return "<VideoMoment {} at {}>".format(self.video_id, self.at)


class VideoReaction(db.Model):
    """One person's reaction to a video. An account has a user_id; a guest has a
    visitor, made from their address (comments.visitor_id)."""
    __tablename__ = "video_reaction"
    __table_args__ = (
        db.UniqueConstraint("video_id", "kind", "user_id", name="uq_video_reaction_user"),
        db.UniqueConstraint("video_id", "kind", "visitor", name="uq_video_reaction_visitor"),
    )

    id         = db.Column(db.Integer, primary_key=True)
    video_id   = db.Column(db.String(32), db.ForeignKey("video.video_id"), nullable=False, index=True)
    kind       = db.Column(db.String(16), nullable=False)
    user_id    = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True, index=True)
    visitor    = db.Column(db.String(64), nullable=True)
    created_at = db.Column(db.DateTime(), nullable=False, default=datetime.utcnow)

    def __repr__(self):
        return "<VideoReaction {} {}>".format(self.video_id, self.kind)


class ShareLink(db.Model):
    """A link to a video that stops working at expires_at, or once it is revoked."""
    __tablename__ = "share_link"

    id             = db.Column(db.Integer, primary_key=True)
    token          = db.Column(db.String(64), nullable=False, unique=True, index=True)
    video_id       = db.Column(db.String(32), db.ForeignKey("video.video_id"), nullable=False, index=True)
    created_by     = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True, index=True)
    name           = db.Column(db.String(100), nullable=True)
    created_at     = db.Column(db.DateTime(), nullable=False, default=datetime.utcnow)
    expires_at     = db.Column(db.DateTime(), nullable=False)
    revoked_at     = db.Column(db.DateTime(), nullable=True)
    views          = db.Column(db.Integer, nullable=False, default=0, server_default="0")
    last_viewed_at = db.Column(db.DateTime(), nullable=True)

    def __repr__(self):
        return "<ShareLink {} to {}>".format(self.id, self.video_id)


class LiveMarker(db.Model):
    """A moment marked in a stream. offset_ms is on the same clock as
    LiveChatMessage.offset_ms."""
    __tablename__ = "live_marker"
    __table_args__ = (db.Index('ix_live_marker_broadcast_offset', 'broadcast_id', 'offset_ms'),)

    id           = db.Column(db.Integer, primary_key=True)
    broadcast_id = db.Column(db.String(32), db.ForeignKey('live_broadcast.id', ondelete='CASCADE'), nullable=False)
    offset_ms    = db.Column(db.Integer, nullable=False, default=0)
    label        = db.Column(db.String(100), nullable=True)
    user_id      = db.Column(db.Integer, db.ForeignKey('user.id', ondelete='SET NULL'), nullable=True)
    created_at   = db.Column(db.DateTime(), nullable=False, default=datetime.utcnow)

    def __repr__(self):
        return "<LiveMarker {} {}>".format(self.broadcast_id, self.offset_ms)


class LivePoll(db.Model):
    """A poll in a stream's chat. options is a JSON list of the answers' texts."""
    __tablename__ = "live_poll"
    __table_args__ = (db.Index('ix_live_poll_broadcast_offset', 'broadcast_id', 'offset_ms'),)

    id           = db.Column(db.Integer, primary_key=True)
    broadcast_id = db.Column(db.String(32), db.ForeignKey('live_broadcast.id', ondelete='CASCADE'), nullable=False)
    offset_ms    = db.Column(db.Integer, nullable=False, default=0)
    question     = db.Column(db.String(200), nullable=False)
    options      = db.Column(db.Text, nullable=False)
    created_by   = db.Column(db.Integer, db.ForeignKey('user.id', ondelete='SET NULL'), nullable=True)
    created_at   = db.Column(db.DateTime(), nullable=False, default=datetime.utcnow)
    ends_at      = db.Column(db.DateTime(), nullable=False)
    # Set when it is over, early or on time.
    closed_at    = db.Column(db.DateTime(), nullable=True)

    def __repr__(self):
        return "<LivePoll {} {}>".format(self.id, self.broadcast_id)


class LivePollVote(db.Model):
    """One vote: an account's (user_id), or a guest address's (ip)."""
    __tablename__ = "live_poll_vote"
    __table_args__ = (
        db.UniqueConstraint("poll_id", "user_id", name="uq_live_poll_vote_user"),
        db.UniqueConstraint("poll_id", "ip", name="uq_live_poll_vote_ip"),
    )

    id         = db.Column(db.Integer, primary_key=True)
    poll_id    = db.Column(db.Integer, db.ForeignKey('live_poll.id', ondelete='CASCADE'), nullable=False, index=True)
    user_id    = db.Column(db.Integer, db.ForeignKey('user.id', ondelete='SET NULL'), nullable=True)
    ip         = db.Column(db.String(64), nullable=True)
    # Which option, counted from 0.
    choice     = db.Column(db.Integer, nullable=False)
    created_at = db.Column(db.DateTime(), nullable=False, default=datetime.utcnow)

    def __repr__(self):
        return "<LivePollVote {} {}>".format(self.poll_id, self.choice)


# ---------------------------------------------------------------------------
# Quick Share
# ---------------------------------------------------------------------------

class AccountRequest(db.Model):
    """Someone who asked for an account and waits for an administrator to approve it
    (api/account_requests.py). No User exists until then."""
    __tablename__ = "account_request"

    id           = db.Column(db.Integer, primary_key=True)
    username     = db.Column(db.String(100), nullable=False)
    # Lower case, as two accounts may not differ in case alone.
    username_key = db.Column(db.String(100), nullable=False, unique=True, index=True)
    password     = db.Column(db.String(256), nullable=False)  # the hash the account gets
    display_name = db.Column(db.String(64), nullable=True)
    bio          = db.Column(db.String(280), nullable=True)
    avatar       = db.Column(db.LargeBinary, nullable=True)   # re-encoded WebP
    ip           = db.Column(db.String(64), nullable=False, index=True)
    created_at   = db.Column(db.DateTime(), nullable=False, default=datetime.utcnow)
    # Why it waits though the server is open to anyone (signup.reason_to_wait).
    reason       = db.Column(db.String(16), nullable=True)
    # What Hearth signs in with once it is approved: the sha256 (signup.new_claim).
    claim_hash   = db.Column(db.String(64), nullable=True, index=True)

    def json(self):
        """For the administrators' list. Never leaves an admin route."""
        return {
            'id': self.id,
            'username': self.username,
            'display_name': self.display_name,
            'bio': self.bio,
            'avatar_url': (f'/api/admin/account-requests/{self.id}/avatar?t={int(self.created_at.timestamp())}'
                           if self.avatar else None),
            'ip': self.ip,
            'reason': self.reason,
            'created_at': self.created_at.isoformat(),
        }


class AccountSignup(db.Model):
    """An account someone created themselves, and the address it was from (signup.py). It
    outlives the account for a while, without it, so whoever was deleted isn't right back in."""
    __tablename__ = "account_signup"

    id            = db.Column(db.Integer, primary_key=True)
    user_id       = db.Column(db.Integer, db.ForeignKey('user.id', ondelete='SET NULL'), nullable=True, index=True)
    ip            = db.Column(db.String(64), nullable=False, index=True)
    created_at    = db.Column(db.DateTime(), nullable=False, default=datetime.utcnow, index=True)
    approved      = db.Column(db.Boolean, nullable=False, default=False)  # by an administrator
    removed_at    = db.Column(db.DateTime(), nullable=True)
    # While Hearth still waits to be signed in to it.
    claim_hash    = db.Column(db.String(64), nullable=True, index=True)
    claim_until   = db.Column(db.DateTime(), nullable=True)
    password_mark = db.Column(db.String(16), nullable=True)


class QuickShare(db.Model):
    """A video or image someone uploaded through Quick Share (quick_share.py). Apart from
    the library: its file is in the quick share folder or the S3 bucket (RemoteObject), and
    it has no Video or Image row."""
    __tablename__ = "quick_share"

    id          = db.Column(db.Integer, primary_key=True)
    # In its link, /q/<code>. Letters of either case, so never the name of a file: some
    # disks take two that differ only in case for the same one.
    code        = db.Column(db.String(12), nullable=False, unique=True, index=True)
    # The folder its files are in. Lower case only.
    folder      = db.Column(db.String(32), nullable=False, unique=True, index=True)
    # SHA-256 of the key the uploader's browser keeps, with which it can delete this.
    key_hash    = db.Column(db.String(64), nullable=False)
    kind        = db.Column(db.String(8), nullable=False)     # video or image
    status      = db.Column(db.String(12), nullable=False)    # uploading, processing or ready
    name        = db.Column(db.String(160), nullable=False)
    extension   = db.Column(db.String(8), nullable=False)
    # What it takes up. While it uploads, what it said it would.
    size        = db.Column(db.BigInteger, nullable=False, default=0)
    width       = db.Column(db.Integer, nullable=True)
    height      = db.Column(db.Integer, nullable=True)
    duration    = db.Column(db.Float, nullable=True)
    ip          = db.Column(db.String(64), nullable=True, index=True)
    created_at  = db.Column(db.DateTime(), nullable=False, default=datetime.utcnow)
    # When a part of it last arrived.
    active_at   = db.Column(db.DateTime(), nullable=False, default=datetime.utcnow)
    # Null keeps it until someone deletes it.
    expires_at  = db.Column(db.DateTime(), nullable=True, index=True)
    views       = db.Column(db.Integer, nullable=False, default=0)
    # What it has sent: ever, and on sent_day (UTC, YYYY-MM-DD).
    sent_total  = db.Column(db.BigInteger, nullable=False, default=0)
    sent_today  = db.Column(db.BigInteger, nullable=False, default=0)
    sent_day    = db.Column(db.String(10), nullable=True)


class QuickShareReport(db.Model):
    """Someone reporting a quick share, once for each address."""
    __tablename__ = "quick_share_report"
    __table_args__ = (db.UniqueConstraint('share_id', 'ip', name='uq_quick_share_report'),)

    id         = db.Column(db.Integer, primary_key=True)
    share_id   = db.Column(db.Integer, db.ForeignKey('quick_share.id', ondelete='CASCADE'), nullable=False, index=True)
    ip         = db.Column(db.String(64), nullable=False)
    reason     = db.Column(db.String(300), nullable=True)
    created_at = db.Column(db.DateTime(), nullable=False, default=datetime.utcnow)


class QuickShareUpload(db.Model):
    """One upload started, for the hourly limit. Kept apart from the upload itself, so
    deleting that doesn't give the turn back. Cleared after a day."""
    __tablename__ = "quick_share_upload"

    id         = db.Column(db.Integer, primary_key=True)
    ip         = db.Column(db.String(64), nullable=False, index=True)
    created_at = db.Column(db.DateTime(), nullable=False, default=datetime.utcnow, index=True)


class QuickShareBlock(db.Model):
    """An address that may not upload to Quick Share."""
    __tablename__ = "quick_share_block"

    ip         = db.Column(db.String(64), primary_key=True)
    created_at = db.Column(db.DateTime(), nullable=False, default=datetime.utcnow)


class QuickShareTraffic(db.Model):
    """What all quick shares together sent in a month (UTC, YYYY-MM)."""
    __tablename__ = "quick_share_traffic"

    month = db.Column(db.String(7), primary_key=True)
    sent  = db.Column(db.BigInteger, nullable=False, default=0)


# ---------------------------------------------------------------------------
# Hearth and its rooms
# ---------------------------------------------------------------------------

class AppCapture(db.Model):
    """How an account set up the desktop app's game capture, so its next PC starts with the
    same. The app's own, as JSON: the server only keeps it."""
    __tablename__ = "app_capture"

    user_id    = db.Column(db.Integer, db.ForeignKey("user.id", ondelete='CASCADE'), primary_key=True)
    settings   = db.Column(db.Text, nullable=False)
    updated_at = db.Column(db.DateTime(), nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)


class AppSession(db.Model):
    """One device signed in with Hearth (device_tokens.py).

    Only the sha256 of its token is stored. The token carries no permissions: every
    request reads the account again, and changing the password, turning on two-factor or
    disabling the account deletes the row (_end_app_sessions below)."""
    __tablename__ = "app_session"

    id           = db.Column(db.Integer, primary_key=True)
    user_id      = db.Column(db.Integer, db.ForeignKey("user.id", ondelete='CASCADE'), nullable=False, index=True)
    name         = db.Column(db.String(64), nullable=False)
    token_hash   = db.Column(db.String(64), unique=True, index=True, nullable=False)
    created_at   = db.Column(db.DateTime(), nullable=False, default=datetime.utcnow)
    last_used_at = db.Column(db.DateTime(), nullable=False, default=datetime.utcnow)
    last_ip      = db.Column(db.String(64), nullable=True)
    expires_at   = db.Column(db.DateTime(), nullable=False)

    def json(self):
        return {
            'id': self.id,
            'name': self.name,
            'created_at': self.created_at.isoformat() + 'Z',
            'last_used_at': self.last_used_at.isoformat() + 'Z',
            'last_ip': self.last_ip,
        }

    def __repr__(self):
        return "<AppSession {} user:{}>".format(self.id, self.user_id)


class ServerInvite(db.Model):
    """A link that makes accounts here (server_invites.py). Only the sha256 of its code
    is stored, so the link is shown once, when it is made. One with a link is permanent."""
    __tablename__ = "server_invite"

    id          = db.Column(db.Integer, primary_key=True)
    code_hash   = db.Column(db.String(64), unique=True, index=True, nullable=False)
    created_by  = db.Column(db.Integer, db.ForeignKey('user.id', ondelete='CASCADE'), nullable=False, index=True)
    # The permissions its accounts get, as User.permissions keeps them.
    permissions = db.Column(db.Text, nullable=True)
    # The code its maker chose, for a permanent one.
    link        = db.Column(db.String(32), unique=True, index=True, nullable=True)
    note        = db.Column(db.String(64), nullable=True)
    uses        = db.Column(db.Integer, nullable=False, default=0)
    max_uses    = db.Column(db.Integer, nullable=False)
    created_at  = db.Column(db.DateTime(), nullable=False, default=datetime.utcnow)
    expires_at  = db.Column(db.DateTime(), nullable=False)
    revoked_at  = db.Column(db.DateTime(), nullable=True)

    def __repr__(self):
        return "<ServerInvite {} {}/{}>".format(self.id, self.uses, self.max_uses)


class ServerInviteUse(db.Model):
    """An account an invite made, and the address it was made from."""
    __tablename__ = "server_invite_use"

    id         = db.Column(db.Integer, primary_key=True)
    invite_id  = db.Column(db.Integer, db.ForeignKey('server_invite.id', ondelete='SET NULL'), nullable=True, index=True)
    user_id    = db.Column(db.Integer, db.ForeignKey('user.id', ondelete='CASCADE'), nullable=False, index=True)
    ip         = db.Column(db.String(64), nullable=False, index=True)
    created_at = db.Column(db.DateTime(), nullable=False, default=datetime.utcnow)


class Room(db.Model):
    """A text or voice room in Hearth."""
    __tablename__ = "room"

    id           = db.Column(db.Integer, primary_key=True)
    kind         = db.Column(db.String(8), nullable=False)  # text or voice
    name         = db.Column(db.String(48), nullable=False)
    topic        = db.Column(db.String(200), nullable=True)
    position     = db.Column(db.Integer, nullable=False, default=0)
    # How many may be in a voice room at once. None: the server's own limit.
    people_limit = db.Column(db.Integer, nullable=True)
    created_at   = db.Column(db.DateTime(), nullable=False, default=datetime.utcnow)

    def json(self):
        return {'id': self.id, 'kind': self.kind, 'name': self.name, 'topic': self.topic,
                'position': self.position, 'people_limit': self.people_limit}

    def __repr__(self):
        return "<Room {} {} {}>".format(self.id, self.kind, self.name)


class RoomMessage(db.Model):
    """A message in a text room. Deleting one empties its text for good, and keeps the
    row, so replies to it still have something to point at."""
    __tablename__ = "room_message"
    # Its ids are never given out again: what someone has read is kept as one of them, and
    # would hide new messages with lower ones.
    __table_args__ = (db.Index('ix_room_message_room_id_id', 'room_id', 'id'), {'sqlite_autoincrement': True})

    id         = db.Column(db.Integer, primary_key=True)
    room_id    = db.Column(db.Integer, db.ForeignKey('room.id', ondelete='CASCADE'), nullable=False)
    user_id    = db.Column(db.Integer, db.ForeignKey('user.id', ondelete='SET NULL'), nullable=True, index=True)
    # Who sent it, as they were called then: it stays when the account goes.
    name       = db.Column(db.String(100), nullable=False)
    text       = db.Column(db.String(2000), nullable=False, default='')
    reply_to   = db.Column(db.Integer, nullable=True)
    # A video or image of the library. Only its id: whoever sees the message asks for it
    # under their own account, so posting a private clip shows it to nobody new.
    media_type = db.Column(db.String(8), nullable=True)
    media_id   = db.Column(db.String(32), nullable=True)
    created_at = db.Column(db.DateTime(), nullable=False, default=datetime.utcnow, index=True)
    edited_at  = db.Column(db.DateTime(), nullable=True)
    deleted    = db.Column(db.Boolean, nullable=False, default=False)
    # When it was pinned to its room. None: it isn't.
    pinned_at  = db.Column(db.DateTime(), nullable=True)

    def __repr__(self):
        return "<RoomMessage {} room:{}>".format(self.id, self.room_id)


class RoomReaction(db.Model):
    """An emoji someone put on a message in a room."""
    __tablename__ = "room_reaction"

    message_id = db.Column(db.Integer, db.ForeignKey('room_message.id', ondelete='CASCADE'), primary_key=True)
    user_id    = db.Column(db.Integer, db.ForeignKey('user.id', ondelete='CASCADE'), primary_key=True, index=True)
    emoji      = db.Column(db.String(64), primary_key=True)
    created_at = db.Column(db.DateTime(), nullable=False, default=datetime.utcnow)


class RoomRead(db.Model):
    """The last message an account has read in a room."""
    __tablename__ = "room_read"

    user_id    = db.Column(db.Integer, db.ForeignKey('user.id', ondelete='CASCADE'), primary_key=True)
    room_id    = db.Column(db.Integer, db.ForeignKey('room.id', ondelete='CASCADE'), primary_key=True)
    message_id = db.Column(db.Integer, nullable=False, default=0)


class PrivateDevice(db.Model):
    """A PC that private messages in Hearth are encrypted for (private_messages.py), and its
    public keys. It outlives the sign-in it was made with, whose number SQLite gives away
    again: its own is never reused, as other people's apps know it by that."""
    __tablename__ = "private_device"
    __table_args__ = {'sqlite_autoincrement': True}

    id         = db.Column(db.Integer, primary_key=True)
    user_id    = db.Column(db.Integer, db.ForeignKey('user.id', ondelete='CASCADE'), nullable=False, index=True)
    # The AppSession it is signed in with, while there is one.
    session_id = db.Column(db.Integer, nullable=True, index=True)
    name       = db.Column(db.String(64), nullable=False)
    curve      = db.Column(db.String(43), nullable=False)
    ed         = db.Column(db.String(43), nullable=False, unique=True, index=True)
    sig        = db.Column(db.String(86), nullable=False)
    # {id, key, sig}: for when the ones to use once have run out.
    fallback   = db.Column(db.Text, nullable=False)
    # [{by, sig}]: what other PCs of the account signed about this one.
    approvals  = db.Column(db.Text, nullable=False, default='[]')
    created_at = db.Column(db.DateTime(), nullable=False, default=datetime.utcnow)
    seen_at    = db.Column(db.DateTime(), nullable=False, default=datetime.utcnow)
    # Whether its app can take files (private_files.py).
    files      = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())

    def json(self):
        return {'id': self.id, 'curve': self.curve, 'ed': self.ed, 'sig': self.sig, 'files': self.files,
                'approvals': json.loads(self.approvals), 'created_at': self.created_at.isoformat() + 'Z'}

    def __repr__(self):
        return "<PrivateDevice {} user:{}>".format(self.id, self.user_id)


class PrivateKey(db.Model):
    """A public key of a PC that one conversation is started with, and then deleted."""
    __tablename__ = "private_key"
    __table_args__ = (db.UniqueConstraint('device_id', 'key_id', name='uq_private_key_device_id_key_id'),)

    id        = db.Column(db.Integer, primary_key=True)
    device_id = db.Column(db.Integer, db.ForeignKey('private_device.id', ondelete='CASCADE'), nullable=False)
    key_id    = db.Column(db.String(16), nullable=False)
    key       = db.Column(db.String(43), nullable=False)
    sig       = db.Column(db.String(86), nullable=False)


class PrivateMail(db.Model):
    """One copy of a private message, for one PC. Once that has it `body` is emptied, and the
    row goes when the PC that sent it has heard."""
    __tablename__ = "private_mail"
    __table_args__ = (db.UniqueConstraint('to_device', 'from_device', 'uid', name='uq_private_mail_copy'),
                      db.Index('ix_private_mail_from_device_state', 'from_device', 'state'),
                      {'sqlite_autoincrement': True})

    id          = db.Column(db.Integer, primary_key=True)
    to_device   = db.Column(db.Integer, nullable=False)
    to_user     = db.Column(db.Integer, db.ForeignKey('user.id', ondelete='CASCADE'), nullable=False, index=True)
    from_user   = db.Column(db.Integer, db.ForeignKey('user.id', ondelete='CASCADE'), nullable=False, index=True)
    from_device = db.Column(db.Integer, nullable=False)
    # The message's own, the same on each of its copies. The app that sent it made it up.
    uid         = db.Column(db.String(32), nullable=False)
    kind        = db.Column(db.Integer, nullable=False)
    body        = db.Column(db.Text, nullable=False)
    size        = db.Column(db.Integer, nullable=False)
    # waiting, held, fetching, taken or expired
    state       = db.Column(db.String(8), nullable=False)
    created_at  = db.Column(db.DateTime(), nullable=False, default=datetime.utcnow, index=True)
    # The PrivateFile that comes with it, for a PC that can take it, and how many bytes of that
    # were downloaded for this copy.
    file        = db.Column(db.String(32), nullable=True, index=True)
    fetched     = db.Column(db.BigInteger, nullable=False, default=0, server_default='0')


class PrivateFile(db.Model):
    """An encrypted file in private messages (private_files.py). It goes, with its row, once
    every PC it is for has it."""
    __tablename__ = "private_file"

    id          = db.Column(db.String(32), primary_key=True)
    from_user   = db.Column(db.Integer, db.ForeignKey('user.id', ondelete='CASCADE'), nullable=False, index=True)
    from_device = db.Column(db.Integer, nullable=False)
    to_user     = db.Column(db.Integer, db.ForeignKey('user.id', ondelete='CASCADE'), nullable=False, index=True)
    # The PrivateMail.uid of the message that sent it.
    uid         = db.Column(db.String(32), nullable=True)
    # Encrypted and padded.
    size        = db.Column(db.BigInteger, nullable=False)
    # What it was counted as in its sender's day.
    cost        = db.Column(db.BigInteger, nullable=False)
    # uploading, sent or held
    state       = db.Column(db.String(10), nullable=False)
    created_at  = db.Column(db.DateTime(), nullable=False, default=datetime.utcnow)
    active_at   = db.Column(db.DateTime(), nullable=False, default=datetime.utcnow)


class PrivateTraffic(db.Model):
    """How much someone sent in files in private messages, by the hour, for the limit on a day."""
    __tablename__ = "private_traffic"

    user_id = db.Column(db.Integer, db.ForeignKey('user.id', ondelete='CASCADE'), primary_key=True)
    hour    = db.Column(db.DateTime(), primary_key=True)
    bytes   = db.Column(db.BigInteger, nullable=False)


class PrivatePerson(db.Model):
    """Whom someone blocked, or lets write to them where they take messages only from people
    they know."""
    __tablename__ = "private_person"

    user_id  = db.Column(db.Integer, db.ForeignKey('user.id', ondelete='CASCADE'), primary_key=True)
    other_id = db.Column(db.Integer, db.ForeignKey('user.id', ondelete='CASCADE'), primary_key=True)
    # blocked or allowed
    kind     = db.Column(db.String(8), nullable=False)


@event.listens_for(User, 'after_update')
def _end_app_sessions(_mapper, connection, user):
    """Sign every device out when what proves who the account is changes: its password, or
    two-factor being turned on. Disabling it does too. Here and not in the routes, so no
    way of changing them, a command or one added later, can leave a device signed in."""
    state = db.inspect(user).attrs
    changed = state.password.history.has_changes()
    mfa_on = state.mfa_enabled.history.has_changes() and user.mfa_enabled
    disabled = state.disabled.history.has_changes() and user.disabled
    if changed or mfa_on or disabled:
        table = AppSession.__table__
        connection.execute(table.delete().where(table.c.user_id == user.id))


# ---------------------------------------------------------------------------
# The trash
# ---------------------------------------------------------------------------

# Every table that holds something about one video, or one image, by its id. Deleting
# one for good clears these (trash.purge), and while it is in the trash their rows are
# hidden along with it. A test fails when a table with such a column is missing.
VIDEO_ROWS = (VideoInfo, VideoGameLink, VideoTagLink, CollectionVideo, VideoWatch, VideoView,
              VideoComment, CollectionComment, VideoMoment, VideoReaction, ShareLink)
IMAGE_ROWS = (ImageInfo, ImageGameLink, ImageTagLink, ImageView)

# Set in the session's info while trashed rows are wanted (trash.included).
TRASH_INCLUDED = 'trash_included'


def _trash_criteria():
    """What hides trashed rows, as statement options: on Video and Image their own
    deleted_at, and on the tables above, a look at which ids are in the trash."""
    options = []
    for model, id_name, children in ((Video, 'video_id', VIDEO_ROWS), (Image, 'image_id', IMAGE_ROWS)):
        # The plain table, not the model: this look must not be filtered itself.
        table = model.__table__
        in_trash = db.select(table.c[id_name]).where(table.c.deleted_at.isnot(None))
        options.append(with_loader_criteria(model, model.deleted_at.is_(None), include_aliases=True))
        options.extend(with_loader_criteria(child, getattr(child, id_name).not_in(in_trash), include_aliases=True)
                       for child in children)
    return options


_TRASH_CRITERIA = _trash_criteria()


@event.listens_for(db.session, 'do_orm_execute')
def _hide_trashed(state):
    """Leave what is in the trash out of every query: selects, counts, joins, loaded
    relationships, and bulk updates and deletes. One rule here, because a query that
    forgot it would show a deleted video. Code that needs trashed rows says so with
    trash.included().

    A cleanup that deletes files "nothing in the database uses" must say so: hidden
    rows would look like no rows."""
    if not state.is_orm_statement or not (state.is_select or state.is_update or state.is_delete):
        return
    # Reloading a row the session already has (after a commit) goes by its key.
    if state.is_column_load or state.session.info.get(TRASH_INCLUDED):
        return
    state.statement = state.statement.options(*_TRASH_CRITERIA)
