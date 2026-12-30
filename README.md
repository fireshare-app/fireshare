<p align="center">
  <a href="https://fireshare.net">
    <img src="app/client/src/assets/logo.png" alt="Fireshare logo" width="96">
  </a>
</p>

<h1 align="center">Fireshare</h1>

<p align="center">
  <strong>A self-hosted media platform for your game clips, videos and photos — a link for every file.</strong><br />
  Point Fireshare at a folder and it becomes a library you can share from, edit clips in, and
  stream live to. Every file gets its own link, and the original is served untouched — no upload
  caps, no re-encoding, no expiry.
</p>

<p align="center">
  <a href="https://github.com/fireshare-app/fireshare/actions"><img alt="Docker build" src="https://github.com/fireshare-app/fireshare/actions/workflows/docker-publish-main.yml/badge.svg"></a>
  <a href="https://hub.docker.com/r/shaneisrael/fireshare"><img alt="Docker pulls" src="https://img.shields.io/docker/pulls/shaneisrael/fireshare?label=docker%20pulls"></a>
  <a href="https://hub.docker.com/r/shaneisrael/fireshare/tags?page=1&ordering=last_updated"><img alt="Latest version" src="https://img.shields.io/github/v/tag/fireshare-app/fireshare?label=version"></a>
  <a href="https://github.com/fireshare-app/fireshare/stargazers"><img alt="GitHub stars" src="https://img.shields.io/github/stars/fireshare-app/fireshare"></a>
  <a href="LICENSE"><img alt="License: GPL-3.0" src="https://img.shields.io/github/license/fireshare-app/fireshare"></a>
</p>

<p align="center">
  <a href="https://discord.gg/CwwbPT32Sz"><img alt="Join us on Discord" src="https://img.shields.io/badge/Join%20us%20on%20Discord-5865F2?style=for-the-badge&logo=discord&logoColor=white"></a>
</p>

<p align="center">
  <a href="https://fireshare.net">Website</a>
  &nbsp;&middot;&nbsp;
  <a href="#installation">Install</a>
  &nbsp;&middot;&nbsp;
  <a href="https://docs.fireshare.net">Documentation</a>
  &nbsp;&middot;&nbsp;
  <a href="https://fireshare.net/changelog">Changelog</a>
  &nbsp;&middot;&nbsp;
  <a href="https://github.com/fireshare-app/fireshare/issues">Report a Bug</a>
</p>

<p align="center">
  <a href="https://fireshare.net/cloud">
    <img src=".github/images/fireshare-cloud-button.png" alt="Fireshare Cloud: all of Fireshare, none of the server" width="320">
  </a>
</p>

<p align="center">
  <img src=".github/images/library.webp" alt="The Fireshare library: a grid of game clips with game icons, view counts, durations and uploaders" width="100%">
</p>

## About

Fireshare turns a folder of recordings into a media library where every file has its own link. It scans your videos and photos, sorts game clips by game, and gives each file a page that plays in any browser and previews properly when pasted into Discord or other chat apps. The original file is served untouched — no upload caps, no re-encoding, no expiry — and you decide what is public, what is link-only, and what needs a password.

It runs as a single Docker container on hardware you already have.

### Fireshare Cloud

[Fireshare Cloud](https://fireshare.net/cloud) is the hosted version of Fireshare, for people who would rather not run a server. You get your own library at `your-name.fireshare.net`, with hosting, updates and HTTPS handled for you. Every plan is the full Fireshare, built on this open-source app, which stays free to self-host.

Cloud exists to fund the project: subscriptions pay for Fireshare's continued development and upkeep. [See the plans](https://fireshare.net/cloud#plans) or [start a free trial](https://manage.fireshare.net/sign-up?trial=1).

## Hearth

[Hearth](https://github.com/fireshare-app/hearth) is Fireshare's desktop app, and a place for your group to hang out on your own server. Talk in voice rooms, share your screen, and chat with your library a click away. On Windows, Hearth also records your games, so you can cut a clip and post it without leaving the app.

There is no separate account: you sign in with the one you have on your Fireshare server, and friends join with an invite link. Hearth is in beta for Windows, with early builds for Linux and macOS. [Get Hearth](https://github.com/fireshare-app/hearth#installation), or read [how to set it up on your server](./docs/Hearth.md).

<p align="center">
  <img src=".github/images/hearth.webp" alt="Hearth with six friends in a voice room. One of them is sharing a racing game, and the room's chat is open beside it" width="100%">
</p>

## Features

**Sharing**

- A unique link for every video and image, with Open Graph previews for Discord, Slack and other apps
- Public, private (link-only) and password-protected media
- [Links that expire, videos only your own links open, and a player to embed](./docs/Sharing.md) on another site
- [Quick Share](./docs/QuickShare.md): anyone drops in a video or image, without an account, and gets a short link that deletes itself after 14 days
- [Comments and reactions](./docs/Comments.md), with moderation
- Collections: ordered playlists with cover art, per-collection access and watch progress
- Shareable user profiles and an RSS feed of new public videos

**Library**

- Automatic game detection with cover art, plus games you add by hand with your own artwork
- Tags, folders and search across videos and photos
- Browser uploads, which can be restricted or turned off
- [Upload tokens](./docs/UploadTokens.md) for scripts and for [Firesync](https://github.com/fireshare-app/firesync/releases), the desktop app that uploads new clips from your capture folders automatically

**Playback**

- [Adaptive quality through CPU or NVIDIA GPU transcoding](./docs/Transcoding.md), stored ahead of time or [made live](./docs/LiveTranscoding.md) as viewers watch
- [HDR to SDR tone mapping](./docs/Transcoding.md#hdr-videos) for captures that look washed out in the browser
- An editor in the browser: trim, cut, crop, change speed, add text, join clips into a montage, and save over the video or as a new one
- [A choice of audio tracks](./docs/Sharing.md#audio-tracks) for captures that keep game, voice and music apart
- View counts and a mobile-friendly player

**Live streaming**

- [Stream from OBS](./docs/LiveStreaming.md) to a room of your own, with about 1–3 seconds of delay, or [from your S3 bucket](./docs/LiveStreaming.md#delivery-and-how-many-can-watch) for a bigger audience
- A room for every streamer you allow, public or behind a private link, and a Live page showing who's on
- Clips by viewers, marked moments, polls and [lower qualities for slow connections](./docs/LiveStreaming.md#lower-qualities-for-slow-connections)
- Live chat with moderators, timeouts and bans, emoji-only and slow modes, and optional guest chat
- Streams saved as VODs with their chat replayed alongside, on the room and the streamer's profile

**Hearth, the desktop app**

- [Your library in an app of its own](./docs/Hearth.md), with text rooms, voice and screen sharing for the people on your server
- Invite links that make an account, and moderation shared with live chat
- Limits on the size, frame rate and bitrate of shared screens, and switches for each feature

**Administration**

- [Multiple users with per-user permissions](./docs/Users.md)
- [Two-factor authentication and a login IP whitelist](./docs/Security.md)
- [A trash](./docs/Trash.md) that keeps deleted videos and images for 30 days
- [Notifications to Discord and generic webhooks](./docs/Notifications.md)
- [S3 storage](./docs/S3Storage.md), [health checks and storage limits](./docs/Monitoring.md)

## A look around

**Edit in the browser.** Trim and cut, change speed, adjust the frame, add text, and join clips into a montage — then save over the video or keep it as a new one. Nothing round-trips to another app.

<p align="center">
  <img src=".github/images/editor.webp" alt="The Fireshare editor: a raid cut into five named segments joined by transitions, with the source and edit lanes below the preview" width="100%">
</p>

**Go live from OBS.** Stream to a room of your own with live chat, moderation, polls and marked moments. Every stream can be saved as a VOD with its chat replayed alongside.

<p align="center">
  <img src=".github/images/live.webp" alt="A live Fireshare stream playing with the live chat panel beside it and stream controls below" width="100%">
</p>

**Clip the moment.** Viewers can grab the last seconds of a live stream — or any moment of a saved VOD — straight into their own videos, with a scrubber to set the exact start and end.

<p align="center">
  <img src=".github/images/clip.webp" alt="The Fireshare clip dialog over a live stream: a preview, a filmstrip scrubber, length presets and a title field" width="100%">
</p>

## Installation

There are two ways to run Fireshare:

- **Self-host it** with Docker, on any machine that can reach your media. Free, and the rest of this section covers it.
- **Let us host it** with [Fireshare Cloud](https://fireshare.net/cloud): no Docker, reverse proxy or port forwarding. [Sign up](https://manage.fireshare.net/sign-up) and pick a name, and your library is live.

Fireshare is distributed as a Docker image. It needs four volumes:

| Mount        | Purpose                                         |
| ------------ | ----------------------------------------------- |
| `/data`      | Database and settings                           |
| `/processed` | Generated files such as posters and transcodes  |
| `/videos`    | Your video library                              |
| `/images`    | Your photo library                              |

### Docker Compose

```yaml
services:
  fireshare:
    container_name: fireshare
    image: shaneisrael/fireshare:latest-lite
    ports:
      - "8080:80"
      # Where OBS sends live streams. See docs/LiveStreaming.md
      - "1935:1935"
    volumes:
      - /path/to/data:/data
      - /path/to/processed:/processed
      - /path/to/videos:/videos
      - /path/to/images:/images
    environment:
      - ADMIN_USERNAME=your-admin-username
      - ADMIN_PASSWORD=your-admin-password
      # A key for signing login cookies is generated on first start and kept in
      # /data, so there is nothing to set here. See docs/Security.md
      # The domain your instance is hosted at. e.x: clips.example.com
      # this is required for opengraph to work correctly for shared links.
      - DOMAIN=
      # PUID/PGID: the user/group ID the container runs as. Files written to your
      # volumes (data, processed, videos, images) will be owned by this user. Set these to
      # match the owner of your host directories to avoid permission errors.
      # Run `id` on your host to find your UID and GID.
      - PUID=1000
      - PGID=1000
      # The port the web server (nginx) listens on inside the container (default: 80).
      # Leave this alone and change the host-side "ports" mapping above unless you run
      # with network_mode: host, where "ports" is ignored and this becomes the host port.
      # - FIRESHARE_PORT=80
```

Set the volume paths and credentials, then start it:

```sh
docker compose up -d
```

Fireshare is now running at `http://localhost:8080`.

### Docker Run

```sh
docker run --name fireshare \
  -v $(pwd)/fireshare/data:/data:rw \
  -v $(pwd)/fireshare/processed:/processed:rw \
  -v /path/to/my/videos:/videos:rw \
  -v /path/to/my/images:/images:rw \
  -p 8080:80 \
  -e ADMIN_USERNAME=your-admin-username \
  -e ADMIN_PASSWORD=your-admin-password \
  -e PUID=user-id-with-read-write-permissions \
  -e PGID=group-id-with-read-write-permissions \
  -d shaneisrael/fireshare:latest-lite
```

### Choosing an image

|                                | `latest`                 | `latest-lite`  |
| ------------------------------ | ------------------------ | -------------- |
| CPU transcoding                | Supported                | Supported      |
| NVIDIA GPU transcoding (NVENC) | Supported                | Not available  |
| Image size                     | Larger (CUDA libraries)  | Smaller        |

The lite image uses the system FFmpeg instead of the CUDA-enabled build, and is the right choice unless you plan to transcode on an NVIDIA GPU. Version tags work the same way: append `-lite` to any tag. `TRANSCODE_GPU=true` has no effect in the lite image.

### Updating

Pull the new image and recreate the container:

```sh
docker compose pull
docker compose up -d
```

With `docker run`, run `docker pull shaneisrael/fireshare:latest-lite`, then remove the container and start it again with the same command. Database migrations run automatically on start, and your library, settings and links carry over. Back up the `/data` volume before a major upgrade, and read the [changelog](https://fireshare.net/changelog) for anything that needs your attention.

## Configuration

Most settings are managed from **Settings** in the app. Deployment-level options are set with environment variables, and each topic has its own guide:

| Guide                                                     | Covers                                                        |
| --------------------------------------------------------- | ------------------------------------------------------------- |
| [Environment variables](./docs/EnvironmentVariables.md)   | Every variable the container reads                            |
| [Transcoding](./docs/Transcoding.md)                      | CPU and GPU transcoding, qualities, encoders and HDR videos   |
| [Live transcoding](./docs/LiveTranscoding.md)             | Streaming lower qualities on demand instead of storing them   |
| [Live streaming](./docs/LiveStreaming.md)                 | Streaming from OBS, rooms, chat moderation and saved streams  |
| [Quick Share](./docs/QuickShare.md)                       | Uploads without an account, with short links that expire      |
| [Hearth](./docs/Hearth.md)                                | The desktop app: rooms, voice, screen sharing and its limits   |
| [Users and permissions](./docs/Users.md)                  | Accounts, permission presets, profiles and media ownership    |
| [Security](./docs/Security.md)                            | Two-factor authentication, IP whitelist and login cookies     |
| [Upload tokens](./docs/UploadTokens.md)                   | Uploading from scripts and other tools                        |
| [Integration](./docs/Integration.md)                      | Letting a chat bot save clips and images from Discord         |
| [Notifications](./docs/Notifications.md)                  | Discord and webhook notifications for new videos              |
| [S3 storage](./docs/S3Storage.md)                         | Keeping media in an S3-compatible bucket                      |
| [Monitoring](./docs/Monitoring.md)                        | Health checks and storage limits                              |

### Supported video formats

| Container   | Extension | Notes                                     |
| ----------- | --------- | ----------------------------------------- |
| MP4         | `.mp4`    | Most compatible, recommended              |
| MP4 (Apple) | `.m4v`    | Identical to MP4, common on Apple devices |
| QuickTime   | `.mov`    | Common on macOS / iOS                     |
| WebM        | `.webm`   | Open format, browser-native               |

Supported encodings are H.264 (AVC), H.265 (HEVC), AV1 and VP9. The original file is always served to the viewer as-is, so it must already be in a supported format. Transcoding only adds lower-quality versions for adaptive streaming and never modifies the original.

## Troubleshooting

[TROUBLESHOOTING.md](./docs/TROUBLESHOOTING.md) covers installation issues, playback problems, permission errors, uploads behind a reverse proxy, transcoding and more. If your problem isn't there, [open an issue](https://github.com/fireshare-app/fireshare/issues).

## Development

Requires Python 3, Node.js and npm.

1. Clone the repository:
   ```sh
   git clone https://github.com/fireshare-app/fireshare.git
   cd fireshare
   ```
2. Start the backend from the project root:
   ```sh
   ./run_local.sh
   ```
3. Start the frontend:
   ```sh
   cd app/client
   npm install
   npm start
   ```
4. Open `http://localhost:3000` and sign in with `admin` / `admin`.

## Contributing

Contributions are welcome. Please read the following before opening a pull request.

- **Discuss it first.** Open an [issue](https://github.com/fireshare-app/fireshare/issues) and agree on the scope before starting a feature or addition. Pull requests for features that were not discussed beforehand will be closed.
- **Understand your code.** AI-assisted contributions are fine, provided you have read, understood and tested every line yourself. Asking an AI to review its own output does not count.
- **Work against `develop`.** Fork the repository, branch from `develop`, rebase on the latest `develop`, and open the pull request against `develop`.
- **Database changes** need a migration. Review the generated migration by hand before opening the pull request.

## Security

Please report vulnerabilities privately through [GitHub's vulnerability reporting](https://github.com/fireshare-app/fireshare/security/advisories/new), not in public issues. See [SECURITY.md](./SECURITY.md) for what to include.

## Support

Fireshare is free and open source, and it is funded by the people who use it. If it is useful to you, there are two ways to support continued development and upkeep:

- **[GitHub Sponsors](https://github.com/sponsors/ShaneIsrael)**: a direct contribution while you keep self-hosting.
- **[Fireshare Cloud](https://fireshare.net/cloud)**: a Cloud subscription gets you a hosted instance, and also funds work on the open-source app.

Starring the repository also helps more people find the project.

<a href="https://www.star-history.com/?repos=fireshare-app%2Ffireshare&type=date&legend=top-left">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://api.star-history.com/chart?repos=fireshare-app/fireshare&type=date&theme=dark&legend=top-left" />
    <source media="(prefers-color-scheme: light)" srcset="https://api.star-history.com/chart?repos=fireshare-app/fireshare&type=date&legend=top-left" />
    <img alt="Star history chart" src="https://api.star-history.com/chart?repos=fireshare-app/fireshare&type=date&legend=top-left" />
  </picture>
</a>

## License

Fireshare is licensed under the [GNU General Public License v3.0](LICENSE).
