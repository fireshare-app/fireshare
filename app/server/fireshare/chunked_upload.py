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
"""
import os
import shutil
import time
import uuid

COPY_BUFFER = 1024 * 1024

# A staging file that hasn't been written to for this long belongs to a request
# that died while joining. Its modification time moves with every write, so a
# live join, however large the file, never looks stale.
STALE_STAGING_SECONDS = 10 * 60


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
