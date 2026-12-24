"""Taking a stretch out of a fragmented MP4 that may still be being written.

MediaMTX records a stream as fragmented MP4: a header, then about a second of video and
audio at a time, each second a box pair (moof, mdat) that is complete once the next one
starts. So the last few minutes of a stream that is on right now can be had by copying
the header and those pairs, without waiting for the file to be finished, without decoding
anything, and without ffmpeg having to seek in a file that has no index yet.

What copy_range() writes is a small fragmented MP4 starting at 0, which ffmpeg and
browsers read like any other.
"""
import os
import struct


class Mp4Error(Exception):
    """The file isn't one this can read."""


class Fragment:
    """One moof and its mdat: where they are in the file, the seconds they cover, and
    when each of its video keyframes is."""
    __slots__ = ('offset', 'size', 'start', 'end', 'keys')

    def __init__(self, offset, size, start, end, keys):
        self.offset, self.size, self.start, self.end, self.keys = offset, size, start, end, keys


# tfhd and trun flags (ISO/IEC 14496-12, 8.8.7 and 8.8.8).
_BASE_OFFSET, _DESCRIPTION, _DEFAULT_DURATION, _DEFAULT_SIZE, _DEFAULT_FLAGS = 0x1, 0x2, 0x8, 0x10, 0x20
_DATA_OFFSET, _FIRST_FLAGS, _DURATION, _SIZE, _FLAGS, _COMPOSITION = 0x1, 0x4, 0x100, 0x200, 0x400, 0x800
_NOT_A_KEYFRAME = 0x10000
# A header is a few KB. One this big is not a header.
_LARGEST_BOX_READ = 64 * 1024 * 1024


def _boxes(data, start=0, end=None):
    """(type, where its content starts, where it ends) for each box in `data`."""
    end = len(data) if end is None else end
    while start + 8 <= end:
        size, kind = struct.unpack_from('>I4s', data, start)
        head = 8
        if size == 1:
            if start + 16 > end:
                return
            size, head = struct.unpack_from('>Q', data, start + 8)[0], 16
        elif size == 0:
            size = end - start
        if size < head or start + size > end:
            return
        yield kind, start + head, start + size
        start += size


def _find(data, path, start=0, end=None):
    """The content of the box at `path` inside `data`, as (start, end), or None."""
    for kind, a, b in _boxes(data, start, end):
        if kind == path[0]:
            return (a, b) if len(path) == 1 else _find(data, path[1:], a, b)
    return None


class Track:
    __slots__ = ('timescale', 'video', 'duration', 'size', 'flags')

    def __init__(self, timescale, video):
        self.timescale, self.video, self.duration, self.size, self.flags = timescale, video, 0, 0, 0


def _read_tracks(moov):
    """{track id: Track} from a moov box's content."""
    tracks = {}
    for kind, a, b in _boxes(moov):
        if kind != b'trak':
            continue
        tkhd, mdhd, hdlr = (_find(moov, path, a, b) for path in
                            ([b'tkhd'], [b'mdia', b'mdhd'], [b'mdia', b'hdlr']))
        if not (tkhd and mdhd and hdlr):
            continue
        track_id = struct.unpack_from('>I', moov, tkhd[0] + (20 if moov[tkhd[0]] == 1 else 12))[0]
        timescale = struct.unpack_from('>I', moov, mdhd[0] + (20 if moov[mdhd[0]] == 1 else 12))[0]
        tracks[track_id] = Track(timescale or 1, moov[hdlr[0] + 8:hdlr[0] + 12] == b'vide')
    mvex = _find(moov, [b'mvex'])
    for kind, a, b in _boxes(moov, *mvex) if mvex else ():
        if kind == b'trex' and b - a >= 24:
            track_id, _, duration, size, flags = struct.unpack_from('>5I', moov, a + 4)
            if track_id in tracks:
                tracks[track_id].duration, tracks[track_id].size, tracks[track_id].flags = duration, size, flags
    if not tracks:
        raise Mp4Error('It has no tracks.')
    return tracks


def _read_traf(moof, start, end, tracks):
    """(track id, first decode time, end, [keyframe times]) in the track's timescale."""
    tfhd = _find(moof, [b'tfhd'], start, end)
    tfdt = _find(moof, [b'tfdt'], start, end)
    if not tfhd or not tfdt:
        raise Mp4Error('A fragment has no time.')
    flags, track_id = struct.unpack_from('>II', moof, tfhd[0])
    flags &= 0xFFFFFF
    if flags & _BASE_OFFSET:
        raise Mp4Error('Its fragments point into the whole file.')
    track = tracks.get(track_id)
    if track is None:
        return None
    duration, sample_flags = track.duration, track.flags
    at = tfhd[0] + 8 + (4 if flags & _DESCRIPTION else 0)
    if flags & _DEFAULT_DURATION:
        duration = struct.unpack_from('>I', moof, at)[0]
        at += 4
    if flags & _DEFAULT_SIZE:
        at += 4
    if flags & _DEFAULT_FLAGS:
        sample_flags = struct.unpack_from('>I', moof, at)[0]
    first = struct.unpack_from('>Q' if moof[tfdt[0]] == 1 else '>I', moof, tfdt[0] + 4)[0]
    now, keys = first, []
    for kind, a, b in _boxes(moof, start, end):
        if kind != b'trun':
            continue
        flags, count = struct.unpack_from('>II', moof, a)
        flags &= 0xFFFFFF
        at = a + 8 + (4 if flags & _DATA_OFFSET else 0)
        first_flags = None
        if flags & _FIRST_FLAGS:
            first_flags = struct.unpack_from('>I', moof, at)[0]
            at += 4
        for i in range(count):
            each, its_flags = duration, sample_flags
            if flags & _DURATION:
                each = struct.unpack_from('>I', moof, at)[0]
                at += 4
            if flags & _SIZE:
                at += 4
            if flags & _FLAGS:
                its_flags = struct.unpack_from('>I', moof, at)[0]
                at += 4
            elif i == 0 and first_flags is not None:
                its_flags = first_flags
            if flags & _COMPOSITION:
                at += 4
            if not its_flags & _NOT_A_KEYFRAME:
                keys.append(now)
            now += each
    return track_id, first, now, keys


class Recording:
    """A fragmented MP4 as far as it has been written: its header, its tracks, and its
    fragments, timed from the first one's start."""

    def __init__(self, path):
        self.path = path
        self.header = b''
        self.tracks = {}
        self.fragments = []
        # The first fragment's start in seconds, which the file's own times count from.
        self.base = None
        try:
            with open(path, 'rb') as f:
                self._read(f, os.fstat(f.fileno()).st_size)
        except (struct.error, IndexError) as e:
            raise Mp4Error('It is damaged.') from e

    @property
    def duration(self):
        return self.fragments[-1].end if self.fragments else 0.0

    def _read(self, f, size):
        at, moof = 0, None
        while at + 8 <= size:
            f.seek(at)
            head = f.read(16)
            length, kind = struct.unpack_from('>I4s', head)
            skip = 8
            if length == 1 and len(head) == 16:
                length, skip = struct.unpack_from('>Q', head, 8)[0], 16
            # Not all there yet: the second MediaMTX is writing now, or the end.
            if length < skip or at + length > size:
                break
            if kind == b'moov':
                if length > _LARGEST_BOX_READ:
                    raise Mp4Error('Its header is too large.')
                f.seek(0)
                self.header = f.read(at + length)
                self.tracks = _read_tracks(self.header[at + skip:])
            elif kind == b'moof' and self.tracks and length <= _LARGEST_BOX_READ:
                f.seek(at + skip)
                moof = at, f.read(length - skip)
            elif kind == b'mdat' and moof is not None:
                self._add(moof[0], at + length - moof[0], moof[1])
                moof = None
            at += length

    def _add(self, offset, size, moof):
        found = [_read_traf(moof, a, b, self.tracks) for kind, a, b in _boxes(moof) if kind == b'traf']
        found = [t for t in found if t is not None]
        if not found:
            return
        has_video = any(t.video for t in self.tracks.values())
        # The video says when a fragment starts. One with only audio in it has nothing to
        # start a clip on.
        lead = next((t for t in found if self.tracks[t[0]].video), found[0])
        scale = self.tracks[lead[0]].timescale
        start = lead[1] / scale
        if self.base is None:
            self.base = min(t[1] / self.tracks[t[0]].timescale for t in found)
        keys = [k / scale - self.base for k in lead[3]] if self.tracks[lead[0]].video or not has_video else []
        self.fragments.append(Fragment(offset, size, start - self.base, lead[2] / scale - self.base, keys))


def _shifted(moof_and_mdat, tracks, seconds):
    """The bytes of a fragment with its times moved `seconds` earlier."""
    data = bytearray(moof_and_mdat)
    moof = _find(data, [b'moof'])
    for kind, a, b in _boxes(data, *moof):
        if kind != b'traf':
            continue
        tfhd, tfdt = _find(data, [b'tfhd'], a, b), _find(data, [b'tfdt'], a, b)
        track = tracks.get(struct.unpack_from('>I', data, tfhd[0] + 4)[0])
        if track is None:
            continue
        form = '>Q' if data[tfdt[0]] == 1 else '>I'
        time = struct.unpack_from(form, data, tfdt[0] + 4)[0]
        struct.pack_into(form, data, tfdt[0] + 4, max(0, time - round(seconds * track.timescale)))
    return bytes(data)


def copy_range(recording, start, end, out_path):
    """Write the seconds from `start` to `end` of a Recording as a file of its own.

    It begins at the last keyframe at or before `start` (a video can't begin anywhere
    else), or at the first one there is, and runs to the end of the fragment `end` is in,
    or as far as the recording goes. Returns (start, end) of what it holds, or None when
    nothing of the range is in the recording.
    """
    pieces = [f for f in recording.fragments if f.start < end]
    if not pieces or pieces[-1].end <= start:
        return None
    first = None
    for i, piece in enumerate(pieces):
        if piece.keys and (first is None or piece.keys[0] <= start):
            first = i
    if first is None:
        return None
    pieces = pieces[first:]
    key = max((k for k in pieces[0].keys if k <= start), default=pieces[0].keys[0])
    with open(recording.path, 'rb') as f, open(out_path, 'wb') as out:
        out.write(recording.header)
        for piece in pieces:
            f.seek(piece.offset)
            out.write(_shifted(f.read(piece.size), recording.tracks, recording.base + pieces[0].start))
    return key, pieces[-1].end
