# Live Streaming

Fireshare can host live streams. Each streamer gets a room of their own at `/live/<username>`, streams to it from OBS (or any RTMP encoder), and viewers watch in the browser with a live chat beside the video. When a stream ends it can be kept as a VOD, with its chat replayed in time with the video.

- **Rooms for every streamer.** Administrators, and accounts given the **Go live** permission, each get a room and a stream key of their own. Several can be live at once.
- **The Live page** (`/live`) lists who's live. With one person live it opens their room; with more, it shows them all to pick from. With nobody live, it lists the rooms and their latest saved streams.
- **Low latency.** Viewers are about 1–3 seconds behind the streamer by default.
- **Live chat** with moderators, timeouts and bans, emoji-only and slow modes, and signed-out guests if you allow them.
- **Clips**: viewers cut the last minute and a half of a stream, or any part of a saved one, into a video.
- **Moments, polls and pinned messages** for whoever runs the room.
- **VODs**: streams saved when they end, with their title, game and chat. They stay with the room and on the streamer's profile, and never join your video library.

## Turning it on

Live streaming is on by default. Map port `1935`, where OBS sends the stream (RTMP):

```yaml
services:
  fireshare:
    image: shaneisrael/fireshare:latest-lite
    ports:
      - "8080:80"
      - "1935:1935"
```

Restart the container. **Live** is in the sidebar, and **Settings → Live streaming** shows your stream details.

To turn live streaming off, set `ENABLE_LIVE_STREAMING=false` on the container. The RTMP server and the live service are then not started, and the live settings and every room are gone until it is on again. The Live page stays in the sidebar and tells administrators why there is nothing on it: hide it under **Settings → Sidebar**. `LIVE_STREAMING_OFF_MESSAGE` replaces that explanation with your own, for example `Live streaming isn't included in your plan.`

Port `1935` only takes streams in, and only with a valid stream key: viewers never use it. They watch through the same address and port as the rest of Fireshare.

### Behind a reverse proxy

The web side needs nothing new, except that the chat uses a WebSocket at `/_chat/`. Most proxies pass WebSockets through already. If chat says it can't connect, make sure your proxy forwards the `Upgrade` and `Connection` headers (in nginx, `proxy_http_version 1.1`, `proxy_set_header Upgrade $http_upgrade` and `proxy_set_header Connection "upgrade"`).

RTMP isn't HTTP and doesn't go through a web proxy: forward port `1935` to the container directly. If streamers should use another address, such as a TLS proxy (`rtmps://clips.example.com:1936/live`) or another port, set `LIVE_INGEST_URL` to it. That only changes the Server shown to streamers, not where Fireshare listens.

## Going live

1. Open your room from **Live** in the sidebar, or **Settings → Live streaming**.
2. Open **Stream setup**. It shows the **Server** and your **Stream key**.
3. In OBS, open **Settings → Stream**, choose **Custom**, and paste the two in.
4. Start streaming in OBS. The room goes live within a couple of seconds.

The stream key is yours alone: anyone with it can stream to your room. **Regenerate** in Stream setup makes a new one, stops the old one at once, and disconnects a stream using it.

### Recommended OBS settings

**Recommended OBS settings** in Stream setup lists the encoder settings that keep the delay lowest. The ones that matter most:

| Setting            | Value                    | Why                                                         |
| ------------------ | ------------------------ | ----------------------------------------------------------- |
| Video Encoder      | H.264 (NVENC, AMF, QSV or x264) | Every browser plays H.264. Don't use HEVC or AV1.     |
| Rate Control       | CBR                      |                                                             |
| Bitrate            | 10000 Kbps for 1080p60   | Lower it if your upload can't keep up.                      |
| Keyframe Interval  | 1 s                      | The most important one: it sets how far behind viewers start. |
| Tuning             | Ultra Low Latency (x264: `zerolatency`) |                                              |
| Look-ahead, B-Frames | Off, 0                 | Both hold frames back before sending them.                  |

### Title and game

**Stream setup → Stream** sets your stream's title and game. While you're live they change the stream on now; offline they show on your room and carry into your stream when you go live.

The game field lists your library's games as soon as you open it. Typing narrows them and searches SteamGridDB (with a key set under **Settings → Integrations**, or `STEAMGRIDDB_API_KEY`). Picking a result brings its artwork, which shows on the room and the VOD. A name typed by hand that matches a game in your library gets its artwork too.

### Who can watch

Each room is **Public** or **Private**, set in Stream setup:

- **Public**: anyone with the room's address. Where [browsing needs an account](./Security.md#who-can-use-the-website), a visitor who isn't signed in can still open the room (and a saved stream) by its address, like a shared video, but the Live page and the room's past streams are only for signed-in accounts.
- **Private**: only people with the room's private link, plus administrators. The room is left off the Live page and profiles for everyone else. **New link** makes a new one and disconnects anyone watching with the old.

`LIVE_STREAM_ACCESS=private` makes new rooms start private.

## Streamers and permissions

Administrators can always stream. To let another account stream, give it the **Go live** permission under **Settings → Users**: it gets a room and a stream key of its own. The **Streamers** section of Settings → Live streaming lists who can stream.

**Moderate live chat** makes an account a moderator in every room. A streamer moderates their own room.

## Chat

The chat sits beside the stream. On phones it stays closed until opened, so the room's saved streams are seen.

Defaults for every stream are set in **Settings → Live streaming → Chat**:

- **Live chat**: on or off.
- **Guests can chat**: signed-out viewers chat under a nickname of their choosing. They are timed out and banned by IP address. Each room can change this under Stream setup.
- **Emoji-only mode** and **Slow mode** (3 seconds to a minute between messages). Moderators can change both from the chat while live.

### Polls and pinned messages

A room's streamer and moderators can run a **poll** from the chat: a question, two to five answers and how long it stays open. A viewer sees how it is going once they have voted, and the result stays up for a while when it ends. Signed-out viewers can vote where guests can chat, once per address.

**Pin** in a message's menu keeps that message at the top of the chat until it is unpinned or another is pinned.

### Moderating

A message's menu lets a moderator delete it, time its sender out (1 minute to 1 day), or ban them. Who can moderate whom:

- Administrators and the room's streamer outrank moderators; moderators outrank viewers.
- A streamer can delete a moderator's message in their own room, but only an administrator times out or bans a moderator.
- Timeouts and bans apply in every room. They hold for [comments](./Comments.md) too. **Settings → Live streaming → Timed out and banned** lists them, and lifts them.
- **Blocked words**, under **Settings → Comments & chat**, keep a message with one of them from being sent.

## Saving streams (VODs)

With **Save streams as VODs** on (the default), each stream is kept when it ends. It shows under the room's **Past streams**, on the Live page, and in a **Streams** tab on the streamer's profile, with its chat replayed beside the video.

- **Save stream**, in the room, turns saving off (or on) for one stream, before or during it.
- **Keep VODs for** deletes older ones, with their chat. Forever by default.
- **Keep the chat with each stream** saves the chat replay.
- The streamer and administrators can edit a VOD's title and game, or delete it.

VODs are kept under the processed directory, in `/processed/streams`, apart from your video folders, so library scans never pick them up. With [S3 storage](./S3Storage.md) set up, they move to the bucket like library files.

`ENABLE_LIVE_VODS=false` turns VODs off for the whole server: nothing is recorded.

### When the disk is nearly full

A stream is recorded to the processed directory's disk while it is live, at the bitrate it arrives in: about 2.7 GB an hour at 6 Mbps, and 4.5 GB at 10 Mbps. Streams that are live together share that disk, and so do streams with **Save stream** off, whose recording is deleted when they end.

With [S3 storage](./S3Storage.md) set up, long streams are saved in parts, so they can go on for longer than the disk has room for:

- When the recordings take 80% of the room there is for them, what is recorded so far is saved as a VOD, and recording goes on in a new part. Nothing is lost in between, and viewers notice nothing. On a small disk this happens a little earlier, while ten more minutes of every stream still fit.
- The saved part moves to the bucket right away, without the offload delay. The next split waits until it has moved.
- Each part is a VOD of its own, with the chat, moments and polls from its time. They are listed as "(part 1)", "(part 2)" and so on.
- With `STORAGE_LIMIT_GB` set, this needs room in the library for everything recorded so far. If there isn't any, every recording stops, as below, and nothing new is recorded in those streams. Their VODs then stay on the disk until the library is back under its limit.

Without S3 storage there is nowhere to move a part to, so recording goes on in one piece until the disk is nearly full.

In both cases, before the disk is full, Fireshare stops recording and leaves the streams live. With S3 storage that only happens when the upload to the bucket is too slow, or fails:

- It keeps 1 GiB free, plus the size of the largest recorded file, which is ten minutes of a stream (750 MB at 10 Mbps). That second part is the room it needs to turn the recordings into VODs, one after another.
- Every stream being recorded stops being recorded at once. What was recorded until then becomes its VOD when the stream ends.
- The streamer sees that saving stopped, and how much was kept, in their room and in its chat. Viewers notice nothing.
- That stream isn't recorded again, even if space is freed. The next one is, if there is room by then. A stream that starts on a full disk isn't saved.
- From then on, moments can't be marked in the stream and it can't be clipped live.

With plenty of room, a VOD is made as a second copy of the recording, which is then deleted. With less, the recording is moved into the VOD ten minutes at a time, and each part is deleted once it is safely in the VOD and plays from there. A restart in the middle carries on where it stopped.

A stream that came back with other video or audio settings after dropping out can only be made into a VOD with a full second copy. If there's no room for that, or something else filled the disk, no VOD is made: the recording is kept in `/processed/streams/vods/<id>/recording` for 7 days, and the server log says why.

About how long you can stream before this happens, for all streams that are live together, with nothing else filling the disk:

| Free disk space | One stream at 6 Mbps | One at 10 Mbps | Three at 10 Mbps |
| --------------- | -------------------- | -------------- | ---------------- |
| 10 GiB          | 3 h 20 min | 1 h 55 min | 35 min |
| 20 GiB          | 7 h 20 min | 4 h 20 min | 1 h 25 min |

With S3 storage, that is about when the first part is saved instead, or a little before:

| Free disk space | One stream at 6 Mbps | One at 10 Mbps | Three at 10 Mbps |
| --------------- | -------------------- | -------------- | ---------------- |
| 10 GiB          | 3 h 10 min | 1 h 50 min | 30 min |
| 20 GiB          | 6 h 20 min | 3 h 50 min | 1 h 15 min |

From there the stream can go on for as long as each part reaches the bucket before the disk fills up. On a 10 GiB disk that takes an upload of about 100 Mbps. The last part, like any VOD, leaves the disk after the offload delay, and until then it takes the room of the next stream's recording.

### Moments

While a stream is being saved, its streamer and moderators can mark a moment worth finding again: the flag in the player, or the `b` key. A moment can be given a name. They show on the saved stream's timeline and in a list beside it, along with the parts where the chat was busiest.

## Clips

**Clip**, in the player, takes the last 90 seconds of a live stream, or the part around where you are in a saved one. Pick 5 seconds to 3 minutes of it and give it a title. It becomes an ordinary video of yours, in your uploads folder, that also says whose stream it came from, and the room lists it under **Clips**.

- **Who can clip** is each streamer's choice, under Stream setup: accounts that can upload (the default), only themselves, or nobody at all.
- A clip of a private room can't be made public by whoever clipped it, only by the streamer or an administrator.
- A streamer can delete clips of their own streams.
- While a live stream isn't being saved, only its streamer can clip it. With `ENABLE_LIVE_VODS=false` only streams saved earlier can be clipped.

## Announcing streams on Discord

With a Discord webhook set up under **Settings → Integrations** (see [Notifications](./Notifications.md#discord)), turn on **Settings → Live streaming → Announce streams on Discord**. Until a webhook is set, the switch shows but can't be turned on.

Fifteen seconds after someone goes live, if they're still live, Fireshare posts to the webhook: who is live, the stream's title and game, and a picture of the stream taken at that moment. The post links to the room when `DOMAIN` or the shareable link domain is set.

- Each stream is announced once. A stream that drops and comes back within about 20 seconds is the same stream, and isn't announced again.
- Private rooms are never announced, since the link would let anyone in the channel watch.
- The picture is attached to the post, so it shows even when this server can't be reached from the internet.

## Watching closer to live

**Settings** (the gear) in the live player has a **Lower delay** switch, off by default. It keeps a viewer about a second behind the newest video instead of about two, by holding less of it in reserve. A shorter gap in their connection is then enough to stop the picture, so the player warns of that before turning it on.

- It is each viewer's own choice, remembered in their browser, and changes nothing for anyone else.
- A viewer whose picture stops drops a little further behind, which makes another stop less likely.
- With lower qualities offered, **Auto** may step down to a smaller size sooner, since it goes by how often the picture stops.
- It isn't there with Large audience delivery, or in browsers that play the stream with their own player.

## Delivery and how many can watch

**Settings → Live streaming → Delivery** picks how viewers get the video:

- **Low latency** (the default): every viewer streams the video from this server, about 1–3 seconds behind.
- **Large audience**: this server uploads the stream once to your [S3 bucket](./S3Storage.md), and viewers download it from there, about 8–12 seconds behind. It needs S3 storage set up, and the bucket's CORS rules must let your site's pages read from it: **Check the bucket** in Settings tests this.

Switching while live moves everyone watching over within about 15 seconds.

With low latency, your server's upload is the limit: each viewer takes the stream's full bitrate. A 6 Mbps stream watched by 20 people needs about 120 Mbps of upload. Large audience moves that load to the bucket, so this server sends each viewer only a small playlist.

### Lower qualities for slow connections

**Settings → Live streaming → Viewer quality → Offer lower qualities** gives the player a quality menu with 720p and 480p beside the stream itself (**Source**). It is off by default, because this server has to make each size.

- A size is made only while someone watches it: it starts within a few seconds of being picked, while the viewer stays on Source, and stops about 20 seconds after its last viewer leaves.
- **Auto**, which every viewer starts on, plays Source and steps down when the picture keeps stopping, then tries the bigger size again after a minute without trouble.
- 720p takes about 3 Mb/s of each viewer's connection, and 480p about 1.2 Mb/s.
- Only sizes smaller than the stream are offered.
- **At the same time** limits how many sizes are made at once, in every room together. At the limit, viewers stay on Source. Live transcoding of videos uses the same encoder, so its own limit holds for both together.

With an NVIDIA card set up (`TRANSCODE_GPU=true`, or live transcoding on the GPU), sizes are made on it. Without one, each takes about two processor cores while it is watched. It works with both kinds of delivery.

Two caps protect the server:

- **Streams at once**: how many rooms can be live together. One more is refused when OBS connects. `0` is no limit.
- **Viewer limit**: how many people can watch, across all rooms together. A room's streamer, administrators and moderators always get in. `0` is no limit.

To show **Live** in the sidebar only while someone is streaming, turn on **Settings → Sidebar → Show Live only while someone is streaming**.

## Environment variables

`ENABLE_LIVE_STREAMING`, `ENABLE_LIVE_VODS`, `LIVE_INGEST_URL` and `LIVE_STREAM_ACCESS` are set on the container only. Every other setting above can also be set by a variable, which then locks it in Settings:

| Variable                  | Setting                                   |
| ------------------------- | ----------------------------------------- |
| `LIVE_SAVE_VODS`          | Save streams as VODs                      |
| `LIVE_KEEP_CHAT`          | Keep the chat with each stream            |
| `LIVE_VOD_RETENTION_DAYS` | Keep VODs for (days, `0` keeps them)      |
| `LIVE_CHAT_ENABLED`       | Live chat                                 |
| `LIVE_GUESTS_CAN_CHAT`    | Guests can chat                           |
| `LIVE_EMOJI_ONLY`         | Emoji-only mode                           |
| `LIVE_SLOW_MODE`          | Slow mode (`0`, `3`, `10`, `30`, `60`)    |
| `LIVE_MAX_VIEWERS`        | Viewer limit                              |
| `LIVE_MAX_STREAMS`        | Streams at once                           |
| `LIVE_DELIVERY`           | Delivery (`direct` or `bucket`)           |
| `LIVE_ANNOUNCE_DISCORD`   | Announce streams on Discord               |
| `LIVE_QUALITIES`          | Offer lower qualities                     |
| `LIVE_QUALITY_SIZES`      | Sizes (`720p`, `480p`)                    |
| `LIVE_QUALITY_MAX`        | At the same time                          |
| `LIVE_ONLY_WHILE_STREAMING` | Show Live only while someone is streaming |

[EnvironmentVariables.md](./EnvironmentVariables.md) has each one's values and default.

## Troubleshooting

- **OBS can't connect.** Check that port `1935` reaches the container (it's mapped in `ports`, and forwarded on your router if OBS is elsewhere), and that the Server and Stream key are pasted exactly. A regenerated key needs pasting again. With **Streams at once** set, a new stream is refused while that many rooms are live; a streamer reconnecting is not.
- **The stream stops by itself.** The key was regenerated, or the account lost the Go live permission or was disabled.
- **"We had to stop saving your stream because the server is out of storage space."** The disk is nearly full, or the library has reached `STORAGE_LIMIT_GB`; the server log says which. See [When the disk is nearly full](#when-the-disk-is-nearly-full). Free some space, stream at a lower bitrate, or keep VODs for fewer days.
- **The stream is far behind.** Set OBS's Keyframe Interval to 1 s; it sets the delay more than anything else. Large audience delivery is always 8–12 seconds behind.
- **Video stutters for everyone.** Your upload may not keep up with the bitrate times the number of viewers: lower the bitrate, set a viewer limit, or use Large audience.
- **A lower quality "couldn't be started".** The server log says why, on a line starting `Live: ffmpeg for`. After three failures in a row it isn't tried again for a minute.
- **Chat says it can't connect** behind a reverse proxy: see [Behind a reverse proxy](#behind-a-reverse-proxy).
