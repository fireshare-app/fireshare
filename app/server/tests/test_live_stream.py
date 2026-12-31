"""Tests for live streaming: MediaMTX's hook, the rooms (one per account that may
stream), VODs (kept out of the library, and moved to the S3 bucket like library
files), and the chat's rules.

Run from app/server, with the server's requirements installed:

    python -m unittest discover -s tests
"""
import json
import os
import shutil
import subprocess
import tempfile
import time
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from urllib.parse import parse_qs, urlsplit

from apptest import AppTestCase

HOOK = '/api/live-stream/mediamtx-auth'
LIVE = {'ready': True, 'ready_time': None, 'tracks': ['H264'], 'inbound_bytes': 9}
OFF = {'ready': False, 'ready_time': None, 'tracks': [], 'inbound_bytes': 0}
OWNER = 1  # the admin account AppTestCase makes


class LiveStreamDefaultTest(AppTestCase):
    def test_live_streaming_is_on_when_the_variable_is_not_set(self):
        self.assertNotIn('ENABLE_LIVE_STREAMING', os.environ)
        self.assertTrue(self.client.get('/api/config').get_json()['live_streaming_enabled'])

    def test_only_a_falsy_value_turns_it_off(self):
        from fireshare import live_streaming
        for value, on in (('', True), ('true', True), ('1', True), ('anything', True),
                          ('false', False), ('FALSE', False), (' off ', False), ('0', False), ('no', False)):
            with mock.patch.dict(os.environ, {'ENABLE_LIVE_STREAMING': value}):
                self.assertEqual(live_streaming.enabled(), on, value)


class LiveStreamOffTest(AppTestCase):
    env = {'ENABLE_LIVE_STREAMING': 'false'}

    def test_everything_is_404_while_live_streaming_is_off(self):
        self.login()
        self.assertEqual(self.client.post(HOOK, json={'action': 'read'}).status_code, 404)
        self.assertEqual(self.client.get('/api/live-stream/status?room=owner').status_code, 404)
        self.assertEqual(self.client.get('/api/live-stream/streams').status_code, 404)
        self.assertEqual(self.client.get('/api/live-stream/key').status_code, 404)
        self.assertEqual(self.client.get('/api/live-stream/vods').status_code, 404)
        config = self.client.get('/api/config').get_json()
        self.assertFalse(config['live_streaming_enabled'])
        self.assertIsNone(config['live_streaming_off_message'])
        self.assertNotIn('live', self.client.get('/api/usage').get_json())


    def test_the_operator_can_say_why(self):
        with mock.patch.dict(os.environ, {'LIVE_STREAMING_OFF_MESSAGE': ' Not in your plan. '}):
            self.assertEqual(self.client.get('/api/config').get_json()['live_streaming_off_message'], 'Not in your plan.')
            with mock.patch.dict(os.environ, {'ENABLE_LIVE_STREAMING': 'true'}):
                self.assertIsNone(self.client.get('/api/config').get_json()['live_streaming_off_message'])


class LiveTestCase(AppTestCase):
    """An app with live streaming on and a stand-in MediaMTX: self.paths is what it
    has ({path: state}), self.sessions its HLS sessions ([{id, path}]), and
    self.mtx_up whether it answers. Kicks are recorded, not sent. self.unrecorded is
    the paths it was told not to record, and self.free the free disk space."""

    env = {'ENABLE_LIVE_STREAMING': 'true'}

    def setUp(self):
        super().setUp()
        from fireshare import live_streaming
        self.paths = {}
        self.sessions = []
        self.mtx_up = True
        self.kicked_hls = []
        self.kicked_publishers = []
        self.unrecorded = set()
        self.free = 100 * 1024 ** 3
        self._patch(mock.patch.object(live_streaming, 'unrecorded_paths',
                                      lambda: set(self.unrecorded) if self.mtx_up else None))
        self._patch(mock.patch.object(live_streaming, 'set_recording', self._set_recording))
        self._patch(mock.patch.object(live_streaming, 'disk_free', lambda app=None: self.free))
        self._patch(mock.patch.object(live_streaming, 'paths_state', self._paths_state))
        self._patch(mock.patch.object(live_streaming, 'path_state', self._path_state))
        self._patch(mock.patch.object(live_streaming, 'hls_sessions', self._hls_sessions))
        self._patch(mock.patch.object(live_streaming, 'kick_hls_sessions', self.kicked_hls.append))
        self._patch(mock.patch.object(live_streaming, 'kick_publisher', self.kicked_publishers.append))
        self.channel(OWNER)

    # -- MediaMTX ---------------------------------------------------------

    def _paths_state(self):
        return {p: dict(s) for p, s in self.paths.items()} if self.mtx_up else None

    def _path_state(self, path):
        if not self.mtx_up:
            return None
        return dict(self.paths.get(path) or OFF)

    def _set_recording(self, path, on):
        if self.mtx_up:
            (self.unrecorded.discard if on else self.unrecorded.add)(path)
        return self.mtx_up

    def _hls_sessions(self, path=None):
        return [s for s in self.sessions if path is None or s['path'] == path]

    @staticmethod
    def path(uid):
        from fireshare import live_streaming
        return live_streaming.path_for(uid)

    def watchers(self, uid, count, prefix=None):
        prefix = prefix or f'u{uid}-'
        self.sessions += [{'id': f'{prefix}{i}', 'path': self.path(uid)} for i in range(count)]

    def go_live(self, uid=OWNER, viewers=0, **broadcast):
        """uid's stream is on MediaMTX and has an open broadcast."""
        self.paths[self.path(uid)] = dict(LIVE)
        self.watchers(uid, viewers)
        return self.add_broadcast(uid, **broadcast)

    # -- accounts and channels -------------------------------------------

    def add_user(self, username, permissions=(), admin=False):
        from fireshare import db
        from fireshare.models import User
        from werkzeug.security import generate_password_hash
        with self.app.app_context():
            u = User(username=username, admin=admin, permissions=json.dumps(list(permissions)),
                     password=generate_password_hash('pw', method='pbkdf2:sha256'))
            db.session.add(u)
            db.session.commit()
            return u.id

    def add_streamer(self, username, permissions=()):
        uid = self.add_user(username, permissions=['live_stream', *permissions])
        self.channel(uid)
        return uid

    def set_permissions(self, uid, permissions=(), disabled=False):
        from fireshare import db
        from fireshare.models import User
        with self.app.app_context():
            u = db.session.get(User, uid)
            u.permissions = json.dumps(list(permissions))
            u.disabled = disabled
            db.session.commit()

    def channel(self, uid=OWNER, **changes):
        """The account's channel (made if need be), with `changes` saved on it, as a
        snapshot of its columns."""
        from fireshare import db, live_streaming
        from fireshare.models import User
        with self.app.app_context():
            ch = live_streaming.ensure_channel(db.session.get(User, uid))
            for k, v in changes.items():
                setattr(ch, k, v)
            db.session.commit()
            return SimpleNamespace(**{c.name: getattr(ch, c.name) for c in ch.__table__.columns})

    def ticket(self, uid=OWNER):
        from fireshare import live_streaming
        with self.app.app_context():
            return live_streaming.viewer_ticket(live_streaming.channel_of(uid))

    def ticket_ok(self, ticket, uid=OWNER):
        from fireshare import live_streaming
        with self.app.app_context():
            return live_streaming.check_viewer_ticket(ticket, live_streaming.channel_of(uid))

    def login_as(self, username, password='pw'):
        r = self.client.post('/api/login', json={'username': username, 'password': password})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))

    def logout(self):
        self.client.post('/api/logout')

    def status(self, room='owner', **query):
        query = ''.join(f'&{k}={v}' for k, v in query.items())
        r = self.client.get(f'/api/live-stream/status?room={room}{query}')
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return r.get_json()

    def hook(self, environ=None, **body):
        return self.client.post(HOOK, json=body, environ_base=environ or {}).status_code

    def set_live_config(self, **values):
        path = self.data / 'config.json'
        config = json.loads(path.read_text())
        config.setdefault('live_streaming', {}).update(values)
        path.write_text(json.dumps(config))

    def require_login_to_browse(self, on=True):
        path = self.data / 'config.json'
        config = json.loads(path.read_text())
        config['app_config']['require_login_to_browse'] = on
        path.write_text(json.dumps(config))

    # -- broadcasts and VODs ---------------------------------------------

    def add_broadcast(self, uid=OWNER, status='live', bid=None, **values):
        from fireshare import db, live_streaming
        from fireshare.models import LiveBroadcast
        with self.app.app_context():
            bid = bid or live_streaming.new_broadcast_id()
            values.setdefault('started_at', datetime.utcnow())
            db.session.add(LiveBroadcast(id=bid, status=status, user_id=uid, **values))
            db.session.commit()
        return bid

    def add_vod(self, status='ready', title='Ranked night', ended_days_ago=0, content=b'vod-bytes', uid=OWNER):
        from fireshare import live_streaming
        ended = datetime.utcnow() - timedelta(days=ended_days_ago)
        bid = self.add_broadcast(uid, status=status, title=title, started_at=ended - timedelta(hours=1),
                                 ended_at=ended, duration=3600.0, save=True)
        with self.app.app_context():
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

    def test_publish_needs_the_stream_key_on_the_stream_path(self):
        key = self.key()['stream_key']
        publish = dict(action='publish', protocol='rtmp', path='live/u1')
        self.assertEqual(self.hook(**publish, query=f'key={key}'), 204)
        self.assertEqual(self.hook(**publish, password=key), 204)
        self.assertEqual(self.hook(**publish, query='key=wrong'), 401)
        self.assertEqual(self.hook(**publish, query=''), 401)
        self.assertEqual(self.hook(action='publish', protocol='rtmp', path='live/other', query=f'key={key}'), 401)
        # The single stream's old path takes no key at all.
        self.assertEqual(self.hook(action='publish', protocol='rtmp', path='live/main', query=f'key={key}'), 401)

    def test_watching_needs_hls_and_a_ticket_from_the_room(self):
        ticket = self.ticket()
        self.assertEqual(self.hook(action='read', protocol='hls', path='live/u1', query=f'ticket={ticket}'), 204)
        self.assertEqual(self.hook(action='read', protocol='hls', path='live/u1'), 401)
        self.assertEqual(self.hook(action='read', protocol='hls', path='live/u1', query='ticket=forged'), 401)
        self.assertEqual(self.hook(action='read', protocol='rtmp', path='live/u1', query=f'ticket={ticket}'), 401)
        self.assertEqual(self.hook(action='read', protocol='hls', path='live/other', query=f'ticket={ticket}'), 401)
        self.assertEqual(self.hook(action='read', protocol='hls', path='live/u99', query=f'ticket={ticket}'), 401)

    def test_a_new_room_link_retires_tickets_handed_out_for_the_old_one(self):
        self.channel(OWNER, access='private')
        ticket = self.ticket()
        self.login()
        self.assertEqual(self.client.post('/api/live-stream/room/link?room=owner').status_code, 200)
        self.assertEqual(self.kicked_hls, ['live/u1'])
        self.assertEqual(self.hook(action='read', protocol='hls', path='live/u1', query=f'ticket={ticket}'), 401)
        self.assertEqual(self.hook(action='read', protocol='hls', path='live/u1',
                                   query=f'ticket={self.ticket()}'), 204)

    def test_hook_refuses_anything_that_came_through_a_proxy_or_from_afar(self):
        key = self.key()['stream_key']
        publish = dict(action='publish', protocol='rtmp', path='live/u1', query=f'key={key}')
        self.assertEqual(self.client.post(HOOK, json=publish, headers={'X-Forwarded-For': '203.0.113.9'}).status_code, 404)
        self.assertEqual(self.hook(environ={'REMOTE_ADDR': '203.0.113.9'}, **publish), 404)

    def test_key_is_for_streamers_and_regenerating_replaces_it_and_kicks_the_streamer(self):
        self.assertEqual(self.client.get('/api/live-stream/key').status_code, 403)
        first = self.key()
        self.assertEqual(first['obs_stream_key'], f"u1?key={first['stream_key']}")
        self.assertEqual(first['room'], 'owner')
        self.assertTrue(first['obs_server'].endswith(':1935/live'))
        second = self.client.post('/api/live-stream/key').get_json()
        self.assertEqual(self.kicked_publishers, ['live/u1'])
        self.assertNotEqual(first['stream_key'], second['stream_key'])
        self.assertEqual(self.client.get('/api/live-stream/key').get_json()['stream_key'], second['stream_key'])
        self.assertEqual(self.hook(action='publish', protocol='rtmp', path='live/u1',
                                   query=f"key={first['stream_key']}"), 401)

    def test_the_secrets_file_is_owner_only_and_holds_no_stream_key(self):
        from fireshare import live_streaming
        key = self.key()['stream_key']
        with self.app.app_context():
            live_streaming.relay_key(self.app)
        path = self.data / 'live_stream.json'
        self.assertEqual(os.stat(path).st_mode & 0o777, 0o600)
        self.assertNotIn(key, path.read_text())
        self.assertEqual(set(json.loads(path.read_text())), {'relay_key'})


class StreamKeysTest(LiveTestCase):
    """Every account that may stream has a key of its own, good for its own path only."""

    def publish(self, uid, key):
        return self.hook(action='publish', protocol='rtmp', path=self.path(uid), query=f'key={key}')

    def test_each_key_publishes_to_its_own_path_only(self):
        alice = self.add_streamer('alice')
        k1, k2 = self.channel(OWNER).stream_key, self.channel(alice).stream_key
        self.assertNotEqual(k1, k2)
        self.assertEqual(self.publish(OWNER, k1), 204)
        self.assertEqual(self.publish(alice, k2), 204)
        self.assertEqual(self.publish(alice, k1), 401)
        self.assertEqual(self.publish(OWNER, k2), 401)

    def test_a_streamer_gets_their_own_key_and_settings(self):
        alice = self.add_streamer('alice')
        self.login_as('alice')
        key = self.client.get('/api/live-stream/key').get_json()
        self.assertEqual(key['stream_key'], self.channel(alice).stream_key)
        self.assertEqual(key['obs_stream_key'], f"u{alice}?key={key['stream_key']}")
        self.assertEqual(key['room'], 'alice')
        self.client.post('/api/live-stream/key')
        self.assertEqual(self.kicked_publishers, [self.path(alice)])
        self.assertNotEqual(self.channel(alice).stream_key, key['stream_key'])
        # Hers changed, not the owner's.
        self.assertEqual(self.publish(OWNER, self.channel(OWNER).stream_key), 204)

    def test_an_account_without_the_permission_has_no_key_and_no_room(self):
        from fireshare import live_streaming
        plain = self.add_user('plain')
        self.login_as('plain')
        self.assertEqual(self.client.get('/api/live-stream/key').status_code, 403)
        self.assertEqual(self.client.post('/api/live-stream/key').status_code, 403)
        self.assertEqual(self.client.get('/api/live-stream/status?room=plain').status_code, 404)
        with self.app.app_context():
            self.assertIsNone(live_streaming.channel_of(plain))

    def test_an_account_whose_permission_is_taken_away_is_refused(self):
        alice = self.add_streamer('alice')
        key = self.channel(alice).stream_key
        self.assertEqual(self.publish(alice, key), 204)
        self.set_permissions(alice, [])
        self.assertEqual(self.publish(alice, key), 401)
        self.login_as('alice')
        self.assertEqual(self.client.get('/api/live-stream/key').status_code, 403)
        self.logout()
        self.set_permissions(alice, ['live_stream'], disabled=True)
        self.assertEqual(self.publish(alice, key), 401)

    def test_the_streamers_list_is_admin_only(self):
        self.add_streamer('alice')
        self.add_user('plain')
        self.login()
        names = [s['username'] for s in self.client.get('/api/live-stream/streamers').get_json()]
        self.assertEqual(names, ['alice', 'owner'])
        self.logout()
        self.login_as('alice')
        self.assertIn(self.client.get('/api/live-stream/streamers').status_code, (401, 403))


class StreamLimitTest(LiveTestCase):
    """Settings > Live streaming > Stream limit (max_streams, LIVE_MAX_STREAMS).
    Counted from the other rooms' open broadcasts, never by asking MediaMTX: the
    check runs inside MediaMTX's own publish callback."""

    def setUp(self):
        super().setUp()
        self.alice = self.add_streamer('alice')
        self.bob = self.add_streamer('bob')
        # Asking MediaMTX from its own callback would hang; it must not be asked.
        from fireshare import live_streaming
        self._patch(mock.patch.object(live_streaming, 'paths_state',
                                      mock.Mock(side_effect=AssertionError('MediaMTX was asked'))))

    def publish(self, uid):
        return self.hook(action='publish', protocol='rtmp', path=self.path(uid),
                         query=f'key={self.channel(uid).stream_key}')

    def test_one_more_stream_than_the_limit_is_refused(self):
        from fireshare import db
        from fireshare.models import LiveBroadcast
        self.set_live_config(max_streams=2)
        self.add_broadcast(OWNER)
        hers = self.add_broadcast(self.alice)
        self.assertEqual(self.publish(self.bob), 401)
        # Ended broadcasts, and ones with no account, don't count.
        with self.app.app_context():
            db.session.get(LiveBroadcast, hers).status = 'processing'
            db.session.commit()
        self.add_broadcast(None)
        self.assertEqual(self.publish(self.bob), 204)

    def test_a_reconnect_on_the_same_path_is_not_counted(self):
        self.set_live_config(max_streams=1)
        # Within the end grace the room's broadcast is still open.
        self.add_broadcast(OWNER)
        self.assertEqual(self.publish(OWNER), 204)
        self.assertEqual(self.publish(self.alice), 401)

    def test_a_room_with_two_open_broadcasts_counts_once(self):
        self.set_live_config(max_streams=2)
        self.add_broadcast(OWNER)
        self.add_broadcast(OWNER)
        self.assertEqual(self.publish(self.bob), 204)

    def test_zero_is_no_limit(self):
        self.set_live_config(max_streams=0)
        self.add_broadcast(OWNER)
        self.add_broadcast(self.alice)
        for name in ('c1', 'c2', 'c3'):
            self.add_broadcast(self.add_streamer(name))
        self.assertEqual(self.publish(self.bob), 204)

    def test_the_variable_locks_the_setting_and_parses(self):
        from fireshare import live_streaming
        from fireshare.env_settings import _parse_streams
        self.set_live_config(max_streams=0)
        self.add_broadcast(OWNER)
        with mock.patch.dict(os.environ, {'LIVE_MAX_STREAMS': '1'}):
            with self.app.app_context():
                self.assertEqual(live_streaming.settings()['max_streams'], 1)
            self.assertEqual(self.publish(self.bob), 401)
        self.assertEqual(self.publish(self.bob), 204)
        self.assertEqual(_parse_streams(' 4 '), 4)
        for bad in ('-1', 'two', '1.5'):
            with self.assertRaises(ValueError):
                _parse_streams(bad)
        for raw in (-5, 'lots', None):
            self.assertEqual(live_streaming.settings({'live_streaming': {'max_streams': raw}})['max_streams'], 0)


class LiveRoomTest(LiveTestCase):
    def test_offline_room_has_no_playlist(self):
        status = self.status()
        self.assertTrue(status['access'])
        self.assertFalse(status['live'])
        self.assertNotIn('playlist', status)
        self.assertEqual(status['streamer']['username'], 'owner')
        self.assertTrue(status['next']['save'])
        self.assertTrue(self.client.get('/api/config').get_json()['live_streaming_enabled'])

    def test_a_room_is_named_by_its_streamers_username(self):
        self.assertEqual(self.status(room='OWNER')['streamer']['username'], 'owner')
        self.assertEqual(self.client.get('/api/live-stream/status').status_code, 404)
        self.assertEqual(self.client.get('/api/live-stream/status?room=nobody').status_code, 404)
        # A streamer's room is there before they have opened it.
        from fireshare import live_streaming
        uid = self.add_user('carol', permissions=['live_stream'])
        self.assertEqual(self.status(room='carol')['streamer']['username'], 'carol')
        with self.app.app_context():
            self.assertIsNotNone(live_streaming.channel_of(uid))

    def test_live_room_hands_out_a_playlist_with_a_ticket(self):
        from fireshare import live_streaming
        self.go_live(OWNER, viewers=2, title='Hi')
        status = self.status()
        self.assertTrue(status['live'])
        self.assertEqual(status['viewers'], 2)
        self.assertEqual(status['title'], 'Hi')
        self.assertNotIn('stats', status)  # the streamer's numbers, not a guest's
        playlist = urlsplit(status['playlist'])
        self.assertEqual(playlist.path, '/_stream/live/u1/index.m3u8')
        ticket = parse_qs(playlist.query)['ticket'][0]
        self.assertTrue(self.ticket_ok(ticket))
        with self.app.app_context():
            data = live_streaming.read_viewer_ticket(ticket, OWNER, self.channel().ticket_version, self.app)
            self.assertEqual(data['c'], OWNER)

    def test_a_room_counts_only_its_own_viewers(self):
        alice = self.add_streamer('alice')
        self.go_live(OWNER, viewers=2)
        self.go_live(alice, viewers=5)
        self.assertEqual(self.status()['viewers'], 2)
        self.assertEqual(self.status(room='alice')['viewers'], 5)

    def test_a_stream_with_no_broadcast_yet_or_mediamtx_down_is_offline(self):
        self.paths[self.path(OWNER)] = dict(LIVE)
        self.assertFalse(self.status()['live'])
        self.add_broadcast(OWNER)
        self.assertTrue(self.status()['live'])
        self.mtx_up = False
        status = self.status()
        self.assertFalse(status['live'])
        self.assertFalse(status['server_up'])

    def test_private_room_needs_its_link_except_for_the_streamer_and_admins(self):
        self.add_streamer('alice')
        self.channel(OWNER, access='private')
        # Without its link, a private room answers as if there were none.
        self.assertEqual(self.client.get('/api/live-stream/status?room=owner').status_code, 404)
        self.assertEqual(self.client.get('/api/live-stream/vods?room=owner').status_code, 404)
        self.login()
        token = self.client.get('/api/live-stream/room/link?room=owner').get_json()['token']
        status = self.status()
        self.assertTrue(status['access'])
        self.assertTrue(status['private'])
        self.logout()
        self.assertTrue(self.status(t=token)['access'])
        self.assertEqual(self.client.get(f'/api/live-stream/vods?room=owner&t={token}').status_code, 200)
        self.assertEqual(self.client.get('/api/live-stream/status?room=owner&t=nope').status_code, 403)
        # Another streamer is a viewer here like anyone else.
        self.login_as('alice')
        self.assertEqual(self.client.get('/api/live-stream/status?room=owner').status_code, 404)
        self.assertEqual(self.client.get('/api/live-stream/room/link?room=owner').status_code, 404)
        self.assertFalse(self.status(room='alice')['private'])

    def test_require_login_to_browse_still_opens_a_public_room_by_its_address(self):
        # Like a direct link to a video: the room and a saved stream open, the lists don't.
        bid = self.add_vod()
        self.go_live(OWNER)
        self.require_login_to_browse()
        status = self.status()
        self.assertTrue(status['access'])
        self.assertTrue(status['live'])
        self.assertEqual(self.client.post('/api/live-stream/chat-ticket?room=owner', json={}).status_code, 200)
        self.assertEqual(self.client.get(f'/api/live-stream/vods/{bid}').status_code, 200)
        self.assertEqual(self.client.get('/api/live-stream/vods?room=owner').get_json()['vods'], [])
        self.assertEqual(self.client.get('/api/live-stream/vods').get_json()['vods'], [])
        # A private room still needs its link, and its link still lists its VODs.
        token = self.channel(OWNER, access='private').room_token
        self.assertEqual(self.client.get('/api/live-stream/status?room=owner').status_code, 404)
        self.assertEqual(self.client.get(f'/api/live-stream/vods/{bid}').status_code, 403)
        self.assertEqual(len(self.client.get(f'/api/live-stream/vods?room=owner&t={token}').get_json()['vods']), 1)
        # Signed in, the public room's list is there.
        self.channel(OWNER, access='public')
        self.add_user('viewer')
        self.login_as('viewer')
        self.assertTrue(self.status()['access'])
        self.assertEqual(len(self.client.get('/api/live-stream/vods?room=owner').get_json()['vods']), 1)

    def test_roles(self):
        self.add_streamer('alice')
        self.add_user('mod', permissions=['moderate_live_chat'])
        self.add_user('plain')
        self.assertIsNone(self.status()['role'])
        self.login_as('mod')
        status = self.status()
        self.assertEqual(status['role'], 'mod')
        self.assertTrue(status['can_moderate'])
        self.assertFalse(status['can_manage'])
        self.logout()
        self.login_as('plain')
        status = self.status()
        self.assertEqual(status['role'], 'user')
        self.assertFalse(status['can_moderate'])
        self.logout()
        self.login_as('alice')
        status = self.status(room='alice')
        self.assertEqual((status['role'], status['is_host'], status['can_manage']), ('host', True, True))
        self.assertFalse(status['is_admin'])
        self.assertIn('stats', status)
        status = self.status()
        self.assertEqual((status['role'], status['can_manage'], status['can_moderate']), ('user', False, False))
        self.logout()
        self.login()
        status = self.status()
        self.assertEqual((status['role'], status['is_admin']), ('host', True))
        status = self.status(room='alice')
        self.assertEqual((status['role'], status['is_host'], status['can_manage']), ('admin', False, True))

    def test_offline_room_settings_go_to_the_next_stream(self):
        self.login()
        r = self.client.put('/api/live-stream/room?room=owner', json={'save': False, 'title': 'Next up', 'game': 'Tetris'})
        self.assertEqual(r.status_code, 204)
        status = self.status()
        self.assertFalse(status['next']['save'])
        self.assertEqual(status['title'], 'Next up')
        self.assertEqual(status['game'], 'Tetris')
        self.assertEqual(status['game_info'], {'name': 'Tetris'})
        self.add_user('plain')
        self.logout()
        self.login_as('plain')
        self.assertEqual(self.client.put('/api/live-stream/room?room=owner', json={'save': True}).status_code, 403)

    def test_a_streamer_sets_their_own_room_only(self):
        alice = self.add_streamer('alice')
        self.login_as('alice')
        self.assertEqual(self.client.put('/api/live-stream/room?room=alice', json={'title': 'Mine'}).status_code, 204)
        self.assertEqual(self.client.put('/api/live-stream/room?room=owner', json={'title': 'Yours'}).status_code, 403)
        self.assertEqual(self.channel(alice).title, 'Mine')
        self.assertIsNone(self.channel(OWNER).title)
        self.logout()
        # Administrators run every room.
        self.login()
        self.assertEqual(self.client.put('/api/live-stream/room?room=alice', json={'title': 'Fixed'}).status_code, 204)
        self.assertEqual(self.channel(alice).title, 'Fixed')

    def test_live_room_settings_change_the_broadcast(self):
        from fireshare import db
        from fireshare.models import LiveBroadcast
        bid = self.add_broadcast(OWNER, save=True)
        self.login()
        self.client.put('/api/live-stream/room?room=owner', json={'save': False, 'title': 'Now'})
        with self.app.app_context():
            b = db.session.get(LiveBroadcast, bid)
            self.assertFalse(b.save)
            self.assertEqual(b.title, 'Now')
        # And the next stream starts with the title too.
        self.assertEqual(self.channel().title, 'Now')

    def test_live_room_settings_leave_another_rooms_broadcast_alone(self):
        from fireshare import db
        from fireshare.models import LiveBroadcast
        alice = self.add_streamer('alice')
        mine = self.add_broadcast(OWNER, title='Owner')
        hers = self.add_broadcast(alice, title='Alice')
        self.login_as('alice')
        self.client.put('/api/live-stream/room?room=alice', json={'title': 'Changed'})
        with self.app.app_context():
            self.assertEqual(db.session.get(LiveBroadcast, hers).title, 'Changed')
            self.assertEqual(db.session.get(LiveBroadcast, mine).title, 'Owner')

    def test_chat_tickets(self):
        from fireshare import live_streaming
        r = self.client.post('/api/live-stream/chat-ticket?room=owner', json={})
        self.assertEqual(r.status_code, 200)
        ident = live_streaming.read_chat_ticket(r.get_json()['ticket'], self.app)
        self.assertTrue(ident['read_only'])
        self.assertEqual((ident['role'], ident['ch']), ('guest', OWNER))

        r = self.client.post('/api/live-stream/chat-ticket?room=owner', json={'name': 'Night Owl'})
        ident = live_streaming.read_chat_ticket(r.get_json()['ticket'], self.app)
        self.assertEqual((ident['name'], ident['role'], ident['uid']), ('Night Owl', 'guest', None))
        self.assertTrue(ident['ip'])

        chat = '/api/live-stream/chat-ticket?room=owner'
        self.assertEqual(self.client.post(chat, json={'name': 'OWNER'}).status_code, 409)
        self.assertEqual(self.client.post(chat, json={'name': '<b>'}).status_code, 400)
        self.assertEqual(self.client.post(chat, json={'name': 'x' * 30}).status_code, 400)
        self.assertEqual(self.client.post('/api/live-stream/chat-ticket', json={'name': 'Owl'}).status_code, 404)

        self.login()
        r = self.client.post(chat, json={'name': 'ignored'})
        ident = live_streaming.read_chat_ticket(r.get_json()['ticket'], self.app)
        self.assertEqual((ident['name'], ident['role']), ('owner', 'host'))
        self.assertIsNone(live_streaming.read_chat_ticket(r.get_json()['ticket'] + 'x', self.app))

    def test_chat_tickets_name_their_room(self):
        from fireshare import live_streaming
        alice = self.add_streamer('alice')
        self.channel(alice, access='private')

        def ident(room, **q):
            query = ''.join(f'&{k}={v}' for k, v in q.items())
            r = self.client.post(f'/api/live-stream/chat-ticket?room={room}{query}', json={})
            self.assertEqual(r.status_code, 200)
            return live_streaming.read_chat_ticket(r.get_json()['ticket'], self.app)

        self.assertEqual(self.client.post('/api/live-stream/chat-ticket?room=alice', json={}).status_code, 404)
        self.assertEqual(ident('alice', t=self.channel(alice).room_token)['ch'], alice)
        self.login_as('alice')
        self.assertEqual((ident('alice')['ch'], ident('alice')['role']), (alice, 'host'))
        self.assertEqual((ident('owner')['ch'], ident('owner')['role']), (OWNER, 'user'))
        self.logout()
        self.login()
        self.assertEqual((ident('alice')['ch'], ident('alice')['role']), (alice, 'admin'))
        # A ticket with no room is no ticket.
        with self.app.app_context():
            for room in (None, 'owner', '1'):
                t = live_streaming.chat_ticket({'ch': room, 'uid': None, 'name': 'x', 'role': 'guest'})
                self.assertIsNone(live_streaming.read_chat_ticket(t, self.app))

    def test_the_game_picker_keeps_the_library_game(self):
        from fireshare import db
        from fireshare.models import GameMetadata, LiveBroadcast
        with self.app.app_context():
            g = GameMetadata(steamgriddb_id=4242, name='Tetris Effect', created_at=datetime.utcnow())
            db.session.add(g)
            db.session.commit()
            gid = g.id
        calls = []

        def ensure_game(sgid, name, release_date=None):
            calls.append((sgid, name))
            return GameMetadata.query.filter_by(steamgriddb_id=sgid).first(), 200, None, []
        self.login()
        with mock.patch('fireshare.api.game.ensure_game', ensure_game):
            r = self.client.put('/api/live-stream/room?room=owner', json={'game': 'Tetris Effect', 'game_id': '4242'})
        self.assertEqual(r.status_code, 204)
        self.assertEqual(calls, [(4242, 'Tetris Effect')])
        ch = self.channel()
        self.assertEqual((ch.game, ch.game_id), ('Tetris Effect', gid))
        info = self.status()['game_info']
        self.assertEqual((info['name'], info['id']), ('Tetris Effect', 4242))
        self.assertTrue(info['hero_url'].endswith('/4242/hero_1.webp'))

        # Live, the stream on now gets it as well.
        bid = self.go_live(OWNER)
        with mock.patch('fireshare.api.game.ensure_game', ensure_game):
            self.client.put('/api/live-stream/room?room=owner', json={'game': 'Tetris Effect', 'game_id': 4242})
        with self.app.app_context():
            self.assertEqual(db.session.get(LiveBroadcast, bid).game_id, gid)
        self.assertEqual(self.status()['game_info']['id'], 4242)

    def test_the_game_picker_keeps_the_name_when_the_game_cant_be_added(self):
        self.login()
        failing = mock.Mock(return_value=(None, 503, 'SteamGridDB API key not configured.', []))
        with mock.patch('fireshare.api.game.ensure_game', failing):
            self.client.put('/api/live-stream/room?room=owner', json={'game': 'Tetris', 'game_id': 77})
        ch = self.channel()
        self.assertEqual((ch.game, ch.game_id), ('Tetris', None))
        self.assertEqual(self.status()['game_info'], {'name': 'Tetris'})
        with mock.patch('fireshare.api.game.ensure_game', side_effect=RuntimeError('SteamGridDB is down')):
            r = self.client.put('/api/live-stream/room?room=owner', json={'game': 'Doom', 'game_id': 78})
        self.assertEqual(r.status_code, 204)
        self.assertEqual((self.channel().game, self.channel().game_id), ('Doom', None))
        # A bad id, or none, isn't looked up at all.
        with mock.patch('fireshare.api.game.ensure_game') as never:
            self.client.put('/api/live-stream/room?room=owner', json={'game': 'Quake', 'game_id': 'x'})
            self.client.put('/api/live-stream/room?room=owner', json={'game': 'Quake 2'})
            never.assert_not_called()
        self.assertEqual(self.channel().game, 'Quake 2')

    def test_guests_can_chat_is_the_rooms_choice_or_settings(self):
        self.set_live_config(guests_can_chat=False)
        self.assertFalse(self.status()['next']['guests_can_chat'])
        self.login()
        self.assertEqual(self.client.put('/api/live-stream/room?room=owner',
                                         json={'guests_can_chat': True}).status_code, 204)
        self.assertTrue(self.channel().guests_can_chat)
        self.assertTrue(self.status()['next']['guests_can_chat'])
        # Another room still follows Settings.
        self.add_streamer('alice')
        self.assertFalse(self.status(room='alice')['next']['guests_can_chat'])

    def test_guests_can_chat_changes_the_stream_on_now(self):
        from fireshare import db
        from fireshare.models import LiveBroadcast
        bid = self.go_live(OWNER, guests_can_chat=True)
        self.login()
        self.client.put('/api/live-stream/room?room=owner', json={'guests_can_chat': False})
        with self.app.app_context():
            self.assertFalse(db.session.get(LiveBroadcast, bid).guests_can_chat)
        self.assertFalse(self.status()['broadcast']['guests_can_chat'])
        self.assertFalse(self.channel().guests_can_chat)
        self.add_user('plain')
        self.logout()
        self.login_as('plain')
        self.assertEqual(self.client.put('/api/live-stream/room?room=owner',
                                         json={'guests_can_chat': True}).status_code, 403)


class RoomPrivacyTest(LiveTestCase):
    """Each room is public or private on its own, with its own link."""

    def setUp(self):
        super().setUp()
        self.alice = self.add_streamer('alice')
        self.channel(self.alice, access='private')

    def hls(self, uid, ticket):
        return self.hook(action='read', protocol='hls', path=self.path(uid), query=f'ticket={ticket}')

    def test_a_private_room_needs_its_link_and_other_rooms_dont_care(self):
        self.assertEqual(self.client.get('/api/live-stream/status?room=alice').status_code, 404)
        self.assertTrue(self.status()['access'])
        token = self.channel(self.alice).room_token
        status = self.status(room='alice', t=token)
        self.assertTrue(status['access'])
        self.assertNotIn('room_token', status)
        # The owner's room has a link of its own; alice's doesn't open it, nor it alice's.
        self.channel(OWNER, access='private')
        self.assertEqual(self.client.get(f'/api/live-stream/status?room=owner&t={token}').status_code, 403)
        self.assertEqual(self.client.get(
            f'/api/live-stream/status?room=alice&t={self.channel(OWNER).room_token}').status_code, 403)

    def test_a_new_link_retires_the_old_one_and_its_tickets(self):
        self.go_live(self.alice)
        old_token = self.channel(self.alice).room_token
        ticket = parse_qs(urlsplit(self.status(room='alice', t=old_token)['playlist']).query)['ticket'][0]
        self.assertEqual(self.hls(self.alice, ticket), 204)
        version = self.channel(self.alice).ticket_version
        self.login_as('alice')
        new_token = self.client.post('/api/live-stream/room/link?room=alice').get_json()['token']
        self.assertEqual(self.kicked_hls, [self.path(self.alice)])
        self.assertEqual(self.channel(self.alice).ticket_version, version + 1)
        self.logout()
        self.assertEqual(self.hls(self.alice, ticket), 401)
        self.assertEqual(self.client.get(f'/api/live-stream/status?room=alice&t={old_token}').status_code, 403)
        self.assertTrue(self.status(room='alice', t=new_token)['live'])

    def test_a_new_link_for_a_public_room_kicks_nobody(self):
        self.login()
        self.client.post('/api/live-stream/room/link?room=owner')
        self.assertEqual(self.kicked_hls, [])

    def test_changing_who_may_watch_revokes_that_rooms_viewers_only(self):
        mine, hers = self.ticket(OWNER), self.ticket(self.alice)
        self.login_as('alice')
        self.assertEqual(self.client.put('/api/live-stream/room?room=alice', json={'access': 'public'}).status_code, 204)
        self.assertEqual(self.kicked_hls, [self.path(self.alice)])
        self.assertFalse(self.ticket_ok(hers, self.alice))
        self.assertTrue(self.ticket_ok(mine, OWNER))
        self.logout()
        self.assertTrue(self.status(room='alice')['access'])
        # The same again changes nothing and kicks nobody.
        self.login_as('alice')
        self.client.put('/api/live-stream/room?room=alice', json={'access': 'public', 'title': 'x'})
        self.client.put('/api/live-stream/room?room=alice', json={'access': 'secret'})
        self.assertEqual(len(self.kicked_hls), 1)
        self.assertEqual(self.channel(self.alice).access, 'public')

    def test_a_viewer_ticket_for_one_room_doesnt_open_another(self):
        from fireshare import live_streaming
        mine = self.ticket(OWNER)
        self.assertEqual(self.hls(OWNER, mine), 204)
        self.assertEqual(self.hls(self.alice, mine), 401)
        self.assertFalse(self.ticket_ok(mine, self.alice))
        with self.app.app_context():
            ch = self.channel(self.alice)
            self.assertIsNone(live_streaming.read_viewer_ticket(mine, self.alice, ch.ticket_version, self.app))
        self.assertEqual(self.hls(self.alice, self.ticket(self.alice)), 204)


class StreamListTest(LiveTestCase):
    """/api/live-stream/streams: who is live, and the rooms that aren't."""

    def setUp(self):
        super().setUp()
        self.alice = self.add_streamer('alice')
        self.bob = self.add_streamer('bob')
        self.channel(self.bob, access='private', title='Secret')
        self.add_user('plain')

    def streams(self):
        r = self.client.get('/api/live-stream/streams')
        self.assertEqual(r.status_code, 200)
        return r.get_json()

    @staticmethod
    def names(rows):
        return [x['streamer']['username'] for x in rows]

    def test_live_and_offline_rooms(self):
        self.go_live(OWNER, viewers=1, title='Owner live')
        self.go_live(self.alice, viewers=3, title='Alice live')
        self.add_vod(uid=OWNER, ended_days_ago=1)
        data = self.streams()
        self.assertTrue(data['server_up'])
        self.assertEqual(self.names(data['live']), ['alice', 'owner'])  # most watched first
        self.assertEqual([x['viewers'] for x in data['live']], [3, 1])
        self.assertEqual(data['live'][0]['title'], 'Alice live')
        self.assertEqual(data['offline'], [])  # bob's room is private
        self.assertIsNone(data['me'])

        self.paths.clear()
        self.sessions.clear()
        offline = self.streams()['offline']
        self.assertEqual(sorted(self.names(offline)), ['alice', 'owner'])
        owner = next(x for x in offline if x['streamer']['username'] == 'owner')
        self.assertIsNotNone(owner['last_live'])

    def test_private_rooms_are_listed_to_their_streamer_and_admins_only(self):
        self.go_live(self.bob, viewers=1)
        self.assertNotIn('bob', self.names(self.streams()['live']))
        self.login_as('plain')
        self.assertNotIn('bob', self.names(self.streams()['live']))
        self.logout()
        self.login_as('alice')
        data = self.streams()
        self.assertNotIn('bob', self.names(data['live']))
        self.assertEqual(data['me']['username'], 'alice')
        self.logout()
        self.login_as('bob')
        live = self.streams()['live']
        self.assertEqual(self.names(live), ['bob'])
        self.assertTrue(live[0]['private'])
        self.logout()
        self.login()
        self.assertIn('bob', self.names(self.streams()['live']))

    def test_require_login_to_browse_hides_every_room_from_guests(self):
        self.go_live(OWNER)
        self.require_login_to_browse()
        data = self.streams()
        self.assertEqual((data['live'], data['offline']), ([], []))
        self.login_as('plain')
        data = self.streams()
        self.assertEqual(self.names(data['live']), ['owner'])
        self.assertEqual(self.names(data['offline']), ['alice'])

    def test_an_account_that_may_no_longer_stream_is_not_listed(self):
        self.set_permissions(self.alice, [])
        self.assertEqual(self.names(self.streams()['offline']), ['owner'])
        # Its room stays reachable by name, for the VODs it made.
        self.assertFalse(self.status(room='alice')['live'])

    def test_mediamtx_down(self):
        self.go_live(OWNER)
        self.mtx_up = False
        data = self.streams()
        self.assertFalse(data['server_up'])
        self.assertEqual(data['live'], [])

    def test_the_latest_vods_come_from_the_rooms_the_visitor_may_see(self):
        mine = self.add_vod(uid=OWNER)
        hers = self.add_vod(uid=self.alice)
        secret = self.add_vod(uid=self.bob)
        ids = lambda: {v['id'] for v in self.client.get('/api/live-stream/vods').get_json()['vods']}
        self.assertEqual(ids(), {mine, hers})
        self.login_as('bob')
        self.assertEqual(ids(), {mine, hers, secret})
        self.logout()
        listing = self.client.get('/api/live-stream/vods?room=alice').get_json()
        self.assertEqual([v['id'] for v in listing['vods']], [hers])
        self.assertEqual(self.client.get('/api/live-stream/vods?room=bob').status_code, 404)
        self.assertEqual(self.client.get('/api/live-stream/vods?room=nobody').status_code, 404)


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
        listing = self.client.get('/api/live-stream/vods?room=owner').get_json()
        self.assertEqual([v['id'] for v in listing['vods']], [bid])
        self.assertEqual(listing['processing'], 1)
        self.assertFalse(listing['vods'][0]['can_manage'])
        self.assertEqual(listing['vods'][0]['streamer']['username'], 'owner')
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

    def test_chat_and_cards_carry_profile_pictures(self):
        from fireshare import db
        from fireshare.models import LiveChatMessage, User
        bid = self.add_vod()
        with self.app.app_context():
            owner = User.query.filter_by(username='owner').first()
            owner.avatar_version = 7
            db.session.add(LiveChatMessage(broadcast_id=bid, offset_ms=1000, user_id=owner.id, name='owner', text='hi'))
            db.session.add(LiveChatMessage(broadcast_id=bid, offset_ms=2000, name='guest', role='guest', text='yo'))
            db.session.commit()
        chat = self.client.get(f'/api/live-stream/vods/{bid}/chat').get_json()
        self.assertEqual([m['avatar'] for m in chat], ['/api/users/owner/avatar?v=7', None])
        listing = self.client.get('/api/live-stream/vods?room=owner').get_json()
        self.assertEqual(listing['vods'][0]['streamer']['avatar_url'], '/api/users/owner/avatar?v=7')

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
        self.logout()
        self.login()
        self.assertEqual(self.client.put(f'/api/live-stream/vods/{bid}', json={'title': 'Renamed'}).get_json()['title'],
                         'Renamed')
        self.assertEqual(self.client.delete(f'/api/live-stream/vods/{bid}').status_code, 204)
        self.assertEqual(self.client.get(f'/api/live-stream/vods/{bid}').status_code, 404)
        from fireshare import live_streaming
        with self.app.app_context():
            self.assertFalse(live_streaming.vod_dir(bid).exists())

    def test_a_streamer_manages_their_own_vods_and_admins_all(self):
        alice = self.add_streamer('alice')
        self.add_streamer('bob')
        hers = self.add_vod(uid=alice)
        mine = self.add_vod(uid=OWNER)
        self.login_as('alice')
        self.assertTrue(self.client.get(f'/api/live-stream/vods/{hers}').get_json()['can_manage'])
        self.assertFalse(self.client.get(f'/api/live-stream/vods/{mine}').get_json()['can_manage'])
        listing = self.client.get('/api/live-stream/vods').get_json()['vods']
        self.assertEqual({v['id']: v['can_manage'] for v in listing}, {hers: True, mine: False})
        self.assertEqual(self.client.put(f'/api/live-stream/vods/{hers}', json={'title': 'Mine'}).status_code, 200)
        self.assertEqual(self.client.put(f'/api/live-stream/vods/{mine}', json={'title': 'x'}).status_code, 403)
        self.assertEqual(self.client.delete(f'/api/live-stream/vods/{mine}').status_code, 403)
        self.logout()
        self.login_as('bob')
        self.assertEqual(self.client.delete(f'/api/live-stream/vods/{hers}').status_code, 403)
        self.logout()
        self.login()
        self.assertTrue(self.client.get(f'/api/live-stream/vods/{hers}').get_json()['can_manage'])
        self.assertEqual(self.client.put(f'/api/live-stream/vods/{hers}', json={'title': 'Admin'}).status_code, 200)
        self.assertEqual(self.client.delete(f'/api/live-stream/vods/{hers}').status_code, 204)

    def test_a_vod_with_no_room_is_for_administrators_only(self):
        bid = self.add_vod(uid=None)
        self.assertEqual(self.client.get(f'/api/live-stream/vods/{bid}').status_code, 403)
        self.add_streamer('alice')
        self.login_as('alice')
        self.assertEqual(self.client.get(f'/api/live-stream/vods/{bid}').status_code, 403)
        self.assertEqual(self.client.delete(f'/api/live-stream/vods/{bid}').status_code, 403)
        self.logout()
        self.login()
        vod = self.client.get(f'/api/live-stream/vods/{bid}').get_json()
        self.assertTrue(vod['can_manage'])
        self.assertIsNone(vod['streamer'])

    def test_a_private_rooms_vods_need_its_link(self):
        alice = self.add_streamer('alice')
        token = self.channel(alice, access='private').room_token
        bid = self.add_vod(uid=alice)
        self.assertEqual(self.client.get(f'/api/live-stream/vods/{bid}').status_code, 403)
        self.assertEqual(self.client.get(f'/api/live-stream/vods/{bid}/video').status_code, 403)
        vod = self.client.get(f'/api/live-stream/vods/{bid}?t={token}').get_json()
        self.assertTrue(vod['private'])
        self.assertTrue(vod['video_url'].endswith(f'?t={token}'))
        r = self.client.get(vod['video_url'])
        self.assertEqual(r.data, b'vod-bytes')
        r.close()

    def test_the_game_of_a_vod_can_be_picked(self):
        from fireshare import db
        from fireshare.models import GameMetadata
        bid = self.add_vod()
        with self.app.app_context():
            db.session.add(GameMetadata(steamgriddb_id=99, name='Celeste', created_at=datetime.utcnow()))
            db.session.commit()
        self.login()
        found = lambda sgid, name, release_date=None: (
            GameMetadata.query.filter_by(steamgriddb_id=sgid).first(), 200, None, [])
        with mock.patch('fireshare.api.game.ensure_game', found):
            vod = self.client.put(f'/api/live-stream/vods/{bid}', json={'game': 'Celeste', 'game_id': 99}).get_json()
        self.assertEqual((vod['game'], vod['game_info']['id']), ('Celeste', 99))
        with mock.patch('fireshare.api.game.ensure_game', return_value=(None, 503, 'no key', [])):
            vod = self.client.put(f'/api/live-stream/vods/{bid}', json={'game': 'Other', 'game_id': 5}).get_json()
        self.assertEqual(vod['game_info'], {'name': 'Other'})

    def test_vods_are_never_scanned_into_the_library(self):
        """Recordings and VODs live under <processed>/streams, which the library scan
        never walks: a scan with both on disk adds nothing."""
        bid = self.add_vod()
        from fireshare import live_streaming
        from fireshare.cli import scan_videos
        from fireshare.models import Video
        with self.app.app_context():
            rec = live_streaming.rec_dir(live_streaming.path_for(OWNER))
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


class EmoteTest(LiveTestCase):
    """Chat's emotes: the list, and their images fetched from BetterTTV once."""

    ID = '5f1b0186cf6d2144653d2970'  # catJAM

    def setUp(self):
        super().setUp()
        from fireshare import live_emotes
        live_emotes._failed.clear()

    def fake_get(self, status=200, ctype='image/webp', body=b'RIFF....WEBP', length=None, drop=False):
        """A stand-in for requests.get: `length` overrides Content-Length, and
        `drop` loses the connection after the first chunk."""
        import requests
        fetched = []

        def get(url, **kwargs):
            fetched.append(url)
            headers = {'Content-Type': ctype, 'Content-Length': str(len(body) if length is None else length)}
            r = mock.MagicMock(status_code=status, headers=headers)

            def chunks(size):
                yield body[:4]
                if drop:
                    raise requests.exceptions.ChunkedEncodingError('connection lost')
                yield body[4:]
            r.iter_content.side_effect = chunks
            r.__enter__.return_value = r
            return r
        return fetched, get

    def test_list(self):
        r = self.client.get('/api/live-stream/emotes')
        self.assertEqual(r.status_code, 200)
        codes = {e['code']: e for e in r.get_json()}
        self.assertEqual(codes['catJAM'], {'code': 'catJAM', 'id': self.ID, 'animated': True})

    def test_image_fetched_once_and_kept(self):
        fetched, get = self.fake_get()
        with mock.patch('fireshare.live_emotes.requests.get', get):
            for _ in range(2):
                r = self.client.get(f'/api/live-stream/emotes/{self.ID}/2x')
                self.assertEqual(r.status_code, 200)
                self.assertEqual(r.mimetype, 'image/webp')
                self.assertEqual(r.data, b'RIFF....WEBP')
                r.close()
        self.assertEqual(fetched, [f'https://cdn.betterttv.net/emote/{self.ID}/2x.webp'])

    def test_production_hands_the_image_to_nginx(self):
        fetched, get = self.fake_get()
        self.app.config['ENVIRONMENT'] = 'production'
        with mock.patch('fireshare.live_emotes.requests.get', get):
            r = self.client.get(f'/api/live-stream/emotes/{self.ID}/2x')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.headers['X-Accel-Redirect'], f'/_internal/live-emotes/{self.ID}-2x.webp')
        self.assertEqual(r.data, b'')

    def test_only_listed_emotes_and_sizes(self):
        fetched, get = self.fake_get()
        with mock.patch('fireshare.live_emotes.requests.get', get):
            for url in ('/api/live-stream/emotes/0123456789abcdef01234567/1x',
                        f'/api/live-stream/emotes/{self.ID}/3x',
                        f'/api/live-stream/emotes/{self.ID}/..%2F1x'):
                self.assertEqual(self.client.get(url).status_code, 404, url)
        self.assertEqual(fetched, [])

    def test_download_fetches_every_missing_image(self):
        from fireshare import live_emotes
        self.assertEqual(self.client.post('/api/live-stream/emotes/download').status_code, 401)
        self.login()
        fetched, get = self.fake_get()
        # Already cached: not fetched again.
        with mock.patch('fireshare.live_emotes.requests.get', get):
            self.client.get(f'/api/live-stream/emotes/{self.ID}/1x')
        fetched.clear()
        threads = []
        real_thread = live_emotes.threading.Thread

        def thread(*args, **kwargs):
            t = real_thread(*args, **kwargs)
            threads.append(t)
            return t
        with mock.patch('fireshare.live_emotes.requests.get', get), \
                mock.patch.object(live_emotes.threading, 'Thread', thread):
            r = self.client.post('/api/live-stream/emotes/download')
            self.assertEqual(r.status_code, 200)
            for t in threads:
                t.join(10)
        total = len(live_emotes.EMOTES) * 2
        self.assertEqual(len(fetched), total - 1)
        state = self.client.get('/api/live-stream/emotes/cache').get_json()
        self.assertEqual(state, {'cached': total, 'total': total, 'running': False, 'failed': 0})

    def test_bad_answer_is_not_kept_and_not_retried_at_once(self):
        from fireshare import live_emotes
        url = f'/api/live-stream/emotes/{self.ID}/1x'
        for kwargs in ({'status': 404}, {'ctype': 'text/html'}, {'drop': True}, {'length': 999}):
            live_emotes._failed.clear()
            fetched, get = self.fake_get(**kwargs)
            with mock.patch('fireshare.live_emotes.requests.get', get):
                r = self.client.get(url)
                self.assertEqual(r.status_code, 502, kwargs)
                self.assertEqual(r.headers['Cache-Control'], 'public, max-age=60')
                # Remembered: the next viewer gets 502 at once, without a fetch.
                self.assertEqual(self.client.get(url).status_code, 502, kwargs)
            self.assertEqual(len(fetched), 1, kwargs)
            self.assertFalse(live_emotes.cached_path(self.ID, '1x', self.app).exists(), kwargs)
            self.assertEqual(list(live_emotes.cache_dir(self.app).glob('*.tmp')), [], kwargs)
        # Once RETRY_SECONDS have passed it's tried again.
        fetched, get = self.fake_get()
        with mock.patch('fireshare.live_emotes.requests.get', get), \
                mock.patch.object(live_emotes, 'RETRY_SECONDS', 0):
            self.assertEqual(self.client.get(url).status_code, 200)
        self.assertEqual(len(fetched), 1)

    def test_save_failure_leaves_nothing_behind(self):
        from fireshare import live_emotes
        _, get = self.fake_get()
        with mock.patch('fireshare.live_emotes.requests.get', get), \
                mock.patch('fireshare.live_emotes.os.replace', side_effect=OSError('disk full')):
            self.assertEqual(self.client.get(f'/api/live-stream/emotes/{self.ID}/1x').status_code, 502)
        self.assertEqual(list(live_emotes.cache_dir(self.app).glob('*')), [])

    def test_download_counts_failures_and_keeps_going(self):
        from fireshare import live_emotes
        self.login()
        first = live_emotes.EMOTES[0][1]
        # A failure remembered from a viewer's request is retried by the download.
        live_emotes._failed[(first, '1x')] = time.monotonic()
        _, good = self.fake_get()
        _, dropped = self.fake_get(drop=True)

        def get(url, **kwargs):
            if f'/{first}/' in url:
                return dropped(url, **kwargs)
            return good(url, **kwargs)
        threads = []
        real_thread = live_emotes.threading.Thread

        def thread(*args, **kwargs):
            t = real_thread(*args, **kwargs)
            threads.append(t)
            return t
        with mock.patch('fireshare.live_emotes.requests.get', get), \
                mock.patch.object(live_emotes.threading, 'Thread', thread):
            self.client.post('/api/live-stream/emotes/download')
            for t in threads:
                t.join(10)
        total = len(live_emotes.EMOTES) * 2
        state = self.client.get('/api/live-stream/emotes/cache').get_json()
        self.assertEqual(state, {'cached': total - 2, 'total': total, 'running': False, 'failed': 2})

    def test_download_survives_an_unexpected_error(self):
        from fireshare import live_emotes
        self.login()
        first = live_emotes.EMOTES[0][1]
        _, good = self.fake_get()

        def get(url, **kwargs):
            if f'/{first}/' in url:
                raise RuntimeError('unexpected')
            return good(url, **kwargs)
        threads = []
        real_thread = live_emotes.threading.Thread

        def thread(*args, **kwargs):
            t = real_thread(*args, **kwargs)
            threads.append(t)
            return t
        with mock.patch('fireshare.live_emotes.requests.get', get), \
                mock.patch.object(live_emotes.threading, 'Thread', thread):
            self.client.post('/api/live-stream/emotes/download')
            for t in threads:
                t.join(10)
        total = len(live_emotes.EMOTES) * 2
        state = self.client.get('/api/live-stream/emotes/cache').get_json()
        self.assertEqual(state, {'cached': total - 2, 'total': total, 'running': False, 'failed': 2})


class RecordingPathsTest(LiveTestCase):
    """Each room records under its own path; a broadcast takes only its own files."""

    def test_a_broadcast_takes_only_its_rooms_recordings(self):
        from fireshare import live_streaming
        from fireshare.models import LiveBroadcast
        alice = self.add_streamer('alice')
        start = datetime.utcnow() - timedelta(minutes=5)
        name = (start + timedelta(seconds=1)).strftime('%Y-%m-%d_%H-%M-%S-%f') + '+0000.mp4'
        with self.app.app_context():
            for uid in (OWNER, alice):
                folder = live_streaming.rec_dir(live_streaming.path_for(uid))
                folder.mkdir(parents=True, exist_ok=True)
                (folder / name).write_bytes(b'x')
            legacy = live_streaming.rec_dir(live_streaming.LEGACY_PATH)
            legacy.mkdir(parents=True, exist_ok=True)
            (legacy / name).write_bytes(b'x')
            mine = live_streaming.recording_segments(live_streaming.path_for(OWNER), start, datetime.utcnow())
            self.assertEqual([p.parent.name for p in mine], ['u1'])
            hers = live_streaming.recording_segments(live_streaming.path_for(alice), start, datetime.utcnow())
            self.assertEqual([p.parent.name for p in hers], [f'u{alice}'])
            b = LiveBroadcast(id='x' * 32, status='ready', started_at=start, user_id=None)
            self.assertEqual(live_streaming.broadcast_path(b), 'live/main')
            b.user_id = alice
            self.assertEqual(live_streaming.broadcast_path(b), f'live/u{alice}')
            self.assertEqual(live_streaming.uid_from_path(f'live/u{alice}'), alice)
            for bad in ('live/main', 'live/u0', 'live/u1/x', 'other/u1', None):
                self.assertIsNone(live_streaming.uid_from_path(bad), bad)


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'needs ffmpeg')
class FinalizeTest(LiveTestCase):
    def record(self, seconds=2, name=None, started=None, path=None):
        from fireshare import live_streaming
        with self.app.app_context():
            folder = live_streaming.rec_dir(path or live_streaming.path_for(OWNER))
        folder.mkdir(parents=True, exist_ok=True)
        # Named as MediaMTX names it (recordPath): when it started, with the offset.
        started = started or datetime.utcnow() - timedelta(seconds=30)
        path = folder / (name or started.strftime('%Y-%m-%d_%H-%M-%S-%f') + '+0000.mp4')
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i', f'testsrc=size=320x180:rate=30:d={seconds}',
                        '-f', 'lavfi', '-i', 'anullsrc=r=48000:cl=stereo', '-t', str(seconds),
                        '-c:v', 'libx264', '-preset', 'ultrafast', '-c:a', 'aac',
                        '-movflags', '+frag_keyframe+empty_moov', str(path)], check=True, capture_output=True)
        return path

    def broadcast(self, save=True, ended=None, uid=OWNER):
        from fireshare import db
        from fireshare.models import LiveBroadcast
        with self.app.app_context():
            start = datetime.utcnow() - timedelta(minutes=1)
            db.session.add(LiveBroadcast(id='f' * 32, status='processing', started_at=start, user_id=uid,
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

    def test_another_rooms_recording_is_left_to_it(self):
        alice = self.add_streamer('alice')
        from fireshare import db, live_streaming
        from fireshare.models import LiveBroadcast
        mine = self.record()
        hers = self.record(path=live_streaming.path_for(alice))
        bid = self.broadcast()
        with self.app.app_context(), mock.patch('fireshare.remote_storage.queue'):
            live_streaming.finalize(bid)
            self.assertEqual(db.session.get(LiveBroadcast, bid).status, 'ready')
        self.assertFalse(mine.exists())
        self.assertTrue(hers.exists())

    def test_a_vod_from_the_single_stream_days_is_made_from_its_old_path(self):
        from fireshare import db, live_streaming
        from fireshare.models import LiveBroadcast
        seg = self.record(path=live_streaming.LEGACY_PATH)
        bid = self.broadcast(uid=None)
        with self.app.app_context(), mock.patch('fireshare.remote_storage.queue'):
            live_streaming.finalize(bid)
            self.assertEqual(db.session.get(LiveBroadcast, bid).status, 'ready')
        self.assertFalse(seg.exists())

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
            folder = live_streaming.rec_dir(live_streaming.path_for(OWNER))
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
        self.closed = None

    async def send(self, data):
        self.sent.append(data)

    async def close(self, code=1000, reason=''):
        self.closed = (code, reason)


class ChatRulesTest(LiveTestCase):
    """The chat service's rules, called directly (no sockets)."""

    def setUp(self):
        super().setUp()
        from fireshare import live_service
        self.ls = live_service
        self.svc = live_service.LiveService(self.app)
        self.sent = []  # (room, payload)
        self.svc.broadcast = lambda uid, payload, only=None: self.sent.append((uid, payload))
        self.svc._notify_restricted = lambda uid, ip: None
        self.mod_uid = self.add_user('mod', permissions=['moderate_live_chat'])
        self.user_uid = self.add_user('plain')
        self.bid = self.add_broadcast(OWNER, bid='d' * 32, started_at=datetime.utcnow() - timedelta(seconds=30))
        self.ctx = self.app.app_context()
        self.ctx.push()
        self.addCleanup(self.ctx.pop)
        self.svc.room(OWNER).broadcast_id = self.bid

    @property
    def broadcasts(self):
        return [p for _, p in self.sent]

    def conn(self, role, name=None, uid=None, ip='10.0.0.9', read_only=False, ch=OWNER):
        return self.ls.Conn(_FakeWS(), {'ch': ch, 'uid': uid, 'name': name or role, 'role': role, 'ip': ip,
                                        'read_only': read_only})

    def say(self, conn, text):
        return self.svc.on_send(conn, text)

    def last_message(self, room=None):
        msgs = [p for uid, p in self.sent if p['type'] == 'msg' and (room is None or uid == room)]
        return msgs[-1]['message'] if msgs else None

    def second_room(self):
        """alice, live too, with broadcast 'a'*32."""
        alice = self.add_streamer('alice')
        bid = self.add_broadcast(alice, bid='a' * 32, started_at=datetime.utcnow() - timedelta(seconds=10))
        self.svc.room(alice).broadcast_id = bid
        return alice

    def test_messages_are_kept_with_their_offset(self):
        from fireshare.models import LiveChatMessage
        self.assertIsNone(self.say(self.conn('guest', 'Owl'), '  hello   there  '))
        m = LiveChatMessage.query.one()
        self.assertEqual(m.text, 'hello there')
        self.assertEqual(m.broadcast_id, self.bid)
        self.assertAlmostEqual(m.offset_ms, 30000, delta=2000)
        self.assertEqual(m.ip, '10.0.0.9')
        self.assertNotIn('ip', self.last_message())
        self.assertEqual(self.sent[-1][0], OWNER)

    def test_read_only_and_offline(self):
        self.assertEqual(self.say(self.conn('guest', read_only=True), 'hi')['code'], 'nickname')
        self.svc.rooms[OWNER].broadcast_id = None
        self.assertEqual(self.say(self.conn('user', uid=self.user_uid), 'hi')['code'], 'offline')
        # A room the service has never seen is offline too.
        self.assertEqual(self.say(self.conn('user', uid=self.user_uid, ch=77), 'hi')['code'], 'offline')

    def test_emoji_only_slow_mode_and_guests_spare_moderators(self):
        from fireshare import db
        from fireshare.models import LiveBroadcast
        b = db.session.get(LiveBroadcast, self.bid)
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

    def test_guests_can_chat_in_one_room_and_not_another(self):
        from fireshare import db
        from fireshare.models import LiveBroadcast
        alice = self.second_room()
        db.session.get(LiveBroadcast, self.bid).guests_can_chat = False
        db.session.commit()
        self.assertEqual(self.say(self.conn('guest', 'G'), 'hi')['code'], 'guests')
        self.assertIsNone(self.say(self.conn('guest', 'G', ch=alice), 'hi'))
        mod = self.conn('mod', 'M', uid=self.mod_uid)
        self.assertIsNone(self.svc.on_mod(mod, {'action': 'set', 'guests_can_chat': True}))
        self.assertIsNone(self.say(self.conn('guest', 'G'), 'hi again'))

    def test_emoji_check(self):
        for text in ('🔥', '👍🏽', '👨‍👩‍👧', '🇺🇸 ❤️', '⭐', '✅ ❌ 👎', 'catJAM', 'KEKW 🔥 D:', ':tf:'):
            self.assertTrue(self.ls.is_emoji_only(text), text)
        for text in ('hi', '🔥!', ':)', '', '1️⃣a', 'catjam', 'catJAM!', 'KEKW lol'):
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

    def test_a_ban_or_timeout_applies_in_every_room(self):
        alice = self.second_room()
        mod = self.conn('mod', 'M', uid=self.mod_uid)
        self.say(self.conn('guest', 'G', ip='10.1.1.1'), 'spam')
        self.assertIsNone(self.svc.on_mod(mod, {'action': 'ban', 'id': self.last_message()['id']}))
        self.assertEqual(self.say(self.conn('guest', 'G2', ip='10.1.1.1', ch=alice), 'hi')['you']['restriction']['kind'],
                         'ban')
        self.say(self.conn('user', 'U', uid=self.user_uid), 'spam')
        self.svc.on_mod(mod, {'action': 'timeout', 'id': self.last_message()['id'], 'seconds': 60})
        self.assertEqual(self.say(self.conn('user', 'U', uid=self.user_uid, ch=alice), 'hi')['you']['restriction']['kind'],
                         'timeout')
        # The room's own streamer is never held back in their room.
        self.assertIsNone(self.say(self.conn('host', 'alice', uid=alice, ch=alice), 'hello'))

    def test_moderation_in_one_room_cant_reach_a_message_in_another(self):
        from fireshare.models import LiveChatMessage
        alice = self.second_room()
        self.say(self.conn('user', 'U', uid=self.user_uid, ch=alice), 'in alice room')
        theirs = self.last_message(room=alice)['id']
        self.assertEqual(LiveChatMessage.query.get(theirs).broadcast_id, 'a' * 32)
        mod_here = self.conn('mod', 'M', uid=self.mod_uid)
        for action in ('delete', 'timeout', 'ban'):
            self.assertEqual(self.svc.on_mod(mod_here, {'action': action, 'id': theirs})['code'], 'target')
        self.assertFalse(LiveChatMessage.query.get(theirs).deleted)
        # The owner is an administrator, but in their own room: still not that message.
        host = self.conn('host', 'owner', uid=OWNER)
        self.assertEqual(self.svc.on_mod(host, {'action': 'delete', 'id': theirs})['code'], 'target')
        # Clearing a room clears only its own.
        self.say(self.conn('guest', 'G'), 'in owner room')
        self.svc.on_mod(host, {'action': 'clear'})
        self.assertFalse(LiveChatMessage.query.get(theirs).deleted)
        self.assertEqual([uid for uid, p in self.sent if p['type'] == 'cleared'], [OWNER])
        # From alice's room, it can.
        mod_there = self.conn('mod', 'M', uid=self.mod_uid, ch=alice)
        self.assertIsNone(self.svc.on_mod(mod_there, {'action': 'delete', 'id': theirs}))
        self.assertEqual(self.sent[-1], (alice, {'type': 'deleted', 'ids': [theirs]}))

    def test_a_streamer_deletes_a_moderators_message_but_only_an_admin_bans_one(self):
        from fireshare.models import LiveChatMessage, LiveChatRestriction as R
        alice = self.second_room()
        self.say(self.conn('mod', 'M', uid=self.mod_uid, ch=alice), 'mod in alice room')
        msg = self.last_message(room=alice)['id']
        host = self.conn('host', 'alice', uid=alice, ch=alice)
        for action in ('timeout', 'ban'):
            self.assertEqual(self.svc.on_mod(host, {'action': action, 'id': msg, 'seconds': 60})['code'], 'rank')
        self.assertIsNone(self.svc.on_mod(host, {'action': 'delete', 'id': msg}))
        self.assertTrue(LiveChatMessage.query.get(msg).deleted)
        self.say(self.conn('mod', 'M', uid=self.mod_uid), 'mod in owner room')
        theirs = self.last_message(room=OWNER)['id']
        admin_host = self.conn('host', 'owner', uid=OWNER)
        self.assertIsNone(self.svc.on_mod(admin_host, {'action': 'timeout', 'id': theirs, 'seconds': 60}))
        self.assertEqual(R.query.filter_by(user_id=self.mod_uid).count(), 1)

    def test_only_an_admin_bans_who_moderates_rooms_in_hearth(self):
        """It would hold in the rooms too. In live chat they are anyone else."""
        from fireshare import db
        from fireshare.models import LiveChatMessage, User
        db.session.get(User, self.user_uid).permissions = '["moderate_rooms", "use_rooms"]'
        db.session.commit()
        alice = self.second_room()
        them = self.conn('user', 'U', uid=self.user_uid, ch=alice)
        self.say(them, 'hi')
        msg = self.last_message(room=alice)['id']
        self.assertEqual(self.svc.on_mod(them, {'action': 'clear'})['code'], 'forbidden')
        for who in (self.conn('host', 'alice', uid=alice, ch=alice), self.conn('mod', 'M', uid=self.mod_uid, ch=alice)):
            self.assertEqual(self.svc.on_mod(who, {'action': 'ban', 'id': msg})['code'], 'rank')
        self.assertIsNone(self.svc.on_mod(self.conn('admin', 'owner', uid=OWNER, ch=alice), {'action': 'ban', 'id': msg}))

    def test_a_streamer_lifts_only_the_restrictions_they_made(self):
        from fireshare import db
        from fireshare.models import LiveChatRestriction as R
        alice = self.second_room()
        hers = R(kind='ban', user_id=self.user_uid, created_by=alice)
        admins = R(kind='ban', ip='10.9.9.9', name='G', created_by=OWNER)
        db.session.add_all([hers, admins])
        db.session.commit()
        host = self.conn('host', 'alice', uid=alice, ch=alice)
        self.assertEqual(self.svc.on_mod(host, {'action': 'unban', 'restriction': admins.id})['code'], 'rank')
        self.assertIsNone(self.svc.on_mod(host, {'action': 'unban', 'restriction': hers.id}))
        self.assertEqual([r.id for r in R.query.all()], [admins.id])

    def test_a_streamer_moderates_their_own_room_but_not_anothers(self):
        alice = self.second_room()
        self.say(self.conn('user', 'U', uid=self.user_uid, ch=alice), 'hi')
        msg = self.last_message()['id']
        # Connected to the owner's room as a plain user, her role is refreshed as such.
        elsewhere = self.conn('host', 'alice', uid=alice)
        self.assertEqual(self.svc.on_mod(elsewhere, {'action': 'clear'})['code'], 'forbidden')
        self.assertEqual(elsewhere.role, 'user')
        home = self.conn('host', 'alice', uid=alice, ch=alice)
        self.assertIsNone(self.svc.on_mod(home, {'action': 'delete', 'id': msg}))

    def test_moderators_cannot_touch_their_equals_or_betters(self):
        mod = self.conn('mod', 'M', uid=self.mod_uid)
        host = self.conn('host', 'owner', uid=OWNER)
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
        uid, payload = [x for x in self.sent if x[1]['type'] == 'room'][-1]
        self.assertEqual(uid, OWNER)
        self.assertEqual((payload['room']['slow_mode'], payload['room']['emoji_only']), (10, True))
        self.assertEqual(self.svc.on_mod(mod, {'action': 'set', 'slow_mode': 7})['code'], 'value')

    def test_clear(self):
        from fireshare.models import LiveChatMessage
        mod = self.conn('mod', 'M', uid=self.mod_uid)
        self.say(self.conn('guest', 'G'), 'a')
        self.say(self.conn('guest', 'H', ip='10.0.0.2'), 'b')
        self.svc.on_mod(mod, {'action': 'clear'})
        self.assertEqual(LiveChatMessage.query.filter_by(deleted=False).count(), 0)

    def test_offline_room_state_follows_the_rooms_guest_choice(self):
        self.svc.rooms[OWNER].broadcast_id = None
        conf = {'chat_enabled': True, 'emoji_only': False, 'slow_mode': 0, 'guests_can_chat': True}
        self.assertTrue(self.svc.room_state(self.svc.rooms[OWNER], conf=conf)['guests_can_chat'])
        from fireshare import db, live_streaming
        live_streaming.channel_of(OWNER).guests_can_chat = False
        db.session.commit()
        self.assertFalse(self.svc.room_state(self.svc.rooms[OWNER], conf=conf)['guests_can_chat'])

    def test_access_changes_close_that_rooms_chat_only(self):
        import asyncio
        from fireshare import live_streaming
        alice = self.second_room()
        here = self.conn('guest', 'G')
        there = self.conn('guest', 'G', ch=alice)
        host_there = self.conn('host', 'alice', uid=alice, ch=alice)
        self.svc.conns = {here, there, host_there}

        async def go():
            self.svc._check_gate()
            live_streaming.revoke_viewers(live_streaming.channel_of(alice))
            self.svc._check_gate()
            await asyncio.sleep(0)
        asyncio.run(go())
        self.assertIsNone(here.ws.closed)
        self.assertEqual(there.ws.closed[0], 4403)
        self.assertIsNone(host_there.ws.closed)


class StreamWatchTest(LiveTestCase):
    """The service opening and closing broadcasts as streams come and go."""

    def service(self):
        from fireshare import live_service
        svc = live_service.LiveService(self.app)
        self.sent = []
        svc.broadcast = lambda uid, payload, only=None: self.sent.append((uid, payload))
        self.finalized = []
        svc.finalizer = mock.Mock(submit=lambda fn, bid, path: self.finalized.append(bid))
        return svc

    def test_a_stream_opens_a_broadcast_and_closes_it_after_the_grace(self):
        from fireshare import live_service
        from fireshare.models import LiveBroadcast
        svc = self.service()
        self.channel(OWNER, title='Tonight')
        self.set_live_config(save_vods=False)
        self.paths['live/u1'] = dict(LIVE)
        self.watchers(OWNER, 2)
        with self.app.app_context():
            svc.tick()
            b = LiveBroadcast.query.one()
            self.assertEqual((b.status, b.title, b.save, b.views, b.peak_viewers, b.user_id),
                             ('live', 'Tonight', False, 2, 2, OWNER))
            svc.tick()
            self.assertEqual(LiveBroadcast.query.one().views, 2)
            self.paths['live/u1']['ready'] = False
            svc.tick()
            self.assertEqual(LiveBroadcast.query.one().status, 'live')
            svc.rooms[OWNER].gone_since -= live_service.END_GRACE_SECONDS + 1
            svc.tick()
            self.assertEqual(LiveBroadcast.query.one().status, 'processing')
            self.assertEqual(self.finalized, [b.id])
            # Nothing going on there any more: the service lets the room go.
            self.assertNotIn(OWNER, svc.rooms)

    def test_the_streamers_choices_for_the_next_stream(self):
        from fireshare import live_streaming
        from fireshare.models import GameMetadata, LiveBroadcast
        from fireshare import db
        with self.app.app_context():
            g = GameMetadata(steamgriddb_id=5, name='Hades', created_at=datetime.utcnow())
            db.session.add(g)
            db.session.commit()
            gid = g.id
        self.channel(OWNER, save_next=False, game='Hades', game_id=gid, guests_can_chat=False)
        svc = self.service()
        self.paths['live/u1'] = dict(LIVE)
        with self.app.app_context():
            svc.tick()
            b = LiveBroadcast.query.one()
            self.assertFalse(b.save)
            self.assertEqual((b.game, b.game_id), ('Hades', gid))
            self.assertFalse(b.guests_can_chat)
            # The save choice is used once; the rest stay for the next stream.
            ch = live_streaming.channel_of(OWNER)
            self.assertIsNone(live_streaming.save_next(ch))
            self.assertEqual((ch.game, ch.guests_can_chat), ('Hades', False))

    def test_two_rooms_live_at_once(self):
        from fireshare import live_service, live_streaming
        from fireshare.models import LiveBroadcast
        alice = self.add_streamer('alice')
        self.channel(alice, title='Alice')
        svc = self.service()
        self.paths['live/u1'] = dict(LIVE)
        self.paths[self.path(alice)] = dict(LIVE)
        self.watchers(OWNER, 2)
        self.watchers(alice, 3)
        with self.app.app_context():
            svc.tick()
            rows = {b.user_id: b for b in LiveBroadcast.query.all()}
            self.assertEqual(set(rows), {OWNER, alice})
            self.assertEqual(rows[alice].title, 'Alice')
            self.assertEqual(svc.rooms[OWNER].broadcast_id, rows[OWNER].id)
            self.assertEqual(svc.rooms[alice].broadcast_id, rows[alice].id)
            self.assertEqual((rows[OWNER].peak_viewers, rows[alice].peak_viewers), (2, 3))
            self.assertEqual((svc.rooms[OWNER].viewers, svc.rooms[alice].viewers), (2, 3))
            now = live_streaming.read_now(app=self.app)
            self.assertEqual((now['viewers'], now['rooms']), (5, {'1': 2, str(alice): 3}))
            counts = {uid: p for uid, p in self.sent if p['type'] == 'viewers'}
            self.assertEqual((counts[OWNER]['viewers'], counts[alice]['viewers']), (2, 3))
            rooms = {uid: p['room']['broadcast_id'] for uid, p in self.sent if p['type'] == 'room'}
            self.assertEqual(rooms, {OWNER: rows[OWNER].id, alice: rows[alice].id})

            # Alice stops; the owner carries on.
            del self.paths[self.path(alice)]
            self.sessions = [s for s in self.sessions if s['path'] == 'live/u1']
            svc.tick()
            svc.rooms[alice].gone_since -= live_service.END_GRACE_SECONDS + 1
            svc.tick()
            self.assertEqual(self.finalized, [rows[alice].id])
            self.assertEqual(LiveBroadcast.query.get(rows[OWNER].id).status, 'live')
            self.assertEqual(LiveBroadcast.query.get(rows[alice].id).status, 'processing')
            self.assertEqual(live_streaming.read_now(app=self.app)['rooms'], {'1': 2})

    def test_a_stream_whose_account_may_no_longer_stream_is_stopped_once(self):
        alice = self.add_streamer('alice')
        svc = self.service()
        self.paths[self.path(alice)] = dict(LIVE)
        # A fresh app context (and session) each tick, as the service runs.
        with self.app.app_context():
            svc.tick()
        self.assertEqual(self.kicked_publishers, [])
        self.set_permissions(alice, [])
        for _ in range(2):
            with self.app.app_context():
                svc.tick()
        self.assertEqual(self.kicked_publishers, [self.path(alice)])

    def test_a_stream_on_a_path_with_no_channel_is_stopped(self):
        svc = self.service()
        self.paths['live/u55'] = dict(LIVE)
        with self.app.app_context():
            svc.tick()
            self.assertEqual(self.kicked_publishers, ['live/u55'])


class ReviewFixesTest(LiveTestCase):
    """Access changes, who may lift what, and the rest of the review's fixes."""

    def test_making_the_room_private_stops_tickets_handed_out_while_public(self):
        ticket = self.ticket()
        self.assertTrue(self.ticket_ok(ticket))
        self.login()
        self.assertEqual(self.client.put('/api/live-stream/room?room=owner', json={'access': 'private'}).status_code, 204)
        self.assertEqual(self.kicked_hls, ['live/u1'])
        self.assertFalse(self.ticket_ok(ticket))
        # A save that leaves who may watch as it was keeps tickets working.
        ticket = self.ticket()
        self.client.put('/api/live-stream/room?room=owner', json={'access': 'private', 'title': 'x'})
        self.assertEqual(len(self.kicked_hls), 1)
        self.assertTrue(self.ticket_ok(ticket))

    def test_require_login_to_browse_leaves_rooms_tickets_alone(self):
        # Public rooms open by address either way, so turning it on lets no viewer go.
        alice = self.add_streamer('alice')
        mine, hers = self.ticket(OWNER), self.ticket(alice)
        self.login()
        config = self.client.get('/api/admin/config').get_json()
        config['app_config']['require_login_to_browse'] = True
        self.assertEqual(self.client.put('/api/admin/config', json={'config': config}).status_code, 200)
        self.assertEqual(self.kicked_hls, [])
        self.assertTrue(self.ticket_ok(mine) and self.ticket_ok(hers, alice))

    def test_a_settings_save_keeps_the_title_set_from_the_room(self):
        self.login()
        config = self.client.get('/api/admin/config').get_json()  # loaded before the change
        self.assertEqual(self.client.put('/api/live-stream/room?room=owner', json={'title': 'Ranked night'}).status_code, 204)
        self.assertEqual(self.client.put('/api/admin/config', json={'config': config}).status_code, 200)
        self.assertEqual(self.status()['title'], 'Ranked night')

    def test_the_streamer_gets_the_private_link_to_share(self):
        token = self.channel(OWNER, access='private').room_token
        self.login()
        self.assertEqual(self.client.get('/api/live-stream/room/link?room=owner').get_json()['token'], token)
        self.assertEqual(self.status()['room_token'], token)
        bid = self.add_vod()
        self.assertEqual(self.client.get(f'/api/live-stream/vods/{bid}').get_json()['room_token'], token)
        self.logout()
        self.assertNotIn('room_token', self.status(t=token))
        self.assertNotIn('room_token', self.client.get(f'/api/live-stream/vods/{bid}?t={token}').get_json())

    def test_a_vod_still_being_made_cant_be_deleted(self):
        bid = self.add_vod(status='processing')
        self.login()
        self.assertEqual(self.client.delete(f'/api/live-stream/vods/{bid}').status_code, 409)

    def test_a_live_broadcast_isnt_a_vod(self):
        bid = self.go_live(OWNER)
        self.login()
        self.assertEqual(self.client.get(f'/api/live-stream/vods/{bid}').status_code, 404)
        self.assertEqual(self.client.delete(f'/api/live-stream/vods/{bid}').status_code, 404)

    def test_a_guest_cant_take_an_accounts_display_name(self):
        from fireshare import db
        from fireshare.models import User
        uid = self.add_user('streamer2')
        with self.app.app_context():
            db.session.get(User, uid).display_name = 'Shane'
            db.session.commit()
        r = self.client.post('/api/live-stream/chat-ticket?room=owner', json={'name': 'shane'})
        self.assertEqual(r.status_code, 409)

    def test_who_may_lift_a_restriction(self):
        from fireshare import db
        from fireshare.models import LiveChatRestriction as R
        mod = self.add_user('mod', permissions=['moderate_live_chat'])
        mod2 = self.add_user('mod2', permissions=['moderate_live_chat'])
        plain = self.add_user('plain')
        alice = self.add_streamer('alice')
        with self.app.app_context():
            rows = [R(kind='timeout', user_id=u, until=datetime.utcnow() + timedelta(hours=1))
                    for u in (mod, mod2, plain, alice)]
            db.session.add_all(rows)
            db.session.commit()
            own, other_mod, user, streamer = (r.id for r in rows)
        self.login_as('plain')
        self.assertEqual(self.client.get('/api/restrictions').get_json(), [])
        self.assertEqual(self.client.delete(f'/api/restrictions/{user}').status_code, 403)
        self.logout()
        self.login_as('mod')
        self.assertEqual(self.client.delete(f'/api/restrictions/{own}').status_code, 403)
        self.assertEqual(self.client.delete(f'/api/restrictions/{other_mod}').status_code, 403)
        self.assertEqual(self.client.delete(f'/api/restrictions/{user}').status_code, 204)
        self.logout()
        # A streamer moderates their own room. Timeouts hold in every room, so they
        # see every one but lift only those they made, not a moderator's or an
        # administrator's from another room.
        with self.app.app_context():
            hers = R(kind='ban', user_id=plain, created_by=alice)
            admins = R(kind='ban', user_id=mod2, created_by=OWNER)
            db.session.add_all([hers, admins])
            db.session.commit()
            hers, admins = hers.id, admins.id
        self.login_as('alice')
        listed = {r['id']: r['can_lift'] for r in self.client.get('/api/restrictions').get_json()}
        self.assertEqual((listed[hers], listed[admins], listed[other_mod]), (True, False, False))
        self.assertEqual(self.client.delete(f'/api/restrictions/{streamer}').status_code, 403)
        self.assertEqual(self.client.delete(f'/api/restrictions/{admins}').status_code, 403)
        self.assertEqual(self.client.delete(f'/api/restrictions/{other_mod}').status_code, 403)
        self.assertEqual(self.client.delete(f'/api/restrictions/{hers}').status_code, 204)
        self.logout()
        self.login()
        self.assertEqual(self.client.delete(f'/api/restrictions/{own}').status_code, 204)

    def test_a_reconnect_within_the_grace_is_taken_off_chat_offsets(self):
        from fireshare import live_service
        from fireshare.models import LiveBroadcast
        svc = live_service.LiveService(self.app)
        svc.broadcast = lambda uid, payload, only=None: None
        self.paths['live/u1'] = dict(LIVE)
        with self.app.app_context():
            svc.tick()
            room = svc.rooms[OWNER]
            self.paths['live/u1']['ready'] = False
            svc.tick()
            gone_at = room.gone_at
            self.assertIsNotNone(gone_at)
            room.gone_since -= 12  # gone 12 s, then back
            self.paths['live/u1']['ready'] = True
            svc.tick()
            b = LiveBroadcast.query.one()
            self.assertEqual(b.status, 'live')
            self.assertAlmostEqual(b.gap_ms, 12000, delta=500)
            b.started_at = datetime.utcnow() - timedelta(seconds=60)
            self.assertAlmostEqual(svc.offset_ms(room, b), 48000, delta=1000)
            # Ended: the end is when it went, not when the grace ran out.
            self.paths['live/u1']['ready'] = False
            svc.finalizer = mock.Mock()
            svc.tick()
            went = room.gone_at
            room.gone_since -= live_service.END_GRACE_SECONDS + 1
            svc.tick()
            self.assertEqual(LiveBroadcast.query.one().ended_at, went)

    def test_a_moderator_whose_permission_goes_stops_moderating(self):
        from fireshare import db, live_service
        from fireshare.models import User
        uid = self.add_user('mod', permissions=['moderate_live_chat'])
        svc = live_service.LiveService(self.app)
        svc.broadcast = lambda uid, payload, only=None: None
        bid = self.add_broadcast(OWNER, bid='e' * 32)
        with self.app.app_context():
            svc.room(OWNER).broadcast_id = bid
            conn = live_service.Conn(_FakeWS(), {'ch': OWNER, 'uid': uid, 'name': 'mod', 'role': 'mod'})
            self.assertIsNone(svc.on_mod(conn, {'action': 'set', 'emoji_only': True}))
            db.session.get(User, uid).permissions = json.dumps([])
            db.session.commit()
            reply = svc.on_mod(conn, {'action': 'set', 'emoji_only': False})
            self.assertEqual(reply['code'], 'forbidden')
            self.assertEqual(conn.role, 'user')


class UpgradeTest(LiveTestCase):
    """What the single-streamer version left carries over to the rooms."""

    def fresh_channel(self, uid):
        from fireshare import db, live_streaming
        from fireshare.models import LiveChannel, User
        with self.app.app_context():
            LiveChannel.query.filter_by(user_id=uid).delete()
            db.session.commit()
            ch = live_streaming.ensure_channel(db.session.get(User, uid))
            return ch.access, ch.title, ch.game

    def test_new_rooms_start_private_when_the_old_room_was(self):
        self.set_live_config(access='private', title='Late night ranked', game='Tetris')
        alice = self.add_user('alice', permissions=['live_stream'])
        self.assertEqual(self.fresh_channel(alice), ('private', None, None))
        # The old room's streamer (the first administrator) keeps its title and game.
        self.assertEqual(self.fresh_channel(OWNER), ('private', 'Late night ranked', 'Tetris'))
        # The streamer it named, when it named one.
        self.set_live_config(streamer='ALICE')
        self.assertEqual(self.fresh_channel(alice), ('private', 'Late night ranked', 'Tetris'))
        self.assertEqual(self.fresh_channel(OWNER), ('private', None, None))

    def test_live_stream_access_still_makes_new_rooms_private(self):
        self.assertEqual(self.fresh_channel(OWNER)[0], 'public')
        with mock.patch.dict(os.environ, {'LIVE_STREAM_ACCESS': 'private'}):
            self.assertEqual(self.fresh_channel(OWNER)[0], 'private')

    def test_the_migration_gives_old_streams_their_streamer(self):
        import sqlalchemy as sa
        from importlib import util as iutil
        spec = iutil.spec_from_file_location('mig', Path(__file__).resolve().parents[3] / 'migrations' / 'versions'
                                             / 'e6z7a8b9c0d1_add_live_channels.py')
        mig = iutil.module_from_spec(spec)
        spec.loader.exec_module(mig)
        alice = self.add_user('alice')
        engine = sa.create_engine('sqlite://')
        with engine.begin() as conn:
            conn.execute(sa.text('CREATE TABLE "user" (id INTEGER PRIMARY KEY, username TEXT, admin BOOLEAN)'))
            conn.execute(sa.text('INSERT INTO "user" VALUES (1, \'owner\', 1), (:a, \'alice\', 0)'), {'a': alice})
            with self.app.app_context():
                self.assertEqual(mig._legacy_streamer(conn), OWNER)
                self.set_live_config(streamer='Alice')
                self.assertEqual(mig._legacy_streamer(conn), alice)
                with mock.patch.dict(os.environ, {'LIVE_STREAMER': 'owner'}):
                    self.assertEqual(mig._legacy_streamer(conn), OWNER)

    def test_missing_and_closed_rooms_answer_alike(self):
        alice = self.add_streamer('alice')
        self.channel(alice, access='private')
        code = lambda room, q='': self.client.get(f'/api/live-stream/status?room={room}{q}').status_code
        # No link: a private room looks like no room at all.
        self.assertEqual((code('alice'), code('nobody')), (404, 404))
        self.assertEqual(self.client.get('/api/live-stream/vods?room=alice').status_code, 404)
        # A link that doesn't open it: private, whether or not it is there.
        self.assertEqual((code('alice', '&t=nope'), code('nobody', '&t=nope')), (403, 403))
        # Behind "Require login to browse" too: the public room opens, and the
        # private one still looks like no room at all.
        self.require_login_to_browse()
        self.assertEqual((code('owner'), code('nobody'), code('alice')), (200, 404, 404))


class GamePermissionTest(LiveTestCase):
    def test_a_streamer_who_cant_add_games_links_only_ones_already_there(self):
        from fireshare import db
        from fireshare.models import GameMetadata
        with self.app.app_context():
            g = GameMetadata(steamgriddb_id=4242, name='Tetris Effect', created_at=datetime.utcnow())
            db.session.add(g)
            db.session.commit()
            gid = g.id
        alice = self.add_streamer('alice')
        self.login_as('alice')
        adder = mock.Mock(return_value=(None, 500, 'should not be asked', []))
        with mock.patch('fireshare.api.game.ensure_game', adder):
            self.client.put('/api/live-stream/room?room=alice', json={'game': 'Rude name', 'game_id': 999})
            self.assertEqual((self.channel(alice).game, self.channel(alice).game_id), ('Rude name', None))
            self.client.put('/api/live-stream/room?room=alice', json={'game': 'Tetris Effect', 'game_id': 4242})
            self.assertEqual(self.channel(alice).game_id, gid)
        adder.assert_not_called()
        with self.app.app_context():
            self.assertEqual(GameMetadata.query.count(), 1)
        # With a permission that adds games elsewhere, the picker adds it too.
        self.set_permissions(alice, ['live_stream', 'upload'])
        with mock.patch('fireshare.api.game.ensure_game', adder):
            self.client.put('/api/live-stream/room?room=alice', json={'game': 'Doom', 'game_id': 78})
        adder.assert_called_once_with(78, 'Doom')


    def test_a_typed_name_matching_a_library_game_brings_its_art(self):
        from fireshare import db
        from fireshare.models import GameMetadata
        with self.app.app_context():
            g = GameMetadata(steamgriddb_id=5151, name='Arc Raiders', created_at=datetime.utcnow())
            twin_a = GameMetadata(steamgriddb_id=6161, name='Twin', created_at=datetime.utcnow())
            twin_b = GameMetadata(steamgriddb_id=6262, name='twin', created_at=datetime.utcnow())
            db.session.add_all([g, twin_a, twin_b])
            db.session.commit()
            gid = g.id
        self.login()
        adder = mock.Mock(return_value=(None, 500, 'should not be asked', []))
        with mock.patch('fireshare.api.game.ensure_game', adder):
            self.client.put('/api/live-stream/room?room=owner', json={'game': 'arc raiders', 'game_id': None})
            self.assertEqual(self.channel(OWNER).game_id, gid)
            self.assertEqual(self.status()['game_info']['id'], 5151)
            self.assertEqual(self.channel(OWNER).game, 'Arc Raiders')
            # Two games share the name: neither is guessed.
            self.client.put('/api/live-stream/room?room=owner', json={'game': 'TWIN'})
            self.assertIsNone(self.channel(OWNER).game_id)
        adder.assert_not_called()
        # SteamGridDB can't be reached: a library game of the same name still has art.
        with mock.patch('fireshare.api.game.ensure_game', adder):
            self.client.put('/api/live-stream/room?room=owner', json={'game': 'Arc Raiders', 'game_id': 999})
        self.assertEqual(self.channel(OWNER).game_id, gid)

    def test_the_game_says_whether_it_has_a_page_to_open(self):
        from fireshare import db
        from fireshare.models import GameMetadata
        with self.app.app_context():
            streamed = GameMetadata(steamgriddb_id=7171, name='Only Streamed', created_at=datetime.utcnow())
            custom = GameMetadata(steamgriddb_id=1000000007, name='Hand Made', is_custom=True,
                                  created_at=datetime.utcnow())
            db.session.add_all([streamed, custom])
            db.session.commit()
            streamed_id, custom_id = streamed.id, custom.id
        # Picked only for streaming: no clips, so the Games list has no page for it.
        self.channel(OWNER, game='Only Streamed', game_id=streamed_id)
        self.login()
        self.assertFalse(self.status()['game_info']['listed'])
        # A custom game is listed for those who see private media, as the Games list does.
        self.channel(OWNER, game='Hand Made', game_id=custom_id)
        self.assertTrue(self.status()['game_info']['listed'])
        self.client.post('/api/logout')
        self.assertFalse(self.status()['game_info']['listed'])


class VodsOffTest(LiveTestCase):
    """ENABLE_LIVE_VODS=false: no stream is kept, whatever Settings or the room say."""
    env = {'ENABLE_LIVE_STREAMING': 'true', 'ENABLE_LIVE_VODS': 'false'}
    record = FinalizeTest.record
    broadcast = FinalizeTest.broadcast

    def test_the_room_and_settings_are_told(self):
        self.login()
        self.assertFalse(self.client.get('/api/config').get_json()['live_vods_allowed'])
        status = self.status()
        self.assertFalse(status['vods_allowed'])
        self.assertFalse(status['next']['save'])

    def test_the_room_cannot_turn_saving_on(self):
        self.login()
        self.assertEqual(self.client.put('/api/live-stream/room?room=owner', json={'save': True}).status_code, 204)
        self.assertFalse(self.status()['next']['save'])
        from fireshare import live_streaming
        with self.app.app_context():
            self.assertFalse(live_streaming.take_save_next(live_streaming.channel_of(OWNER)))

    def test_settings_cannot_turn_saving_on(self):
        from fireshare import live_streaming
        self.assertFalse(live_streaming.settings({'live_streaming': {'save_vods': True}})['save_vods'])

    @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'needs ffmpeg')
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
        self.assertTrue(self.status()['vods_allowed'])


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

    @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'needs ffmpeg')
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
    """LIVE_MAX_VIEWERS / Settings > Live streaming > Viewer limit: everyone watching
    any room, together."""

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

    def _status_with_viewers(self, count, room='owner'):
        if self.path(OWNER) not in self.paths:
            self.go_live(OWNER)
        self.sessions = [s for s in self.sessions if s['path'] != self.path(OWNER)]
        self.watchers(OWNER, count)
        return self.status(room=room)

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
        self.set_live_config(max_viewers=0)
        with mock.patch.dict(os.environ, {'LIVE_MAX_VIEWERS': '1'}):
            status = self._status_with_viewers(1)
        self.assertTrue(status.get('full'), status)

    def test_the_limit_counts_the_viewers_of_every_room(self):
        alice = self.add_streamer('alice')
        self.add_user('mod', permissions=['moderate_live_chat'])
        self.add_user('plain')
        self.set_live_config(max_viewers=3)
        self.go_live(OWNER, viewers=1)
        self.go_live(alice, viewers=1)
        self.assertIn('playlist', self.status())
        self.watchers(alice, 1, prefix='more-')
        status = self.status()
        self.assertTrue(status.get('full'), status)
        self.assertEqual(status['viewers'], 1)  # the room shows its own count
        self.assertTrue(self.status(room='alice').get('full'))
        self.login_as('plain')
        self.assertTrue(self.status().get('full'))
        self.logout()
        # Another streamer is a viewer in the owner's room, and the streamer of hers.
        self.login_as('alice')
        self.assertTrue(self.status().get('full'))
        self.assertIn('playlist', self.status(room='alice'))
        self.logout()
        self.login_as('mod')
        self.assertIn('playlist', self.status())
        self.logout()
        self.login()
        self.assertIn('playlist', self.status(room='alice'))
        # Once alice's viewers leave, there is room again.
        self.logout()
        self.sessions = [s for s in self.sessions if s['path'] != self.path(alice)]
        self.assertIn('playlist', self.status())


class LiveUsageTest(LiveTestCase):
    """live_streaming.usage_summary, /api/usage's `live`."""

    def test_windows_take_the_part_of_each_stream_inside_them(self):
        from fireshare import live_streaming
        alice = self.add_streamer('alice')
        now = datetime.utcnow().replace(microsecond=0)
        h = timedelta(hours=1)
        d = timedelta(days=1)
        # Three days ago, two hours, all inside both windows.
        self.add_broadcast(OWNER, status='ready', started_at=now - 3 * d - 2 * h, ended_at=now - 3 * d,
                           viewer_seconds=7200)
        # Four hours across the 7-day edge: half of it, and half its watching, in the last 7 days.
        self.add_broadcast(OWNER, status='ready', started_at=now - 7 * d - 2 * h, ended_at=now - 7 * d + 2 * h,
                           viewer_seconds=1000)
        # Four hours across the 30-day edge: three of them in the last 30 days.
        self.add_broadcast(OWNER, status='discarded', started_at=now - 30 * d - h, ended_at=now - 30 * d + 3 * h,
                           viewer_seconds=4000)
        # Long gone.
        self.add_broadcast(OWNER, status='ready', started_at=now - 40 * d - h, ended_at=now - 40 * d,
                           viewer_seconds=99999)
        # Live now for half an hour: counted up to now.
        self.go_live(alice, viewers=2, started_at=now - h / 2, viewer_seconds=600, peak_viewers=5)
        with self.app.app_context():
            out = live_streaming.usage_summary(now=now)
        self.assertEqual(out['last_7_days'], {'streams': 3, 'stream_seconds': 7200 + 7200 + 1800,
                                              'viewer_seconds': 7200 + 500 + 600, 'longest_seconds': 14400})
        self.assertEqual(out['last_30_days'], {'streams': 4, 'stream_seconds': 7200 + 14400 + 10800 + 1800,
                                               'viewer_seconds': 7200 + 1000 + 3000 + 600,
                                               'longest_seconds': 14400})
        self.assertEqual(out['now'], [{'streamer': 'alice', 'started_at': (now - h / 2).isoformat() + 'Z',
                                       'viewers': 2, 'peak_viewers': 5}])

    def test_streams_now_count_their_own_viewers_and_bucket_rooms_from_the_service(self):
        from fireshare import live_streaming
        alice = self.add_streamer('alice')
        self.go_live(OWNER, viewers=3)
        self.go_live(alice, viewers=1)
        with self.app.app_context():
            now = {x['streamer']: x for x in live_streaming.usage_summary()['now']}
        self.assertEqual((now['owner']['viewers'], now['alice']['viewers']), (3, 1))
        self.assertEqual(now['owner']['peak_viewers'], 3)
        with self.app.app_context(), \
                mock.patch.object(live_streaming, 'delivery', lambda conf=None, app=None: 'bucket'):
            live_streaming.write_now({'viewers': 40, 'rooms': {str(alice): 40}}, self.app)
            now = {x['streamer']: x for x in live_streaming.usage_summary()['now']}
        self.assertEqual((now['owner']['viewers'], now['alice']['viewers']), (0, 40))

    def test_nothing_streamed(self):
        from fireshare import live_streaming
        with self.app.app_context():
            out = live_streaming.usage_summary()
        empty = {'streams': 0, 'stream_seconds': 0, 'viewer_seconds': 0, 'longest_seconds': 0}
        self.assertEqual(out, {'now': [], 'last_7_days': empty, 'last_30_days': empty})

    def test_the_usage_api_has_it_for_admins(self):
        self.go_live(OWNER, viewers=1)
        self.assertEqual(self.client.get('/api/usage').status_code, 401)
        self.login()
        live = self.client.get('/api/usage').get_json()['live']
        self.assertEqual([x['streamer'] for x in live['now']], ['owner'])
        self.assertEqual(live['last_7_days']['streams'], 1)

    def test_the_service_tallies_watching_time(self):
        from fireshare import live_service
        from fireshare.models import LiveBroadcast
        svc = live_service.LiveService(self.app)
        svc.broadcast = lambda uid, payload, only=None: None
        svc.finalizer = mock.Mock()
        self.paths['live/u1'] = dict(LIVE)
        self.watchers(OWNER, 2)
        with self.app.app_context():
            svc.tick()
            room = svc.rooms[OWNER]
            room.counted_at -= 3
            svc.tick()
            self.assertAlmostEqual(room.viewer_seconds, 6, delta=0.5)
            # A stalled tick counts a few polls at most, not the whole stall.
            room.counted_at -= 600
            svc.tick()
            self.assertAlmostEqual(room.viewer_seconds, 6 + 2 * live_service.POLL_SECONDS * 5, delta=0.5)
            self.assertEqual(LiveBroadcast.query.one().viewer_seconds or 0, 0)  # not written yet
            room.flushed_at -= live_service.VIEWER_SECONDS_FLUSH + 1
            svc.tick()
            b = LiveBroadcast.query.one()
            self.assertAlmostEqual(b.viewer_seconds, 26, delta=0.5)
            self.assertEqual(room.viewer_seconds, 0)
            # What is left is written when the stream ends.
            self.paths['live/u1']['ready'] = False
            self.sessions = []
            svc.tick()
            room.viewer_seconds += 5
            room.gone_since -= live_service.END_GRACE_SECONDS + 1
            svc.tick()
            b = LiveBroadcast.query.one()
            self.assertEqual(b.status, 'processing')
            self.assertAlmostEqual(b.viewer_seconds, 31, delta=0.5)



class AnnounceTest(LiveTestCase):
    """Announcing a stream on Discord, 15 seconds in."""

    HOOK_URL = 'https://discord.example/api/webhooks/1/abc'

    def setUp(self):
        super().setUp()
        self.app.config['DOMAIN'] = 'clips.example.com'
        self.set_discord(self.HOOK_URL)
        self.set_live_config(announce_discord=True)
        self.channel(OWNER, title='Ranked grind', game='Hades')
        self.posts = []

    def set_discord(self, url):
        path = self.data / 'config.json'
        config = json.loads(path.read_text())
        config.setdefault('integrations', {})['discord_webhook_url'] = url
        path.write_text(json.dumps(config))

    def fake_post(self, url, **kwargs):
        self.posts.append((url, kwargs))
        return mock.Mock(raise_for_status=lambda: None)

    def announce(self, bid, frame=b'\xff\xd8jpeg'):
        from fireshare import live_announce
        with mock.patch.object(live_announce, 'grab_frame', return_value=frame), \
                mock.patch.object(live_announce, 'post_webhook', self.fake_post):
            return live_announce.announce(self.app, OWNER, bid)

    def test_a_new_stream_is_scheduled_only_with_the_setting_on(self):
        from fireshare import live_announce
        from fireshare.models import LiveBroadcast
        self.paths['live/u1'] = dict(LIVE)
        with mock.patch.object(live_announce, 'schedule') as schedule:
            svc = StreamWatchTest.service(self)
            with self.app.app_context():
                svc.tick()
                bid = LiveBroadcast.query.one().id
            schedule.assert_called_once_with(self.app, OWNER, bid)
            # The same broadcast on later looks: not again.
            with self.app.app_context():
                svc.tick()
            self.assertEqual(schedule.call_count, 1)
        self.set_live_config(announce_discord=False)
        self.add_user('ana', permissions=['live_stream'])
        with mock.patch.object(live_announce, 'schedule') as schedule:
            self.paths['live/u2'] = dict(LIVE)
            self.channel(2)
            with self.app.app_context():
                svc.tick()
            schedule.assert_not_called()

    def test_the_post_has_the_frame_title_game_and_room_link(self):
        bid = self.go_live(title='Ranked grind', game='Hades')
        self.assertTrue(self.announce(bid))
        [(url, kwargs)] = self.posts
        self.assertEqual(url, self.HOOK_URL)
        payload = json.loads(kwargs['data']['payload_json'])
        name, frame, kind = kwargs['files']['files[0]']
        self.assertEqual((name, frame, kind), ('live.jpg', b'\xff\xd8jpeg', 'image/jpeg'))
        embed = payload['embeds'][0]
        self.assertEqual(embed['title'], 'Ranked grind')
        self.assertEqual(embed['url'], 'https://clips.example.com/live/owner')
        self.assertEqual(embed['image'], {'url': 'attachment://live.jpg'})
        self.assertEqual(embed['fields'][0]['value'], 'Hades')
        self.assertIn('is live', payload['content'])

    def test_the_name_cant_post_a_link(self):
        from fireshare import db
        from fireshare.models import User
        with self.app.app_context():
            db.session.get(User, OWNER).display_name = '[Free Nitro](https://evil.example)'
            db.session.commit()
        bid = self.go_live(title='Ranked grind')
        self.assertTrue(self.announce(bid, frame=None))
        [(_, kwargs)] = self.posts
        payload = kwargs['json']
        self.assertEqual(payload['content'], r'**\[Free Nitro\]\(https\://evil.example\)** is live now')
        # The embed's author isn't Markdown: the name shows as it is.
        self.assertEqual(payload['embeds'][0]['author']['name'], '[Free Nitro](https://evil.example) is live')
        self.assertEqual(payload['allowed_mentions'], {'parse': []})

    def test_without_a_frame_it_posts_the_text(self):
        bid = self.go_live(title='Ranked grind')
        self.assertTrue(self.announce(bid, frame=None))
        [(_, kwargs)] = self.posts
        self.assertNotIn('files', kwargs)
        self.assertNotIn('image', kwargs['json']['embeds'][0])

    def test_nothing_is_posted_when_it_should_not_be(self):
        bid = self.go_live()
        # Ended before the 15 seconds were up.
        ended = self.add_broadcast(status='processing')
        self.assertFalse(self.announce(ended))
        # A private room: its link would give the room away.
        self.channel(OWNER, access='private')
        self.assertFalse(self.announce(bid))
        self.channel(OWNER, access='public')
        # The setting turned off since.
        self.set_live_config(announce_discord=False)
        self.assertFalse(self.announce(bid))
        self.set_live_config(announce_discord=True)
        # No webhook.
        self.set_discord('')
        self.assertFalse(self.announce(bid))
        self.assertEqual(self.posts, [])

    def test_every_skip_says_why_in_the_log(self):
        bid = self.go_live()
        self.channel(OWNER, access='private')
        with self.assertLogs('fireshare', level='INFO') as logs:
            self.assertFalse(self.announce(bid))
        self.assertTrue(any('not announcing room u1' in l and 'private' in l for l in logs.output), logs.output)
        self.channel(OWNER, access='public')
        self.set_discord('')
        with self.assertLogs('fireshare', level='INFO') as logs:
            self.assertFalse(self.announce(bid))
        self.assertTrue(any('no Discord webhook' in l for l in logs.output), logs.output)

    def test_the_streamer_is_told_whether_streams_are_announced(self):
        self.login()
        self.assertTrue(self.status()['announces'])
        self.set_live_config(announce_discord=False)
        self.assertFalse(self.status()['announces'])
        self.set_live_config(announce_discord=True)
        self.set_discord('')
        self.assertFalse(self.status()['announces'])

    def test_a_failed_post_is_logged_not_raised(self):
        import requests
        from fireshare import live_announce
        bid = self.go_live()
        boom = mock.Mock(side_effect=requests.ConnectionError('down'))
        with mock.patch.object(live_announce, 'grab_frame', return_value=None), \
                mock.patch.object(live_announce, 'post_webhook', boom):
            self.assertFalse(live_announce.announce(self.app, OWNER, bid))

    def test_the_variable_locks_the_setting(self):
        from fireshare import live_streaming
        with mock.patch.dict(os.environ, {'LIVE_ANNOUNCE_DISCORD': 'false'}):
            with self.app.app_context():
                from fireshare.api.helpers import load_config
                self.assertFalse(live_streaming.settings(load_config())['announce_discord'])
        with self.app.app_context():
            from fireshare.api.helpers import load_config
            self.assertTrue(live_streaming.settings(load_config())['announce_discord'])



class PathStateTest(AppTestCase):
    """path_state against MediaMTX's API itself (LiveTestCase stands it in)."""

    env = {'ENABLE_LIVE_STREAMING': 'true'}

    def test_path_state_reads_the_path_list_not_one_path(self):
        # /v3/paths/get/<path> answers 404 for a path with no stream, and MediaMTX
        # logs each as an error; the list doesn't.
        from fireshare import live_streaming
        asked = []
        items = [{'name': 'live/u1', 'ready': True, 'readyTime': None, 'tracks': ['H264'], 'bytesReceived': 5}]

        def get(url):
            asked.append(url)
            return {'items': items}
        with mock.patch.object(live_streaming, 'mediamtx_get', get):
            with self.app.app_context():
                self.assertTrue(live_streaming.path_state('live/u1')['ready'])
                self.assertFalse(live_streaming.path_state('live/u2')['ready'])
        self.assertTrue(all('/v3/paths/list' in u for u in asked), asked)


if __name__ == '__main__':
    unittest.main()
