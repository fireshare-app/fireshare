# Transcoding

When enabled, Fireshare will create lower quality versions of your original supported file type videos. Your viewers can then choose to play your videos at lower qualities that their internet can handle. Fireshare will also attempt to automatically downgrade the quality of a viewer who is constantly buffering.

The original file is never modified. Transcodes are additional versions served alongside it.

- [Enabling transcoding](#enabling-transcoding)
- [GPU transcoding (NVIDIA)](#gpu-transcoding-nvidia)
- [Transcode qualities](#transcode-qualities)
- [Automatic transcoding default](#automatic-transcoding-default)
- [Encoder selection](#encoder-selection)
- [Live transcoding](#live-transcoding)
- [HDR videos](#hdr-videos)

## Enabling transcoding

Transcoding is off by default. To enable it, set the following environment variables:

```
ENABLE_TRANSCODING=true
TRANSCODE_GPU=true   # optional, NVIDIA only
```

CPU transcoding works out of the box. See [EnvironmentVariables.md](./EnvironmentVariables.md) for every transcoding variable.

## GPU transcoding (NVIDIA)

For NVIDIA GPU transcoding you need three things: an NVIDIA GPU with NVENC support, the NVIDIA driver and [NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html) installed on the host, and the container started with GPU access (`--gpus all` or `runtime: nvidia`). GPU transcoding needs the standard image; the `-lite` image has no NVENC.

The image ships with `NVIDIA_DRIVER_CAPABILITIES=compute,utility,video`, which is what makes the NVIDIA Container Toolkit mount the NVENC libraries into the container. You do not need to set it yourself. If you do override it, it must include `video` (or be `all`), otherwise `nvidia-smi` will work inside the container but ffmpeg will have no NVENC encoder and Fireshare will fall back to CPU transcoding.

### Docker / Docker Compose

1. Install the NVIDIA driver and NVIDIA Container Toolkit on the host.
2. In `docker-compose.yml`, uncomment either `runtime: nvidia` or the `deploy.resources.reservations.devices` block (or pass `--gpus all` to `docker run`).
3. Set:
   ```
   ENABLE_TRANSCODING=true
   TRANSCODE_GPU=true
   ```

### Unraid

1. Install the "NVIDIA Driver" plugin from Apps / Community Applications.
2. Add to the Fireshare container environment:
   ```
   ENABLE_TRANSCODING=true
   TRANSCODE_GPU=true
   NVIDIA_DRIVER_CAPABILITIES=all
   ```
   `NVIDIA_DRIVER_CAPABILITIES` is optional on current images, which already default to `compute,utility,video`. It is required on older images, and harmless to keep.
3. Add `--gpus=all` to "Extra Parameters".

## Transcode qualities

Settings → Transcoding chooses which of 1080p, 720p and 480p are made. To restrict that list for a whole deployment, set `TRANSCODE_QUALITIES` to the qualities it may make:

```
TRANSCODE_QUALITIES=1080p,720p   # never make 480p
```

A quality left out is never made, by the automatic runs, **Transcode all videos** or a video's editor, and Settings no longer offers it, so it can't be switched back on there or through the API. Transcodes made before keep playing until you remove them. `none` allows no qualities at all. Leave it unset to offer all three, as before. Removing it later brings back each quality as it was set in Settings.

## Automatic transcoding default

**Transcode new videos automatically** (Settings → Transcoding) starts on. To start new installs with it off, set:

```
AUTO_TRANSCODE_DEFAULT=false
```

It's only where the setting starts: an admin can still turn it on in Settings, and that choice survives restarts. Fireshare applies it when it writes `config.json` on first start, and to an older `config.json` that has no such setting yet; an install whose settings already say on or off keeps them. It accepts `true` or `false` (also `1`/`0`, `yes`/`no`, `on`/`off`), and the container won't start with any other value. **Transcode all videos** still works with it off.

## Encoder selection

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

## Live transcoding

Instead of storing a copy of each quality, Fireshare can transcode the lower qualities as they are watched. Turn it on in **Settings → Transcoding → Live transcoding**, on the GPU (NVIDIA NVENC, used first), the CPU, or both. Each setting can also be fixed on the container with a `LIVE_TRANSCODE_*` variable, which locks it in Settings.

While it's on, no quality copies are made automatically; a video's own **Transcode** action still makes them. Copies you already have keep playing, and cost nothing to serve. HDR videos still get their SDR copy, which their qualities are streamed from. What's been streamed is kept in a size-capped cache, on local disk or in your S3 bucket. See [LiveTranscoding.md](./LiveTranscoding.md).

## HDR videos

HDR captures (10-bit BT.2020 with the PQ or HLG transfer, as NVIDIA and console recorders produce) play back flat and washed out in most browsers, and plain transcodes inherit the problem. Fireshare flags these videos and can make a tone-mapped SDR copy at the source resolution, which then plays as the **Source** quality and is what the lower qualities are made from. The original file is never modified, and the copy can be removed again from the video's editor.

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
