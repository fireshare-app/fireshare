# Saving from another service

A chat bot can save videos and images people post in Discord to your library, and take back
the ones it saved. It does that through a few routes under `/api/integration`, which are off until
you set a token for them.

For your own scripts and tools, [upload tokens](./UploadTokens.md) are usually the better
fit: they send the file itself, and each belongs to one account.

## Setting it up

Set `INTEGRATION_API_TOKEN` to a long random value, and give the same value to the service:

```bash
openssl rand -hex 32
```

Every request carries it as a header:

```
Authorization: Bearer <token>
```

Without the variable, every route here answers `404`. With a wrong token they answer `401`.

**What the token can do:** add videos and images to the library, remove the ones it added or their
posters' names, make and delete [profiles](#profiles-for-posters) nobody can sign in to, choose which account
someone's posts [go under](#people-who-have-an-account), and read the version, the upload limits, how many videos can be opened by link
and what the accounts are called. It can't list the library, change settings, see anything else
about an account, or remove anything else. Treat it like a password all the same.

## What the service can ask

| Request | Does |
| --- | --- |
| `GET /api/integration` | The version, what it supports (`features`), the upload `limits`, and how many videos are `public` or `link_only`. `folders` among the features means an import takes a `folder`, and `gone` that `POST /api/integration/gone` is there. `images` is there while `IMAGE_DIRECTORY` is set. |
| `POST /api/integration/import` | Starts saving a video or image, and answers `202` with an `id`. |
| `GET /api/integration/import/<id>` | How that is going. |
| `DELETE /api/integration/media/<media_id>` | Moves one it saved to the [trash](./Trash.md). |
| `DELETE /api/integration/media/<media_id>/credit` | Takes the poster's name off one it saved, when they ask for that. |
| `POST /api/integration/gone` | Which of the ids in `media` were deleted for good, and which `profiles` nobody has or uses. See [below](#forgetting-what-is-gone). |
| `PUT /api/integration/profiles/<key>` | Makes a [profile](#profiles-for-posters) for someone, or updates it. |
| `DELETE /api/integration/profiles/<key>` | Deletes that profile. What is under it stays, as the administrator's. |

### Saving a video or image

```bash
curl -X POST https://fireshare.example.com/api/integration/import \
  -H "Authorization: Bearer $INTEGRATION_API_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"url": "https://cdn.discordapp.com/attachments/1/2/clip.mp4?ex=...", "credited_to": "Ana"}'
```

| Field | Meaning |
| --- | --- |
| `url` | The file's address. Only `https://cdn.discordapp.com` and `https://media.discordapp.net` are fetched, and redirects aren't followed. |
| `filename` | Its name, when the address doesn't end in it. |
| `title` | Its title. The file's name when left out. |
| `credited_to` | Who posted it. Its page and its link preview say "Posted by" them. |
| `poster_key` | Puts it under a [profile](#profiles-for-posters) of whoever posted it, named `credited_to`. |
| `poster_avatar` | With `poster_key`: the address of their picture on Discord. Left out, the profile has none. |
| `source` | With `poster_key`: what makes the profile, such as `Discord`. |
| `make_profile` | `false`: only an account [linked](#people-who-have-an-account) to the `poster_key` gets it, and no profile is made. |
| `folder` | Where it goes in the library, such as `discord/clips`: a folder, or one inside it. It is made if there is none, also when it was deleted since. The upload folder when left out, or when it can't be made. |
| `posted_at` | When it was posted, in milliseconds since the epoch: the date of a file that carries none of its own. |

It takes the kinds of video and image an upload does. Without a `poster_key`, the file belongs
to the first administrator account. It gets the game of its folder's
[rule](./UploadTokens.md#folder-rules), if there is one, and starts private or public as your uploads do. It counts towards every
[limit](./Monitoring.md#storage-limit) an upload does.

Ask for the `id` every second or two. `status` is `downloading`, `saving`, `done` or
`failed`:

```json
{ "id": "...", "status": "done", "kind": "video", "media_id": "...", "url": "/w/...", "opens": true, "already_there": false, "profile": null }
```

`kind` is `video` or `image`. `opens` says whether the link opens it for anyone: a private
video's does, but a private image shows only to people who are signed in. `already_there` is
`true` when the library had the file before. Asking for the same file
again gives the same import, so a repeated request does no harm. A file the library already
has stays in the folder it is in. An import can be asked
about for a day.

`profile` is the poster's profile it is under, as `{"url": "/u/bilbo", "listed": true}`,
or `null`. `listed` says whether everyone finds it there: it is `false` while it
is private, or when browsing needs a sign-in.

A failed one has an `error` to act on and a `message` to show:

| `error` | Meaning |
| --- | --- |
| `too_large` | The file is larger than `MAX_UPLOAD_SIZE_GB`. |
| `resolution` | The picture is larger than `MAX_UPLOAD_RESOLUTION`, or `MAX_IMAGE_PIXELS` for an image. |
| `no_room` | It doesn't fit in the storage limit, or on the disk right now. |
| `not_a_video` | The file isn't an MP4, MOV or WebM video, whatever its name says. |
| `not_an_image` | The file isn't an image Fireshare can read, or only part of one. |
| `gone` | Discord no longer has the file, or its address has expired. |
| `unreachable` | The download failed. Trying again may work. |
| `deleted` | It is in the trash. It isn't brought back this way. |
| `closed` | The library has the video, but with a password or with its own link closed. |
| `interrupted` | The server restarted, or the import took over 15 minutes. |
| `failed` | Something else went wrong; the server's log says what. |

Some requests are refused at once, with the same two fields: `400` for an address
(`bad_address`), file type (`unsupported_type`) or key (`bad_poster`) that isn't taken, `409` when Fireshare has
no administrator yet (`not_set_up`), and `429` when two other files are being saved (`busy`).

### Forgetting what is gone

A service that remembers who posted what can ask which of it is still needed, and forget the rest:

```bash
curl -X POST https://fireshare.example.com/api/integration/gone \
  -H "Authorization: Bearer $INTEGRATION_API_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"media": ["..."], "profiles": ["..."]}'
```

Each list takes 500 at most. The answer has the same two lists, with only what is gone, and a third:

- `media`: videos and images that were deleted for good. One in the trash isn't listed, since it can be restored.
- `profiles`: keys nobody here has, as a [profile](#profiles-for-posters) or an account.
- `empty_profiles`: keys whose profile has nothing under it any more, not even in the trash. The service can delete
  those. A hidden profile is never listed: deleted, it would come back for everyone to see.

Asking changes nothing.

### Profiles for posters

Someone whose posts the service saves can have a profile here, so all of
them are found in one place. The service names each person with a **key**: 16 to 64
letters, digits, dashes and underscores, always the same for one person. Make it something
that doesn't give away who they are elsewhere, such as a keyed hash of their id there.

Something saved with a `poster_key` makes the profile if there is none. It can be made or
changed without a file too:

```bash
curl -X PUT https://fireshare.example.com/api/integration/profiles/$KEY \
  -H "Authorization: Bearer $INTEGRATION_API_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"name": "Bilbo", "avatar": "https://cdn.discordapp.com/avatars/1/abc.png", "source": "Discord"}'
```

It answers with the profile's `url`, `username`, `name` and `avatar_url`. The username is made from
the name, with a number when it is taken (`bilbo-2`). A name never ties someone to an
account that is already here. Leaving `avatar` out keeps the picture, and `null` takes it off.

- **Nobody can sign in to a profile, and it may do nothing.** Settings > Users lists them
  apart from the accounts, under **Profiles from integrations**, with what made each one.
- **Create setup link** there turns a profile into its person's own account, with their
  posts in it. From then on the service can't change or delete it. New posts of theirs
  still go under it, until the service lets go of it with the `DELETE`.
- Visitors see its **public** videos and images, as on any [profile](./Users.md#profiles). New
  ones start private unless you changed that in Settings, and private ones show only to those
  who may see private media.
- An account's [storage limit](./Monitoring.md#storage-limit) applies to what is under a profile. A profile has
  the default one, in Settings > General.
- **To get rid of a profile for good, hide it.** Its page and picture are gone for visitors, and what its person
  posts still goes under it. A deleted one is made again with their next post, and what was under it stays in the library without an uploader.

### People who have an account

Someone who signs in here already can have their posts go under their own account instead. Services
that can do this find `accounts` among the `features`.

| Request | Does |
| --- | --- |
| `GET /api/integration/accounts` | The accounts to pick from: each one's `username` and `name`, and the `key` of whoever is linked to it. A `disabled` one is there only while it is linked. |
| `PUT /api/integration/profiles/<key>/account` | Links the person with this key to the account in `username`. |
| `DELETE /api/integration/profiles/<key>/account` | Undoes that. Their posts stay in the account. |

- Linking moves what was under the person's profile to the account, and deletes the profile. `media` can
  list the ids of what was saved from them before they had one: those that are still the administrator's move too, and
  those that have no uploader since a profile of theirs was deleted.
  Unlinking doesn't move anything back.
- What they post is theirs from then on, so they can edit or delete it if their
  [permissions](./Users.md) let them edit or delete their own. It counts towards their storage limit.
- An account gets one person's posts, and a person has one account. A new link takes the place of the old one.
- Deleting the account ends the link. Disabling it doesn't: their posts still go under it.
- To use only linked accounts, and make no profile for anyone else, send `"make_profile": false` with the import.
- **Settings > Users** says "Linked to Discord", or whatever the service calls itself, under a linked account's name.
