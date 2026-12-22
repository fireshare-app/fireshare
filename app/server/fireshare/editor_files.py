"""Where the editor's working files are kept.

The editor draws its timeline from files cut from a video's uncut original: an MP3 of
each audio track and its peaks, a strip of frames, and tone-map frames of the original.
They hold whatever the owner cut out or muted, so having them is an editing capability,
like having the original itself, and they are read only through the routes that ask for
edit permission.

They live in <processed>/editor/<video id>/. nginx serves nothing from there: of the
processed directory it serves derived/ and the links, to anyone who may watch the video.
Earlier versions wrote these files into derived/<video id>/, where only the one audio
extract of the time was refused, by its name. remove_legacy() deletes what they left;
all of it is made again on request.
"""
import os
import shutil
from pathlib import Path

from . import logger

EDITOR_DIR = 'editor'

# The directory earlier versions kept the tone-map frames of the original in, inside
# derived/<video id>/.
_LEGACY_PREVIEW_DIR = 'tonemap-preview-original'


def editor_dir(processed, video_id):
    """The directory of a video's editor files. Pass the id stored in the database, not
    the one in a request, so a crafted id can't point it anywhere else on disk."""
    return Path(processed, EDITOR_DIR, video_id)


def remove_video(processed, video_id):
    """Delete a video's editor files, for when the video is deleted."""
    shutil.rmtree(editor_dir(processed, video_id), ignore_errors=True)


def _is_legacy_file(video_id, name):
    """Whether derived/<video_id>/<name> is an editor file an earlier version left there:
    an audio extract (<id>-audio.mp3, <id>-audio-<track>.mp3), its peaks
    (<id>-audio[-<track>]-peaks.json), the filmstrip, or a part-written one of them."""
    if name.startswith('filmstrip') and name.endswith('.jpg'):
        return True
    return name.startswith(f'{video_id}-audio') and name.endswith(('.mp3', '.json'))


def remove_legacy(processed):
    """Delete the editor files earlier versions left in derived/, where viewers could be
    served them. Returns how many files and directories were deleted."""
    removed = 0
    try:
        with os.scandir(Path(processed, 'derived')) as videos:
            video_dirs = [entry for entry in videos if entry.is_dir(follow_symlinks=False)]
    except OSError:
        return 0
    for video in video_dirs:
        try:
            with os.scandir(video.path) as entries:
                found = [entry for entry in entries
                         if (entry.is_dir(follow_symlinks=False) and entry.name == _LEGACY_PREVIEW_DIR)
                         or (not entry.is_dir(follow_symlinks=False) and _is_legacy_file(video.name, entry.name))]
        except OSError:
            continue
        for entry in found:
            try:
                if entry.is_dir(follow_symlinks=False):
                    shutil.rmtree(entry.path)
                else:
                    os.unlink(entry.path)
                removed += 1
            except OSError as e:
                logger.warning(f"Could not delete the editor file {entry.path}: {e}")
    if removed:
        logger.info(f"Deleted {removed} editor file(s) that an earlier version kept in the derived folders")
    return removed
