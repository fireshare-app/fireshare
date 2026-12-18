"""Writing JSON files that other processes read while they change."""
import json
import os
from pathlib import Path


def write_json_atomic(path, data, indent=None):
    """Replace the JSON file at path in one step.

    The data is written to a temporary file beside it and renamed into place, so a
    reader sees the old contents or the new, never a half-written file it would take
    for an empty one. The temporary name is unique per call, so two writers (other
    workers, other threads) never write into the same one, and it is removed if the
    write fails.
    """
    path = Path(path)
    tmp = path.with_name(f".{path.name}.{os.urandom(4).hex()}.tmp")
    try:
        with open(tmp, 'w') as f:
            json.dump(data, f, indent=indent)
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
