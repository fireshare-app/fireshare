# Quick Share

Quick Share lets people upload a video or image without an account and get a short link to share, like `https://your.domain/q/hT4mKz`. Uploads delete themselves after 14 days.

They are kept apart from your library: they never show up in it, in search, on a profile or in a feed. Anyone with a link can open that one upload, and only administrators can see the list of them.

It is off until you turn it on under **Settings → Quick Share**, or with `ENABLE_QUICK_SHARE=true` on the container.

## What visitors see

**Quick Share** gets a page in the sidebar, at `/quick`. Move or hide it under **Settings → Sidebar**; put it at the top and it is the page your address opens on.

To make it all that visitors see, open **Settings → Access**, pick **People with an account** or **Administrators only**, and **Quick Share** under **What everyone else sees**. Someone who isn't signed in then gets just the upload page, with a login button. Turn **Show the login button** off (`QUICK_SHARE_SHOW_LOGIN=false`) to hide it; you then sign in by opening `/login` yourself. Public uploads to the library are off. Links you have shared to a video, an image, a folder or a live room still open. Turn Quick Share off and visitors get the sign-in page instead.

Quick Share works for anyone while it is on, [whoever can use the website](./Security.md#who-can-use-the-website) and whichever page they see first. The upload box on your own sites does too.

To upload, drop a file anywhere on the page, paste one, or choose one. The link appears once the upload is done. The browser that made an upload lists it under **Your uploads**, where it can be deleted. Another browser, or the same one with its data cleared, can't.

An upload is titled after its file. The browser that made it can change the title while it uploads or any time after, there or on the upload's own page.

Pasted into Discord, Slack or another app, a link shows its title, preview picture, length and how long it is available. A video can play right there, where the app allows it. Apps keep the card they made first, so one pasted before the title was changed can go on showing the old one for a while.

## What can be uploaded

MP4, MOV and WebM videos, and JPEG, PNG, WebP, GIF and AVIF images.

An image can be up to 50 megapixels.

Nothing is transcoded, compressed or tone mapped, so people see an upload in its original quality. The only processing is done once, after the upload: Fireshare makes a preview picture, and in an MP4 or MOV that needs it, moves the file's index to the front so it starts playing without being downloaded first. That doesn't touch the picture or sound. `FASTSTART_UPLOADS=false` turns it off, for uploads to your library too, and files are then served exactly as they were sent. So a video plays only where the viewer's browser can play its format. H.264 plays everywhere; HEVC, which iPhones and some capture tools record, doesn't play in every browser. A photo or video also keeps the location and camera details saved in it, and anyone who downloads it can read them.

## Limits

| Setting | Default | What happens at the limit |
| --- | --- | --- |
| Largest file | 250 MB | The file is refused |
| Longest video | 10 minutes | The file is refused |
| Delete after | 14 days | The upload is deleted. Changing this affects new uploads only |
| Uploads per person | 10 an hour | They are told when they can upload again. Administrators aren't limited |
| Storage for quick shares | 20 GB | New uploads stop until older ones are deleted |
| Bandwidth for one upload | 20 GB a day | That upload pauses until the next day |
| Bandwidth in total | 500 GB a month | Every quick share pauses until the next month |

`0` turns a limit off, so `0` minutes takes videos of any length. The largest file is the exception: it always has a limit. `MAX_UPLOAD_SIZE_GB` still applies when it is smaller. Days and months are in UTC.

Bandwidth is counted as each transfer ends, so a limit can be passed by whatever is being watched at that moment. If a CDN in front of Fireshare keeps copies, what it sends itself isn't counted.

People are counted by IP address (an IPv6 address by its /64 network). Behind a reverse proxy, make sure Fireshare sees the visitor's address rather than the proxy's, or everyone shares one limit: **Settings → Access → Visitor addresses** shows the address it sees for you, and sets how many proxies are in front. See [How the client IP is determined](./Security.md#how-the-client-ip-is-determined).

## On your own site

The upload box can go in a page of your blog or website, so people upload without leaving it.

1. Under **Settings → Quick Share → On your own sites**, add the site's address, like `https://blog.example.com`. `https://*.example.com` covers every subdomain, but not `example.com` itself.
2. Copy the **embed code** and paste it into the page's HTML.

```html
<iframe src="https://your.domain/quick/embed" title="Upload a video or image" width="100%" height="420"
  style="border:0;max-width:640px" allow="clipboard-write"></iframe>
```

The box is just the drop zone, and then the link to copy, with a button to upload another. Browsers show the box only on the sites you added. Uploads made there follow the same limits and appear in **All uploads** like any other. They are not tied to that site: your readers get a link, and it is up to them to send it to you.

- If your site uses HTTPS, Fireshare has to as well, or browsers block the box.
- If a reverse proxy in front of Fireshare adds `X-Frame-Options` or its own `frame-ancestors` rule, leave it off for `/quick/embed`. The proxy also has to pass on Fireshare's `Content-Security-Policy` header, which is what names the approved sites.
- Approving a site controls where the box is shown. It isn't a login: anyone who can open your server can still upload at `/quick`, unless you turn on **Only upload from these sites**.

When someone picks a file over the size limit, the box says so, and also tells your page with a [message](https://developer.mozilla.org/en-US/docs/Web/API/Window/postMessage), in case you want to show something of your own. `size` and `max` are in bytes. The file's name isn't included.

```js
window.addEventListener('message', (e) => {
  if (e.origin !== 'https://your.domain' || e.data?.type !== 'fireshare:quick-share') return
  // { type: 'fireshare:quick-share', event: 'refused', reason: 'size', size: 641728512, max: 367001600 }
})
```

### Only upload from your site

**Settings → Quick Share → On your own sites → Only upload from these sites** (`QUICK_SHARE_EMBED_ONLY=true`) takes uploading off this server's own pages, so people do it on your site. It applies to everyone, administrators too.

- `/quick` lists what the visitor uploaded from that browser, where they can copy a link, change a title or delete an upload.
- **Upload your own** on a shared link, and the button on `/quick`, go to the first approved site. An address with a `*` can't be linked to, so without another one there is no button.
- Opening `/quick/embed` by its own address goes to `/quick`.

Browsers keep what a box remembers apart for each site it is shown on. So `/quick` can only list uploads made on your site when both share a domain, like `example.com` and `share.example.com`. Otherwise the list stays empty there. The links work either way.

This decides where people upload. It doesn't stop someone from sending files with a program of their own, and the limits above still apply to them.

### Make it match your site

**Settings → Quick Share → On your own sites → Custom CSS** changes how the box looks on your sites. It applies only to that box, never to the rest of Fireshare, and shows the next time the page is loaded. **Reset** goes back to the normal look. Your page's own CSS can't reach into the box, but it does set the frame's width and height.

```css
.qs-panel { background: #18181b; border-radius: 8px; }
.qs-drop::after { border-color: #f97316; }
.qs-button, .qs-copy { background: #f97316; }
.qs-button:hover, .qs-copy:hover { background: #ea580c; }
```

These class names stay the same between versions. The others in the page don't.

| Class | What it is |
| --- | --- |
| `.qs` | Everything in the frame |
| `.qs-panel` | The box, whatever it shows. Also `.qs-drop` (waiting for a file), `.qs-upload` (from the upload to the link) or `.qs-closed` (no uploads now) |
| `.qs-over` | On `.qs-drop` while a file is held over it |
| `.qs-starting`, `.qs-uploading`, `.qs-processing`, `.qs-ready` | On `.qs-upload`: how far it is |
| `.qs-drop::after` | The dashed line |
| `.qs-body`, `.qs-icon`, `.qs-text`, `.qs-title`, `.qs-description`, `.qs-actions`, `.qs-button` | The parts of `.qs-drop` and `.qs-closed` |
| `.qs-limits` | The line with the size, length and days |
| `.qs-head`, `.qs-thumb`, `.qs-text`, `.qs-title`, `.qs-status`, `.qs-hint` | The parts of `.qs-upload` |
| `.qs-progress`, `.qs-bar` | The progress bar, and the filled part of it |
| `.qs-cancel` | Two buttons, one for narrow frames. Only one shows, so leave their `display` alone |
| `.qs-share`, `.qs-link`, `.qs-copy`, `.qs-another` | The row with the link, the link, its button, and **Upload another** |
| `.qs-problem`, `.qs-problem-title`, `.qs-problem-text` | The message when a file can't be uploaded |

## Managing uploads

Administrators get **All uploads** on the Quick Share page: every upload with its views, size, the bandwidth it used and the address it came from. Delete one or many, read what visitors reported, and block an address from uploading again, with or without deleting what it uploaded.

Turning Quick Share off stops new uploads. Links that are already out keep working until they are deleted; to end them now, delete them under **Settings → Quick Share → Manage uploads**.

## Where the files are

In `quick_share` inside your `/processed` folder. Fireshare manages that folder and makes it again if it is deleted. An upload whose file is gone is removed from the list within the hour; if the whole folder went missing, after a day, in case a drive was only disconnected for a while.

### In your S3 bucket

With [S3 storage](./S3Storage.md) set up, **Settings → Quick Share → Keep files in** (`QUICK_SHARE_STORAGE=s3`) keeps them in the bucket instead. It is **This server** until you change it, whatever your library does.

- An upload still arrives and is checked on this server, so it needs the disk space for a moment. It moves to the bucket about a minute after it is ready, without waiting for `S3_OFFLOAD_DELAY_MINUTES`. Its preview picture stays here.
- Viewers are redirected to the bucket and download the file from there, not through your server. The address they are sent to lasts up to an hour, or twice the video's length plus 15 minutes if that is longer (15 minutes for an image), and never past the upload's own end. It goes on working for that long after an upload is deleted, unless the file is already gone from the bucket, which takes about a minute.
- The bucket doesn't tell Fireshare what it sent, so the bandwidth limits work with an estimate: each time a file is opened from its start counts as all of it. Jumping around in it doesn't count again, for an hour after the same address opened it.
- If the bucket can't be reached, uploads stay on this server and work from there. They are tried again within the hour.
- Changing the setting to the bucket also moves the uploads you already have, within the hour. Changing it back applies to new uploads; the others stay in the bucket until they are deleted.

## Setting it from the container

Each setting has an [environment variable](./EnvironmentVariables.md#settings-set-by-the-environment) that holds it fixed. For a server that is only for quick sharing:

```yaml
environment:
  - ENABLE_QUICK_SHARE=true
  - WEBSITE_ACCESS=accounts
  - WEBSITE_FRONT_PAGE=quick_share
```

`QUICK_SHARE_ONLY=true`, from before those two, still does the same.

`ENABLE_QUICK_SHARE=false` keeps it off, and administrators can't turn it on. If you set `SIDEBAR_PAGES`, add `quick` to it to show the page in the sidebar.
