"""The video editor's routes: what it opens with, its renders, and the strips of
frames and sound its timeline is drawn from.

A render is queued as an edit_render job and runs in a thread of the web process,
one at a time across the server (edit_render.QUEUE_LOCK). An edit a plain crop can
express goes through the crop rebuild in api.video, as a crop saved anywhere else
does. Anything else is rendered here first, into a file beside the video's derived
files, while viewers keep watching the current version; only a finished render
replaces the crop file, and the same rebuild then tone maps it and makes its copies.
"""
import json
import os
import subprocess as sp
import threading
from datetime import datetime, timedelta

from flask import current_app, jsonify, request, send_file
from flask_login import current_user

from .. import db, logger, util, remote_storage, video_edit, edit_render, worker_hold
from .. import permissions as P
from ..models import EditRender, Video
from . import api
from .decorators import require_perm
from .video import (
    _UNSET,
    _audio_extract,
    _editable_video,
    _editor_dir,
    _rebuild_derived_async,
    _reset_derived_videos,
    _save_crop_and_tonemap,
    _thumbnail_skip,
    _transcoding_settings,
    _wanted_heights,
)

# Finished renders stay in the tray this long, unless dismissed sooner.
_TRAY_HOURS = 24

# Bars in a waveform the timeline draws: enough for a wide screen at its widest zoom
# is left to the client, which takes the loudest of the bars under each pixel.
_PEAK_BARS = 3000

# Frames in the timeline's filmstrip, and the size of each.
_FILMSTRIP_FRAMES = 40
_FILMSTRIP_SIZE = (160, 90)

# Estimates before any render has been measured, as megapixels a second times the
# realtime multiple: an 8-bit H.264 render of a 1080p (2.1 MP) video on a GPU runs
# at about 12x, on a CPU at about 3x; a 10-bit HEVC render is slower.
_DEFAULT_SPEEDS = {
    ('gpu', False): 25.0, ('cpu', False): 6.0,
    ('gpu', True): 18.0, ('cpu', True): 1.5,
}


def _snapshot(info):
    """What a render was planned against. A render that finds the video changed some
    other way by the time it runs leaves it alone."""
    return info.start_time, info.end_time, info.tonemap_operator, info.edit


def _use_gpu(encoder):
    if encoder == 'cpu':
        return False
    if encoder == 'gpu':
        return True
    return bool(current_app.config.get('TRANSCODE_GPU', False))


def _audio_tracks(info):
    streams = info.audio_streams
    picked = util.default_stream_indexes(json.loads(info.info) if info.info else None)
    default_index = picked[1] if picked else None
    tracks = []
    for number, stream in enumerate(streams):
        try:
            bitrate = int(stream.get('bit_rate')) if stream.get('bit_rate') else None
        except ValueError:
            bitrate = None
        tracks.append({
            'index': number,
            'name': video_edit.track_label(stream, number),
            'channels': stream.get('channels'),
            'layout': stream.get('channel_layout'),
            'codec': stream.get('codec_name'),
            'bitrate': bitrate,
            'default': stream.get('index') == default_index,
        })
    if tracks and not any(t['default'] for t in tracks):
        tracks[0]['default'] = True
    return tracks


def _speeds():
    """How fast this server has rendered, tone mapped and copied, in megapixel-seconds of
    video per second, from the last renders that measured it; for the confirm dialog's
    estimate. None where nothing has been measured yet."""
    measured = {'render': [], 'tonemap': [], 'copies': []}
    for job in (EditRender.query.filter_by(status='done').order_by(EditRender.id.desc()).limit(10).all()):
        summary = json.loads(job.summary) if job.summary else {}
        length = (summary.get('after') or {}).get('duration')
        video = Video.query.filter_by(video_id=job.video_id).first()
        if not length or not video or not video.info or not video.info.width:
            continue
        megapixels = video.info.width * video.info.height / 1e6
        for s in json.loads(job.steps) if job.steps else []:
            if s['key'] in measured and s['status'] == 'done' and s.get('seconds'):
                measured[s['key']].append(length * megapixels / max(s['seconds'], 0.1))
    return {key: (sorted(values)[len(values) // 2] if values else None) for key, values in measured.items()}


def _job_or_404(job_id):
    job = db.session.get(EditRender, job_id)
    if not job:
        return None, (jsonify({'message': 'Render not found'}), 404)
    video = Video.query.filter_by(video_id=job.video_id).first()
    mine = job.user_id == current_user.id
    if not mine and not (video and current_user.can_modify(video, 'edit')):
        return None, (jsonify({'message': 'Render not found'}), 404)
    return job, None


@api.route('/api/video/<video_id>/editor', methods=['GET'])
@require_perm(P.EDIT_OWN, P.EDIT_ANY)
def editor_state(video_id):
    """Everything the editor opens with: the edit the video has (its crop, as an edit,
    when it has no other), its audio tracks, the server's encoder and speeds, and the
    latest render of it."""
    video, info, error = _editable_video(video_id)
    if error:
        return error
    edit_render.reap(current_app)
    edit = info.edit_spec or video_edit.from_crop(info.start_time, info.end_time, info.duration)
    latest = (EditRender.query.filter_by(video_id=video.video_id, dismissed=False)
              .order_by(EditRender.id.desc()).first())
    speeds = _speeds()
    hdr = bool(info.is_hdr)
    gpu = _use_gpu('auto')
    default_render = _DEFAULT_SPEEDS[('gpu' if gpu else 'cpu', hdr)]
    return jsonify({
        'edit': edit,
        'source': _source_facts(video, info),
        'has_edit': bool(info.edit) or info.start_time is not None or info.end_time is not None,
        'audio_tracks': _audio_tracks(info),
        'transitions': list(video_edit.TRANSITIONS),
        'limits': {
            'max_segments': video_edit.MAX_SEGMENTS, 'min_segment': video_edit.MIN_SEGMENT,
            'min_transition': video_edit.MIN_TRANSITION, 'max_transition': video_edit.MAX_TRANSITION,
            'min_db': video_edit.MIN_DB, 'max_db': video_edit.MAX_DB,
        },
        'gpu': gpu,
        'encoder_name': video_edit.render_encoders(hdr, gpu)[0]['video_codec'],
        'speeds': {
            'render': speeds['render'] or default_render,
            'tonemap': speeds['tonemap'] or default_render * 0.8,
            'copies': speeds['copies'] or default_render * 1.5,
        },
        'heights': _wanted_heights(info, current_app.config['PATHS'], info.has_480p, info.has_720p, info.has_1080p),
        'queue': EditRender.query.filter(EditRender.status.in_(EditRender.ACTIVE)).count(),
        'render': edit_render.to_json(latest, current_app, with_log=True) if latest else None,
    })


def _source_facts(video, info):
    """The original as the editor's header and timeline describe it."""
    stream = info.vcodec or {}
    rate = _rate_value(video_edit.source_rate(stream))
    pix_fmt = stream.get('pix_fmt') or ''
    try:
        size = (current_app.config['PATHS']['video'] / video.path).stat().st_size
    except OSError:
        size = None
    processed = current_app.config['PATHS']['processed']
    derived = processed / 'derived' / video.video_id
    copies = [derived / f'{video.video_id}-{q}.mp4' for q, flag in
              (('cropped', info.has_crop), ('sdr', info.has_sdr), ('480p', info.has_480p), ('720p', info.has_720p),
               ('1080p', info.has_1080p)) if flag]
    original = processed / 'video_links' / f'{video.video_id}{video.extension}'
    return {
        'duration': info.duration or 0,
        'width': info.width,
        'height': info.height,
        'fps': round(rate, 3) if rate else None,
        'codec': stream.get('codec_name'),
        'bit_depth': 10 if '10' in pix_fmt else (12 if '12' in pix_fmt else 8),
        'is_hdr': bool(info.is_hdr),
        'hdr_format': info.hdr_format,
        'size': size,
        'has_crop': bool(info.has_crop),
        # A file moved to the S3 bucket is played from there, another origin, whose
        # sound the browser keeps from the page's audio graph (editor previewEngine).
        'remote': not original.exists() or any(not path.exists() for path in copies),
    }


def _plan(video, info, spec, tonemap):
    """What a render of spec with tonemap would change: (edit_changes, tonemap_changes,
    steps). tonemap is an operator, None, or _UNSET to leave it."""
    duration = info.duration
    complex_edit = spec is not None and not video_edit.is_crop(spec)
    if complex_edit:
        edit_changes = video_edit.dump(spec) != (video_edit.dump(info.edit_spec) if info.edit_spec else None) \
            or not info.has_crop
        crop = None
    else:
        crop = (None, None) if spec is None else video_edit.crop_times(spec, duration)
        edit_changes = bool(info.edit) or crop != (info.start_time, info.end_time)
    tonemap_changes = tonemap is not _UNSET and info.is_hdr and (
        tonemap != info.tonemap_operator or (tonemap is not None and not info.has_sdr))
    final_tonemap = tonemap if tonemap is not _UNSET and info.is_hdr else info.tonemap_operator

    steps = [edit_render.step('check', 'Checked the original')]
    if complex_edit:
        steps.append(edit_render.step('render', video_edit.describe(spec)))
    elif edit_changes:
        steps.append(edit_render.step('render', 'Back to the whole video' if crop == (None, None) else 'Cut the clip'))
    if info.is_hdr and final_tonemap and (edit_changes or tonemap_changes):
        steps.append(edit_render.step('tonemap', 'Tone mapped to SDR'))
    steps.append(edit_render.step('poster', 'New poster'))
    heights = _wanted_heights(info, current_app.config['PATHS'], info.has_480p, info.has_720p, info.has_1080p)
    if heights:
        steps.append(edit_render.step('copies', f"Made {' and '.join(f'{h}p' for h in sorted(heights, reverse=True))} "
                                                f"cop{'ies' if len(heights) != 1 else 'y'}"))
    return edit_changes, bool(tonemap_changes), crop, final_tonemap, steps


def _start(video, info, spec, tonemap, encoder, details_saved=False):
    """Queue a render of spec (None for the whole video) with tonemap and start its
    thread. Returns the job, or None when it would change nothing."""
    edit_changes, tonemap_changes, crop, final_tonemap, steps = _plan(video, info, spec, tonemap)
    if not edit_changes and not tonemap_changes:
        return None
    job = edit_render.create(video.video_id, current_user.id, video_edit.dump(spec) if spec else None,
                             final_tonemap, encoder, steps, details_saved=details_saved)
    app = current_app._get_current_object()
    args = (app, job.id, video.video_id, spec, crop, tonemap, edit_changes, _snapshot(info), encoder)
    # The job's thread lives in this worker, and the editor asks this server about it
    # every second: held, so those requests can't bring on the worker's max_requests
    # restart and end the render with it (worker_hold.py).
    threading.Thread(target=worker_hold.held(_run_job), args=args, daemon=True).start()
    return job


def _parse(info, body):
    """The edit, tone map and encoder in a render request, or an error response."""
    raw = body.get('edit')
    try:
        spec = None if raw is None else video_edit.normalize(raw, info.duration, len(info.audio_streams))
    except video_edit.EditError as ex:
        return None, None, None, (jsonify({'message': str(ex)}), 400)
    tonemap = _UNSET
    if 'tonemap' in body and info.is_hdr:
        tonemap = body['tonemap']
        if tonemap is not None and tonemap not in util.TONEMAP_OPERATORS:
            return None, None, None, (jsonify({'message': f'Unknown tone map operator: {tonemap}'}), 400)
    encoder = body.get('encoder') or 'auto'
    if encoder not in ('auto', 'gpu', 'cpu'):
        return None, None, None, (jsonify({'message': f'Unknown encoder: {encoder}'}), 400)
    return spec, tonemap, encoder, None


@api.route('/api/video/<video_id>/render', methods=['POST'])
@require_perm(P.EDIT_OWN, P.EDIT_ANY)
def start_render(video_id):
    """Render the editor's edit ({edit: the edit list, or null for the whole video;
    tonemap: an operator or null, for an HDR video; encoder: auto, gpu or cpu}).
    Answers with the queued job, or {render: null} when nothing would change."""
    video, info, error = _editable_video(video_id)
    if error:
        return error
    body = request.get_json(silent=True) or {}
    spec, tonemap, encoder, error = _parse(info, body)
    if error:
        return error
    job = _start(video, info, spec, tonemap, encoder, details_saved=bool(body.get('details_saved')))
    if not job:
        return jsonify({'render': None})
    return jsonify({'render': edit_render.to_json(job, current_app)}), 201


@api.route('/api/video/<video_id>/revert', methods=['POST'])
@require_perm(P.EDIT_OWN, P.EDIT_ANY)
def revert_edit(video_id):
    """Put the whole original back: the edit or crop goes, the tone map stays."""
    video, info, error = _editable_video(video_id)
    if error:
        return error
    job = _start(video, info, None, _UNSET, 'auto')
    if not job:
        return jsonify({'render': None})
    return jsonify({'render': edit_render.to_json(job, current_app)}), 201


@api.route('/api/renders', methods=['GET'])
@require_perm(P.EDIT_OWN, P.EDIT_ANY)
def list_renders():
    """The signed-in user's renders for the tray: those queued or running, and those
    finished in the last day and not dismissed."""
    edit_render.reap(current_app)
    since = datetime.utcnow() - timedelta(hours=_TRAY_HOURS)
    jobs = (EditRender.query
            .filter(EditRender.user_id == current_user.id, EditRender.dismissed.is_(False))
            .filter(EditRender.status.in_(EditRender.ACTIVE) | (EditRender.finished_at >= since))
            .order_by(EditRender.id.desc()).limit(12).all())
    existing = {v.video_id for v in Video.query.filter(Video.video_id.in_([j.video_id for j in jobs])).all()}
    return jsonify({'renders': [edit_render.to_json(j, current_app) for j in jobs if j.video_id in existing]})


@api.route('/api/renders/<int:job_id>', methods=['GET'])
@require_perm(P.EDIT_OWN, P.EDIT_ANY)
def get_render(job_id):
    edit_render.reap(current_app)
    job, error = _job_or_404(job_id)
    if error:
        return error
    return jsonify({'render': edit_render.to_json(job, current_app, with_log=True)})


@api.route('/api/renders/<int:job_id>/cancel', methods=['POST'])
@require_perm(P.EDIT_OWN, P.EDIT_ANY)
def cancel_render(job_id):
    """Stop a render. One still queued never starts; a running one stops within a few
    seconds, and changes nothing if its new cut is not in place yet."""
    job, error = _job_or_404(job_id)
    if error:
        return error
    if job.status in EditRender.ACTIVE:
        job.status = 'cancelled'
        job.error = 'Cancelled'
        job.finished_at = datetime.utcnow()
        db.session.commit()
    return jsonify({'render': edit_render.to_json(job, current_app)})


@api.route('/api/renders/<int:job_id>/dismiss', methods=['POST'])
@require_perm(P.EDIT_OWN, P.EDIT_ANY)
def dismiss_render(job_id):
    job, error = _job_or_404(job_id)
    if error:
        return error
    if job.status not in EditRender.ACTIVE:
        job.dismissed = True
        db.session.commit()
    return jsonify({'render': edit_render.to_json(job, current_app)})


@api.route('/api/renders/<int:job_id>/retry', methods=['POST'])
@require_perm(P.EDIT_OWN, P.EDIT_ANY)
def retry_render(job_id):
    """Render a failed or cancelled job's edit again ({encoder: auto, gpu or cpu})."""
    job, error = _job_or_404(job_id)
    if error:
        return error
    if job.status in EditRender.ACTIVE:
        return jsonify({'message': 'That render is still running'}), 409
    video, info, error = _editable_video(job.video_id)
    if error:
        return error
    encoder = (request.get_json(silent=True) or {}).get('encoder') or job.encoder or 'auto'
    if encoder not in ('auto', 'gpu', 'cpu'):
        return jsonify({'message': f'Unknown encoder: {encoder}'}), 400
    spec = video_edit.load(job.spec)
    try:
        spec = video_edit.normalize(spec, info.duration, len(info.audio_streams)) if spec else None
    except video_edit.EditError as ex:
        return jsonify({'message': str(ex)}), 400
    tonemap = job.tonemap if info.is_hdr else _UNSET
    job.dismissed = True
    db.session.commit()
    new_job = _start(video, info, spec, tonemap, encoder)
    if not new_job:
        return jsonify({'render': None})
    return jsonify({'render': edit_render.to_json(new_job, current_app)}), 201


# ── The job's thread ─────────────────────────────────────────────────────────

def _run_job(app, job_id, video_id, spec, crop, tonemap, edit_changes, snapshot, encoder):
    tracker = edit_render.Tracker(app, job_id)
    try:
        # Wait for the render ahead of this one, across every worker.
        with util.video_lock(edit_render.QUEUE_LOCK):
            if not tracker.begin():
                return
            with app.app_context():
                video = Video.query.filter_by(video_id=video_id).first()
                info = video.info if video else None
                if not info or _snapshot(info) != snapshot:
                    tracker.finish('cancelled', 'The video was changed some other way while this waited. Nothing changed.')
                    return
                # An edit a crop can't express is rendered first. One the video already
                # plays, with only the tone map changed, keeps its render: the rebuild
                # tone maps it, as for a crop.
                render = edit_changes and spec is not None and not video_edit.is_crop(spec)
                if render or edit_changes:
                    rebuild = None
                else:
                    # Only the tone map changes: the cut stays as it is.
                    rebuild = _save_crop_and_tonemap(video, info, app.config['PATHS'], tonemap=tonemap,
                                                     job=tracker, deferred=True)
            if render:
                rebuild = _render_edit(app, tracker, video_id, spec, tonemap, snapshot, encoder)
            elif edit_changes:
                rebuild = _save_crop(app, tracker, video_id, crop, tonemap, snapshot)
            if rebuild:
                rebuild()  # sees the job to its end
            elif tracker.status(fresh=True) == 'running' and not tracker.live:
                tracker.finish('done')
    except Exception as ex:
        logger.exception(f'Render {job_id} of video {video_id} failed')
        tracker.finish('failed', f'The render stopped: {ex}')


def _save_crop(app, tracker, video_id, crop, tonemap, snapshot):
    """Save a plain crop ((start, end), or (None, None) for the whole video) in place of
    the cut the video plays now. The new clip is cut first, beside the video's files,
    and only once it exists is the old cut (which may be an edit's render) deleted and
    the new times saved: a job that fails or is cancelled before then changes nothing,
    as with _render_edit. Returns the rebuild that puts the clip in place, tone maps it
    and makes its copies, or None when it did not get that far (the job is finished
    then)."""
    with app.app_context():
        video = Video.query.filter_by(video_id=video_id).first()
        paths = app.config['PATHS']
        original_path = paths['processed'] / 'video_links' / f'{video_id}{video.extension}'
        derived_dir = paths['processed'] / 'derived' / video_id
        with tracker.step('check'):
            if not remote_storage.ensure_local_video(video):
                tracker.fail_step('check')
                tracker.finish('failed', 'The original could not be fetched from the S3 bucket. Nothing changed.')
                return None

    start, end = crop
    # The staging file a stopped job's reaper clears (edit_render._drop_staging).
    staging = derived_dir / f'{video_id}-edit.partial.mp4'
    with tracker.step('render'):
        precut = None
        if start is not None or end is not None:
            derived_dir.mkdir(parents=True, exist_ok=True)
            with util.video_lock(video_id):
                staging.unlink(missing_ok=True)
                if not tracker.stopped() and not util.create_video_crop(original_path, staging, start, end):
                    staging.unlink(missing_ok=True)
                    tracker.fail_step('render')
                    tracker.finish('failed', 'ffmpeg could not cut the clip; see the server log. Nothing changed.')
                    return None
            precut = staging
        with app.app_context():
            video = Video.query.filter_by(video_id=video_id).first()
            info = video.info if video else None
            if not info or _snapshot(info) != snapshot or tracker.stopped():
                staging.unlink(missing_ok=True)
                tracker.finish('cancelled', 'Cancelled. Nothing changed.' if tracker.stopped() else
                               'The video was changed some other way while this ran. Nothing changed.')
                return None
            return _save_crop_and_tonemap(video, info, paths, crop=crop, tonemap=tonemap, job=tracker,
                                          deferred=True, precut=precut)


def _stream_facts(original_path, info):
    """(video stream index, audio track names, the audio track it plays, frame rate,
    colour tags or None) of the original, as ffprobe reads it now."""
    streams = util.get_media_info(original_path) or (json.loads(info.info) if info.info else [])
    picked = util.default_stream_indexes(streams)
    if not picked:
        raise RuntimeError('ffprobe could not read the original')
    video_index, audio_index = picked
    audio = [s for s in streams if s.get('codec_type') == 'audio']
    default_audio = next((n for n, s in enumerate(audio) if s.get('index') == audio_index), 0)
    vstream = next(s for s in streams if s.get('index') == video_index)
    rate = video_edit.source_rate(vstream)
    color = None
    if info.is_hdr:
        transfer = vstream.get('color_transfer')
        color = (vstream.get('color_primaries') or 'bt2020',
                 transfer if transfer in ('smpte2084', 'arib-std-b67') else 'smpte2084',
                 vstream.get('color_space') or 'bt2020nc')
    names = [video_edit.track_label(s, n) for n, s in enumerate(audio)]
    return video_index, names, default_audio, rate, color


def _render_edit(app, tracker, video_id, spec, tonemap, snapshot, encoder):
    """Render spec into a file beside the video's derived files, then put it in place as
    the crop file. Returns the rebuild that tone maps it and makes its copies, or None
    when it did not get that far (the job is finished then)."""
    with app.app_context():
        video = Video.query.filter_by(video_id=video_id).first()
        info = video.info
        paths = app.config['PATHS']
        original_path = paths['processed'] / 'video_links' / f'{video_id}{video.extension}'
        derived_dir = paths['processed'] / 'derived' / video_id
        hdr = bool(info.is_hdr)
        with tracker.step('check'):
            if not remote_storage.ensure_local_video(video):
                tracker.fail_step('check')
                tracker.finish('failed', 'The original could not be fetched from the S3 bucket. Nothing changed.')
                return None
            video_index, track_names, default_audio, rate, color = _stream_facts(original_path, info)
        # From the original's length, so read once it is on local disk: for one still
        # in the bucket ffprobe finds no file, and a long render got the flat fallback.
        timeout = util.calculate_transcode_timeout(original_path)
        use_gpu = _use_gpu(encoder)

    derived_dir.mkdir(parents=True, exist_ok=True)
    staging = derived_dir / f'{video_id}-edit.partial.mp4'
    length = video_edit.output_duration(spec)
    with tracker.step('render', video_edit.describe(spec)):
        with util.video_lock(video_id):
            rendered_with = None
            for candidate in video_edit.render_encoders(hdr, use_gpu, color):
                staging.unlink(missing_ok=True)
                if tracker.stopped():
                    break
                cmd = video_edit.render_command(
                    original_path, staging, spec, video_index=video_index, audio_tracks=len(track_names),
                    default_audio=default_audio, encoder=candidate, framerate=rate, color=color,
                    track_names=track_names)
                logger.info(f"Rendering the edit of {video_id} with {candidate['name']}")
                logger.debug(f"$ {' '.join(cmd)}")

                def progress(value, kind=candidate['kind']):
                    tracker.progress({**value, 'frames': round(length * _rate_value(rate)) if rate else None,
                                      'encoder': kind})
                try:
                    with util.ffmpeg_listener(progress, tracker.keep_log):
                        process = util.run_ffmpeg_with_progress(cmd, length, timeout, None,
                                                                should_stop=tracker.stopped)
                except util.TranscodeCancelled:
                    break
                except sp.TimeoutExpired:
                    logger.error(f'Rendering the edit of {video_id} timed out')
                    continue
                if process.returncode == 0 and staging.exists() and staging.stat().st_size > 0:
                    rendered_with = candidate
                    break
                logger.warning(f"Rendering the edit of {video_id} with {candidate['name']} failed")

            if rendered_with is None:
                staging.unlink(missing_ok=True)
                if tracker.stopped():
                    tracker.finish('cancelled', 'Cancelled. Nothing changed.')
                else:
                    tracker.fail_step('render', tracker.last_error_line())
                    tracker.finish('failed', 'ffmpeg could not render the edit. Nothing changed.')
                return None
            last = edit_render.read_progress(app, tracker.job_id) or {}
            tracker.save_render_progress({**last, 'percent': 100, 'encoder': rendered_with['kind'],
                                          'encoder_name': rendered_with['video_codec']})

            # Put the render in place, unless the video was changed some other way or the
            # job stopped while it rendered.
            with app.app_context():
                video = Video.query.filter_by(video_id=video_id).first()
                info = video.info
                if _snapshot(info) != snapshot or tracker.stopped():
                    staging.unlink(missing_ok=True)
                    tracker.finish('cancelled', 'Cancelled. Nothing changed.' if tracker.stopped() else
                                   'The video was changed some other way while this rendered. Nothing changed.')
                    return None
                heights = _wanted_heights(info, paths, info.has_480p, info.has_720p, info.has_1080p)
                if tonemap is not _UNSET and hdr:
                    info.tonemap = tonemap or util.TONEMAP_OFF
                    info.sdr_error = None
                info.start_time = None
                info.end_time = None
                info.edit = video_edit.dump(spec)
                # Deletes the old crop file, its SDR copy and transcodes, and commits.
                _reset_derived_videos(video_id, info, derived_dir)
                os.replace(staging, derived_dir / f'{video_id}-cropped.mp4')
                info.has_crop = True
                db.session.commit()
                tracker.live = True
                return _rebuild_derived_async(video, paths, heights, None, None, _thumbnail_skip(),
                                              tonemap=info.tonemap_operator, keep_crop=True, edit=spec,
                                              job=tracker, deferred=True)


def _rate_value(rate):
    try:
        num, den = rate.split('/')
        return float(num) / float(den)
    except (ValueError, ZeroDivisionError, AttributeError):
        return 0


# ── The timeline's strips ─────────────────────────────────────────────────────

@api.route('/api/video/<video_id>/filmstrip', methods=['GET'])
@require_perm(P.EDIT_OWN, P.EDIT_ANY)
def filmstrip(video_id):
    """Frames from across the uncut original in one JPEG strip, for the editor's
    timeline: _FILMSTRIP_FRAMES frames side by side, each _FILMSTRIP_SIZE, taken at
    the middle of each equal stretch of the video. An HDR video's frames are tone
    mapped, so they look as the editor shows it. Made on first request and kept, with
    the video's editor files: it shows what was cut out, so viewers are never served it."""
    video, info, error = _editable_video(video_id)
    if error:
        return error
    paths = current_app.config['PATHS']
    editor_dir = _editor_dir(video)
    out = editor_dir / 'filmstrip.jpg'
    if not out.exists():
        source = paths['processed'] / 'video_links' / f'{video.video_id}{video.extension}'
        if not source.exists():
            source = remote_storage.media_source(source, 'video', video.video_id, 'original')
        duration = info.duration or 0
        if duration <= 0:
            return jsonify({'message': 'The video has no known length'}), 400
        editor_dir.mkdir(parents=True, exist_ok=True)
        tonemap = None
        if info.is_hdr:
            tonemap = info.tonemap_operator or util.resolve_tonemap_default(
                _transcoding_settings(paths).get('tonemap_default', 'auto'))
        made = _make_filmstrip(source, out, duration, tonemap, info) or (tonemap and _make_filmstrip(source, out, duration, None, info))
        if not made:
            return jsonify({'message': 'ffmpeg could not make the filmstrip; see the server log'}), 500
    response = send_file(out, mimetype='image/jpeg', conditional=True)
    response.headers['Cache-Control'] = 'private, max-age=86400'
    return response


def _make_filmstrip(source, out, duration, tonemap, info):
    width, height = _FILMSTRIP_SIZE
    cmd = ['ffmpeg', '-v', 'error', '-y']
    input_args, tonemap_vf = ([], None)
    if tonemap:
        try:
            input_args, tonemap_vf = util.tonemap_filter(tonemap, util.stream_needs_pq_assumed(info.vcodec))
        except ValueError:
            tonemap_vf = None
    cmd += input_args
    for number in range(_FILMSTRIP_FRAMES):
        at = duration * (number + 0.5) / _FILMSTRIP_FRAMES
        # Without accurate seeking each input starts on the keyframe before the time,
        # which is close enough for a strip, and decodes nothing it does not show.
        cmd += ['-noaccurate_seek', '-ss', f'{at:.3f}', '-i', str(source)]
    graph = []
    pixel = 'yuv420p10le' if tonemap_vf else 'yuv420p'
    for number in range(_FILMSTRIP_FRAMES):
        graph.append(f'[{number}:v:0]trim=end_frame=1,setpts=PTS-STARTPTS,'
                     f'scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height},'
                     f'setsar=1,format={pixel}[f{number}]')
    graph.append(''.join(f'[f{n}]' for n in range(_FILMSTRIP_FRAMES)) + f'hstack=inputs={_FILMSTRIP_FRAMES}'
                 + (f',{tonemap_vf}' if tonemap_vf else '') + ',format=yuvj420p[strip]')
    tmp = out.with_name(f'filmstrip.{os.urandom(4).hex()}.jpg')
    cmd += ['-filter_complex', ';'.join(graph), '-map', '[strip]', '-frames:v', '1', '-q:v', '4', str(tmp)]
    logger.debug(f"$ {' '.join(cmd)}")
    try:
        result = sp.run(util.background_priority(cmd), capture_output=True, text=True, timeout=180)
    except sp.TimeoutExpired:
        tmp.unlink(missing_ok=True)
        logger.error(f'Making the filmstrip of {info.video_id} timed out')
        return False
    if result.returncode != 0 or not tmp.exists():
        tmp.unlink(missing_ok=True)
        logger.warning(f'Could not make the filmstrip of {info.video_id}: {result.stderr.strip()[-500:]}')
        return False
    os.replace(tmp, out)
    return True


@api.route('/api/video/<video_id>/peaks', methods=['GET'])
@require_perm(P.EDIT_OWN, P.EDIT_ANY)
def audio_peaks(video_id):
    """The loudness of the uncut original across its length, for the timeline's
    waveform: {peaks: _PEAK_BARS numbers from 0 to 1, the loudest sample in each equal
    stretch}. ?track=n is that audio track alone. Read from the audio extract, so the
    browser decodes none of it; made on first request and kept beside it."""
    video, info, error = _editable_video(video_id)
    if error:
        return error
    track = request.args.get('track')
    if track is not None:
        if not track.isdigit() or int(track) >= max(len(info.audio_streams), 1):
            return jsonify({'message': 'No such audio track'}), 404
        track = int(track)
    extract = _audio_extract(video, track)
    if extract is None:
        return jsonify({'message': 'ffmpeg could not read the audio; see the server log'}), 500
    out = extract.with_name(extract.stem + '-peaks.json')
    if not out.exists():
        peaks = _read_peaks(extract, info.duration or 0)
        if peaks is None:
            return jsonify({'message': 'ffmpeg could not read the audio; see the server log'}), 500
        tmp = out.with_name(f'{out.stem}.{os.urandom(4).hex()}.json')
        tmp.write_text(json.dumps({'peaks': peaks}))
        os.replace(tmp, out)
    response = send_file(out, mimetype='application/json', conditional=True)
    response.headers['Cache-Control'] = 'private, max-age=86400'
    return response


_PEAK_RATE = 22050  # the extract's own sample rate


def _read_peaks(extract, duration):
    """_PEAK_BARS peaks of the extract, decoded to 16-bit samples a stretch at a time."""
    import array
    total = max(int(duration * _PEAK_RATE), _PEAK_BARS)
    per_bar = total / _PEAK_BARS
    cmd = ['ffmpeg', '-v', 'error', '-i', str(extract), '-ac', '1', '-ar', str(_PEAK_RATE),
           '-f', 's16le', '-acodec', 'pcm_s16le', '-']
    process = sp.Popen(util.background_priority(cmd), stdout=sp.PIPE, stderr=sp.DEVNULL)
    peaks = []
    try:
        for bar in range(_PEAK_BARS):
            want = int((bar + 1) * per_bar) - int(bar * per_bar)
            data = process.stdout.read(want * 2)
            if len(data) < 2:
                peaks.append(0)
                continue
            samples = array.array('h')
            samples.frombytes(data[:len(data) // 2 * 2])
            peaks.append(round(max(max(samples), -min(samples)) / 32768, 3))
    finally:
        process.stdout.close()
        process.kill()
        process.wait()
    if not any(peaks) and process.returncode not in (0, -9, None):
        return None
    return peaks
