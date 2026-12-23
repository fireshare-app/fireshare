# Plan: clips, community and the feature additions

Everything here ships together, from **one branch**: `feat/clips-and-community`, cut from `develop` and merged back as one PR.

**Order of work:** design mocks → your approval → shared groundwork → features → side-by-side check against the mocks → release.

## What's included

| # | Feature | Part |
|---|---|---|
| 1 | Clips from live streams and VODs | [A](#a-clips-from-streams) |
| 2 | Save an edit as a new video, or each segment as its own | [B](#b-save-as-a-new-video) |
| 3 | Comments and reactions on videos | [C](#c-comments-and-reactions) |
| 4 | Editor: vertical 9:16, slow motion, text, montages | [D](#d-editor-additions) |
| 5 | Live: lower quality options | [E](#e-live-quality-options) |
| 6 | Live: stream markers | [F](#f-stream-markers) |
| 7 | Live chat: polls, pinned messages, blocked words | [G](#g-live-chat-additions) |
| 8 | Player: choose the audio track | [H](#h-audio-track-choice) |
| 9 | Sharing: embed code, links that expire | [I](#i-sharing) |
| 10 | Library: trash | [J](#j-trash) |

**Not included:** following streamers, push notifications, single sign-on, favorites, top clips, translations, comments on images or VODs, motion tracking in the editor, trash for VODs.

---

## Phase 1: Design mocks

No UI is built until its mock is approved. Server work that has no UI can start sooner.

### Rules

- **Fireshare's own design.** Mocks use the real tokens, fonts, icons and spacing, taken from the code rather than approximated:

  | Surface | Source of truth |
  |---|---|
  | Settings, dialogs, menus | `SETTINGS_COLORS` and the pieces in `components/settings/SettingsUI.js` |
  | Live rooms, VODs, chat | `LIVE_COLORS` and `components/live/liveUi.js` |
  | Editor | `components/editor/editor.css` |
  | Player menus | the Video.js skin in `components/videojs/` |
  | Everything else | `common/darkTheme.js`, `common/modalStyles.js` |

  In short: navy surfaces (`#001E3C`, `#041223`, `#0A1929`), `#3399FF` for focus and selection, white primary buttons in the editor, Inter.
- **Drawn in place.** Each mock shows the whole existing page with the new part in it, so it's judged in context.
- **HTML at real size**, so spacing, hover states and type can be measured and copied into the build.
- **Every state:** default, hover, empty, loading, error, no permission, signed out.
- **Desktop (1440 px) and phone (375 px)** for everything except the editor, which is reviewed at 1440 and 1100 px.
- Mocks live in `design/mocks/` on the branch and are removed before the merge.

### Screens

| Set | Screens |
|---|---|
| **1. Clips** | Clip button in the live player and VOD player; clip dialog with trim bar, title, game and privacy; saved state; "Clipped from" line on the Watch page; Clips tab in a room |
| **2. Editor** | Save menu (replace, new video, one per segment); save-as-new dialog; Frame, Speed and Text panels; text on the viewer and timeline; Add clips picker; montage timeline with several sources |
| **3. Comments** | Reaction bar; comment list, reply, edit and delete; composer signed in, as a guest and signed out; comments in the Watch page and the video modal; moderation menu |
| **4. Live** | Quality menu; marker button and label; markers on the VOD seek bar with a chapter list; poll composer, live poll, results; pinned message; blocked words settings |
| **5. Sharing and player** | Share dialog (link, time, embed, expiring links); expired-link page; embedded player; audio track menu; owner's audio switch |
| **6. Trash** | Trash page with filter, select, restore and delete; undo message; retention setting; "already in the trash" upload message |

### Approval and fidelity

1. You review one set at a time. Sets 1 and 2 come first because they shape the most code.
2. An approved mock is the specification: layout, spacing, type, color and wording.
3. After building, each screen is captured at the mock's size and compared side by side.
4. **All six sets were approved on 2026-12-22.** Copies, with full-size images for marketing, are kept in `F:\git\fireshare-designs`, outside this repository.
5. Settled by the approved mocks: a new **Comments & chat** settings page holds comments and the shared blocked words; **Share** replaces the link box on the Watch page; the video window gets a Comments tab; moving to the trash asks nothing first, and still asks when the trash is off; **Only links I create** also takes a video off the public feed and stops embedding.
6. Anything that has to differ is listed with its reason, and you decide. Nothing drifts silently.

---

## Phase 2: Shared groundwork

Several features need the same three things, so they're built once, first.

### 2.1 One way to create a library video

A clip, a save-as-new and a montage all end the same way: a new file that must become a normal video. A new module, `library_video.py`, will:

- pick a safe free file name in the target folder, and claim it with `upload_claims` so a scheduled scan doesn't take it halfway;
- check the account's storage limit (`user_storage`) before work starts, and again against the real size;
- index it through the existing `scan-video` path, so posters, game rules, transcodes, webhooks and S3 offload all work unchanged;
- record where it came from (`source_kind`, `source_id`, `source_start`).

### 2.2 One access check

Password checks currently sit in several places (`video.py`, `collection.py`, `collection_media.py`, `live.py`, `misc.py`). Expiring links, embeds and comments all need the same answer to "may this person watch this?", so it moves into one function that every route and the nginx auth route call.

### 2.3 One way to delete

Single and bulk deletes each repeat their own list of tables to clear. Those become one service with `trash()`, `restore()` and `purge()`. New tables are then cleaned up in one place.

### 2.4 Database

One migration after the current head, `h9c0d1e2f3g4`.

| Table | Change |
|---|---|
| `video` | `source_kind`, `source_id`, `source_start`, `deleted_at`, `deleted_by`, `trash_path` |
| `image` | `deleted_at`, `deleted_by`, `trash_path` |
| `video_info` | `comments_off`, `viewer_audio`, `link_access` |
| `edit_render` | `output` (replace, new, split), `result_ids` |
| `live_channel` | `clips_by` (who may clip) |
| `live_broadcast` | `pinned_message_id` |
| New | `video_comment`, `video_reaction`, `share_link`, `live_marker`, `live_poll`, `live_poll_vote` |

Every new setting follows the `env_settings.py` pattern, so it can also be set and locked by an environment variable.

---

## Phase 3: Features

### A. Clips from streams

**What people get:** a **Clip** button on a live stream and on a VOD. It opens a trim dialog, and saving makes a normal library video with the title, streamer and game filled in.

**From a VOD**
- Pick a range of 5 seconds to 3 minutes around the current moment.
- The range is stream-copied, so it takes seconds and loses no quality. The start snaps to a keyframe, about 1 second apart with our recommended OBS settings.
- A VOD in S3 is read by range from the bucket rather than downloaded whole.

**While live**
- The button captures the last 90 seconds at once, so the moment isn't lost while someone types a title. They then trim that capture.
- It's cut from the recording MediaMTX is already writing. The player sends the time of the frame on screen, so a viewer who is a few seconds behind clips what they saw.
- Unused captures are deleted after an hour.

**Rules**
- **Who can clip** is set per room: only me, accounts that can upload (default), or nobody.
- The clip belongs to whoever made it and counts toward their storage. The streamer is credited and can delete clips of their own stream.
- Clips from a private room are always private.
- If the streamer turned **Save stream** off, only they can clip it.
- With `ENABLE_LIVE_VODS=false` nothing is recorded, so live clipping is hidden.

**Code:** new `live_clips.py` and `api/clips.py`; UI in `LivePlayer.js`, `VodPlayer.js`, `LiveStream.js`, `LiveVod.js`.

### B. Save as a new video

**What people get:** three choices when saving in the editor. Closes [#642](https://github.com/fireshare-app/fireshare/issues/642).

- **Replace this video:** today's behavior, and still the default.
- **Save as a new video:** the original and its current edit stay untouched.
- **Save each segment as its own video:** five segments become five videos, named from their segments.

**How it works**
- It uses the existing render queue, tray, progress and cancel. Only the last step differs: the result goes to `library_video.py` instead of replacing the crop.
- A single plain cut is still a stream copy. Anything else is rendered.
- The new video lands in the source's folder and starts with its game, tags, privacy and password.
- Splitting shows progress per video. If one fails, the finished ones are kept and the failure is named.
- The account needs **Upload** as well as edit permission.

**Code:** `api/editor.py`, `edit_render.py`, `Editor.js`, `RenderConfirm.js`, `RenderPanels.js`, `RendersTray.js`.

### C. Comments and reactions

**What people get:** a reaction bar and a comment section under every video, on the Watch page and in the video modal.

- **Reactions:** a small fixed set of emoji. One of each per person, click again to remove.
- **Comments:** one level of replies, edit and delete your own, newest or oldest first. Typing `1:23` makes a link that seeks the player. Fireshare's chat emotes work here too.

**Rules**
- You can read and write comments only on a video you may watch (2.2).
- Signed-in accounts can comment. Guests can too if an admin allows it, under a nickname as in live chat. Off by default.
- Comments can be turned off for the server or for one video.
- The uploader moderates their own videos. A new **Moderate comments** permission covers everyone's.
- Bans and timeouts from live chat apply here as well, and blocked words (G) are shared.
- Comments are plain text, length-limited and rate-limited. Guest addresses are stored only for moderation, and never sent to the browser.

**Code:** new `api/comments.py`, `components/comments/`; the guest and restriction logic moves out of `live_service.py` so both can use it.

### D. Editor additions

The edit list gains optional fields. They're written only when used, so edits already saved stay identical and keep working.

| Tool | What it does | How it renders |
|---|---|---|
| **Frame** | 16:9, 9:16, 1:1 or 4:5. *Fill* crops around a point you drag, set per segment. *Fit* shows the whole picture over a blurred background. | `crop`, `scale`, `overlay` |
| **Speed** | 0.25× to 4× per segment, with the sound kept in pitch or muted | `setpts`, `atempo` |
| **Text** | Text boxes with position, size, color, background, start and end | Pillow draws each to a transparent image, `overlay` places it |
| **Montage** | **Add clips** brings in other library videos as segments on the same timeline | One ffmpeg input per segment, as today, from several files |

**Decisions**
- **Text is drawn on the server with Pillow and bundled fonts**, and the preview shows that same image. The preview then matches the render exactly, and it doesn't depend on which text filters each Docker image's FFmpeg was built with.
- **A montage is always saved as a new video.** It has no single original to replace.
- **Mixed sources** are fitted to one size and frame rate. If any source is SDR, HDR sources are tone mapped to SDR.
- **Other people's videos:** if you can't edit a source, the montage uses the version viewers see, never the uncut original.
- Transitions, length limits and time estimates all account for speed.

**Code:** `video_edit.py` (rules and render graph), `editModel.js`, `previewEngine.js`, `Timeline.js`, `Viewer.js`, and new `FramePanel.js`, `SpeedPanel.js`, `TextPanel.js`, `AddClips.js`. `Editor.js` is already 1,452 lines, so its state moves into hooks first.

### E. Live quality options

**What people get:** a quality menu on live streams: Auto, Source, 720p, 480p.

- The live service runs one ffmpeg per room, reading the stream on the server and making only sizes smaller than the source.
- **On demand:** a size is made only while someone is watching it.
- Works with both deliveries: low latency (published back to MediaMTX on an internal path) and large audience (uploaded to the bucket beside the source).
- Uses the GPU when `TRANSCODE_GPU` is on, and counts toward the existing live transcoding limit. If the server is at its limit, viewers stay on Source and the menu says why.
- **Off by default**, since it uses real CPU or GPU time.
- The extra paths are never recorded or listed as rooms, and their viewers count toward the room and the viewer limit.

**Build order:** manual choice first, then Auto, once switching is proven smooth.

**Code:** new `live_ladder.py`; `live_edge.py`, `live_service.py`, `live_streaming.py`, the MediaMTX auth route, `mediamtx.yml`, `LivePlayer.js`.

### F. Stream markers

- The streamer and moderators mark a moment with a button or by typing `/marker name` in chat.
- Markers appear on the VOD's seek bar and as a chapter list. Clicking one seeks to it, and each has a **Clip this** shortcut into A.
- Labels can be edited, added or removed on the VOD later.
- They use the same clock as chat replay, so they stay in step if the stream dropped and came back.

### G. Live chat additions

- **Pinned message:** a moderator pins one message above the chat. It also shows in the pop-out chat.
- **Polls:** 2 to 5 options, 30 seconds to 10 minutes. One vote per account, or per address for guests. Results update live and stay in the chat replay.
- **Blocked words:** one list for live chat and comments, in Settings. It matches whole words, ignores case and simple character swaps, and tells the sender the message wasn't sent. Moderators are exempt.

All of it extends the message protocol already described at the top of `live_service.py`.

### H. Audio track choice

**What people get:** an **Audio** menu in the player for recordings with several tracks, such as game, mic and Discord. Closes [#791](https://github.com/fireshare-app/fireshare/issues/791).

- **Off until the owner turns it on for a video.** A separate mic or Discord track is often something the owner doesn't realize is in the file, so it's never revealed automatically.
- Tracks use the names from the recording (OBS names already show in the editor).
- Most browsers can't switch tracks inside an MP4. Picking one therefore plays a copy with that track, made by stream copy the first time and kept in a size-limited cache.
- A trimmed video's tracks are trimmed to match. A rendered edit offers tracks only if it kept the originals.

### I. Sharing

One **Share** dialog replaces the scattered copy buttons: link, link at this time, embed, expiring links.

**Embed.** `/embed/<id>` is a bare player with a copyable `<iframe>`. Closes [#733](https://github.com/fireshare-app/fireshare/issues/733).
- Options for start time, autoplay and loop.
- A password-protected video shows its lock and a link to the site instead. Our cookies are `SameSite=Lax`, so unlocking can't carry into another site's frame, and loosening them isn't worth the risk.

**Expiring links.** A link that works for 1 hour, 1 day, 7 days or a chosen date, can be named and revoked, and shows its views.
- Today a private video opens for anyone who has its normal link, so an expiring link alone would protect nothing. Each video therefore gets a setting: **Anyone with the link** (as now) or **Only links I create**.
- With the second, the normal link, poster, preview and downloads all close to signed-out visitors.
- S3 links handed out are capped to the time left on the share link.
- Discord previews still work through the share link until it expires.

### J. Trash

- Deleting a video or image moves it to the trash with an **Undo** message. This covers single and bulk deletes; deleting a folder already works only on empty ones.
- **Kept for 30 days** by default. `0` deletes at once, as now.
- People see and restore their own; administrators see everything.
- Restoring brings back the same link, edits, comments, tags, collections and views.
- Trash still counts toward storage limits, because it still uses the disk. The page shows how much, with **Empty trash**.
- Uploading a file that's in the trash offers to restore it.

**How it works**
- Files move to a hidden `.fireshare-trash` folder on the same volume, so it's instant even for large files. Every scan, the relink tool and the folder lists have to skip that folder. Files in S3 stay where they are until purged.
- Trashed rows are hidden from every query by one database-level filter, with explicit opt-in for the trash page. The alternative, editing about 160 separate queries, would be easy to get wrong.

---

## Phase 4: Build order

Each step is its own commit or small group of commits on the one branch, and leaves the app working.

1. Branch, a test environment with FFmpeg and MediaMTX, and the three proofs below
2. Groundwork (2.1–2.4), then **J** trash, since it reshapes deletion
3. **B** save as new
4. **A** clips from VODs, then live
5. **F** markers, then **G** chat additions
6. **C** comments and reactions
7. **D** Frame, Speed, Text, then Montage
8. **I** sharing, then **H** audio tracks
9. **E** live quality
10. Docs, full test pass, mock comparison, release notes

### Prove these before building on them

| Question | Why it matters | If it fails |
|---|---|---|
| Can we cut cleanly from a recording MediaMTX is still writing? | Live clips depend on it | Keep our own rolling buffer of segments |
| Does switching live quality stay smooth with low-latency HLS? | Decides whether Auto is possible in low latency | Manual choice only in low latency |
| Does the one database filter hide trashed items everywhere, including counts and bulk updates? | A miss would show deleted videos | Move trashed rows to their own table |

---

## Phase 5: Testing and release

- **Server tests** for each feature, in the style of `app/server/tests`. Access gets the most: every media address, for each kind of visitor, with passwords, restricted links and trash.
- **Real renders** for each editor tool, checked for length, size and audio sync. This machine has neither FFmpeg nor Docker on its path, so these need a container or CI.
- **Live tests** with a generated stream: drops, reconnects, two rooms, both deliveries.
- **Upgrade test** from a 1.10.2 database, including saved edits.
- **Security review** of clips, comments, embeds, share links and montage sources before the merge.
- **Docs:** `LiveStreaming.md`, `Users.md`, `EnvironmentVariables.md`, `S3Storage.md`, a new `Sharing.md`, and the README feature list.
- **Fireshare Cloud:** after merging, sync `develop` into `fireshare-managed` and run its `check-managed.sh` before pushing. Live quality and trash retention are the settings a plan is most likely to lock.

## Biggest risks

| Risk | Handling |
|---|---|
| One branch this large drifts from `develop` | Merge `develop` in regularly; steps stay small and working |
| Live quality overloads small servers | Off by default, on demand, under the existing limit |
| A restricted or trashed video leaks through a forgotten address | One access check, one filter, and tests over every address |
| Editor preview and render disagree | Same text images in both, and rendered frames compared in tests |

## Defaults I chose

These are my recommendations. Change any of them during mock review.

1. Accounts that can upload may clip streams, unless the streamer says otherwise.
2. Comments are on for signed-in accounts after upgrading; guests are off.
3. Trash keeps items for 30 days.
4. Audio track choice is off until the owner turns it on.
5. Live quality options are off until an admin turns them on.
