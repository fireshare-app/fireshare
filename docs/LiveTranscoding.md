# Live Transcoding

Live transcoding streams a video's lower qualities (1080p, 720p and 480p) as they are watched, instead of storing a copy of each. Copies use disk; live transcoding uses CPU or GPU time each time a quality is played (minus whatever the [cache](#the-cache) keeps).

It is off by default. Turn it on in **Settings → Transcoding → Live transcoding**, with one or both of:

- **Transcode on the GPU**: NVIDIA NVENC.
- **Transcode on the CPU**: any CPU.

How they work together:

- With both on, the GPU is used. If NVENC can't encode in the container, the CPU is used instead, and Settings says so.
- With only the GPU on, a server without a working GPU has no live transcoding. Use this when the CPU is too weak to transcode video as fast as it plays.
- The GPU needs the same setup as GPU transcoding (see [Transcoding.md](./Transcoding.md#gpu-transcoding-nvidia)). The lite image has no NVENC, so the GPU can't be turned on there.

The same section shows whether live transcoding is running, on the GPU or the CPU, and how many streams are going. Changes take effect when saved, with no restart.

### Setting it with environment variables

Every live transcoding setting can also be set on the container. A variable that is set wins over Settings, and Settings shows that setting locked, with the variable's value. `false` locks a setting off too. Settings you leave unset stay editable in Settings.

| Variable                        | Setting                     | Values                     |
| ------------------------------- | --------------------------- | -------------------------- |
| `LIVE_TRANSCODE_GPU`            | Transcode on the GPU        | `true`/`false`             |
| `LIVE_TRANSCODE_CPU`            | Transcode on the CPU        | `true`/`false`             |
| `LIVE_TRANSCODE_MAX_STREAMS`    | Streams at once             | a whole number of 1 or more |
| `LIVE_TRANSCODE_CACHE`          | Keep what's been transcoded | `true`/`false`             |
| `LIVE_TRANSCODE_CACHE_SIZE_GB`  | Cache size                  | a number of GB             |
| `LIVE_TRANSCODE_CACHE_STORAGE`  | Keep it in                  | `local`/`s3`               |

Restart the container after changing a variable.

## What changes when it's on

- **No quality copies are made on their own.** Automatic runs and **Transcode all videos** make no 1080p, 720p or 480p copies.
- **A video's own Transcode action still makes its copies.** Use **Transcode** in a video's menu to store copies of a video that is watched often, so it costs nothing to play.
- **Copies you already have stay and keep playing.** A quality a video has a copy of plays from the copy, which costs nothing to serve. To free the space, select videos in the File Manager and use **Remove transcodes**; those qualities are then streamed live.
- **Settings → Transcoding → Qualities** picks which qualities are offered. `TRANSCODE_QUALITIES` limits them the same way it limits copies. A video is offered only the qualities below its own height.
- **HDR videos still get one SDR copy.** Tone mapping isn't done live: the SDR copy is made as before (this needs `ENABLE_TRANSCODING=true`), and the lower qualities are streamed from it. An HDR video without an SDR copy is offered no live qualities, since they would play washed out.
- **Cropping** makes no new copies. A video that has copies gets them made again for the new crop; the other qualities follow the cropped file live.

Live transcoding works with `ENABLE_TRANSCODING` off. Leave it on if you have HDR videos, so their SDR copies are made.

## Streams

A stream is one quality of one video being transcoded. Several people watching the same quality near the same point share one stream. A stream pauses once it is about 30 seconds ahead of its viewers, and stops a minute after the last one leaves. Seeking far ahead starts a new stream at that point.

**Streams at once** caps how many run at once:

- Left empty, it is 4 on a GPU, and one per four CPU threads on the CPU.
- When every stream is busy, a paused one that nobody is waiting on gives up its place.
- If none is free, the player plays a stored file instead: a smaller copy if the video has one, else the original.

## The cache

The cache keeps the segments a stream makes, so the next person to watch that part doesn't make them again. It is on by default, and holds 10 GB on local disk under the processed directory (`/processed/live`).

- When the cache is full, the videos watched longest ago are removed first.
- With the cache off, a quality's segments are deleted 10 minutes after it was last watched.
- With [S3 storage](./S3Storage.md) set up, the cache can live in the bucket instead of on local disk. Segments are uploaded as they are made, under `<S3_PREFIX>/live/`, and fetched back through Fireshare when they play, so the bucket needs no CORS rules. Local copies are deleted once uploaded and nobody is watching.

Change it in Settings → Transcoding, or with the `LIVE_TRANSCODE_CACHE*` [variables](#setting-it-with-environment-variables).

**In the cache now**, under the cache settings, shows how much the cache holds, on disk and in the bucket together, and how many videos it's from. **Clear cache** deletes it all, except the qualities being streamed at that moment, which would stop playing otherwise.

A cached segment belongs to the file it was made from. A crop, a new SDR copy or a different encoder (GPU or CPU) starts afresh, and the old segments are cleared.

## How it works

Each quality is an HLS stream of 4-second MPEG-TS segments, made by ffmpeg as they are asked for:

- H.264 High profile, with AAC stereo audio.
- Constant-quality encoding, capped at the same bitrates as transcoded copies.
- Frame rate capped at 60.

Browsers that play HLS themselves (Safari, recent Chrome) play the stream directly. Others play it through Video.js's MPEG-TS engine. The engine loads only when a live quality is picked.

Anyone who can open the video can play its live qualities, including after entering a password on a password-protected video.

## Troubleshooting

- **No live qualities in the player.** Check Settings → Transcoding:
  - Is live transcoding on?
  - Are any qualities switched on?
  - Is the video taller than those qualities?
  - If it's an HDR video, does it have its SDR copy yet?
- **`the GPU is turned on, but NVENC can't encode here`** in the logs. The container can't use the GPU. Check the GPU setup in [Transcoding.md](./Transcoding.md#gpu-transcoding-nvidia). With the CPU on too, the CPU is used meanwhile.
- **A setting is greyed out with "Set by LIVE_TRANSCODE_…".** That variable is set on the container. Remove it and restart to change the setting in Settings.
- **Playback steps down to a lower quality on its own.** The server can't transcode that quality as fast as it plays. Use the GPU, offer fewer or lower qualities, or lower **Streams at once**.
- **ffmpeg's errors.** When a stream fails, the end of its ffmpeg output is logged with the video's id, and that quality isn't tried again for 30 seconds.
