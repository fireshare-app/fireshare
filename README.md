<!-- PROJECT LOGO -->
<br />
<p align="center">
  <a href="https://github.com/fireshare-app/fireshare">
    <img src="app/client/src/assets/logo.png" alt="Logo" width="120" height="160">
  </a>

  <h1 align="center">Fireshare</h1>

  <p align="center">
    Share your game clips, videos, or other media via unique links.
    <br /><br />
    <a href="https://github.com/fireshare-app/fireshare/actions">
      <img alt="Docker Build" src="https://github.com/fireshare-app/fireshare/actions/workflows/docker-publish-main.yml/badge.svg" />
    </a>
    <a href="https://hub.docker.com/r/shaneisrael/fireshare">
      <img alt="Docker Pulls" src="https://img.shields.io/docker/pulls/shaneisrael/fireshare?label=docker%20pulls">
    </a>
    <a href="https://hub.docker.com/r/shaneisrael/fireshare/tags?page=1&ordering=last_updated">
      <img alt="GitHub tag (latest SemVer)" src="https://img.shields.io/github/v/tag/fireshare-app/fireshare?label=version">
    </a>
    <a href="https://github.com/fireshare-app/fireshare/stargazers">
      <img alt="GitHub stars" src="https://img.shields.io/github/stars/fireshare-app/fireshare">
    </a>
    <br /><br />
    <a href="https://ko-fi.com/fireshare">
      <img src="https://ko-fi.com/img/githubbutton_sm.svg" alt="Support Fireshare on Ko-fi" />
    </a>
    <br /><br />
    <a href="https://demo.fireshare.net">Live Demo</a>
    &nbsp;&middot;&nbsp;
    <a href="https://github.com/fireshare-app/fireshare/issues">Report a Bug</a>
  </p>
</p>

---

If Fireshare is useful to you, [GitHub Sponsors](https://github.com/sponsors/ShaneIsrael) is the best way to support development. It keeps the demo server running and helps me carve out time on weekends for new features and updates.

## Key Features

- Share videos through unique links
- Public / private feeds (private is link-only)
- [Plays MKV, AVI and MPEG-TS as well as MP4, MOV and WebM, with multiple audio tracks and embedded subtitles](#supported-video-formats)
- [Video transcoding with CPU or GPU](#transcoding-optional)
- [HDR playback, and HDR to SDR tone mapping for washed-out HDR captures](#hdr-videos)
- Password protected videos
- Game-based organization with cover art, including games you add by hand with your own artwork
- Folder sharing
- Mobile device support
- Uploads (optional, can be restricted)
- Video view counting
- Video cropping
- Video tags for improved search and categorization
- Open Graph metadata for rich link previews
- [Notifications to Discord and others](./docs/Notifications.md)
- RSS feed for new public videos
- [Multiple users with per-user permissions](./docs/Users.md)
- [Shareable user profiles for uploads](./docs/Users.md#profiles)
- [Two-factor authentication (TOTP authenticator apps)](./docs/Security.md#two-factor-authentication-mfa)
- [Login IP whitelisting](./docs/Security.md#login-ip-whitelist)
- [Upload tokens for scripts and other tools](./docs/UploadTokens.md)

## Supported Video Formats

Fireshare's player reads the file itself (FFmpeg compiled to WebAssembly) and decodes it with the browser's hardware decoder where there is one, so it plays files a browser's own video player cannot open.

| Container      | Extensions               | Notes                                                    |
| -------------- | ------------------------ | -------------------------------------------------------- |
| MP4            | `.mp4`, `.m4v`           | Most compatible, recommended                             |
| QuickTime      | `.mov`                   | Common on macOS / iOS and from cameras                   |
| WebM           | `.webm`                  |                                                          |
| Matroska       | `.mkv`                   | OBS's crash-safe recording format                        |
| AVI            | `.avi`                   | Older cameras and captures                               |
| MPEG-TS        | `.ts`, `.m2ts`, `.mts`   | Stream and TV recordings, Blu-ray, AVCHD camcorders      |

**Video:** H.264 (AVC), H.265 (HEVC), AV1 and VP9, decoded in hardware where the device has a decoder. MPEG-4 Part 2 (Xvid, DivX), MPEG-2 and Motion JPEG play too, decoded in software. DivX 3, WMV and VC-1 video can't be decoded in the browser: such a video plays only from a transcode, so it needs [transcoding](#transcoding-optional) on, and a transcode is only made below the video's own height.

**Audio:** AAC, MP3, Opus, FLAC, AC-3, E-AC-3, MP2 and PCM.

**Audio tracks:** every audio track in a file is kept and can be switched in the player: a recording with game audio, voice chat and microphone on separate tracks (as OBS can record them), or a film with several languages. Transcodes and trims keep every track too, under its own name.

**Subtitles:** text subtitle tracks embedded in the file, as most MKVs carry them, can be turned on in the player. SRT plays as written; ASS/SSA subtitles show as plain text, without their styling. They play from the original only: transcodes and trims are MP4 files, which leave them out, so a trimmed video plays without them.

**HTTPS and graphics:** the player needs a page served over HTTPS (or opened on `localhost`), where browsers allow the video decoder it uses, and WebGL2, which a browser turns off when its graphics driver is blocklisted or fails. Where either is missing, Fireshare plays videos in the browser's own video player instead: MP4, MOV and WebM play as before, while an MKV, AVI or MPEG-TS video, or one in a codec the browser can't play itself, plays from its transcodes. A video like that with no transcodes can't play there.

**OBS recordings:** a recording kept as `.mkv` and also remuxed to `.mp4` next to it, with the same name, is added once, as the `.mp4`. A new `.mkv`, `.ts` or `.avi` is added once it has been left unchanged for two minutes, so a recording still in progress, or about to be remuxed, isn't picked up half-way.

**Link previews** embed the original when a browser can play it, and otherwise the best transcode (an MKV, for example, is embedded as its 1080p transcode), or just the thumbnail if there is none.

The original file is always served directly to the viewer and is never modified. Transcoding (when enabled) only generates additional lower-quality versions for adaptive streaming.

## Navigation

- [Installation](#installation)
- [Configuration](#configuration)
- [Local Development](#local-development)
- [Contributing](#contributing)
- [Troubleshooting](#troubleshooting)

---

<h4 align="center">Dashboard</h4>

![card-view][card-view]

<h4 align="center">Automatic Game Organization</h4>

![folders][folders]

![folders-game][folders-game]

<h4 align="center">Video Details</h4>

![edit][edit]

<h4 align="center">Public / Private Uploading</h4>

![uploading][uploading]

---

## Installation

Fireshare is designed to run in Docker.

**Required volume mounts:**

| Mount        | Purpose                                      |
| ------------ | -------------------------------------------- |
| `/data`      | Internal database                            |
| `/processed` | Generated metadata (posters, metadata files) |
| `/videos`    | Source video directory to scan               |
| `/images`    | Source image directory to scan               |

### Docker Compose

```yaml
services:
  fireshare:
    container_name: fireshare
    image: shaneisrael/fireshare:latest-lite
    ports:
      - "8080:80"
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
      # The domain your instance is hosted at. e.x: demo.fireshare.net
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

Update the volume paths and credentials, then run:

```sh
docker-compose up -d
```

Open `http://localhost:8080`.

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
  -d shaneisrael/fireshare:latest
```

Open `http://localhost:8080`.

### Fireshare Lite

The `fireshare:latest-lite` image is a smaller alternative that uses the system-provided FFmpeg instead of the CUDA-enabled build included in the standard image. It is a good fit for most users who do not need GPU transcoding.

|                                | Standard                | Lite          |
| ------------------------------ | ----------------------- | ------------- |
| GPU transcoding (NVIDIA NVENC) | Supported               | Not available |
| CPU transcoding                | Supported               | Supported     |
| Image size                     | Larger (CUDA libraries) | Smaller       |

Use the lite image by appending `-lite` to your tag:

> **Note:** Setting `TRANSCODE_GPU=true` has no effect in the lite image. GPU transcoding is permanently disabled regardless of environment variables.

---

## Configuration

### Security (IP Whitelist & Two-Factor Authentication)

Fireshare can restrict logins to a whitelist of IP addresses/CIDR ranges and supports TOTP two-factor
authentication with any authenticator app. See [Security.md](./docs/Security.md) for setup instructions.

### Transcoding (Optional)

When enabled, Fireshare will create lower quality versions of your original supported file type videos. Your viewers can then choose to play your videos at lower qualities that their internet can handle. Fireshare will also attempt to automatically downgrade the quality of a viewer who is constantly buffering.

Transcoding is off by default. To enable it, set the following environment variables:

```
ENABLE_TRANSCODING=true
TRANSCODE_GPU=true   # optional, NVIDIA only
```

CPU transcoding works out of the box. For NVIDIA GPU transcoding you need three things: an NVIDIA GPU with NVENC support, the NVIDIA driver and [NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html) installed on the host, and the container started with GPU access (`--gpus all` or `runtime: nvidia`).

The image ships with `NVIDIA_DRIVER_CAPABILITIES=compute,utility,video`, which is what makes the NVIDIA Container Toolkit mount the NVENC libraries into the container. You do not need to set it yourself. If you do override it, it must include `video` (or be `all`), otherwise `nvidia-smi` will work inside the container but ffmpeg will have no NVENC encoder and Fireshare will fall back to CPU transcoding.

**GPU requirements:** NVIDIA GPU with NVENC support.

#### Docker / Docker Compose Setup

1. Install the NVIDIA driver and NVIDIA Container Toolkit on the host.
2. In `docker-compose.yml`, uncomment either `runtime: nvidia` or the `deploy.resources.reservations.devices` block (or pass `--gpus all` to `docker run`).
3. Set:
   ```
   ENABLE_TRANSCODING=true
   TRANSCODE_GPU=true
   ```

#### Unraid Setup

1. Install the "NVIDIA Driver" plugin from Apps / Community Applications.
2. Add to the Fireshare container environment:
   ```
   ENABLE_TRANSCODING=true
   TRANSCODE_GPU=true
   NVIDIA_DRIVER_CAPABILITIES=all
   ```
   `NVIDIA_DRIVER_CAPABILITIES` is optional on current images, which already default to `compute,utility,video`. It is required on older images, and harmless to keep.
3. Add `--gpus=all` to "Extra Parameters".

#### Transcode Qualities

Settings → Transcoding chooses which of 1080p, 720p and 480p are made. To restrict that list for a whole deployment, set `TRANSCODE_QUALITIES` to the qualities it may make:

```
TRANSCODE_QUALITIES=1080p,720p   # never make 480p
```

A quality left out is never made, by the automatic runs, **Transcode all videos** or a video's editor, and Settings no longer offers it, so it can't be switched back on there or through the API. Transcodes made before keep playing until you remove them. `none` allows no qualities at all. Leave it unset to offer all three, as before. Removing it later brings back each quality as it was set in Settings.

#### Automatic Transcoding Default

**Transcode new videos automatically** (Settings → Transcoding) starts on. To start new installs with it off, set:

```
AUTO_TRANSCODE_DEFAULT=false
```

It's only where the setting starts: an admin can still turn it on in Settings, and that choice survives restarts. Fireshare applies it when it writes `config.json` on first start, and to an older `config.json` that has no such setting yet; an install whose settings already say on or off keeps them. It accepts `true` or `false` (also `1`/`0`, `yes`/`no`, `on`/`off`), and the container won't start with any other value. **Transcode all videos** still works with it off.

#### Encoder Selection

Fireshare automatically selects the best available encoder.

**GPU mode** (`TRANSCODE_GPU=true`):

| Encoder            | Requirement                |
| ------------------ | -------------------------- |
| AV1 (av1_nvenc)    | RTX 40 series or newer     |
| H.264 (h264_nvenc) | GTX 1050 or newer          |
| CPU fallback       | Used if GPU encoding fails |

**CPU mode** (`TRANSCODE_GPU=false`):

| Encoder | Notes                            |
| ------- | -------------------------------- |
| H.264   | Most compatible, faster encoding |
| AV1     | Best compression, slower         |

#### HDR Videos

HDR captures (10-bit BT.2020 with the PQ or HLG transfer, as NVIDIA and console recorders produce) play as HDR in Chromium-based browsers on an HDR display, and are tone mapped to SDR in the player everywhere else, Firefox included. Plain transcodes, though, come out flat and washed out. Fireshare flags these videos and can make a tone-mapped SDR copy at the source resolution, which is what the lower qualities are then made from. The player's **HDR** button switches between the HDR original and the SDR copy, and remembers the choice on that device. The original file is never modified, and the copy can be removed again from the video's editor.

Open an HDR video, choose **Edit**, and use the **Dynamic Range** row: pick an operator and apply it, or **Compare** the operators side by side on a few random frames of the video before choosing. Under Settings → Transcoding you can set the default operator and turn on automatic conversion of every HDR video (`transcoding.tonemap_default` and `transcoding.auto_tonemap` in `config.json`).

| Operator | Needs                                  | Notes                                                  |
| -------- | -------------------------------------- | ------------------------------------------------------ |
| bt.2390  | ffmpeg with libplacebo + a Vulkan device | The broadcast standard. Even-handed and faithful. On the GPU with the NVIDIA runtime, otherwise through Mesa's software Vulkan, which is slow |
| spline   | ffmpeg with libplacebo + a Vulkan device | libplacebo's own curve; keeps contrast and punch        |
| bt.2446a | ffmpeg with libplacebo + a Vulkan device | The other broadcast standard; brighter and more vivid   |
| hable    | ffmpeg with libzimg (zscale), or libplacebo + GPU | Default on CPU, darker and more contrasty      |
| mobius   | ffmpeg with libzimg (zscale), or libplacebo + GPU | Lighter than hable                             |
| reinhard | ffmpeg with libzimg (zscale), or libplacebo + GPU | Lightest                                       |

`Auto` picks bt.2390 when libplacebo can run on a GPU and hable otherwise. When a GPU is available every operator runs on it through libplacebo; without one, hable, mobius and reinhard run on the CPU. Each operator shows a GPU or CPU badge where it is chosen. Operators the server's ffmpeg cannot run are greyed out. Both images ship every operator; for bt.2390 to use the GPU the container needs `graphics` in `NVIDIA_DRIVER_CAPABILITIES`, which the full image sets by default.

### Docker Environment Variables

See [EnvironmentVariables.md](./docs/EnvironmentVariables.md) for the full list of available environment variables.

---

## Local Development

**Requirements:** Python 3, Node.js, and npm.

1. Clone the repo:
   ```sh
   git clone https://github.com/fireshare-app/fireshare.git
   ```
2. Start backend services from the project root:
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

---

## Contributing

Contributions are welcome. For larger changes, open an issue first to align on scope.

1. Know how to code! **I DO NOT WANT VIBE CODERS SUBMITTING PRs**
   AI assisted coding is fine if you can read, understand, and validate AI code.
   _Asking AI to review itself doesn't count as reading, understanding, and validating AI code._
2. Fork the repository
3. Create a branch from `develop`
4. Commit your changes
5. Rebase on latest `develop`
6. Open a pull request to `develop`

For issues and feature requests, visit the [issue tracker](https://github.com/fireshare-app/fireshare/issues).

**Please DO NOT open a pull request for a feature or addition that was not previously discussed with me. Pull requests that do this will be automatically closed.**

### Database Changes

If you update models, create a migration and review it before opening a pull request.

---

## Troubleshooting

See [TROUBLESHOOTING.md](./docs/TROUBLESHOOTING.md) for a full guide covering installation issues, playback problems, permission errors, transcoding, and more.

---

## Star History

If you like the project, consider giving it a star. It helps increase visibility and supports continued development.

<a href="https://www.star-history.com/?repos=fireshare-app%2Ffireshare&type=date&legend=top-left">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://api.star-history.com/chart?repos=fireshare-app/fireshare&type=date&theme=dark&legend=top-left" />
    <source media="(prefers-color-scheme: light)" srcset="https://api.star-history.com/chart?repos=fireshare-app/fireshare&type=date&legend=top-left" />
    <img alt="Star History Chart" src="https://api.star-history.com/chart?repos=fireshare-app/fireshare&type=date&legend=top-left" />
  </picture>
</a>

---

[card-view]: .github/images/card-view.png
[folders]: .github/images/folders.png
[folders-game]: .github/images/folders-game.png
[edit]: .github/images/edit-details.png
[uploading]: .github/images/uploading.png
