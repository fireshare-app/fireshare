"""Tests for keeping live recordings from filling the disk: the live service stopping them
(live_service._guard_disk), and VODs made without room for a second copy (fmp4_join.py).

Run from app/server, with the server's requirements installed:

    python -m unittest discover -s tests
"""
import shutil
import struct
import subprocess
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

from test_live_clips import box, full
from test_live_stream import LIVE, LiveTestCase, OWNER

GIB = 1024 ** 3
MIB = 1024 ** 2


class GuardTest(LiveTestCase):
    """Streams on a disk that fills up."""

    def setUp(self):
        super().setUp()
        from fireshare import live_service
        self.svc = self.service()
        self.grace = live_service.END_GRACE_SECONDS
        self.say_sizes()

    def say_sizes(self):
        from fireshare import live_streaming
        self.sizes = {}
        there = live_streaming.recorded_files
        self._patch(mock.patch.object(live_streaming, 'recorded_files', lambda app=None: {
            p: self.sizes.get(p, size) for p, size in there(app).items()}))

    def service(self):
        from fireshare import live_service
        svc = live_service.LiveService(self.app)
        self.sent = []
        svc.broadcast = lambda uid, payload, only=None: self.sent.append((uid, payload, only))
        self.finalized = []
        svc.finalizer = mock.Mock(submit=lambda fn, bid, path=None: self.finalized.append(bid))
        return svc

    def tick(self):
        with self.app.app_context():
            self.svc.tick()

    def recorded(self, uid, size, minutes=0):
        """A recorded file that is said to have `size` bytes, and takes no space here."""
        from fireshare import live_streaming
        with self.app.app_context():
            folder = live_streaming.rec_dir(live_streaming.path_for(uid))
        folder.mkdir(parents=True, exist_ok=True)
        began = datetime.utcnow() - timedelta(minutes=minutes)
        path = folder / (began.strftime('%Y-%m-%d_%H-%M-%S-%f') + '+0000.mp4')
        path.touch()
        self.sizes[path] = size
        return path

    def b(self, uid=OWNER):
        from fireshare.models import LiveBroadcast
        return LiveBroadcast.query.filter_by(user_id=uid).order_by(LiveBroadcast.started_at.desc()).first()

    def notices(self):
        return [uid for uid, payload, _ in self.sent if payload['type'] == 'notice']

    def end(self, uid=OWNER):
        self.paths.pop(self.path(uid))
        self.tick()
        self.svc.rooms[uid].gone_since -= self.grace + 1
        self.tick()

    def go(self, uid=OWNER, minutes=60):
        """A stream that has been on for a while."""
        began = (datetime.utcnow() - timedelta(minutes=minutes)).isoformat() + 'Z'
        self.paths[self.path(uid)] = {**LIVE, 'ready_time': began}
        self.tick()

    def test_recording_goes_on_while_there_is_room(self):
        self.go()
        self.recorded(OWNER, 700 * MIB)
        self.free = GIB + 700 * MIB
        self.tick()
        self.assertEqual(self.unrecorded, set())
        with self.app.app_context():
            self.assertIsNone(self.b().recording_stopped_at)

    def test_short_of_room_recording_stops_and_the_stream_goes_on(self):
        self.go()
        self.recorded(OWNER, 700 * MIB)
        # Room for what is kept free, but not for making the VOD too.
        self.free = GIB + 700 * MIB - 1
        self.tick()
        self.tick()
        self.assertEqual(self.unrecorded, {'live/u1'})
        self.assertEqual((self.kicked_publishers, self.finalized), ([], []))
        with self.app.app_context():
            b = self.b()
            self.assertEqual((b.status, b.save), ('live', True))
            self.assertIsNotNone(b.recording_stopped_at)
        # Said once, in the chat of the streamer and administrators only.
        self.assertEqual(self.notices(), [OWNER])
        only = next(only for _, payload, only in self.sent if payload['type'] == 'notice')
        self.assertEqual([r for r in ('host', 'admin', 'mod', 'user', 'guest') if only(mock.Mock(role=r))],
                         ['host', 'admin'])

    def test_the_room_says_how_much_was_kept(self):
        self.go(minutes=90)
        self.add_user('bob', permissions=['upload'])
        self.login()
        self.assertNotIn('recorded_seconds', self.status()['broadcast'])
        self.assertTrue(self.status()['can_mark'])
        self.assertEqual(self.status()['clip'], 'yes')
        self.free = GIB // 2
        self.tick()
        status = self.status()
        self.assertTrue(status['live'])
        self.assertAlmostEqual(status['broadcast']['recorded_seconds'], 5400, delta=30)
        # Nothing is there to mark or to clip any more.
        self.assertFalse(status['can_mark'])
        self.assertIsNone(status['clip'])
        self.logout()
        self.login_as('bob')
        self.assertNotIn('recorded_seconds', self.status()['broadcast'])

    def test_every_stream_stops_being_recorded(self):
        alice, bob = self.add_streamer('alice'), self.add_streamer('bob')
        for uid, size in ((OWNER, 100), (alice, 750), (bob, 300)):
            self.go(uid)
            self.recorded(uid, size * MIB)
        # One VOD is made at a time, so the largest file is what counts, not all three.
        self.free = GIB + 751 * MIB
        self.tick()
        self.assertEqual(self.unrecorded, set())
        self.free = GIB + 749 * MIB
        self.tick()
        self.assertEqual(self.unrecorded, {'live/u1', self.path(alice), self.path(bob)})
        self.assertEqual(sorted(self.notices()), [OWNER, alice, bob])
        with self.app.app_context():
            self.assertEqual({self.b(uid).status for uid in (OWNER, alice, bob)}, {'live'})
        # One ends; the others stay as they are, whatever room that made.
        self.free = 50 * GIB
        self.end(alice)
        self.assertEqual(self.unrecorded, {'live/u1', self.path(bob)})
        self.assertEqual(len(self.finalized), 1)

    def test_a_stream_that_drops_and_comes_back_is_not_recorded_again(self):
        self.go()
        self.free = 0
        self.tick()
        self.free = 50 * GIB
        gone = self.paths.pop('live/u1')
        self.tick()
        self.paths['live/u1'] = gone
        self.tick()
        self.assertEqual(self.unrecorded, {'live/u1'})

    def test_the_next_stream_is_recorded(self):
        self.go()
        self.free = 0
        self.tick()
        self.free = 50 * GIB
        self.end()
        self.assertEqual(self.unrecorded, set())
        self.go(minutes=0)
        self.assertEqual(self.unrecorded, set())
        with self.app.app_context():
            self.assertIsNone(self.b().recording_stopped_at)

    def test_a_stream_that_starts_on_a_full_disk_is_not_kept(self):
        from fireshare import live_streaming
        self.free = GIB // 2
        self.go(minutes=0)
        self.assertEqual(self.unrecorded, {'live/u1'})
        self.login()
        self.assertEqual(self.status()['broadcast']['recorded_seconds'], 0)
        seg = self.recorded(OWNER, 1000)
        self.end()
        with self.app.app_context():
            live_streaming.finalize(self.b().id)
            self.assertEqual(self.b().status, 'discarded')
        self.assertFalse(seg.exists())

    def test_a_restarted_service_carries_on(self):
        self.go()
        self.free = 0
        self.tick()
        self.free = 50 * GIB
        # Told by the last run, for a stream that ended while no service was running.
        self.unrecorded.add('live/u99')
        self.svc = self.service()
        with self.app.app_context():
            with mock.patch('fireshare.live_streaming.live_paths', return_value={'live/u1'}):
                self.svc._close_stale_on_start()
        self.tick()
        self.assertEqual(self.unrecorded, {'live/u1'})
        self.assertEqual(self.notices(), [])

    def test_mediamtx_is_asked_until_it_does_it(self):
        self.go()
        self.free = 0
        with mock.patch('fireshare.live_streaming.set_recording', return_value=False) as refused:
            self.tick()
        refused.assert_called_once_with('live/u1', False)
        self.assertEqual(self.unrecorded, set())
        self.tick()
        self.assertEqual(self.unrecorded, {'live/u1'})

    def test_nothing_to_stop_with_vods_off(self):
        self.free = 0
        with mock.patch.dict('os.environ', {'ENABLE_LIVE_VODS': 'false'}):
            self.go()
        self.assertEqual(self.unrecorded, set())
        with self.app.app_context():
            self.assertIsNone(self.b().recording_stopped_at)


class SplitTest(LiveTestCase):
    """Long streams on a server with a bucket, saved in parts before they fill the disk."""

    env = {'S3_BUCKET': 'bucket'}
    service, say_sizes, tick, recorded, b, notices, end, go = (
        GuardTest.service, GuardTest.say_sizes, GuardTest.tick, GuardTest.recorded, GuardTest.b, GuardTest.notices,
        GuardTest.end, GuardTest.go)

    def setUp(self):
        super().setUp()
        from fireshare import live_service
        self.svc = self.service()
        self.grace = live_service.END_GRACE_SECONDS
        self.say_sizes()

    def limit(self, used, limit):
        """A storage limit, and what the library takes of it."""
        from fireshare import storage_usage
        self._patch(mock.patch.object(storage_usage, 'limit_bytes', lambda: limit))
        self._patch(mock.patch.object(storage_usage, 'library_usage', lambda refresh=False: {'used_bytes': used}))

    def rows(self, uid=OWNER):
        from fireshare.models import LiveBroadcast
        return LiveBroadcast.query.filter_by(user_id=uid).order_by(LiveBroadcast.started_at).all()

    def fill(self, uid=OWNER, gib=16, minutes=60):
        """An hour's stream in twelve files, `gib` in all. Returns the files."""
        self.go(uid, minutes)
        return [self.recorded(uid, gib * GIB // 12, m) for m in range(60, 0, -5)]

    def vod(self, b, text=b'vod', ago=0):
        """What finalize leaves of a part."""
        from fireshare import db, live_streaming
        path = live_streaming.vod_dir(b.id) / live_streaming.VOD_FILE
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text)
        b.status, b.file_size = 'ready', len(text)
        db.session.commit()
        return path

    def test_at_80_percent_the_stream_goes_on_in_a_new_part(self):
        from fireshare import live_streaming
        files = self.fill()
        self.free = 4 * GIB + 100 * MIB
        self.tick()
        with self.app.app_context():
            self.assertEqual([b.part for b in self.rows()], [None])
        self.free = 4 * GIB - 100 * MIB
        self.tick()
        # MediaMTX isn't touched, and nobody is told: nothing is lost.
        self.assertEqual((self.unrecorded, self.notices(), self.kicked_publishers), (set(), [], []))
        with self.app.app_context():
            first, second = self.rows()
            self.assertEqual((first.status, first.part, first.stream_id), ('processing', 1, first.id))
            self.assertEqual((second.status, second.part, second.stream_id, second.save), ('live', 2, first.id, True))
            self.assertEqual(self.finalized, [first.id])
            self.assertEqual(self.svc.rooms[OWNER].broadcast_id, second.id)
            segments = live_streaming.recording_segments
            self.assertEqual(segments('live/u1', first.started_at, first.ended_at), files[:-1])
            self.assertEqual(segments('live/u1', second.started_at, None, exact=True), files[-1:])
            began = first.started_at
        # The page shows one stream.
        self.login()
        status = self.status()
        self.assertEqual(status['broadcast']['started_at'], began.isoformat() + 'Z')
        self.assertNotIn('recorded_seconds', status['broadcast'])
        with self.app.app_context():
            self.assertEqual(live_streaming.usage_summary()['last_7_days']['streams'], 1)

    def test_a_small_disk_splits_while_ten_more_minutes_fit(self):
        # 1 GiB kept free, half for the join, half for the next file.
        self.fill(gib=6)
        self.free = 2 * GIB + MIB
        self.tick()
        self.assertEqual(self.finalized, [])
        self.free = 2 * GIB - MIB
        self.tick()
        self.assertEqual(len(self.finalized), 1)

    def test_a_full_disk_with_little_recorded_is_not_split(self):
        self.fill(gib=1)
        self.free = GIB + 100 * MIB
        self.tick()
        self.assertEqual((self.finalized, self.unrecorded), ([], set()))

    def test_every_stream_is_split_at_once(self):
        alice = self.add_streamer('alice')
        self.fill(gib=8)
        self.fill(alice, gib=8)
        self.free = 4 * GIB - 100 * MIB
        self.tick()
        self.assertEqual(len(self.finalized), 2)
        with self.app.app_context():
            for uid in (OWNER, alice):
                self.assertEqual([(b.part, b.status) for b in self.rows(uid)], [(1, 'processing'), (2, 'live')])

    def test_the_part_before_has_to_be_gone_first(self):
        self.fill()
        self.free = 4 * GIB - 100 * MIB
        self.tick()
        self.recorded(OWNER, 9 * GIB, 3)
        self.free = 10 * GIB + 200 * MIB
        self.assertEqual(len(self.finalized), 1)
        with mock.patch('fireshare.live_service.SPLIT_SHARE', 0.2):
            self.tick()
            self.assertEqual(len(self.finalized), 1)
            with self.app.app_context():
                local = self.vod(self.rows()[0])
            self.tick()
            self.assertEqual(len(self.finalized), 1)
            local.unlink()
            self.tick()
        self.assertEqual(len(self.finalized), 2)
        with self.app.app_context():
            rows = self.rows()
            self.assertEqual([b.part for b in rows], [1, 2, 3])
            self.assertEqual({b.stream_id for b in rows}, {rows[0].id})

    def test_an_upload_too_slow_for_the_disk_stops_recording(self):
        self.fill()
        self.free = 4 * GIB - 100 * MIB
        self.tick()
        self.free = GIB
        self.tick()
        self.assertEqual(self.unrecorded, {'live/u1'})
        self.login()
        # Both parts count.
        self.assertAlmostEqual(self.status()['broadcast']['recorded_seconds'], 3600, delta=30)

    def test_with_no_storage_left_every_stream_stops_being_recorded(self):
        alice = self.add_streamer('alice')
        self.fill(gib=8)
        self.fill(alice, gib=8)
        self.limit(used=85 * GIB, limit=100 * GIB)
        self.free = 4 * GIB + 100 * MIB
        self.tick()
        self.assertEqual(self.unrecorded, set())
        self.free = 4 * GIB - 100 * MIB
        self.tick()
        self.tick()
        self.assertEqual(self.unrecorded, {'live/u1', self.path(alice)})
        self.assertEqual((self.finalized, sorted(self.notices())), ([], [OWNER, alice]))
        with self.app.app_context():
            for uid in (OWNER, alice):
                rows = self.rows(uid)
                self.assertEqual([(b.part, b.status) for b in rows], [(None, 'live')])
                self.assertIsNotNone(rows[0].recording_stopped_at)

    def test_with_room_in_storage_it_goes_on(self):
        self.fill()
        self.limit(used=83 * GIB, limit=100 * GIB)
        self.free = 4 * GIB - 100 * MIB
        self.tick()
        self.assertEqual((len(self.finalized), self.unrecorded), (1, set()))

    def test_without_a_bucket_there_is_nothing_to_split_for(self):
        self.app.config['S3_BUCKET'] = ''
        self.fill()
        self.free = 3 * GIB
        with mock.patch('fireshare.live_service.SPLIT_SHARE', 0.5):
            self.tick()
        self.assertEqual((self.finalized, self.unrecorded), ([], set()))

    def test_a_stream_that_dropped_out_is_not_split_until_it_is_back(self):
        self.fill()
        gone = self.paths.pop('live/u1')
        self.free = 4 * GIB - 100 * MIB
        self.tick()
        self.assertEqual(self.finalized, [])
        self.paths['live/u1'] = gone
        self.tick()
        self.assertEqual(len(self.finalized), 1)

    def test_a_file_just_begun_is_too_short_for_a_clip(self):
        self.go(minutes=60)
        for m in (60, 40, 20):
            self.recorded(OWNER, 5 * GIB, m)
        self.recorded(OWNER, 0, 1)
        self.free = 6 * GIB
        self.tick()
        self.assertEqual((self.finalized, self.unrecorded), ([], set()))

    def test_viewers_streams_are_not_started_again(self):
        self.fill()
        room = self.svc.rooms[OWNER]
        with mock.patch.object(room.edge, 'sync') as edge, mock.patch.object(room.ladder, 'tick') as ladder:
            self.tick()
            self.free = 4 * GIB - 100 * MIB
            self.tick()
            self.tick()
            self.assertEqual(len(self.finalized), 1)
        self.assertEqual({c.args[0] for c in edge.call_args_list}, {self.finalized[0]})
        self.assertEqual({c.args[0] for c in ladder.call_args_list}, {self.finalized[0]})

    def test_chat_markers_and_polls_follow_the_cut(self):
        from fireshare import db, live_polls
        from fireshare.models import LiveChatMessage, LiveMarker, LivePoll
        self.fill()
        minute = 60000
        with self.app.app_context():
            b = self.b()
            bid = b.id
            at = {}
            for name, offset in (('old', 20 * minute), ('new', 57 * minute)):
                m = LiveChatMessage(broadcast_id=bid, offset_ms=offset, created_at=datetime.utcnow(), name='x',
                                    role='user', text=name)
                db.session.add_all([m, LiveMarker(broadcast_id=bid, offset_ms=offset, label=name,
                                                  created_at=datetime.utcnow())])
                db.session.flush()
                at[name] = m.id
            poll = live_polls.start(b, 40 * minute, 'Q?', ['a', 'b'], 300, OWNER)
            b.pinned_message_id, b.pinned_by = at['old'], 'x'
            db.session.commit()
            poll_id = poll.id
        self.free = 4 * GIB - 100 * MIB
        self.tick()
        with self.app.app_context():
            first, second = self.rows()
            for model, field in ((LiveChatMessage, 'text'), (LiveMarker, 'label')):
                rows = {getattr(m, field): (m.broadcast_id, m.offset_ms) for m in model.query.all()}
                self.assertEqual(rows['old'], (first.id, 20 * minute))
                self.assertEqual(rows['new'][0], second.id)
                self.assertAlmostEqual(rows['new'][1], 2 * minute, delta=2000)
            # One still open goes along, whenever it started.
            poll = db.session.get(LivePoll, poll_id)
            self.assertEqual((poll.broadcast_id, poll.offset_ms), (second.id, 0))
            # The room keeps showing the chat, and what was pinned, from before.
            room = self.svc.rooms[OWNER]
            self.assertEqual([m['text'] for m in self.svc.history(room)], ['old', 'new'])
            state = self.svc.room_state(room, second)
            self.assertEqual((state['part'], state['pinned']['text']), (2, 'old'))
            self.assertEqual(list(room.markers.values()), ['new'])

    def test_chat_nobody_will_replay_goes_when_the_stream_ends(self):
        from fireshare import db, live_streaming
        from fireshare.models import LiveChatMessage
        self.fill()
        with self.app.app_context():
            b = self.b()
            b.save = False
            db.session.add(LiveChatMessage(broadcast_id=b.id, offset_ms=5, created_at=datetime.utcnow(), name='x',
                                           role='user', text='hi'))
            db.session.commit()
        self.free = 4 * GIB - 100 * MIB
        self.tick()
        with self.app.app_context():
            first, second = self.rows()
            live_streaming.finalize(first.id)
            self.assertEqual((first.status, LiveChatMessage.query.count()), ('discarded', 1))
            last = second.id
        self.end()
        with self.app.app_context():
            live_streaming.finalize(last)
            self.assertEqual(LiveChatMessage.query.count(), 0)

    def test_clips_follow_the_part_they_are_from(self):
        from fireshare import db
        from fireshare.models import Video
        self.fill()
        early, late = self.add_video(b'a', path='a.mp4'), self.add_video(b'b', path='b.mp4')
        with self.app.app_context():
            for vid, start in ((early, 600), (late, 3420)):
                v = Video.query.filter_by(video_id=vid).one()
                v.source_kind, v.source_id, v.source_start = 'live', self.b().id, start
            db.session.commit()
        self.free = 4 * GIB - 100 * MIB
        self.tick()
        with self.app.app_context():
            first, second = self.rows()
            v = {x.video_id: x for x in Video.query.all()}
            self.assertEqual((v[early].source_id, v[early].source_start), (first.id, 600))
            self.assertEqual(v[late].source_id, second.id)
            self.assertAlmostEqual(v[late].source_start, 120, delta=2)

    def test_a_restarted_service_carries_on_with_the_part_that_is_live(self):
        self.fill()
        self.free = 4 * GIB - 100 * MIB
        self.tick()
        self.svc = self.service()
        with self.app.app_context():
            with mock.patch('fireshare.live_streaming.live_paths', return_value={'live/u1'}):
                self.svc._close_stale_on_start()
            first, second = self.rows()
            self.assertEqual((self.svc.rooms[OWNER].broadcast_id, self.finalized), (second.id, [first.id]))

    def test_a_saved_part_moves_to_the_bucket_at_once(self):
        import os
        import shutil as sh
        from fireshare import remote_storage as rs
        self._patch(mock.patch.object(rs, 'check_bucket', lambda app: True))
        self._patch(mock.patch.object(rs, 'upload', lambda path, key: sh.copyfile(path, self.data / key.replace('/', '_'))))
        self.app.config['S3_OFFLOAD_DELAY_MINUTES'] = 10
        self.fill()
        self.free = 4 * GIB - 100 * MIB
        self.tick()
        with self.app.app_context():
            first, second = self.rows()
            local = self.vod(first)
            rs.queue('vod', first.id, now=True)
            self.assertLess(rs.next_due(self.app), os.path.getmtime(local))
            with mock.patch('subprocess.Popen') as run:
                self.svc.offload_when_due()
            run.assert_called_once()
            rs.offload_due()
            self.assertFalse(local.exists())
            self.assertIsNotNone(rs.rows_for('vod', first.id).get('video'))
            # The last part waits, as any VOD does.
            local = self.vod(second)
            rs.queue('vod', second.id)
            rs.offload_due()
            self.assertTrue(local.exists())

    def test_what_storage_has_no_room_for_stays_on_disk(self):
        import os
        import shutil as sh
        import time
        from fireshare import db, remote_storage as rs
        self._patch(mock.patch.object(rs, 'check_bucket', lambda app: True))
        self._patch(mock.patch.object(rs, 'upload', lambda path, key: sh.copyfile(path, self.data / key.replace('/', '_'))))
        self.go()
        with self.app.app_context():
            b = self.b()
            local = self.vod(b)
            os.utime(local, (time.time() - 3600,) * 2)
            b.recording_stopped_at = datetime.utcnow()
            db.session.commit()
            self.limit(used=101 * GIB, limit=100 * GIB)
            rs.queue('vod', b.id, now=True)
            rs.offload_due()
            self.assertTrue(local.exists())
            self.limit(used=99 * GIB, limit=100 * GIB)
            rs.queue('vod', b.id, now=True)
            rs.offload_due()
            self.assertFalse(local.exists())


class MediaMtxTest(unittest.TestCase):
    """What MediaMTX is asked. The answers are as its v1.22.1 gives them."""

    def test_a_paths_own_settings_only_turn_recording_off(self):
        from fireshare import live_streaming as live
        with mock.patch.object(live.requests, 'post', return_value=mock.Mock(ok=True)) as post:
            self.assertTrue(live.set_recording('live/u7', False))
        self.assertEqual(post.call_args.args, ('http://127.0.0.1:9997/v3/config/paths/replace/live/u7',))
        self.assertEqual(post.call_args.kwargs['json'], {'record': False})

    def test_and_are_taken_away_again(self):
        from fireshare import live_streaming as live
        for ok, status, done in ((True, 200, True), (False, 404, True), (False, 500, False)):
            with mock.patch.object(live.requests, 'delete', return_value=mock.Mock(ok=ok, status_code=status)) as gone:
                self.assertEqual(live.set_recording('live/u7', True), done, status)
            self.assertEqual(gone.call_args.args, ('http://127.0.0.1:9997/v3/config/paths/delete/live/u7',))

    def test_which_paths_it_was_told_not_to_record(self):
        from fireshare import live_streaming as live
        items = [{'name': '~^live/u[1-9][0-9]{0,9}$', 'record': True}, {'name': 'live/u7', 'record': False},
                 {'name': '~^live-sizes/u[1-9][0-9]{0,9}-[1-9][0-9]{2,3}$', 'record': False}]
        with mock.patch.object(live, 'mediamtx_get', return_value={'items': items}):
            self.assertEqual(live.unrecorded_paths(), {'live/u7'})
        with mock.patch.object(live, 'mediamtx_get', side_effect=live.requests.ConnectionError):
            self.assertIsNone(live.unrecorded_paths())


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'needs ffmpeg')
class JoinTest(LiveTestCase):
    """VODs made on a disk without room for a second copy of the recording."""

    SECONDS = 3

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.samples = Path(tempfile.mkdtemp(prefix='fireshare-samples-'))
        cls.addClassCleanup(shutil.rmtree, cls.samples, ignore_errors=True)
        cls.film(cls.samples / 'whole.mp4', 3 * cls.SECONDS)
        # Cut the way MediaMTX does: each file on a keyframe, its times from 0.
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', str(cls.samples / 'whole.mp4'), '-c', 'copy',
                        '-f', 'segment', '-segment_time', str(cls.SECONDS), '-reset_timestamps', '1',
                        '-segment_format', 'mp4', '-segment_format_options',
                        'movflags=+empty_moov+default_base_moof+frag_keyframe', str(cls.samples / 'part%d.mp4')],
                       check=True, capture_output=True)
        cls.film(cls.samples / 'other.mp4', cls.SECONDS, size='160x90')

    @staticmethod
    def film(path, seconds, size='320x180'):
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i', f'testsrc2=size={size}:rate=30:d={seconds}',
                        '-f', 'lavfi', '-i', f'sine=r=48000:d={seconds}', '-c:v', 'libx264', '-preset', 'ultrafast',
                        '-pix_fmt', 'yuv420p', '-g', '30', '-c:a', 'aac',
                        '-movflags', '+empty_moov+default_base_moof+frag_keyframe', str(path)],
                       check=True, capture_output=True)

    def setUp(self):
        super().setUp()
        from fireshare import fmp4_join, live_streaming
        self._patch(mock.patch('fireshare.remote_storage.queue'))
        # The disk: what the test says is free, less what the live folder has grown by.
        # Numbers as small as these recordings.
        self._patch(mock.patch.object(live_streaming, 'SPARE_BYTES', 100_000))
        self._patch(mock.patch.object(fmp4_join, 'SPARE_BYTES', 20_000))
        self._patch(mock.patch.object(fmp4_join.shutil, 'disk_usage', lambda _: mock.Mock(free=self.left())))
        self._patch(mock.patch.object(live_streaming, 'disk_free', lambda app=None: self.left()))
        self.start = datetime.utcnow() - timedelta(minutes=1)
        self.segments = []
        for i in range(3):
            self.segment(f'part{i}.mp4')
        self.size = sum(p.stat().st_size for p in self.segments)
        self.largest = max(p.stat().st_size for p in self.segments)
        self.bid = self.add_broadcast(status='processing', started_at=self.start, ended_at=datetime.utcnow(),
                                      save=True)
        self.folder = self.root() / 'vods' / self.bid
        self.set_free(self.largest + 60_000)

    def root(self):
        from fireshare import live_streaming
        with self.app.app_context():
            return live_streaming.live_root()

    def used(self):
        return sum(p.stat().st_size for p in self.root().rglob('*') if p.is_file())

    def set_free(self, free):
        self.free = self.lowest = free
        self.used_before = self.used()

    def left(self):
        left = self.free - (self.used() - self.used_before)
        self.lowest = min(self.lowest, left)
        return left

    def segment(self, sample):
        from fireshare import live_streaming
        with self.app.app_context():
            folder = live_streaming.rec_dir(live_streaming.path_for(OWNER))
        folder.mkdir(parents=True, exist_ok=True)
        began = self.start + timedelta(seconds=self.SECONDS * len(self.segments))
        path = folder / (began.strftime('%Y-%m-%d_%H-%M-%S-%f') + '+0000.mp4')
        shutil.copyfile(self.samples / sample, path)
        self.segments.append(path)
        return path

    def finalize(self):
        from fireshare import db, live_streaming
        from fireshare.models import LiveBroadcast
        with self.app.app_context():
            live_streaming.finalize(self.bid)
            b = db.session.get(LiveBroadcast, self.bid)
            return b.status, b.duration

    def frames(self, path):
        """What every frame of the file decodes to, picture and sound."""
        out = subprocess.run(['ffmpeg', '-v', 'error', '-i', str(path), '-f', 'framemd5', '-'], check=True,
                             capture_output=True, text=True)
        self.assertEqual(out.stderr, '')
        return sorted((line.split(',')[0], line.split(',')[-1].strip()) for line in out.stdout.splitlines()
                      if not line.startswith('#'))

    def assert_whole_vod(self):
        from fireshare import util
        vod = self.folder / 'vod.mp4'
        self.assertEqual(self.frames(vod), self.frames(self.samples / 'whole.mp4'))
        self.assertTrue(util.moov_before_mdat(vod))
        self.assertEqual({p.name for p in self.folder.iterdir()}, {'vod.mp4', 'poster.jpg'})
        self.assertEqual([p for p in self.segments if p.exists()], [])

    def test_with_room_it_is_copied(self):
        self.set_free(10 * self.size + 200_000)
        with mock.patch('fireshare.fmp4_join.begin') as begin:
            status, duration = self.finalize()
        begin.assert_not_called()
        self.assertEqual(status, 'ready')
        self.assertAlmostEqual(duration, 9, delta=0.1)
        self.assertEqual([p for p in self.segments if p.exists()], [])

    def test_without_room_for_a_copy_the_vod_is_the_same(self):
        self.assertLess(self.free, self.size)
        status, duration = self.finalize()
        self.assertEqual(status, 'ready')
        self.assertAlmostEqual(duration, 9, delta=0.1)
        self.assert_whole_vod()
        self.assertGreater(self.lowest, 20_000 - 1)

    def test_the_parts_of_a_stream_are_the_whole_of_it(self):
        from fireshare import db, live_streaming
        from fireshare.models import LiveBroadcast
        with self.app.app_context():
            b = db.session.get(LiveBroadcast, self.bid)
            b.status, b.ended_at = 'live', None
            db.session.commit()
            with mock.patch('fireshare.live_clips.CAPTURE_SECONDS', 30):
                last = live_streaming.split(b)
            last_id = last.id
            self.assertEqual(live_streaming.stream_started_at(last), self.start)
            self.set_free(self.largest + 200_000)
            live_streaming.finalize(self.bid)
            # The file being recorded is the next part's.
            self.assertEqual([p.exists() for p in self.segments], [False, False, True])
            last.status, last.ended_at = 'processing', datetime.utcnow()
            db.session.commit()
            live_streaming.finalize(last_id)
            parts = live_streaming.parts_of(last)
            self.assertEqual([(p.part, p.status) for p in parts], [(1, 'ready'), (2, 'ready')])
            self.assertAlmostEqual(parts[0].duration, 6, delta=0.1)
            self.assertAlmostEqual(parts[1].duration, 3, delta=0.1)
        picture = [f for bid in (self.bid, last_id) for f in self.frames(self.root() / 'vods' / bid / 'vod.mp4')
                   if f[0] == '0']
        self.assertEqual(sorted(picture), [f for f in self.frames(self.samples / 'whole.mp4') if f[0] == '0'])

    def as_mediamtx(self, path, late=0):
        """Lay a file out as MediaMTX does: each frame with its own length, size and flags,
        the tracks in any order. `late` is how long after the sound its picture starts."""
        from fireshare import fmp4_join
        recorded, data = fmp4_join._Recorded(path), path.read_bytes()
        out = [recorded.header]
        for n, i in enumerate(range(0, len(recorded.runs), 2)):
            runs = recorded.runs[i:i + 2][::-1 if n % 2 else 1]

            def moof(offset):
                trafs = []
                for run in runs:
                    track = recorded.tracks[run.track]
                    if track.video:
                        flags, time = 0xF01, run.time + round(late * track.timescale)
                        frames = [struct.pack('>4I', *f[:2], 0 if k in run.keys else 0x10000, f[2])
                                  for k, f in enumerate(zip(run.durations, run.sizes, run.shifts))]
                    else:
                        flags, time = 0x301, run.time
                        frames = [struct.pack('>2I', *f) for f in zip(run.durations, run.sizes)]
                    trafs.append(box(b'traf', full(b'tfhd', 0, 0x20000, struct.pack('>I', run.track)),
                                     full(b'tfdt', 1, 0, struct.pack('>Q', time)),
                                     full(b'trun', 1, flags, struct.pack('>Ii', len(frames), offset), *frames)))
                    offset += sum(run.sizes)
                return box(b'moof', full(b'mfhd', 0, 0, struct.pack('>I', n)), *trafs)
            out += [moof(len(moof(0)) + 8),
                    box(b'mdat', *(data[r.offset:r.offset + sum(r.sizes)] for r in runs))]
        path.write_bytes(b''.join(out))

    def packets(self, path):
        """The file's packets as they are stored, and when each is decoded."""
        found = {'0': [], '1': []}
        for line in subprocess.run(['ffmpeg', '-v', 'error', '-i', str(path), '-c', 'copy', '-f', 'framemd5', '-'],
                                   check=True, capture_output=True, text=True).stdout.splitlines():
            if not line.startswith('#'):
                stream, dts, *_, digest = (x.strip() for x in line.split(','))
                found[stream].append((int(dts), digest))
        return found

    def test_files_as_mediamtx_writes_them(self):
        for i, path in enumerate(self.segments):
            self.as_mediamtx(path, late=0.02 if i else 0)
        wanted = [self.packets(p) for p in self.segments]
        self.set_free(self.largest + 60_000)
        self.assertEqual(self.finalize()[0], 'ready')
        got = self.packets(self.folder / 'vod.mp4')
        for stream in '01':
            self.assertEqual([d for _, d in got[stream]], [d for w in wanted for _, d in w[stream]])
            times = [t for t, _ in got[stream]]
            self.assertEqual(times, sorted(set(times)))

    def test_every_frame_is_shown_when_the_sound_leads(self):
        # With B-frames, as OBS sends them: the last frames shown aren't the last decoded.
        sample = self.samples / 'bframes.mp4'
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', str(self.samples / 'other.mp4'), '-c:v', 'libx264',
                        '-preset', 'veryfast', '-bf', '2', '-g', '30', '-c:a', 'copy',
                        '-movflags', '+empty_moov+default_base_moof+frag_keyframe', str(sample)],
                       check=True, capture_output=True)
        for files in (1, 3):
            for path in self.segments:
                path.unlink(missing_ok=True)
            self.segments = []
            for _ in range(files):
                self.as_mediamtx(self.segment(sample.name), late=0.04)
            self.bid = self.add_broadcast(status='processing', started_at=self.start, ended_at=datetime.utcnow(),
                                          save=True)
            self.set_free(GIB)
            with mock.patch('fireshare.live_streaming.disk_floor', return_value=GIB):
                self.assertEqual(self.finalize()[0], 'ready')
            vod = self.root() / 'vods' / self.bid / 'vod.mp4'
            picture = [f for f in self.frames(vod) if f[0] == '0']
            self.assertEqual(picture, sorted([f for f in self.frames(sample) if f[0] == '0'] * files))

    def test_nothing_is_deleted_before_it_plays_from_the_vod(self):
        from fireshare import fmp4_join
        real, seen = fmp4_join._check, []

        def check(path, at, streams):
            seen.append((round(at), [p.exists() for p in self.segments]))
            return real(path, at, streams)
        with mock.patch.object(fmp4_join, '_check', check):
            self.finalize()
        self.assertEqual(seen, [(0, [True, True, True]), (3, [False, True, True]), (6, [False, False, True])])

    def test_a_vod_that_would_not_play_costs_nothing(self):
        from fireshare import fmp4_join
        before = [p.read_bytes() for p in self.segments]
        real = fmp4_join._index
        # Every frame looked for in the wrong place.
        with mock.patch.object(fmp4_join, '_index', lambda table, base: real(table, base + 999)):
            status, _ = self.finalize()
        self.assertEqual(status, 'failed')
        self.assertEqual([(self.folder / 'recording' / p.name).read_bytes() for p in self.segments], before)

    def test_a_join_that_does_not_fit_leaves_the_disk_as_it_was(self):
        self.set_free(self.largest)
        with mock.patch('fireshare.live_streaming._copy_join') as copy:
            status, _ = self.finalize()
        copy.assert_not_called()
        self.assertEqual(status, 'failed')
        kept = self.folder / 'recording'
        self.assertEqual({p.name for p in kept.iterdir()}, {p.name for p in self.segments})
        self.assertEqual({p.name for p in self.folder.iterdir()}, {'recording'})
        self.assertEqual((self.lowest, self.left()), (self.free, self.free))

    def test_other_settings_need_room_for_a_copy(self):
        self.segment('other.mp4')
        self.set_free(self.largest + 60_000)
        self.assertEqual(self.finalize()[0], 'failed')
        self.assertEqual(self.left(), self.free)
        self.assertEqual(len(list((self.folder / 'recording').iterdir())), 4)

    def test_other_settings_are_ffmpegs_when_a_copy_fits(self):
        self.segment('other.mp4')
        self.set_free(self.used() + 60_000)
        with mock.patch('fireshare.live_streaming._copy_join', return_value='tried') as copy:
            self.finalize()
        copy.assert_called_once()

    def test_a_disk_that_fills_up_half_way_loses_nothing(self):
        from fireshare import fmp4_join
        real = fmp4_join._copy

        def copy(path, out, piece):
            real(path, out, piece)
            if path == self.segments[0]:
                self.free = 0  # An upload took the rest.
        with mock.patch.object(fmp4_join, '_copy', copy):
            status, _ = self.finalize()
        self.assertEqual(status, 'failed')
        kept = self.folder / 'recording'
        self.assertEqual({p.name for p in kept.iterdir()}, {'vod.mp4', *(p.name for p in self.segments[1:])})
        # What is in the unfinished VOD still plays.
        out = subprocess.run(['ffmpeg', '-v', 'quiet', '-i', str(kept / 'vod.mp4'), '-map', '0:v', '-f', 'framemd5', '-'],
                             capture_output=True, text=True).stdout
        self.assertEqual(len([x for x in out.splitlines() if not x.startswith('#')]), 30 * self.SECONDS)

    def test_a_restart_half_way_carries_on(self):
        from fireshare import fmp4_join

        class Killed(BaseException):
            pass
        real = fmp4_join._copy

        def copy(path, out, piece):
            if path == self.segments[1]:
                with open(out, 'r+b') as f:
                    f.seek(piece['to'])
                    f.write(b'half of it')
                raise Killed
            real(path, out, piece)
        with mock.patch.object(fmp4_join, '_copy', copy), self.assertRaises(Killed):
            self.finalize()
        self.assertEqual([p.exists() for p in self.segments], [False, True, True])
        self.assertEqual(self.finalize()[0], 'ready')
        self.assert_whole_vod()

    def test_a_restart_after_the_last_file_is_in(self):
        with mock.patch('fireshare.live_streaming._probe', side_effect=KeyboardInterrupt), \
                self.assertRaises(KeyboardInterrupt):
            self.finalize()
        self.assertEqual([p.exists() for p in self.segments], [False, False, False])
        self.assertEqual(self.finalize()[0], 'ready')
        self.assert_whole_vod()

    def test_a_file_cut_off_in_its_first_second(self):
        # MediaMTX was killed: the last file has a header and half a fragment.
        data = (self.samples / 'part0.mp4').read_bytes()
        last = self.segment('part0.mp4')
        last.write_bytes(data[:data.index(b'moof') + 200])
        self.set_free(self.largest + 60_000)
        self.assertEqual(self.finalize()[0], 'ready')
        self.assert_whole_vod()


if __name__ == '__main__':
    unittest.main()
