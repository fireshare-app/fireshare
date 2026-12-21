"""Tests for live delivery modes: Low latency (MediaMTX's LL-HLS from this server)
and Large audience (live_edge.py: segments in the S3 bucket, the playlist from
the live service).

Run from app/server, with the server's requirements installed:

    python -m unittest discover -s tests
"""
import asyncio
import time
from unittest import mock

from test_live_stream import HOOK, LIVE, OWNER, LiveTestCase


class DeliveryWithoutBucketTest(LiveTestCase):
    def test_large_audience_falls_back_to_low_latency_without_a_bucket(self):
        from fireshare import live_streaming
        self.set_live_config(delivery='bucket')
        with self.app.app_context():
            self.assertEqual(live_streaming.settings()['delivery'], 'bucket')
            self.assertEqual(live_streaming.delivery(), 'direct')
        self.login()
        self.assertFalse(self.client.get('/api/live-stream/key').get_json()['bucket_available'])
        status = self.status()
        self.assertEqual((status['delivery'], status['poll_ms']), ('direct', 5000))
        self.assertEqual(self.client.post('/api/live-stream/bucket-check').status_code, 400)

    def test_an_unknown_delivery_is_low_latency(self):
        from fireshare import live_streaming
        self.set_live_config(delivery='carrier-pigeon')
        with self.app.app_context():
            self.assertEqual(live_streaming.settings()['delivery'], 'direct')


class BucketTestCase(LiveTestCase):
    env = {'ENABLE_LIVE_STREAMING': 'true', 'S3_BUCKET': 'bucket'}

    def setUp(self):
        super().setUp()
        from fireshare import remote_storage
        self._patch(mock.patch.object(remote_storage, 'check_bucket', lambda app: True))
        self._patch(mock.patch.object(remote_storage, 'presigned_url',
                                      lambda key, name=None, app=None, ttl=None: f'https://bucket.example/{key}?sig=1'))

    def version(self, uid=OWNER):
        return self.channel(uid).ticket_version


class BucketDeliveryApiTest(BucketTestCase):
    def test_the_relay_reads_over_rtmp_from_loopback_with_its_key_only(self):
        from fireshare import live_streaming
        alice = self.add_streamer('alice')
        with self.app.app_context():
            relay = live_streaming.relay_key(self.app)
        stream_key = self.channel(OWNER).stream_key
        read = dict(action='read', protocol='rtmp', path='live/u1')

        def hook(**body):
            return self.client.post(HOOK, json=body).status_code
        self.assertEqual(hook(**read, ip='127.0.0.1', query=f'key={relay}'), 204)
        self.assertEqual(hook(**read, ip='203.0.113.9', query=f'key={relay}'), 401)
        self.assertEqual(hook(**read, ip='127.0.0.1', query='key=wrong'), 401)
        self.assertEqual(hook(**read, ip='127.0.0.1', query=f'key={stream_key}'), 401)
        self.assertEqual(hook(**read, ip='127.0.0.1'), 401)
        self.assertEqual(hook(action='read', protocol='hls', path='live/main', ip='127.0.0.1',
                              query=f'key={relay}'), 401)
        self.assertEqual(hook(action='read', protocol='rtmp', path='live/other', ip='127.0.0.1',
                              query=f'key={relay}'), 401)
        self.assertEqual(hook(action='read', protocol='rtmp', path='live/main', ip='127.0.0.1',
                              query=f'key={relay}'), 401)
        # Every room's stream, with the one relay key.
        self.assertEqual(hook(action='read', protocol='rtmp', path=f'live/u{alice}', ip='127.0.0.1',
                              query=f'key={relay}'), 204)
        self.assertEqual(hook(action='read', protocol='rtmp', path=f'live/u{alice}', ip='127.0.0.1',
                              query=f'key={self.channel(alice).stream_key}'), 401)

    def test_status_hands_out_the_bucket_playlist_and_polls_slower(self):
        from fireshare import live_streaming
        self.set_live_config(delivery='bucket')
        self.go_live(OWNER, viewers=1, save=True)
        with self.app.app_context():
            live_streaming.write_now({'delivery': 'bucket', 'viewers': 412, 'rooms': {'1': 400, '7': 12}}, self.app)
        status = self.status()
        self.assertTrue(status['live'])
        self.assertEqual((status['delivery'], status['poll_ms'], status['viewers']), ('bucket', 15000, 400))
        self.assertTrue(status['playlist'].startswith('/_edge/u1/index.m3u8?ticket='))

        self.set_live_config(delivery='direct')
        status = self.status()
        self.assertEqual((status['delivery'], status['viewers']), ('direct', 1))
        self.assertTrue(status['playlist'].startswith('/_stream/live/u1/index.m3u8?ticket='))

    def test_a_stale_count_reads_as_nobody(self):
        from fireshare import live_streaming
        with self.app.app_context():
            live_streaming.write_now({'viewers': 9}, self.app)
            self.assertEqual(live_streaming.read_now(app=self.app)['viewers'], 9)
            later = time.time() + 60
            with mock.patch.object(live_streaming.time, 'time', lambda: later):
                self.assertEqual(live_streaming.read_now(app=self.app), {})

    def test_the_bucket_check_writes_an_object_and_links_to_it(self):
        from fireshare import remote_storage
        client = mock.Mock()
        self._patch(mock.patch.object(remote_storage, '_client', lambda *a, **k: client))
        self.login()
        r = self.client.post('/api/live-stream/bucket-check')
        self.assertEqual(r.status_code, 200)
        body = r.get_json()
        self.assertEqual(body['url'], 'https://bucket.example/live-edge/check.txt?sig=1')
        put = client.put_object.call_args.kwargs
        self.assertEqual((put['Key'], put['Body'].decode()), ('live-edge/check.txt', body['expect']))
        self.assertTrue(self.client.get('/api/live-stream/key').get_json()['bucket_available'])

        client.put_object.side_effect = RuntimeError('AccessDenied')
        self.assertEqual(self.client.post('/api/live-stream/bucket-check').status_code, 502)

    def test_only_administrators_run_the_bucket_check(self):
        self.add_user('viewer')
        self.login_as('viewer')
        self.assertIn(self.client.post('/api/live-stream/bucket-check').status_code, (401, 403))


class EdgePlaylistTest(BucketTestCase):
    def edge(self):
        from fireshare.live_edge import Edge
        e = Edge(self.app, OWNER)
        e.broadcast_id = 'b1'
        e._presign = lambda key, ttl: f'https://bucket.example/{key}?sig'
        return e

    def add(self, e, gen, n, duration=2.0):
        for i in range(n):
            key = f'live-edge/b1/{gen}/seg_{e.seq:06d}.m4s'
            if gen not in e.inits:
                e.inits[gen] = {'key': f'live-edge/b1/{gen}/init.mp4', 'url': f'init-{gen}', 'at': time.monotonic()}
            e.add_segment(gen, key, f'url-{gen}-{e.seq}', duration)

    def test_the_playlist_waits_for_three_segments(self):
        e = self.edge()
        self.add(e, 1, 2)
        self.assertIsNone(e.playlist)
        self.add(e, 1, 1)
        lines = e.playlist.splitlines()
        self.assertEqual(lines[0], '#EXTM3U')
        self.assertIn('#EXT-X-MEDIA-SEQUENCE:0', lines)
        self.assertIn('#EXT-X-MAP:URI="init-1"', lines)
        self.assertEqual([l for l in lines if l.startswith('url-')], ['url-1-0', 'url-1-1', 'url-1-2'])

    def test_the_window_slides_and_old_segments_are_retired_then_deleted(self):
        from fireshare import live_edge
        e = self.edge()
        self.add(e, 1, live_edge.WINDOW + 2)
        lines = e.playlist.splitlines()
        self.assertIn('#EXT-X-MEDIA-SEQUENCE:2', lines)
        self.assertEqual(len([l for l in lines if l.startswith('url-')]), live_edge.WINDOW)
        self.assertEqual([k for _, k in e.retired], ['live-edge/b1/1/seg_000000.m4s', 'live-edge/b1/1/seg_000001.m4s'])

        deleted = []
        e.pool = mock.Mock(submit=lambda fn, keys: deleted.extend(keys))
        e._retire()
        self.assertEqual(deleted, [])  # still within the minute
        e.retired = type(e.retired)((t - live_edge.RETIRE_AFTER, k) for t, k in e.retired)
        e.last_retire = 0
        e._retire()
        self.assertEqual(len(deleted), 2)

    def test_a_reconnect_is_a_discontinuity_with_its_own_init(self):
        from fireshare import live_edge
        e = self.edge()
        self.add(e, 1, 4)
        self.add(e, 2, 2)
        lines = e.playlist.splitlines()
        i = lines.index('#EXT-X-DISCONTINUITY')
        self.assertEqual(lines[i + 1], '#EXT-X-MAP:URI="init-2"')
        self.assertIn('#EXT-X-DISCONTINUITY-SEQUENCE:0', lines)
        # Once gen 1 slides out, so does its discontinuity: the sequence counts it.
        self.add(e, 2, live_edge.WINDOW)
        lines = e.playlist.splitlines()
        self.assertNotIn('#EXT-X-DISCONTINUITY', lines)
        self.assertIn('#EXT-X-DISCONTINUITY-SEQUENCE:1', lines)
        self.assertEqual(lines.count('#EXT-X-MAP:URI="init-2"'), 1)

    def test_target_duration_covers_the_longest_segment(self):
        e = self.edge()
        self.add(e, 1, 3, duration=2.0)
        self.add(e, 1, 1, duration=4.2)
        self.assertIn('#EXT-X-TARGETDURATION:5', e.playlist.splitlines())

    def test_viewers_need_a_current_ticket_and_are_counted_once(self):
        from fireshare import live_edge
        e = self.edge()
        good = self.ticket()
        version = self.version()
        self.assertEqual(e.serve(f'ticket={good}', version)[0], 404)  # nothing yet
        self.add(e, 1, 3)
        self.assertEqual(e.serve('', version)[0], 403)
        self.assertEqual(e.serve('ticket=forged', version)[0], 403)
        self.assertEqual(e.serve(f'ticket={good}', version + 1)[0], 403)
        status, body = e.serve(f'ticket={good}', version)
        self.assertEqual(status, 200)
        self.assertTrue(body.startswith('#EXTM3U'))
        e.serve(f'ticket={good}', version)
        e.serve(f'ticket={self.ticket()}', version)
        self.assertEqual(e.viewer_count(), 2)
        self.assertEqual(e.take_new_views(), 2)
        self.assertEqual(e.take_new_views(), 0)
        for k in e.viewers:
            e.viewers[k] -= live_edge.VIEWER_SEEN_SECONDS + 1
        self.assertEqual(e.viewer_count(), 0)

    def test_a_ticket_for_another_room_is_refused(self):
        alice = self.add_streamer('alice')
        e = self.edge()
        self.add(e, 1, 3)
        hers = self.ticket(alice)
        self.assertEqual(e.serve(f'ticket={hers}', self.version(OWNER))[0], 403)
        self.assertEqual(e.serve(f'ticket={hers}', self.version(alice))[0], 403)
        self.assertEqual(e.viewer_count(), 0)

    def test_ffmpegs_playlist_is_read_in_order(self):
        from fireshare.live_edge import parse_local_playlist
        text = ('#EXTM3U\n#EXT-X-VERSION:7\n#EXT-X-TARGETDURATION:2\n#EXT-X-MAP:URI="init.mp4"\n'
                '#EXTINF:2.002000,\nseg_000004.m4s\n#EXTINF:1.968000,\nseg_000005.m4s\n')
        self.assertEqual(parse_local_playlist(text), [('seg_000004.m4s', 2.002), ('seg_000005.m4s', 1.968)])
        self.assertEqual(parse_local_playlist('#EXTINF:2,\n../escape.m4s\n'), [])


class EdgePumpTest(BucketTestCase):
    def setUp(self):
        super().setUp()
        from fireshare.live_edge import Edge
        self.e = Edge(self.app, OWNER)
        self.put = []
        self.deleted = []
        self.e._put = lambda path, key: self.put.append((path.name, key))
        self.e._presign = lambda key, ttl: f'https://bucket.example/{key}'
        self.e._delete = lambda keys: self.deleted.extend(keys)
        self.procs = []
        test = self

        class FakeProc:
            def __init__(self, cmd, **kw):
                self.cmd = cmd
                self.returncode = None
                test.procs.append(self)

            def poll(self):
                return self.returncode

            def terminate(self):
                self.returncode = -15

            def wait(self, timeout=None):
                return self.returncode

        self._patch(mock.patch('fireshare.live_edge.subprocess.Popen', FakeProc))

    def write_segments(self, names):
        w = self.e.workdir
        (w / 'init.mp4').write_bytes(b'init')
        lines = ['#EXTM3U', '#EXT-X-MAP:URI="init.mp4"']
        for n in names:
            (w / n).write_bytes(b'seg')
            lines += ['#EXTINF:2.000000,', n]
        (w / 'local.m3u8').write_text('\n'.join(lines) + '\n')

    def test_starts_ffmpeg_only_when_wanted_and_obs_is_sending(self):
        with self.app.app_context():
            self.e.sync('b1', False, True)
            self.assertEqual(self.procs, [])
            self.e.sync('b1', True, False)
            self.assertEqual(self.procs, [])
            self.e.sync('b1', True, True)
            self.assertEqual(len(self.procs), 1)
            cmd = ' '.join(self.procs[0].cmd)
            self.assertIn('-hls_segment_type fmp4', cmd)
            self.assertIn('-c copy', cmd)
            # The owner's stream, read with the relay key.
            from fireshare import live_streaming
            self.assertIn(f'-rtmp_playpath u1?key={live_streaming.relay_key(self.app)}', cmd)
            self.e.sync('b1', True, True)
            self.assertEqual(len(self.procs), 1)  # still running

    def test_uploads_init_then_segments_once_and_stops_clean(self):
        with self.app.app_context():
            self.e.sync('b1', True, True)
            self.write_segments(['seg_000000.m4s', 'seg_000001.m4s', 'seg_000002.m4s'])
            asyncio.run(self.e.pump())
            self.assertEqual([n for n, _ in self.put], ['init.mp4', 'seg_000000.m4s', 'seg_000001.m4s', 'seg_000002.m4s'])
            self.assertEqual(self.put[1][1], 'live-edge/b1/1/seg_000000.m4s')
            self.assertIsNotNone(self.e.playlist)
            asyncio.run(self.e.pump())
            self.assertEqual(len(self.put), 4)

            # OBS drops and comes back: ffmpeg ended with it, a second run starts.
            self.procs[0].returncode = 0
            self.e.started_proc_at -= 10
            self.e.sync('b1', True, True)
            self.assertEqual(len(self.procs), 2)
            self.write_segments(['seg_000000.m4s'])
            asyncio.run(self.e.pump())
            self.assertEqual(self.put[-2:], [('init.mp4', 'live-edge/b1/2/init.mp4'),
                                              ('seg_000000.m4s', 'live-edge/b1/2/seg_000000.m4s')])
            self.assertIn('#EXT-X-DISCONTINUITY', self.e.playlist)

            self.e.pool = mock.Mock(submit=lambda fn, keys: fn(keys))
            self.e.sync('b1', False, True)  # switched back to Low latency
            self.assertEqual(self.procs[1].returncode, -15)
            self.assertEqual(sorted(self.deleted), sorted(k for _, k in self.put))
            self.assertIsNone(self.e.playlist)
            from fireshare import live_streaming
            self.assertFalse((live_streaming.live_root(self.app) / 'edge' / 'b1-2').exists())

    def test_a_segment_ffmpeg_already_dropped_is_skipped(self):
        with self.app.app_context():
            self.e.sync('b1', True, True)
            self.write_segments(['seg_000000.m4s', 'seg_000001.m4s'])
            (self.e.workdir / 'seg_000000.m4s').unlink()
            put = self.e._put

            def picky(path, key):
                if not path.exists():
                    raise FileNotFoundError(path)
                put(path, key)
            self.e._put = picky
            asyncio.run(self.e.pump())
            self.assertEqual([n for n, _ in self.put], ['init.mp4', 'seg_000001.m4s'])


class EdgeServiceTest(BucketTestCase):
    def service(self):
        from fireshare import live_service
        svc = live_service.LiveService(self.app)
        svc.broadcast = lambda uid, payload, only=None: None
        self.synced = {}
        return svc

    def fake_edge(self, svc, uid):
        """Room uid's packager, with ffmpeg and the bucket left out."""
        room = svc.room(uid)
        log = self.synced.setdefault(uid, [])

        def sync(bid, wanted, ready, edge=room.edge):
            log.append((bid, wanted, ready))
            edge.broadcast_id = bid if wanted and bid else None
        room.edge.sync = sync
        return room.edge

    @staticmethod
    def fill(edge):
        edge.inits[1] = {'key': 'k', 'url': 'init', 'at': time.monotonic()}
        for i in range(3):
            edge.add_segment(1, f'k{i}', f'u{i}', 2.0)

    @staticmethod
    def conn():
        from websockets.datastructures import Headers
        from websockets.http11 import Response
        conn = mock.Mock()
        conn.respond = lambda status, text: Response(
            status.value, status.phrase, Headers([('Content-Type', 'text/plain')]), text.encode())
        return conn

    def test_the_service_counts_bucket_viewers_and_serves_the_playlist(self):
        from fireshare import live_streaming
        from fireshare.models import LiveBroadcast
        self.set_live_config(delivery='bucket')
        svc = self.service()
        edge = self.fake_edge(svc, OWNER)
        self.paths['live/u1'] = dict(LIVE)
        conn = self.conn()
        with self.app.app_context():
            self.assertEqual(svc.http(conn, mock.Mock(path='/edge/u1/index.m3u8?ticket=x')).status_code, 503)
            svc.tick()
            b = LiveBroadcast.query.one()
            self.assertEqual(self.synced[OWNER][-1], (b.id, True, True))
            self.fill(edge)

            req = mock.Mock(path=f'/edge/u1/index.m3u8?ticket={self.ticket()}')
            resp = svc.http(conn, req)
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(resp.headers['Content-Type'], 'application/vnd.apple.mpegurl')
            self.assertEqual(resp.headers['Cache-Control'], 'no-store')
            self.assertEqual(svc.http(conn, mock.Mock(path='/edge/u1/index.m3u8?ticket=x')).status_code, 403)
            # The single stream's old address is gone.
            self.assertIsNone(svc.http(conn, mock.Mock(path=f'/edge/index.m3u8?ticket={self.ticket()}')))
            self.assertEqual(svc.http(conn, mock.Mock(path='/healthz')).status_code, 200)
            self.assertIsNone(svc.http(conn, mock.Mock(path='/?ticket=chat')))

            svc.tick()
            b = LiveBroadcast.query.one()
            self.assertEqual((b.views, b.peak_viewers), (1, 1))
            now = live_streaming.read_now(app=self.app)
            self.assertEqual((now['viewers'], now['rooms']), (1, {'1': 1}))

            self.set_live_config(delivery='direct')
            svc.tick()
            self.assertEqual(self.synced[OWNER][-1], (b.id, False, True))

    def test_each_room_has_its_own_playlist_and_count(self):
        from fireshare import live_streaming
        from fireshare.models import LiveBroadcast
        alice = self.add_streamer('alice')
        self.set_live_config(delivery='bucket')
        svc = self.service()
        edges = {uid: self.fake_edge(svc, uid) for uid in (OWNER, alice)}
        self.paths['live/u1'] = dict(LIVE)
        self.paths[f'live/u{alice}'] = dict(LIVE)
        conn = self.conn()
        with self.app.app_context():
            svc.tick()
            rows = {b.user_id: b.id for b in LiveBroadcast.query.all()}
            self.assertEqual(self.synced[OWNER][-1], (rows[OWNER], True, True))
            self.assertEqual(self.synced[alice][-1], (rows[alice], True, True))
            for e in edges.values():
                self.fill(e)

            def get(uid, ticket):
                return svc.http(conn, mock.Mock(path=f'/edge/u{uid}/index.m3u8?ticket={ticket}')).status_code
            mine, hers = self.ticket(OWNER), self.ticket(alice)
            self.assertEqual(get(OWNER, mine), 200)
            self.assertEqual(get(alice, hers), 200)
            self.assertEqual(get(alice, self.ticket(alice)), 200)
            self.assertEqual(get(alice, mine), 403)
            self.assertEqual(get(OWNER, hers), 403)
            self.assertEqual(get(99, mine), 404)

            svc.tick()
            now = live_streaming.read_now(app=self.app)
            self.assertEqual((now['viewers'], now['rooms']), (3, {'1': 1, str(alice): 2}))
            self.assertEqual((svc.rooms[OWNER].viewers, svc.rooms[alice].viewers), (1, 2))

            # A new private link for alice's room retires her viewers' tickets, from memory.
            live_streaming.regenerate_room_token(live_streaming.channel_of(alice))
            svc.tick()
            self.assertEqual(get(alice, hers), 403)
            self.assertEqual(get(OWNER, mine), 200)


class BucketViewerLimitTest(BucketTestCase):
    def test_the_limit_counts_every_rooms_bucket_viewers(self):
        from fireshare import live_streaming
        alice = self.add_streamer('alice')
        self.add_user('mod', permissions=['moderate_live_chat'])
        self.set_live_config(delivery='bucket', max_viewers=3)
        self.go_live(OWNER)
        self.go_live(alice)
        with self.app.app_context():
            live_streaming.write_now({'delivery': 'bucket', 'viewers': 2, 'rooms': {'1': 0, str(alice): 2}}, self.app)
        status = self.status()
        self.assertNotIn('full', status)
        self.assertTrue(status['playlist'].startswith('/_edge/u1/'))
        with self.app.app_context():
            live_streaming.write_now({'delivery': 'bucket', 'viewers': 3, 'rooms': {str(alice): 3}}, self.app)
        status = self.status()
        self.assertTrue(status['full'])
        self.assertEqual(status['viewers'], 0)
        self.assertNotIn('playlist', status)
        self.login_as('mod')
        self.assertIn('playlist', self.status())
        self.logout()
        self.login_as('alice')
        self.assertIn('playlist', self.status(room='alice'))
        self.assertTrue(self.status().get('full'))
