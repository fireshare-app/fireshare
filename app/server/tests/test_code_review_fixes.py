"""Tests for what a code review of the 2.0 branch found:

- the viewer limit turned out the viewers it counted, on their next status poll;
- an account deleted or disabled with its chat socket open went on chatting;
- a ban lifted in the dialog did not reach the banned chatter;
- a render died when its web worker reached gunicorn's request limit;
- a render was held to ffprobe's r_frame_rate, which is no frame rate for a
  variable-rate file, and its timeout was worked out before the original was fetched;
- saving a plain crop deleted the cut the video had before the new one existed;
- a file made faststart was no longer known by the hash it had before (uploads), or
  by the hash it has now (the Library tool);
- a stream's recording was looked for by its account, which may be gone.

Run from app/server, with the server's requirements installed:

    python -m unittest discover -s tests
"""
import asyncio
import io
import json
import os
import sys
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from click.testing import CliRunner

from fireshare import util, video_edit

from apptest import AppTestCase
from test_faststart import SIGNATURE, at_end, at_front, fake_ffmpeg
from test_live_stream import LiveTestCase, OWNER, _FakeWS
import test_video_editor
from test_video_editor import HAVE_FFMPEG, edit


class ViewerLimitTest(LiveTestCase):
    def setUp(self):
        super().setUp()
        self.set_live_config(max_viewers=2)
        self.go_live(OWNER, viewers=2)

    def test_a_viewer_already_watching_keeps_the_stream_when_the_room_fills(self):
        status = self.status(ticket=self.ticket())
        self.assertNotIn('full', status)
        self.assertIn('playlist', status)

    def test_someone_new_is_still_refused(self):
        status = self.status()
        self.assertTrue(status['full'])
        self.assertNotIn('playlist', status)

    def test_only_this_rooms_own_ticket_counts(self):
        alice = self.add_streamer('alice')
        self.assertTrue(self.status(ticket='made-up').get('full'))
        self.assertTrue(self.status(ticket=self.ticket(alice)).get('full'))
        # Nor one from before the room's access last changed.
        old = self.ticket()
        self.channel(OWNER, ticket_version=self.channel().ticket_version + 1)
        self.assertTrue(self.status(ticket=old).get('full'))


class _TalkingSocket(_FakeWS):
    """A chat socket that sends `messages` and then goes away."""

    def __init__(self, ticket, messages):
        super().__init__()
        self.request = SimpleNamespace(path=f'/_chat/?ticket={ticket}')
        self.messages = [json.dumps(m) for m in messages]

    def __aiter__(self):
        return self

    async def __anext__(self):
        if not self.messages or self.closed:
            raise StopAsyncIteration
        return self.messages.pop(0)


class ChatAccountGoneTest(LiveTestCase):
    def setUp(self):
        super().setUp()
        from fireshare import live_service
        self.ls = live_service
        self.svc = live_service.LiveService(self.app)
        self.said = []
        self.svc.broadcast = lambda uid, payload, only=None: self.said.append(payload)
        self.uid = self.add_user('plain')
        self.mod = self.add_user('mod', permissions=['moderate_live_chat'])
        self.bid = self.add_broadcast(OWNER, started_at=datetime.utcnow() - timedelta(seconds=30))
        with self.app.app_context():
            self.svc.room(OWNER).broadcast_id = self.bid

    def conn(self, uid, role='user'):
        return self.ls.Conn(_FakeWS(), {'ch': OWNER, 'v': 1, 'uid': uid, 'name': 'plain', 'role': role,
                                        'ip': '10.0.0.9'})

    def messages(self):
        from fireshare.models import LiveChatMessage
        with self.app.app_context():
            return [(m.user_id, m.text) for m in LiveChatMessage.query.all()]

    def delete(self, uid):
        from fireshare import db
        from fireshare.models import User
        with self.app.app_context():
            User.query.filter_by(id=uid).delete()
            db.session.commit()

    def test_a_disabled_account_says_no_more(self):
        conn = self.conn(self.uid)
        with self.app.app_context():
            self.assertIsNone(self.svc.on_send(conn, 'before'))
        self.set_permissions(self.uid, disabled=True)
        with self.app.app_context():
            self.assertIs(self.svc.on_send(conn, 'after'), self.ls.ACCOUNT_GONE)
        self.assertEqual(self.messages(), [(self.uid, 'before')])

    def test_nothing_is_saved_under_a_deleted_accounts_id(self):
        conn = self.conn(self.uid)
        self.delete(self.uid)
        with self.app.app_context():
            self.assertIs(self.svc.on_send(conn, 'still here'), self.ls.ACCOUNT_GONE)
        self.assertEqual(self.messages(), [])

    def test_a_deleted_moderator_moderates_no_more(self):
        conn = self.conn(self.mod, role='mod')
        self.delete(self.mod)
        with self.app.app_context():
            self.assertIs(self.svc.on_mod(conn, {'action': 'clear'}), self.ls.ACCOUNT_GONE)

    def test_the_socket_is_closed(self):
        from fireshare import live_streaming
        with self.app.app_context():
            ticket = live_streaming.chat_ticket({'ch': OWNER, 'v': self.channel().ticket_version, 'uid': self.uid,
                                                 'name': 'plain', 'role': 'user', 'ip': '10.0.0.9'})
        self.set_permissions(self.uid, disabled=True)
        ws = _TalkingSocket(ticket, [{'type': 'send', 'text': 'one'}, {'type': 'send', 'text': 'two'}])
        asyncio.run(self.svc.handle(ws))
        self.assertEqual(ws.closed[0], 4403)
        self.assertEqual(self.messages(), [])
        self.assertEqual(self.svc.conns, set())


class LiftedRestrictionTest(LiveTestCase):
    def setUp(self):
        super().setUp()
        from fireshare import live_service
        self.ls = live_service
        self.svc = live_service.LiveService(self.app)

    def restrict(self, **values):
        from fireshare import db
        from fireshare.models import LiveChatRestriction
        with self.app.app_context():
            r = LiveChatRestriction(created_by=OWNER, **values)
            db.session.add(r)
            db.session.commit()
            return r.id

    def check(self):
        """One look by the service; what each connection was sent since the last."""
        async def look():
            self.svc._check_restrictions()
            await asyncio.sleep(0)
        with self.app.app_context():
            asyncio.run(look())
        sent = {}
        for c in self.svc.conns:
            sent[c.name] = [json.loads(m) for m in c.ws.sent]
            c.ws.sent.clear()
        return sent

    def test_a_ban_lifted_in_the_dialog_reaches_the_chatter(self):
        banned = self.restrict(kind='ban', ip='10.0.0.7', name='Owl')
        owl = self.ls.Conn(_FakeWS(), {'ch': OWNER, 'v': 1, 'uid': None, 'name': 'Owl', 'role': 'guest',
                                       'ip': '10.0.0.7'})
        wren = self.ls.Conn(_FakeWS(), {'ch': OWNER, 'v': 1, 'uid': None, 'name': 'Wren', 'role': 'guest',
                                        'ip': '10.0.0.8'})
        self.svc.conns = {owl, wren}
        with self.app.app_context():
            # What each was told when they connected.
            self.assertEqual(self.svc.you(owl)['restriction']['kind'], 'ban')
            self.assertIsNone(self.svc.you(wren)['restriction'])
        self.assertEqual(self.check(), {'Owl': [], 'Wren': []})

        self.login()
        self.assertEqual(self.client.delete(f'/api/restrictions/{banned}').status_code, 204)
        sent = self.check()
        self.assertEqual(sent['Wren'], [])
        self.assertEqual([(m['type'], m['you']['restriction']) for m in sent['Owl']], [('you', None)])
        # Told once.
        self.assertEqual(self.check(), {'Owl': [], 'Wren': []})

    def test_a_timeout_given_some_other_way_reaches_the_chatter_too(self):
        uid = self.add_user('plain')
        conn = self.ls.Conn(_FakeWS(), {'ch': OWNER, 'v': 1, 'uid': uid, 'name': 'plain', 'role': 'user'})
        self.svc.conns = {conn}
        with self.app.app_context():
            self.svc.you(conn)
        self.restrict(kind='timeout', user_id=uid, name='plain', until=datetime.utcnow() + timedelta(minutes=10))
        [message] = self.check()['plain']
        self.assertEqual(message['you']['restriction']['kind'], 'timeout')


class WorkerHoldTest(unittest.TestCase):
    def setUp(self):
        from fireshare import worker_hold
        self.hold = worker_hold
        self.worker = SimpleNamespace(max_requests=2040)
        worker_hold.attach(self.worker)
        self.addCleanup(worker_hold.attach, None)

    def test_a_held_worker_has_no_request_limit(self):
        with self.hold.hold():
            self.assertEqual(self.worker.max_requests, sys.maxsize)
            with self.hold.hold():
                self.assertEqual(self.hold.holding(), 2)
            # The first render is still running.
            self.assertEqual(self.worker.max_requests, sys.maxsize)
        self.assertEqual((self.worker.max_requests, self.hold.holding()), (2040, 0))

    def test_the_limit_comes_back_when_the_work_fails(self):
        def work():
            raise RuntimeError('ffmpeg fell over')
        with self.assertRaises(RuntimeError):
            self.hold.held(work)()
        self.assertEqual(self.worker.max_requests, 2040)

    def test_a_thread_target_runs_held(self):
        seen = []
        self.assertEqual(self.hold.held(lambda a, b=0: seen.append(self.worker.max_requests) or a + b)(1, b=2), 3)
        self.assertEqual(seen, [sys.maxsize])

    def test_no_worker_no_hold(self):
        self.hold.attach(None)
        with self.hold.hold():
            self.assertEqual(self.worker.max_requests, 2040)


class SourceRateTest(unittest.TestCase):
    def rate(self, real, average):
        return video_edit.source_rate({'r_frame_rate': real, 'avg_frame_rate': average})

    def test_a_constant_rate_file_keeps_its_exact_rate(self):
        self.assertEqual(self.rate('60000/1001', '60000/1001'), '60000/1001')
        self.assertEqual(self.rate('60/1', '359999/6000'), '60/1')

    def test_an_interlaced_files_field_rate_is_kept(self):
        self.assertEqual(self.rate('60000/1001', '30000/1001'), '60000/1001')

    def test_a_variable_rate_file_is_rendered_at_its_average(self):
        self.assertEqual(self.rate('90000/1', '2918750/50001'), '2918750/50001')
        self.assertEqual(self.rate('1000/1', '30/1'), '30/1')

    def test_whichever_ffprobe_gives(self):
        self.assertEqual(self.rate('30/1', '0/0'), '30/1')
        self.assertEqual(self.rate('0/0', '25/1'), '25/1')
        self.assertIsNone(self.rate('0/0', '0/0'))
        self.assertIsNone(video_edit.source_rate({}))


class _RenderCase(test_video_editor.RenderTests):
    """RenderTests' clip, app and helpers, without its tests run a second time."""
    vars().update({name: None for name in dir(test_video_editor.RenderTests) if name.startswith('test_')})


@unittest.skipUnless(HAVE_FFMPEG, 'needs ffmpeg and ffprobe')
class CropSaveTest(_RenderCase):
    """Saving a plain crop over the cut a video already has."""

    def setUp(self):
        super().setUp()
        job = self.job(self.render(edit((0, 4), (6, 9)))['id'])
        self.assertEqual(job['status'], 'done', job)
        self.before = self.info()
        self.assertTrue(self.before['edit'] and self.before['has_crop'])
        self.render_bytes = self.cropped.read_bytes()

    def assert_unchanged(self, job):
        self.assertIn('Nothing changed', job['error'])
        self.assertEqual(self.info(), self.before)
        self.assertEqual(self.cropped.read_bytes(), self.render_bytes)
        self.assertFalse(list(self.derived.glob('*partial*')))

    def test_the_new_clip_replaces_the_render(self):
        job = self.job(self.render(edit((2, 8)))['id'])
        self.assertEqual(job['status'], 'done', job)
        self.assertEqual(self.info(), {'start_time': 2, 'end_time': 8, 'has_crop': True, 'edit': None})
        self.assertNotEqual(self.cropped.read_bytes(), self.render_bytes)
        self.assertAlmostEqual(util.get_video_duration(self.cropped), 6, delta=0.5)
        self.assertFalse(list(self.derived.glob('*partial*')))

    def test_an_original_that_cannot_be_fetched_leaves_the_render_playing(self):
        with mock.patch('fireshare.api.editor.remote_storage.ensure_local_video', return_value=False):
            job = self.job(self.render(edit((2, 8)))['id'])
        self.assertEqual(job['status'], 'failed', job)
        self.assert_unchanged(job)

    def test_a_cut_that_fails_leaves_the_render_playing(self):
        with mock.patch('fireshare.api.editor.util.create_video_crop', return_value=False):
            job = self.job(self.render(edit((2, 8)))['id'])
        self.assertEqual(job['status'], 'failed', job)
        self.assertEqual([s['status'] for s in job['steps'] if s['key'] == 'render'], ['failed'])
        self.assert_unchanged(job)

    def test_going_back_to_the_whole_video_checks_the_original_first(self):
        with mock.patch('fireshare.api.editor.remote_storage.ensure_local_video', return_value=False):
            response = self.client.post(f'/api/video/{self.video_id}/revert')
            job = self.job(response.get_json()['render']['id'])
        self.assertEqual(job['status'], 'failed', job)
        self.assert_unchanged(job)

    def test_a_render_stopped_after_its_cut_was_replaced_says_so(self):
        from fireshare import edit_render
        steps = [edit_render.step('check', 'Checked the original', 'done'),
                 edit_render.step('render', 'Cut the clip', 'done'),
                 edit_render.step('poster', 'New poster')]
        self.assertTrue(edit_render._went_live(SimpleNamespace(steps=json.dumps(steps))))
        steps[1]['status'] = 'running'
        self.assertFalse(edit_render._went_live(SimpleNamespace(steps=json.dumps(steps))))

    def test_the_timeout_is_worked_out_once_the_original_is_fetched(self):
        order = []
        real = util.calculate_transcode_timeout
        with mock.patch('fireshare.api.editor.remote_storage.ensure_local_video',
                        side_effect=lambda video: order.append('fetch') or True), \
                mock.patch('fireshare.api.editor.util.calculate_transcode_timeout',
                           side_effect=lambda path: order.append('timeout') or real(path)):
            job = self.job(self.render(edit((0, 3), (5, 9)))['id'])
        self.assertEqual(job['status'], 'done', job)
        self.assertLess(order.index('fetch'), order.index('timeout'))


class RemuxedUploadHashTest(AppTestCase):
    """An upload made faststart is still known by the hash it arrived with."""

    def setUp(self):
        super().setUp()
        from fireshare.api import upload
        self._patch(mock.patch.object(upload, '_launch_scan_video'))
        self._patch(mock.patch.object(util, '_stream_signature', return_value=SIGNATURE))
        self._patch(mock.patch.object(util.sp, 'run', side_effect=fake_ffmpeg()))

    def hash_of(self, content):
        path = Path(self.tmp, 'to-hash.mp4')
        path.write_bytes(content)
        return util.video_id(path)

    def upload(self, content, name='clip.mp4'):
        return self.client.post('/api/upload/public', data={'file': (io.BytesIO(content), name)},
                                content_type='multipart/form-data')

    def index_upload(self, name='clip.mp4'):
        """What the upload's own scan does (it is stood in for): list the kept file."""
        from fireshare import db
        from fireshare.models import Video, VideoInfo
        path = self.videos / 'public uploads' / name
        video_id = util.video_id(path)
        with self.app.app_context():
            db.session.add(Video(video_id=video_id, extension='.mp4', path=f'public uploads/{name}', available=True))
            db.session.add(VideoInfo(video_id=video_id, title='Uploaded'))
            db.session.commit()
        return video_id

    def test_the_hash_it_arrived_with_is_kept(self):
        from fireshare.models import VideoHash
        self.assertEqual(self.upload(at_end(b'u')).status_code, 201)
        with self.app.app_context():
            self.assertEqual([(h.hash, h.video_id) for h in VideoHash.query.all()],
                             [(self.hash_of(at_end(b'u')), self.hash_of(at_front(b'u')))])

    def test_an_upload_already_faststart_has_only_its_id(self):
        from fireshare.models import VideoHash
        self.assertEqual(self.upload(at_front(b'f')).status_code, 201)
        with self.app.app_context():
            self.assertEqual(VideoHash.query.count(), 0)

    def test_a_client_asking_by_its_own_files_hash_is_told_it_is_here(self):
        self.assertEqual(self.upload(at_end(b'c')).status_code, 201)
        video_id = self.index_upload()
        self.login()
        secret = self.client.post('/api/account/upload-tokens', json={'name': 'sync'}).get_json()['token']['secret']
        self.client.post('/api/logout')
        headers = {'Authorization': f'Bearer {secret}'}

        def exists(file_hash):
            return self.client.get(f'/api/upload/token/exists?video_id={file_hash}', headers=headers).get_json()

        answer = exists(self.hash_of(at_end(b'c')))
        self.assertEqual((answer['exists'], answer['video_id'], answer['url']), (True, video_id, f'/w/{video_id}'))
        self.assertTrue(exists(video_id)['exists'])
        self.assertEqual(exists(self.hash_of(at_end(b'x'))), {'exists': False})

    def test_a_video_kept_from_before_uploads_were_remuxed_is_not_stored_twice(self):
        # In the library with the bytes it was uploaded with, index at the end.
        video_id = self.add_video(at_end(b'p'))
        response = self.upload(at_end(b'p'), name='again.mp4')
        self.assertEqual(response.status_code, 409, response.get_data(as_text=True))
        self.assertEqual(response.get_json()['video_id'], video_id)
        self.assertFalse((self.videos / 'public uploads' / 'again.mp4').exists())

    def test_a_deleted_videos_hashes_go_with_it(self):
        from fireshare import db, video_hashes
        from fireshare.models import VideoHash
        video_id = self.add_video(at_front(b'd'))
        with self.app.app_context():
            video_hashes.remember('a' * 32, video_id)
            video_hashes.remember(video_id, video_id)  # its own id is no other hash
            db.session.commit()
            self.assertEqual(video_hashes.find('a' * 32).video_id, video_id)
            self.assertEqual(VideoHash.query.count(), 1)
        self.login()
        self.assertEqual(self.client.delete(f'/api/video/delete/{video_id}').status_code, 200)
        with self.app.app_context():
            # In the trash it isn't found, but can come back known by the same hashes.
            self.assertIsNone(video_hashes.find('a' * 32))
            self.assertEqual(VideoHash.query.count(), 1)
        self.client.post('/api/trash/empty', json={})
        with self.app.app_context():
            self.assertEqual(VideoHash.query.count(), 0)


class RemuxedLibraryScanTest(AppTestCase):
    """A video the Library tool made faststart is found again by a scan that hashes it."""

    def setUp(self):
        super().setUp()
        from fireshare import faststart_library
        self._patch(mock.patch.object(faststart_library, 'STATE_PATH', os.path.join(self.tmp, 'fs-state.json')))
        self._patch(mock.patch.object(faststart_library, 'LOCK_PATH', os.path.join(self.tmp, 'fs.lock')))
        self.video_id = self.add_video(at_end(b'l'))
        self.path = self.videos / 'clips' / 'existing.mp4'
        from fireshare.models import Video
        with mock.patch.object(util, '_stream_signature', return_value=SIGNATURE), \
                mock.patch.object(util.sp, 'run', side_effect=fake_ffmpeg()), self.app.app_context():
            video = Video.query.filter_by(video_id=self.video_id).first()
            self.assertEqual(faststart_library.remux_video(video), 'remuxed')

    def scan(self):
        from fireshare.cli import cli
        result = CliRunner().invoke(cli, ['scan-videos'], catch_exceptions=False)
        self.assertEqual(result.exit_code, 0, result.output)

    def rows(self):
        from fireshare.models import Video
        with self.app.app_context():
            return [(v.video_id, v.path) for v in Video.query.order_by(Video.id).all()]

    def test_the_new_files_hash_is_kept(self):
        from fireshare.models import VideoHash
        with self.app.app_context():
            self.assertEqual([(h.hash, h.video_id) for h in VideoHash.query.all()],
                             [(util.video_id(self.path), self.video_id)])

    def test_a_new_modified_time_adds_no_second_video(self):
        os.utime(self.path, ns=(1_700_000_000_000_000_000, 1_700_000_000_000_000_000))
        with mock.patch.object(util, 'video_id', wraps=util.video_id) as hashed:
            self.scan()
        self.assertEqual(hashed.call_count, 1)
        self.assertEqual(self.rows(), [(self.video_id, 'clips/existing.mp4')])
        # And the scan after that knows the file by its size and time again.
        with mock.patch.object(util, 'video_id', wraps=util.video_id) as hashed:
            self.scan()
        self.assertEqual(hashed.call_count, 0)

    def test_a_copy_of_the_file_elsewhere_is_the_same_video(self):
        copy = self.videos / 'backup' / 'copy.mp4'
        copy.parent.mkdir(parents=True)
        copy.write_bytes(self.path.read_bytes())
        self.scan()
        self.assertEqual(self.rows(), [(self.video_id, 'clips/existing.mp4')])


class BroadcastPathTest(LiveTestCase):
    def test_a_new_broadcast_keeps_the_path_it_streamed_to(self):
        from fireshare import live_service
        from fireshare.models import LiveBroadcast
        alice = self.add_streamer('alice')
        svc = live_service.LiveService(self.app)
        svc.broadcast = lambda uid, payload, only=None: None
        self.paths[self.path(alice)] = {'ready': True, 'ready_time': None, 'tracks': ['H264'], 'inbound_bytes': 9}
        with self.app.app_context():
            svc.tick()
            self.assertEqual(LiveBroadcast.query.one().path, self.path(alice))

    def test_a_stream_whose_account_went_is_finalized_from_its_own_recording_after_a_restart(self):
        from fireshare import db, live_service, live_streaming
        from fireshare.models import LiveBroadcast, User
        alice = self.add_streamer('alice')
        bid = self.add_broadcast(alice, path=self.path(alice), started_at=datetime.utcnow() - timedelta(minutes=1))
        with self.app.app_context():
            # The account is deleted mid-stream: the row no longer names it.
            db.session.get(LiveBroadcast, bid).user_id = None
            User.query.filter_by(id=alice).delete()
            db.session.commit()

        svc = live_service.LiveService(self.app)
        submitted = []
        svc.finalizer = SimpleNamespace(submit=lambda fn, *args: submitted.append((fn, args)))
        seen = []
        real = live_streaming.recording_segments
        with self.app.app_context(), mock.patch.object(
                live_streaming, 'recording_segments',
                side_effect=lambda path, *a, **k: seen.append(path) or real(path, *a, **k)):
            svc._close_stale_on_start()
            self.assertEqual(db.session.get(LiveBroadcast, bid).status, 'processing')
            [(fn, args)] = submitted
            fn(*args)
        self.assertEqual(seen[0], self.path(alice))

    def test_a_row_from_before_the_path_was_kept(self):
        from fireshare import live_streaming
        alice = self.add_streamer('alice')
        self.assertEqual(live_streaming.broadcast_path(SimpleNamespace(path=None, user_id=alice)), self.path(alice))
        self.assertEqual(live_streaming.broadcast_path(SimpleNamespace(path=None, user_id=None)),
                         live_streaming.LEGACY_PATH)


if __name__ == '__main__':
    unittest.main()
