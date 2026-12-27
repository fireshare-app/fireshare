# Trash

Deleting a video or image moves it to the trash, where it can be restored until it is deleted for good. That happens by itself after 30 days.

- **Trash**, in the sidebar, shows what you deleted. Administrators see what everyone deleted, and can restore it.
- **Restore** puts the file back where it was, with its title, game, tags, collections, comments and views. Links to it work again.
- Deleting something in the trash, and **Empty trash**, can't be undone.

While something is in the trash, no link, page or feed shows it, and library scans leave it alone. Its file is still on the disk (or in the bucket), so it still counts toward its uploader's storage limit. Emptying the trash is what frees the space.

Uploading a file that is already in the trash is refused, with an offer to restore it instead.

## How long things are kept

**Settings → General → Trash → Keep deleted items for** sets the time, or `TRASH_RETENTION_DAYS` on the container. `0` turns the trash off, and deleting is then for good at once.

Fireshare checks for what is past its time every 6 hours. Setting a shorter time deletes nothing by itself: what is now past it goes at the next check.
