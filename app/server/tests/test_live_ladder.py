"""Tests for the smaller sizes of a live stream (live_ladder.py): what is offered, what
is made and for how long, who may publish and watch one, and that a viewer who changes
size is still one viewer.

Run from app/server, with the server's requirements installed:

    python -m unittest discover -s tests
"""
import asyncio
import json
from types import SimpleNamespace
from unittest import mock

from test_live_edge import BucketTestCase
from test_live_stream import OWNER, LiveTestCase

ON = {'qualities': True}


class Setup:
    """A live service whose ffmpegs are stand-ins, and MediaMTX's paths for the sizes."""

    def setUp(self):
        super().setUp()
        from fireshare import live_service, live_streaming, live_transcode
        self.procs = []
        self.sizes_ready = set()
        test = self

        class FakeProc:
            def __init__(self, cmd, **kw):
                self.cmd = cmd
                self.pid = 1000 + len(test.procs)
                self.returncode = None
                test.procs.append(self)

            def poll(self):
                return self.returncode

            def terminate(self):
                self.returncode = -15

            def wait(self, timeout=None):
                return self.returncode

        self._patch(mock.patch('fireshare.live_edge.subprocess.Popen', FakeProc))
        self._patch(mock.patch.object(live_streaming, 'size_paths_ready', lambda: set(self.sizes_ready)))
        self._patch(mock.patch.object(live_transcode, '_pid_alive', lambda pid: True))
        self._patch(mock.patch.object(live_transcode, '_gpu_state', {'works': False}))
        self.svc = live_service.LiveService(self.app)
        self.svc.pool = SimpleNamespace(submit=lambda fn, *a: fn(*a))
        self.svc._check_restrictions = lambda: None
        # No sockets here to tell.
        self.svc.broadcast = lambda *a, **k: None

    def tick(self):
        with self.app.app_context():
            self.svc.tick()

    def start(self, height=1080, uid=OWNER, **conf):
        self.set_live_config(**{**ON, **conf})
        self.go_live(uid)
        self.paths[self.path(uid)]['height'] = height
        self.tick()
        return self.svc.rooms[uid]

    def ask(self, height, uid=OWNER, key=None):
        from fireshare import live_streaming
        with self.app.app_context():
            key = live_streaming.relay_key() if key is None else key
        status, body = self.svc._ask_size(uid, height, f'key={key}')
        return json.loads(body)['state'] if status == 200 else int(status)

    def idle(self, room, seconds):
        for size in room.ladder.sizes.values():
            size.used_at -= seconds

    def running(self):
        return [p for p in self.procs if p.returncode is None]


class OfferTest(LiveTestCase):
    def offered(self, height=None, **conf):
        from fireshare import live_ladder, live_streaming
        self.set_live_config(**conf)
        with self.app.app_context():
            return live_ladder.offered(live_streaming.settings(), height)

    def test_nothing_is_offered_until_an_administrator_turns_it_on(self):
        self.assertEqual(self.offered(1080), [])
        self.go_live()
        self.assertIsNone(self.status()['qualities'])
        self.assertEqual(self.offered(1080, **ON), [720, 480])

    def test_only_sizes_smaller_than_the_stream(self):
        self.assertEqual(self.offered(720, **ON), [480])
        self.assertEqual(self.offered(480), [])
        # Before MediaMTX has said how tall it is, everything chosen.
        self.assertEqual(self.offered(None), [720, 480])
        self.assertEqual(self.offered(1080, quality_sizes=[480]), [480])
        self.assertEqual(self.offered(1080, quality_sizes=[9999]), [])

    def test_the_room_lists_them_and_says_when_the_server_is_at_its_limit(self):
        from fireshare import live_streaming
        self.set_live_config(**ON)
        self.go_live()
        self.paths[self.path(OWNER)]['height'] = 1080
        rows = self.status()['qualities']
        self.assertEqual([(q['height'], q['available']) for q in rows], [(720, True), (480, True)])
        with self.app.app_context():
            live_streaming.write_now({'sizes': {str(OWNER): [480]}, 'sizes_full': True})
        rows = self.status()['qualities']
        # One being made already takes no more of the server.
        self.assertEqual([(q['height'], q['available']) for q in rows], [(720, False), (480, True)])

    def test_settings_put_out_of_range_values_back_in_range(self):
        from fireshare import live_streaming
        self.set_live_config(qualities='yes', quality_sizes='720', quality_max=-4)
        with self.app.app_context():
            conf = live_streaming.settings()
        self.assertEqual((conf['quality_sizes'], conf['quality_max']), ([720, 480], 1))

    def test_the_environment_can_set_them(self):
        from fireshare import env_settings
        parse = env_settings._parse_live_sizes
        self.assertEqual(parse('480p, 720P'), [720, 480])
        for bad in ('1080p', '', '720'):
            with self.assertRaises(ValueError):
                parse(bad)
        with self.assertRaises(ValueError):
            env_settings._parse_live_quality_max('0')
        self.assertTrue({'LIVE_QUALITIES', 'LIVE_QUALITY_SIZES', 'LIVE_QUALITY_MAX'} <= set(env_settings.BY_VAR))


class DirectTest(Setup, LiveTestCase):
    def test_a_size_is_made_only_once_someone_asks_for_it(self):
        from fireshare import live_streaming
        room = self.start()
        self.assertEqual(self.procs, [])
        self.assertEqual(self.ask(720), 'starting')
        self.tick()
        self.assertEqual(len(self.procs), 1)
        cmd = ' '.join(self.procs[0].cmd)
        with self.app.app_context():
            key = live_streaming.relay_key()
        self.assertIn(f'-rtmp_app live -rtmp_playpath u1?key={key} -rtmp_live live -i rtmp://127.0.0.1:1935', cmd)
        self.assertIn('scale=-2:720', cmd)
        self.assertIn('libx264', cmd)
        self.assertTrue(cmd.endswith(f'-rtmp_app live-sizes -rtmp_playpath u1-720?key={key} rtmp://127.0.0.1:1935'))
        self.assertEqual(self.ask(720), 'starting')
        self.sizes_ready = {'live-sizes/u1-720'}
        self.tick()
        self.assertEqual(self.ask(720), 'ready')
        self.assertEqual(len(self.procs), 1)
        self.assertEqual(room.ladder.heights(), [720])

    def test_it_is_kept_while_watched_and_ends_when_nobody_is(self):
        room = self.start()
        self.ask(480)
        self.tick()
        self.sessions = [{'id': 'a', 'path': 'live-sizes/u1-480'}]
        self.idle(room, 60)
        self.tick()
        self.assertEqual(len(self.running()), 1)
        self.sessions = []
        self.tick()
        self.assertEqual(len(self.running()), 1)
        self.idle(room, 60)
        self.tick()
        self.assertEqual(self.running(), [])
        self.assertEqual(room.ladder.sizes, {})

    def test_the_limit_counts_every_room(self):
        alice = self.add_streamer('alice')
        self.start(quality_max=1)
        self.start(uid=alice, quality_max=1)
        self.assertEqual(self.ask(720), 'starting')
        self.assertEqual(self.ask(720, alice), 'full')
        self.assertEqual(self.ask(480), 'full')
        # The one being made can still be joined.
        self.assertEqual(self.ask(720), 'starting')
        self.tick()
        from fireshare import live_streaming
        with self.app.app_context():
            now = live_streaming.read_now()
        self.assertEqual((now['sizes'], now['sizes_full']), ({'1': [720]}, True))

    def test_the_limit_is_shared_with_the_videos_being_transcoded(self):
        from fireshare import live_transcode
        self.start(quality_max=4)
        with mock.patch.object(live_transcode, 'mode', lambda *a, **k: 'cpu'), \
                mock.patch.object(live_transcode, 'max_streams', lambda *a, **k: 1):
            self.assertEqual(self.ask(720), 'starting')
            self.tick()
            with self.app.app_context():
                self.assertEqual(live_transcode.active_run_count(), 1)
                # A size of a stream isn't a paused video run to be taken from.
                self.assertFalse(live_transcode._free_a_stream(None, {'runs': {}}))
            self.assertEqual(self.ask(480), 'full')

    def test_it_ends_with_the_stream_or_when_it_is_turned_off(self):
        room = self.start()
        self.ask(720)
        self.tick()
        self.set_live_config(qualities=False)
        self.tick()
        self.assertEqual((self.running(), room.ladder.sizes), ([], {}))
        self.assertEqual(self.ask(720), 'off')

    def test_obs_dropping_isnt_a_failure(self):
        room = self.start()
        self.ask(720)
        self.tick()
        for _ in range(4):
            self.paths = {}
            self.procs[-1].returncode = 0
            self.tick()
            room.ladder.sizes[720].started_at -= 5
            self.paths[self.path(OWNER)] = {'ready': True, 'ready_time': None, 'tracks': [], 'inbound_bytes': 1,
                                            'height': 1080}
            self.tick()
        self.assertEqual(len(self.running()), 1)
        self.assertEqual(room.ladder.sizes[720].failures, 0)

    def test_one_that_keeps_failing_is_given_up_on_for_a_while(self):
        room = self.start()
        self.ask(720)
        for _ in range(3):
            self.tick()
            self.procs[-1].returncode = 1
            room.ladder.sizes[720].started_at -= 4
        self.tick()
        self.assertEqual(self.ask(720), 'failed')
        self.assertEqual(room.ladder.heights(), [])
        made = len(self.procs)
        self.tick()
        self.assertEqual(len(self.procs), made)
        room.ladder.sizes[720].failed_at -= 61
        self.tick()
        self.assertEqual(self.ask(720), 'starting')

    def test_only_flask_may_ask_the_service(self):
        self.start()
        self.assertEqual(self.ask(720, key='wrong'), 403)
        self.assertEqual(self.ask(720, key=''), 403)
        self.assertEqual(self.ask(720, uid=99), 'off')
        self.assertEqual(self.ask(1080), 'off')

    def test_changing_size_is_still_one_viewer_and_one_view(self):
        self.start()
        ticket = f'ticket={self.ticket()}'
        self.sessions = [{'id': 'a', 'path': 'live/u1', 'query': ticket}]
        self.tick()
        self.sessions.append({'id': 'b', 'path': 'live-sizes/u1-720', 'query': ticket + '&cookieCheck=1'})
        self.tick()
        self.assertEqual(self.svc.rooms[OWNER].viewers, 1)
        self.sessions = [self.sessions[1], {'id': 'c', 'path': 'live/u1', 'query': f'ticket={self.ticket()}'}]
        self.tick()
        self.assertEqual(self.svc.rooms[OWNER].viewers, 2)
        self.assertEqual(self.status()['viewers'], 2)
        self.assertEqual(self.status()['broadcast']['views'], 2)

    def test_a_graphics_card_is_used_when_the_server_has_one(self):
        from fireshare import live_transcode
        self.app.config['TRANSCODE_GPU'] = True
        self._patch(mock.patch.object(live_transcode, '_gpu_state', {'works': True}))
        self.start()
        self.ask(480)
        self.tick()
        self.assertIn('h264_nvenc', self.procs[0].cmd)
        self.assertIn('-hwaccel', self.procs[0].cmd)


class WhoMayTest(LiveTestCase):
    def test_only_the_live_service_publishes_a_size(self):
        from fireshare import live_streaming
        with self.app.app_context():
            key = live_streaming.relay_key()
        publish = dict(action='publish', protocol='rtmp', path='live-sizes/u1-720', query=f'key={key}')
        self.assertEqual(self.hook(ip='127.0.0.1', **publish), 204)
        self.assertEqual(self.hook(ip='203.0.113.9', **publish), 401)
        publish['query'] = f'key={self.channel().stream_key}'
        self.assertEqual(self.hook(ip='127.0.0.1', **publish), 401)
        # Nor does the relay key open a room's own path.
        self.assertEqual(self.hook(ip='127.0.0.1', action='publish', protocol='rtmp', path='live/u1',
                                   query=f'key={key}'), 401)

    def test_watching_one_takes_that_rooms_ticket(self):
        alice = self.add_streamer('alice')
        read = dict(action='read', protocol='hls', path='live-sizes/u1-720', ip='203.0.113.9')
        self.assertEqual(self.hook(query=f'ticket={self.ticket()}', **read), 204)
        self.assertEqual(self.hook(query=f'ticket={self.ticket(alice)}', **read), 401)
        self.assertEqual(self.hook(query='', **read), 401)
        self.assertEqual(self.hook(query=f'ticket={self.ticket()}', **{**read, 'protocol': 'rtmp'}), 401)

    def test_a_size_is_no_ones_room(self):
        from fireshare import live_streaming
        self.assertIsNone(live_streaming.uid_from_path('live-sizes/u1-720'))
        self.assertEqual(live_streaming.watched_uid('live-sizes/u1-720'), 1)
        self.assertIsNone(live_streaming.watched_uid('live-sizes/u0-720'))

    def pick(self, height=720, room='owner', ticket=None):
        return self.client.post(f'/api/live-stream/quality?room={room}',
                                json={'height': height, 'ticket': self.ticket() if ticket is None else ticket})

    def test_picking_one_asks_the_service_and_hands_out_its_playlist(self):
        from fireshare import live_ladder
        self.set_live_config(**ON)
        self.go_live()
        with mock.patch.object(live_ladder, 'ask_service', lambda uid, height: 'starting'):
            self.assertEqual(self.pick().get_json(), {'state': 'starting'})
        with mock.patch.object(live_ladder, 'ask_service', lambda uid, height: 'ready'):
            self.assertEqual(self.pick().get_json(),
                             {'state': 'ready', 'playlist': '/_stream/live-sizes/u1-720/index.m3u8'})
            self.assertEqual(self.pick(height=1080).get_json(), {'state': 'off'})
            self.assertEqual(self.pick(height='720').get_json(), {'state': 'off'})
        with mock.patch.object(live_ladder, 'ask_service', lambda uid, height: None):
            self.assertEqual(self.pick().get_json(), {'state': 'failed'})

    def test_picking_one_takes_a_ticket_and_a_way_into_the_room(self):
        self.set_live_config(**ON)
        self.go_live()
        self.assertEqual(self.pick(ticket='').status_code, 403)
        self.channel(access='private')
        self.assertNotEqual(self.pick().status_code, 200)


class BucketTest(Setup, BucketTestCase):
    def setUp(self):
        super().setUp()
        from fireshare import live_edge
        self.put = []
        self._patch(mock.patch.object(live_edge.Edge, '_put', lambda e, path, key: self.put.append(key)))
        self._patch(mock.patch.object(live_edge.Edge, '_delete', lambda e, keys: None))
        self.set_live_config(delivery='bucket')

    def segments(self, edge, count=3):
        (edge.workdir / 'init.mp4').write_bytes(b'init')
        lines = ['#EXTM3U']
        for i in range(count):
            (edge.workdir / f'seg_{i:06}.m4s').write_bytes(b'seg')
            lines += ['#EXTINF:2.000000,', f'seg_{i:06}.m4s']
        (edge.workdir / 'local.m3u8').write_text('\n'.join(lines))
        # The pool here runs what it is given at once, which the event loop can't use.
        edge.pool = None
        with self.app.app_context():
            asyncio.run(edge.pump())

    def test_a_size_is_uploaded_beside_the_stream_and_served_with_a_ticket(self):
        room = self.start()
        self.assertEqual(len(self.procs), 1)
        self.assertEqual(self.ask(720), 'starting')
        self.tick()
        cmd = ' '.join(self.procs[1].cmd)
        self.assertIn('scale=-2:720', cmd)
        self.assertIn('n_forced*2', cmd)
        self.assertNotIn('-c copy', cmd)
        size = room.ladder.sizes[720].edge
        self.assertTrue(room.edge.workdir.is_dir())  # the stream's own work isn't swept with it
        self.segments(room.edge)
        self.segments(size)
        bid = room.broadcast_id
        self.assertIn(f'live-edge/{bid}/1/seg_000000.m4s', self.put)
        self.assertIn(f'live-edge/{bid}p720/1/seg_000000.m4s', self.put)
        self.tick()
        self.assertEqual(self.ask(720), 'ready')

        answer = lambda path: self.svc.http(SimpleNamespace(respond=lambda status, body: SimpleNamespace(
            status=int(status), body=body, headers={'Content-Type': 'text/plain'})), SimpleNamespace(path=path))
        ticket = self.ticket()
        self.assertIn(f'{bid}p720', answer(f'/edge/u1-720/index.m3u8?ticket={ticket}').body)
        self.assertEqual(answer('/edge/u1-720/index.m3u8').status, 403)
        self.assertEqual(answer(f'/edge/u1-480/index.m3u8?ticket={ticket}').status, 404)
        self.assertNotIn('p720', answer(f'/edge/u1/index.m3u8?ticket={ticket}').body)
        # The same viewer on both, while the player changes over.
        self.assertEqual((room.edge.viewer_count(), size.viewer_count()), (1, 1))
        self.assertEqual(room.edge.take_new_views(), 1)

    def test_it_ends_when_nobody_watches_and_the_stream_goes_on(self):
        room = self.start()
        self.ask(720)
        self.tick()
        self.idle(room, 60)
        self.tick()
        self.assertEqual([p.returncode for p in self.procs], [None, -15])

    def test_switching_delivery_ends_it(self):
        room = self.start()
        self.ask(720)
        self.tick()
        self.set_live_config(delivery='direct')
        self.tick()
        self.assertEqual((self.running(), room.ladder.sizes), ([], {}))
