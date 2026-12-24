"""Joining a stream's recorded files into one MP4 without room for a second copy of them.

ffmpeg's join needs as much free disk as the recording takes, because the recording can't
go until the whole new file is there. This one needs room for the largest of the recorded
files, a few minutes of the stream each: it moves them into the new file one at a time.

MediaMTX's files (see fmp4.py) hold the encoded frames and, before each second or so of
them, a list of their sizes and times. Those lists say everything an ordinary MP4's index
(its moov) holds, so the new file's index is worked out from them first and written at its
front, with a gap after it for each recorded file. Then each file is copied into its gap,
flushed to the disk, checked by decoding from there, and only then deleted. The bytes
copied are never changed, so nothing is encoded or lost.

Until the last file is in, the new file plays as far as it goes. Where each file belongs is
kept beside it (the plan), so a join that was cut short, by a restart say, carries on.
"""
import json
import math
import os
import shutil
import struct
import subprocess
import sys
from array import array
from itertools import groupby
from pathlib import Path

from . import fmp4
from .fmp4 import Mp4Error, _boxes, _find

# Left free on the disk at every point of a join.
SPARE_BYTES = 256 * 1024 * 1024
_COPY_BYTES = 4 * 1024 * 1024
# How much is decoded to check a file's place in the new one.
_CHECK_SECONDS = 1
# More frames than any encoder puts between where one is decoded and where it is shown.
_REORDERED = 64


class NoRoom(Exception):
    """The disk hasn't room for the next step."""


def _u32(data=b''):
    """Big-endian 32-bit numbers, from a file or to be written to one."""
    out = array('I', data)
    if sys.byteorder == 'little':
        out.byteswap()
    return out


class _Run:
    """Samples (frames) that follow each other in the file: a trun box."""
    __slots__ = ('track', 'time', 'offset', 'sizes', 'durations', 'shifts', 'keys')

    def __init__(self, track, time, offset, sizes, durations, shifts, keys):
        # time: when the first is decoded. shifts: how much later each is shown. keys: which
        # are keyframes, counted from 0.
        self.track, self.time, self.offset = track, time, offset
        self.sizes, self.durations, self.shifts, self.keys = sizes, durations, shifts, keys


def _runs(moof, tracks, moof_at):
    for kind, a, b in _boxes(moof):
        if kind != b'traf':
            continue
        tfhd, tfdt = _find(moof, [b'tfhd'], a, b), _find(moof, [b'tfdt'], a, b)
        if not tfhd or not tfdt:
            raise Mp4Error('A fragment has no time.')
        flags, track_id = struct.unpack_from('>II', moof, tfhd[0])
        if flags & fmp4._BASE_OFFSET:
            raise Mp4Error('Its fragments point into the whole file.')
        track = tracks.get(track_id)
        if track is None:
            raise Mp4Error('A fragment is of no track.')
        at = tfhd[0] + 8 + (4 if flags & fmp4._DESCRIPTION else 0)
        default = {}
        for flag, value in ((fmp4._DEFAULT_DURATION, track.duration), (fmp4._DEFAULT_SIZE, track.size),
                            (fmp4._DEFAULT_FLAGS, track.flags)):
            default[flag] = value
            if flags & flag:
                default[flag] = struct.unpack_from('>I', moof, at)[0]
                at += 4
        time = struct.unpack_from('>Q' if moof[tfdt[0]] == 1 else '>I', moof, tfdt[0] + 4)[0]
        for kind, c, d in _boxes(moof, a, b):
            if kind != b'trun':
                continue
            flags, count = struct.unpack_from('>II', moof, c)
            if not flags & fmp4._DATA_OFFSET:
                raise Mp4Error("A fragment doesn't say where its frames are.")
            offset = moof_at + struct.unpack_from('>i', moof, c + 8)[0]
            at, first_flags = c + 12, None
            if flags & fmp4._FIRST_FLAGS:
                first_flags = struct.unpack_from('>I', moof, at)[0]
                at += 4
            there = [f for f in (fmp4._DURATION, fmp4._SIZE, fmp4._FLAGS, fmp4._COMPOSITION) if flags & f]
            if at + 4 * len(there) * count > d:
                raise Mp4Error('It is damaged.')
            table = _u32(moof[at:at + 4 * len(there) * count])

            def column(flag, otherwise):
                if flag in there:
                    return table[there.index(flag)::len(there)]
                return array('I', [otherwise]) * count
            sample_flags = column(fmp4._FLAGS, default[fmp4._DEFAULT_FLAGS])
            if first_flags is not None and fmp4._FLAGS not in there and count:
                sample_flags[0] = first_flags
            run = _Run(track_id, time, offset, column(fmp4._SIZE, default[fmp4._DEFAULT_SIZE]),
                       column(fmp4._DURATION, default[fmp4._DEFAULT_DURATION]), column(fmp4._COMPOSITION, 0),
                       [i for i, f in enumerate(sample_flags) if not f & fmp4._NOT_A_KEYFRAME])
            yield run
            time += sum(run.durations)


class _Recorded(fmp4.Recording):
    """One recorded file: its header, and where its samples are. `first` to `end` is the
    part of it that holds them."""

    def __init__(self, path):
        self.runs, self.first, self.end = [], None, 0
        super().__init__(path)

    def _add(self, offset, size, moof):
        self.first = offset if self.first is None else self.first
        self.end = offset + size
        for run in _runs(moof, self.tracks, offset):
            if not offset <= run.offset <= run.offset + sum(run.sizes) <= self.end:
                raise Mp4Error('Its frames are not where it says.')
            self.runs.append(run)

    def kind(self):
        """What has to be the same for two files' samples to go under one index."""
        moov = _find(self.header, [b'moov'])
        return [(t.timescale, t.video, self.header[slice(*found)] if found else None) for t, found in
                zip(self.tracks.values(),
                    (_find(self.header, [b'mdia', b'minf', b'stbl', b'stsd'], a, b)
                     for kind, a, b in _boxes(self.header, *moov) if kind == b'trak'))]


class _Table:
    """One track's samples in the new file, as its index lists them."""

    def __init__(self):
        self.start = None
        self.end = 0
        self.sizes, self.durations, self.shifts = array('I'), array('I'), array('I')
        self.keys = array('I')
        self.chunks, self.per_chunk = array('Q'), array('I')

    def add(self, run, time, offset):
        """Samples decoded from `time`, on this track's clock, whose data is `offset` into
        the new file's."""
        if self.start is None:
            self.start = self.end = max(0, time)
        elif time != self.end:
            # An MP4's index has no times, only how long each sample lasts: the last one
            # is held until this one, or cut short when this one is early. No shorter than a
            # tick, so that no two are at the same time; the next to be set right makes up
            # for it.
            last = max(1, self.durations[-1] + time - self.end)
            self.end += last - self.durations[-1]
            self.durations[-1] = last
        self.keys.extend(len(self.sizes) + i + 1 for i in run.keys)
        self.sizes.extend(run.sizes)
        self.durations.extend(run.durations)
        self.shifts.extend(run.shifts)
        self.chunks.append(offset)
        self.per_chunk.append(len(run.sizes))
        self.end += sum(run.durations)

    def shown(self):
        """(when the first frame shows, when the last one is over), from the first sample's
        time. Frames show in another order than they are decoded in when some are predicted
        from later ones (B-frames), by a few places: those at either end are enough."""
        def signed(shift):
            return shift - (1 << 32) if shift >> 31 else shift
        near, time, first = range(min(_REORDERED, len(self.sizes))), 0, None
        for i in near:
            at = time + signed(self.shifts[i])
            first = at if first is None else min(first, at)
            time += self.durations[i]
        time, last = self.end - self.start, 0
        for i in near:
            last = max(last, time + signed(self.shifts[-1 - i]))
            time -= self.durations[-1 - i]
        return max(0, first), last


def _box(kind, *content):
    content = b''.join(content)
    return struct.pack('>I4s', 8 + len(content), kind) + content


def _full(kind, version, *content):
    return _box(kind, bytes([version, 0, 0, 0]), *content)


def _pairs(values):
    """(how many in a row, value) for a table that lists repeats once."""
    out = array('I')
    for value, same in groupby(values):
        out.extend((sum(1 for _ in same), value))
    return out


def _numbers(values):
    return _u32(values.tobytes()).tobytes()


def _index(table, base):
    """The boxes that say where a track's samples are and when, with its data at `base`."""
    stts, ctts = _pairs(table.durations), _pairs(table.shifts)
    stsc, last = array('I'), None
    for i, count in enumerate(table.per_chunk, 1):
        if count != last:
            stsc.extend((i, count, 1))
            last = count
    chunks = array('Q', (base + offset for offset in table.chunks))
    if sys.byteorder == 'little':
        chunks.byteswap()
    out = [_full(b'stts', 0, struct.pack('>I', len(stts) // 2), _numbers(stts))]
    if any(table.shifts):
        out.append(_full(b'ctts', 1, struct.pack('>I', len(ctts) // 2), _numbers(ctts)))
    if len(table.keys) != len(table.sizes):
        out.append(_full(b'stss', 0, struct.pack('>I', len(table.keys)), _numbers(table.keys)))
    out += [_full(b'stsc', 0, struct.pack('>I', len(stsc) // 3), _numbers(stsc)),
            _full(b'stsz', 0, struct.pack('>II', 0, len(table.sizes)), _numbers(table.sizes)),
            _full(b'co64', 0, struct.pack('>I', len(chunks)), chunks.tobytes())]
    return b''.join(out)


def _moov(header, tracks, tables, base):
    """The new file's index: the recorded files' own header, with every sample listed."""
    def whole(a, b):
        return header[a - 8:b]

    # A header's length is a number of ticks, 32 or 64 bits: always written as 64 here.
    def with_length(kind, a, b, skipped, length):
        """The mvhd or mdhd box at `a`, or the tkhd (which has 4 bytes `skipped`)."""
        old = header[a] == 0
        at = a + (12 if old else 20)
        rest = header[at:at + 4 + skipped]
        return _box(kind, b'\x01', header[a + 1:a + 4], bytes(16), rest, struct.pack('>Q', length),
                    header[at + 4 + skipped + (4 if old else 8):b])

    a, b = _find(header, [b'moov'])
    mvhd = _find(header, [b'mvhd'], a, b)
    clock = struct.unpack_from('>I', header, mvhd[0] + (12 if header[mvhd[0]] == 0 else 20))[0] or 1000
    shown = {i: t.shown() for i, t in tables.items()}
    lengths = {i: (t.start + shown[i][1]) / tracks[i].timescale for i, t in tables.items()}
    out = [with_length(b'mvhd', *mvhd, 0, round(max(lengths.values()) * clock))]
    for kind, a, b in _boxes(header, a, b):
        if kind != b'trak':
            continue
        tkhd = _find(header, [b'tkhd'], a, b)
        track_id = struct.unpack_from('>I', header, tkhd[0] + (12 if header[tkhd[0]] == 0 else 20))[0]
        table = tables.get(track_id)
        if table is None:
            continue
        trak = [with_length(b'tkhd', *tkhd, 4, round(lengths[track_id] * clock))]
        if table.start:
            # It starts a little after the other track: nothing, then all of it, from the
            # first frame shown to the end of the last. Rounded up, as a frame that starts
            # when the time is up isn't shown.
            first, last = shown[track_id]
            ticks = tracks[track_id].timescale
            trak.append(_box(b'edts', _full(
                b'elst', 1, struct.pack('>IQqI', 2, round((table.start + first) / ticks * clock), -1, 0x10000),
                struct.pack('>QqI', math.ceil((last - first) / ticks * clock), first, 0x10000))))
        mdia, minf = [], []
        for kind, c, d in _boxes(header, *_find(header, [b'mdia'], a, b)):
            if kind == b'mdhd':
                mdia.append(with_length(b'mdhd', c, d, 0, table.end - table.start))
            elif kind != b'minf':
                mdia.append(whole(c, d))
            else:
                for kind, e, f in _boxes(header, c, d):
                    minf.append(whole(e, f) if kind != b'stbl' else _box(
                        b'stbl', whole(*_find(header, [b'stsd'], e, f)), _index(table, base)))
                mdia.append(_box(b'minf', *minf))
        out.append(_box(b'trak', *trak, _box(b'mdia', *mdia)))
    return _box(b'moov', *out)


def plan(paths):
    """(the new file's front, its pieces) for these recorded files, in order. A piece is
    {path, from, size, to, at, streams}: which bytes of which file go where, the second of
    the video they start at, and whether picture, sound or both are there. Mp4Error when they can't go in one file as they are: the streamer
    came back with other settings, say."""
    tables, pieces, first, size, end = {}, [], None, 0, 0.0
    for path in paths:
        recorded = _Recorded(path)
        if not recorded.runs:
            # The stream stopped within its first second: a header, and nothing in it.
            pieces.append({'path': str(path), 'from': 0, 'size': 0, 'to': size, 'at': end, 'streams': 0})
            continue
        if first is None:
            first = recorded
            tables = {i: _Table() for i in first.tracks}
        elif recorded.kind() != first.kind() or list(recorded.tracks) != list(first.tracks):
            raise Mp4Error('The stream changed its video or audio settings.')
        # The video carries on where the last file's ended. The sound is as far from it
        # as it was in this file.
        lead = next((r for r in recorded.runs if recorded.tracks[r.track].video), recorded.runs[0])
        scale = recorded.tracks[lead.track].timescale
        shift = tables[lead.track].end / scale - lead.time / scale if pieces and tables[lead.track].sizes else 0.0
        at = lead.time / scale + shift
        for run in recorded.runs:
            tables[run.track].add(run, run.time + round(shift * recorded.tracks[run.track].timescale),
                                  size + run.offset - recorded.first)
        soon = lead.time / scale + _CHECK_SECONDS / 2
        streams = {recorded.tracks[r.track].video for r in recorded.runs
                   if r.sizes and r.time / recorded.tracks[r.track].timescale < soon}
        pieces.append({'path': str(path), 'from': recorded.first, 'size': recorded.end - recorded.first,
                       'to': size, 'at': at, 'streams': len(streams)})
        size += recorded.end - recorded.first
        end = tables[lead.track].end / scale
    tables = {i: t for i, t in tables.items() if t.sizes}
    if not tables:
        raise Mp4Error('There is nothing in it.')
    ftyp = _box(b'ftyp', b'isom', struct.pack('>I', 0x200), b'isomiso2mp41')
    # The index is as long wherever the data starts, so its length says where that is.
    base = len(ftyp) + len(_moov(first.header, first.tracks, tables, 0)) + 16
    front = ftyp + _moov(first.header, first.tracks, tables, base) + struct.pack('>I4sQ', 1, b'mdat', 16 + size)
    for piece in pieces:
        piece['to'] += base
    return front, pieces


def _flush(f):
    f.flush()
    os.fsync(f.fileno())


def _room_for(size, folder):
    free = shutil.disk_usage(folder).free
    if free < size + SPARE_BYTES:
        raise NoRoom(f'{size:,} bytes are needed with {SPARE_BYTES:,} to spare, and {free:,} are free')


def begin(paths, out, plan_file):
    """Write the front of the new file, and the plan. Nothing is moved yet."""
    front, pieces = plan(paths)
    _room_for(len(front) + max(p['size'] for p in pieces), out.parent)
    with open(out, 'wb') as f:
        f.write(front)
        _flush(f)
    tmp = plan_file.with_name(plan_file.name + '.tmp')
    with open(tmp, 'w') as f:
        json.dump(pieces, f)
        _flush(f)
    os.replace(tmp, plan_file)


def carry_on(out, plan_file):
    """Move the files that are still to go into the new file, one at a time. Raises NoRoom,
    OSError or Mp4Error with everything not moved yet where it was, and the new file cut to
    what it holds."""
    pieces = json.loads(plan_file.read_text())
    for piece in pieces:
        path = Path(piece['path'])
        if not path.exists():
            # Moved before the join was cut short.
            continue
        try:
            if piece['size']:
                _room_for(piece['size'], out.parent)
                _copy(path, out, piece)
                _check(out, piece['at'], piece['streams'])
        except BaseException:
            os.truncate(out, piece['to'])
            raise
        path.unlink()


def moved(plan_file):
    """Whether any of the files is in the new file only."""
    return any(p['size'] and not Path(p['path']).exists() for p in json.loads(plan_file.read_text()))


def _copy(path, out, piece):
    left = piece['size']
    with open(path, 'rb') as src, open(out, 'r+b') as f:
        src.seek(piece['from'])
        f.seek(piece['to'])
        while left:
            data = src.read(min(_COPY_BYTES, left))
            if not data:
                raise OSError(f'{path.name} got shorter')
            f.write(data)
            left -= len(data)
        _flush(f)


def _check(path, at, streams):
    """Decode the new file from second `at`, where the file just copied in starts: the last
    chance to find that something is wrong before that file is deleted."""
    cmd = ['ffmpeg', '-nostdin', '-hide_banner', '-loglevel', 'error', '-ss', f'{at:.3f}', '-i', str(path),
           '-t', str(_CHECK_SECONDS), '-map', '0:v:0?', '-map', '0:a:0?', '-f', 'framecrc', '-']
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    except (OSError, subprocess.SubprocessError) as e:
        raise Mp4Error(f"The new file couldn't be checked: {e}") from e
    # A line for each frame, starting with its stream's number.
    decoded = {line.split(',')[0] for line in result.stdout.splitlines() if line and not line.startswith('#')}
    if result.returncode != 0 or len(decoded) < streams:
        raise Mp4Error(f"The new file doesn't play at {at:.0f} s: {result.stderr.strip()[-300:]}")
