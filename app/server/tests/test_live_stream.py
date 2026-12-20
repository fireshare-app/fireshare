"""Tests for the live streaming spike's MediaMTX auth hook and stream key routes.

Run from app/server, with the server's requirements installed:

    python -m unittest discover -s tests
"""
from apptest import AppTestCase

HOOK = '/api/live-stream/mediamtx-auth'


class LiveStreamOffTest(AppTestCase):
    def test_everything_is_404_while_live_streaming_is_off(self):
        self.login()
        self.assertEqual(self.client.post(HOOK, json={'action': 'read'}).status_code, 404)
        self.assertEqual(self.client.get('/api/live-stream/status').status_code, 404)
        self.assertEqual(self.client.get('/api/live-stream/key').status_code, 404)


class LiveStreamHookTest(AppTestCase):
    env = {'ENABLE_LIVE_STREAMING': 'true'}

    def key(self):
        self.login()
        response = self.client.get('/api/live-stream/key')
        self.assertEqual(response.status_code, 200)
        return response.get_json()

    def hook(self, environ=None, **body):
        return self.client.post(HOOK, json=body, environ_base=environ or {}).status_code

    def test_publish_needs_the_stream_key_on_the_stream_path(self):
        key = self.key()['stream_key']
        publish = dict(action='publish', protocol='rtmp', path='live/main')
        self.assertEqual(self.hook(**publish, query=f'key={key}'), 204)
        self.assertEqual(self.hook(**publish, password=key), 204)
        self.assertEqual(self.hook(**publish, query='key=wrong'), 401)
        self.assertEqual(self.hook(**publish, query=''), 401)
        self.assertEqual(self.hook(action='publish', protocol='rtmp', path='live/other', query=f'key={key}'), 401)

    def test_watching_only_over_hls(self):
        self.assertEqual(self.hook(action='read', protocol='hls', path='live/main'), 204)
        self.assertEqual(self.hook(action='read', protocol='rtmp', path='live/main'), 401)
        self.assertEqual(self.hook(action='read', protocol='hls', path='live/other'), 401)

    def test_hook_refuses_anything_that_came_through_a_proxy_or_from_afar(self):
        key = self.key()['stream_key']
        publish = dict(action='publish', protocol='rtmp', path='live/main', query=f'key={key}')
        self.assertEqual(self.client.post(HOOK, json=publish, headers={'X-Forwarded-For': '203.0.113.9'}).status_code, 404)
        self.assertEqual(self.hook(environ={'REMOTE_ADDR': '203.0.113.9'}, **publish), 404)

    def test_key_is_admin_only_and_regenerating_replaces_it(self):
        self.assertEqual(self.client.get('/api/live-stream/key').status_code, 401)
        first = self.key()
        self.assertEqual(first['obs_stream_key'], f"main?key={first['stream_key']}")
        self.assertTrue(first['obs_server'].endswith(':1935/live'))
        second = self.client.post('/api/live-stream/key').get_json()
        self.assertNotEqual(first['stream_key'], second['stream_key'])
        self.assertEqual(self.client.get('/api/live-stream/key').get_json()['stream_key'], second['stream_key'])
        self.assertEqual(self.hook(action='publish', protocol='rtmp', path='live/main',
                                   query=f"key={first['stream_key']}"), 401)

    def test_status_says_offline_when_mediamtx_is_not_running(self):
        status = self.client.get('/api/live-stream/status').get_json()
        self.assertFalse(status['live'])
        self.assertEqual(status['playlist'], '/_stream/live/main/index.m3u8')
