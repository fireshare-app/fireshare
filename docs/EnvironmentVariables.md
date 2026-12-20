# Environment Variables

| Environment Variable          | Description                                                                                                                                                                                                              | Default                       | Required |
| ----------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | ----------------------------- | -------- |
| **App Configuration**         |                                                                                                                                                                                                                          |                               |
| `DOMAIN`                      | The base URL or domain name where the instance is hosted. Required for link sharing and notifications to work properly.                                                                                                  |                               |
| `STEAMGRIDDB_API_KEY`         | API key for SteamGridDB integration to fetch game metadata and assets. Games can also be added by hand with uploaded artwork from the Games page, with or without a key. Locks the key in Settings → Integrations, which shows that one is set but not what it is. See [Settings set by the environment](#settings-set-by-the-environment). |                               |
| `MINUTES_BETWEEN_VIDEO_SCANS` | How often (in minutes) the video library is scanned for new or removed files. `0` disables the automatic scan entirely; you can still scan on demand from the admin panel.                                               | `5`                           |
| `ANALYTICS_TRACKING_SCRIPT`   | A full `<script>` tag from an analytics provider (e.g. Umami, Plausible) to inject into the frontend.                                                                                                                    |                               |
| `TZ`                          | Timezone for the container.                                                                                                                                                                                              | `UTC`                         |
| `FS_LOGLEVEL`                 | Log level for the application. Valid values: `DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL`.                                                                                                                            | `INFO`                        |
| `THUMBNAIL_VIDEO_LOCATION`    | The timestamp (in seconds) used to capture the video thumbnail preview.                                                                                                                                                  | `50`                          |
| **Storage**                   |                                                                                                                                                                                                                          |                               |
| `DATA_DIRECTORY`              | Absolute path to the directory where application database and metadata are stored.                                                                                                                                       | `$(pwd)/fireshare/data/`      | Yes      |
| `PROCESSED_DIRECTORY`         | Absolute path to the directory where derived data e.x optimized/transcoded videos, symlinks, posters... are stored.                                                                                                      | `$(pwd)/fireshare/processed/` | Yes      |
| `VIDEO_DIRECTORY`             | Absolute path to the source directory containing raw video files.                                                                                                                                                        | `$(pwd)/path/to/my/videos/`   | Yes      |
| `IMAGE_DIRECTORY`             | Absolute path to the source directory containing raw image files.                                                                                                                                                        | `$(pwd)/path/to/my/images/`   | Yes      |
| `STORAGE_LIMIT_GB`            | Caps the space the library may use (videos, their posters and transcodes, and images), in GiB. Uploads that would go over it are refused with a message saying how much is free, and the disk indicator shows used / limit. `0` means no limit. [See Docs](./Monitoring.md#storage-limit) | `0`                           |
| **S3 Storage**                | Optional. Moves the large media files to an S3-compatible bucket once processed. [See Docs](./S3Storage.md) |                               |  |
| `S3_BUCKET`                   | Bucket to keep originals, crops and transcodes in. Setting it turns the S3 tier on. |                               |  |
| `S3_ENDPOINT_URL`             | The bucket service's S3 API address, for anything but AWS (Cloudflare R2, Backblaze B2, MinIO, Wasabi…). |                               |  |
| `S3_PUBLIC_ENDPOINT_URL`      | The address viewers' browsers reach the bucket at, when it differs from `S3_ENDPOINT_URL` (e.g. MinIO on an internal network). | `S3_ENDPOINT_URL`             |  |
| `S3_REGION`                   | The bucket's region. R2 uses `auto`. |                               |  |
| `S3_ACCESS_KEY_ID`            | Access key. Left unset, the usual `AWS_*` variables or an instance role are used. |                               |  |
| `S3_SECRET_ACCESS_KEY`        | Secret for the access key. |                               |  |
| `S3_PREFIX`                   | A folder inside the bucket, so several Fireshare instances can share one bucket. |                               |  |
| `S3_ADDRESSING_STYLE`         | `path` or `virtual` bucket addressing, for services that need one in particular. MinIO usually wants `path`. | `auto`                        |  |
| `S3_OFFLOAD_DELAY_MINUTES`    | How long a video or image is left on local disk after it is processed before it is moved to the bucket. | `10`                          |  |
| `S3_URL_TTL`                  | The longest, in seconds, a playback or download link to the bucket stays valid. Links last only as long as they're needed (15 minutes for an image, an hour or twice the video's length for a video), up to this. 60 to 604800. | `21600`                       |  |
| `AWS_CA_BUNDLE`               | A certificate bundle to trust for the bucket's TLS, for a bucket with a certificate of your own. Used by Fireshare and by its nginx, which fetches collection videos from the bucket itself. | The system's certificates     |  |
| **Demo Mode**                 |                                                                                                                                                                                                                          |                               |
| `DEMO_MODE`                   | Set to `true` to enable demo mode. Uses known credentials, disables transcoding, blocks destructive actions, and hides sensitive API keys.                                                                               | `false`                       |
| `DEMO_UPLOAD_LIMIT_MB`        | Maximum upload size in MB when `DEMO_MODE` is enabled. Files over the limit are rejected before upload begins. `0` disables the limit.                                                                                   | `0`                           |
| `DEMO_MODE_DELETE_ALL`        | Set to `true` to wipe all data, processed, video, and image directories on container startup. Only takes effect when `DEMO_MODE` is also `true`. Useful for resetting a demo instance to a clean state on every restart. | `false`                       |
| **Security**                  |                                                                                                                                                                                                                          |                               |
| `SECRET_KEY`                  | Signs the login cookies. **You do not need to set this** — a random key is generated on first start and persisted to `/data/.secret_key`, so sessions survive restarts. Set it only when several containers must share sessions, and never to a value published anywhere. [See Docs](./Security.md#the-session-signing-key) | *(generated)*                 |
| `ADMIN_USERNAME`              | The username for the initial administrative account.                                                                                                                                                                     | `admin`                       |
| `ADMIN_PASSWORD`              | The password for the initial administrative account. Applied on first start and again whenever you change it here, so a password changed in Fireshare is kept across restarts.                                           | `admin`                       |
| `DISABLE_ADMINCREATE`         | Set to `true` to prevent automatic admin account creation on first run.                                                                                                                                                  | `false`                       |
| `LOGIN_IP_WHITELIST`          | Comma-separated list of IP addresses and/or CIDR ranges (IPv4 and IPv6) allowed to log in, e.g. `203.0.113.5,10.0.0.0/8,2001:db8::/32`. When set, login requests from any other IP are rejected and the login page is hidden. Empty/unset disables the whitelist. The container fails to start if an entry is malformed. [See Docs](./Security.md#login-ip-whitelist) |                               |
| `LOGIN_IP_WHITELIST_TRUSTED_PROXIES` | Number of trusted reverse-proxy hops in front of the app, used to determine the real client IP. The bundled nginx counts as one hop. Set to `2` when running behind an additional reverse proxy (Traefik, Nginx Proxy Manager, Cloudflare, ...). [See Docs](./Security.md#how-the-client-ip-is-determined) | `1`                           |
| ~~LDAP~~                      | **Removed.** LDAP authentication is no longer supported. Fireshare refuses to start while any `LDAP_*` variable is still set — see [Users.md](./Users.md#ldap-has-been-removed).                                          |                               |
| MFA / 2FA                     | Authenticator-app two-factor authentication requires no environment variables — enable it per account in Settings → Security. See [Security.md](./Security.md#two-factor-authentication-mfa).                              |                               |
| `USAGE_API_TOKEN`             | A secret that lets a monitoring job read `/api/usage` with `Authorization: Bearer <token>` instead of an admin login. Unset means only a signed-in admin can read it. [See Docs](./Monitoring.md#usage) | *(unset)*                     |
| `CORS_ORIGINS`                | Comma-separated origins allowed to call the API from a different origin, with cookies, e.g. `https://app.example.com,http://192.168.1.50:3000`. Unset means same-origin only, which is what a normal deployment wants — set it only if the frontend is served separately. Each entry is a full origin (scheme, host, port) matched exactly; `*` is rejected. [See Docs](./Security.md#cross-origin-requests-cors_origins) | *(unset)*                     |
| `SECURE_COOKIES`              | Set to `true` to mark the login cookies `Secure` so browsers only send them over HTTPS. Leave `false` if you reach Fireshare over plain HTTP, or logging in will silently fail. The cookies are always `HttpOnly` and `SameSite=Lax` regardless. [See Docs](./Security.md#cookie-flags-secure_cookies) | `false`                       |
| **Transcoding**               |                                                                                                                                                                                                                          |                               |
| `ENABLE_TRANSCODING`          | Set to `true` to enable video transcoding. See [Transcoding.md](./Transcoding.md) for details.                                                                                                                   | `false`                       |
| `TRANSCODE_GPU`               | Set to `true` to use NVIDIA GPU (NVENC) for transcoding instead of CPU. Requires an NVIDIA GPU with NVENC support.                                                                                                       | `false`                       |
| `NVIDIA_DRIVER_CAPABILITIES`  | Driver capabilities the NVIDIA Container Toolkit exposes to the container. Must include `video` (or be `all`) for NVENC to work. Set by the image; only override it if you know you need to.                         | `compute,utility,video`       |
| `TRANSCODE_TIMEOUT`           | Maximum time in seconds allowed for a single transcoding job before it is cancelled.                                                                                                                                     | `7200`                        |
| `TRANSCODE_QUALITIES`         | Comma-separated transcode qualities this server may make, from `1080p`, `720p` and `480p`, e.g. `1080p,720p`; or `none`. A quality left out is never made, is hidden in Settings → Transcoding and can't be switched on there or through the API; the ones listed can still be switched off. Existing transcodes keep playing. Unset allows all three. The container fails to start on any other value. See [Transcoding.md](./Transcoding.md#transcode-qualities) | *(unset)*                     |
| `AUTO_TRANSCODE_DEFAULT`      | Whether **Transcode new videos automatically** starts on (`true`) or off (`false`) on a new install. To fix it instead, use `AUTO_TRANSCODE`. Admins can still change it in Settings → Transcoding, and an install whose settings already say on or off keeps them. The container fails to start on any value but true/false, 1/0, yes/no or on/off. See [Transcoding.md](./Transcoding.md#automatic-transcoding-default) | *(unset: on)*                 |
| `LIVE_TRANSCODE_GPU`          | `true` streams the lower qualities with NVIDIA NVENC as they are watched, instead of storing copies; `false` keeps it off. Used over the CPU when both are on. Has no effect in the lite image. Overrides Settings → Transcoding. [See Docs](./LiveTranscoding.md) | *(unset: Settings, off)*      |
| `LIVE_TRANSCODE_CPU`          | `true` streams the lower qualities on the CPU as they are watched; `false` keeps it off. With the GPU also on, the CPU is used only when NVENC can't encode. Overrides Settings → Transcoding. [See Docs](./LiveTranscoding.md) | *(unset: Settings, off)*      |
| `LIVE_TRANSCODE_MAX_STREAMS`  | How many live streams (one quality of one video each) may be transcoded at once. Overrides Settings → Transcoding. [See Docs](./LiveTranscoding.md#streams) | *(unset: Settings, 4 on a GPU, one per 4 CPU threads)* |
| `LIVE_TRANSCODE_CACHE`        | Whether the segments live transcoding makes are kept for the next viewer. Overrides Settings → Transcoding. [See Docs](./LiveTranscoding.md#the-cache) | *(unset: Settings, on)*       |
| `LIVE_TRANSCODE_CACHE_SIZE_GB` | How much the cache keeps, in GB, before the videos watched longest ago are removed. Overrides Settings → Transcoding. | *(unset: Settings, 10)*       |
| `LIVE_TRANSCODE_CACHE_STORAGE` | `local` keeps the cache in the processed directory; `s3` keeps it in the S3 bucket, when one is set up. Overrides Settings → Transcoding. | *(unset: Settings, local)*    |
| **Live Streaming**            | Experimental. Stream from OBS to a live room with chat, and keep streams as VODs.                                                                                                                                         |                               |
| `ENABLE_LIVE_STREAMING`       | `true` starts the RTMP ingest server (MediaMTX) and the live service, and adds the Live page. Map port `1935` too. | `false`                       |
| `ENABLE_LIVE_VODS`            | `false` turns VODs off for the whole server: streams aren't recorded, none is kept whatever Settings → Live streaming or the room's save switch say, and the VOD settings are hidden. VODs saved before it was set stay until deleted. | `true`                        |
| `LIVE_INGEST_URL`             | The Server shown to streamers for OBS, when it isn't `rtmp://<this address>:1935/live`: a TLS proxy in front of the RTMP port (`rtmps://clips.example.com:1936/live`), another port or another host. Doesn't change where MediaMTX listens. | *(unset: `rtmp://<address>:1935/live`)* |
| **Integrations**              |                                                                                                                                                                                                                          |                               |
| `DISCORD_WEBHOOK_URL`         | Discord Server/Channel webhook URL used to send a notification on new uploads. Locks the setting in Settings → Integrations. [See Docs](./Notifications.md#discord)                                                      |                               |
| `GENERIC_WEBHOOK_URL`         | Endpoint for a generic webhook POST notification. Must be used with `GENERIC_WEBHOOK_PAYLOAD`. Locks the setting. [See Docs](./Notifications.md#generic-webhook)                                                          |                               |
| `GENERIC_WEBHOOK_PAYLOAD`     | JSON payload template POSTed to `GENERIC_WEBHOOK_URL`. Locks the setting. [See Docs](./Notifications.md#generic-webhook) for full example and payload options.                                                          |                               |
| *Every other setting*         | Each setting in Settings can be set by a variable too. See [Settings set by the environment](#settings-set-by-the-environment). |                               |
| **Container**                 |                                                                                                                                                                                                                          |                               |
| `PUID`                        | User ID the container process runs as. Useful for matching host file permissions.                                                                                                                                        | `1000`                        |
| `PGID`                        | Group ID the container process runs as. Useful for matching host file permissions.                                                                                                                                       | `1000`                        |
| **Web Server**                |                                                                                                                                                                                                                          |                               |
| `FIRESHARE_PORT`              | The port the web server (nginx) listens on inside the container. Most users should leave this at `80` and change the host-side `ports` mapping instead; it is primarily useful with `network_mode: host`, where the `ports` mapping is ignored and this value is the port exposed directly on the host. | `80`                          |
| `GUNICORN_WORKERS`            | Number of gunicorn worker processes. Each one is a full copy of the app (about 75 MB idle). On high core-count machines the formula (`cpu_count × 2 + 1`) can spawn dozens of processes; set this to a fixed value to stay within container PID limits. | `min(cpu_count × 2 + 1, 2)`   |
| `GUNICORN_WORKER_CAP`         | Upper bound applied to the auto-calculated worker count. Set to `0` to remove the cap entirely and revert to the original `cpu_count × 2 + 1` behaviour.                                                                | `2`                           |
| `GUNICORN_THREADS`            | Number of threads per worker process. Each signed-in browser tab that is open holds one for its live status updates.                                                                                                     | `16`                          |
| `NGINX_WORKER_PROCESSES`      | Number of nginx worker processes. Each one serves many connections at once; raise it only for heavy traffic.                                                                                                            | `2`                           |

> **Note:** `ADMIN_USERNAME` is re-applied on every start. `ADMIN_PASSWORD` is applied only when its value changes, so changing your password in Fireshare sticks; to reset a forgotten admin password, set `ADMIN_PASSWORD` to a new value and restart. Both manage exactly one account — the administrator created on first run. Additional accounts created through Settings > Users or `fireshare add-user` are never touched by these variables, and that pinned account cannot be demoted or deleted while they are set. See [Users, Permissions, and Profiles](./Users.md).

## Settings set by the environment

Every setting on the Settings pages (the ones Fireshare keeps in `data/config.json`) can also be set by an environment variable, so a deployment can fix it without opening the app.

**Most variables lock their setting.** While the variable is set, its value is the one Fireshare uses, whatever `config.json` says. Settings shows the setting disabled with *"Set by the `NAME` environment variable. Remove it to change this here."*, and the server ignores any attempt to change it, from Settings, the setup guide or the API. `config.json` keeps the value it had, so removing the variable brings back whatever was chosen in the app.

**A few only set the default** (marked *default* below): the value a new install starts with, or an existing one where `config.json` doesn't have the setting yet. Admins can still change these in the app. They are the choices people reasonably make for themselves rather than once for the whole server: whether new media starts private, and whether new videos are transcoded automatically.

**Naming:** the variable is the setting's name in `config.json` in capitals (`allow_public_upload` → `ALLOW_PUBLIC_UPLOAD`). The RSS feed's settings take `RSS_`, the transcode quality switches take `TRANSCODE_`, and the privacy defaults join their nested keys (`video_defaults.private` → `VIDEO_DEFAULTS_PRIVATE`).

**Values:** switches take `true`/`false`, `1`/`0`, `yes`/`no` or `on`/`off`, in any case. A variable set to an empty string counts as unset. Fireshare refuses to start, naming the variable, if a value is anything the setting can't take.

| Environment Variable | Setting (`config.json`) | Where in Settings | Accepted values | Built-in default | Effect |
| -------------------- | ----------------------- | ----------------- | --------------- | ---------------- | ------ |
| `VIDEO_DEFAULTS_PRIVATE` | `app_config.video_defaults.private` | General → Default visibility for new media | true / false | `true` | *default* |
| `IMAGE_DEFAULTS_PRIVATE` | `app_config.image_defaults.private` | General → Default visibility for new media | true / false | `true` | *default* |
| `REQUIRE_LOGIN_TO_BROWSE` | `app_config.require_login_to_browse` | General → Require sign-in to browse | true / false | `false` | locks |
| `SHAREABLE_LINK_DOMAIN` | `ui_config.shareable_link_domain` | General → Share link domain | an address, e.g. `clips.example.com` | *(empty)* | locks |
| `SHOW_ADMIN_UPLOAD` | `ui_config.show_admin_upload` | General → Show the upload card | true / false | `true` | locks |
| `ADMIN_UPLOAD_FOLDER_NAME` | `app_config.admin_upload_folder_name` | General → Upload folder | a folder name (no `/`) | `uploads` | locks |
| `ALLOW_PUBLIC_UPLOAD` | `app_config.allow_public_upload` | General → Allow public uploads | true / false | `true` | locks |
| `PUBLIC_UPLOAD_FOLDER_NAME` | `app_config.public_upload_folder_name` | General → Public upload folder | a folder name (no `/`) | `public uploads` | locks |
| `ALLOW_PUBLIC_FOLDER_SELECTION` | `app_config.allow_public_folder_selection` | General → Let visitors choose a folder | true / false | `true` | locks |
| `ALLOW_PUBLIC_GAME_TAG` | `app_config.allow_public_game_tag` | General → Let visitors tag a game | true / false | `true` | locks |
| `HOME_OWN_UPLOADS_ONLY` | `ui_config.home_own_uploads_only` | General → Show only your own uploads on Home | true / false | `false` | locks |
| `SIDEBAR_PAGES` | `ui_config.sidebar_pages` (and the old `show_home`, `show_videos`, `show_images`, `show_games`, `show_tags`, `show_folders`, `show_collections`) | Sidebar → Pages | the pages to show, in order, comma-separated, from `home`, `live` (with `ENABLE_LIVE_STREAMING`), `videos`, `images`, `games`, `tags`, `folders`, `collections`; the rest are hidden. `none` hides them all | all, in that order | locks |
| `SHOW_FOLDER_DROPDOWN` | `ui_config.show_folder_dropdown` | Sidebar → Folder filter on Videos and Images | true / false | `true` | locks |
| `DISCORD_WEBHOOK_URL` | `integrations.discord_webhook_url` | Integrations → Discord | a Discord webhook URL | *(empty)* | locks |
| `GENERIC_WEBHOOK_URL` | `integrations.generic_webhook_url` | Integrations → Custom webhook | an `http(s)://` URL; needs `GENERIC_WEBHOOK_PAYLOAD` | *(empty)* | locks |
| `GENERIC_WEBHOOK_PAYLOAD` | `integrations.generic_webhook_payload` | Integrations → Custom webhook → JSON payload | a JSON object; needs `GENERIC_WEBHOOK_URL` | `{}` | locks |
| `WEBHOOK_ANNOUNCE_PRIVATE` | `integrations.webhook_announce_private` | Integrations → Announce private videos | true / false | `false` | locks |
| `WEBHOOK_WAIT_FOR_TRANSCODES` | `integrations.webhook_wait_for_transcodes` | Integrations → Wait for transcodes to finish | true / false | `false` | locks |
| `STEAMGRIDDB_API_KEY` | `integrations.steamgriddb_api_key` | Integrations → SteamGridDB | an API key | *(empty)* | locks |
| `GAME_SUGGESTIONS` | `app_config.game_suggestions` | Integrations → Suggest games | true / false | `true` | locks |
| `IGNORED_SUGGESTION_GAMES` | `app_config.ignored_suggestion_games` | Integrations → Games never suggested | comma-separated game names, e.g. `Replay,Clip` | *(empty)* | locks |
| `RSS_TITLE` | `rss_config.title` | Integrations → Feed title | text | `Fireshare Feed` | locks |
| `RSS_DESCRIPTION` | `rss_config.description` | Integrations → Feed description | text | `Latest videos from Fireshare` | locks |
| `AUTOPLAY` | `ui_config.autoplay` | Playback → Autoplay videos | true / false | `false` | locks |
| `SHOW_SUGGESTIONS` | `ui_config.show_suggestions` | Playback → Show suggested videos | true / false | `true` | locks |
| `DEFAULT_QUALITY` | `ui_config.default_quality` | Playback → Starting quality | `source`, `1080p`, `720p`, `480p` | `source` | locks |
| `HARDWARE_DECODE_FALLBACK` | `ui_config.hardware_decode_fallback` | Playback → Prefer hardware decoding | true / false | `true` | locks |
| `ENCODER_PREFERENCE` | `transcoding.encoder_preference` | Transcoding → Encoder | `auto`, `h264`, `av1` | `auto` | locks |
| `TRANSCODE_ENABLE_1080P` | `transcoding.enable_1080p` | Transcoding → Qualities to make | true / false | `true` | locks |
| `TRANSCODE_ENABLE_720P` | `transcoding.enable_720p` | Transcoding → Qualities to make | true / false | `true` | locks |
| `TRANSCODE_ENABLE_480P` | `transcoding.enable_480p` | Transcoding → Qualities to make | true / false | `true` | locks |
| `AUTO_TRANSCODE` | `transcoding.auto_transcode` | Transcoding → Transcode new videos automatically | true / false | `true` | locks |
| `AUTO_TRANSCODE_DEFAULT` | `transcoding.auto_transcode` | Transcoding → Transcode new videos automatically | true / false | `true` | *default* (`AUTO_TRANSCODE` wins when both are set) |
| `TONEMAP_DEFAULT` | `transcoding.tonemap_default` | Transcoding → Tone mapping | `auto`, `bt2390`, `spline`, `bt2446a`, `hable`, `mobius`, `reinhard` | `auto` | locks |
| `AUTO_TONEMAP` | `transcoding.auto_tonemap` | Transcoding → Tone map HDR videos automatically | true / false | `false` | locks |
| `LIVE_ONLY_WHILE_STREAMING` | `ui_config.live_only_while_streaming` | Sidebar → Show Live only while someone is streaming | true / false | `false` | locks |
| `LIVE_STREAM_TITLE` | `live_streaming.title` | Live streaming → Stream title (also set from the live room) | text | *(empty)* | *default* |
| `LIVE_STREAM_GAME` | `live_streaming.game` | Live streaming → Game (also set from the live room) | text | *(empty)* | *default* |
| `LIVE_STREAM_ACCESS` | `live_streaming.access` | Live streaming → Who can watch | `public`, `private` | `public` | locks |
| `LIVE_STREAMER` | `live_streaming.streamer` | Live streaming → Streamer | a username | *(empty: the first administrator)* | locks |
| `LIVE_SAVE_VODS` | `live_streaming.save_vods` | Live streaming → Save streams as VODs | true / false | `true` | locks (the room can still change one stream; `ENABLE_LIVE_VODS=false` turns VODs off entirely) |
| `LIVE_KEEP_CHAT` | `live_streaming.keep_chat` | Live streaming → Keep the chat with each stream | true / false | `true` | locks |
| `LIVE_VOD_RETENTION_DAYS` | `live_streaming.vod_retention_days` | Live streaming → Keep VODs for | days, `0` keeps them | `0` | locks |
| `LIVE_CHAT_ENABLED` | `live_streaming.chat_enabled` | Live streaming → Live chat | true / false | `true` | locks |
| `LIVE_GUESTS_CAN_CHAT` | `live_streaming.guests_can_chat` | Live streaming → Guests can chat | true / false | `true` | locks |
| `LIVE_EMOJI_ONLY` | `live_streaming.emoji_only` | Live streaming → Emoji-only mode | true / false | `false` | locks |
| `LIVE_SLOW_MODE` | `live_streaming.slow_mode` | Live streaming → Slow mode | `0`, `3`, `10`, `30`, `60` (seconds) | `0` | locks |
| `LIVE_MAX_VIEWERS` | `live_streaming.max_viewers` | Live streaming → Viewer limit | A whole number. `0` is no limit. The streamer, administrators and moderators always get in. | `0` | locks |
| `LIVE_DELIVERY` | `live_streaming.delivery` | Live streaming → Delivery | `direct` (low latency, from this server) or `bucket` (from the S3 bucket, about 10 seconds behind; needs `S3_BUCKET`) | `direct` | locks |

`TRANSCODE_QUALITIES` still limits which qualities can be made at all: a quality it leaves out stays off whatever `TRANSCODE_ENABLE_*` says.

`ui_config.show_my_videos`, `show_public_videos` and `show_public_upload` are still written to `config.json` for older installs, but nothing reads them, so they have no variable.

### Turning off anonymous uploads

To make sure visitors who aren't signed in can never upload, set:

```yaml
environment:
  - ALLOW_PUBLIC_UPLOAD=false
  - ALLOW_PUBLIC_FOLDER_SELECTION=false
  - ALLOW_PUBLIC_GAME_TAG=false
```

`ALLOW_PUBLIC_UPLOAD=false` alone refuses every public upload. The other two are separate: `ALLOW_PUBLIC_FOLDER_SELECTION` also lists the library's folder names to anyone, and `ALLOW_PUBLIC_GAME_TAG` lets anyone give a game to a video that has none, so turn them off as well.
