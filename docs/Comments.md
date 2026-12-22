# Comments and reactions

People can comment under a video, reply to each other, and react to it. Typing a time such as `0:42` in a comment makes a link to that moment.

Anyone who can watch a video can read its comments. By default only signed-in accounts can write them.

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
