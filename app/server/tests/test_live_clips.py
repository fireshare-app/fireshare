"""Tests for clips of streams (live_clips.py, api/clips.py) and for the reader that takes
the last seconds out of a recording still being written (fmp4.py).

There is no ffmpeg here: the recordings are fragmented MP4s built box by box, a capture's
last step is a copy, and a cut writes a file that says what it was asked for.

Run from app/server, with the server's requirements installed:

    python -m unittest discover -s tests
"""
import os
import struct
import tempfile
import time
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

from test_library_video import MEDIA_INFO
from test_live_stream import LiveTestCase, OWNER

VIDEO, AUDIO = 1, 2
SCALES = {VIDEO: 90000, AUDIO: 48000}
KEY, NOT_KEY = 0x02000000, 0x01010000


def box(kind, *content):
    body = b''.join(content)
    return struct.pack('>I4s', 8 + len(body), kind) + body


def full(kind, version, flags, *content):
    return box(kind, struct.pack('>I', version << 24 | flags), *content)


def header(tracks=(VIDEO, AUDIO)):
    def trak(track):
        handler = b'vide' if track == VIDEO else b'soun'
        return box(b'trak',
                   full(b'tkhd', 0, 7, struct.pack('>III', 0, 0, track), bytes(68)),
                   box(b'mdia', full(b'mdhd', 0, 0, struct.pack('>IIIII', 0, 0, SCALES[track], 0, 0)),
                       full(b'hdlr', 0, 0, bytes(4), handler, bytes(13))))
    return box(b'ftyp', b'iso5', bytes(4)) + box(
        b'moov', full(b'mvhd', 0, 0, bytes(96)), *[trak(t) for t in tracks],
        box(b'mvex', *[full(b'trex', 0, 0, struct.pack('>5I', t, 1, 0, 0, 0)) for t in tracks]))


def fragment(second, keys=(0,), tracks=(VIDEO, AUDIO), frames=10, payload=None):
    """One second of video and audio, `second` seconds into the file. `keys` are the
    frames that are keyframes."""
    trafs = []
    for track in tracks:
        scale = SCALES[track]
        if track == VIDEO:
            samples = [struct.pack('>III', scale // frames, 100, KEY if i in keys else NOT_KEY) for i in range(frames)]
        else:
            samples = [struct.pack('>III', scale // 4, 50, KEY) for _ in range(4)]
        trafs.append(box(b'traf', full(b'tfhd', 0, 0x020000, struct.pack('>I', track)),
                         full(b'tfdt', 1, 0, struct.pack('>Q', int(second * scale))),
                         full(b'trun', 0, 0x701, struct.pack('>Ii', len(samples), 0), *samples)))
    return (box(b'moof', full(b'mfhd', 0, 0, struct.pack('>I', int(second))), *trafs)
            + box(b'mdat', payload or b'second %04d' % second))


def recording(seconds, key_every=2, start=0):
    """A file of this many seconds, with a keyframe at the start of every other one."""
    return header() + b''.join(fragment(start + s, keys=(0,) if s % key_every == 0 else ()) for s in range(seconds))


class RecordingTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def read(self, data):
        from fireshare import fmp4
        path = self.folder / 'in.mp4'
        path.write_bytes(data)
        return fmp4.Recording(path)

    def copy(self, data, start, end):
        """What copy_range said it copied, and what a reader finds in the copy."""
        from fireshare import fmp4
        out = self.folder / 'out.mp4'
        got = fmp4.copy_range(self.read(data), start, end, out)
        return got, fmp4.Recording(out) if got else None, out.read_bytes() if got else b''

    def test_it_reads_the_seconds_and_keyframes(self):
        found = self.read(recording(4))
        self.assertEqual([(f.start, f.end) for f in found.fragments], [(0, 1), (1, 2), (2, 3), (3, 4)])
        self.assertEqual([f.keys for f in found.fragments], [[0], [], [2], []])
        self.assertEqual(found.duration, 4)

    def test_the_second_being_written_is_left_out(self):
        whole = recording(5)
        for cut in (1, 9, 40):
            self.assertEqual(self.read(whole[:-cut]).duration, 4, cut)
        # Its moof is there, and none of its video yet.
        self.assertEqual(self.read(recording(3) + fragment(3).split(b'mdat')[0]).duration, 3)

    def test_a_file_with_only_its_header_has_nothing_in_it(self):
        self.assertEqual(self.read(header()).fragments, [])
        self.assertEqual(self.read(b'').fragments, [])

    def test_a_copy_starts_at_a_keyframe_and_at_zero(self):
        got, copy, data = self.copy(recording(20), 7.4, 12.2)
        self.assertEqual(got, (6, 13))
        self.assertEqual((copy.duration, copy.base), (7, 0))
        self.assertEqual(copy.fragments[0].keys, [0])
        self.assertTrue(data.startswith(header()))
        self.assertIn(b'second 0006', data)
        self.assertIn(b'second 0012', data)
        self.assertNotIn(b'second 0005', data)
        self.assertNotIn(b'second 0013', data)

    def test_a_keyframe_inside_a_fragment_is_found(self):
        data = header() + fragment(0) + fragment(1, keys=(4,)) + fragment(2, keys=()) + fragment(3, keys=(5,))
        self.assertEqual(self.copy(data, 2.5, 4)[0], (1.4, 4))
        # The one in this fragment is after the start, so the one before it is used.
        self.assertEqual(self.copy(data, 1.2, 4)[0], (0, 4))

    def test_a_range_from_before_the_file_starts_at_its_start(self):
        self.assertEqual(self.copy(recording(6), -30, 3)[0], (0, 3))

    def test_a_range_that_is_not_there(self):
        self.assertIsNone(self.copy(recording(6), 6, 9)[0])
        self.assertIsNone(self.copy(recording(6), -9, 0)[0])
        self.assertIsNone(self.copy(header() + fragment(0, keys=()), 0, 1)[0])

    def test_times_count_from_where_the_file_starts(self):
        found = self.read(recording(4, start=3600))
        self.assertEqual((found.fragments[0].start, found.duration), (0, 4))
        self.assertEqual(self.copy(recording(4, start=3600), 2, 4)[1].base, 0)

    def test_audio_alone_can_be_cut_anywhere(self):
        data = header((AUDIO,)) + b''.join(fragment(s, tracks=(AUDIO,)) for s in range(5))
        self.assertEqual(self.copy(data, 2.3, 4)[0], (2.25, 4))

    def test_a_damaged_file_says_so(self):
        from fireshare import fmp4
        broken = box(b'moof', box(b'traf', full(b'tfhd', 0, 0x020000, struct.pack('>I', VIDEO)))) + box(b'mdat')
        with self.assertRaises(fmp4.Mp4Error):
            self.read(header() + broken)


class ClipTestCase(LiveTestCase):
    """nova streams; mika can upload; guest1 can only watch."""

    def setUp(self):
        super().setUp()
        from fireshare import cli, live_clips, live_streaming, util
        from fireshare.api import upload
        self.nova = self.add_streamer('nova')
        self.mika = self.add_user('mika', ['upload', 'edit_own', 'delete_own'])
        self.add_user('guest1')
        self.cuts = []
        self.last_scan = None

        def run(cmd, **_):
            self.last_scan = cmd
            result = self.app.test_cli_runner().invoke(cli.cli, cmd[1:])
            self.assertIsNone(result.exception, result.output)
            process = mock.Mock(pid=1)
            process.poll.return_value = 0
            return process

        def cut(source, out, start, end, extra=()):
            self.cuts.append((str(source), start, end, list(extra)))
            Path(out).write_bytes(os.urandom(32))
            return True

        def join(pieces, out):
            out.write_bytes(pieces[0].read_bytes())
            self.joined = [p.read_bytes() for p in pieces]
            return True

        def probe(path):
            from fireshare import fmp4
            return fmp4.Recording(path).duration + sum(1 for _ in self.joined[1:]), 1920, 1080

        for target, name, stand_in in ((upload, 'Popen', run), (util, 'create_video_crop', cut),
                                       (live_clips, '_join', join), (live_streaming, '_probe', probe)):
            self._patch(mock.patch.object(target, name, stand_in))
        self._patch(mock.patch.object(cli, 'create_app', return_value=self.app))
        self._patch(mock.patch.object(util, 'get_media_info', return_value=MEDIA_INFO))
        self._patch(mock.patch.object(util, 'create_poster'))
        self._patch(mock.patch.object(live_clips, 'CATCH_UP_SECONDS', 0))
        self.joined = []

    def as_user(self, name):
        client = self.app.test_client()
        r = client.post('/api/login', json={'username': name, 'password': 'secret' if name == 'owner' else 'pw'})
        self.assertEqual(r.status_code, 200)
        return client

    def saved_stream(self, uid=None, **fields):
        fields = {'status': 'ready', 'duration': 600.0, 'file_size': 600_000, 'title': 'Ranked', **fields}
        return self.add_broadcast(uid or self.nova, **fields)

    def record(self, began, seconds, uid=None):
        """What MediaMTX has recorded of the room's stream."""
        from fireshare import live_streaming
        with self.app.app_context():
            folder = live_streaming.rec_dir(self.path(uid or self.nova))
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / (began.strftime('%Y-%m-%d_%H-%M-%S-%f') + 'Z.mp4')
        path.write_bytes(recording(seconds))
        return path

    def live_stream(self, seconds=300, **fields):
        """nova has been live for this long, all of it recorded."""
        began = datetime.utcnow() - timedelta(seconds=seconds)
        bid = self.go_live(self.nova, started_at=began, **fields)
        self.record(began, seconds)
        return bid, began

    def video(self, video_id):
        from fireshare.models import Video
        return Video.query.filter_by(video_id=video_id).one()

    def make(self, client=None, bid=None, **body):
        """Clip a saved stream; the new video's id."""
        client = client or self.as_user('mika')
        r = client.post(f'/api/live-stream/vods/{bid or self.saved_stream()}/clip', json={'start': 100, 'end': 136, **body})
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        return r.get_json()['video_id']


class SavedStreamClipTest(ClipTestCase):
    def test_a_range_becomes_a_video_of_whoever_clipped_it(self):
        bid = self.saved_stream()
        client = self.as_user('mika')
        r = client.post(f'/api/live-stream/vods/{bid}/clip', json={
            'start': 100.25, 'end': 136.5, 'title': 'One grenade', 'private': False})
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        self.assertTrue(r.get_json()['can_edit'])
        source, start, end, extra = self.cuts[0]
        self.assertTrue(source.endswith('vod.mp4'))
        self.assertEqual((start, end), (100.25, 136.5))
        self.assertIn('0:a?', extra)
        with self.app.app_context():
            v = self.video(r.get_json()['video_id'])
            self.assertEqual((v.uploaded_by, v.info.title, v.info.private), (self.mika, 'One grenade', False))
            self.assertEqual((v.source_kind, v.source_id, v.source_start, v.source_user_id),
                             ('vod', bid, 100.25, self.nova))
            self.assertEqual(Path(v.path).parts[0], 'uploads')

    def test_it_takes_the_streams_title_when_it_has_none(self):
        video_id = self.make(title='  ')
        with self.app.app_context():
            self.assertEqual(self.video(video_id).info.title, 'Ranked')

    def test_its_date_is_the_moment_in_the_stream(self):
        began = datetime(2026, 12, 18, 20, 0, 0)
        self.make(bid=self.saved_stream(started_at=began))
        mtime = float(next(a for a in self.last_scan if a.startswith('--client-mtime=')).split('=')[1])
        self.assertEqual(datetime.utcfromtimestamp(mtime), began + timedelta(seconds=100))

    def test_too_short_too_long_and_nonsense(self):
        bid, client = self.saved_stream(), self.as_user('mika')
        for body in ({'start': 0, 'end': 3}, {'start': 0, 'end': 200}, {'start': 9}, {}, {'start': 'a', 'end': 9},
                     {'start': 599, 'end': 640}, {'start': float('nan'), 'end': 20}, {'start': 50, 'end': 20}):
            self.assertEqual(client.post(f'/api/live-stream/vods/{bid}/clip', json=body).status_code, 400, body)
        self.assertEqual(self.cuts, [])
        self.make(client, bid, start=0, end=180)

    def test_a_stream_in_the_bucket_is_read_from_there(self):
        from fireshare import remote_storage
        bid = self.saved_stream()
        with mock.patch.object(remote_storage, 'media_source', return_value='https://bucket/vod?sig') as source:
            self.make(bid=bid)
        self.assertEqual(source.call_args.args[1:], ('vod', bid, 'video'))
        self.assertEqual(self.cuts[0][0], 'https://bucket/vod?sig')

    def test_no_room_left(self):
        from fireshare import library_video
        with mock.patch.object(library_video, 'check_room',
                               side_effect=library_video.LibraryVideoError('Your storage is full.', 507)):
            r = self.as_user('mika').post(f'/api/live-stream/vods/{self.saved_stream()}/clip',
                                          json={'start': 0, 'end': 30})
        self.assertEqual((r.status_code, r.get_data(as_text=True)), (507, 'Your storage is full.'))
        self.assertEqual(self.cuts, [])

    def test_a_cut_that_fails_leaves_nothing(self):
        from fireshare import live_streaming, util
        with mock.patch.object(util, 'create_video_crop', return_value=False):
            r = self.as_user('mika').post(f'/api/live-stream/vods/{self.saved_stream()}/clip',
                                          json={'start': 0, 'end': 30})
        self.assertEqual(r.status_code, 500)
        with self.app.app_context():
            self.assertEqual(list((live_streaming.live_root() / 'clips').iterdir()), [])

    def test_the_dialogs_reads_are_not_views(self):
        from fireshare import db, live_streaming
        from fireshare.models import LiveBroadcast
        bid = self.saved_stream()
        with self.app.app_context():
            folder = live_streaming.vod_dir(bid)
            folder.mkdir(parents=True)
            (folder / 'vod.mp4').write_bytes(b'video')
        self.client.get(f'/api/live-stream/vods/{bid}/video?for=clip').close()
        self.client.get(f'/api/live-stream/vods/{bid}/video').close()
        with self.app.app_context():
            self.assertEqual(db.session.get(LiveBroadcast, bid).views, 1)


class WhoMayClipTest(ClipTestCase):
    def answers(self, bid):
        """What each visitor is told, and gets, for a saved stream."""
        out = {}
        for name in (None, 'guest1', 'mika', 'nova', 'owner'):
            client = self.as_user(name) if name else self.app.test_client()
            told = client.get(f'/api/live-stream/vods/{bid}').get_json()['clip']
            got = client.post(f'/api/live-stream/vods/{bid}/clip', json={'start': 0, 'end': 30}).status_code
            self.assertEqual(got, {'yes': 201, 'signin': 401, None: 403}[told], name)
            out[name or 'visitor'] = told
        return out

    def test_uploaders_unless_the_streamer_says_otherwise(self):
        bid = self.saved_stream()
        self.assertEqual(self.answers(bid), {'visitor': 'signin', 'guest1': None, 'mika': 'yes', 'nova': 'yes',
                                             'owner': 'yes'})
        self.channel(self.nova, clips_by='me')
        self.assertEqual(self.answers(bid), {'visitor': None, 'guest1': None, 'mika': None, 'nova': 'yes',
                                             'owner': None})
        self.channel(self.nova, clips_by='nobody')
        self.assertEqual(set(self.answers(bid).values()), {None})

    def test_the_streamer_sets_it(self):
        nova, mika = self.as_user('nova'), self.as_user('mika')
        self.assertEqual(nova.get('/api/live-stream/status?room=nova').get_json()['clips_by'], 'uploaders')
        self.assertNotIn('clips_by', mika.get('/api/live-stream/status?room=nova').get_json())
        self.assertEqual(mika.put('/api/live-stream/room?room=nova', json={'clips_by': 'me'}).status_code, 403)
        self.assertEqual(nova.put('/api/live-stream/room?room=nova', json={'clips_by': 'me'}).status_code, 204)
        self.assertEqual(nova.put('/api/live-stream/room?room=nova', json={'clips_by': 'everyone'}).status_code, 204)
        self.assertEqual(self.channel(self.nova).clips_by, 'me')

    def test_a_stream_that_will_not_be_saved_is_only_the_streamers_to_clip(self):
        self.live_stream(save=False)
        self.assertIsNone(self.as_user('mika').get('/api/live-stream/status?room=nova').get_json()['clip'])
        self.assertEqual(self.as_user('mika').post('/api/live-stream/captures?room=nova', json={}).status_code, 403)
        self.assertEqual(self.as_user('nova').get('/api/live-stream/status?room=nova').get_json()['clip'], 'yes')
        self.assertEqual(self.as_user('nova').post('/api/live-stream/captures?room=nova', json={}).status_code, 201)

    def test_nothing_is_clipped_live_where_nothing_is_recorded(self):
        self.live_stream()
        with mock.patch('fireshare.live_streaming.vods_allowed', return_value=False):
            self.assertIsNone(self.as_user('nova').get('/api/live-stream/status?room=nova').get_json()['clip'])
            self.assertEqual(self.as_user('nova').post('/api/live-stream/captures?room=nova', json={}).status_code, 403)

    def test_a_private_room_needs_its_link(self):
        self.live_stream()
        token = self.channel(self.nova, access='private').room_token
        mika = self.as_user('mika')
        self.assertEqual(mika.post('/api/live-stream/captures?room=nova', json={}).status_code, 404)
        self.assertEqual(mika.post(f'/api/live-stream/captures?room=nova&t={token}', json={}).status_code, 201)


class LiveClipTest(ClipTestCase):
    def capture(self, client=None, **body):
        r = (client or self.as_user('mika')).post('/api/live-stream/captures?room=nova', json=body)
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        return r.get_json()

    def test_it_holds_the_90_seconds_before_the_frame_on_screen(self):
        from fireshare import live_streaming
        bid, began = self.live_stream(300)
        got = self.capture(at=(began + timedelta(seconds=250)).isoformat() + 'Z')
        self.assertEqual((got['start'], got['duration'], got['chat']), (160, 90, []))
        self.assertIn(b'second 0160', self.joined[0])
        self.assertIn(b'second 0249', self.joined[0])
        self.assertNotIn(b'second 0250', self.joined[0])
        with self.app.app_context():
            self.assertEqual(sorted(p.suffix for p in (live_streaming.live_root() / 'captures').iterdir()),
                             ['.json', '.mp4'])

    def test_it_says_when_people_chatted(self):
        from fireshare import db
        from fireshare.models import LiveChatMessage
        bid, began = self.live_stream(300)
        with self.app.app_context():
            for at, deleted in ((100_000, False), (165_500, False), (170_000, True), (249_000, False)):
                db.session.add(LiveChatMessage(broadcast_id=bid, offset_ms=at, name='x', role='user', text='gg',
                                               deleted=deleted, created_at=began))
            db.session.commit()
        self.assertEqual(self.capture(at=(began + timedelta(seconds=250)).isoformat())['chat'], [5.5, 89.0])

    def test_a_player_that_only_knows_how_far_behind_it_is(self):
        self.live_stream(300)
        self.assertAlmostEqual(self.capture(behind=20)['start'], 190, delta=2)

    def test_a_clock_that_is_ahead_gets_now(self):
        self.live_stream(300)
        ahead = (datetime.utcnow() + timedelta(hours=3)).isoformat() + 'Z'
        self.assertAlmostEqual(self.capture(at=ahead)['start'], 210, delta=2)

    def test_it_joins_the_files_when_the_stream_dropped_out(self):
        began = datetime.utcnow() - timedelta(seconds=200)
        self.go_live(self.nova, started_at=began, gap_ms=10_000)
        self.record(began, 150)
        self.record(began + timedelta(seconds=160), 40)
        self.capture(at=(began + timedelta(seconds=190)).isoformat())
        self.assertEqual(len(self.joined), 2)
        self.assertIn(b'second 0100', self.joined[0])
        self.assertIn(b'second 0029', self.joined[1])

    def test_a_stream_that_just_started(self):
        self.live_stream(3)
        r = self.as_user('mika').post('/api/live-stream/captures?room=nova', json={})
        self.assertEqual(r.status_code, 409)
        self.assertIn('only just started', r.get_data(as_text=True))

    def test_nobody_is_live(self):
        self.assertEqual(self.as_user('mika').post('/api/live-stream/captures?room=nova', json={}).status_code, 409)

    def test_a_clip_is_part_of_the_capture(self):
        bid, began = self.live_stream(300)
        mika = self.as_user('mika')
        got = self.capture(mika, at=(began + timedelta(seconds=250)).isoformat())
        self.assertEqual(mika.get(got['video_url']).status_code, 200)
        r = mika.post(f"/api/live-stream/captures/{got['id']}/clip", json={'start': 48, 'end': 84, 'title': 'Wow'})
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        self.assertEqual(self.cuts[0][1:3], (48, 84))
        with self.app.app_context():
            v = self.video(r.get_json()['video_id'])
            self.assertEqual((v.source_kind, v.source_id, v.source_start), ('live', bid, 208))
        # The capture is used up.
        self.assertEqual(mika.get(got['video_url']).status_code, 404)

    def test_it_can_be_saved_after_the_stream_ended(self):
        from fireshare import db
        from fireshare.models import LiveBroadcast
        bid, _ = self.live_stream(300)
        mika = self.as_user('mika')
        got = self.capture(mika)
        with self.app.app_context():
            db.session.get(LiveBroadcast, bid).status = 'discarded'
            db.session.commit()
        self.assertEqual(mika.post(f"/api/live-stream/captures/{got['id']}/clip",
                                   json={'start': 0, 'end': 30}).status_code, 201)

    def test_a_capture_is_only_its_makers(self):
        self.live_stream()
        got = self.capture()
        for name in ('nova', 'owner'):
            other = self.as_user(name)
            self.assertEqual(other.get(got['video_url']).status_code, 404)
            self.assertEqual(other.post(f"/api/live-stream/captures/{got['id']}/clip",
                                        json={'start': 0, 'end': 30}).status_code, 404)
            other.delete(f"/api/live-stream/captures/{got['id']}")
        mika = self.as_user('mika')
        self.assertEqual(mika.get(got['video_url']).status_code, 200)
        mika.delete(f"/api/live-stream/captures/{got['id']}")
        self.assertEqual(mika.get(got['video_url']).status_code, 404)
        self.assertEqual(mika.get('/api/live-stream/captures/..%2f..%2fx/video').status_code, 404)

    def test_its_filmstrip_is_made_once_and_goes_with_it(self):
        from fireshare import live_clips, util
        self.live_stream()
        mika = self.as_user('mika')
        got = self.capture(mika)
        self.assertEqual(got['strip']['frames'], live_clips.STRIP_FRAMES)

        def ffmpeg(cmd, **_):
            Path(cmd[-1]).write_bytes(b'strip')
            return mock.Mock(returncode=0, stderr='')
        with mock.patch.object(util.sp, 'run', side_effect=ffmpeg) as run:
            for _ in range(2):
                r = mika.get(got['strip']['url'])
                self.assertEqual((r.status_code, r.mimetype, r.data), (200, 'image/jpeg', b'strip'))
                r.close()
            # A frame at a time, the video opened once by each, then one to join them.
            self.assertEqual(run.call_count, live_clips.STRIP_FRAMES + 1)
            *frames, join = [call.args[0] for call in run.call_args_list]
            for cmd in frames:
                self.assertEqual(cmd.count('-i'), 1)
                self.assertTrue(cmd[cmd.index('-i') + 1].endswith(f"{got['id']}.mp4"))
                self.assertEqual(cmd[cmd.index('-threads') + 1], '1')
            self.assertEqual(join.count('-i'), live_clips.STRIP_FRAMES)
            self.assertFalse(any(part.endswith(f"{got['id']}.mp4") for part in join))
            self.assertEqual(self.as_user('nova').get(got['strip']['url']).status_code, 404)
            self.assertEqual(self.app.test_client().get(got['strip']['url']).status_code, 401)
        mika.delete(f"/api/live-stream/captures/{got['id']}")
        self.assertEqual(mika.get(got['strip']['url']).status_code, 404)
        with self.app.app_context():
            self.assertEqual(list(live_clips.captures_dir().iterdir()), [])

    def test_a_filmstrip_that_fails_leaves_the_capture(self):
        from fireshare import util
        self.live_stream()
        mika = self.as_user('mika')
        got = self.capture(mika)
        with mock.patch.object(util.sp, 'run', return_value=mock.Mock(returncode=1, stderr='no')):
            self.assertEqual(mika.get(got['strip']['url']).status_code, 404)
        self.assertEqual(mika.get(got['video_url']).status_code, 200)

    def test_unused_captures_go_after_an_hour_and_a_fourth_pushes_out_the_first(self):
        from fireshare import live_clips
        self.live_stream()
        mika = self.as_user('mika')
        made = []
        for _ in range(4):
            made.append(self.capture(mika)['id'])
            time.sleep(0.01)
        with self.app.app_context():
            left = {p.stem for p in live_clips.captures_dir().glob('*.mp4')}
            self.assertEqual(left, set(made[1:]))
            self.assertEqual(live_clips.tidy(self.app), 0)
            live_clips.tidy(self.app, now=time.time() + live_clips.KEEP_CAPTURE_SECONDS + 5)
            self.assertEqual(list(live_clips.captures_dir().iterdir()), [])

    def test_a_failed_capture_leaves_nothing(self):
        from fireshare import live_clips
        self.live_stream()
        with mock.patch.object(live_clips, '_join', return_value=False):
            self.assertEqual(self.as_user('mika').post('/api/live-stream/captures?room=nova', json={}).status_code, 500)
        with self.app.app_context():
            self.assertEqual(list(live_clips.captures_dir().iterdir()), [])


class PrivateRoomClipTest(ClipTestCase):
    def setUp(self):
        super().setUp()
        self.token = self.channel(self.nova, access='private').room_token
        self.bid = self.saved_stream()

    def make_private(self):
        r = self.as_user('mika').post(f'/api/live-stream/vods/{self.bid}/clip?t={self.token}',
                                      json={'start': 0, 'end': 30, 'private': False})
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        self.assertTrue(r.get_json()['private'])
        return r.get_json()['video_id']

    def test_its_clips_are_private_and_stay_so(self):
        video_id = self.make_private()
        mika = self.as_user('mika')
        r = mika.put(f'/api/video/details/{video_id}', json={'private': False})
        self.assertEqual(r.status_code, 409)
        self.assertEqual(mika.put(f'/api/video/details/{video_id}', json={'title': 'Renamed', 'private': True}).status_code, 201)
        # Once the room is public, the clip is its maker's to open.
        self.channel(self.nova, access='public')
        self.assertEqual(mika.put(f'/api/video/details/{video_id}', json={'private': False}).status_code, 201)

    def test_the_stream_is_not_named_to_who_may_not_open_it(self):
        video_id = self.make_private()
        source = self.client.get(f'/api/video/details/{video_id}').get_json()['clip_of']
        self.assertEqual((source['state'], source['streamer']['username']), ('gone', 'nova'))
        self.assertNotIn('title', source)
        self.assertEqual(self.as_user('nova').get(f'/api/video/details/{video_id}').get_json()['clip_of']['state'], 'vod')

    def test_they_are_listed_to_those_with_the_link(self):
        self.make_private()
        self.assertEqual(self.client.get('/api/live-stream/clips?room=nova').status_code, 404)
        self.assertEqual(self.client.get(f'/api/live-stream/clips?room=nova&t={self.token}').get_json()['total'], 1)
        source = self.client.get(f'/api/live-stream/clips?room=nova&t={self.token}').get_json()['clips'][0]['source']
        self.assertEqual(source['url'], f'/live/vod/{self.bid}?t={self.token}&at=0')


class RoomClipsTest(ClipTestCase):
    def listed(self, client=None, query=''):
        got = (client or self.client).get(f'/api/live-stream/clips?room=nova{query}').get_json()
        return [c['info']['title'] for c in got['clips']]

    def test_the_rooms_clips_and_no_others(self):
        from fireshare import db
        from fireshare.models import VideoView
        first = self.make(title='First')
        self.make(title='Second')
        self.make(title='Hidden', private=True)
        self.make(bid=self.saved_stream(OWNER), title='Another room')
        self.add_video(b'plain', title='Not a clip')
        self.assertEqual(self.listed(), ['Second', 'First'])
        self.assertEqual(self.listed(self.as_user('mika')), ['Hidden', 'Second', 'First'])
        self.assertEqual(self.listed(self.as_user('nova')), ['Hidden', 'Second', 'First'])
        self.assertEqual(self.listed(self.as_user('guest1')), ['Second', 'First'])
        with self.app.app_context():
            db.session.add(VideoView(video_id=first, ip_address='1.1.1.1'))
            db.session.commit()
        self.assertEqual(self.listed(query='&sort=views'), ['First', 'Second'])

    def test_browsing_that_needs_an_account(self):
        self.make()
        with mock.patch('fireshare.api.decorators.browse_requires_login', return_value=True):
            self.assertEqual(self.listed(), [])
            self.assertEqual(len(self.listed(self.as_user('guest1'))), 1)

    def test_where_it_came_from(self):
        from fireshare import db, live_streaming
        from fireshare.models import LiveBroadcast
        bid = self.saved_stream()
        video_id = self.make(bid=bid)
        details = lambda: self.client.get(f'/api/video/details/{video_id}').get_json().get('clip_of')
        self.assertEqual({k: details()[k] for k in ('state', 'title', 'at', 'url')},
                         {'state': 'vod', 'title': 'Ranked', 'at': 100, 'url': f'/live/vod/{bid}?at=100'})
        with self.app.app_context():
            live_streaming.delete_broadcast(db.session.get(LiveBroadcast, bid))
        self.assertEqual((details()['state'], details()['streamer']['username']), ('gone', 'nova'))
        plain = self.add_video(b'plain')
        self.assertNotIn('clip_of', self.client.get(f'/api/video/details/{plain}').get_json())

    def test_the_streamer_may_delete_a_clip_of_their_stream(self):
        video_id, plain = self.make(), self.add_video(b'plain')
        delete = lambda client, vid=video_id: client.post(
            '/api/media/delete', json={'items': [{'type': 'video', 'id': vid}]}).get_json()
        self.assertEqual(self.client.post('/api/media/delete', json={'items': []}).status_code, 401)
        self.assertEqual(delete(self.as_user('guest1'))['deleted'], [])
        nova = self.as_user('nova')
        listed = nova.get('/api/live-stream/clips?room=nova').get_json()['clips'][0]
        self.assertEqual((listed['can_edit'], listed['can_delete']), (False, True))
        self.assertEqual(delete(nova, plain)['deleted'], [])
        self.assertEqual(len(delete(nova)['deleted']), 1)
        self.assertEqual(self.listed(), [])
        # Deleted by them, so it is in their trash to bring back.
        self.assertEqual(len(nova.get('/api/trash').get_json()['items']), 1)

    def test_a_clip_outlives_the_streamers_account(self):
        from fireshare import account_rows, db
        video_id = self.make()
        with self.app.app_context():
            account_rows.forget(self.nova)
            db.session.commit()
            self.assertIsNone(self.video(video_id).source_user_id)
        self.assertIsNone(self.client.get(f'/api/video/details/{video_id}').get_json()['clip_of']['streamer'])


if __name__ == '__main__':
    unittest.main()
