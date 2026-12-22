# Review notes: clips and community

For your review of `feat/clips-and-community`. Delete this file, `PLAN_CLIPS_AND_COMMUNITY.md` and `design/` before merging.

## Must be tested before merging

The branch was built on a machine with no FFmpeg, MediaMTX, Docker or nginx. Everything below was checked only with stand-ins, and none of the commands in this section have been run. The plan each feature was built from is in `PLAN_CLIPS_AND_COMMUNITY.md`.

### Setting up

1. Build the image from the branch. The lite image is quicker and has FFmpeg, MediaMTX and nginx; the full `Dockerfile` is needed only for the NVIDIA checks.

   ```
   docker build -f Dockerfile.lite -t fireshare:clips .
   ```

2. Run the server tests inside it, on Linux with FFmpeg present:

   ```
   docker run --rm --entrypoint bash fireshare:clips -c "cd /app/server && python3 -m unittest discover -s tests"
   ```

   On the Windows machine 966 ran and 16 failed. Those 16 failed before this work too, and most need FFmpeg, a missing package or Linux file rules. They are in `test_code_review_fixes`, `test_live_edge`, `test_live_stream`, `test_live_sweep`, `test_live_transcode`, `test_scan_cache`, `test_transcode_cancel`, `test_upload_claims` and `test_user_storage_limit`. If any fail here, run the same tests on `develop` before blaming the branch.

3. Start it with empty test volumes, never a real library:

   ```
   docker run -d --name fireshare-clips -p 8080:80 -p 1935:1935 -v fs_data:/data -v fs_processed:/processed -v fs_videos:/videos -v fs_images:/images -e ADMIN_USERNAME=admin -e ADMIN_PASSWORD=admin -e ENABLE_LIVE_STREAMING=true -e ENABLE_TRANSCODING=true fireshare:clips
   ```

   A clean start with no nginx error in `docker logs` is the first check of `prod.conf`. `docker exec fireshare-clips nginx -t` checks it too.

4. Make sample videos. For the audio tracks, one with several:

   ```
   ffmpeg -f lavfi -i testsrc2=size=1920x1080:rate=60 -f lavfi -i sine=frequency=300 -f lavfi -i sine=frequency=600 -f lavfi -i sine=frequency=900 -t 60 -map 0 -map 1 -map 2 -map 3 -c:v libx264 -pix_fmt yuv420p -g 60 -c:a aac tracks.mp4
   ```

   Also useful: one with no sound, one 9:16, one at 30 fps and one HDR.

5. Go live. The Server and Stream key are under Settings > Live streaming; put a `/` between them:

   ```
   ffmpeg -re -f lavfi -i testsrc2=size=1920x1080:rate=60 -f lavfi -i sine=frequency=440 -c:v libx264 -preset veryfast -tune zerolatency -b:v 6000k -maxrate 6000k -bufsize 6000k -g 60 -pix_fmt yuv420p -c:a aac -f flv "rtmp://localhost:1935/live/<stream key>"
   ```

Accounts to have: an administrator, a streamer (Go live and Upload), an uploader, an account with no permissions, and a signed-out browser.

### What to check

**Upgrade**
- [ ] A database from 1.10.2, with saved edits, starts and keeps its videos, edits and settings.

**Editor** (check length, size, picture and sound sync of each result with `ffprobe` and by playing it)
- [ ] Speed: slower and faster segments, with sound kept in sync and with Mute.
- [ ] Frame: every shape, moving the crop, and a video that was already vertical.
- [ ] Text: matches the preview in place, size and timing, on a normal and a reshaped video.
- [ ] Montage: clips of different sizes, frame rates and shapes, one without sound, one HDR with one that isn't, and a crossfade between two sources.
- [ ] Save as a new video and one per segment: the original is untouched. Stopping midway leaves nothing behind.
- [ ] A plain trim still works as before.

**Clips**
- [ ] Clip a stream that is on, in its first minute and after OBS reconnects. The clip holds the moment that was on screen.
- [ ] Clip a saved stream, at its start, middle and end.
- [ ] Clip after the stream has ended, within an hour of pressing Clip.
- [ ] A clip of a private room can't be made public by whoever clipped it.

**Live**
- [ ] Mark a moment, end the stream, and check it lands in the right place on the saved one.
- [ ] Polls, pinned messages and blocked words with two browsers open.
- [ ] Two rooms live at once.

**Live quality** (turn on Offer lower qualities)
- [ ] Pick 720p, then 480p. FFmpeg starts for each (`docker top fireshare-clips`), the picture doesn't stop, and the sound is right.
- [ ] The process ends about 20 seconds after the last viewer leaves.
- [ ] Set At the same time to 1: a second size is refused, and the menu says why.
- [ ] Limit the browser's speed: Auto steps down, then up again after a calm minute.
- [ ] Switching size doesn't count the viewer twice.
- [ ] Nothing under `live-sizes/` is recorded in `/processed/streams`, or listed as a room.
- [ ] Stop and restart the stream while someone watches 720p.
- [ ] With an S3 bucket and Large audience delivery, the same again.
- [ ] With an NVIDIA card and `TRANSCODE_GPU=true`, it encodes on the card.

**Audio tracks**
- [ ] Tick tracks under Access in the editor, then change track while playing. Each beeps at its own pitch, and picture and sound stay together to the end.
- [ ] A track that isn't ticked can't be fetched by its address.

**Sharing**, signed out and through nginx
- [ ] A link that expires opens the video, then stops working at its time. Turning it off stops it within 15 seconds.
- [ ] With Only links I create, the `/w/` link, `/api/video`, `/_content/video/`, `/_content/derived/` and the thumbnail are all refused without a link.
- [ ] A password still holds on a share link.
- [ ] The embed code plays inside a page on another address, and refuses a password-protected or links-only video.

**Comments**
- [ ] As uploader, moderator, account and guest: comment, reply, edit, delete, react, time out and ban.

**Trash**
- [ ] Delete and restore a video, an image and an edited video. Files, tags, comments and links come back.
- [ ] While in the trash, no address serves the file, and a library scan doesn't bring it back.
- [ ] Emptying it frees the space, on disk and in S3.

**Phones**
- [ ] Safari on an iPhone: a live stream, changing its quality, and the player's Audio menu.

### Comparing with the approved designs

From `app/client`, after `npm ci`, this shows every approved mock at http://localhost:3100:

```
npm run start -- --config ../../design/mocks/vite.config.mjs
```

## Differences from the approved mocks

**Clips and trash**
- On phones, Trash uses the app's usual search button instead of an open search bar.
- Uploading a file that is in the trash says the others "were uploaded", not "are uploading".
- Private clips in a room's list have a small lock. "Go to the room" shows while a stream is still being saved.

**Save as new**
- The suggested title is "<title> (edit)". Unnamed segments become "<title> (1)", "(2)" and so on.

**Editor**
- The text lane shows only with the Text tool open or a text in the video. Texts that overlap in time overlap in the lane.
- An "Original" shape is added when the recording is none of the four.
- The source clock hides when the picture is too narrow for it.
- Clips you can't edit say "as viewers see it".

**Live**
- The mark key is `b`, because `m` is mute. The marked card closes by itself after 10 seconds.
- Slow mode's choices open under its row in the menu.
- Players for people who can mark moments have a flag beside Clip, which the quality mocks didn't show.
- Notes were added for sizes that can't be started or played.

**Comments**
- "1 hour ago" and "1 day ago" instead of "An hour ago" and "Yesterday", as in the rest of the app.
- A guest picks a name in a field above the box the first time.
- Timeouts and bans show a message with Undo.

**Sharing and audio**
- Long links are shortened in the link box.
- Links you turned off are listed beside expired ones.
- The Access panel keeps its password section, which the mock left out.
- Someone who came by a share link can pass on only that link.

## Decisions I made

**Clips**
- Clips go in the clipper's uploads folder and count toward their storage limit.
- A clip of a private room is listed to everyone with that room's link. Only the streamer or an administrator can make it public.
- A streamer can clip without the Upload permission, and can delete other people's clips of their stream.
- While a stream isn't being saved, only its streamer can clip it.

**Trash**
- People see what they deleted; administrators see everything.
- Trashed items count toward storage limits until they are gone.
- Saved streams (VODs) don't go to the trash.

**Chat and polls**
- Poll results are hidden until you vote. Guests can vote where guests can chat, once per address.
- Blocked words also cover guest nicknames. Moderators aren't checked.

**Comments**
- There is a new permission, **Moderate comments**. Uploaders moderate their own videos.
- An uploader can delete an administrator's comment on their own video; a moderator can't.
- A ban also removes that person's comments under that video. Timeouts and bans hold in both comments and live chat.

**Editor**
- Text uses the app's own font, which has no emoji or Chinese, Japanese or Korean characters. The editor says so.
- A montage takes the size and frame rate of the video you opened. Clips of another shape sit over a blurred copy of themselves.
- Montages keep HDR only when every clip is the same kind of HDR.

**Sharing**
- "Only links I create" also makes the video private. Switching back restores what it was.
- Its uploader, people who may edit it, people who see private media, and administrators can still open it. Other accounts can't.
- A share link doesn't get around a password.
- Turning a link off acts at once, but nginx may go on answering for up to 15 seconds.

**Audio tracks**
- Off until the owner ticks tracks. Copies take up to 10 GB (`AUDIO_TRACK_CACHE_GB`), which has no control in Settings.

**Live quality**
- One FFmpeg runs for each size, not one per room as planned, because sizes start and stop separately.
- Auto is decided in the player, by how often the picture stops, and works the same with both kinds of delivery.
- A size stops about 20 seconds after its last viewer leaves.

## After merging

Sync `develop` into `fireshare-managed` and run its `check-managed.sh` before pushing. Live quality, trash retention and the audio cache size are the settings a Cloud plan is most likely to lock.
