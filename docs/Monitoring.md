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
