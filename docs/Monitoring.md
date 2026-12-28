# Monitoring and storage limits

Fireshare has two endpoints for keeping an eye on an instance from outside, and
optional caps on how much space the library and each account may use.

## Health

```
GET /api/health
```

Answers `200 {"status": "ok"}` when the API is up and can reach its database, and
`503 {"status": "error"}` when it cannot. It needs no login and reveals nothing about
the library, so point an uptime monitor or a container health check at it:

```yaml
# docker-compose.yml
healthcheck:
  test: ["CMD", "curl", "-fsS", "http://localhost/api/health"]
  interval: 30s
  timeout: 5s
  retries: 3
```

In Kubernetes, use it for both the readiness and the liveness probe. The request goes
through the bundled nginx, so it checks nginx, gunicorn and the database in one call.

## Usage

```
GET /api/usage
```

Reports storage, library size and view counts:

```json
{
  "storage": {
    "used_bytes": 442381578240,
    "limit_bytes": 1099511627776,
    "videos_bytes": 401206460416,
    "derived_bytes": 38654705664,
    "images_bytes": 2520412160,
    "remote_bytes": 0,
    "used_percent": 40.2
  },
  "library": { "videos": 1284, "images": 96 },
  "views": { "videos": 18233, "images": 412 }
}
```

`limit_bytes` and `used_percent` are `null` when no limit is set. `derived_bytes` is
posters, transcodes and crops. With [S3 storage](./S3Storage.md) on, every figure
counts the bucket and local disk together, and `remote_bytes` says how much of the
total is in the bucket. The storage figures are cached for a minute; add
`?refresh=1` to measure again.

A signed-in admin can read it. For a script or a dashboard, set `USAGE_API_TOKEN` to a
long random value and send it as a bearer token:

```bash
curl -H "Authorization: Bearer $USAGE_API_TOKEN" https://fireshare.example.com/api/usage
```

Bytes served to viewers are not counted, because nginx serves the video files without
going through the API. Measure them at your reverse proxy instead, or, for files in an
S3 bucket, in your storage provider's dashboard.

## Storage limit

Set `STORAGE_LIMIT_GB` to cap the space the library may use: videos, their posters,
transcodes and crops, and images. The value is in GiB (1024³ bytes), the same unit
the sidebar's disk indicator shows, so `1024` reads as "1.0 TB".

- The disk indicator shows used / limit with a bar, which turns amber at 90% and red
  when full.
- An upload that would go over the limit is refused with `507 Insufficient Storage`
  and a message saying how much is free. This applies to every upload route: the web
  uploader, public uploads, image uploads and [upload tokens](./UploadTokens.md).
- Files that the scheduled scan picks up from the video and image folders are not
  blocked, and neither are transcodes, so the library can still grow past the limit
  that way. The limit is meant for instances where uploading is the only way in.

### Upload size and disk space

An upload lands on the server's disk even when the library is
[kept in an S3 bucket](./S3Storage.md), so a small disk can fill up while the storage
limit still has room. Two checks come before any of a file is kept, on every upload
route:

- **`MAX_UPLOAD_SIZE_GB`** is the largest file an upload may be, in GiB. The upload
  dialogs show it and turn away larger files before sending them, and the server
  refuses them with `413 Payload Too Large`. `0`, the default, means any size.
- **Free disk space.** An upload that would leave less than 256 MB free on the disk is
  refused with `507 Insufficient Storage`. With an S3 bucket, the web uploader holds a
  signed-in user's upload back as "Waiting for space" for up to 30 minutes while earlier
  uploads move to the bucket, then sends it.

Both go by the request's `Content-Length` first, so an upload that is too large is turned
away before the server reads it. One sent without a length is stopped once it is over. A
file sent whole passes through the temp folder (`/tmp`) on its way, so that needs room for
it too: twice the file's size when both are on the same disk.

A third check comes once a video has arrived, since only the file says what it holds:

- **`MAX_UPLOAD_RESOLUTION`** is the largest picture an uploaded video may have: a name
  (`480p`, `720p`, `1080p`, `1440p`, `2160p` or `4k`, each its 16:9 size) or
  `WIDTHxHEIGHT`, such as `2560x1440`. A video is compared by width x height, so an
  upright 1440x2560 video passes a `1440p` limit and an ultrawide 3440x1440 one does not.
  The web uploader reads a video's size in the browser and turns a larger one away
  before sending it; one the browser can't read is sent, and the server deletes and
  refuses it with `413 Payload Too Large`. Unset, the default, means any. It applies to
  uploads only, not to files a scan finds in the video folder.

Playing and editing a video take memory and processor time in step with its picture, so
a small server may want this where its uploads are open to others.

Images have a limit of their own:

- **`MAX_IMAGE_PIXELS`** is the largest image the server opens, in pixels, counted as
  width x height. The default is `50000000`, 50 megapixels. A file of a few hundred KB can
  hold a picture that takes gigabytes of memory to open, so the size is read from the start
  of the file, and a larger image is refused with `413 Payload Too Large` before it is
  opened. It holds for library uploads, imports and Quick Share, and for custom posters,
  avatars and artwork, which never take more than their own limits. A larger image a scan
  finds in the image folder is still listed, but is shown as it is, without the smaller
  copies. `0` leaves only Pillow's own limit, about 179 megapixels.

Making an image's copies takes up to about 330 MB of memory at 25 megapixels as a JPEG and
500 MB as a PNG, and it grows in step: 750 MB at 50 and 1.3 GB at 100. The library's images
are done one at a time, and so are Quick Share's. Lower the limit on a server with 1 GB,
and raise it for photos from a camera of more than 50 megapixels if there is memory to spare.

**Settings → Storage** shows administrators how full the disk is, how much of the
library is on it and in the bucket, and what the storage limit leaves. S3 has no way to
report how much room a bucket has left, so for cloud storage only `STORAGE_LIMIT_GB`
gives an amount available.

### Memory and the editor

Cutting a video to one segment copies it, which any server can do. Every other edit
(several segments, transitions, text, speed, shape, sound) encodes the video again, and
that takes memory: about 0.5 GB for a 1080p video, 0.9 GB for 1440p and 2 GB for 4K, and
more with many segments. HDR videos need about twice as much.

- **A container with a memory limit** (`mem_limit` or `deploy.resources.limits.memory` in
  Compose, `resources.limits.memory` in Kubernetes) is ended when it goes past it. The
  editor uses fewer threads to stay under the limit, and refuses an edit that wouldn't fit,
  saying so before it starts. Rendering and transcoding are also stopped if the container is
  about to run out.
- **Without a limit**, the editor goes by the machine's memory, and only warns.

The upload dialog says which videos edit best on the server, from its memory, its CPUs and,
with an [S3 bucket](./S3Storage.md), its disk. It says nothing where 4K does and there is no
bucket.

| Memory | CPUs | Best for editing |
|---|---|---|
| 1 GB | 1 | 1080p or smaller |
| 2 GB | 1 | 1080p or smaller |
| 4 GB | 2 | 1440p or smaller |
| 8 GB | 4 | 4K or smaller |

### Per-account limits

Each account can have its own limit on top of the library's, so one uploader can't
fill the space everyone shares.

- **Settings → General → Storage limit per account** is the default every account
  gets, in GB. `0` means no limit. `DEFAULT_USER_STORAGE_LIMIT_GB` sets it from the
  environment.
- **Settings → Users → ⋮ → Access and storage** sets one account's limit: the
  default, no limit, or its own size. The Users table shows what each account uses.
- Administrators are outside the default. They have a limit only when one is set on
  their account.

An account's usage is the size of the videos and images it uploaded. Posters and
transcodes made from them are not counted against the account, only against
`STORAGE_LIMIT_GB`. An upload that would take the account over its limit is refused
with `507 Insufficient Storage`, on the same routes as the library's limit, and
uploads made with an [upload token](./UploadTokens.md) count against the token's
owner. Uploads from visitors who are not signed in belong to no account, so only
`STORAGE_LIMIT_GB` holds them. While an account has a limit, the sidebar shows its
own usage above the disk indicator.

Media with no uploader (files a scan found on disk, or whose uploader was deleted)
counts against nobody. An administrator who changes a video's uploader moves its
size to that account.
