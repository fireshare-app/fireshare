# Comments and reactions

People can comment under a video, reply to each other, and react to it. Typing a time such as `0:42` in a comment makes a link to that moment.

Anyone who can watch a video can read its comments. By default only signed-in accounts can write them.

## Moments

A video's moments are marked on its seek bar and listed beside it. Choosing one plays from there, and its words show over the picture as it goes by. They come from two places:

- **Comments** that start with a time, such as `3:48 that dodge should not have worked`. In the window a video opens in, **Tag 3:48** puts the time the player is at in front of the comment. The moment changes when its comment is edited, and goes when it is deleted. Replies aren't moments.
- **Whoever may edit the video**, with **Add at 3:48** beside the list. These don't need comments to be on.

A video holds up to 200 added moments, of up to 100 characters each. One you add stays on the same part of the recording when the video is cut, and isn't shown while that part is cut out. The time in a comment stays as it was written, and one past the end isn't shown.

### In the API

[Hearth](./Hearth.md) and other apps use the same routes as the website. `at` is in seconds.

| Request | For |
| --- | --- |
| `GET /api/video/<id>/moments` | `moments`, in order, and `can_add` |
| `POST /api/video/<id>/moments` | Adding one: `{"at": 228, "text": "The dodge"}` |
| `PUT /api/moments/<id>` | Changing one of the video's own, with `at`, `text` or both |
| `DELETE /api/moments/<id>` | Removing one of the video's own |
| `POST /api/video/<id>/comments` | A comment. With `at` as well as `text`, it is tagged with that time |
| `GET /api/video/<id>/context` | What was recorded in the same session, the game, its collections and the file |
| `GET /api/image/<id>/context` | The session and game, the video being recorded when it was taken, and its main colors |

A moment's `kind` is `video` or `comment`, and its `id` is that moment's or that comment's. A server that has these routes lists `moments` and `media_context` in the `features` of `GET /api/app/me`.

## Settings

Under **Settings → Comments & chat**:

| Setting | Variable | Default |
| --- | --- | --- |
| **Comments on videos** | `COMMENTS_ENABLED` | on |
| **Guests can comment** | `GUESTS_CAN_COMMENT` | off |
| **Blocked words** | `BLOCKED_WORDS` | none |

- Whoever may edit a video can turn its comments off, on that video only.
- Guests comment under a nickname, and are timed out and banned by IP address. They can react only where they may comment.
- A comment with a blocked word isn't posted, and its writer is told why. The list holds for live chat and nicknames too. Moderators aren't checked.

## Moderating

| Who | Where |
| --- | --- |
| Administrators | Everywhere |
| Accounts with **Moderate comments** ([permissions](./Users.md#permissions)) | Every video |
| The uploader | Their own videos |

A comment's menu deletes it, times its writer out, or bans them. A ban also removes what they wrote under that video. Timeouts and bans are one list with [live chat](./LiveStreaming.md#moderating), and hold in both. **Settings → Comments & chat → Timed out and banned** shows them and lifts them.
