import contextlib
import json
import os
import posixpath
import random
import re
import secrets
import shutil
import time as _time
import subprocess
import tempfile
import threading
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qs, unquote

from flask import current_app, jsonify, make_response, request, Response, send_file
from flask_login import login_required, current_user
from werkzeug.security import generate_password_hash, check_password_hash
from sqlalchemy import func
from sqlalchemy.sql import text

from .. import access, audio_tracks, db, logger, util, remote_storage, video_edit, editor_files, worker_hold
from .. import env_settings, folder_rules, live_clips, upload_body, upload_limits
from ..failure_throttle import FailureThrottle
from ..ip_whitelist import get_client_ip, get_viewer_ip
from ..models import Video, VideoInfo, VideoView, VideoGameLink, VideoTagLink, FolderRule, Collection, CollectionVideo, ShareLink
from .. import permissions as P
from ..transcode_qualities import allowed_heights, enabled_heights
from ..constants import auto_transcode_default
from . import api
from .helpers import (
    add_cache_headers,
    add_poster_cache_headers,
    delete_response,
    ensure_media_folder,
    get_video_path,
    home_feed_own_uploads_only,
    in_library,
    media_path_taken,
    post_held_webhooks,
    withhold_collection_links,
    resolve_media_subfolder,
    video_games,
    video_tags,
    video_view_counts,
    viewer_sees_private,
)
from .decorators import require_perm, browse_login_required, json_body


def _download_name():
    """The name a download asked to be saved under (the client's ?download=), or None.

    A file in the S3 bucket is fetched through a redirect to another origin, where
    the browser drops the link's own download name, so the bucket is asked to send
    it as an attachment under this name instead.
    """
    name = (request.args.get('download') or '').strip()
    return name[:255] or None


def _original_path(video):
    return current_app.config['PATHS']['video'] / video.path


def _stream_video_file(video_path):
    """Stream a video file with proper Range request support (RFC 7233).

    Uses Flask's send_file with conditional=True so that:
    - Requests without a Range header receive 200 OK with Accept-Ranges and Content-Length,
      allowing browsers (especially Firefox) to discover range support.
    - Requests with a Range header receive 206 Partial Content with Content-Range.
    """
    return send_file(video_path, mimetype='video/mp4', conditional=True)


def _delete_if_exists(path):
    if path.exists():
        path.unlink()


# A tone-mapped video's qualities: its SDR copy, and the transcodes made from it.
_TONEMAPPED_QUALITIES = ('sdr', '480p', '720p', '1080p')


def _quality_path(derived_dir, video_id, quality, kind=None):
    """A quality's file: the one that plays; with kind 'full', its copy of the whole
    uncut video, kept beside a crop's so any later crop is cut from it; with kind
    'part', the previous crop's copy, set aside for a crop inside it to be cut from."""
    return derived_dir / (f"{video_id}-{quality}.mp4" if kind is None else f"{video_id}-{quality}-{kind}.mp4")


def _part_crop_path(derived_dir, video_id):
    """The record of which crop the set-aside 'part' copies cover: they all cover the
    same one, and are cut from at its start."""
    return derived_dir / f"{video_id}-part.json"


def _part_crop(derived_dir, video_id):
    """The (start, end) crop the set-aside 'part' copies cover, or None when there are
    none, or no record of what they cover."""
    if not _quality_path(derived_dir, video_id, 'sdr', 'part').exists():
        return None
    try:
        record = json.loads(_part_crop_path(derived_dir, video_id).read_text())
        return record['start'], record['end']
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _drop_part_copies(derived_dir, video_id):
    """Delete the set-aside 'part' copies and the record of what they cover."""
    for quality in _TONEMAPPED_QUALITIES:
        _delete_if_exists(_quality_path(derived_dir, video_id, quality, 'part'))
    _delete_if_exists(_part_crop_path(derived_dir, video_id))


def _within(new_crop, old_crop):
    """Whether crop new_crop lies inside old_crop: (start, end) pairs in seconds, None
    for the video's own start or end. No crop at all lies inside none but itself."""
    (new_start, new_end), (old_start, old_end) = new_crop, old_crop
    if new_start is None and new_end is None:
        return False
    if (new_start or 0) < (old_start or 0):
        return False
    return old_end is None or (new_end is not None and new_end <= old_end)


def _reusable_copies(video_id, video_info, derived_dir, old_crop, new_crop):
    """What a crop change from old_crop to new_crop, with the tone map unchanged, can
    cut the tone-mapped qualities from rather than tone map and transcode again:
    'kept' (copies of the whole video, kept since an earlier crop), 'whole' (the ones
    that play are of the whole video), 'part' (they are of old_crop, which new_crop lies
    inside), 'parked' (an earlier save set copies of a crop new_crop lies inside aside,
    and its rebuild has not finished with them), or None, when the SDR copy has to be
    made again.

    The SDR copy and the transcodes made from it cover exactly the current crop, or the
    whole video when it has none: every crop change resets them, and the rebuild and the
    scan make them from the crop whenever there is one. A crop file with no flag for it
    is one a stopped rebuild cut, and the copies beside it may have been made from it.
    """
    if not video_info.tonemap_operator:
        return None
    if _quality_path(derived_dir, video_id, 'sdr', 'full').exists():
        return 'kept'
    if video_info.edit:
        # The copies that play are of an edit, not of a stretch of the original that a
        # crop could be cut from.
        return None
    # Copies an earlier save set aside are only still here while its rebuild has not
    # finished: it was replaced part-way, or its worker stopped. Unlike the ones that
    # play, which it was still making, they are there for every quality.
    parked = _part_crop(derived_dir, video_id)
    if parked is not None and _within(new_crop, parked):
        return 'parked'
    if not (video_info.has_sdr and _quality_path(derived_dir, video_id, 'sdr').exists()):
        return None
    if not video_info.has_crop:
        return None if (derived_dir / f"{video_id}-cropped.mp4").exists() else 'whole'
    return 'part' if _within(new_crop, old_crop) else None


def _set_aside_copies(video_id, video_info, derived_dir, old_crop, new_crop):
    """Set the tone-mapped qualities that play aside for the crop being saved to be cut
    from (see _reusable_copies), before the reset deletes them. Returns, for copies of
    an earlier crop ('part' and 'parked'), the second of the video they start at; else
    None."""
    reuse = _reusable_copies(video_id, video_info, derived_dir, old_crop, new_crop)
    if reuse == 'parked':
        return _part_crop(derived_dir, video_id)[0] or 0
    if reuse not in ('whole', 'part'):
        return None
    kind = 'full' if reuse == 'whole' else 'part'
    if reuse == 'part':
        # Copies another crop's save set aside, which its rebuild was stopped before it
        # used, would be cut with this crop's start: they go, and those qualities are
        # transcoded from the SDR copy instead.
        _drop_part_copies(derived_dir, video_id)
    for quality in _TONEMAPPED_QUALITIES:
        path = _quality_path(derived_dir, video_id, quality)
        if getattr(video_info, 'has_sdr' if quality == 'sdr' else f'has_{quality}', False) and path.exists():
            os.replace(path, _quality_path(derived_dir, video_id, quality, kind))
    if reuse == 'part':
        _part_crop_path(derived_dir, video_id).write_text(json.dumps({'start': old_crop[0], 'end': old_crop[1]}))
        return old_crop[0] or 0
    return None


def _crop_tonemap(video, video_info, new_crop, paths):
    """Whether saving crop new_crop would tone map the video, for the editor to ask
    first: {'operator': the tone map it would use, or None; 'reason': 'not_converted'
    (there is no SDR copy, and none is being made), 'in_progress' (one is still being
    made), 'not_covered' (the SDR copy covers an earlier crop that new_crop does not lie
    inside) or 'not_reusable' (the SDR copy can't be cut, such as one moved to the S3
    bucket)}.
    """
    nothing = {'operator': None, 'reason': None}
    if not video_info.is_hdr:
        return nothing
    operator = video_info.tonemap_operator
    if operator is None:
        # Never chosen, rather than removed on purpose: the scan tone maps it (from the
        # crop) when automatic tone mapping is on.
        if video_info.tonemap is None and not video_info.has_sdr and current_app.config.get('ENABLE_TRANSCODING'):
            transcoding = _transcoding_settings(paths)
            if transcoding.get('auto_tonemap', False):
                default = util.resolve_tonemap_default(transcoding.get('tonemap_default', 'auto'))
                if default:
                    return {'operator': default, 'reason': 'not_converted'}
        return nothing
    derived_dir = paths["processed"] / "derived" / video.video_id
    if _reusable_copies(video.video_id, video_info, derived_dir, (video_info.start_time, video_info.end_time), new_crop):
        return nothing
    if not video_info.has_sdr:
        return {'operator': operator, 'reason': 'not_converted' if video_info.sdr_error else 'in_progress'}
    covers_crop = video_info.has_crop and _quality_path(derived_dir, video.video_id, 'sdr').exists()
    return {'operator': operator, 'reason': 'not_covered' if covers_crop else 'not_reusable'}


def _reset_derived_videos(video_id, video_info, derived_dir, keep_crop=False, keep_full=False, keep_part=False):
    """Delete the crop, the SDR copy and the transcodes, and mark them all missing.

    keep_crop leaves the crop and its previews alone: a tone map change does not move
    the cut, so the crop stays the source and keeps playing while the rest is remade.

    keep_full and keep_part leave the tone-mapped qualities' kept and set-aside copies
    (_quality_path) alone, for a crop change, which does not change the tone map. A tone
    map change, or a video with no tone map, deletes them.
    """
    for suffix in ('sdr', '480p', '720p', '1080p') if keep_crop else ('cropped', 'sdr', '480p', '720p', '1080p'):
        _delete_if_exists(derived_dir / f"{video_id}-{suffix}.mp4")
    for quality in _TONEMAPPED_QUALITIES:
        if not (keep_full and video_info.tonemap_operator):
            _delete_if_exists(_quality_path(derived_dir, video_id, quality, 'full'))
        if not (keep_part and video_info.tonemap_operator):
            _delete_if_exists(_quality_path(derived_dir, video_id, quality, 'part'))
    if not (keep_part and video_info.tonemap_operator):
        _delete_if_exists(_part_crop_path(derived_dir, video_id))
    if not keep_crop:
        # The compare previews are cut from the crop, so a new crop moves their timestamps.
        shutil.rmtree(derived_dir / "tonemap-preview", ignore_errors=True)
        video_info.has_crop = False
    video_info.has_sdr = False
    # The rebuild makes the SDR copy again and records how that went. A failure left
    # from an earlier copy would tell the editor this one had failed already.
    video_info.sdr_error = None
    video_info.has_480p = False
    video_info.has_720p = False
    video_info.has_1080p = False
    db.session.commit()


def _transcoding_settings(paths):
    """The transcoding section of config.json, as the scheduled scan reads it."""
    config_path = paths['data'] / 'config.json'
    if not config_path.exists():
        return {}
    return env_settings.read_config(config_path).get('transcoding', {})


def _wanted_heights(video_info, paths, had_480p, had_720p, had_1080p):
    """
    The transcodes to make once a crop is saved or cleared: the ones the video had,
    plus any the scheduled scan would make. A save that lands while an earlier one is
    still being processed finds the flags already reset, so what the video had is not
    enough on its own, and the earlier save's thread stops without making them.
    None the server's TRANSCODE_QUALITIES leaves out is made again. With live transcoding
    on, only the ones the video had are: it makes the rest as they're watched.
    """
    from .. import live_transcode
    allowed = allowed_heights()
    played = video_info.played_size[1]
    # One as tall as what plays now is left out: an edit may have made it less tall.
    heights = {h for h, had in ((480, had_480p), (720, had_720p), (1080, had_1080p))
               if had and h in allowed and (not video_info.edit or not played or played > h)}
    if live_transcode.mode():
        return sorted(heights)
    if current_app.config.get('ENABLE_TRANSCODING'):
        transcoding = _transcoding_settings(paths)
        if transcoding.get('auto_transcode', auto_transcode_default()):
            # Same rule as the scan: only heights below the source's, or all of them
            # when its height is unknown.
            heights |= {h for h in enabled_heights(transcoding, allowed)
                        if not played or played > h}
    return sorted(heights)


def _with_copied_heights(heights, video_id, video_info, derived_dir, keep_full, part_offset):
    """heights, plus the transcodes the video has a kept or set-aside copy of to cut to
    the crop. A save that lands while an earlier one is still being made finds their
    flags reset already, and cutting them takes seconds."""
    if not video_info.tonemap_operator:
        return heights
    allowed = allowed_heights()
    copied = {height for height in (480, 720, 1080) if height in allowed and (
        (keep_full and _quality_path(derived_dir, video_id, f'{height}p', 'full').exists())
        or (part_offset is not None and _quality_path(derived_dir, video_id, f'{height}p', 'part').exists()))}
    return sorted(set(heights) | copied)


def _thumbnail_skip():
    thumbnail_skip = current_app.config.get('THUMBNAIL_VIDEO_LOCATION') or 0
    if thumbnail_skip > 0 and thumbnail_skip <= 100:
        return thumbnail_skip / 100
    return 0


def _clear_crop(video, video_info, paths, had_480p, had_720p, had_1080p, keep_full=True, old_crop=(None, None),
                job=None, deferred=False):
    """Delete all crop-related files and reset DB flags, then re-transcode from original.

    keep_full: the tone map is unchanged, so the tone-mapped qualities' copies of the
    whole video play again as they are. A save that also changes the tone map passes
    False. old_crop is the crop being cleared.
    """
    derived_dir = paths["processed"] / "derived" / video.video_id
    part_offset = _set_aside_copies(video.video_id, video_info, derived_dir, old_crop, (None, None)) if keep_full else None
    _reset_derived_videos(video.video_id, video_info, derived_dir, keep_full=keep_full, keep_part=part_offset is not None)

    # The thread also regenerates the thumbnail from the original, and runs even with no
    # transcodes to make, so it removes a crop that was still being made.
    heights = _with_copied_heights(_wanted_heights(video_info, paths, had_480p, had_720p, had_1080p),
                                   video.video_id, video_info, derived_dir, keep_full, part_offset)
    return _rebuild_derived_async(video, paths, heights, thumbnail_skip=_thumbnail_skip(), tonemap=video_info.tonemap_operator,
                           keep_full=keep_full, part_offset=part_offset, job=job, deferred=deferred)


def _apply_crop_async(video, video_info, start_time, end_time, paths, keep_full=True, old_crop=(None, None),
                      job=None, deferred=False, precut=None):
    """Clear old crop files, then create new crop and re-transcode in a background thread.
    precut is the new crop, cut already (an editor job cuts it before anything is cleared).

    keep_full: the tone map is unchanged, so the tone-mapped qualities are cut to the
    crop from their copies of the whole video, or of old_crop (the crop being replaced)
    when the new one lies inside it. A save that also changes the tone map passes False.
    """
    heights = _wanted_heights(video_info, paths, video_info.has_480p, video_info.has_720p, video_info.has_1080p)

    derived_dir = paths["processed"] / "derived" / video.video_id
    derived_dir.mkdir(parents=True, exist_ok=True)

    # Remove old files and mark flags as pending
    part_offset = (_set_aside_copies(video.video_id, video_info, derived_dir, old_crop, (start_time, end_time))
                   if keep_full else None)
    heights = _with_copied_heights(heights, video.video_id, video_info, derived_dir, keep_full, part_offset)
    _reset_derived_videos(video.video_id, video_info, derived_dir, keep_full=keep_full, keep_part=part_offset is not None)

    return _rebuild_derived_async(video, paths, heights, start_time, end_time, _thumbnail_skip(), tonemap=video_info.tonemap_operator,
                           keep_full=keep_full, part_offset=part_offset, job=job, deferred=deferred, precut=precut)


def _edit_summary(video_id, paths):
    """What a finished edit is, for the editor's done panel: its length, size and codec
    against the original's, what it plays as, and its audio."""
    video = Video.query.filter_by(video_id=video_id).first()
    if not video or not video.info:
        return None
    vi = video.info

    def size(path):
        try:
            return Path(path).stat().st_size
        except (OSError, TypeError):
            return None

    def codec(path):
        streams = util.get_media_info(path) if isinstance(path, Path) and path.exists() else None
        video_streams = [st for st in streams or [] if st.get('codec_type') == 'video']
        return video_streams[0].get('codec_name') if video_streams else None

    playing, duration = util.playback_source(vi, paths['processed'])
    edit = vi.edit_spec
    audio = (edit or {}).get('audio')
    streams = vi.audio_streams
    if audio and audio['mode'] == 'mix':
        names = [video_edit.track_label(streams[t['index']], t['index'])
                 for t in audio['tracks'] if t['on'] and t['index'] < len(streams)]
        audio_text = (f"{', '.join(names)} mixed" if len(names) > 1 else (names[0] if names else 'Silent'))
    elif audio:
        audio_text = video_edit.track_label(streams[audio['one']], audio['one']) if audio['one'] < len(streams) else None
    else:
        audio_text = None
    return {
        'before': {'duration': vi.duration, 'size': size(_original_path(video)), 'codec': (vi.vcodec or {}).get('codec_name')},
        'after': {'duration': duration, 'size': size(playing), 'codec': codec(playing)},
        'plays_as': 'SDR' if vi.has_sdr or not vi.is_hdr else 'HDR',
        'height': vi.played_size[1],
        'heights': [h for h in (1080, 720, 480) if getattr(vi, f'has_{h}p')],
        'audio': audio_text,
    }


def _rebuild_for_tonemap(video, video_info, paths, job=None, deferred=False):
    """Make (or remove) the SDR copy and remake the transcodes from it, keeping the crop
    (or the edit)."""
    heights = _wanted_heights(video_info, paths, video_info.has_480p, video_info.has_720p, video_info.has_1080p)

    derived_dir = paths["processed"] / "derived" / video.video_id
    derived_dir.mkdir(parents=True, exist_ok=True)

    _reset_derived_videos(video.video_id, video_info, derived_dir, keep_crop=True)

    return _rebuild_derived_async(video, paths, heights, video_info.start_time, video_info.end_time, _thumbnail_skip(),
                                  tonemap=video_info.tonemap_operator, keep_crop=True, edit=video_info.edit_spec,
                                  job=job, deferred=deferred)


def _rebuild_derived_async(video, paths, heights, start_time=None, end_time=None, thumbnail_skip=0, tonemap=None, keep_crop=False,
                           keep_full=False, part_offset=None, edit=None, job=None, deferred=False, precut=None):
    """
    Make the crop (when start_time or end_time is set), the SDR copy (when tonemap is
    set), the thumbnail, and then the transcodes in heights, each from the previous step's
    output or from the original when there is none, in a background thread.

    The thread holds the video's lock throughout, so the scheduled scan's transcoder
    skips the video instead of writing the same files from the uncropped original, and
    a second save waits for this one instead of racing it. Whichever save is current
    once the lock is free does the work: a thread whose crop has since been changed or
    cleared stops at its next step, and the newer save's thread redoes everything.

    Cancelling transcoding after the save came in (util.request_transcode_cancel) stops
    the SDR copy and the transcodes. The crop is still cut; an SDR copy that was stopped
    or never started is recorded as cancelled, so the editor offers to make it again.

    keep_full and part_offset (a crop change, with the tone map unchanged): each
    tone-mapped quality (the SDR copy, and the transcodes made from it) with a copy of
    the whole video (kept, or set aside by _set_aside_copies) is cut to the crop from it
    the way the crop is cut from the original, in seconds, instead of being tone mapped
    or transcoded again; with the crop cleared, the copy plays as it is. The copies are
    kept for the next crop change. With part_offset, the qualities were the previous
    crop's, starting at that second of the video, and the new crop is cut from them.

    edit: the editor's edit list (video_edit) the crop file is a render of, already in
    place (keep_crop), for an edit a plain crop can't express; start_time and end_time
    are then None.

    job: an edit_render.Tracker the editor follows the rebuild through, step by step.
    deferred returns the rebuild for the caller to run, in its own thread (an editor
    render's, which already waited its turn in the render queue), instead of starting
    a new one. The rebuild sees the job to its end.

    precut: the crop, cut from the original already (the editor's _save_crop, which cuts
    it before the old cut is deleted). It is moved into place instead of cut again.
    """
    video_id = video.video_id
    derived_dir = paths["processed"] / "derived" / video_id
    original_path = paths["processed"] / "video_links" / f"{video_id}{video.extension}"
    cropped_path = derived_dir / f"{video_id}-cropped.mp4"
    sdr_path = derived_dir / f"{video_id}-sdr.mp4"
    app = current_app._get_current_object()
    # The encoder the scheduled scan uses. These were left at their defaults, so a crop's
    # transcodes always ran on the CPU, even on a server set up for NVENC.
    use_gpu = current_app.config.get('TRANSCODE_GPU', False)
    encoder_preference = _transcoding_settings(paths).get('encoder_preference', 'auto')

    edit_json = video_edit.dump(edit) if edit else None

    def current_info():
        """The video's info, or None once a newer save has replaced this crop, edit or tone map."""
        vi = VideoInfo.query.filter_by(video_id=video_id).first()
        if not vi or (vi.start_time, vi.end_time, vi.tonemap_operator) != (start_time, end_time, tonemap):
            return None
        return vi if (video_edit.dump(vi.edit_spec) if vi.edit_spec else None) == edit_json else None

    def still_current():
        with app.app_context():
            return current_info() is not None

    data_path = paths['data']
    requested_at = _time.time()

    def cancelled():
        return util.transcode_cancel_requested_since(data_path, requested_at) or bool(job and job.stopped())

    def should_stop():
        return cancelled() or not still_current()

    def copy_to_cut(quality):
        """The copy to cut this quality to the crop from, and the second of the video it
        starts at; (None, None) when there is none. A tone map change deletes the copies
        and stops this thread (current_info), so one still here has this tone map."""
        if not tonemap or edit:
            return None, None
        full = _quality_path(derived_dir, video_id, quality, 'full')
        if keep_full and full.exists():
            return full, 0
        part = _quality_path(derived_dir, video_id, quality, 'part')
        if part_offset is not None and part.exists():
            return part, part_offset
        return None, None

    def cut(quality):
        """Cut this quality to the crop from its copy (copy_to_cut). True when it was."""
        source, offset = copy_to_cut(quality)
        if source is None:
            return False
        out = _quality_path(derived_dir, video_id, quality)
        if start_time is None and end_time is None:
            os.replace(source, out)  # only a copy of the whole video is used for no crop
            return True
        # An earlier crop's copy is left for run() to delete once this rebuild is done:
        # a save that replaces this one before then cuts its own crop from it.
        start = (start_time or 0) - offset
        end = None if end_time is None else end_time - offset
        return util.create_video_crop(source, out, start if start > 0 else None, end)

    # The editor follows the rebuild through this until run() is done with it.
    rebuild_token = util.mark_video_rebuilding(video_id)
    # Why the rebuild could not finish, for the job.
    failure = {}

    def job_step(key, label=None):
        return job.step(key, label) if job else contextlib.nullcontext()

    def run():
        try:
            if job:
                with util.ffmpeg_listener(job.progress, job.keep_log):
                    _run_with_lock()
            else:
                _run_with_lock()
        except Exception as ex:
            failure.setdefault('error', f'The rebuild stopped: {ex}')
            logger.exception(f'Rebuild of video {video_id} failed')
        finally:
            if precut is not None:
                # Not used after all: a newer save replaced this one.
                Path(precut).unlink(missing_ok=True)
            util.unmark_video_rebuilding(video_id, rebuild_token)
            # The new crop and copies are local files: on the list for the S3 bucket.
            remote_storage.queue('video', video_id, app)
            remote_storage.wake(app)
            if job:
                _finish_job()

    def _finish_job():
        if failure.get('error'):
            job.finish('failed', failure['error'])
        elif cancelled():
            job.finish('cancelled', 'Cancelled')
        elif not still_current():
            job.finish('cancelled', 'The video was changed again before this finished')
        else:
            for planned in ('render', 'tonemap', 'poster', 'copies'):
                if job.step_status(planned) == 'queued':
                    job.skip_step(planned)
            with app.app_context():
                summary = _edit_summary(video_id, paths)
            job.finish('done', summary=summary)

    def _run_with_lock():
        with util.video_lock(video_id):
            try:
                _run_locked()
            finally:
                # Progress went through the same status file the scan uses; leave the
                # scan's own entry alone if it wrote last.
                util.clear_transcoding_status_if_mine(data_path)
                # An earlier crop's copies are not kept past this crop. Those of a save
                # replaced before it was done stay for the newer save, which cuts its
                # crop from them, or deletes them.
                if part_offset is not None and still_current():
                    _drop_part_copies(derived_dir, video_id)

    def _run_locked():
        with job_step('check', 'Checked the original'):
            with app.app_context():
                vi = current_info()
                if not vi:
                    return
                # The crop and the transcodes are cut from the original, which has to be on
                # local disk for that: bring it back from the S3 bucket if it was moved.
                if not remote_storage.ensure_local_video(vi.video):
                    logger.error(f"Could not rebuild video {video_id}: its files could not be fetched from S3")
                    failure['error'] = 'The original could not be fetched from the S3 bucket'
                    if job:
                        job.fail_step('check')
                    return
                # Cleared again now that the lock is held: a transcode that was part-way
                # through this video when the save came in has since written its output.
                _reset_derived_videos(video_id, vi, derived_dir, keep_crop=keep_crop, keep_full=keep_full,
                                      keep_part=part_offset is not None)
                duration = vi.duration or 0
                title = vi.title
                assume_pq = util.stream_needs_pq_assumed(vi.vcodec) if vi.is_hdr else False

        sdr_to_cut = copy_to_cut('sdr')[0] is not None
        heights_to_cut = [height for height in heights if copy_to_cut(f'{height}p')[0] is not None]
        heights_to_make = [height for height in heights if height not in heights_to_cut]

        # The sidebar's live progress: the SDR copy counts as a step, then each
        # transcode, exactly as the scan reports them. Cutting takes seconds, and is
        # not reported.
        steps_total = (1 if tonemap and not sdr_to_cut else 0) + len(heights_to_make)
        step = 0

        source_path, source_duration = original_path, duration
        if start_time is not None or end_time is not None or edit:
            # A tone map change keeps the crop it already has; only a crop change
            # (or a missing file) cuts a new one. An edit's render is always in place.
            if not (keep_crop and cropped_path.exists()):
                if edit:
                    logger.error(f"The render of video {video_id}'s edit is missing")
                    failure['error'] = "The edit's render is missing"
                    return
                with job_step('render'):
                    if precut is not None and Path(precut).exists():
                        os.replace(precut, cropped_path)
                    elif not util.create_video_crop(original_path, cropped_path, start_time, end_time):
                        logger.error(f"Crop failed for video {video_id}")
                        failure['error'] = 'ffmpeg could not cut the clip; see the server log'
                        if job:
                            job.fail_step('render')
                        return
            # Marked even when the crop was already on disk: one cut by a save that was
            # replaced before it could mark it is the source of everything made below,
            # and an SDR copy made while it is unmarked would pass for the whole video's.
            with app.app_context():
                vi = current_info()
                if not vi:
                    return
                if not vi.has_crop:
                    vi.has_crop = True
                    db.session.commit()
            source_path = cropped_path
            source_duration = video_edit.output_duration(edit) if edit else (end_time or duration) - (start_time or 0)
        elif job and job.step_status('render') == 'queued':
            # Back to the whole video: nothing to cut.
            job.set_step('render', status='done', seconds=0)
        if job:
            job.live = True

        if tonemap:
            if not still_current():
                return
            with job_step('tonemap', 'Tone mapped to SDR'):
                success = False
                if sdr_to_cut:
                    success = cut('sdr')
                    if success:
                        logger.info(f"SDR copy of {video_id} cut to the crop from its existing copy; no tone mapping needed")
                    else:
                        logger.warning(f"Could not cut the SDR copy of {video_id} from its existing copy; "
                                       f"tone mapping the crop instead")
                        steps_total += 1
                if success:
                    failure_reason = None
                elif cancelled():
                    success, failure_reason = False, 'cancelled'
                else:
                    step += 1
                    util.write_transcoding_status(data_path, step, steps_total, title, resolution='SDR', editor=True)
                    success, failure_reason = util.create_sdr_video(
                        source_path, sdr_path, tonemap, use_gpu, encoder_preference, data_path=data_path,
                        assume_pq=assume_pq, should_stop=should_stop,
                    )
                with app.app_context():
                    vi = current_info()
                    if not vi:
                        return
                    if success:
                        vi.has_sdr = True
                        vi.sdr_error = None
                        source_path = sdr_path
                    else:
                        # The transcodes are still made, from the HDR source, so the video
                        # keeps playing; the editor sees why there is no SDR copy.
                        vi.sdr_error = util.sdr_failure_message(failure_reason)
                        if failure_reason == 'cancelled':
                            logger.info(f"SDR copy of {video_id} cancelled")
                        else:
                            logger.error(f"SDR copy of {video_id} failed: {vi.sdr_error}")
                            failure['error'] = f'The new cut is live, but its SDR copy failed: {vi.sdr_error}'
                        if job and failure_reason == 'cancelled':
                            job.set_step('tonemap', status='cancelled')
                        elif job:
                            job.fail_step('tonemap', vi.sdr_error)
                    db.session.commit()

        # Regenerate the thumbnail, and the hover preview if there is one, from whichever file now plays
        if not still_current():
            return
        boomerang_path = derived_dir / "boomerang-preview.mp4"
        with job_step('poster', 'New poster and preview clip' if boomerang_path.exists() else 'New poster'):
            util.create_poster(source_path, derived_dir / "poster.jpg", int(source_duration * thumbnail_skip))
            if boomerang_path.exists():
                util.create_boomerang_preview(source_path, boomerang_path)

        if not heights_to_cut and not heights_to_make:
            return
        copies_label = f"Made {' and '.join(f'{h}p' for h in sorted(heights, reverse=True))} " \
                       f"cop{'ies' if len(heights) != 1 else 'y'}"
        with job_step('copies', copies_label):
            if heights_to_cut:
                if not still_current():
                    return
                cut_heights = [height for height in heights_to_cut if cut(f'{height}p')]
                # One that could not be cut is transcoded from the crop's SDR copy instead.
                uncut = [height for height in heights_to_cut if height not in cut_heights]
                heights_to_make += uncut
                steps_total += len(uncut)
                with app.app_context():
                    vi = current_info()
                    if not vi:
                        return
                    for height in cut_heights:
                        setattr(vi, f'has_{height}p', True)
                    db.session.commit()
                if cut_heights:
                    logger.info(f"Cut {', '.join(f'{h}p' for h in cut_heights)} of {video_id} to the crop "
                                f"from their existing copies; no transcoding needed")

            if not heights_to_make or not still_current() or cancelled():
                return
            heights_to_make.sort()
            # Every quality in one ffmpeg run that decodes the source once. A newer save
            # stops it within a few seconds, as it stopped the per-quality runs between steps.
            util.write_transcoding_status(data_path, step + 1, steps_total, title,
                                          resolution=', '.join(f'{height}p' for height in heights_to_make), editor=True)
            results = util.transcode_video_qualities(
                source_path, [(height, derived_dir / f"{video_id}-{height}p.mp4") for height in heights_to_make],
                use_gpu, encoder_preference, data_path=data_path, should_stop=should_stop,
            )
            with app.app_context():
                vi = current_info()
                if not vi:
                    return
                made = [height for height in heights_to_make if results[height][0]]
                for height in made:
                    setattr(vi, f'has_{height}p', True)
                if made:
                    db.session.commit()
                missed = [height for height in heights_to_make if height not in made]
                if missed and job and not cancelled():
                    job.set_step('copies', detail=f"{' and '.join(f'{h}p' for h in missed)} could not be made")

    if deferred:
        return run
    # Not restarted by gunicorn's max_requests while this runs (worker_hold.py).
    threading.Thread(target=worker_hold.held(run), daemon=True).start()
    return None


@api.route('/api/videos')
@login_required
def get_videos():
    sort = request.args.get('sort')
    # Check that the sort parameter is one of the allowed values
    allowed_sorts = [
        'updated_at desc',
        'updated_at asc',
        'video_info.title desc',
        'video_info.title asc',
        'views desc',
        'views asc'
    ]
    if sort not in allowed_sorts:
        return jsonify({"error": "Invalid sort parameter"}), 400

    own_uploads_only = home_feed_own_uploads_only(request.args.get('feed'))
    query = Video.query.join(VideoInfo).filter(*in_library(VideoInfo))
    if own_uploads_only:
        # Everything left is the requester's own, and you always see your own
        # private uploads (as on your profile), view_private or not.
        query = query.filter(Video.uploaded_by == current_user.id)
    elif not viewer_sees_private():
        query = query.filter(VideoInfo.private.is_(False))

    if "views" in sort:
        videos = query.all()
    else:
        videos = query.order_by(text(sort)).all()

    videos_json = _video_list_json(videos)
    if sort == "views asc":
        videos_json = sorted(videos_json, key=lambda d: d['view_count'])
    if sort == 'views desc':
        videos_json = sorted(videos_json, key=lambda d: d['view_count'], reverse=True)

    return jsonify({"videos": videos_json, "own_uploads_only": own_uploads_only})


def _video_list_json(videos):
    """Each video's json with its view count, tags and game, fetched for the list at once."""
    ids = [v.video_id for v in videos]
    views, tags, games = video_view_counts(ids), video_tags(ids), video_games(ids)
    result = []
    for v in videos:
        vjson = v.json()
        vjson["view_count"] = views.get(v.video_id, 0)
        vjson["tags"] = tags.get(v.video_id, [])
        vjson.update(games[v.video_id])
        if vjson.get("info", {}).get("has_password"):
            vjson["info"]["session_unlocked"] = access.session_unlocked(v.video_id)
        result.append(vjson)
    return result


@api.route('/api/video/random')
@login_required
def get_random_video():
    import random
    query = Video.query.join(VideoInfo).filter(*in_library(VideoInfo))
    if not viewer_sees_private():
        query = query.filter(VideoInfo.private.is_(False))
    row_count = query.count()
    if not row_count:
        return Response(status=404, response='No videos available.')
    random_video = query.offset(int(row_count * random.random())).first()
    current_app.logger.info(f"Fetched random video {random_video.video_id}: {random_video.info.title}")
    vjson = random_video.json()
    vjson["view_count"] = VideoView.count(random_video.video_id)
    return jsonify(vjson)


@api.route('/api/video/public/random')
@browse_login_required()
def get_random_public_video():
    import random
    query = Video.query.join(VideoInfo).filter(
        VideoInfo.private.is_(False), Video.available.is_(True), *in_library(VideoInfo))
    row_count = query.count()
    if not row_count:
        return Response(status=404, response='No videos available.')
    random_video = query.offset(int(row_count * random.random())).first()
    current_app.logger.info(f"Fetched public random video {random_video.video_id}: {random_video.info.title}")
    vjson = random_video.json()
    vjson["view_count"] = VideoView.count(random_video.video_id)
    return jsonify(vjson)


@api.route('/api/video/suggestions')
@browse_login_required(empty=[])
def get_video_suggestions():
    import random

    video_id = request.args.get('video_id')
    try:
        count = min(max(int(request.args.get('count', 5)), 1), 10)
    except (TypeError, ValueError):
        count = 5

    if not video_id:
        return Response(status=400, response='video_id is required.')

    current_video = Video.query.filter_by(video_id=video_id).first()
    if not current_video:
        return Response(status=404, response='Video not found.')

    authenticated = viewer_sees_private()

    def base_query():
        query = Video.query.join(VideoInfo).filter(
            Video.video_id != video_id,
            Video.available == True,
            *in_library(VideoInfo),
        )
        if not authenticated:
            query = query.filter(VideoInfo.private == False)
        return query

    seen = set()
    pool = []

    def with_unseen(query):
        if seen:
            return query.filter(Video.video_id.notin_(list(seen)))
        return query

    def add_candidates(videos, limit):
        added = 0
        for video in videos:
            if video.video_id in seen or added >= limit:
                continue
            seen.add(video.video_id)
            pool.append(video)
            added += 1

    game_link = VideoGameLink.query.filter_by(video_id=video_id).first()
    if game_link:
        same_game_ids = [
            link.video_id
            for link in VideoGameLink.query
            .filter(VideoGameLink.game_id == game_link.game_id, VideoGameLink.video_id != video_id)
            .all()
        ]
        if same_game_ids:
            candidates = (
                base_query()
                .filter(Video.video_id.in_(same_game_ids))
                .order_by(func.random())
                .limit(3)
                .all()
            )
            add_candidates(candidates, 3)
            seen.update(same_game_ids)

    tag_ids = [link.tag_id for link in VideoTagLink.query.filter_by(video_id=video_id).all()]
    if tag_ids and len(pool) < count:
        same_tag_ids = list(set(
            link.video_id
            for link in VideoTagLink.query
            .filter(VideoTagLink.tag_id.in_(tag_ids), VideoTagLink.video_id != video_id)
            .all()
        ))
        if same_tag_ids:
            candidates = (
                with_unseen(base_query())
                .filter(Video.video_id.in_(same_tag_ids))
                .order_by(func.random())
                .limit(3)
                .all()
            )
            add_candidates(candidates, 3)

    if current_video.source_folder and len(pool) < count:
        candidates = (
            with_unseen(base_query())
            .filter(Video.source_folder == current_video.source_folder)
            .order_by(func.random())
            .limit(2)
            .all()
        )
        add_candidates(candidates, 2)

    if current_video.recorded_at and len(pool) < count:
        window_start = current_video.recorded_at - timedelta(days=3)
        window_end = current_video.recorded_at + timedelta(days=3)
        candidates = (
            with_unseen(base_query())
            .filter(
                Video.recorded_at >= window_start,
                Video.recorded_at <= window_end,
            )
            .order_by(func.random())
            .limit(2)
            .all()
        )
        add_candidates(candidates, 2)

    if len(pool) < count:
        needed = count - len(pool)
        candidates = (
            with_unseen(base_query())
            .order_by(func.random())
            .limit(needed)
            .all()
        )
        add_candidates(candidates, needed)

    random.shuffle(pool)

    pool_ids = [video.video_id for video in pool]
    game_links_map = {
        link.video_id: link
        for link in VideoGameLink.query.filter(VideoGameLink.video_id.in_(pool_ids)).all()
    } if pool_ids else {}

    views = video_view_counts([video.video_id for video in pool[:count]])
    result = []
    for video in pool[:count]:
        video_json = video.json()
        video_json['view_count'] = views.get(video.video_id, 0)
        game_link = game_links_map.get(video.video_id)
        if game_link:
            video_json['game'] = game_link.game.json()
        result.append(video_json)

    return jsonify(result)


@api.route('/api/videos/public')
@browse_login_required()
def get_public_videos():
    sort = request.args.get('sort')

    # Check that the sort parameter is one of the allowed values
    allowed_sorts = [
        'updated_at desc',
        'updated_at asc',
        'video_info.title desc',
        'video_info.title asc',
        'views desc',
        'views asc'
    ]
    if sort not in allowed_sorts:
        return jsonify({"error": "Invalid sort parameter"}), 400

    query = Video.query.join(VideoInfo).filter(VideoInfo.private.is_(False), *in_library(VideoInfo))
    if "views" in sort:
        videos = query.all()
    else:
        videos = query.order_by(text(sort)).all()

    ids = [v.video_id for v in videos if v.available]
    views, tags, games = video_view_counts(ids), video_tags(ids), video_games(ids)
    videos_json = []
    for v in videos:
        vjson = v.json()
        if (not vjson["available"]):
            continue
        vjson["view_count"] = views.get(v.video_id, 0)
        vjson["tags"] = tags.get(v.video_id, [])
        vjson.update(games[v.video_id])
        if vjson.get("info", {}).get("has_password"):
            vjson["info"]["session_unlocked"] = access.session_unlocked(v.video_id)
        videos_json.append(vjson)

    if sort == "views asc":
        videos_json = sorted(videos_json, key=lambda d: d['view_count'])
    if sort == 'views desc':
        videos_json = sorted(videos_json, key=lambda d: d['view_count'], reverse=True)

    return jsonify({"videos": videos_json})


@api.route('/api/videos/dates')
@browse_login_required()
def get_video_dates():
    """Get all unique dates that have videos recorded on them"""

    query = db.session.query(func.date(Video.recorded_at)).join(VideoInfo).filter(
        Video.recorded_at.isnot(None),
        Video.available.is_(True),
        *in_library(VideoInfo),
    )

    if not viewer_sees_private():
        query = query.filter(VideoInfo.private.is_(False))

    dates = query.distinct().order_by(func.date(Video.recorded_at).desc()).all()
    return jsonify([str(d[0]) for d in dates if d[0]])


@api.route('/api/videos/by-date/<date>')
@browse_login_required()
def get_videos_by_date(date):
    """Get all videos recorded on a specific date (YYYY-MM-DD)"""

    try:
        target_date = datetime.strptime(date, '%Y-%m-%d').date()
    except ValueError:
        return jsonify({"error": "Invalid date format. Use YYYY-MM-DD"}), 400

    query = Video.query.join(VideoInfo).filter(
        func.date(Video.recorded_at) == target_date,
        Video.available.is_(True),
        *in_library(VideoInfo),
    )

    if not viewer_sees_private():
        query = query.filter(VideoInfo.private.is_(False))

    videos = query.order_by(Video.recorded_at.desc()).all()
    views = video_view_counts([v.video_id for v in videos])
    videos_json = [{"view_count": views.get(v.video_id, 0), **v.json()} for v in videos]
    return jsonify({"videos": videos_json, "date": date})


@api.route('/api/video/delete/<id>', methods=["DELETE"])
@require_perm(P.DELETE_OWN, P.DELETE_ANY)
def delete_video(id):
    video = Video.query.filter_by(video_id=id).first()
    if video and not current_user.can_modify(video, 'delete'):
        return Response(status=403, response='You can only delete your own uploads.')
    if not video:
        return Response(status=404, response=f"A video with id: {id}, does not exist.")
    return delete_response(video)


@api.route('/api/video/move/<id>', methods=['POST'])
@require_perm(P.EDIT_OWN, P.EDIT_ANY)
def move_video(id):
    _mv = Video.query.filter_by(video_id=id).first()
    if _mv and not current_user.can_modify(_mv, 'edit'):
        return Response(status=403, response='You can only move your own uploads.')
    video = Video.query.filter_by(video_id=id).first()
    if not video:
        return Response(status=404, response=f"A video with id: {id}, does not exist.")

    data = request.json
    target_folder = (data.get('folder') or '').strip()
    if not target_folder:
        return Response(status=400, response='A target folder must be provided.')

    paths = current_app.config['PATHS']
    video_path = paths['video']

    resolved = resolve_media_subfolder(video_path, target_folder)
    if not resolved:
        return Response(status=400, response=f"Folder '{target_folder}' is not inside the video directory.")
    target_folder_path, target_folder = resolved
    if not ensure_media_folder('video', target_folder_path, target_folder):
        return Response(status=400, response=f"Folder '{target_folder}' does not exist.")

    old_file_path = video_path / video.path
    filename = Path(video.path).name
    new_path = f"{target_folder}/{filename}" if target_folder else filename
    new_file_path = video_path / new_path

    if old_file_path.resolve() == new_file_path.resolve():
        return Response(status=400, response='Video is already in that folder.')

    if media_path_taken('video', video_path, new_path):
        return Response(status=409, response=f"A file named '{filename}' already exists in '{target_folder}'.")

    try:
        remote_storage.move_original(old_file_path, new_file_path, 'video', id)

        link_path = paths['processed'] / 'video_links' / f"{id}{video.extension}"
        if link_path.exists() or link_path.is_symlink():
            link_path.unlink()
        os.symlink(new_file_path.absolute(), link_path)

        video.path = new_path

        folder_rule = folder_rules.rule_for(FolderRule, new_path)
        if folder_rule:
            existing_link = VideoGameLink.query.filter_by(video_id=id).first()
            if existing_link:
                existing_link.game_id = folder_rule.game_id
            else:
                db.session.add(VideoGameLink(video_id=id, game_id=folder_rule.game_id, created_at=datetime.utcnow()))

        db.session.commit()

        logger.info(f"Moved video {id} from {old_file_path} to {new_file_path}")
        return Response(status=200)
    except Exception as e:
        db.session.rollback()
        logger.error(f"Error moving video {id}: {e}")
        return Response(status=500, response=str(e))


def _password_collections(video):
    """The password-protected collections whose own password opens this video
    too, as {uuid, title}, so its password setting can say who else gets in."""
    from .collection import password_opens_link
    links = (CollectionVideo.query
             .join(Collection, Collection.id == CollectionVideo.collection_id)
             .filter(CollectionVideo.video_id == video.video_id, Collection.access == 'password')
             .order_by(Collection.title)
             .all())
    return [{'uuid': link.collection.uuid, 'title': link.collection.title}
            for link in links if password_opens_link(link)]


# A field left out of a save, as against one set to None.
_UNSET = object()


def _save_crop_and_tonemap(video, video_info, paths, crop=_UNSET, tonemap=_UNSET, force_crop=False, job=None,
                           deferred=False, precut=None):
    """Save a crop ((start, end) seconds, None for the video's own start or end) and a
    tone map operator (None for none), either left out as _UNSET, and rebuild what they
    change. A crop replaces any edit the editor rendered; force_crop saves the crop
    even when it is the one the video already has, as when an edit is replaced by it.

    Returns the rebuild with deferred, for the caller to run, else None. precut is the
    crop's file, cut already, for the rebuild to put in place.
    """
    # A tone map change is persisted first, so a crop saved in the same request
    # rebuilds with it. Re-applying the operator the video already plays with
    # does nothing; re-applying one whose copy failed or is missing retries it.
    tonemap_changed = False
    if tonemap is not _UNSET:
        tonemap_changed = tonemap != video_info.tonemap_operator or (tonemap is not None and not video_info.has_sdr)
        # Removal is recorded as an explicit choice, so the automatic scan does
        # not put the default back.
        video_info.tonemap = tonemap or util.TONEMAP_OFF
        video_info.sdr_error = None
        db.session.commit()

    if crop is _UNSET and force_crop:
        crop = (video_info.start_time, video_info.end_time)
    if crop is not _UNSET:
        had_edit = bool(video_info.edit)
        start, end = crop
        old_crop = (video_info.start_time, video_info.end_time)
        video_info.start_time = start
        video_info.end_time = end
        # The crop file the rebuild replaces is the edit's render, if it had one.
        video_info.edit = None
        db.session.commit()
        # The tone-mapped copies of an edit can't be cut to a crop, nor played whole.
        keep_full = not tonemap_changed and not had_edit
        if start is None and end is None:
            # Clearing the crop — delete crop files and re-transcode from original
            return _clear_crop(video, video_info, paths, video_info.has_480p, video_info.has_720p,
                               video_info.has_1080p, keep_full=keep_full, old_crop=old_crop, job=job,
                               deferred=deferred)
        # Creating / replacing the crop
        return _apply_crop_async(video, video_info, start, end, paths, keep_full=keep_full, old_crop=old_crop,
                                 job=job, deferred=deferred, precut=precut)
    if tonemap_changed:
        return _rebuild_for_tonemap(video, video_info, paths, job=job, deferred=deferred)
    return None


@api.route('/api/video/details/<id>', methods=["GET", "PUT"])
def handle_video_details(id):
    if request.method == 'GET':
        # db lookup and get the details title/views/etc
        video = Video.query.filter_by(video_id=id).first()
        if video and video.info and not access.may_open(video.info):
            # Nothing of the video, its title included. Which of the two pages to show:
            # a link that has ended, or the video's own, which was never one to share.
            return jsonify({'message': 'This video opens only through a link from its owner.',
                            'reason': 'expired' if request.args.get('share') else 'links_only'}), 403
        if video:
            share = access.live_share(request.args.get('share'), id)
            if share is not None:
                access.remember_share(share)
            vjson = video.json()
            vjson["view_count"] = VideoView.count(video.video_id)
            derived_dir = Path(current_app.config["PROCESSED_DIRECTORY"], "derived", video.video_id)
            vjson["has_custom_poster"] = (derived_dir / "custom_poster.webp").exists()
            if vjson.get("info") is not None:
                # A saved crop or tone map is still being made: the editor keeps
                # following it until this goes false.
                vjson["info"]["rebuilding"] = util.video_rebuilding(video.video_id)
            if video.info and video.info.password_hash:
                vjson["info"]["session_unlocked"] = access.past_password(video.info)
            source = live_clips.source_json(video, current_user if current_user.is_authenticated else None)
            if source:
                vjson["clip_of"] = source
            if current_user.is_authenticated and current_user.can_modify(video, 'edit'):
                vjson["password_collections"] = _password_collections(video)
                vjson["can_edit"] = True
            return jsonify(vjson)
        else:
            return jsonify({
                'message': 'Video not found'
            }), 404
    if request.method == 'PUT':
        if not current_user.is_authenticated:
            return Response(response='You do not have access to this resource.', status=401)
        # GET stays public (link sharing); only the update path is permission-gated,
        # so the gate lives here rather than on the route decorator.
        video = Video.query.filter_by(video_id=id).first()
        if video and not current_user.can_modify(video, 'edit'):
            return Response(status=403, response='You can only edit your own uploads.')
        video_info = VideoInfo.query.filter_by(video_id=id).first()
        if video_info:
            # Handle recorded_at separately since it's on Video model, not VideoInfo
            data = request.json.copy()
            recorded_at = data.pop('recorded_at', None)

            # Handle password fields — must be popped before the generic update to
            # prevent direct hash manipulation and ensure the hash is always derived
            # from the plain-text password here in the server.
            new_password   = data.pop('password', _UNSET)
            remove_password = data.pop('remove_password', False)

            # Extract crop fields before the generic VideoInfo update so they don't
            # get written directly (we handle them via the crop pipeline below)
            new_start = data.pop('start_time', _UNSET)
            new_end   = data.pop('end_time',   _UNSET)

            # The tone map operator, or None to remove the SDR copy. Applied below,
            # through the same rebuild as a crop.
            new_tonemap = data.pop('tonemap', _UNSET)
            if new_tonemap is not _UNSET and new_tonemap is not None:
                if new_tonemap not in util.TONEMAP_OPERATORS:
                    return jsonify({'message': f'Unknown tone map operator: {new_tonemap}'}), 400
                if not video_info.is_hdr:
                    return jsonify({'message': 'Only HDR videos can be tone mapped'}), 400

            # Only these are the client's to set. The previous blanket update of
            # whatever remained in the body also reached video_id (which carries no
            # uniqueness constraint, so a row could be repointed at someone else's
            # video) and password_hash (writable as a raw string, side-stepping the
            # hashing directly below).
            editable = {
                field: data[field]
                for field in ('title', 'description', 'private', 'comments_off', 'chat_only')
                if field in data
            }
            if 'viewer_tracks' in data:
                try:
                    editable['viewer_tracks'] = audio_tracks.clean(data['viewer_tracks'], video_info)
                except ValueError as e:
                    return jsonify({'message': str(e)}), 400
            if 'comments_off' in editable:
                editable['comments_off'] = bool(editable['comments_off'])
            if 'chat_only' in editable:
                editable['chat_only'] = bool(editable['chat_only'])
            if 'private' in editable:
                editable['private'] = bool(editable['private'])
                if not editable['private'] and video_info.private and live_clips.must_stay_private(current_user, video):
                    return jsonify({'message': 'This is a clip from a private live room, so it stays private.'}), 409
                # Made private: it stops being listed in public collections too.
                if editable['private'] and video_info.private is False:
                    withhold_collection_links([id])
                if not editable['private']:
                    # On the feed anyone can open it.
                    editable['link_access'] = None
            if editable:
                db.session.query(VideoInfo).filter_by(video_id=id).update(editable)

            # Handle password changes
            generated_password = None
            if remove_password:
                video_info.password_hash = None
            elif new_password is not _UNSET:
                if new_password == '__autogenerate__':
                    plain = secrets.token_urlsafe(12)
                    generated_password = plain
                else:
                    plain = new_password
                video_info.password_hash = generate_password_hash(plain, method='pbkdf2:sha256')

            # Update Video.recorded_at if provided
            if recorded_at is not None:
                video = Video.query.filter_by(video_id=id).first()
                if video:
                    if recorded_at == '' or recorded_at is None:
                        video.recorded_at = None
                    else:
                        try:
                            # Strip any timezone suffix and store as naive local datetime.
                            # The frontend sends a naive local ISO string; treating it as
                            # UTC (via the old Z→+00:00 replacement) caused a timezone
                            # offset to be baked in on every save.
                            dt = datetime.fromisoformat(recorded_at.replace('Z', '+00:00'))
                            video.recorded_at = dt.replace(tzinfo=None)
                        except (ValueError, AttributeError):
                            video.recorded_at = None

            db.session.commit()
            if 'link_access' in editable:
                access.lock_poster(id, False)

            # Made public, or put in the library: the webhooks held back until then can go out.
            if editable.get('private') is False or editable.get('chat_only') is False:
                post_held_webhooks([id])

            crop = _UNSET
            if new_start is not _UNSET or new_end is not _UNSET:
                crop = (new_start if new_start is not _UNSET else video_info.start_time,
                        new_end if new_end is not _UNSET else video_info.end_time)
            if crop is not _UNSET or new_tonemap is not _UNSET:
                _save_crop_and_tonemap(Video.query.filter_by(video_id=id).first(), video_info,
                                       current_app.config['PATHS'], crop=crop, tonemap=new_tonemap)

            if generated_password is not None:
                return jsonify({"generated_password": generated_password}), 201
            return Response(status=201)
        else:
            return jsonify({
                'message': 'Video details not found'
            }), 404


def _derived_dir(video):
    """A video's derived directory, built from the id stored in the database rather
    than the one in the request, so a crafted id such as ../../x can't point it
    anywhere else on disk."""
    return Path(current_app.config["PROCESSED_DIRECTORY"], "derived", video.video_id)


def _editor_dir(video):
    """Where a video's editor files are kept (editor_files): the audio extracts, their
    peaks, the filmstrip and the tone-map frames of the original. All are cut from the
    uncut original, so they stay out of derived/, which nginx serves to anyone who may
    watch the video. Built from the id stored in the database, like _derived_dir."""
    return editor_files.editor_dir(current_app.config["PROCESSED_DIRECTORY"], video.video_id)


def _uncut_original_access(video_id):
    """The video when the current user may have its uncut original, else an error response.

    The uncut original still holds whatever the owner cropped out, so having it is an
    editing capability rather than a viewing one. This is the same check nginx makes on
    /_content/video-raw/ (nginx_video_auth_admin): signed in, with edit permission on
    this video. The media password doesn't open it.
    """
    if not current_user.is_authenticated:
        return None, Response(status=403)
    video, _, error = _editable_video(video_id)
    return video, error


@api.route('/api/video/poster', methods=['GET'])
def get_video_poster():
    # Only a video that exists has a poster to serve. Joining the raw id into the
    # path let ?id=../../x read a poster.jpg from anywhere the app could reach.
    video = Video.query.filter_by(video_id=request.args['id']).first()
    if not video or (video.info and not access.may_open(video.info)):
        return Response(status=404)
    video_id = video.video_id
    derived_dir = _derived_dir(video)
    custom_poster_path = derived_dir / "custom_poster.webp"
    jpg_poster_path = derived_dir / "poster.jpg"

    # A missing file is a 404, not a 500: the boomerang is only made for tagged
    # videos, and the poster doesn't exist until processing has finished.
    if request.args.get('animated'):
        for path, mimetype in ((derived_dir / "boomerang-preview.mp4", 'video/mp4'),
                               (derived_dir / "boomerang-preview.webm", 'video/webm')):
            if path.exists():
                return add_cache_headers(send_file(path, mimetype=mimetype), video_id)
        return Response(status=404)
    if custom_poster_path.exists():
        response = send_file(custom_poster_path, mimetype='image/webp')
        return add_poster_cache_headers(response, f'{video_id}-custom')
    if jpg_poster_path.exists():
        response = send_file(jpg_poster_path, mimetype='image/jpeg')
        return add_poster_cache_headers(response, f'{video_id}-generated')
    return Response(status=404)


# What ffmpeg may open a custom poster as: JPEG, PNG and WebP, still or animated. A playlist
# (HLS, DASH, ffconcat) sent as an image is none of these, so it is refused instead of
# followed to another video, whose frame would become the poster (as in GHSA-ccq4-hh84-9v79).
_POSTER_FORMATS = 'image2,jpeg_pipe,png_pipe,apng,webp_pipe,webp_anim'


def _poster_too_large():
    limit = upload_limits.image_limit_label()
    return make_response(jsonify({'message': 'That image is too large.' + (f' The largest is {limit}.' if limit else '')}), 413)


@api.route('/api/video/<video_id>/poster/custom', methods=['POST'])
@require_perm(P.EDIT_OWN, P.EDIT_ANY)
def upload_custom_poster(video_id):
    _v = Video.query.filter_by(video_id=video_id).first()
    if not _v:
        return jsonify({'message': 'Video not found'}), 404
    if not current_user.can_modify(_v, 'edit'):
        return Response(status=403, response='You can only edit your own uploads.')
    upload_body.at_most(upload_limits.max_image_bytes(), _poster_too_large)
    if 'file' not in request.files:
        return jsonify({'message': 'No file provided'}), 400
    file = request.files['file']
    if not file or file.filename == '':
        return jsonify({'message': 'No file selected'}), 400

    allowed_types = {'image/jpeg', 'image/png', 'image/webp'}
    if file.content_type not in allowed_types:
        return jsonify({'message': 'Invalid file type. Allowed: JPEG, PNG, WebP'}), 400

    derived_dir = _derived_dir(_v)
    if not derived_dir.exists():
        return jsonify({'message': 'Video derived directory not found'}), 404

    ext_map = {'image/jpeg': '.jpg', 'image/png': '.png', 'image/webp': '.webp'}
    suffix = ext_map.get(file.content_type, '.jpg')

    custom_poster_path = derived_dir / "custom_poster.webp"
    tmp_fd, tmp_path = tempfile.mkstemp(suffix=suffix)
    os.close(tmp_fd)
    # Stage the conversion inside derived_dir so a failed ffmpeg run can't leave a
    # corrupt custom_poster.webp behind, and so the swap is an atomic same-filesystem rename.
    out_fd, out_path = tempfile.mkstemp(suffix='.webp', dir=derived_dir)
    os.close(out_fd)
    try:
        file.save(tmp_path)
        # ffmpeg opens the whole picture too.
        if upload_limits.check_image(tmp_path):
            return _poster_too_large()
        # One frame only. The content type is the client's word, and ffmpeg decodes
        # whatever it is given, so without a limit a video or an animated image
        # was converted in full, in this request, into an animated poster.
        cmd = ['ffmpeg', '-y', '-format_whitelist', _POSTER_FORMATS, '-i', tmp_path, '-frames:v', '1', out_path]
        result = subprocess.run(cmd, capture_output=True, text=True)
        if result.returncode != 0:
            current_app.logger.error("ffmpeg failed for custom poster: %s", result.stderr)
            return jsonify({'message': 'Failed to process image'}), 500
        if not os.path.getsize(out_path):
            current_app.logger.error("ffmpeg produced an empty custom poster for %s", video_id)
            return jsonify({'message': 'Failed to process image'}), 500
        # mkstemp creates 0600; nginx serves this file directly and runs as its own user
        os.chmod(out_path, 0o644)
        os.replace(out_path, custom_poster_path)
    finally:
        os.unlink(tmp_path)
        if os.path.exists(out_path):
            os.unlink(out_path)

    return Response(status=200)


@api.route('/api/video/<video_id>/poster/custom', methods=['DELETE'])
@require_perm(P.EDIT_OWN, P.EDIT_ANY)
def delete_custom_poster(video_id):
    _v = Video.query.filter_by(video_id=video_id).first()
    if not _v:
        return jsonify({'message': 'Video not found'}), 404
    if not current_user.can_modify(_v, 'edit'):
        return Response(status=403, response='You can only edit your own uploads.')
    custom_poster_path = _derived_dir(_v) / "custom_poster.webp"
    if custom_poster_path.exists():
        custom_poster_path.unlink()
    return Response(status=200)


@api.route('/api/video/view', methods=['POST'])
def add_video_view():
    video_id = request.json['video_id']
    # A page left open can still report a view of a video deleted since.
    video = Video.query.filter_by(video_id=video_id).first()
    if video is None or (video.info and not access.may_open(video.info)):
        return Response(status=404)
    VideoView.add_view(video_id, get_viewer_ip())
    share = access.live_share(request.json.get('share'), video_id)
    if share is not None:
        ShareLink.query.filter_by(id=share.id).update(
            {'views': ShareLink.views + 1, 'last_viewed_at': datetime.utcnow()}, synchronize_session=False)
        db.session.commit()
    return Response(status=200)


@api.route('/api/video/<video_id>/views', methods=['GET'])
def get_video_views(video_id):
    views = VideoView.count(video_id)
    return str(views)


@api.route('/api/video/original')
def get_original_video():
    """Serves the original unmodified video file, bypassing any crop: Flask's counterpart
    to nginx's /_content/video-raw/, which the editor plays when Flask serves media."""
    video, error = _uncut_original_access(request.args.get('id'))
    if error:
        return error
    try:
        if not request.args.get('subid'):
            moved = remote_storage.video_redirect(video, None, download_name=_download_name())
            if moved:
                return moved
        video_path = get_video_path(video.video_id, request.args.get('subid'), quality=None)
        return send_file(video_path, mimetype='video/mp4', conditional=True)
    except Exception as e:
        logger.error(f"Error serving original video {video.video_id}: {e}")
        return Response(status=404)


@api.route('/api/video/audio')
def get_video_audio():
    """
    Serves a tiny mono MP3 extract of the original video, used by the waveform editor.
    The extract is created on first request and cached at editor/{id}/{id}-audio.mp3.
    Much smaller than the full video, so WaveSurfer loads and decodes it much faster.
    It is cut from the uncut original, so it carries the audio of anything the owner
    cropped out, and asks for the same edit permission as the original itself.
    """
    video_id = request.args.get('id')
    if not video_id:
        return Response(status=400)
    video, error = _uncut_original_access(video_id)
    if error:
        return error
    # ?track=n: that audio track alone, for the editor's lane of each track.
    track = request.args.get('track')
    if track is not None:
        if not track.isdigit() or int(track) >= max(len(video.info.audio_streams), 1):
            return Response(status=404)
        track = int(track)
    try:
        audio_path = _audio_extract(video, track)
        if audio_path is None:
            return Response(status=500)
        return send_file(audio_path, mimetype='audio/mpeg', conditional=True)
    except Exception as e:
        logger.error(f"Error serving audio extract for {video_id}: {e}")
        return Response(status=404)


@api.route('/api/video/<video_id>/audio-track/<int:track>', methods=['POST'])
def ask_audio_track(video_id, track):
    """{quality}: where this quality's copy with another audio track stands (audio_tracks),
    making it if it isn't there: {state, name}. The player asks until it is ready."""
    video = Video.query.filter_by(video_id=video_id).first()
    if video is None or video.info is None:
        return jsonify({'message': 'Video not found'}), 404
    if not access.may_watch(video.video_id):
        return jsonify({'message': 'Password required'}), 403
    state = audio_tracks.ask(video, track, (request.get_json(silent=True) or {}).get('quality', 'source'))
    if state is None:
        return jsonify({'message': 'This track isn’t offered.'}), 404
    return jsonify(state)


@api.route('/api/video/<video_id>/audio-track/<name>', methods=['GET'])
def get_audio_track(video_id, name):
    """The copy itself. nginx serves it instead where there is one."""
    path = _audio_track_file(video_id, name)
    return _stream_video_file(path) if path else Response(status=404)


@api.route('/api/video/nginx-auth-track')
def nginx_audio_track_auth():
    """nginx's question before it serves /_content/audio-track/<id>/<name>."""
    return ('', 200) if _audio_track_file(request.headers.get('X-Fireshare-Video-Id'),
                                          request.headers.get('X-Fireshare-Track')) else ('', 403)


def _audio_track_file(video_id, name):
    video = Video.query.filter_by(video_id=video_id).first() if video_id else None
    if video is None or video.info is None or not access.may_watch(video.video_id):
        return None
    return audio_tracks.current_path(video, name)


def _audio_extract(video, track=None):
    """The path of the video's audio extract (one track's, by its number among the audio
    tracks, else the one it plays), made first if there is none yet; None when ffmpeg
    could not make it. Kept with the video's editor files, never in derived/: it holds
    the sound of whatever was cut out or muted."""
    editor_dir = _editor_dir(video)
    audio_path = editor_dir / (f'{video.video_id}-audio.mp3' if track is None
                               else f'{video.video_id}-audio-{track}.mp3')
    if not audio_path.exists():
        video_path = get_video_path(video.video_id, subid=None, quality=None)
        # ffmpeg reads the audio track straight from the bucket when the original is there.
        video_path = remote_storage.media_source(
            _original_path(video), 'video', video.video_id, 'original') \
            if not Path(video_path).exists() else video_path
        editor_dir.mkdir(parents=True, exist_ok=True)
        if not util.create_audio_extract(video_path, audio_path, track=track):
            return None
    return audio_path


# Wrong video passwords, limited as a collection's are: each address gets a few tries
# per video and a ceiling across all of them. Counted apart from the other throttles,
# so a mistyped video password can't lock anyone out of signing in.
_UNLOCK_MAX_PER_VIDEO = 10
_UNLOCK_MAX_PER_ADDRESS = 30

_unlock_throttle = FailureThrottle('video_password')


def _unlock_limits(ip, video_id):
    return ((f'ip:{ip}', _UNLOCK_MAX_PER_ADDRESS), (f'video:{ip}|{video_id}', _UNLOCK_MAX_PER_VIDEO))


@api.route('/api/video/<video_id>/unlock', methods=['POST'])
@json_body
def unlock_video(video_id):
    video_info = VideoInfo.query.filter_by(video_id=video_id).first()
    if not video_info or not video_info.password_hash:
        return jsonify({"error": "Video is not password protected"}), 400

    # The hash check is skipped while blocked, so a blocked caller learns nothing
    # from the right password and costs no pbkdf2 work.
    limits = _unlock_limits(get_client_ip(), video_id)
    wait = _unlock_throttle.retry_after(limits)
    if wait:
        response = jsonify({"error": "Too many attempts. Try again in a few minutes."})
        response.headers['Retry-After'] = str(wait)
        return response, 429

    submitted = request.json_body.get('password')
    if not isinstance(submitted, str) or not check_password_hash(video_info.password_hash, submitted):
        _unlock_throttle.record_failure(limits)
        return jsonify({"error": "Incorrect password"}), 403
    access.remember_unlock(video_id)
    return jsonify({"unlocked": True})


@api.route('/api/video/nginx-auth-admin')
def nginx_video_auth_admin():
    """Internal endpoint called by nginx auth_request to gate the raw (uncropped) video path.

    /_content/video-raw/ serves the full uncut original, which only the crop
    editor asks for, so this is an editing capability rather than a viewing one.
    The id is resolved from the URI so the answer can honour ownership: a user
    with edit_own gets the raw file for their own uploads and nothing else.
    """
    if not current_user.is_authenticated:
        return '', 403

    video_id = request.headers.get('X-Fireshare-Video-Id')
    if not video_id or not _VIDEO_ID_RE.match(video_id):
        video_id = _video_id_from_original_uri(request.headers.get('X-Original-URI', ''))

    if not video_id:
        # An unresolvable id means the gate cannot do its job, so it must not
        # let the request through — same stance as nginx_video_auth below.
        logger.warning(
            "nginx-auth-admin could not resolve a video id for "
            f"{request.headers.get('X-Original-URI', '')!r}; denying request"
        )
        return '', 403

    video = Video.query.filter_by(video_id=video_id).first()
    if not video:
        return '', 403
    if not current_user.can_modify(video, 'edit'):
        return '', 403
    return '', 200


_VIDEO_ID_RE = re.compile(r'^[\w-]+$')
_CONTENT_VIDEO_RE = re.compile(r'^/_content/video/([\w-]+)\.[a-z0-9]+', re.IGNORECASE)
_CONTENT_VIDEO_RAW_RE = re.compile(r'^/_content/video-raw/([\w-]+)\.[a-z0-9]+', re.IGNORECASE)
_CONTENT_DERIVED_RE = re.compile(r'^/_content/derived/([\w-]+)/', re.IGNORECASE)


def _video_id_from_original_uri(original_uri):
    """
    Resolve the video id from nginx's X-Original-URI.

    nginx matches its location blocks against the decoded, normalized URI but forwards the
    raw one in $request_uri, so the URI seen here has to be decoded and normalized the same
    way before it is parsed — otherwise a request like /_content/vide%6F/<id>.mp4 routes to
    the file on the nginx side while failing to resolve an id on this side.
    """
    path = unquote(original_uri.split('?', 1)[0])
    if not path.startswith('/'):
        return None
    path = posixpath.normpath(path)
    # normpath drops a meaningful trailing slash, which the derived pattern relies on
    if original_uri.split('?', 1)[0].endswith('/') and not path.endswith('/'):
        path += '/'
    for pattern in (_CONTENT_VIDEO_RE, _CONTENT_VIDEO_RAW_RE, _CONTENT_DERIVED_RE):
        m = pattern.match(path)
        if m:
            return m.group(1)
    return None


def _share_in_uri(original_uri):
    """The share link's token in the address of a file, as share cards give it."""
    return (parse_qs(original_uri.partition('?')[2]).get('share') or [None])[0]


@api.route('/api/video/nginx-auth')
def nginx_video_auth():
    """
    Internal endpoint called by nginx auth_request to gate password-protected video files.

    Prefers the id nginx already captured from its own location regex (X-Fireshare-Video-Id),
    which is the same value it uses to pick the file, so the two cannot disagree. Falls back
    to parsing the URI, and refuses the request if no id can be resolved — an unresolvable id
    means the gate cannot do its job, so it must not let the request through.
    """
    video_id = request.headers.get('X-Fireshare-Video-Id')
    if not video_id or not _VIDEO_ID_RE.match(video_id):
        video_id = _video_id_from_original_uri(request.headers.get('X-Original-URI', ''))
    if not video_id:
        logger.warning(
            f"nginx-auth could not resolve a video id for "
            f"{request.headers.get('X-Original-URI', '')!r}; denying request"
        )
        return '', 403
    return ('', 200) if access.may_watch(video_id, _share_in_uri(request.headers.get('X-Original-URI', ''))) else ('', 403)


_REMOTE_PLAY_RE = re.compile(r'^/_content/video/([\w-]+)\.[a-z0-9]+$', re.IGNORECASE)
_REMOTE_RAW_RE = re.compile(r'^/_content/video-raw/([\w-]+)\.[a-z0-9]+$', re.IGNORECASE)
_REMOTE_DERIVED_RE = re.compile(r'^/_content/derived/([\w-]+)/([\w-]+)-(cropped|sdr|480p|720p|1080p)\.mp4$')


@api.route('/api/video/remote-content')
def remote_video_content():
    """Where nginx sends a /_content/ video request when the file is not on local
    disk, because it was moved to the S3 bucket. Answers with a redirect to the
    bucket, or 404.

    nginx has already run its own access check by the time it falls back here.
    This route checks again from the URI alone and never trusts a header naming
    the video, because it can also be reached directly under /api/.
    """
    original_uri = request.headers.get('X-Original-URI', '')
    raw_path, _, query = original_uri.partition('?')
    path = posixpath.normpath(unquote(raw_path)) if raw_path.startswith('/') else ''
    download = (parse_qs(query).get('download') or [''])[0].strip()[:255] or None

    m = _REMOTE_RAW_RE.match(path)
    if m:
        video, error = _uncut_original_access(m.group(1))
        if error:
            return error
        moved = remote_storage.video_redirect(video, None, download_name=download)
        return moved or Response(status=404)

    m = _REMOTE_PLAY_RE.match(path)
    if m:
        video_id, quality, fallback = m.group(1), 'cropped', True
    else:
        m = _REMOTE_DERIVED_RE.match(path)
        if not m or m.group(1) != m.group(2):
            return Response(status=404)
        video_id, quality, fallback = m.group(1), m.group(3), False
    if not access.may_watch(video_id):
        return Response(status=403)
    video = Video.query.filter_by(video_id=video_id).first()
    moved = remote_storage.video_redirect(video, quality, fallback=fallback, download_name=download)
    return moved or Response(status=404)


# The qualities the player can ask /api/video for. Anything else, including no quality,
# gets the crop when there is one and the original when there is not, as nginx's
# /_content/video/ does. The uncut original of a cropped video is /api/video/original.
_PLAYER_QUALITIES = ('480p', '720p', '1080p', 'sdr', 'cropped')


@api.route('/api/video')
def get_video():
    video_id = request.args.get('id')
    subid = request.args.get('subid')
    quality = request.args.get('quality')
    if quality not in _PLAYER_QUALITIES:
        quality = 'cropped'
    if not access.may_watch(video_id):
        return Response(status=403, response="Password required")
    if not subid:
        moved = remote_storage.video_redirect(Video.query.filter_by(video_id=video_id).first(), quality,
                                              download_name=_download_name())
        if moved:
            return moved
    video_path = get_video_path(video_id, subid, quality)
    return _stream_video_file(video_path)


@api.route('/api/videos/corrupt', methods=["GET"])
@require_perm(P.MANAGE_LIBRARY)
def get_corrupt_videos():
    """Get a list of all videos marked as corrupt"""
    from fireshare.cli import get_all_corrupt_videos

    corrupt_video_ids = get_all_corrupt_videos()

    # Get video details for all corrupt videos in a single query
    video_info_map = {}
    if corrupt_video_ids:
        video_infos = VideoInfo.query.filter(VideoInfo.video_id.in_(corrupt_video_ids)).all()
        video_info_map = {vi.video_id: vi for vi in video_infos}

    corrupt_videos = []
    for video_id in corrupt_video_ids:
        vi = video_info_map.get(video_id)
        if vi:
            corrupt_videos.append({
                'video_id': video_id,
                'title': vi.title,
                'path': vi.video.path if vi.video else None
            })
        else:
            # Video may have been deleted but still in corrupt list
            corrupt_videos.append({
                'video_id': video_id,
                'title': None,
                'path': None
            })
    return jsonify(corrupt_videos)


@api.route('/api/videos/<video_id>/corrupt', methods=["DELETE"])
@require_perm(P.MANAGE_LIBRARY)
def clear_corrupt_status(video_id):
    """Clear the corrupt status for a specific video so it can be retried"""
    from fireshare.cli import clear_video_corrupt, is_video_corrupt

    if not is_video_corrupt(video_id):
        return Response(status=400, response="Video is not marked as corrupt")

    clear_video_corrupt(video_id)
    return Response(status=204)


@api.route('/api/videos/corrupt/clear-all', methods=["DELETE"])
@require_perm(P.MANAGE_LIBRARY)
def clear_all_corrupt_status():
    """Clear the corrupt status for all videos so they can be retried"""
    from fireshare.cli import clear_all_corrupt_videos

    count = clear_all_corrupt_videos()
    return jsonify({'cleared': count})


# ---------------------------------------------------------------------------
# HDR tone mapping: what the server can do, and the compare previews
# ---------------------------------------------------------------------------

# Tiles are sized to be read on a large screen; the zoom crop is shown at native pixels.
_PREVIEW_WIDTH = 1920
_PREVIEW_ZOOM = (1280, 720)

# One render per (video, time, operator) at a time: the compare modal asks for every
# tile of a frame at once, and a second open must wait for the first rather than render
# the same frame again.
_preview_locks = {}
_preview_locks_guard = threading.Lock()


def _preview_lock(key):
    with _preview_locks_guard:
        lock = _preview_locks.get(key)
        if lock is None:
            lock = _preview_locks[key] = threading.Lock()
        return lock


def _editable_video(video_id):
    """The video and its info when the current user may edit it, else an error response."""
    video = Video.query.filter_by(video_id=video_id).first()
    if not video or not video.info:
        return None, None, (jsonify({'message': 'Video not found'}), 404)
    if not current_user.can_modify(video, 'edit'):
        return None, None, Response(status=403, response='You can only edit your own uploads.')
    return video, video.info, None


@api.route('/api/video/tonemap/capabilities', methods=['GET'])
@login_required
def tonemap_capabilities():
    """Which tone map operators this server's ffmpeg can run, and what `auto` picks."""
    return jsonify(util.tonemap_capabilities())


@api.route('/api/video/<video_id>/crop/tonemap', methods=['GET'])
@require_perm(P.EDIT_OWN, P.EDIT_ANY)
def crop_tonemap(video_id):
    """Whether saving the crop in start_time and end_time (seconds; left out for the
    video's own start or end) would tone map the video, for the editor to ask before it
    saves. See _crop_tonemap for the answer."""
    video, video_info, error = _editable_video(video_id)
    if error:
        return error
    try:
        new_crop = tuple(float(request.args[key]) if request.args.get(key) not in (None, '') else None
                         for key in ('start_time', 'end_time'))
    except ValueError:
        return jsonify({'message': 'start_time and end_time must be numbers'}), 400
    return jsonify(_crop_tonemap(video, video_info, new_crop, current_app.config['PATHS']))


@api.route('/api/video/<video_id>/tonemap/frames', methods=['GET'])
@require_perm(P.EDIT_OWN, P.EDIT_ANY)
def tonemap_frames(video_id):
    """Random timestamps to compare operators on, spread over the video and clear of
    its first and last few seconds, where captures tend to be menus or fades."""
    video, video_info, error = _editable_video(video_id)
    if error:
        return error
    try:
        count = max(1, min(int(request.args.get('count', 3)), 6))
    except ValueError:
        return jsonify({'message': 'count must be a number'}), 400
    duration = video_info._cropped_duration() or 0
    if duration <= 0:
        return jsonify({'message': 'The video has no known duration'}), 400
    low, high = duration * 0.05, duration * 0.95
    step = (high - low) / count
    frames = sorted(round(low + step * i + random.random() * step, 1) for i in range(count))
    return jsonify({'frames': frames, 'duration': duration})


@api.route('/api/video/<video_id>/tonemap/preview', methods=['GET'])
@require_perm(P.EDIT_OWN, P.EDIT_ANY)
def tonemap_preview(video_id):
    """One frame of the video at ?t= seconds through ?op= (an operator, or `as_stored`),
    as WebP: scaled to 1920 wide for the compare tile, or a 1280x720 native-pixel
    centre crop with ?zoom=1.
    Rendered on first request and kept under the video's derived directory.

    ?source=original takes the frame from the uncut original, at its own seconds, for
    the editor, which plays the original whatever the video's crop or edit. Those
    frames are kept with the video's editor files instead."""
    video, video_info, error = _editable_video(video_id)
    if error:
        return error
    from_original = request.args.get('source') == 'original'
    operator = request.args.get('op') or 'as_stored'
    if operator != 'as_stored' and operator not in util.TONEMAP_OPERATORS:
        return jsonify({'message': f'Unknown tone map operator: {operator}'}), 400
    try:
        seconds = float(request.args.get('t', ''))
    except ValueError:
        return jsonify({'message': 't must be a number of seconds'}), 400
    duration = (video_info.duration if from_original else video_info._cropped_duration()) or 0
    if seconds < 0 or (duration and seconds > duration):
        return jsonify({'message': 't is outside the video'}), 400

    paths = current_app.config['PATHS']
    derived_dir = paths["processed"] / "derived" / video.video_id
    cropped_path = derived_dir / f"{video.video_id}-cropped.mp4"
    use_crop = video_info.has_crop and not from_original
    source_path = cropped_path if use_crop and cropped_path.exists() else \
        paths["processed"] / "video_links" / f"{video.video_id}{video.extension}"
    if not source_path.exists():
        # A frame read from the copy in the S3 bucket, when the files were moved there.
        if use_crop:
            source_path = remote_storage.media_source(cropped_path, 'video', video_id, cropped_path.name)
        if not isinstance(source_path, str):
            source_path = remote_storage.media_source(source_path, 'video', video_id, 'original')
    if not isinstance(source_path, str) and not source_path.exists():
        return jsonify({'message': 'The video file is missing'}), 404

    assume_pq = util.stream_needs_pq_assumed(video_info.vcodec)
    key = (video.video_id, round(seconds, 1), operator, from_original)
    with _preview_lock(key):
        # The original's frames are kept apart: a new crop clears the crop's, and the
        # same second of each is a different frame. They show what was cut out, so
        # they go with the editor's files, which viewers are never served.
        rendered = util.render_tonemap_preview(
            source_path, seconds, None if operator == 'as_stored' else operator,
            _editor_dir(video) / "tonemap-preview" if from_original else derived_dir / "tonemap-preview",
            width=_PREVIEW_WIDTH, zoom=_PREVIEW_ZOOM, assume_pq=assume_pq,
        )
    with _preview_locks_guard:
        # Rendered once, the file serves every later request, so the lock can go.
        lock = _preview_locks.get(key)
        if lock is not None and not lock.locked():
            _preview_locks.pop(key, None)
    if not rendered:
        return jsonify({'message': f'ffmpeg could not render the {operator} preview; see the server log'}), 500
    tile, zoom = rendered
    response = send_file(zoom if request.args.get('zoom') == '1' else tile, mimetype='image/webp')
    response.headers['Cache-Control'] = 'private, max-age=3600'
    return response
