"""The video editor's routes: what it opens with, its renders, and the strips of
frames and sound its timeline is drawn from.

A render is queued as an edit_render job and runs in a thread of the web process,
one at a time across the server (edit_render.QUEUE_LOCK). An edit a plain crop can
express goes through the crop rebuild in api.video, as a crop saved anywhere else
does. Anything else is rendered here first, into a file beside the video's derived
files, while viewers keep watching the current version; only a finished render
replaces the crop file, and the same rebuild then tone maps it and makes its copies.
"""
import hashlib
import io
import json
import os
import subprocess as sp
import threading
from datetime import datetime, timedelta

from flask import Response, current_app, jsonify, request, send_file
from flask_login import current_user

from .. import audio_tracks, db, edit_render, edit_text, features, library_video, logger, remote_storage, render_limits, util, video_edit, worker_hold
from .. import permissions as P
from ..models import EditRender, User, Video, VideoGameLink, VideoInfo
from . import api
from .decorators import require_perm
from .helpers import _id_chunks, in_library, video_tags, viewer_sees_private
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
        'audio_tracks': audio_tracks.tracks(info),
        # Those viewers may pick, or None while that is off.
        'viewer_tracks': audio_tracks.ticked(info),
        # False with ENABLE_AUDIO_TRACKS=false: the editor hides the choice.
        'viewer_tracks_allowed': features.enabled('audio_tracks'),
        'transitions': list(video_edit.TRANSITIONS),
        'limits': {
            'max_segments': video_edit.MAX_SEGMENTS, 'min_segment': video_edit.MIN_SEGMENT,
            'min_transition': video_edit.MIN_TRANSITION, 'max_transition': video_edit.MAX_TRANSITION,
            'min_db': video_edit.MIN_DB, 'max_db': video_edit.MAX_DB,
            'max_texts': video_edit.MAX_TEXTS, 'max_text_length': video_edit.MAX_TEXT_LENGTH,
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
        # Saving as a new video: whether the account may, and how many bytes it may take.
        'can_save_new': current_user.can(P.UPLOAD),
        'room': library_video.room(current_user),
    })


def _source_facts(video, info):
    """The original as the editor's header and timeline describe it."""
    stream = info.vcodec or {}
    rate = _rate_value(video_edit.source_rate(stream))
    width, height = info.original_size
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
        'width': width,
        'height': height,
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


# ── Other videos' clips ──────────────────────────────────────────────────────
#
# A montage takes segments from other videos of the library. One the account may edit is
# cut from its original, like the video being edited; any other from the version viewers
# see, so its owner's cuts stay cut.

def _clip_video(video_id):
    """(video, info, whether the current user may edit it, None) of a video a montage may
    use: any the user could have found in the library. Else an error response last."""
    video = Video.query.filter_by(video_id=video_id).first()
    if not video or not video.info:
        return None, None, False, (jsonify({'message': 'Video not found'}), 404)
    editable = current_user.can_modify(video, 'edit')
    if not editable and video.info.private and not viewer_sees_private():
        return None, None, False, (jsonify({'message': 'Video not found'}), 404)
    return video, video.info, editable, None


def _clip_length(info, editable):
    return (info.duration if editable else info._cropped_duration()) or 0


def _viewer_stamp(info):
    """Changes whenever the version viewers see does, for the files made from it."""
    facts = (info.has_crop, info.start_time, info.end_time, info.edit, info.has_sdr, info.tonemap)
    return hashlib.sha1(repr(facts).encode()).hexdigest()[:10]


@api.route('/api/editor/library', methods=['GET'])
@require_perm(P.EDIT_OWN, P.EDIT_ANY)
def editor_library():
    """The videos a montage may use, newest first, with what the editor's Add clips shows
    and searches of each."""
    query = Video.query.join(VideoInfo).filter(*in_library(VideoInfo))
    if not viewer_sees_private():
        # Your own private uploads are there, as on your profile.
        query = query.filter(VideoInfo.private.is_(False) | (Video.uploaded_by == current_user.id))
    videos = query.all()
    ids = [v.video_id for v in videos]
    games = {link.video_id: link.game.name for chunk in _id_chunks(ids) for link in
             VideoGameLink.query.filter(VideoGameLink.video_id.in_(chunk)).all() if link.game}
    tags = video_tags(ids)
    clips = []
    for video in videos:
        info = video.info
        editable = current_user.can_modify(video, 'edit')
        length = _clip_length(info, editable)
        if length < video_edit.MIN_SEGMENT:
            continue
        when = video.recorded_at or video.created_at
        clips.append({
            'id': video.video_id, 'title': info.title, 'duration': length, 'editable': editable,
            'uploader': video.uploader.display_name or video.uploader.username if video.uploader else None,
            'date': when.isoformat() if when else None, 'game': games.get(video.video_id),
            'tags': [tag['name'] for tag in tags.get(video.video_id, [])],
            'is_hdr': bool(info.is_hdr) and (editable or not info.has_sdr)})
    clips.sort(key=lambda clip: clip['date'] or '', reverse=True)
    return jsonify({'videos': clips})


@api.route('/api/video/<video_id>/clip-source', methods=['GET'])
@require_perm(P.EDIT_OWN, P.EDIT_ANY)
def clip_source(video_id):
    """What the editor needs of another video to use it in a montage."""
    video, info, editable, error = _clip_video(video_id)
    if error:
        return error
    facts = _source_facts(video, info)
    if not editable:
        width, height = info.played_size
        facts.update(duration=_clip_length(info, False), width=width, height=height,
                     is_hdr=facts['is_hdr'] and not info.has_sdr)
        facts['size'] = None
    return jsonify({'video': video.json(), 'source': facts, 'editable': editable})


def _normalized(info, raw):
    """The edit in raw, checked; a montage's other videos must be there to be used."""
    others = {}
    for source in video_edit.source_ids(raw):
        _, other, editable, error = _clip_video(source)
        if not error:
            others[source] = _clip_length(other, editable)
    return video_edit.normalize(raw, info.duration, len(info.audio_streams), size=info.original_size, others=others)


@api.route('/api/editor/text', methods=['GET'])
@require_perm(P.EDIT_OWN, P.EDIT_ANY)
def editor_text():
    """A text as the render draws it, for a frame w by h pixels: the preview shows this
    image. X-Undrawable counts the characters the font doesn't have."""
    args = request.args
    try:
        style = video_edit.normalize_text_style({
            'text': args.get('text', ''), 'color': args.get('color', '#FFFFFF'), 'back': args.get('back', 'outline'),
            'align': args.get('align', 'center'), 'size': args.get('size', 64, type=float)})
    except video_edit.EditError as ex:
        return jsonify({'message': str(ex)}), 400
    width, height = args.get('w', 1920, type=int), args.get('h', 1080, type=int)
    if not style['text'] or not (16 <= width <= 8192 and 16 <= height <= 8192):
        return jsonify({'message': 'There is nothing to draw'}), 400
    out = io.BytesIO()
    edit_text.draw(style, (width, height)).save(out, 'PNG')
    response = Response(out.getvalue(), mimetype='image/png')
    response.headers['Cache-Control'] = 'private, max-age=3600'
    response.headers['X-Undrawable'] = str(len(edit_text.undrawable(style['text'])))
    return response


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
        spec = None if raw is None else _normalized(info, raw)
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


def _memory_verdict(video, info, spec, tonemap, encoder, output):
    """render_limits' verdict on what this would render, for the piece that needs the most
    memory: one that doesn't fit, if any. None when there is nothing to encode."""
    if spec is None:
        return None
    if output == 'replace' and not _plan(video, info, spec, tonemap)[0]:
        return None  # it plays this edit already: only its tone map changes
    pieces = [video_edit.only(spec, n) for n in range(len(spec['segments']))] if output == 'split' else [spec]
    pieces = [piece for piece in pieces if not video_edit.is_crop(piece)]
    others, hdr = {}, {bool(info.is_hdr)}
    for source in video_edit.source_ids(spec):
        _, other, editable, error = _clip_video(source)
        if not error:
            others[source] = other.original_size if editable else other.played_size
            hdr.add(bool(other.is_hdr) and (editable or not other.has_sdr))
    # HDR stays HDR only when every video is (_open_others); beside SDR it is tone mapped.
    keeps_hdr, mixed = hdr == {True}, len(hdr) > 1
    codec = video_edit.render_encoders(keeps_hdr, _use_gpu(encoder))[0]['video_codec']
    verdicts = [render_limits.check(piece, info.original_size, others=others, codec=codec, ten_bit=keeps_hdr,
                                    tonemapped=mixed) for piece in pieces]
    return min(verdicts, key=lambda v: (v.fits, -(v.needed or 0)), default=None)


def _refused(verdict):
    """The error response for a render this server hasn't the memory for, else None."""
    if verdict is None or not verdict.refused:
        return None
    return jsonify({'message': verdict.message, 'reason': 'memory'}), 422


@api.route('/api/video/<video_id>/render-check', methods=['POST'])
@require_perm(P.EDIT_OWN, P.EDIT_ANY)
def check_render(video_id):
    """Whether this server has the memory for a render, asked before it is started, with
    the same body as one: {refused, message}, the message None when all is well. Not
    refused but with a message is a warning (render_limits)."""
    video, info, error = _editable_video(video_id)
    if error:
        return error
    body = request.get_json(silent=True) or {}
    spec, tonemap, encoder, error = _parse(info, body)
    if error:
        return error
    verdict = _memory_verdict(video, info, spec, tonemap, encoder, body.get('output') or 'replace')
    return jsonify({'refused': bool(verdict and verdict.refused), 'message': verdict.message if verdict else None})


@api.route('/api/video/<video_id>/render', methods=['POST'])
@require_perm(P.EDIT_OWN, P.EDIT_ANY)
def start_render(video_id):
    """Render the editor's edit ({edit: the edit list, or null for the whole video;
    tonemap: an operator or null, for an HDR video; encoder: auto, gpu or cpu}).
    Answers with the queued job, or {render: null} when nothing would change.

    output says what it becomes: 'replace' (the default) this video's new version, 'new'
    a new video ({title, private}), 'split' one for each segment ({titles}). The last two
    leave this video as it is and need the permission to upload."""
    video, info, error = _editable_video(video_id)
    if error:
        return error
    body = request.get_json(silent=True) or {}
    spec, tonemap, encoder, error = _parse(info, body)
    if error:
        return error
    output = body.get('output') or 'replace'
    if output not in ('replace', 'new', 'split'):
        return jsonify({'message': f'Unknown output: {output}'}), 400
    refused = _refused(_memory_verdict(video, info, spec, tonemap, encoder, output))
    if refused:
        return refused
    if output != 'replace':
        return _start_new(video, info, spec, tonemap, encoder, output, body)
    if spec and video_edit.is_montage(spec):
        return jsonify({'message': 'A montage has no single original to replace. Save it as a new video.'}), 400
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
    return jsonify({'renders': [edit_render.to_json(j, current_app) for j in jobs
                               if j.video_id in existing or j.output != 'replace']})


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
        spec = _normalized(info, spec) if spec else None
    except video_edit.EditError as ex:
        return jsonify({'message': str(ex)}), 400
    tonemap = job.tonemap if info.is_hdr else _UNSET
    refused = _refused(_memory_verdict(video, info, spec, tonemap, encoder, job.output))
    if refused:
        return refused
    if job.output != 'replace':
        return _retry_new(job, video, info, spec, encoder)
    job.dismissed = True
    db.session.commit()
    new_job = _start(video, info, spec, tonemap, encoder)
    if not new_job:
        return jsonify({'render': None})
    return jsonify({'render': edit_render.to_json(new_job, current_app)}), 201


# ── Saving as new videos ─────────────────────────────────────────────────────
#
# The same queue, steps and progress. Only the end differs: each file rendered goes into
# the library (library_video.add) and the video it was cut from is left as it is.

MAX_TITLE = 256


def _new_steps(spec, results):
    """The steps of a job making the videos in results: what is left to make of them."""
    steps = [edit_render.step('check', 'Checked the original')]
    for number, result in enumerate(results):
        if result['status'] == 'done':
            continue
        piece = _piece(spec, result)
        plain = video_edit.is_crop(piece)
        if result['segment'] is None:
            steps.append(edit_render.step('cut' if plain else 'render', 'Cut the clip' if plain else video_edit.describe(piece)))
            steps.append(edit_render.step('library', 'Added to the library'))
        else:
            steps.append(edit_render.step(f'video-{number}', result['title']))
    return steps


def _piece(spec, result):
    return spec if result['segment'] is None else video_edit.only(spec, result['segment'])


def _title(value, fallback):
    value = value.strip()[:MAX_TITLE] if isinstance(value, str) else ''
    return value or fallback


def _start_new(video, info, spec, tonemap, encoder, output, body):
    """Queue a job that saves spec as a new video, or each of its segments as one."""
    if not current_user.can(P.UPLOAD):
        return jsonify({'message': "Your account can't upload, so it can't make new videos."}), 403
    if spec is None:
        spec = video_edit.normalize(video_edit.from_crop(None, None, info.duration), info.duration, len(info.audio_streams))
    private = bool(body.get('private', info.private))
    name = info.title or os.path.splitext(os.path.basename(video.path))[0]
    if output == 'new':
        wanted = [(None, _title(body.get('title'), name))]
    else:
        if len(spec['segments']) < 2:
            return jsonify({'message': 'There is only one segment to save.'}), 400
        titles = body.get('titles') if isinstance(body.get('titles'), list) else []
        wanted = [(n, _title(titles[n] if n < len(titles) else None, segment['name'] or f'{name} ({n + 1})'))
                  for n, segment in enumerate(spec['segments'])]
    results = [{'title': title, 'private': private, 'segment': segment, 'status': 'queued',
                'duration': round(video_edit.output_duration(_piece(spec, {'segment': segment})), 3)}
               for segment, title in wanted]
    return _queue_new(video, info, spec, tonemap, encoder, output, results)


def _retry_new(job, video, info, spec, encoder):
    """Make what a job couldn't, keeping what it did."""
    if not current_user.can(P.UPLOAD):
        return jsonify({'message': "Your account can't upload, so it can't make new videos."}), 403
    results = [r if r['status'] == 'done' else {k: r[k] for k in ('title', 'private', 'segment', 'duration')} | {'status': 'queued'}
               for r in json.loads(job.results)]
    if all(r['status'] == 'done' for r in results):
        return jsonify({'render': None})
    return _queue_new(video, info, spec, job.tonemap if info.is_hdr else _UNSET, encoder, job.output, results, retried=job)


def _queue_new(video, info, spec, tonemap, encoder, output, results, retried=None):
    try:
        library_video.check_room(current_user, _expected_size(video, info, spec, results))
    except library_video.LibraryVideoError as ex:
        return jsonify({'message': str(ex)}), ex.status
    if not info.is_hdr:
        operator = None
    elif tonemap is _UNSET:
        operator = info.tonemap
    else:
        operator = tonemap or util.TONEMAP_OFF
    if retried is not None:
        retried.dismissed = True
    job = edit_render.create(video.video_id, current_user.id, video_edit.dump(spec), operator, encoder,
                             _new_steps(spec, results), output=output, results=results)
    app = current_app._get_current_object()
    threading.Thread(target=worker_hold.held(_run_new), daemon=True,
                     args=(app, job.id, video.video_id, spec, operator, encoder, current_user.id)).start()
    return jsonify({'render': edit_render.to_json(job, current_app)}), 201


def _expected_size(video, info, spec, results):
    """About how many bytes the videos left to make take: their segments' share of the
    files they are cut from."""
    known = {None: (_source_facts(video, info)['size'] or 0, info.duration)}
    total = 0
    for result in results:
        if result['status'] == 'done':
            continue
        for segment in _piece(spec, result)['segments']:
            source = segment.get('source')
            if source not in known:
                other = Video.query.filter_by(video_id=source).first()
                known[source] = (_source_facts(other, other.info)['size'] or 0, other.info.duration)
            size, length = known[source]
            total += size * min(1, (segment['out'] - segment['in']) / length) if length else 0
    return round(total)


def _run_new(app, job_id, video_id, spec, operator, encoder, user_id):
    tracker = edit_render.Tracker(app, job_id)
    try:
        with util.video_lock(edit_render.QUEUE_LOCK):
            if not tracker.begin():
                return
            with tracker.step('check'):
                source = _open_source(app, video_id)
                if not isinstance(source, str) and video_edit.is_montage(spec):
                    source = _open_others(app, source, spec, operator, user_id)
                if isinstance(source, str):
                    tracker.fail_step('check')
            if isinstance(source, str):
                _end_new(tracker, source)
                return
            error = None
            for number, result in enumerate(tracker.results()):
                if result['status'] == 'done':
                    continue
                if tracker.stopped():
                    break
                tracker.set_result(number, status='running')
                fields = _make_new(app, tracker, number, result, source, spec, operator, encoder, user_id)
                error = fields.get('error') or error
                tracker.set_result(number, **fields)
            _end_new(tracker, error)
    except Exception as ex:
        logger.exception(f'Render {job_id} of video {video_id} failed')
        _end_new(tracker, f'The render stopped: {ex}')
    finally:
        edit_render.remove_working_files(app, job_id)


def _end_new(tracker, error=None):
    """Finish the job by what it made: done when any of its videos were, even if some
    failed, which its results say."""
    results = tracker.results()
    stopped = tracker.status(fresh=True) == 'cancelled'
    for number, result in enumerate(results):
        if result['status'] in ('queued', 'running'):
            tracker.set_result(number, status='cancelled' if stopped else 'failed')
    made = [r for r in results if r['status'] == 'done']
    if made:
        tracker.finish('done', error, {'after': {'duration': sum(r['duration'] for r in made)}})
    else:
        tracker.finish('failed', error or 'Nothing was saved.')


def _open_source(app, video_id):
    """What a render reads the video's original with, or why it can't be read."""
    with app.app_context():
        video = Video.query.filter_by(video_id=video_id).first()
        if video is None or not video.info:
            return 'The video was deleted while this waited.'
        if not remote_storage.ensure_local_video(video):
            return 'The original could not be fetched from the S3 bucket.'
        info = video.info
        path = app.config['PATHS']['processed'] / 'video_links' / f'{video_id}{video.extension}'
        return _facts_of(video, info, path, info.duration, bool(info.is_hdr))


def _facts_of(video, info, path, duration, hdr):
    video_index, track_names, default_audio, rate, color, size = _stream_facts(path, info, hdr)
    return {'video_id': video.video_id, 'path': path, 'duration': duration, 'hdr': hdr, 'folder': os.path.dirname(video.path),
            'video_index': video_index, 'track_names': track_names, 'audio_tracks': len(track_names),
            'default_audio': default_audio, 'rate': rate, 'color': color, 'size': size, 'tonemap': None,
            'operator': info.tonemap_operator, 'assume_pq': util.stream_needs_pq_assumed(info.vcodec),
            'timeout': util.calculate_transcode_timeout(path)}


def _open_others(app, own, spec, operator, user_id):
    """source with what a montage adds to it: 'others', the videos its other segments are
    cut from, and all of them set to come out alike. HDR stays HDR only when every one of
    them is, in the same kind; otherwise the HDR ones are tone mapped. Or why it can't be."""
    with app.app_context():
        user = db.session.get(User, user_id)
        others = {}
        for video_id in video_edit.source_ids(spec):
            video = Video.query.filter_by(video_id=video_id).first()
            if video is None or not video.info:
                return 'One of the videos was deleted while this waited.'
            info = video.info
            if user.can_modify(video, 'edit'):
                other = _open_source(app, video_id)
                if isinstance(other, str):
                    return other
            else:
                path, duration = util.playback_source(info, app.config['PATHS']['processed'])
                other = _facts_of(video, info, path, duration, bool(info.is_hdr) and not info.has_sdr)
            others[video_id] = {**other, 'mine': user.can_modify(video, 'edit')}
        used = list(others.values()) + ([own] if any(not s.get('source') for s in spec['segments']) else [])
        own = {**own, 'others': others, 'timeout': sum(s['timeout'] for s in used)}
        kinds = {s['color'][1] if s['hdr'] else None for s in used}
        if len(kinds) == 1:
            return {**own, 'hdr': used[0]['hdr'], 'color': used[0]['color']}
        input_args = []
        for source in [own, *others.values()]:
            if not source['hdr']:
                continue
            chosen = operator if source is own and operator in util.TONEMAP_OPERATORS else source['operator']
            chosen = chosen or util.resolve_tonemap_default(_transcoding_settings(app.config['PATHS']).get('tonemap_default', 'auto'))
            if not chosen:
                return "These videos mix HDR and SDR, and this server's ffmpeg can't tone map to join them."
            args, source['tonemap'] = util.tonemap_filter(chosen, source['assume_pq'])
            input_args = args or input_args
        return {**own, 'hdr': False, 'color': None, 'input_args': input_args}


def _make_new(app, tracker, number, result, source, spec, operator, encoder, user_id):
    """Render one of the job's videos and add it to the library. Returns what to note of
    it: its id and size, or why it wasn't made."""
    piece = _piece(spec, result)
    plain = video_edit.is_crop(piece)
    alone = result['segment'] is None
    key = ('cut' if plain else 'render') if alone else f'video-{number}'
    made = edit_render.working_file(app, tracker.job_id, number)
    made.parent.mkdir(parents=True, exist_ok=True)
    error = None
    with tracker.step(key):
        if plain:
            start, end = video_edit.crop_times(piece, source['duration'])
            # Every track, where a crop keeps only the one that plays: this file is all
            # the new video will ever have.
            tracks = ['-map', f"0:{source['video_index']}", '-map', '0:a?']
            if not util.create_video_crop(source['path'], made, start, end, extra=[*tracks, *library_video.unique_args()]):
                error = 'ffmpeg could not cut the clip; see the server log.'
        elif not _encode(app, tracker, piece, source, made, encoder, extra=library_video.unique_args()):
            error = tracker.last_error_line() or 'ffmpeg could not render it.'
        if tracker.stopped():
            made.unlink(missing_ok=True)
            return {'status': 'cancelled'}
        if error:
            tracker.fail_step(key, error)
        elif not alone:
            fields = _add_new(app, result, source, piece, made, operator, user_id)
            if fields['status'] == 'failed':
                tracker.fail_step(key, fields['error'])
            return fields
    if error:
        return {'status': 'failed', 'error': error}
    with tracker.step('library'):
        fields = _add_new(app, result, source, piece, made, operator, user_id)
        if fields['status'] == 'failed':
            tracker.fail_step('library', fields['error'])
    return fields


def _add_new(app, result, source, piece, made, operator, user_id):
    # A piece of a montage starts with the game and tags of the video it was cut from,
    # when the account could have copied those itself.
    of = source.get('others', {}).get(piece['segments'][0].get('source')) if len(piece['segments']) == 1 else None
    copied = of['video_id'] if of and of['mine'] else source['video_id']
    with app.app_context():
        try:
            size = made.stat().st_size
            video_id = library_video.add(
                made, user=db.session.get(User, user_id), title=result['title'], folder=source['folder'],
                source_kind='video', source_id=(of or source)['video_id'], source_start=piece['segments'][0]['in'],
                copy_from=copied, private=result['private'], tonemap=operator if source['hdr'] else None)
        except library_video.LibraryVideoError as ex:
            return {'status': 'failed', 'error': str(ex)}
        return {'status': 'done', 'video_id': video_id, 'size': size}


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


def _stream_facts(original_path, info, hdr):
    """(video stream index, audio track names, the audio track it plays, frame rate,
    colour tags or None, (width, height)) of a file of the video's, as ffprobe reads it
    now."""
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
    if hdr:
        transfer = vstream.get('color_transfer')
        color = (vstream.get('color_primaries') or 'bt2020',
                 transfer if transfer in ('smpte2084', 'arib-std-b67') else 'smpte2084',
                 vstream.get('color_space') or 'bt2020nc')
    names = [video_edit.track_label(s, n) for n, s in enumerate(audio)]
    return video_index, names, default_audio, rate, color, video_edit.stream_size(vstream) or info.original_size


def _encode(app, tracker, spec, source, out, encoder, extra=()):
    """Render spec into out, with each encoder in turn until one works, reporting the
    running step's progress. source is what _open_source found of the original. Returns
    the encoder that made it, or None: the job was stopped, or none could."""
    rate = source['rate']
    length = video_edit.output_duration(spec)
    with app.app_context():
        use_gpu = _use_gpu(encoder)
    drawn = _draw_texts(spec, source, out)
    try:
        return _encode_with(app, tracker, spec, source, out, use_gpu, rate, length, drawn, extra)
    finally:
        for path, _, _ in drawn:
            path.unlink(missing_ok=True)


def _draw_texts(spec, source, out):
    """The edit's texts as images beside the file being made: (path, x, y) of each."""
    frame = video_edit.frame_size(spec, source['size']) if spec.get('texts') else None
    drawn = []
    for number, text in enumerate(spec.get('texts', [])):
        image = edit_text.draw(text, frame, transfer=source['color'][1] if source['color'] else None)
        path = out.with_name(f'{out.stem}-text{number}.png')
        image.save(path)
        drawn.append((path, *edit_text.place(text, image, frame)))
    return drawn


def _encode_with(app, tracker, spec, source, out, use_gpu, rate, length, drawn, extra):
    for candidate in video_edit.render_encoders(source['hdr'], use_gpu, source['color']):
        out.unlink(missing_ok=True)
        if tracker.stopped():
            return None
        verdict = render_limits.check(
            spec, source['size'], others={k: v['size'] for k, v in (source.get('others') or {}).items()},
            codec=candidate['video_codec'], ten_bit=source['hdr'],
            tonemapped=bool(source['tonemap'] or any(v['tonemap'] for v in (source.get('others') or {}).values())))
        if verdict.refused:
            # The GPU's render fit and failed, and the CPU's doesn't.
            logger.warning(f"Not rendering the edit of {source['video_id']} with {candidate['name']}: {verdict.message}")
            tracker.keep_log(1, [verdict.message])
            continue
        cmd = video_edit.render_command(
            source['path'], out, spec, video_index=source['video_index'], audio_tracks=len(source['track_names']),
            default_audio=source['default_audio'], encoder=candidate, framerate=rate, color=source['color'],
            track_names=source['track_names'], extra=extra, size=source['size'], others=source.get('others'),
            tonemap=source['tonemap'], input_args=source.get('input_args', ()), text_images=drawn,
            threads=verdict.threads)
        logger.info(f"Rendering the edit of {source['video_id']} with {candidate['name']}")
        logger.debug(f"$ {' '.join(cmd)}")

        def progress(value, kind=candidate['kind']):
            tracker.progress({**value, 'frames': round(length * _rate_value(rate)) if rate else None,
                              'encoder': kind})
        try:
            with util.ffmpeg_listener(progress, tracker.keep_log):
                process = util.run_ffmpeg_with_progress(cmd, length, source['timeout'], None,
                                                        should_stop=tracker.stopped)
        except util.TranscodeCancelled:
            return None
        except sp.TimeoutExpired:
            logger.error(f"Rendering the edit of {source['video_id']} timed out")
            continue
        if process.returncode == 0 and out.exists() and out.stat().st_size > 0:
            last = edit_render.read_progress(app, tracker.job_id) or {}
            tracker.save_render_progress({**last, 'percent': 100, 'encoder': candidate['kind'],
                                          'encoder_name': candidate['video_codec']})
            return candidate
        logger.warning(f"Rendering the edit of {source['video_id']} with {candidate['name']} failed")
    return None


def _render_edit(app, tracker, video_id, spec, tonemap, snapshot, encoder):
    """Render spec into a file beside the video's derived files, then put it in place as
    the crop file. Returns the rebuild that tone maps it and makes its copies, or None
    when it did not get that far (the job is finished then)."""
    with tracker.step('check'):
        source = _open_source(app, video_id)
        if isinstance(source, str):
            tracker.fail_step('check')
            tracker.finish('failed', f'{source} Nothing changed.')
            return None

    paths = app.config['PATHS']
    derived_dir = paths['processed'] / 'derived' / video_id
    derived_dir.mkdir(parents=True, exist_ok=True)
    staging = derived_dir / f'{video_id}-edit.partial.mp4'
    with tracker.step('render', video_edit.describe(spec)):
        with util.video_lock(video_id):
            rendered_with = _encode(app, tracker, spec, source, staging, encoder)

            if rendered_with is None:
                staging.unlink(missing_ok=True)
                if tracker.stopped():
                    tracker.finish('cancelled', 'Cancelled. Nothing changed.')
                else:
                    tracker.fail_step('render', tracker.last_error_line())
                    tracker.finish('failed', 'ffmpeg could not render the edit. Nothing changed.')
                return None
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
                had = info.has_480p, info.has_720p, info.has_1080p
                if tonemap is not _UNSET and source['hdr']:
                    info.tonemap = tonemap or util.TONEMAP_OFF
                    info.sdr_error = None
                info.start_time = None
                info.end_time = None
                info.edit = video_edit.dump(spec)
                # Deletes the old crop file, its SDR copy and transcodes, and commits.
                _reset_derived_videos(video_id, info, derived_dir)
                os.replace(staging, derived_dir / f'{video_id}-cropped.mp4')
                info.has_crop = True
                heights = _wanted_heights(info, paths, *had)  # of what plays now, which may have another shape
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
    the video's editor files: it shows what was cut out, so viewers are never served it.
    An account that can't edit the video, using it in a montage, gets one of the version
    viewers see."""
    video, info, editable, error = _clip_video(video_id)
    if error:
        return error
    paths = current_app.config['PATHS']
    editor_dir = _editor_dir(video)
    out = editor_dir / ('filmstrip.jpg' if editable else f'filmstrip-v{_viewer_stamp(info)}.jpg')
    if not out.exists():
        if editable:
            source = paths['processed'] / 'video_links' / f'{video.video_id}{video.extension}'
            if not source.exists():
                source = remote_storage.media_source(source, 'video', video.video_id, 'original')
            duration = info.duration or 0
        else:
            source, duration = util.playback_source(info, paths['processed'])
            _drop_old(editor_dir, 'filmstrip-v*.jpg')
        if duration <= 0:
            return jsonify({'message': 'The video has no known length'}), 400
        editor_dir.mkdir(parents=True, exist_ok=True)
        tonemap = None
        if info.is_hdr and (editable or not info.has_sdr):
            tonemap = info.tonemap_operator or util.resolve_tonemap_default(
                _transcoding_settings(paths).get('tonemap_default', 'auto'))
        made = _make_filmstrip(source, out, duration, tonemap, info) or (tonemap and _make_filmstrip(source, out, duration, None, info))
        if not made:
            return jsonify({'message': 'ffmpeg could not make the filmstrip; see the server log'}), 500
    response = send_file(out, mimetype='image/jpeg', conditional=True)
    response.headers['Cache-Control'] = 'private, max-age=86400'
    return response


def _drop_old(folder, pattern):
    for path in folder.glob(pattern) if folder.is_dir() else ():
        path.unlink(missing_ok=True)


def _viewer_extract(video, info):
    """_audio_extract of the version viewers see."""
    folder = _editor_dir(video)
    path = folder / f'{video.video_id}-audio-v{_viewer_stamp(info)}.mp3'
    if not path.exists():
        folder.mkdir(parents=True, exist_ok=True)
        _drop_old(folder, f'{video.video_id}-audio-v*')
        source, _ = util.playback_source(info, current_app.config['PATHS']['processed'])
        if not util.create_audio_extract(source, path):
            return None
    return path


def _make_filmstrip(source, out, duration, tonemap, info):
    made = util.create_filmstrip(source, out, duration, _FILMSTRIP_FRAMES, _FILMSTRIP_SIZE, tonemap=tonemap,
                                 assume_pq=bool(tonemap) and util.stream_needs_pq_assumed(info.vcodec))
    if not made:
        logger.warning(f'Could not make the filmstrip of {info.video_id}')
    return made


@api.route('/api/video/<video_id>/peaks', methods=['GET'])
@require_perm(P.EDIT_OWN, P.EDIT_ANY)
def audio_peaks(video_id):
    """The loudness of the uncut original across its length, for the timeline's
    waveform: {peaks: _PEAK_BARS numbers from 0 to 1, the loudest sample in each equal
    stretch}. ?track=n is that audio track alone. Read from the audio extract, so the
    browser decodes none of it; made on first request and kept beside it. As with the
    filmstrip, one who can't edit the video gets those of the version viewers see."""
    video, info, editable, error = _clip_video(video_id)
    if error:
        return error
    track = request.args.get('track') if editable else None
    if track is not None:
        if not track.isdigit() or int(track) >= max(len(info.audio_streams), 1):
            return jsonify({'message': 'No such audio track'}), 404
        track = int(track)
    extract = _audio_extract(video, track) if editable else _viewer_extract(video, info)
    if extract is None:
        return jsonify({'message': 'ffmpeg could not read the audio; see the server log'}), 500
    out = extract.with_name(extract.stem + '-peaks.json')
    if not out.exists():
        peaks = _read_peaks(extract, _clip_length(info, editable))
        if peaks is None:
            return jsonify({'message': 'ffmpeg could not read the audio; see the server log'}), 500
        tmp = out.with_name(f'{out.stem}.{os.urandom(4).hex()}.json')
        tmp.write_text(json.dumps({'peaks': peaks}))
        os.replace(tmp, out)
    response = send_file(out, mimetype='application/json', conditional=True)
    response.headers['Cache-Control'] = 'private, max-age=86400'
    return response


_PEAK_RATE = 22050  # the extract's own sample rate
_EMPTY_EXTRACT_BYTES = 512  # an extract smaller than this holds no sound, only its header


def _read_peaks(extract, duration):
    """_PEAK_BARS peaks of the extract, decoded to 16-bit samples a stretch at a time.
    All 0 for a video with no sound; None when ffmpeg could not read the extract."""
    import array
    import tempfile
    total = max(int(duration * _PEAK_RATE), _PEAK_BARS)
    per_bar = total / _PEAK_BARS
    cmd = ['ffmpeg', '-v', 'error', '-i', str(extract), '-ac', '1', '-ar', str(_PEAK_RATE),
           '-f', 's16le', '-acodec', 'pcm_s16le', '-']
    errors = tempfile.TemporaryFile()
    process = sp.Popen(util.background_priority(cmd), stdout=sp.PIPE, stderr=errors)
    peaks = []
    decoded = False
    try:
        for bar in range(_PEAK_BARS):
            want = int((bar + 1) * per_bar) - int(bar * per_bar)
            data = process.stdout.read(want * 2)
            if len(data) < 2:
                peaks.append(0)
                continue
            decoded = True
            samples = array.array('h')
            samples.frombytes(data[:len(data) // 2 * 2])
            peaks.append(round(max(max(samples), -min(samples)) / 32768, 3))
    finally:
        process.stdout.close()
        process.kill()
        process.wait()
        errors.seek(0)
        reason = errors.read().decode('utf-8', 'replace').strip()[-500:]
        errors.close()
    # An audio track with nothing in it (some recorders write one when nothing played)
    # makes an extract that is only a header, which ffmpeg refuses to open.
    if not decoded and extract.stat().st_size >= _EMPTY_EXTRACT_BYTES:
        logger.error(f'Could not read the peaks of {extract}: {reason}')
        return None
    return peaks
