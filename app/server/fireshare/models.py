import hashlib
import json
import uuid as uuid_lib
from datetime import datetime
from flask_login import UserMixin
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
    # 0 = no uploaded banner, so the profile falls back to the most-uploaded
    # game's art and then to a generated gradient.
    banner_version = db.Column(db.Integer, nullable=False, default=0, server_default='0')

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
        if self.disabled:
            return False
        if self.admin:
            return True
        if permission not in perms.GRANTABLE_PERMISSIONS:
            return False  # admin-only capability, never grantable
        return permission in self.granted_permissions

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
        if not self.has_avatar:
            return None
        return f"/api/users/{self.username}/avatar?v={self.avatar_version}"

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
            "disabled": bool(self.disabled),
            "env_managed": bool(self.env_managed),
            "mfa_enabled": bool(self.mfa_enabled),
            "must_change_password": bool(self.must_change_password),
            "profile_public": bool(self.profile_public),
            "avatar_url": self.avatar_url(),
            "status": status,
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

    video       = db.relationship("Video", back_populates="info", uselist=False, lazy="joined")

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

    def json(self):
        stream = self.vcodec
        return {
            "title": self.title,
            "description": self.description,
            "private": self.private,
            "width": self.width,
            "height": self.height,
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
    media_type  = db.Column(db.String(8), nullable=False)    # "video" or "image"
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
    created_at  = db.Column(db.DateTime(), default=datetime.utcnow)
    started_at  = db.Column(db.DateTime(), nullable=True)
    finished_at = db.Column(db.DateTime(), nullable=True)

    ACTIVE = ("queued", "running")

    def __repr__(self):
        return "<EditRender {} {} {}>".format(self.id, self.video_id, self.status)
