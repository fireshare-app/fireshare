"""The parts of a chunked upload on disk, for requests that may arrive in any order.

The browser sends the first part alone and then several at once, and token
clients may send theirs in any order, so parts finish out of order and two
requests can finish at nearly the same moment. Two rules keep that safe:

- A part is written under a temporary name and renamed into place, so its real
  name only exists once all of it is on disk. Without this, a request finishing
  the set could join a part that another request is still writing.
- The request that joins the parts must first create the staging file
  `<checkSum>.assembling` exclusively (O_EXCL). Exactly one request gets it, even
  across gunicorn's worker processes, so a set is never joined twice. The parts
  are joined into it and it is renamed to its media name only when complete: a
  crash partway never leaves a truncated file under a media extension for the
  bulk import to pick up.

Nothing tells the server when an upload stops for good: a closed tab, a lost
connection and a cancelled upload all just stop sending. sweep_abandoned removes
what such uploads leave behind, at startup and every hour (see schedule.py).
"""
import logging
import os
import re
import shutil
import time
import uuid

logger = logging.getLogger('fireshare')

COPY_BUFFER = 1024 * 1024

# A staging file that hasn't been written to for this long belongs to a request
# that died while joining. Its modification time moves with every write, so a
# live join, however large the file, never looks stale.
STALE_STAGING_SECONDS = 10 * 60

# An upload none of whose files has been written to for this long is abandoned.
# One in progress writes a part far more often: the browser gives each part an
# hour, and a part's name appears when it is complete.
ABANDONED_UPLOAD_SECONDS = 24 * 60 * 60

# Everything a chunked upload leaves on disk, named for the upload it belongs to:
# its parts, a part caught mid-write, and the file its parts are joined into.
_LEFTOVER = re.compile(r'^(?P<upload>.+?)\.(?:part\d{4,}(?:\.[0-9a-f]+\.tmp)?|assembling)$')
_FINISHED_PART = re.compile(r'\.part\d{4,}$')


def part_path(directory, check_sum, part):
    return os.path.join(directory, f"{check_sum}.part{part:04d}")


def staging_path(directory, check_sum):
    return os.path.join(directory, f"{check_sum}.assembling")


def write_part(directory, check_sum, part, stream):
    """Write one part from a file-like stream, under its real name only once complete."""
    final = part_path(directory, check_sum, part)
    # A unique name per request, so a browser's retry of the same part never
    # writes into the file the first attempt is still writing.
    temporary = f"{final}.{uuid.uuid4().hex}.tmp"
    try:
        with open(temporary, 'wb') as f:
            shutil.copyfileobj(stream, f, COPY_BUFFER)
        os.replace(temporary, final)
    except BaseException:
        try:
            os.remove(temporary)
        except OSError:
            pass
        raise
    return final


def complete_part_set(directory, check_sum, total_chunks):
    """The paths of every part in order, or None while any is missing.

    Looks at the last part first, then stops at the first missing one. Until the
    last part is in, every request costs one stat, and no request can make the
    server look at more parts than have actually been sent. Checking every part
    on every request let an anonymous request with totalChunks at the cap cost
    20000 lookups, which on a network share can hold a worker for seconds.
    """
    if not os.path.exists(part_path(directory, check_sum, total_chunks)):
        return None
    paths = [part_path(directory, check_sum, i) for i in range(1, total_chunks + 1)]
    return paths if all(os.path.exists(p) for p in paths) else None


def bytes_here(part):
    """How much of the upload `part` (a part_path) belongs to is on disk in finished parts."""
    directory, name = os.path.split(part)
    prefix = f"{name.rsplit('.part', 1)[0]}.part"
    total = 0
    try:
        with os.scandir(directory) as entries:
            for entry in entries:
                if entry.name.startswith(prefix) and not entry.name.endswith('.tmp'):
                    try:
                        total += entry.stat().st_size
                    except OSError:
                        pass  # joined or removed since the listing
    except OSError:
        return 0
    return total


def largest_part(roots, default_folder=None):
    """The size of the largest finished part in the folders uploads go in: each media root
    in `roots`, the folders directly in it, and its default_folder."""
    largest = 0
    for root in roots:
        folders = {str(root)}
        if default_folder:
            folders.add(os.path.normpath(os.path.join(root, default_folder)))
        try:
            with os.scandir(root) as entries:
                folders.update(entry.path for entry in entries if entry.is_dir())
        except OSError:
            continue
        for folder in folders:
            try:
                with os.scandir(folder) as entries:
                    parts = [entry.path for entry in entries if _FINISHED_PART.search(entry.name)]
            except OSError:
                continue
            for part in parts:
                try:
                    largest = max(largest, os.path.getsize(part))
                except OSError:
                    pass  # joined or removed since the listing
    return largest


def _claim_staging(path, now=None):
    """The staging file opened for writing if this request may join the parts, else None."""
    for _ in range(2):
        try:
            return open(path, 'xb')
        except FileExistsError:
            try:
                idle = (now if now is not None else time.time()) - os.path.getmtime(path)
            except FileNotFoundError:
                continue  # its owner finished or gave up meanwhile; try once more
            if idle < STALE_STAGING_SECONDS:
                return None  # another request is joining the parts
            try:
                os.remove(path)
            except FileNotFoundError:
                pass
    return None


def assemble(directory, check_sum, total_chunks, now=None):
    """Join a complete set of parts into the staging file and return its path.

    Returns None when another request is already joining this set, or has
    already joined it (its parts are gone). On failure, removes the staging file
    and every part left, then raises.
    """
    staging = staging_path(directory, check_sum)
    output = _claim_staging(staging, now)
    if output is None:
        return None
    try:
        with output:
            # Checked again now that this request holds the staging file: another
            # request may have joined the set between our first check and the claim.
            parts = complete_part_set(directory, check_sum, total_chunks)
            if parts is not None:
                for part in parts:
                    with open(part, 'rb') as chunk:
                        shutil.copyfileobj(chunk, output, COPY_BUFFER)
                    # Removed as it goes, so a file nearly the size of the free
                    # space can still be joined.
                    os.remove(part)
        if parts is None:
            os.remove(staging)
            return None
        return staging
    except BaseException:
        leftovers = [staging] + [part_path(directory, check_sum, i) for i in range(1, total_chunks + 1)]
        for leftover in leftovers:
            try:
                os.remove(leftover)
            except OSError:
                pass
        raise


def sweep_abandoned(roots, max_idle=ABANDONED_UPLOAD_SECONDS, now=None):
    """Remove what abandoned chunked uploads left under `roots`; return what was removed.

    An upload's files go together: all of them once none has been written to for
    `max_idle` seconds, or none. Judging each part by its own age would break an
    upload that has been sending for longer than that, a slow token upload resumed
    the next day say, by removing its first parts while it sends its last.
    """
    now = time.time() if now is None else now
    uploads = {}
    for root in roots:
        for directory, _, names in os.walk(root):
            for name in names:
                match = _LEFTOVER.match(name)
                if not match:
                    continue
                path = os.path.join(directory, name)
                try:
                    modified = os.path.getmtime(path)
                except OSError:
                    continue  # joined or removed since the listing
                files = uploads.setdefault((directory, match.group('upload')), [])
                files.append((path, modified))

    removed = []
    for files in uploads.values():
        if now - max(modified for _, modified in files) < max_idle:
            continue
        for path, _ in files:
            try:
                os.remove(path)
                removed.append(path)
            except FileNotFoundError:
                pass
            except OSError as e:
                logger.warning(f"Failed to remove abandoned upload file {path}: {e}")
    if removed:
        logger.info(f"Removed {len(removed)} file(s) of abandoned uploads: {', '.join(removed)}")
    return removed


def parts_here(directory, check_sum):
    """The numbers of this upload's finished parts, in order."""
    prefix = f'{check_sum}.part'
    found = []
    try:
        with os.scandir(directory) as entries:
            for entry in entries:
                number = entry.name[len(prefix):]
                if entry.name.startswith(prefix) and number.isdigit():
                    found.append(int(number))
    except OSError:
        return []
    return sorted(found)
