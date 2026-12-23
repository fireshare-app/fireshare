# Sharing a video

**Share**, on a video, has up to three tabs.

## Link

The video's own link, which works for as long as the video is there. **Start at** adds a time, so it opens at that moment.

## Embed

The code for a player to put in another site's page. The video plays there without the rest of Fireshare around it.

- Embeds work for videos anyone with the link can open. A password-protected one says so and links to its page, since a password can't be entered inside another site. A video that only opens with links you create can't be embedded.
- Your site has to be reachable, over HTTPS if the other page is, from wherever that page is read.
- If a reverse proxy in front of Fireshare adds `X-Frame-Options` or a `frame-ancestors` rule, leave it off for `/embed/`, or browsers won't show the player.

## Link previews

Apps such as Discord and Slack show a preview of a shared video, image or profile, with
the site it came from. That name is `Fireshare` unless `SHARE_SITE_NAME` sets another:

```yaml
SHARE_SITE_NAME=Clips by the Tuesday squad
```

Discord shows it above the title. Apps keep a preview for a while, so a link posted
before the change may go on showing the old name.

## Expiring links

For whoever may edit the video: links that stop working after an hour, a day, 7 days, or at a time you pick. Each can have a name, to remember who it was for, and shows how many times it was opened. **Turn off** ends one at once.

**Who can open it** decides what the video's own link does:

- **Anyone with the link**: the usual way.
- **Only links I create**: the video's own link stops working, and it is left out of every feed. Its uploader, people who may edit it and administrators still open it as before.

A link that has ended shows a page that says so. A share link doesn't get around a video's password: that is still asked for. A video can have 50 working links at a time, and one can last up to five years.

With [S3 storage](./S3Storage.md), videos are read from the bucket through addresses that end when the link does. A viewer who has already started may keep watching what they have loaded.

## Audio tracks

OBS and other recorders can keep the game, your microphone and your voice chat on separate tracks. By default viewers hear the first one, as in any browser.

To let them choose, open the video in the editor and tick the tracks under **Access**. The player then has an **Audio** menu. The first time someone picks a track, Fireshare makes a copy of the video with that sound, which takes a moment and changes nothing about the picture. Copies are kept up to `AUDIO_TRACK_CACHE_GB` (10 GB), and the ones used longest ago go first.
