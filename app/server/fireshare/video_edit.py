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

More is written only when it is used, so an edit without it is kept as it always was:

    "frame": {"shape": "9:16", "mode": "fill" | "fit"}     the shape of the whole edit
    "texts": [{"id", "text", "x", "y", "align", "size", "color", "back", "start", "end", "fade"}]
    on a segment: "speed": 0.25 to 4, "focus": 0 to 1, "source": another video's id

"fill" crops each segment's picture to the shape around its focus, how far across (or
down) the picture the middle of what is kept lies; "fit" shows all of it over a blurred
copy. A text's x and y are shares of the frame, its size is in pixels of a frame whose
shorter side is 1080, and its times are seconds of the edit. A segment with a source is
cut from that video instead: such an edit is a montage, which has no one original to
replace and is only ever saved as a new video.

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
import re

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
MIN_SPEED = 0.25
MAX_SPEED = 4.0
# The shapes the editor offers, as width over height.
SHAPES = {'16:9': 16 / 9, '9:16': 9 / 16, '1:1': 1.0, '4:5': 4 / 5}
MAX_TEXTS = 30
MAX_TEXT_LENGTH = 300
# A text's size, in pixels of a frame whose shorter side is TEXT_BASE.
TEXT_BASE = 1080
MIN_TEXT_SIZE = 24
MAX_TEXT_SIZE = 160
MIN_TEXT_TIME = 0.1
TEXT_BACKS = ('none', 'outline', 'box')
TEXT_ALIGNS = ('left', 'center', 'right')
# How long a text takes to fade in, and out, in seconds.
TEXT_FADE = 0.3
# The largest a reshaped picture's shorter side is made.
_MAX_SIDE = 2160
_COLOR_RE = re.compile(r'^#[0-9a-fA-F]{6}$')
# Times are kept to the millisecond.
_PRECISION = 3


class EditError(ValueError):
    """An edit list that can't be rendered, with a message for the editor."""


def _number(value, what):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise EditError(f'{what} must be a number')
    return float(value)


def source_ids(raw):
    """The other videos an edit as the editor sent it takes segments from, in order."""
    segments = raw.get('segments') if isinstance(raw, dict) else None
    found = {}
    for segment in segments if isinstance(segments, list) else []:
        source = segment.get('source') if isinstance(segment, dict) else None
        if isinstance(source, str) and source:
            found[source] = None
    return list(found)


def is_montage(edit):
    return any(s.get('source') for s in edit['segments'])


def normalize(raw, duration, audio_tracks, size=None, others=None):
    """The edit in raw, checked against the video and put in canonical form.

    duration is the original's length in seconds, audio_tracks how many audio tracks
    it has, size its (width, height) and others the lengths, by id, of the other videos
    it may take segments from. Raises EditError when the edit can't be rendered as it is.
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
        source = seg.get('source') or None
        if source is not None and (not isinstance(source, str) or source not in (others or {})):
            raise EditError(f'The video segment {number} was cut from is gone')
        longest = others[source] if source else duration
        # A point a frame past either end is the end itself.
        start = min(max(start, 0.0), longest)
        end = min(max(end, 0.0), longest)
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
        speed = _number(seg.get('speed', 1), f'Segment {number} speed')
        if not MIN_SPEED <= speed <= MAX_SPEED:
            raise EditError(f'Segment {number} speed must be between {MIN_SPEED:g} and {MAX_SPEED:g}')
        focus = min(max(_number(seg.get('focus', 0.5), f'Segment {number} position'), 0.0), 1.0)
        for key, value, usual in (('speed', round(speed, _PRECISION), 1), ('focus', round(focus, _PRECISION), 0.5),
                                  ('source', source, None)):
            if value != usual:
                segments[-1][key] = value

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

    edit = {'segments': segments, 'transitions': transitions, 'audio': _normalize_audio(raw.get('audio'), audio_tracks)}
    if edit['audio'] and is_montage(edit):
        # The other videos have no tracks to line up with this one's.
        edit['audio']['keep_originals'] = False
    frame = _normalize_frame(raw.get('frame'), size)
    if frame:
        edit['frame'] = frame
    texts = _normalize_texts(raw.get('texts'), output_duration(edit))
    if texts:
        edit['texts'] = texts
    return edit


def _same_shape(a, b):
    """Whether two shapes (width over height) are the same, but for a rounded edge."""
    return abs(a / b - 1) < 0.01


def _normalize_frame(raw, size):
    if raw is None:
        return None
    if not isinstance(raw, dict) or raw.get('shape') not in SHAPES:
        raise EditError('Unknown frame shape')
    mode = raw.get('mode', 'fill')
    if mode not in ('fill', 'fit'):
        raise EditError(f'Unknown way to fit the frame: {mode}')
    # The shape the video already has changes nothing.
    if size and size[0] and size[1] and _same_shape(SHAPES[raw['shape']], size[0] / size[1]):
        return None
    return {'shape': raw['shape'], 'mode': mode}


def _normalize_texts(raw, length):
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise EditError('texts must be a list')
    if len(raw) > MAX_TEXTS:
        raise EditError(f'An edit can have at most {MAX_TEXTS} texts')
    texts = []
    for number, text in enumerate(raw, start=1):
        if not isinstance(text, dict) or not isinstance(text.get('text'), str):
            raise EditError(f'Text {number} must be an object with a text')
        style = normalize_text_style(text)
        start = max(_number(text.get('start', 0), f'Text {number} start'), 0.0)
        end = min(_number(text.get('end', length), f'Text {number} end'), length)
        # One with nothing in it, or past the end of the edit since it got shorter, is
        # not an error: there is just nothing of it to draw.
        if not style['text'] or end - start < MIN_TEXT_TIME:
            continue
        text_id = text.get('id')
        texts.append({
            **style,
            'id': text_id[:32] if isinstance(text_id, str) and text_id else str(number),
            'x': round(min(max(_number(text.get('x', 0.5), f'Text {number} x'), 0.0), 1.0), 4),
            'y': round(min(max(_number(text.get('y', 0.5), f'Text {number} y'), 0.0), 1.0), 4),
            'start': round(start, _PRECISION),
            'end': round(end, _PRECISION),
            'fade': text.get('fade', True) is not False,
        })
    return texts


def normalize_text_style(raw):
    """What a text looks like, from raw: its words, size, colour, what is behind it and
    which way its lines are set."""
    text = raw.get('text') if isinstance(raw.get('text'), str) else ''
    text = '\n'.join(line.rstrip() for line in text.replace('\r\n', '\n').replace('\t', ' ').strip('\n').split('\n'))
    if len(text) > MAX_TEXT_LENGTH:
        raise EditError(f'A text can be at most {MAX_TEXT_LENGTH} characters long')
    color = raw.get('color', '#FFFFFF')
    if not isinstance(color, str) or not _COLOR_RE.match(color):
        raise EditError('A text color must look like #FFFFFF')
    back = raw.get('back', 'outline')
    align = raw.get('align', 'center')
    if back not in TEXT_BACKS or align not in TEXT_ALIGNS:
        raise EditError('Unknown text style')
    size = min(max(_number(raw.get('size', 64), 'Text size'), MIN_TEXT_SIZE), MAX_TEXT_SIZE)
    return {'text': text if text.strip() else '', 'size': round(size), 'color': color.upper(), 'back': back, 'align': align}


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
    """How long a segment plays, at its speed."""
    return (segment['out'] - segment['in']) / segment.get('speed', 1)


def source_length(edit):
    """How many seconds of video its segments are cut from."""
    return sum(s['out'] - s['in'] for s in edit['segments'])


def stream_size(stream):
    """The (width, height) a video stream (ffprobe's) plays at, turned the way a phone's
    recording says it is to be, or None."""
    width, height = (stream or {}).get('width'), (stream or {}).get('height')
    if not width or not height:
        return None
    turned = (stream.get('tags') or {}).get('rotate')
    for side in stream.get('side_data_list') or []:
        turned = side.get('rotation', turned)
    try:
        sideways = round(float(turned or 0)) % 180 != 0
    except (TypeError, ValueError):
        sideways = False
    return (height, width) if sideways else (width, height)


def frame_size(edit, size):
    """The (width, height) the edit of a video of this size comes out at: even, and with
    the video's shorter side for the frame's, when it has one."""
    width, height = size
    frame = edit.get('frame')
    if frame:
        shape = SHAPES[frame['shape']]
        side = min(width, height, _MAX_SIDE)
        width, height = (side * shape, side) if shape >= 1 else (side, side / shape)
        return round(width / 2) * 2, round(height / 2) * 2
    return int(width) // 2 * 2, int(height) // 2 * 2


def output_duration(edit):
    """How long the rendered edit plays, in seconds: its segments, less the overlap of
    each transition."""
    return max(sum(_length(s) for s in edit['segments']) - sum(t['duration'] for t in edit['transitions']), 0.0)


def played_at(edit, at):
    """Where second `at` of the original is in the rendered edit, or None when it was cut.
    The first place, when the edit plays it more than once."""
    begins = 0
    for i, segment in enumerate(edit['segments']):
        if not segment.get('source') and segment['in'] <= at <= segment['out']:
            return begins + (at - segment['in']) / segment.get('speed', 1)
        begins += _length(segment)
        if i < len(edit['transitions']):
            begins -= edit['transitions'][i]['duration']
    return None


def original_at(edit, at):
    """The second of the original that the rendered edit plays at `at`. Where a transition
    shows two at once, the one it goes to."""
    begins, last = 0, len(edit['segments']) - 1
    for i, segment in enumerate(edit['segments']):
        after = begins + _length(segment)
        if i < last:
            after -= edit['transitions'][i]['duration']
        if at < after or i == last:
            return min(segment['in'] + max(at - begins, 0) * segment.get('speed', 1), segment['out'])
        begins = after


def is_crop(edit):
    """Whether the edit is a plain crop: one segment of the original, playing its audio,
    with nothing done to the picture."""
    segment = edit['segments'][0]
    return (len(edit['segments']) == 1 and edit['audio'] is None and segment['audio']
            and not segment.get('source') and segment.get('speed', 1) == 1
            and not edit.get('frame') and not edit.get('texts'))


def only(edit, index):
    """The edit that plays just one of this one's segments, for saving each as its own
    video. The transitions into and out of it go with its neighbours, and a text stays
    where it was over the picture."""
    piece = {**edit, 'segments': [edit['segments'][index]], 'transitions': []}
    start = sum(_length(s) for s in edit['segments'][:index]) - sum(t['duration'] for t in edit['transitions'][:index])
    length = _length(edit['segments'][index])
    texts = [{**t, 'start': round(max(t['start'] - start, 0.0), _PRECISION),
              'end': round(min(t['end'] - start, length), _PRECISION)} for t in edit.get('texts', [])]
    piece.pop('texts', None)
    texts = [t for t in texts if t['end'] - t['start'] >= MIN_TEXT_TIME]
    return {**piece, 'texts': texts} if texts else piece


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
                     'obs audio handler', 'iso media file produced by google inc.')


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
    videos = len({s.get('source') for s in edit['segments']})
    parts = [f"Cut {count} segment{'s' if count != 1 else ''}" + (f' from {videos} videos' if videos > 1 else '')]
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
    if any(s.get('speed', 1) != 1 for s in edit['segments']):
        parts.append('changed the speed')
    if edit.get('frame'):
        parts.append(f"made it {edit['frame']['shape']}")
    texts = len(edit.get('texts', []))
    if texts:
        parts.append(f"put {texts} text{'s' if texts != 1 else ''} on it")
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


def _tempo(speed):
    """The filters that play sound at this speed without changing its pitch. Each step is
    held between half and double: one atempo can't go slower, and drops samples past it."""
    steps = []
    while speed > 2:
        steps.append(2.0)
        speed /= 2
    while speed < 0.5:
        steps.append(0.5)
        speed *= 2
    if speed != 1:
        steps.append(speed)
    return ''.join(f'atempo={step:.6g},' for step in steps)


def _segment_audio(graph, input_index, segment, edit, audio_tracks, default_audio, label, length):
    """Add to graph the filters that make one segment's audio, exactly length seconds
    long, as [label]."""
    pad = f"{_tempo(segment.get('speed', 1))}apad,atrim=end={length:.6f},asetpts=PTS-STARTPTS"
    # What the sound is set to is about the original's own tracks: another video's
    # segment plays the sound that video has.
    audio = None if segment.get('source') else edit['audio']
    if not segment['audio'] or not audio_tracks:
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


def _join(graph, labels, lengths, transitions, kind, prefix, timebase=None):
    """Join the streams in labels (each lengths[i] seconds) with the transitions, as
    video (kind 'v') or audio (kind 'a'). Returns the output's label. timebase is the
    video streams' own, when they were held to a frame rate."""
    # concat always answers in microseconds, and an xfade after it refuses a next
    # segment in any other time base: put what it joined back in the segments' own.
    rebase = f',settb={timebase}' if timebase and kind == 'v' else ''
    current, total = labels[0], lengths[0]
    for number, transition in enumerate(transitions):
        nxt = labels[number + 1]
        out = f'{prefix}{number}'
        overlap = transition['duration']
        if transition['type'] == 'cut':
            graph.append(f"[{current}][{nxt}]concat=n=2:v={1 if kind == 'v' else 0}:a={1 if kind == 'a' else 0}{rebase}[{out}]")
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


_DIM = 0.7  # how bright the blurred copy behind a fitted picture is


def _place(graph, stream, label, size, shape, mode, focus, pixel):
    """Add to graph the filters that put the picture of stream (its shape width over
    height, None when unknown) into a frame of size, as [label]."""
    width, height = size
    ratio = width / height
    end = f'setsar=1,format={pixel}[{label}]'
    if shape and _same_shape(shape, ratio):
        graph.append(f'{stream}scale={width}:{height},{end}')
        return
    if mode == 'fill':
        # Only one side is cropped; along the other the window is the whole picture, and
        # the clip leaves it at the edge.
        graph.append(f"{stream}crop=w='min(iw,ih*{ratio:.6f})':h='min(ih,iw/{ratio:.6f})'"
                     f":x='clip(iw*{focus:.4f}-ow/2,0,iw-ow)':y='clip(ih*{focus:.4f}-oh/2,0,ih-oh)',"
                     f'scale={width}:{height},{end}')
        return
    # The copy is blurred small: it costs next to nothing, and nobody can tell.
    small = f'{max(width // 8 // 2 * 2, 2)}:{max(height // 8 // 2 * 2, 2)}'
    middle = '(minval+maxval)/2'
    dim = f"lutyuv=y='(val-minval)*{_DIM}+minval':u='(val-{middle})*{_DIM}+{middle}':v='(val-{middle})*{_DIM}+{middle}'"
    overlay = 'yuv420p10' if '10' in pixel else 'yuv420'
    graph.append(f'{stream}format={pixel},split[{label}b][{label}f]')
    graph.append(f'[{label}b]scale={small}:force_original_aspect_ratio=increase,crop={small},gblur=sigma=4,{dim},'
                 f'scale={width}:{height},setsar=1[{label}bb]')
    graph.append(f'[{label}f]scale={width}:{height}:force_original_aspect_ratio=decrease:force_divisible_by=2,'
                 f'setsar=1[{label}ff]')
    graph.append(f'[{label}bb][{label}ff]overlay=(W-w)/2:(H-h)/2:format={overlay},{end}')


def render_command(source, out_path, edit, *, video_index, audio_tracks, default_audio, encoder,
                   framerate=None, color=None, track_names=None, extra=(), size=None, others=None,
                   tonemap=None, input_args=(), text_images=(), threads=None):
    """The ffmpeg command that renders the edit of source into out_path.

    video_index is the source's video stream (absolute index), audio_tracks how many
    audio tracks it has, default_audio the one it plays (counted among the audio
    tracks). encoder is one of RENDER_ENCODERS' entries. framerate (an ffmpeg rate
    such as "60/1") holds every segment to the source's rate, which xfade needs.
    color is the source's (primaries, transfer, matrix) for an HDR source, kept on the
    output so it stays HDR. track_names name the original tracks kept beside the edit's.
    extra are output options to add, such as library_video.unique_args().

    size is the source's (width, height), needed for a frame, a text or a montage. others
    are a montage's other videos by id, each {path, video_index, audio_tracks,
    default_audio, size, tonemap}; tonemap is the filter that turns that video (or, given
    as its own argument, the source) into SDR, when the edit is SDR and it isn't, and
    input_args what those filters need set up. text_images are the edit's texts drawn by
    edit_text, as (path, x, y) in the same order.

    threads is how many each decoder, the filters and a CPU encoder may use, for a server
    short of memory (render_limits.check); None leaves it to ffmpeg.
    """
    cmd = ['ffmpeg', '-v', 'warning', '-nostats', '-y', *input_args]
    held = ['-threads', str(threads)] if threads else []
    if threads:
        cmd += ['-filter_complex_threads', str(threads)]
        encoder = _held_encoder(encoder, threads)
    own = {'path': source, 'video_index': video_index, 'audio_tracks': audio_tracks, 'default_audio': default_audio,
           'size': size, 'tonemap': tonemap}
    sources = [(others or {})[s['source']] if s.get('source') else own for s in edit['segments']]
    montage = is_montage(edit)
    frame = edit.get('frame')
    if (montage or frame or any(s.get('speed', 1) != 1 for s in edit['segments'])) and not _rate(framerate):
        framerate = '30/1'  # held to some rate: these need one
    rate = _rate(framerate)
    out_size = frame_size(edit, size) if size and (montage or frame or edit.get('texts')) else None
    # Each segment lasts a whole number of frames, and its sound exactly as long. A
    # segment's picture is otherwise whatever frames fall inside its times, up to a
    # frame more or less than its sound, and over many segments the two drift apart.
    lengths = [_frames(_length(s), rate) / rate if rate else _length(s) for s in edit['segments']]
    for segment, length, src in zip(edit['segments'], lengths, sources):
        speed = segment.get('speed', 1)
        # A seek on each input, so ffmpeg reads only the segment rather than decoding
        # the whole file once for every segment. It is frame-accurate when transcoding.
        # Read a little past the end, for the trim below to find its last frame.
        margin = 2 / rate if rate else 0
        if src is not own or speed != 1:
            margin = max(margin, 0.1)  # two frames of a video at another rate
        cmd += [*held, '-ss', f"{segment['in']:.6f}", '-t', f'{length * speed + margin:.6f}', '-i', str(src['path'])]
    for text, (path, _, _) in zip(edit.get('texts', []), text_images):
        cmd += ['-loop', '1', '-framerate', framerate or '30/1', '-t', f"{text['end'] - text['start']:.6f}", '-i', str(path)]

    graph = []
    has_transition = any(t['type'] != 'cut' for t in edit['transitions'])
    pixel = encoder['pix_fmt']
    # The rate is given again after setpts: ffmpeg 7.0 and 7.1 forget it there,
    # and then xfade refuses the segment and concat's video is encoded at 25 fps.
    hold = f'fps={framerate},setpts=PTS-STARTPTS,fps={framerate}'
    for index, length in enumerate(lengths):
        segment, src = edit['segments'][index], sources[index]
        speed = segment.get('speed', 1)
        if speed != 1 or montage:
            # Its last frame is held for the few the timing may leave it short.
            chain = (f"settb=AVTB,setpts=(PTS-STARTPTS)/{speed:g},{hold},"
                     f'tpad=stop_mode=clone:stop_duration=0.2,trim=end_frame={_frames(length, rate)}')
        elif rate:
            # Held to the source's rate (xfade needs both inputs at the same rate and time
            # base), then cut to the segment's frames.
            chain = f'settb=AVTB,{hold},trim=end_frame={_frames(length, rate)}'
        elif has_transition:
            chain = 'settb=AVTB,setpts=PTS-STARTPTS'
        else:
            chain = 'setpts=PTS-STARTPTS'
        if src['tonemap']:
            chain += f",{src['tonemap']}"
        stream = f"[{index}:{src['video_index']}]{chain},"
        if out_size and (montage or frame):
            shape = src['size'][0] / src['size'][1] if src['size'] else None
            _place(graph, stream, f'v{index}', out_size, shape, frame['mode'] if frame else 'fit',
                   segment.get('focus', 0.5), pixel)
        else:
            graph.append(f'{stream}format={pixel}[v{index}]')
    # fps leaves each segment in a time base of one frame.
    timebase = '/'.join(reversed(framerate.split('/'))) if rate and has_transition else None
    video_out = _join(graph, [f'v{i}' for i in range(len(lengths))], lengths, edit['transitions'], 'v', 'vj',
                      timebase=timebase)
    for number, (text, (_, x, y)) in enumerate(zip(edit.get('texts', []), text_images)):
        # Its colours are written in the video's own matrix, or they come out a little off.
        matrix = 'bt2020' if color else 'bt709'
        still = 'format=rgba'
        length = text['end'] - text['start']
        if text['fade']:
            fade = min(TEXT_FADE, length / 2)
            still += f',fade=t=in:st=0:d={fade:.3f}:alpha=1,fade=t=out:st={length - fade:.3f}:d={fade:.3f}:alpha=1'
        still += f',scale=out_color_matrix={matrix}:out_range=tv,format={"yuva420p10le" if "10" in pixel else "yuva420p"}'
        graph.append(f"[{len(sources) + number}:v]trim=end={length:.6f},{still},"
                     f"setpts=PTS-STARTPTS+{text['start']:.6f}/TB[t{number}]")
        overlay = 'yuv420p10' if '10' in pixel else 'yuv420'
        graph.append(f"[{video_out}][t{number}]overlay={x}:{y}:eof_action=pass:format={overlay}:"
                     f"enable='between(t,{text['start']:.6f},{text['end']:.6f})'[tv{number}]")
        video_out = f'tv{number}'
    # The encoders want even dimensions; a source with an odd edge loses one line.
    graph.append(f'[{video_out}]scale=trunc(iw/2)*2:trunc(ih/2)*2,format={pixel}[vout]')

    maps = ['-map', '[vout]']
    titles = []
    if any(src['audio_tracks'] for src in sources):
        labels = []
        for index, segment in enumerate(edit['segments']):
            _segment_audio(graph, index, segment, edit, sources[index]['audio_tracks'], sources[index]['default_audio'],
                           f'a{index}', lengths[index])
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
                    tempo = _tempo(edit['segments'][index].get('speed', 1))
                    graph.append(f"[{index}:a:{track}]{_AUDIO_FORMAT},{tempo}apad,atrim=end={lengths[index]:.6f},"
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
    cmd += [*extra, '-max_muxing_queue_size', '4096', '-movflags', '+faststart', '-f', 'mp4', str(out_path)]
    return cmd


def _held_encoder(encoder, threads):
    """The encoder with its own threads held to this many. x265 takes no notice of -threads
    for its pool, or for how many frames it works on at once."""
    if encoder['kind'] != 'cpu':
        return encoder
    args = list(encoder['args'])
    if '-x265-params' in args:
        args[args.index('-x265-params') + 1] += f':pools={threads}:frame-threads=1'
    else:
        args += ['-threads', str(threads)]
    return {**encoder, 'args': args}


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
