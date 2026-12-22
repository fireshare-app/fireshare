"""The video editor's edit list: what it may hold, and the ffmpeg run that renders it.

An edit is the segments of the original to keep, in the order they play, the
transition between each pair, and what to do with the audio:

    {
      "segments": [{"id": "a", "name": "Kickoff save", "in": 72.4, "out": 91.05, "audio": true}, ...],
      "transitions": [{"type": "fade", "duration": 0.5, "audio": true}, ...],   # one fewer
      "audio": null | {"mode": "mix" | "one",
                       "tracks": [{"index": 0, "on": true, "db": 0.0}, ...],   # every audio track
                       "one": 0, "loudnorm": false, "keep_originals": false}
    }

Times are seconds of the original. A transition of type "cut" joins two segments
with no overlap; the others are ffmpeg xfade transitions, which overlap the end of
one segment with the start of the next for their duration. "audio": null plays the
track the original plays; a segment's "audio": false silences it.

An edit that is one segment with the original's audio is a plain crop, and is saved
as one (VideoInfo.start_time / end_time), which ffmpeg cuts by stream copy in
seconds. Anything else is rendered: every segment is read with its own input seek,
joined with xfade / acrossfade, and encoded once.
"""
import json
import math

# The transitions the editor offers, by their xfade name. Every one of these is in
# FFmpeg 4.4 and later; "cut" is ours, for no transition at all.
TRANSITIONS = (
    'cut', 'fade', 'fadeblack', 'fadewhite', 'dissolve', 'fadegrays', 'wipeleft', 'wiperight',
    'slideleft', 'slideright', 'smoothleft', 'circleopen', 'circleclose', 'radial', 'pixelize',
    'zoomin', 'hblur', 'squeezeh',
)

MAX_SEGMENTS = 50
# The shortest segment, and the shortest and longest transition, in seconds.
MIN_SEGMENT = 0.5
MIN_TRANSITION = 0.1
MAX_TRANSITION = 5.0
# How far a level may be turned down or up, in dB.
MIN_DB = -30.0
MAX_DB = 12.0
# Times are kept to the millisecond.
_PRECISION = 3


class EditError(ValueError):
    """An edit list that can't be rendered, with a message for the editor."""


def _number(value, what):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise EditError(f'{what} must be a number')
    return float(value)


def normalize(raw, duration, audio_tracks):
    """The edit in raw, checked against the video and put in canonical form.

    duration is the original's length in seconds, audio_tracks how many audio tracks
    it has. Raises EditError when the edit can't be rendered as it is.
    """
    if not isinstance(raw, dict):
        raise EditError('The edit must be an object')
    if not duration or duration <= 0:
        raise EditError('The video has no known length')

    raw_segments = raw.get('segments')
    if not isinstance(raw_segments, list) or not raw_segments:
        raise EditError('The edit needs at least one segment')
    if len(raw_segments) > MAX_SEGMENTS:
        raise EditError(f'An edit can have at most {MAX_SEGMENTS} segments')

    segments = []
    for number, seg in enumerate(raw_segments, start=1):
        if not isinstance(seg, dict):
            raise EditError(f'Segment {number} must be an object')
        start = _number(seg.get('in'), f'Segment {number} in')
        end = _number(seg.get('out'), f'Segment {number} out')
        # A point a frame past either end is the end itself.
        start = min(max(start, 0.0), duration)
        end = min(max(end, 0.0), duration)
        if end - start < MIN_SEGMENT:
            raise EditError(f'Segment {number} must be at least {MIN_SEGMENT:g} seconds long')
        name = seg.get('name')
        name = name.strip()[:80] if isinstance(name, str) else ''
        seg_id = seg.get('id')
        seg_id = seg_id[:32] if isinstance(seg_id, str) and seg_id else str(number)
        segments.append({
            'id': seg_id,
            'name': name,
            'in': round(start, _PRECISION),
            'out': round(end, _PRECISION),
            'audio': seg.get('audio', True) is not False,
        })

    raw_transitions = raw.get('transitions') or []
    if not isinstance(raw_transitions, list):
        raise EditError('transitions must be a list')
    if len(raw_transitions) not in (0, len(segments) - 1):
        raise EditError('There must be one transition between each pair of segments')
    transitions = []
    for number in range(len(segments) - 1):
        tr = raw_transitions[number] if raw_transitions else {'type': 'cut'}
        if not isinstance(tr, dict):
            raise EditError(f'Transition {number + 1} must be an object')
        kind = tr.get('type', 'cut')
        if kind not in TRANSITIONS:
            raise EditError(f'Unknown transition: {kind}')
        if kind == 'cut':
            transitions.append({'type': 'cut', 'duration': 0.0, 'audio': True})
            continue
        length = _number(tr.get('duration', 0.5), f'Transition {number + 1} duration')
        # Half the shorter segment at most, so the transitions at either end of a
        # segment can never overlap each other.
        shorter = min(_length(segments[number]), _length(segments[number + 1]))
        longest = min(MAX_TRANSITION, shorter / 2)
        if length < MIN_TRANSITION or length > longest + 1e-6:
            raise EditError(f'Transition {number + 1} must be between {MIN_TRANSITION:g} and '
                            f'{longest:.2f} seconds long')
        transitions.append({'type': kind, 'duration': round(length, _PRECISION), 'audio': tr.get('audio', True) is not False})

    return {'segments': segments, 'transitions': transitions, 'audio': _normalize_audio(raw.get('audio'), audio_tracks)}


def _normalize_audio(raw, audio_tracks):
    if raw is None or not audio_tracks:
        return None
    if not isinstance(raw, dict):
        raise EditError('audio must be an object')
    mode = raw.get('mode', 'mix')
    if mode not in ('mix', 'one'):
        raise EditError(f'Unknown audio mode: {mode}')
    given = {}
    for track in raw.get('tracks') or []:
        if not isinstance(track, dict):
            raise EditError('Each audio track must be an object')
        index = track.get('index')
        if not isinstance(index, int) or isinstance(index, bool) or not 0 <= index < audio_tracks:
            raise EditError(f'There is no audio track {index}')
        level = _number(track.get('db', 0.0), f'Track {index + 1} level')
        given[index] = {
            'index': index,
            'on': track.get('on', True) is not False,
            'db': round(min(max(level, MIN_DB), MAX_DB), 1),
        }
    # Every track, in order: one left out plays as it is.
    tracks = [given.get(index, {'index': index, 'on': True, 'db': 0.0}) for index in range(audio_tracks)]
    one = raw.get('one', 0)
    if not isinstance(one, int) or isinstance(one, bool) or not 0 <= one < audio_tracks:
        raise EditError(f'There is no audio track {one}')
    return {
        'mode': mode,
        'tracks': tracks,
        'one': one,
        'loudnorm': bool(raw.get('loudnorm', False)),
        'keep_originals': bool(raw.get('keep_originals', False)) and audio_tracks > 0,
    }


def _length(segment):
    return segment['out'] - segment['in']


def output_duration(edit):
    """How long the rendered edit plays, in seconds: its segments, less the overlap of
    each transition."""
    return max(sum(_length(s) for s in edit['segments']) - sum(t['duration'] for t in edit['transitions']), 0.0)


def is_crop(edit):
    """Whether the edit is a plain crop: one segment, playing the original's audio."""
    return len(edit['segments']) == 1 and edit['audio'] is None and edit['segments'][0]['audio']


def crop_times(edit, duration):
    """The (start_time, end_time) crop a plain-crop edit is saved as; None for the
    original's own start or end, so a segment of the whole video is no crop at all."""
    segment = edit['segments'][0]
    start = segment['in'] if segment['in'] > 0.01 else None
    end = segment['out'] if segment['out'] < duration - 0.01 else None
    return start, end


def from_crop(start_time, end_time, duration):
    """The edit a plain crop (or no crop) stands for, for the editor to start from."""
    return {
        'segments': [{
            'id': 'a', 'name': '',
            'in': round(start_time or 0.0, _PRECISION),
            'out': round(end_time if end_time is not None else (duration or 0.0), _PRECISION),
            'audio': True,
        }],
        'transitions': [],
        'audio': None,
    }


def load(text):
    """The edit stored in VideoInfo.edit, or None."""
    if not text:
        return None
    try:
        edit = json.loads(text)
    except ValueError:
        return None
    return edit if isinstance(edit, dict) and edit.get('segments') else None


def dump(edit):
    return json.dumps(edit, separators=(',', ':'), sort_keys=True)


# Handler names muxers write on their own, which name no track.
_GENERIC_HANDLERS = ('soundhandler', 'sound handler', 'audio', 'core media audio', 'applehandler',
                     'iso media file produced by google inc.')


def track_label(stream, index):
    """What to call an audio track: the name the recording gave it (OBS writes the
    names set in its Advanced Audio Properties), else "Track 2"."""
    tags = {k.lower(): v for k, v in ((stream or {}).get('tags') or {}).items()}
    # An MP4 keeps a track's title as its handler name; FFmpeg 7 and later also write
    # it as `name`, and read it back from there.
    for key in ('title', 'name', 'handler_name'):
        name = (tags.get(key) or '').strip()
        if name and name.lower() not in _GENERIC_HANDLERS:
            return name[:40]
    return f'Track {index + 1}'


def describe(edit):
    """One line for the render step that cuts and joins: "Cut 4 segments, joined with
    3 transitions, mixed 3 audio tracks"."""
    count = len(edit['segments'])
    parts = [f"Cut {count} segment{'s' if count != 1 else ''}"]
    joined = sum(1 for t in edit['transitions'] if t['type'] != 'cut')
    if joined:
        parts.append(f"joined with {joined} transition{'s' if joined != 1 else ''}")
    audio = edit['audio']
    if audio:
        if audio['mode'] == 'mix':
            on = sum(1 for t in audio['tracks'] if t['on'])
            parts.append(f"mixed {on} audio track{'s' if on != 1 else ''}" if on > 1 else 'set the audio level')
        else:
            parts.append(f"used audio track {audio['one'] + 1}")
    return ', '.join(parts)


# ── Rendering ─────────────────────────────────────────────────────────────────

_AUDIO_RATE = 48000
_AUDIO_FORMAT = f'aresample={_AUDIO_RATE},aformat=sample_fmts=fltp:channel_layouts=stereo'


def _rate(framerate):
    """An ffmpeg rate such as "60000/1001" as frames a second, or None."""
    try:
        num, den = str(framerate).split('/')
        rate = float(num) / float(den)
    except (ValueError, ZeroDivisionError):
        return None
    return rate if math.isfinite(rate) and rate > 0 else None


def source_rate(stream):
    """The frame rate to edit and render a video stream (ffprobe's) at, as an ffmpeg
    rate such as "60000/1001", or None when ffprobe gives none.

    r_frame_rate is the exact rate of a constant-rate file, and of an interlaced one
    its field rate, twice the average. For a variable-rate file (a phone's, a screen
    recording's) it is the lowest rate that fits every timestamp, which may be 90000/1
    or 1000/1: a render held to that makes thousands of copies of every frame. So it is
    used only up to about twice the average rate, and the average past that."""
    real, average = stream.get('r_frame_rate'), stream.get('avg_frame_rate')
    real_rate, average_rate = _rate(real), _rate(average)
    if real_rate and (not average_rate or real_rate <= average_rate * 2.05):
        return real
    return average if average_rate else None


def _frames(length, rate):
    """length in seconds as a whole number of frames, at least one."""
    return max(1, round(length * rate))


def _segment_audio(graph, input_index, segment, edit, audio_tracks, default_audio, label, length):
    """Add to graph the filters that make one segment's audio, exactly length seconds
    long, as [label]."""
    pad = f'apad,atrim=end={length:.6f},asetpts=PTS-STARTPTS'
    audio = edit['audio']
    if not segment['audio']:
        graph.append(f'anullsrc=r={_AUDIO_RATE}:cl=stereo,atrim=end={length:.6f}[{label}]')
        return
    if audio is None:
        graph.append(f'[{input_index}:a:{default_audio}]{_AUDIO_FORMAT},{pad}[{label}]')
        return
    if audio['mode'] == 'one':
        graph.append(f"[{input_index}:a:{audio['one']}]{_AUDIO_FORMAT},{pad}[{label}]")
        return
    on = [t for t in audio['tracks'] if t['on'] and t['index'] < audio_tracks]
    if not on:
        graph.append(f'anullsrc=r={_AUDIO_RATE}:cl=stereo,atrim=end={length:.6f}[{label}]')
        return
    parts = []
    for track in on:
        part = f"{label}t{track['index']}"
        level = f",volume={track['db']:.1f}dB" if track['db'] else ''
        graph.append(f"[{input_index}:a:{track['index']}]{_AUDIO_FORMAT}{level},{pad}[{part}]")
        parts.append(f'[{part}]')
    if len(parts) == 1:
        graph.append(f'{parts[0]}anull[{label}]')
    else:
        # normalize=0 adds the tracks as they are: amix otherwise divides each by the
        # number of inputs, and three tracks would come out 10 dB quieter.
        graph.append(f"{''.join(parts)}amix=inputs={len(parts)}:duration=longest:normalize=0[{label}]")


def _join(graph, labels, lengths, transitions, kind, prefix):
    """Join the streams in labels (each lengths[i] seconds) with the transitions, as
    video (kind 'v') or audio (kind 'a'). Returns the output's label."""
    current, total = labels[0], lengths[0]
    for number, transition in enumerate(transitions):
        nxt = labels[number + 1]
        out = f'{prefix}{number}'
        overlap = transition['duration']
        if transition['type'] == 'cut':
            graph.append(f"[{current}][{nxt}]concat=n=2:v={1 if kind == 'v' else 0}:a={1 if kind == 'a' else 0}[{out}]")
        elif kind == 'v':
            offset = max(total - overlap, 0)
            graph.append(f"[{current}][{nxt}]xfade=transition={transition['type']}:duration={overlap:.6f}:"
                         f"offset={offset:.6f}[{out}]")
        elif transition['audio']:
            graph.append(f'[{current}][{nxt}]acrossfade=d={overlap:.6f}:c1=tri:c2=tri[{out}]')
        else:
            # No crossfade: the outgoing sound stops where the picture starts to change,
            # so the next segment's sound comes in from its first frame.
            cut = f'{out}c'
            graph.append(f'[{current}]atrim=end={max(total - overlap, 0):.6f}[{cut}]')
            graph.append(f'[{cut}][{nxt}]concat=n=2:v=0:a=1[{out}]')
        current = out
        total += lengths[number + 1] - overlap
    return current


def render_command(source, out_path, edit, *, video_index, audio_tracks, default_audio, encoder,
                   framerate=None, color=None, track_names=None):
    """The ffmpeg command that renders the edit of source into out_path.

    video_index is the source's video stream (absolute index), audio_tracks how many
    audio tracks it has, default_audio the one it plays (counted among the audio
    tracks). encoder is one of RENDER_ENCODERS' entries. framerate (an ffmpeg rate
    such as "60/1") holds every segment to the source's rate, which xfade needs.
    color is the source's (primaries, transfer, matrix) for an HDR source, kept on the
    output so it stays HDR. track_names name the original tracks kept beside the edit's.
    """
    cmd = ['ffmpeg', '-v', 'warning', '-nostats', '-y']
    rate = _rate(framerate)
    # Each segment lasts a whole number of frames, and its sound exactly as long. A
    # segment's picture is otherwise whatever frames fall inside its times, up to a
    # frame more or less than its sound, and over many segments the two drift apart.
    lengths = [_frames(_length(s), rate) / rate if rate else _length(s) for s in edit['segments']]
    for segment, length in zip(edit['segments'], lengths):
        # A seek on each input, so ffmpeg reads only the segment rather than decoding
        # the whole file once for every segment. It is frame-accurate when transcoding.
        # Read a little past the end, for the trim below to find its last frame.
        cmd += ['-ss', f"{segment['in']:.6f}", '-t', f'{length + (2 / rate if rate else 0):.6f}', '-i', str(source)]

    graph = []
    has_transition = any(t['type'] != 'cut' for t in edit['transitions'])
    pixel = encoder['pix_fmt']
    for index, length in enumerate(lengths):
        if rate:
            # Held to the source's rate (xfade needs both inputs at the same rate and time
            # base), then cut to the segment's frames.
            chain = f'settb=AVTB,fps={framerate},setpts=PTS-STARTPTS,trim=end_frame={_frames(length, rate)}'
        elif has_transition:
            chain = 'settb=AVTB,setpts=PTS-STARTPTS'
        else:
            chain = 'setpts=PTS-STARTPTS'
        graph.append(f'[{index}:{video_index}]{chain},format={pixel}[v{index}]')
    video_out = _join(graph, [f'v{i}' for i in range(len(lengths))], lengths, edit['transitions'], 'v', 'vj')
    # The encoders want even dimensions; a source with an odd edge loses one line.
    graph.append(f'[{video_out}]scale=trunc(iw/2)*2:trunc(ih/2)*2,format={pixel}[vout]')

    maps = ['-map', '[vout]']
    titles = []
    if audio_tracks:
        labels = []
        for index, segment in enumerate(edit['segments']):
            _segment_audio(graph, index, segment, edit, audio_tracks, default_audio, f'a{index}', lengths[index])
            labels.append(f'a{index}')
        audio_out = _join(graph, labels, lengths, edit['transitions'], 'a', 'aj')
        if edit['audio'] and edit['audio']['loudnorm']:
            graph.append(f'[{audio_out}]loudnorm=I=-14:TP=-1.5:LRA=11,{_AUDIO_FORMAT}[aout]')
        else:
            graph.append(f'[{audio_out}]anull[aout]')
        maps += ['-map', '[aout]']
        titles.append('Edit')
        if edit['audio'] and edit['audio']['keep_originals']:
            # Each original track, cut and joined like the edit's own, after it.
            for track in range(audio_tracks):
                labels = []
                for index in range(len(edit['segments'])):
                    label = f'k{track}s{index}'
                    graph.append(f"[{index}:a:{track}]{_AUDIO_FORMAT},apad,atrim=end={lengths[index]:.6f},"
                                 f"asetpts=PTS-STARTPTS[{label}]")
                    labels.append(label)
                out = _join(graph, labels, lengths, edit['transitions'], 'a', f'kj{track}')
                maps += ['-map', f'[{out}]']
                titles.append(track_names[track] if track_names and track < len(track_names)
                              else f'Track {track + 1}')

    cmd += ['-filter_complex', ';'.join(graph), *maps]
    cmd += ['-c:v', encoder['video_codec'], *encoder['args']]
    if color:
        primaries, transfer, matrix = color
        cmd += ['-color_primaries', primaries, '-color_trc', transfer, '-colorspace', matrix]
    if titles:
        cmd += ['-c:a', 'aac', '-b:a', '192k']
        for number, title in enumerate(titles):
            cmd += [f'-metadata:s:a:{number}', f'title={title}', f'-metadata:s:a:{number}', f'handler_name={title}']
    cmd += ['-max_muxing_queue_size', '4096', '-movflags', '+faststart', '-f', 'mp4', str(out_path)]
    return cmd


def render_encoders(hdr, use_gpu, color=None):
    """The encoders to try for a render, in order. An HDR source is kept HDR as 10-bit
    HEVC with its colour tags; anything else is 8-bit H.264. Both at a higher quality
    than the transcodes, since the render is the new source they are made from."""
    if hdr:
        x265 = 'repeat-headers=1:hdr-opt=1'
        if color:
            primaries, transfer, matrix = color
            x265 += f':colorprim={primaries}:transfer={transfer}:colormatrix={matrix}'
        cpu = {'name': 'HEVC 10-bit CPU', 'kind': 'cpu', 'video_codec': 'libx265', 'pix_fmt': 'yuv420p10le',
               'args': ['-preset', 'fast', '-crf', '18', '-x265-params', x265, '-pix_fmt', 'yuv420p10le', '-tag:v', 'hvc1']}
        # The filters run in yuv420p10le, which xfade takes; NVENC is handed p010le.
        gpu = {'name': 'HEVC 10-bit NVENC', 'kind': 'gpu', 'video_codec': 'hevc_nvenc', 'pix_fmt': 'yuv420p10le',
               'args': ['-preset', 'p5', '-cq:v', '19', '-profile:v', 'main10', '-pix_fmt', 'p010le', '-tag:v', 'hvc1']}
    else:
        cpu = {'name': 'H.264 CPU', 'kind': 'cpu', 'video_codec': 'libx264', 'pix_fmt': 'yuv420p',
               'args': ['-preset', 'veryfast', '-crf', '17', '-pix_fmt', 'yuv420p']}
        gpu = {'name': 'H.264 NVENC', 'kind': 'gpu', 'video_codec': 'h264_nvenc', 'pix_fmt': 'yuv420p',
               'args': ['-preset', 'p5', '-cq:v', '18', '-pix_fmt', 'yuv420p']}
    return [gpu, cpu] if use_gpu else [cpu]
