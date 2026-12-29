# S3 Storage

Fireshare can keep the large media files in an S3-compatible bucket instead of on
local disk: AWS S3, Cloudflare R2, Backblaze B2, Wasabi, MinIO and the like. It is
off unless `S3_BUCKET` is set.

## How it works

Uploads and scanned files are taken in, probed and transcoded on local disk exactly
as before. Once a video or an image has been processed and left alone for
`S3_OFFLOAD_DELAY_MINUTES`, a background job copies its large files to the bucket
and deletes the local copies. Nothing runs on a clock for this: whatever leaves a
file on local disk (an upload or scan, a transcode, a crop, a fetch back from the
bucket) puts it on a list, and the job moves just what the list names once its
delay has passed. When a video or image is deleted for good, its files in the bucket go
within about a minute.

| Moved to the bucket | Kept on local disk |
| --- | --- |
| Video originals | Posters, custom posters, hover previews |
| Crops, SDR copies and transcodes | Image WebPs and thumbnails |
| Image originals | The database and everything in the data directory |

When someone plays or downloads a file that is in the bucket, Fireshare checks they
may have it (the same password and permission checks as for local files) and
redirects their browser to a link to the bucket. A link keeps working until it
expires, even if the video is then made private, given a new password or deleted,
so it lasts only as long as it's needed: 15 minutes for an image, and an hour or
twice the video's length, whichever is longer, for a video. No link lasts longer
than `S3_URL_TTL` seconds. The video's bytes come straight from the bucket and
never pass through your server. With Cloudflare R2, which charges nothing for
downloads, that makes playback free however much it is watched.

[Quick shares](./QuickShare.md#in-your-s3-bucket) stay on local disk unless you choose the
bucket for them too, under **Settings → Quick Share → Keep files in**.

Videos played from a collection page are the exception. A bucket link names the
object, and the object's name holds the video's id, which would let a viewer open
the video outside the collection. So Fireshare's own nginx fetches those files from
the bucket and passes them on, and they do go through your server. It reaches the
bucket at `S3_ENDPOINT_URL` and checks its TLS certificate against the system's
certificates, or against `AWS_CA_BUNDLE` when you set that for a bucket with a
certificate of your own.

Fireshare brings files back to local disk on its own when it needs them: when you
crop a video or change its tone map, and when a transcode run has something to make
for it. They go back to the bucket after the delay, without being uploaded again.

The [desktop app](./DesktopApp.md) works with a bucket as it does without one. It gets a
file's link the same way and fetches the file from the bucket itself, without its sign-in.
When Fireshare is on the internet, the app only follows links to `https://` addresses on
the internet, so set `S3_PUBLIC_ENDPOINT_URL` to one.

Moving, renaming and deleting work as usual. A file in the bucket is named after
the video's or image's id, so moving it between folders in Fireshare never touches
the bucket. Media in the
[trash](./Trash.md) stays in the bucket until it is deleted for good, and is removed
within a few minutes of that.

A file in the bucket keeps its place in its folder, though nothing is left on disk
there. A new file under the same name in that folder, whether uploaded or copied in
by hand, gets a short suffix (`clip-x3k9a2.mp4`) so the two never share a path. A
folder whose directory has gone from disk, as empty directories sometimes do, still
appears in Fireshare while it holds media, and is made again when something is moved
or uploaded into it.

## Before you turn it on

- **Your video and image folders empty out.** Their files move to the bucket, so
  this is not for a library you also use outside Fireshare. Fireshare is then the
  only way to get at those files; download them from it if you ever need them back.
- **Keep the database safe.** It is the only record of which bucket object is which
  video. Back up the data directory as you would anyway.
- **Use a private bucket.** Fireshare signs every link it hands out, so nothing in
  the bucket needs to be public, and no CORS rules are needed.
- **Resetting the video list is refused** while videos are in the bucket, since the
  reset would lose them. Other resets still work.

## Setting it up

1. Create a private bucket and an access key that can read, write, list and delete
   in it.
2. Set the variables below and restart Fireshare.
3. When the first scan finishes (five minutes after startup by default), or the
   first file is moved, the log shows `S3 storage: using bucket …`, or says why
   the bucket can't be reached. Files start moving once they have been processed and
   left alone for `S3_OFFLOAD_DELAY_MINUTES`.

```yaml
environment:
  - S3_BUCKET=my-fireshare
  - S3_ENDPOINT_URL=https://<account-id>.r2.cloudflarestorage.com
  - S3_REGION=auto
  - S3_ACCESS_KEY_ID=...
  - S3_SECRET_ACCESS_KEY=...
```

For AWS, leave `S3_ENDPOINT_URL` out and set `S3_REGION` to the bucket's region.
For MinIO, set `S3_ADDRESSING_STYLE=path`. When Fireshare reaches the bucket at an
address your viewers can't (MinIO on an internal Docker network, say), set
`S3_PUBLIC_ENDPOINT_URL` to the address they can.

Several Fireshare instances can share one bucket by giving each its own
`S3_PREFIX`.

All the settings are listed in [Environment Variables](./EnvironmentVariables.md).

## Running it by hand

Every library scan, including one that fails, ends with the job looking at the whole
library rather than only the list, so anything the list missed is still moved. With
the automatic scan off (`MINUTES_BETWEEN_VIDEO_SCANS=0`), the manual scan in the
admin panel does the same. To run that full pass at once:

```bash
docker exec -it fireshare fireshare offload
```

## Storage limit and usage

`STORAGE_LIMIT_GB` counts files in the bucket and on local disk together, and
`/api/usage` reports how much of the total is in the bucket as `remote_bytes`.
**Settings → Storage** shows both, and so does pointing at the storage figure in the
sidebar. Uploads need room on the local disk first: see
[Upload size and disk space](./Monitoring.md#upload-size-and-disk-space).
