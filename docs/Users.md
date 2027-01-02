# Users, Permissions, and Profiles

Fireshare supports multiple user accounts. An administrator creates them, grants
each one a set of permissions, and every account gets a shareable profile page
listing what they uploaded.

## Permissions

Every account is either an **administrator** — who can do everything, including
change server settings and manage users — or a regular account holding a set of
individual permissions.

| Permission | What it allows |
| --- | --- |
| `view_private` | See private videos and images in feeds, folders, tags, and games |
| `upload` | Upload videos and images |
| `edit_own` | Edit titles, descriptions, privacy, crops, and posters on **their own** uploads |
| `delete_own` | Delete **their own** uploads |
| `edit_any` | Edit any media, including content with no uploader |
| `delete_any` | Delete any media, including content with no uploader |
| `manage_tags` | Create, rename, delete, and assign tags |
| `manage_games` | Manage game metadata and artwork, add custom games, and manage folder rules |
| `transcode` | Start and cancel transcoding jobs |
| `manage_library` | Use the bulk File Manager and trigger library scans |
| `live_stream` | **Go live**: a [live streaming](./LiveStreaming.md) room and stream key of their own (unless `ENABLE_LIVE_STREAMING=false`) |
| `moderate_live_chat` | **Moderate live chat** in every room: delete messages, time out and ban |
| `moderate_comments` | **Moderate comments** on every video: delete comments, time out and ban. An uploader does this on their own videos without it |
| `manage_collections` | Make, change and delete collections |

### Hearth

These are for [Hearth](./Hearth.md), the desktop app, once it is [turned on](./Hearth.md#turning-it-on).
A permission does nothing without the one it needs.

| Permission | What it allows | Needs |
| --- | --- | --- |
| `use_rooms` | **Use rooms**: see the rooms and who is there, and read | |
| `write_in_rooms` | **Write in rooms**: send messages, reply and react, also in a voice room's chat | `use_rooms` |
| `use_voice` | **Talk in voice**: join voice rooms, talk, and watch shared screens | `use_rooms` |
| `share_screen` | **Share their screen** in a voice room | `use_voice` |
| `private_messages` | **Private messages**: send them, and get them | `use_rooms` |
| `moderate_rooms` | **Moderate rooms**: delete and pin messages, time out and ban, and take people out of voice | `use_rooms` |
| `manage_rooms` | **Manage rooms**: make, rename, reorder and delete rooms, and pin messages | `use_rooms` |
| `manage_hearth` | **Change Hearth's limits** in the app: shared screen quality, how many fit in voice, how long messages are kept | |
| `invite_people` | **Invite people**: make links that create accounts, with no more than their own permissions, for a few days and people | |
| `permanent_invites` | **Make permanent links**: ones that work until they are turned off | `invite_people` |

Server configuration and user management are administrator-only and cannot be
granted individually — that is what keeps "administrator" a meaningful role.

### Levels

The Users screen offers levels, one for the library and one for Hearth. They are only
shortcuts for ticking boxes; nothing about a level is stored, so you can adjust any
account freely afterwards with **One by one**.

| Library | Permissions |
| --- | --- |
| **Basic** | None: they see what is public, and can comment and react |
| **Viewer** | `view_private` |
| **Uploader** | `upload`, `edit_own`, `delete_own` |
| **Contributor** | `view_private`, `upload`, `edit_own`, `delete_own`, `manage_tags` |
| **Curator** | Contributor plus `edit_any`, `delete_any`, `manage_games`, `transcode`, `manage_library`, `manage_collections` |

| Hearth | Permissions |
| --- | --- |
| **No rooms** | None |
| **Member** | `use_rooms`, `write_in_rooms`, `use_voice`, `share_screen`, `private_messages` |
| **Moderator** | Member plus `moderate_rooms` |
| **Manager** | Moderator plus `manage_rooms`, `manage_hearth`, `invite_people`, `permanent_invites` |

The `add-user` command and `/api/admin/users` have presets for both at once: `viewer`,
`contributor` and `curator` as above, and `hearth` for Uploader with Member.

### Upgrading an existing install

Accounts that already existed before permissions were introduced could do
everything a signed-in user could do. The upgrade grants each of them the full
Curator permission set, so nobody loses access. Narrow them afterwards if you
want to.

Hearth's permissions used to be fewer. The upgrade gives everyone with `use_rooms` also
`write_in_rooms`, `use_voice` and `private_messages`, moderators of live chat who use
rooms `moderate_rooms`, whoever had `manage_rooms` also `manage_hearth`, and whoever had
`invite_people` also `permanent_invites`. Invites that are out follow the same rule. A
script that makes accounts with `use_rooms` alone now makes ones that can only read.

## Adding users

**Settings → Users → Add User** (administrators only).

Choose a username, pick levels or individual permissions, and choose how the
person gets their password:

- **Send a setup link** (recommended) — Fireshare generates a one-time link you
  copy and hand over. You never see or choose their password. The link expires
  after 7 days and works once.
- **Set a password now** — you type an initial password. The account is flagged
  to require a change at next sign-in.

Fireshare has no mail server, so setup links are copied from the dialog rather
than emailed.

Usernames may contain letters, numbers, dots, dashes, and underscores, must be
5–20 characters, and must start and end with a letter or number. A short list of
reserved names (`admin`, `api`, `settings`, and similar) is rejected because they
would collide with a URL or read as a system account. Accounts made before these
limits keep the username they have.

## Accounts without the website

With **Settings → Access → Administrators only**, accounts are for
[Hearth](./Hearth.md), the desktop app. On the website, someone who isn't an administrator
can sign in only to change their password and two-factor sign-in, whatever their
permissions. Setup links and invites work as before. See
[Administrators only](./Security.md#administrators-only).

## Passwords

Anyone can change their own password under **Settings → Security**. Changing it
requires the current password.

An account created with a password an administrator typed is asked to replace it
the first time it signs in, before the rest of Fireshare becomes available.

An administrator can reset someone's password, or issue a fresh setup link, from
**Settings → Users**. An administrator can also clear a stuck two-factor
enrollment there — the same recovery the `fireshare disable-mfa` command performs.

## Profiles

Every account has a profile page at `/u/<username>` showing what they uploaded,
their upload counts, and total views. A streamer's profile also has a **Streams**
tab with their saved [live streams](./LiveStreaming.md#saving-streams-vods), when
the visitor may watch their room. The link renders Open Graph metadata, so it
previews properly when pasted into Discord or similar.

What a visitor sees:

- **Anyone with the link** sees only that account's **public** uploads. Private
  media stays link-only, exactly as it does everywhere else in Fireshare.
- **The account owner** always sees their own private uploads on their profile.
- **Other signed-in users** need `view_private` to see someone else's private
  uploads.

`view_private` governs *discovery* — the feeds, folder and tag listings, game
pages, and profiles. It does not change what a share link does: private media
stays link-only, so anyone holding a link to one item can still open that item.

Users can set a display name of 3–32 characters, a short bio, and a profile
picture from **Edit profile** on their own page. Turning off **Share my profile page** makes the page
return "not found" to visitors; individual video and image share links keep
working.

Profile pictures are re-encoded to a 256×256 WebP on upload. Only the decoded
image survives, which strips camera metadata and makes it impossible to hide
anything in the file. An animated GIF, PNG or WebP of up to 5 MB keeps moving: always
on that person's profile, and elsewhere while the mouse is on their name or picture,
both on the website and in [Hearth](Hearth.md). Accounts with no picture get a lettered placeholder in a
colour derived from the username.

Uploads show a clickable uploader byline on the main video and image pages, which
links to that person's profile.

### Profiles nobody signs in to

A service that saves videos and images here, such as a chat bot, can keep a profile for each person
who posted them ([Saving from another service](./Integration.md#profiles-for-posters)).
They have no password and no permissions. **Settings → Users** lists them apart from the
accounts, under **Profiles from integrations**, with what created each one. There you can hide one, delete it, or make a setup
link that turns it into that person's account. A deleted one comes back with that person's next post, so hide
it to keep it out of sight. Someone who has an account already can have their posts
[go under that](./Integration.md#people-who-have-an-account) instead.

## Media ownership

Videos and images record who uploaded them. Ownership is what makes `edit_own`
and `delete_own` meaningful.

On upgrade, everything already in the library is attributed to the administrator
account — the one `ADMIN_USERNAME` manages. Nothing in the old schema recorded
who uploaded what, and on the single-admin install that describes most upgrades
the administrator is the accurate owner. Reassign anything that belongs to
someone else from **File Manager → Uploader**; the upgrade prints how many items
it attributed.

Files a library scan finds on disk are attributed to that same administrator
account as they are indexed. Nothing on the server's own filesystem can say who
put it there, and the person who runs the server is the one who did, so the
administrator is the accurate owner; hand anything that belongs to someone else
to them from **File Manager → Uploader**. Uploads made while signed in belong to
the account that made them.

Media has **no uploader** when it was:

- uploaded through the public (unauthenticated) upload form, or
- had its uploader deliberately cleared.

Unowned media appears on no profile, and `edit_own` / `delete_own` deliberately
do **not** grant access to it — only `edit_any` / `delete_any` do. Otherwise
every account with "own uploads only" access would implicitly control the entire
pre-existing library.

The same rules hold wherever media is deleted or changed in bulk:

- Deleting a tag or game with **Also delete associated videos** checks every
  video against `delete_own` / `delete_any`. If any of them is not yours to
  delete, nothing is deleted. You can still delete the tag or game and keep its
  videos.
- Changing or removing the game on a video takes `manage_games` or edit rights
  on that video. **Allow Public Game Tagging** lets everyone else, signed in or
  not, give a game to a video that has none yet, but never change or remove one
  that is already set.

**Deleting a user never deletes their media.** The uploader link is cleared and
the content stays in the library as unowned.

### Adopting existing content

To give a pre-existing library an owner, select files in **File Manager** and use
**Uploader**. Pick an account to attribute them to, or "No uploader" to clear the
link again. Once attributed, the media appears on that person's profile and comes
under their `edit_own` / `delete_own` permissions.

### A Home page for each user

Turn on **Settings → General → Home Shows Only Your Own Uploads** to give every
signed-in account that can upload a Home page of just their own uploads, which
suits a household or a few friends sharing one server. Administrators get the
same treatment.

- Your own private uploads appear on your Home whether or not you hold
  `view_private`, just as they do on your profile.
- Unowned media appears on no one's Home. Give it an owner from **File Manager →
  Uploader** to put it on theirs.
- Accounts without the `upload` permission, such as the Viewer preset, have
  nothing of their own to show, so their Home stays the normal feed.
- Only Home changes. The Videos and Images pages, games, tags, folders and
  profiles still list everyone's media under the usual privacy rules, and
  visitors who aren't signed in see the normal public feed. This is a tidier
  Home, not separate accounts.

## Guardrails

Fireshare refuses, server-side, to:

- remove administrator access from the last enabled administrator,
- disable or delete the last enabled administrator,
- let anyone disable, delete, or demote their own account,
- demote or delete the account managed by `ADMIN_USERNAME` / `ADMIN_PASSWORD`,
  since startup would reinstate it on the next restart.

Disabling an account ends its access immediately, including any active session
and any "remember me" cookie.

## LDAP has been removed

LDAP authentication is gone. Every account is a local account.

To make sure the change is never a surprise, Fireshare **refuses to start**
while any `LDAP_*` variable is still set, and it does this before touching the
database. Removing those variables is how you confirm the upgrade:

```
LDAP has been discontinued
---------------------------------------------------------------------
LDAP authentication has been removed from Fireshare in this version
and all later versions. This instance still has an LDAP
configuration, so Fireshare has not started and your database has
not been modified.
```

Remove the variables from your compose file and start Fireshare again. On that
first start, each directory account is converted to a local account:

- Uploads, profile, display name and permissions are kept. Nothing is deleted,
  and every account keeps its database id, so media stays attributed to whoever
  uploaded it.
- The account has no password, so it cannot sign in yet. Set one, or send an
  invite, from **Settings → Users**.
- Administrator status is left exactly as it was at that account's last
  sign-in. It used to be re-derived from `LDAP_ADMIN_GROUP` on every login;
  now it is an ordinary flag you manage yourself. Worth reviewing once after
  the upgrade, since it is no longer maintained for you.

If you still depend on a directory server, do not remove the variables. Pin
your image to the release you were running before the upgrade and stay there.

## Command line

```bash
# Create a non-admin account with the Contributor preset (the default)
fireshare add-user -u alice

# Create an administrator
fireshare add-user -u bob --admin

# Create an account with specific permissions
fireshare add-user -u carol --permissions upload,edit_own,delete_own

# Review who exists and what they can do
fireshare list-users

# Two-factor lockout recovery
fireshare disable-mfa -u alice
```

> **Note:** `add-user` now creates **non-admin** accounts by default. Before
> permissions existed it created administrators, because the underlying admin
> flag defaulted to true. Pass `--admin` if you want the old behaviour.
