"""Tests for live streaming: MediaMTX's hook, the room, VODs (kept out of the
library, and moved to the S3 bucket like library files), and the chat's rules.

Run from app/server, with the server's requirements installed:

    python -m unittest discover -s tests
"""
import os
import shutil
import subprocess
import tempfile
import time
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs, urlsplit

from apptest import AppTestCase

HOOK = '/api/live-stream/mediamtx-auth'


def _offline_mtx(test):
    """MediaMTX up with nothing streaming."""
    from fireshare import live_streaming
    test._patch(mock.patch.object(live_streaming, 'path_state',
                                  lambda: {'ready': False, 'ready_time': None, 'tracks': [], 'inbound_bytes': 0}))
    test._patch(mock.patch.object(live_streaming, 'hls_sessions', lambda: []))


class LiveStreamOffTest(AppTestCase):
    def test_everything_is_404_while_live_streaming_is_off(self):
        self.login()
        self.assertEqual(self.client.post(HOOK, json={'action': 'read'}).status_code, 404)
        self.assertEqual(self.client.get('/api/live-stream/status').status_code, 404)
        self.assertEqual(self.client.get('/api/live-stream/key').status_code, 404)
        self.assertEqual(self.client.get('/api/live-stream/vods').status_code, 404)
        self.assertFalse(self.client.get('/api/config').get_json()['live_streaming_enabled'])


class LiveTestCase(AppTestCase):
    env = {'ENABLE_LIVE_STREAMING': 'true'}

    def setUp(self):
        super().setUp()
        _offline_mtx(self)

    def add_user(self, username, permissions=(), admin=False):
        import json
        from fireshare import db
        from fireshare.models import User
        from werkzeug.security import generate_password_hash
        with self.app.app_context():
            u = User(username=username, admin=admin, permissions=json.dumps(list(permissions)),
                     password=generate_password_hash('pw', method='pbkdf2:sha256'))
            db.session.add(u)
            db.session.commit()
            return u.id

    def login_as(self, username, password='pw'):
        r = self.client.post('/api/login', json={'username': username, 'password': password})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))

    def set_live_config(self, **values):
        import json
        path = self.data / 'config.json'
        config = json.loads(path.read_text())
        config.setdefault('live_streaming', {}).update(values)
        path.write_text(json.dumps(config))

    def add_vod(self, status='ready', title='Ranked night', ended_days_ago=0, content=b'vod-bytes'):
        from fireshare import db, live_streaming
        from fireshare.models import LiveBroadcast
        with self.app.app_context():
            bid = live_streaming.new_broadcast_id()
            ended = datetime.utcnow() - timedelta(days=ended_days_ago)
            db.session.add(LiveBroadcast(id=bid, status=status, title=title, started_at=ended - timedelta(hours=1),
                                         ended_at=ended, duration=3600.0, save=True))
            db.session.commit()
            folder = live_streaming.vod_dir(bid)
        folder.mkdir(parents=True, exist_ok=True)
        (folder / 'vod.mp4').write_bytes(content)
        (folder / 'poster.jpg').write_bytes(b'jpeg')
        return bid


class LiveStreamHookTest(LiveTestCase):
    def key(self):
        self.login()
        response = self.client.get('/api/live-stream/key')
        self.assertEqual(response.status_code, 200)
        return response.get_json()

    def hook(self, environ=None, **body):
        return self.client.post(HOOK, json=body, environ_base=environ or {}).status_code

    def ticket(self):
        with self.app.test_request_context():
            from fireshare import live_streaming
            return live_streaming.viewer_ticket()

    def test_publish_needs_the_stream_key_on_the_stream_path(self):
        key = self.key()['stream_key']
        publish = dict(action='publish', protocol='rtmp', path='live/main')
        self.assertEqual(self.hook(**publish, query=f'key={key}'), 204)
        self.assertEqual(self.hook(**publish, password=key), 204)
        self.assertEqual(self.hook(**publish, query='key=wrong'), 401)
        self.assertEqual(self.hook(**publish, query=''), 401)
        self.assertEqual(self.hook(action='publish', protocol='rtmp', path='live/other', query=f'key={key}'), 401)

    def test_watching_needs_hls_and_a_ticket_from_the_room(self):
        ticket = self.ticket()
        self.assertEqual(self.hook(action='read', protocol='hls', path='live/main', query=f'ticket={ticket}'), 204)
        self.assertEqual(self.hook(action='read', protocol='hls', path='live/main'), 401)
        self.assertEqual(self.hook(action='read', protocol='hls', path='live/main', query='ticket=forged'), 401)
        self.assertEqual(self.hook(action='read', protocol='rtmp', path='live/main', query=f'ticket={ticket}'), 401)
        self.assertEqual(self.hook(action='read', protocol='hls', path='live/other', query=f'ticket={ticket}'), 401)

    def test_a_new_room_link_retires_tickets_handed_out_for_the_old_one(self):
        ticket = self.ticket()
        self.login()
        with mock.patch('fireshare.live_streaming.kick_hls_sessions') as kick:
            self.set_live_config(access='private')
            self.assertEqual(self.client.post('/api/live-stream/room-link').status_code, 200)
            kick.assert_called_once()
        self.assertEqual(self.hook(action='read', protocol='hls', path='live/main', query=f'ticket={ticket}'), 401)
        self.assertEqual(self.hook(action='read', protocol='hls', path='live/main',
                                   query=f'ticket={self.ticket()}'), 204)

    def test_hook_refuses_anything_that_came_through_a_proxy_or_from_afar(self):
        key = self.key()['stream_key']
        publish = dict(action='publish', protocol='rtmp', path='live/main', query=f'key={key}')
        self.assertEqual(self.client.post(HOOK, json=publish, headers={'X-Forwarded-For': '203.0.113.9'}).status_code, 404)
        self.assertEqual(self.hook(environ={'REMOTE_ADDR': '203.0.113.9'}, **publish), 404)

    def test_key_is_admin_only_and_regenerating_replaces_it_and_kicks_the_streamer(self):
        self.assertEqual(self.client.get('/api/live-stream/key').status_code, 401)
        first = self.key()
        self.assertEqual(first['obs_stream_key'], f"main?key={first['stream_key']}")
        self.assertTrue(first['obs_server'].endswith(':1935/live'))
        with mock.patch('fireshare.live_streaming.kick_publisher') as kick:
            second = self.client.post('/api/live-stream/key').get_json()
            kick.assert_called_once()
        self.assertNotEqual(first['stream_key'], second['stream_key'])
        self.assertEqual(self.client.get('/api/live-stream/key').get_json()['stream_key'], second['stream_key'])
        self.assertEqual(self.hook(action='publish', protocol='rtmp', path='live/main',
                                   query=f"key={first['stream_key']}"), 401)

    def test_the_secrets_file_is_owner_only(self):
        self.key()
        mode = os.stat(self.data / 'live_stream.json').st_mode & 0o777
        self.assertEqual(mode, 0o600)


class LiveRoomTest(LiveTestCase):
    def test_offline_room_has_no_playlist(self):
        status = self.client.get('/api/live-stream/status').get_json()
        self.assertTrue(status['access'])
        self.assertFalse(status['live'])
        self.assertNotIn('playlist', status)
        self.assertEqual(status['streamer']['username'], 'owner')
        self.assertTrue(status['next']['save'])
        self.assertTrue(self.client.get('/api/config').get_json()['live_streaming_enabled'])

    def test_live_room_hands_out_a_playlist_with_a_ticket(self):
        from fireshare import db, live_streaming
        from fireshare.models import LiveBroadcast
        with self.app.app_context():
            db.session.add(LiveBroadcast(id='b' * 32, status='live', started_at=datetime.utcnow(), title='Hi'))
            db.session.commit()
        with mock.patch.object(live_streaming, 'path_state',
                               lambda: {'ready': True, 'ready_time': None, 'tracks': ['H264'], 'inbound_bytes': 9}), \
                mock.patch.object(live_streaming, 'hls_sessions', lambda: [{'id': 'a'}, {'id': 'b'}]):
            status = self.client.get('/api/live-stream/status').get_json()
        self.assertTrue(status['live'])
        self.assertEqual(status['viewers'], 2)
        self.assertEqual(status['title'], 'Hi')
        self.assertNotIn('stats', status)  # the streamer's numbers, not a guest's
        playlist = urlsplit(status['playlist'])
        self.assertEqual(playlist.path, '/_stream/live/main/index.m3u8')
        ticket = parse_qs(playlist.query)['ticket'][0]
        with self.app.test_request_context():
            self.assertTrue(live_streaming.check_viewer_ticket(ticket))

    def test_private_room_needs_its_link_except_for_the_streamer_and_admins(self):
        self.set_live_config(access='private')
        status = self.client.get('/api/live-stream/status').get_json()
        self.assertFalse(status['access'])
        self.assertNotIn('title', status)
        self.assertEqual(self.client.get('/api/live-stream/vods').status_code, 403)
        self.login()
        token = self.client.get('/api/live-stream/room-link').get_json()['token']
        self.assertTrue(self.client.get('/api/live-stream/status').get_json()['access'])
        self.client.post('/api/logout')
        self.assertTrue(self.client.get(f'/api/live-stream/status?t={token}').get_json()['access'])
        self.assertEqual(self.client.get(f'/api/live-stream/vods?t={token}').status_code, 200)
        self.assertFalse(self.client.get('/api/live-stream/status?t=nope').get_json()['access'])

    def test_require_login_to_browse_closes_a_public_room_to_guests(self):
        import json
        path = self.data / 'config.json'
        config = json.loads(path.read_text())
        config['app_config']['require_login_to_browse'] = True
        path.write_text(json.dumps(config))
        self.assertFalse(self.client.get('/api/live-stream/status').get_json()['access'])
        self.add_user('viewer')
        self.login_as('viewer')
        self.assertTrue(self.client.get('/api/live-stream/status').get_json()['access'])

    def test_roles(self):
        self.add_user('mod', permissions=['moderate_live_chat'])
        self.add_user('plain')
        self.login_as('mod')
        status = self.client.get('/api/live-stream/status').get_json()
        self.assertEqual(status['role'], 'mod')
        self.assertTrue(status['can_moderate'])
        self.assertFalse(status['can_manage'])
        self.client.post('/api/logout')
        self.login_as('plain')
        status = self.client.get('/api/live-stream/status').get_json()
        self.assertEqual(status['role'], 'user')
        self.assertFalse(status['can_moderate'])
        self.client.post('/api/logout')
        self.login()
        self.assertEqual(self.client.get('/api/live-stream/status').get_json()['role'], 'host')

    def test_offline_room_settings_go_to_the_next_stream(self):
        self.login()
        r = self.client.put('/api/live-stream/room', json={'save': False, 'title': 'Next up', 'game': 'Tetris'})
        self.assertEqual(r.status_code, 204)
        status = self.client.get('/api/live-stream/status').get_json()
        self.assertFalse(status['next']['save'])
        self.assertEqual(status['title'], 'Next up')
        self.assertEqual(status['game'], 'Tetris')
        self.add_user('plain')
        self.client.post('/api/logout')
        self.login_as('plain')
        self.assertEqual(self.client.put('/api/live-stream/room', json={'save': True}).status_code, 403)

    def test_live_room_settings_change_the_broadcast(self):
        from fireshare import db
        from fireshare.models import LiveBroadcast
        with self.app.app_context():
            db.session.add(LiveBroadcast(id='c' * 32, status='live', started_at=datetime.utcnow(), save=True))
            db.session.commit()
        self.login()
        self.client.put('/api/live-stream/room', json={'save': False, 'title': 'Now'})
        with self.app.app_context():
            b = db.session.get(LiveBroadcast, 'c' * 32)
            self.assertFalse(b.save)
            self.assertEqual(b.title, 'Now')

    def test_chat_tickets(self):
        from fireshare import live_streaming
        r = self.client.post('/api/live-stream/chat-ticket', json={})
        self.assertEqual(r.status_code, 200)
        ident = live_streaming.read_chat_ticket(r.get_json()['ticket'], self.app)
        self.assertTrue(ident['read_only'])
        self.assertEqual(ident['role'], 'guest')

        r = self.client.post('/api/live-stream/chat-ticket', json={'name': 'Night Owl'})
        ident = live_streaming.read_chat_ticket(r.get_json()['ticket'], self.app)
        self.assertEqual((ident['name'], ident['role'], ident['uid']), ('Night Owl', 'guest', None))
        self.assertTrue(ident['ip'])

        self.assertEqual(self.client.post('/api/live-stream/chat-ticket', json={'name': 'OWNER'}).status_code, 409)
        self.assertEqual(self.client.post('/api/live-stream/chat-ticket', json={'name': '<b>'}).status_code, 400)
        self.assertEqual(self.client.post('/api/live-stream/chat-ticket', json={'name': 'x' * 30}).status_code, 400)

        self.login()
        r = self.client.post('/api/live-stream/chat-ticket', json={'name': 'ignored'})
        ident = live_streaming.read_chat_ticket(r.get_json()['ticket'], self.app)
        self.assertEqual((ident['name'], ident['role']), ('owner', 'host'))
        self.assertIsNone(live_streaming.read_chat_ticket(r.get_json()['ticket'] + 'x', self.app))


class VodTest(LiveTestCase):
    def test_list_get_chat_and_files(self):
        from fireshare import db
        from fireshare.models import LiveChatMessage
        bid = self.add_vod()
        self.add_vod(status='processing')
        with self.app.app_context():
            db.session.add(LiveChatMessage(broadcast_id=bid, offset_ms=5000, name='a', text='first', ip='1.2.3.4'))
            db.session.add(LiveChatMessage(broadcast_id=bid, offset_ms=1000, name='b', text='earlier'))
            db.session.add(LiveChatMessage(broadcast_id=bid, offset_ms=2000, name='c', text='gone', deleted=True))
            db.session.commit()
        listing = self.client.get('/api/live-stream/vods').get_json()
        self.assertEqual([v['id'] for v in listing['vods']], [bid])
        self.assertEqual(listing['processing'], 1)
        vod = self.client.get(f'/api/live-stream/vods/{bid}').get_json()
        self.assertEqual(vod['chat_count'], 2)
        self.assertFalse(vod['can_manage'])
        chat = self.client.get(f'/api/live-stream/vods/{bid}/chat').get_json()
        self.assertEqual([m['text'] for m in chat], ['earlier', 'first'])
        self.assertNotIn('ip', chat[0])
        video = self.client.get(f'/api/live-stream/vods/{bid}/video')
        self.assertEqual(video.data, b'vod-bytes')
        video.close()
        poster = self.client.get(f'/api/live-stream/vods/{bid}/poster')
        self.assertEqual(poster.data, b'jpeg')
        poster.close()

    def test_production_hands_the_file_to_nginx(self):
        bid = self.add_vod()
        self.app.config['ENVIRONMENT'] = 'production'
        r = self.client.get(f'/api/live-stream/vods/{bid}/video')
        self.assertEqual(r.headers['X-Accel-Redirect'], f'/_internal/live-vods/{bid}/vod.mp4')

    def test_only_the_streamer_and_admins_edit_or_delete(self):
        bid = self.add_vod()
        self.add_user('mod', permissions=['moderate_live_chat'])
        self.login_as('mod')
        self.assertEqual(self.client.delete(f'/api/live-stream/vods/{bid}').status_code, 403)
        self.assertEqual(self.client.put(f'/api/live-stream/vods/{bid}', json={'title': 'x'}).status_code, 403)
        self.client.post('/api/logout')
        self.login()
        self.assertEqual(self.client.put(f'/api/live-stream/vods/{bid}', json={'title': 'Renamed'}).get_json()['title'],
                         'Renamed')
        self.assertEqual(self.client.delete(f'/api/live-stream/vods/{bid}').status_code, 204)
        self.assertEqual(self.client.get(f'/api/live-stream/vods/{bid}').status_code, 404)
        from fireshare import live_streaming
        with self.app.app_context():
            self.assertFalse(live_streaming.vod_dir(bid).exists())

    def test_vods_are_never_scanned_into_the_library(self):
        """Recordings and VODs live under <processed>/streams, which the library scan
        never walks: a scan with both on disk adds nothing."""
        bid = self.add_vod()
        from fireshare import live_streaming
        from fireshare.cli import scan_videos
        from fireshare.models import Video
        with self.app.app_context():
            rec = live_streaming.rec_dir()
            rec.mkdir(parents=True, exist_ok=True)
            (rec / '2026-01-01_00-00-00-000000.mp4').write_bytes(b'x')
            self.videos.mkdir(parents=True, exist_ok=True)
            scan_videos.callback(root=None)
            self.assertEqual(Video.query.count(), 0)
            self.assertTrue((live_streaming.vod_dir(bid) / 'vod.mp4').exists())

    def test_retention_deletes_old_vods(self):
        old = self.add_vod(ended_days_ago=40)
        new = self.add_vod(ended_days_ago=2)
        from fireshare import db, live_streaming
        from fireshare.models import LiveBroadcast
        with self.app.app_context():
            self.assertEqual(live_streaming.prune_vods(30), 1)
            self.assertIsNone(db.session.get(LiveBroadcast, old))
            self.assertIsNotNone(db.session.get(LiveBroadcast, new))
            self.assertEqual(live_streaming.prune_vods(0), 0)


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'needs ffmpeg')
class FinalizeTest(LiveTestCase):
    def record(self, seconds=2, name=None, started=None):
        from fireshare import live_streaming
        with self.app.app_context():
            folder = live_streaming.rec_dir()
        folder.mkdir(parents=True, exist_ok=True)
        # Named as MediaMTX names it (recordPath): when it started, with the offset.
        started = started or datetime.utcnow() - timedelta(seconds=30)
        path = folder / (name or started.strftime('%Y-%m-%d_%H-%M-%S-%f') + '+0000.mp4')
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i', f'testsrc=size=320x180:rate=30:d={seconds}',
                        '-f', 'lavfi', '-i', 'anullsrc=r=48000:cl=stereo', '-t', str(seconds),
                        '-c:v', 'libx264', '-preset', 'ultrafast', '-c:a', 'aac',
                        '-movflags', '+frag_keyframe+empty_moov', str(path)], check=True, capture_output=True)
        return path

    def broadcast(self, save=True, ended=None):
        from fireshare import db
        from fireshare.models import LiveBroadcast
        with self.app.app_context():
            start = datetime.utcnow() - timedelta(minutes=1)
            db.session.add(LiveBroadcast(id='f' * 32, status='processing', started_at=start,
                                         ended_at=ended or datetime.utcnow(), save=save))
            db.session.commit()
        return 'f' * 32

    def test_the_next_streams_recording_is_left_to_it(self):
        mine = self.record()
        ended = datetime.utcnow() - timedelta(seconds=5)
        # The streamer came back right after the grace: MediaMTX is writing this one now.
        nxt = self.record(started=datetime.utcnow() - timedelta(seconds=1))
        bid = self.broadcast(ended=ended)
        from fireshare import db, live_streaming
        from fireshare.models import LiveBroadcast
        with self.app.app_context(), mock.patch('fireshare.remote_storage.queue'):
            live_streaming.finalize(bid)
            b = db.session.get(LiveBroadcast, bid)
            self.assertEqual(b.status, 'ready')
            self.assertAlmostEqual(b.duration, 2, delta=0.5)
        self.assertFalse(mine.exists())
        self.assertTrue(nxt.exists())

    def test_segment_names_are_read_in_utc(self):
        from fireshare import live_streaming
        start = live_streaming.segment_start
        self.assertEqual(start(Path('2026-03-08_02-30-00-250000+0100.mp4')), datetime(2026, 3, 8, 1, 30, 0, 250000))
        self.assertEqual(start(Path('2026-03-08_02-30-00-250000-05:00.mp4')), datetime(2026, 3, 8, 7, 30, 0, 250000))
        self.assertEqual(start(Path('2026-03-08_02-30-00-250000Z.mp4')), datetime(2026, 3, 8, 2, 30, 0, 250000))
        self.assertIsNone(start(Path('notes.mp4')))

    def test_a_recording_that_cant_be_made_a_vod_goes_with_its_broadcast(self):
        from fireshare import live_streaming, db
        from fireshare.models import LiveBroadcast
        with self.app.app_context():
            folder = live_streaming.rec_dir()
        folder.mkdir(parents=True, exist_ok=True)
        bad = folder / ((datetime.utcnow() - timedelta(seconds=30)).strftime('%Y-%m-%d_%H-%M-%S-%f') + '+0000.mp4')
        bad.write_bytes(b'not a video')
        bid = self.broadcast()
        with self.app.app_context():
            live_streaming.finalize(bid)
            self.assertEqual(db.session.get(LiveBroadcast, bid).status, 'failed')
            kept = live_streaming.vod_dir(bid) / live_streaming.FAILED_RECORDING_DIR / bad.name
            self.assertTrue(kept.is_file())
            self.assertFalse(bad.exists())
            # Gone after FAILED_KEEP_DAYS even with retention off.
            b = db.session.get(LiveBroadcast, bid)
            b.ended_at = datetime.utcnow() - timedelta(days=live_streaming.FAILED_KEEP_DAYS + 1)
            db.session.commit()
            self.assertEqual(live_streaming.prune_vods(0), 1)
            self.assertFalse(live_streaming.vod_dir(bid).exists())

    def test_a_kept_stream_becomes_a_vod_and_is_listed_for_the_bucket(self):
        seg = self.record()
        bid = self.broadcast()
        from fireshare import db, live_streaming
        from fireshare.models import LiveBroadcast
        with self.app.app_context(), mock.patch('fireshare.remote_storage.queue') as queue:
            live_streaming.finalize(bid)
            b = db.session.get(LiveBroadcast, bid)
            self.assertEqual(b.status, 'ready')
            self.assertAlmostEqual(b.duration, 2, delta=0.5)
            self.assertEqual((b.width, b.height), (320, 180))
            self.assertTrue((live_streaming.vod_dir(bid) / 'vod.mp4').is_file())
            self.assertTrue((live_streaming.vod_dir(bid) / 'poster.jpg').is_file())
            queue.assert_called_once_with('vod', bid)
        self.assertFalse(seg.exists())

    def test_a_stream_not_kept_is_dropped(self):
        seg = self.record()
        bid = self.broadcast(save=False)
        from fireshare import db, live_streaming
        from fireshare.models import LiveBroadcast
        with self.app.app_context():
            live_streaming.finalize(bid)
            self.assertEqual(db.session.get(LiveBroadcast, bid).status, 'discarded')
            self.assertFalse(live_streaming.vod_dir(bid).exists())
        self.assertFalse(seg.exists())


class VodBucketTest(LiveTestCase):
    """VODs go to the S3 bucket like library files, are played from it once moved,
    and leave it when deleted."""

    env = {'ENABLE_LIVE_STREAMING': 'true', 'S3_BUCKET': 'bucket'}

    def setUp(self):
        super().setUp()
        from fireshare import remote_storage
        self.rs = remote_storage
        self.bucket = Path(tempfile.mkdtemp(prefix='bucket-', dir=self.tmp))
        self.deleted = []
        self._patch(mock.patch.object(remote_storage, 'check_bucket', lambda app: True))
        self._patch(mock.patch.object(remote_storage, 'upload',
                                      lambda path, key: shutil.copyfile(path, self.bucket / key.replace('/', '_'))))
        self._patch(mock.patch.object(remote_storage, 'delete_keys',
                                      lambda keys, app=None: self.deleted.extend(keys) or set()))
        self._patch(mock.patch.object(remote_storage, 'presigned_url',
                                      lambda key, name=None, app=None, ttl=None: f'https://bucket.example/{key}'))

    def age(self, bid):
        from fireshare import live_streaming
        with self.app.app_context():
            path = live_streaming.vod_dir(bid) / 'vod.mp4'
        when = time.time() - 3600
        os.utime(path, (when, when))
        return path

    def test_a_listed_vod_moves_and_plays_from_the_bucket(self):
        bid = self.add_vod()
        path = self.age(bid)
        with self.app.app_context():
            self.rs.queue('vod', bid)
            entry = self.data / 'offload-queue' / f'vod-{bid}'
            os.utime(entry, (time.time() - 3600, time.time() - 3600))
            self.rs.offload_due()
            row = self.rs.rows_for('vod', bid)['video']
            self.assertTrue(row.key.endswith(f'vods/{bid}/video.mp4'))
            key = row.key
        self.assertFalse(path.exists())
        self.assertFalse(entry.exists())
        self.assertTrue((self.bucket / key.replace('/', '_')).exists())
        r = self.client.get(f'/api/live-stream/vods/{bid}/video')
        self.assertEqual(r.status_code, 302)
        self.assertTrue(r.headers['Location'].startswith('https://bucket.example/'))
        # The poster stays local.
        poster = self.client.get(f'/api/live-stream/vods/{bid}/poster')
        self.assertEqual(poster.status_code, 200)
        poster.close()

    def test_the_full_pass_moves_vods_too(self):
        bid = self.add_vod()
        path = self.age(bid)
        with self.app.app_context():
            self.rs.offload_pass()
            self.assertIn('video', self.rs.rows_for('vod', bid))
        self.assertFalse(path.exists())

    def test_a_new_vod_waits_for_the_delay(self):
        bid = self.add_vod()
        with self.app.app_context():
            self.rs.offload_pass()
            self.assertEqual(self.rs.rows_for('vod', bid), {})

    def test_the_tidy_up_keeps_kept_vods_and_drops_deleted_ones(self):
        keep = self.add_vod()
        gone = self.add_vod()
        self.add_remote_object('vod', keep, name='video')
        self.add_remote_object('vod', gone, name='video')
        self.add_remote_object('vod', keep, name='junk')
        from fireshare import db
        from fireshare.models import LiveBroadcast
        with self.app.app_context():
            db.session.delete(db.session.get(LiveBroadcast, gone))
            db.session.commit()
            self.assertEqual(self.rs.forget_stale(), 2)
            self.assertEqual(set(self.rs.rows_for('vod', keep)), {'video'})
            self.assertEqual(self.rs.rows_for('vod', gone), {})
        self.assertEqual(sorted(self.deleted), sorted([f'vod/{gone}/video', f'vod/{keep}/junk']))

    def test_deleting_a_vod_asks_for_a_tidy_up(self):
        bid = self.add_vod()
        self.login()
        self.client.delete(f'/api/live-stream/vods/{bid}')
        self.assertTrue((self.data / 'offload-queue' / 'tidy').exists())


class _FakeWS:
    def __init__(self):
        self.sent = []

    async def send(self, data):
        self.sent.append(data)


class ChatRulesTest(LiveTestCase):
    """The chat service's rules, called directly (no sockets)."""

    def setUp(self):
        super().setUp()
        from fireshare import db, live_service
        from fireshare.models import LiveBroadcast
        self.ls = live_service
        self.svc = live_service.LiveService(self.app)
        self.broadcasts = []
        self.svc.broadcast = lambda payload, only=None: self.broadcasts.append(payload)
        self.svc._notify_restricted = lambda uid, ip: None
        self.mod_uid = self.add_user('mod', permissions=['moderate_live_chat'])
        self.user_uid = self.add_user('plain')
        self.ctx = self.app.app_context()
        self.ctx.push()
        self.addCleanup(self.ctx.pop)
        db.session.add(LiveBroadcast(id='d' * 32, status='live', started_at=datetime.utcnow() - timedelta(seconds=30)))
        db.session.commit()
        self.svc.broadcast_id = 'd' * 32

    def conn(self, role, name=None, uid=None, ip='10.0.0.9', read_only=False):
        return self.ls.Conn(_FakeWS(), {'uid': uid, 'name': name or role, 'role': role, 'ip': ip,
                                        'read_only': read_only})

    def say(self, conn, text):
        return self.svc.on_send(conn, text)

    def last_message(self):
        msgs = [b for b in self.broadcasts if b['type'] == 'msg']
        return msgs[-1]['message'] if msgs else None

    def test_messages_are_kept_with_their_offset(self):
        from fireshare.models import LiveChatMessage
        self.assertIsNone(self.say(self.conn('guest', 'Owl'), '  hello   there  '))
        m = LiveChatMessage.query.one()
        self.assertEqual(m.text, 'hello there')
        self.assertAlmostEqual(m.offset_ms, 30000, delta=2000)
        self.assertEqual(m.ip, '10.0.0.9')
        self.assertNotIn('ip', self.last_message())

    def test_read_only_and_offline(self):
        self.assertEqual(self.say(self.conn('guest', read_only=True), 'hi')['code'], 'nickname')
        self.svc.broadcast_id = None
        self.assertEqual(self.say(self.conn('user', uid=self.user_uid), 'hi')['code'], 'offline')

    def test_emoji_only_slow_mode_and_guests_spare_moderators(self):
        from fireshare import db
        from fireshare.models import LiveBroadcast
        b = db.session.get(LiveBroadcast, 'd' * 32)
        b.emoji_only, b.slow_mode, b.guests_can_chat = True, 30, False
        db.session.commit()
        guest, user = self.conn('guest', 'G'), self.conn('user', 'U', uid=self.user_uid)
        mod = self.conn('mod', 'M', uid=self.mod_uid)
        self.assertEqual(self.say(guest, '🔥')['code'], 'guests')
        self.assertEqual(self.say(user, 'words')['code'], 'emoji')
        self.assertIsNone(self.say(user, '🔥 👍🏽 🇺🇸'))
        self.assertEqual(self.say(user, '🎉')['code'], 'slow')
        self.assertIsNone(self.say(mod, 'plain words'))
        self.assertIsNone(self.say(mod, 'again'))

    def test_emoji_check(self):
        for text in ('🔥', '👍🏽', '👨‍👩‍👧', '🇺🇸 ❤️', '⭐'):
            self.assertTrue(self.ls.is_emoji_only(text), text)
        for text in ('hi', '🔥!', ':)', '', '1️⃣a'):
            self.assertFalse(self.ls.is_emoji_only(text), text)

    def test_timeout_mutes_by_account_and_ban_by_ip_for_guests(self):
        user = self.conn('user', 'U', uid=self.user_uid)
        other_tab = self.conn('user', 'U', uid=self.user_uid, ip='10.0.0.77')
        guest = self.conn('guest', 'G', ip='10.1.1.1')
        guest_again = self.conn('guest', 'Renamed', ip='10.1.1.1')
        mod = self.conn('mod', 'M', uid=self.mod_uid)
        self.say(user, 'spam')
        user_msg = self.last_message()['id']
        self.say(guest, 'more spam')
        guest_msg = self.last_message()['id']

        self.assertIsNone(self.svc.on_mod(mod, {'action': 'timeout', 'id': user_msg, 'seconds': 300}))
        self.assertEqual(self.say(other_tab, 'still here?')['you']['restriction']['kind'], 'timeout')

        self.assertIsNone(self.svc.on_mod(mod, {'action': 'ban', 'id': guest_msg}))
        self.assertEqual(self.say(guest_again, 'new name')['you']['restriction']['kind'], 'ban')
        deleted = [b for b in self.broadcasts if b['type'] == 'deleted']
        self.assertIn(guest_msg, deleted[-1]['ids'])

        from fireshare.models import LiveChatRestriction
        r = LiveChatRestriction.query.filter_by(kind='ban').one()
        self.assertIsNone(self.svc.on_mod(mod, {'action': 'unban', 'restriction': r.id}))
        self.assertIsNone(self.say(guest_again, 'back'))

    def test_moderators_cannot_touch_their_equals_or_betters(self):
        mod = self.conn('mod', 'M', uid=self.mod_uid)
        host = self.conn('host', 'owner', uid=1)
        user = self.conn('user', 'U', uid=self.user_uid)
        self.say(host, 'hello')
        self.assertEqual(self.svc.on_mod(mod, {'action': 'timeout', 'id': self.last_message()['id']})['code'], 'rank')
        self.say(mod, 'mod talk')
        mod_msg = self.last_message()['id']
        self.assertEqual(self.svc.on_mod(mod, {'action': 'delete', 'id': mod_msg})['code'], 'rank')
        self.assertIsNone(self.svc.on_mod(host, {'action': 'delete', 'id': mod_msg}))
        self.assertEqual(self.svc.on_mod(user, {'action': 'clear'})['code'], 'forbidden')

    def test_room_settings(self):
        mod = self.conn('mod', 'M', uid=self.mod_uid)
        self.assertIsNone(self.svc.on_mod(mod, {'action': 'set', 'slow_mode': 10, 'emoji_only': True}))
        room = [b for b in self.broadcasts if b['type'] == 'room'][-1]['room']
        self.assertEqual((room['slow_mode'], room['emoji_only']), (10, True))
        self.assertEqual(self.svc.on_mod(mod, {'action': 'set', 'slow_mode': 7})['code'], 'value')

    def test_clear(self):
        from fireshare.models import LiveChatMessage
        mod = self.conn('mod', 'M', uid=self.mod_uid)
        self.say(self.conn('guest', 'G'), 'a')
        self.say(self.conn('guest', 'H', ip='10.0.0.2'), 'b')
        self.svc.on_mod(mod, {'action': 'clear'})
        self.assertEqual(LiveChatMessage.query.filter_by(deleted=False).count(), 0)


class StreamWatchTest(LiveTestCase):
    """The service opening and closing broadcasts as the stream comes and goes."""

    def test_a_stream_opens_a_broadcast_and_closes_it_after_the_grace(self):
        from fireshare import live_service, live_streaming
        from fireshare.models import LiveBroadcast
        svc = live_service.LiveService(self.app)
        svc.broadcast = lambda payload, only=None: None
        state = {'ready': True, 'ready_time': None, 'tracks': [], 'inbound_bytes': 0}
        finalized = []
        svc.finalizer = mock.Mock(submit=lambda fn, bid: finalized.append(bid))
        self.set_live_config(title='Tonight', save_vods=False)
        with self.app.app_context(), \
                mock.patch.object(live_streaming, 'path_state', lambda: state), \
                mock.patch.object(live_streaming, 'hls_sessions', lambda: [{'id': 's1'}, {'id': 's2'}]):
            svc.tick()
            b = LiveBroadcast.query.one()
            self.assertEqual((b.status, b.title, b.save, b.views, b.peak_viewers), ('live', 'Tonight', False, 2, 2))
            svc.tick()
            self.assertEqual(LiveBroadcast.query.one().views, 2)
            state['ready'] = False
            svc.tick()
            self.assertEqual(LiveBroadcast.query.one().status, 'live')
            svc.gone_since -= live_service.END_GRACE_SECONDS + 1
            svc.tick()
            self.assertEqual(LiveBroadcast.query.one().status, 'processing')
            self.assertEqual(finalized, [b.id])

    def test_the_streamers_choice_for_the_next_stream_is_used_once(self):
        from fireshare import live_service, live_streaming
        from fireshare.models import LiveBroadcast
        with self.app.test_request_context():
            live_streaming.set_save_next(False)
        svc = live_service.LiveService(self.app)
        svc.broadcast = lambda payload, only=None: None
        with self.app.app_context(), \
                mock.patch.object(live_streaming, 'path_state',
                                  lambda: {'ready': True, 'ready_time': None, 'tracks': [], 'inbound_bytes': 0}):
            svc.tick()
            self.assertFalse(LiveBroadcast.query.one().save)
            self.assertIsNone(live_streaming.save_next(self.app))



class ReviewFixesTest(LiveTestCase):
    """Access changes, who may lift what, and the rest of the review's fixes."""

    def test_making_the_room_private_stops_tickets_handed_out_while_public(self):
        from fireshare import live_streaming
        with self.app.test_request_context():
            ticket = live_streaming.viewer_ticket()
            self.assertTrue(live_streaming.check_viewer_ticket(ticket))
        self.login()
        config = self.client.get('/api/admin/config').get_json()
        config['live_streaming']['access'] = 'private'
        with mock.patch.object(live_streaming, 'kick_hls_sessions') as kick:
            self.assertEqual(self.client.put('/api/admin/config', json={'config': config}).status_code, 200)
            kick.assert_called_once()
        with self.app.test_request_context():
            self.assertFalse(live_streaming.check_viewer_ticket(ticket))
        # A save that leaves who may watch as it was keeps tickets working.
        with self.app.test_request_context():
            ticket = live_streaming.viewer_ticket()
        config = self.client.get('/api/admin/config').get_json()
        with mock.patch.object(live_streaming, 'kick_hls_sessions') as kick:
            self.client.put('/api/admin/config', json={'config': config})
            kick.assert_not_called()
        with self.app.test_request_context():
            self.assertTrue(live_streaming.check_viewer_ticket(ticket))

    def test_a_settings_save_keeps_the_title_set_from_the_room(self):
        self.login()
        config = self.client.get('/api/admin/config').get_json()  # loaded before the change
        self.assertEqual(self.client.put('/api/live-stream/room', json={'title': 'Ranked night'}).status_code, 204)
        self.assertEqual(self.client.put('/api/admin/config', json={'config': config}).status_code, 200)
        self.assertEqual(self.client.get('/api/live-stream/status').get_json()['title'], 'Ranked night')

    def test_the_streamer_gets_the_private_link_to_share(self):
        self.set_live_config(access='private')
        self.login()
        token = self.client.get('/api/live-stream/room-link').get_json()['token']
        self.assertEqual(self.client.get('/api/live-stream/status').get_json()['room_token'], token)
        bid = self.add_vod()
        self.assertEqual(self.client.get(f'/api/live-stream/vods/{bid}').get_json()['room_token'], token)
        self.client.post('/api/logout')
        self.assertNotIn('room_token', self.client.get(f'/api/live-stream/status?t={token}').get_json())

    def test_a_vod_still_being_made_cant_be_deleted(self):
        bid = self.add_vod(status='processing')
        self.login()
        self.assertEqual(self.client.delete(f'/api/live-stream/vods/{bid}').status_code, 409)

    def test_a_guest_cant_take_an_accounts_display_name(self):
        from fireshare import db
        from fireshare.models import User
        uid = self.add_user('streamer2')
        with self.app.app_context():
            db.session.get(User, uid).display_name = 'Shane'
            db.session.commit()
        r = self.client.post('/api/live-stream/chat-ticket', json={'name': 'shane'})
        self.assertEqual(r.status_code, 409)

    def test_who_may_lift_a_restriction(self):
        from fireshare import db
        from fireshare.models import LiveChatRestriction as R
        mod = self.add_user('mod', permissions=['moderate_live_chat'])
        mod2 = self.add_user('mod2', permissions=['moderate_live_chat'])
        plain = self.add_user('plain')
        with self.app.app_context():
            rows = [R(kind='timeout', user_id=u, until=datetime.utcnow() + timedelta(hours=1)) for u in (mod, mod2, plain)]
            db.session.add_all(rows)
            db.session.commit()
            own, other_mod, user = (r.id for r in rows)
        self.login_as('mod')
        self.assertEqual(self.client.delete(f'/api/live-stream/restrictions/{own}').status_code, 403)
        self.assertEqual(self.client.delete(f'/api/live-stream/restrictions/{other_mod}').status_code, 403)
        self.assertEqual(self.client.delete(f'/api/live-stream/restrictions/{user}').status_code, 204)
        self.client.post('/api/logout')
        self.login()
        self.assertEqual(self.client.delete(f'/api/live-stream/restrictions/{own}').status_code, 204)

    def test_a_reconnect_within_the_grace_is_taken_off_chat_offsets(self):
        from fireshare import live_service, live_streaming
        from fireshare.models import LiveBroadcast
        svc = live_service.LiveService(self.app)
        svc.broadcast = lambda payload, only=None: None
        state = {'ready': True, 'ready_time': None, 'tracks': [], 'inbound_bytes': 0}
        with self.app.app_context(), \
                mock.patch.object(live_streaming, 'path_state', lambda: state), \
                mock.patch.object(live_streaming, 'hls_sessions', lambda: []):
            svc.tick()
            state['ready'] = False
            svc.tick()
            gone_at = svc.gone_at
            self.assertIsNotNone(gone_at)
            svc.gone_since -= 12  # gone 12 s, then back
            state['ready'] = True
            svc.tick()
            b = LiveBroadcast.query.one()
            self.assertEqual(b.status, 'live')
            self.assertAlmostEqual(b.gap_ms, 12000, delta=500)
            b.started_at = datetime.utcnow() - timedelta(seconds=60)
            self.assertAlmostEqual(svc.offset_ms(b), 48000, delta=1000)
            # Ended: the end is when it went, not when the grace ran out.
            state['ready'] = False
            svc.finalizer = mock.Mock()
            svc.tick()
            went = svc.gone_at
            svc.gone_since -= live_service.END_GRACE_SECONDS + 1
            svc.tick()
            self.assertEqual(LiveBroadcast.query.one().ended_at, went)

    def test_a_moderator_whose_permission_goes_stops_moderating(self):
        import json
        from fireshare import db, live_service
        from fireshare.models import LiveBroadcast, User
        uid = self.add_user('mod', permissions=['moderate_live_chat'])
        svc = live_service.LiveService(self.app)
        svc.broadcast = lambda payload, only=None: None
        with self.app.app_context():
            db.session.add(LiveBroadcast(id='e' * 32, status='live', started_at=datetime.utcnow()))
            db.session.commit()
            svc.broadcast_id = 'e' * 32
            conn = live_service.Conn(_FakeWS(), {'uid': uid, 'name': 'mod', 'role': 'mod'})
            self.assertIsNone(svc.on_mod(conn, {'action': 'set', 'emoji_only': True}))
            db.session.get(User, uid).permissions = json.dumps([])
            db.session.commit()
            reply = svc.on_mod(conn, {'action': 'set', 'emoji_only': False})
            self.assertEqual(reply['code'], 'forbidden')
            self.assertEqual(conn.role, 'user')


if __name__ == '__main__':
    unittest.main()


class VodsOffTest(LiveTestCase):
    """ENABLE_LIVE_VODS=false: no stream is kept, whatever Settings or the room say."""
    env = {'ENABLE_LIVE_STREAMING': 'true', 'ENABLE_LIVE_VODS': 'false'}
    record = FinalizeTest.record
    broadcast = FinalizeTest.broadcast

    def test_the_room_and_settings_are_told(self):
        self.login()
        self.assertFalse(self.client.get('/api/config').get_json()['live_vods_allowed'])
        status = self.client.get('/api/live-stream/status').get_json()
        self.assertFalse(status['vods_allowed'])
        self.assertFalse(status['next']['save'])

    def test_the_room_cannot_turn_saving_on(self):
        self.login()
        self.assertEqual(self.client.put('/api/live-stream/room', json={'save': True}).status_code, 204)
        self.assertFalse(self.client.get('/api/live-stream/status').get_json()['next']['save'])
        from fireshare import live_streaming
        with self.app.app_context():
            self.assertFalse(live_streaming.take_save_next())

    def test_settings_cannot_turn_saving_on(self):
        from fireshare import live_streaming
        self.assertFalse(live_streaming.settings({'live_streaming': {'save_vods': True}})['save_vods'])

    def test_a_broadcast_marked_to_save_is_still_discarded(self):
        seg = self.record()
        bid = self.broadcast(save=True)
        from fireshare import db, live_streaming
        from fireshare.models import LiveBroadcast
        with self.app.app_context(), mock.patch('fireshare.remote_storage.queue') as queued:
            live_streaming.finalize(bid)
            self.assertEqual(db.session.get(LiveBroadcast, bid).status, 'discarded')
            queued.assert_not_called()
        self.assertFalse(seg.exists())


class VodsSwitchValuesTest(LiveTestCase):
    def test_unset_or_anything_but_off_allows_vods(self):
        from fireshare import live_streaming
        for value, allowed in (('', True), ('true', True), ('1', True), ('False', False), (' off ', False),
                               ('no', False), ('0', False)):
            with mock.patch.dict(os.environ, {'ENABLE_LIVE_VODS': value}):
                self.assertEqual(live_streaming.vods_allowed(), allowed, value)
        self.login()
        self.assertTrue(self.client.get('/api/config').get_json()['live_vods_allowed'])
        self.assertTrue(self.client.get('/api/live-stream/status').get_json()['vods_allowed'])


class IngestUrlTest(LiveTestCase):
    def test_obs_server_follows_the_host_by_default(self):
        self.login()
        key = self.client.get('/api/live-stream/key').get_json()
        self.assertEqual(key['obs_server'], 'rtmp://localhost:1935/live')
        self.assertFalse(key['custom_server'])

    def test_live_ingest_url_replaces_it(self):
        self.login()
        with mock.patch.dict(os.environ, {'LIVE_INGEST_URL': 'rtmps://clips.example.com:1936/live'}):
            key = self.client.get('/api/live-stream/key').get_json()
        self.assertEqual(key['obs_server'], 'rtmps://clips.example.com:1936/live')
        self.assertTrue(key['custom_server'])


class VodStorageUsageTest(LiveTestCase):
    def test_saved_streams_count_toward_the_storage_used(self):
        from fireshare import db, storage_usage
        from fireshare.models import LiveBroadcast
        with self.app.app_context():
            before = storage_usage.library_usage(refresh=True)['used_bytes']
            now = datetime.utcnow()
            db.session.add(LiveBroadcast(id='a' * 32, status='ready', started_at=now, ended_at=now,
                                         save=True, file_size=5_000_000))
            # Not kept: not counted.
            db.session.add(LiveBroadcast(id='b' * 32, status='discarded', started_at=now, ended_at=now,
                                         save=False, file_size=7_000_000))
            db.session.commit()
            storage_usage.invalidate()
            usage = storage_usage.library_usage(refresh=True)
        self.assertEqual(usage['vods_bytes'], 5_000_000)
        self.assertEqual(usage['used_bytes'], before + 5_000_000)
        self.login()
        self.assertEqual(self.client.get('/api/usage').get_json()['storage']['vods_bytes'], 5_000_000)


class ChatCleanupTest(LiveTestCase):
    record = FinalizeTest.record
    broadcast = FinalizeTest.broadcast

    def add_chat(self, bid, ip='203.0.113.9'):
        from fireshare import db
        from fireshare.models import LiveChatMessage
        with self.app.app_context():
            db.session.add(LiveChatMessage(broadcast_id=bid, name='guest', role='guest', ip=ip, text='gg'))
            db.session.commit()

    def chat_count(self, bid):
        from fireshare.models import LiveChatMessage
        with self.app.app_context():
            return LiveChatMessage.query.filter_by(broadcast_id=bid).count()

    def test_a_stream_that_is_not_kept_loses_its_chat(self):
        self.record()
        bid = self.broadcast(save=False)
        self.add_chat(bid)
        from fireshare import live_streaming
        with self.app.app_context():
            live_streaming.finalize(bid)
        self.assertEqual(self.chat_count(bid), 0)

    def test_pruning_clears_leftover_chat_and_finished_timeouts_but_keeps_bans(self):
        from fireshare import db, live_streaming
        from fireshare.models import LiveBroadcast, LiveChatRestriction
        now = datetime.utcnow()
        with self.app.app_context():
            db.session.add(LiveBroadcast(id='d' * 32, status='discarded', started_at=now, ended_at=now, save=False))
            db.session.add_all([
                LiveChatRestriction(kind='timeout', ip='203.0.113.1', name='a', until=now - timedelta(minutes=1)),
                LiveChatRestriction(kind='timeout', ip='203.0.113.2', name='b', until=now + timedelta(minutes=5)),
                LiveChatRestriction(kind='ban', ip='203.0.113.3', name='c', until=None),
            ])
            db.session.commit()
        self.add_chat('d' * 32)
        with self.app.app_context():
            live_streaming.prune_vods(0)
            left = sorted(r.name for r in LiveChatRestriction.query.all())
        self.assertEqual(self.chat_count('d' * 32), 0)
        self.assertEqual(left, ['b', 'c'])


class ViewerLimitTest(LiveTestCase):
    """LIVE_MAX_VIEWERS / Settings > Live streaming > Viewer limit."""

    def test_no_limit_by_default(self):
        from fireshare import live_streaming as live
        conf = live.settings({})
        self.assertEqual(conf['max_viewers'], 0)
        self.assertFalse(live.room_full(10_000, 'guest', conf))

    def test_full_at_the_limit(self):
        from fireshare import live_streaming as live
        conf = live.settings({'live_streaming': {'max_viewers': 3}})
        self.assertFalse(live.room_full(2, 'guest', conf))
        self.assertTrue(live.room_full(3, 'guest', conf))
        self.assertTrue(live.room_full(4, 'user', conf))

    def test_streamer_admins_and_moderators_always_get_in(self):
        from fireshare import live_streaming as live
        conf = live.settings({'live_streaming': {'max_viewers': 1}})
        for role in live.MODERATOR_ROLES:
            self.assertFalse(live.room_full(50, role, conf))

    def test_bad_values_mean_no_limit(self):
        from fireshare import live_streaming as live
        for raw in (-5, 'lots', None):
            self.assertEqual(live.settings({'live_streaming': {'max_viewers': raw}})['max_viewers'], 0)

    def test_the_variable_parses(self):
        from fireshare.env_settings import _parse_viewers
        self.assertEqual(_parse_viewers(' 25 '), 25)
        self.assertEqual(_parse_viewers('0'), 0)
        for bad in ('-1', 'ten', '2.5'):
            with self.assertRaises(ValueError):
                _parse_viewers(bad)

    def _status_with_viewers(self, count):
        from fireshare import db, live_streaming
        from fireshare.models import LiveBroadcast
        with self.app.app_context():
            if not LiveBroadcast.query.get('c' * 32):
                db.session.add(LiveBroadcast(id='c' * 32, status='live', started_at=datetime.utcnow()))
                db.session.commit()
        with mock.patch.object(live_streaming, 'path_state',
                               lambda: {'ready': True, 'ready_time': None, 'tracks': [], 'inbound_bytes': 1}), \
                mock.patch.object(live_streaming, 'hls_sessions', lambda: [{'id': str(i)} for i in range(count)]):
            return self.client.get('/api/live-stream/status').get_json()

    def test_a_full_room_hands_out_no_playlist(self):
        self.set_live_config(max_viewers=2)
        status = self._status_with_viewers(1)
        self.assertIn('playlist', status)
        self.assertNotIn('full', status)
        status = self._status_with_viewers(2)
        self.assertTrue(status['full'])
        self.assertEqual(status['max_viewers'], 2)
        self.assertNotIn('playlist', status)

    def test_an_administrator_gets_in_when_full(self):
        self.set_live_config(max_viewers=1)
        self.login()
        status = self._status_with_viewers(5)
        self.assertIn('playlist', status)

    def test_the_variable_locks_the_setting(self):
        from fireshare import live_streaming as live
        self.set_live_config(max_viewers=0)
        with mock.patch.dict(os.environ, {'LIVE_MAX_VIEWERS': '1'}):
            status = self._status_with_viewers(1)
        self.assertTrue(status.get('full'), status)
