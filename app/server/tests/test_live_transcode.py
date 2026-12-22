"""Tests for live transcoding: its settings and the environment variables over them,
which encoder it picks, the cache, the playlists, and the copies a video's Transcode
action still makes. These don't run ffmpeg.

Run from app/server, with the server's requirements installed:

    python -m unittest discover -s tests
"""
import json
import os
import re
import shutil
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from apptest import AppTestCase
from fireshare import live_transcode, remote_storage

ENV_KEYS = ('LIVE_TRANSCODE_GPU', 'LIVE_TRANSCODE_CPU', 'LIVE_TRANSCODE_MAX_STREAMS', 'LIVE_TRANSCODE_CACHE',
            'LIVE_TRANSCODE_CACHE_SIZE_GB', 'LIVE_TRANSCODE_CACHE_STORAGE', 'FIRESHARE_LITE')


def _app(**config):
    return SimpleNamespace(config=dict(config))


class EnvConfigTest(unittest.TestCase):
    def load(self, **env):
        app = _app()
        with mock.patch.dict(os.environ, env):
            for key in ENV_KEYS:
                if key not in env:
                    os.environ.pop(key, None)
            live_transcode.load_env_config(app)
        return app.config

    def test_unset_leaves_everything_to_settings(self):
        config = self.load()
        for key in ('LIVE_TRANSCODE_GPU', 'LIVE_TRANSCODE_CPU', 'LIVE_TRANSCODE_MAX_STREAMS',
                    'LIVE_TRANSCODE_CACHE', 'LIVE_TRANSCODE_CACHE_SIZE_GB', 'LIVE_TRANSCODE_CACHE_STORAGE'):
            self.assertIsNone(config[key], key)
        self.assertEqual(live_transcode.locked_keys(_app(**config)), [])

    def test_reads_the_values(self):
        config = self.load(LIVE_TRANSCODE_GPU='true', LIVE_TRANSCODE_CPU='yes', LIVE_TRANSCODE_MAX_STREAMS='3',
                           LIVE_TRANSCODE_CACHE='off', LIVE_TRANSCODE_CACHE_SIZE_GB='2.5',
                           LIVE_TRANSCODE_CACHE_STORAGE='S3')
        self.assertIs(config['LIVE_TRANSCODE_GPU'], True)
        self.assertIs(config['LIVE_TRANSCODE_CPU'], True)
        self.assertEqual(config['LIVE_TRANSCODE_MAX_STREAMS'], 3)
        self.assertIs(config['LIVE_TRANSCODE_CACHE'], False)
        self.assertEqual(config['LIVE_TRANSCODE_CACHE_SIZE_GB'], 2.5)
        self.assertEqual(config['LIVE_TRANSCODE_CACHE_STORAGE'], 's3')

    def test_off_is_set_too(self):
        config = self.load(LIVE_TRANSCODE_GPU='false', LIVE_TRANSCODE_CPU='0')
        self.assertIs(config['LIVE_TRANSCODE_GPU'], False)
        self.assertIs(config['LIVE_TRANSCODE_CPU'], False)
        self.assertEqual(live_transcode.locked_keys(_app(**config)), ['live_gpu', 'live_cpu'])

    def test_the_lite_image_has_no_gpu(self):
        config = self.load(LIVE_TRANSCODE_GPU='true', FIRESHARE_LITE='true')
        self.assertEqual(live_transcode.encoders({}, _app(**config)), (False, False))
        self.assertEqual(live_transcode.encoders({'live_gpu': True}, _app(**config)), (False, False))

    def test_rejects_bad_values(self):
        for name, value in (('LIVE_TRANSCODE_GPU', 'maybe'), ('LIVE_TRANSCODE_CPU', '2'),
                            ('LIVE_TRANSCODE_MAX_STREAMS', '0'), ('LIVE_TRANSCODE_MAX_STREAMS', 'two'),
                            ('LIVE_TRANSCODE_CACHE', 'sometimes'), ('LIVE_TRANSCODE_CACHE_SIZE_GB', '0'),
                            ('LIVE_TRANSCODE_CACHE_SIZE_GB', 'big'), ('LIVE_TRANSCODE_CACHE_STORAGE', 'disk')):
            with self.assertRaises(ValueError, msg=f'{name}={value}'):
                self.load(**{name: value})

    def test_a_bad_value_stops_the_container(self):
        tmp = tempfile.mkdtemp(prefix='fireshare-test-')
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        env = {'DATA_DIRECTORY': tmp, 'VIDEO_DIRECTORY': tmp, 'PROCESSED_DIRECTORY': tmp,
               'LIVE_TRANSCODE_CACHE_STORAGE': 'disk'}
        from fireshare import create_app
        with mock.patch.dict(os.environ, env), mock.patch.object(tempfile, 'tempdir', tmp):
            with self.assertRaises(SystemExit):
                create_app()


class ModeTest(unittest.TestCase):
    def test_settings_turn_it_on(self):
        with mock.patch.object(live_transcode, 'gpu_works', return_value=True):
            self.assertIsNone(live_transcode.mode(_app(), {}))
            self.assertEqual(live_transcode.mode(_app(), {'live_cpu': True}), 'cpu')
            self.assertEqual(live_transcode.mode(_app(), {'live_gpu': True, 'live_cpu': True}), 'gpu')

    def test_the_variables_win_over_settings(self):
        with mock.patch.object(live_transcode, 'gpu_works', return_value=True):
            self.assertEqual(live_transcode.mode(_app(LIVE_TRANSCODE_CPU=True), {}), 'cpu')
            self.assertIsNone(live_transcode.mode(_app(LIVE_TRANSCODE_CPU=False), {'live_cpu': True}))
            self.assertEqual(live_transcode.mode(_app(LIVE_TRANSCODE_GPU=False), {'live_gpu': True,
                                                                                   'live_cpu': True}), 'cpu')
            # One variable leaves the other setting to Settings.
            self.assertEqual(live_transcode.mode(_app(LIVE_TRANSCODE_CPU=True), {'live_gpu': True}), 'gpu')

    def test_a_working_gpu_comes_first(self):
        with mock.patch.object(live_transcode, 'gpu_works', return_value=True):
            self.assertEqual(live_transcode.mode(_app(LIVE_TRANSCODE_GPU=True, LIVE_TRANSCODE_CPU=True), {}), 'gpu')
            self.assertEqual(live_transcode.mode(_app(LIVE_TRANSCODE_GPU=True), {}), 'gpu')

    def test_the_cpu_only_when_allowed(self):
        with mock.patch.object(live_transcode, 'gpu_works', return_value=False):
            self.assertEqual(live_transcode.mode(_app(LIVE_TRANSCODE_GPU=True, LIVE_TRANSCODE_CPU=True), {}), 'cpu')
            self.assertIsNone(live_transcode.mode(_app(LIVE_TRANSCODE_GPU=True), {}))
            self.assertEqual(live_transcode.mode(_app(LIVE_TRANSCODE_CPU=True), {}), 'cpu')

    def test_off_never_tests_the_gpu(self):
        with mock.patch.object(live_transcode, 'gpu_works') as gpu_works:
            self.assertIsNone(live_transcode.mode(_app(), {}))
            self.assertIsNone(live_transcode.mode(_app(LIVE_TRANSCODE_LITE=True), {'live_gpu': True}))
            gpu_works.assert_not_called()

    def test_max_streams(self):
        self.assertEqual(live_transcode.max_streams('gpu', _app(), {}), 4)
        with mock.patch.object(os, 'cpu_count', return_value=12):
            self.assertEqual(live_transcode.max_streams('cpu', _app(), {}), 3)
        with mock.patch.object(os, 'cpu_count', return_value=2):
            self.assertEqual(live_transcode.max_streams('cpu', _app(), {}), 1)
        self.assertEqual(live_transcode.max_streams('cpu', _app(), {'live_max_streams': 6}), 6)
        self.assertEqual(live_transcode.max_streams('cpu', _app(LIVE_TRANSCODE_MAX_STREAMS=2),
                                                    {'live_max_streams': 6}), 2)

    def test_a_bad_stream_count_in_settings_is_automatic(self):
        for value in (None, 0, -1, 2.5, '3', True):
            self.assertEqual(live_transcode.max_streams('gpu', _app(), {'live_max_streams': value}), 4, value)


class CacheSettingsTest(unittest.TestCase):
    def settings(self, tc, s3=False, **config):
        with mock.patch.object(remote_storage, 'enabled', return_value=s3):
            return live_transcode.cache_settings(tc, _app(**config))

    def test_defaults(self):
        s = self.settings({})
        self.assertEqual((s['enabled'], s['size_gb'], s['storage'], s['locked']), (True, 10, 'local', []))
        self.assertEqual(s['size_bytes'], 10 * 1024 ** 3)

    def test_settings_apply_without_the_variables(self):
        s = self.settings({'live_cache': False, 'live_cache_size_gb': 3, 'live_cache_storage': 's3'}, s3=True)
        self.assertEqual((s['enabled'], s['size_gb'], s['storage']), (False, 3, 's3'))

    def test_the_bucket_only_when_one_is_set_up(self):
        self.assertEqual(self.settings({'live_cache_storage': 's3'})['storage'], 'local')
        self.assertEqual(self.settings({}, LIVE_TRANSCODE_CACHE_STORAGE='s3')['storage'], 'local')

    def test_the_variables_win_and_lock_their_settings(self):
        s = self.settings({'live_cache': False, 'live_cache_size_gb': 3, 'live_cache_storage': 's3'}, s3=True,
                          LIVE_TRANSCODE_CACHE=True, LIVE_TRANSCODE_CACHE_SIZE_GB=25.0)
        self.assertEqual((s['enabled'], s['size_gb'], s['storage']), (True, 25.0, 's3'))
        self.assertEqual(s['locked'], ['live_cache', 'live_cache_size_gb'])

    def test_a_bad_size_in_settings_is_the_default(self):
        for size in (0, -4, 'lots', None):
            self.assertEqual(self.settings({'live_cache_size_gb': size})['size_gb'], 10, size)


class SegmentCountTest(unittest.TestCase):
    def test_counts(self):
        self.assertEqual(live_transcode.segment_count(128.569), 33)
        self.assertEqual(live_transcode.segment_count(8.0), 2)
        # A last few frames go with the segment before, which ffmpeg may cut them into.
        self.assertEqual(live_transcode.segment_count(8.03), 2)
        self.assertEqual(live_transcode.segment_count(8.1), 3)
        self.assertEqual(live_transcode.segment_count(0), 1)


class _LiveAppTestCase(AppTestCase):
    env = {'LIVE_TRANSCODE_CPU': 'true'}

    def setUp(self):
        super().setUp()
        self.processed = Path(self.tmp, 'processed')

    def add_live_video(self, video_id='vid1', height=1440, width=3412, duration=10.5, **info):
        from fireshare import db
        from fireshare.models import Video, VideoInfo
        links = self.processed / 'video_links'
        links.mkdir(parents=True, exist_ok=True)
        (links / f'{video_id}.mp4').write_bytes(b'video')
        probe = json.dumps([{'codec_type': 'video', 'codec_name': 'h264', 'r_frame_rate': '60/1'}])
        with self.app.app_context():
            db.session.add(Video(video_id=video_id, extension='.mp4', path=f'{video_id}.mp4', available=True))
            db.session.add(VideoInfo(video_id=video_id, title=video_id, duration=duration, width=width,
                                     height=height, info=probe, private=False, **info))
            db.session.commit()
        return video_id

    def master(self, video_id, height, session='viewer1'):
        return self.client.get(f'/api/video/{video_id}/live/{height}p.m3u8?s={session}')

    def media_uri(self, video_id, height, session='viewer1'):
        response = self.master(video_id, height, session)
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        return response.get_data(as_text=True).strip().splitlines()[-1]


class PlaylistTest(_LiveAppTestCase):
    def test_public_config_offers_the_qualities(self):
        self.assertEqual(self.client.get('/api/config').json['live_transcode'], {'heights': [1080, 720, 480]})

    def test_the_multivariant_playlist_declares_one_stream(self):
        vid = self.add_live_video()
        response = self.master(vid, 720)
        self.assertEqual(response.mimetype, 'application/vnd.apple.mpegurl')
        self.assertEqual(response.headers['Cache-Control'], 'no-store')
        text = response.get_data(as_text=True)
        self.assertIn('RESOLUTION=1706x720', text)
        self.assertIn('CODECS="avc1.640033,mp4a.40.2"', text)
        self.assertIn('FRAME-RATE=60.000', text)
        self.assertRegex(text.strip().splitlines()[-1], r'^720p/[0-9a-f]{12}/index\.m3u8\?s=viewer1$')

    def test_the_media_playlist_lists_every_segment(self):
        vid = self.add_live_video(duration=10.5)
        text = self.client.get(f'/api/video/{vid}/live/{self.media_uri(vid, 720)}').get_data(as_text=True)
        self.assertEqual(re.findall(r'#EXTINF:([\d.]+),', text), ['4.000', '4.000', '2.500'])
        self.assertEqual([l for l in text.splitlines() if '.ts' in l], ['0.ts?s=viewer1', '1.ts?s=viewer1',
                                                                          '2.ts?s=viewer1'])
        self.assertTrue(text.rstrip().endswith('#EXT-X-ENDLIST'))

    def test_a_malformed_session_is_anonymous(self):
        vid = self.add_live_video()
        self.assertTrue(self.media_uri(vid, 720, session='x').endswith('?s=anonymous'))

    def test_only_qualities_below_the_video(self):
        vid = self.add_live_video(height=1080, width=1920)
        self.assertEqual(self.master(vid, 1080).status_code, 404)
        self.assertEqual(self.master(vid, 1440).status_code, 404)
        self.assertEqual(self.master(vid, 720).status_code, 200)

    def test_a_quality_switched_off_is_not_offered(self):
        vid = self.add_live_video()
        config_path = self.data / 'config.json'
        config = json.loads(config_path.read_text())
        config['transcoding']['enable_480p'] = False
        config_path.write_text(json.dumps(config))
        with mock.patch.dict(live_transcode._config_cache, {'at': 0.0}):
            self.assertEqual(self.client.get('/api/config').json['live_transcode'], {'heights': [1080, 720]})
            self.assertEqual(self.master(vid, 480).status_code, 404)

    def test_hdr_needs_its_sdr_copy(self):
        vid = self.add_live_video(is_hdr=True)
        self.assertEqual(self.master(vid, 720).status_code, 404)
        from fireshare import db
        from fireshare.models import VideoInfo
        sdr = self.processed / 'derived' / vid / f'{vid}-sdr.mp4'
        sdr.parent.mkdir(parents=True, exist_ok=True)
        sdr.write_bytes(b'sdr copy')
        with self.app.app_context():
            VideoInfo.query.filter_by(video_id=vid).first().has_sdr = True
            db.session.commit()
        from_sdr = self.media_uri(vid, 480)
        # Made from the SDR copy: without its file, the original is read, under another hash.
        sdr.unlink()
        self.assertNotEqual(self.media_uri(vid, 480), from_sdr)

    def test_a_changed_source_gets_a_new_hash_and_the_old_one_is_refused(self):
        vid = self.add_live_video()
        old = self.media_uri(vid, 720)
        (self.processed / 'video_links' / f'{vid}.mp4').write_bytes(b'a new, longer file')
        new = self.media_uri(vid, 720)
        self.assertNotEqual(old, new)
        old_dir = old.rsplit('/', 1)[0]
        self.assertEqual(self.client.get(f'/api/video/{vid}/live/{old}').status_code, 404)
        self.assertEqual(self.client.get(f'/api/video/{vid}/live/{old_dir}/0.ts?s=viewer1').status_code, 404)

    def test_a_segment_past_the_end_is_refused(self):
        vid = self.add_live_video(duration=10.5)
        base = self.media_uri(vid, 720).rsplit('/', 1)[0]
        self.assertEqual(self.client.get(f'/api/video/{vid}/live/{base}/3.ts?s=viewer1').status_code, 404)

    def test_the_media_password_applies(self):
        from fireshare import db
        from fireshare.models import VideoInfo
        from werkzeug.security import generate_password_hash
        vid = self.add_live_video()
        with self.app.app_context():
            VideoInfo.query.filter_by(video_id=vid).first().password_hash = generate_password_hash('pw')
            db.session.commit()
        self.assertEqual(self.master(vid, 720).status_code, 403)
        self.login()
        self.assertEqual(self.master(vid, 720).status_code, 200)

    def test_a_crop_makes_no_new_copies(self):
        from fireshare.api.video import _wanted_heights
        with self.app.app_context():
            self.assertEqual(_wanted_heights(SimpleNamespace(played_size=(3840, 2160), edit=None), self.app.config['PATHS'],
                                             False, False, False), [])

    def test_deleting_a_video_removes_its_live_files(self):
        from fireshare.api.helpers import delete_video_files
        vid = self.add_live_video()
        rendition = self.processed / 'live' / vid / '720p-cpu-0123456789ab'
        rendition.mkdir(parents=True)
        (rendition / '0.ts').write_bytes(b'segment')
        with self.app.app_context():
            errors = delete_video_files(vid, self.videos / f'{vid}.mp4',
                                        self.processed / 'video_links' / f'{vid}.mp4',
                                        self.processed / 'derived' / vid)
        self.assertFalse((self.processed / 'live' / vid).exists(), errors)


class LiveOffTest(_LiveAppTestCase):
    env = {}

    def test_nothing_is_offered(self):
        vid = self.add_live_video()
        self.assertIsNone(self.client.get('/api/config').json['live_transcode'])
        self.assertEqual(self.master(vid, 720).status_code, 404)


class _SettingsTestCase(_LiveAppTestCase):
    env = {}

    def save(self, **changes):
        config = self.client.get('/api/admin/config').json
        config.pop('transcoding_status')
        config['transcoding'].update(changes)
        response = self.client.put('/api/admin/config', json={'config': config})
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        return json.loads((self.data / 'config.json').read_text())['transcoding']


class TurnedOnInSettingsTest(_SettingsTestCase):
    def test_starts_off_and_turns_on_when_saved(self):
        self.login()
        vid = self.add_live_video()
        live = self.client.get('/api/admin/config').json['transcoding_status']['live']
        self.assertEqual((live['mode'], live['locked'], live['env']), (None, [], {}))
        stored = self.save(live_cpu=True, live_max_streams=3)
        self.assertEqual((stored['live_cpu'], stored['live_max_streams']), (True, 3))
        # Taken up at once, without waiting out the two seconds config.json is kept for.
        live = self.client.get('/api/admin/config').json['transcoding_status']['live']
        self.assertEqual((live['mode'], live['max_streams']), ('cpu', 3))
        self.assertEqual(self.client.get('/api/config').json['live_transcode'], {'heights': [1080, 720, 480]})
        self.assertEqual(self.master(vid, 720).status_code, 200)
        self.save(live_cpu=False)
        self.assertEqual(self.master(vid, 720).status_code, 404)


class LockedOffTest(_SettingsTestCase):
    env = {'LIVE_TRANSCODE_CPU': 'false', 'LIVE_TRANSCODE_GPU': 'false'}

    def test_settings_cannot_turn_it_on(self):
        self.login()
        stored = self.save(live_cpu=True, live_gpu=True, live_max_streams=3)
        self.assertIs(stored['live_cpu'], False)
        self.assertIs(stored['live_gpu'], False)
        self.assertEqual(stored['live_max_streams'], 3)
        live = self.client.get('/api/admin/config').json['transcoding_status']['live']
        self.assertIsNone(live['mode'])
        self.assertEqual(live['locked'], ['live_gpu', 'live_cpu'])
        self.assertEqual(live['env'], {'live_gpu': False, 'live_cpu': False})


class AskedTranscodeTest(_LiveAppTestCase):
    env = {'LIVE_TRANSCODE_CPU': 'true', 'ENABLE_TRANSCODING': 'true'}

    def transcode(self, *args):
        """The heights `transcode-videos args` would make, without making them."""
        from fireshare import cli
        made = []
        with mock.patch.object(cli, '_transcode_video_group',
                               side_effect=lambda group, *a: made.extend(h for _, h, *_ in group)), \
                self.app.app_context():
            cli.transcode_videos.main(list(args), standalone_mode=False)
        return made

    def test_live_mode_makes_none_unless_asked(self):
        vid = self.add_live_video()
        self.assertEqual(self.transcode(), [])
        self.assertEqual(self.transcode('--video', vid), [])
        self.assertEqual(self.transcode('--asked'), [])
        self.assertEqual(self.transcode('--video', vid, '--asked'), [1080, 720, 480])

    def test_the_transcode_action_asks(self):
        from fireshare.api import transcoding
        vid = self.add_live_video()
        self.login()
        started = []

        class Done:
            pid = 0

            def __init__(self, cmd, **kwargs):
                started.append(cmd)

            def wait(self):
                return 0

        with mock.patch.object(transcoding.subprocess, 'Popen', Done):
            response = self.client.post(f'/api/admin/transcoding/start/{vid}')
            self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
            thread = transcoding._queue_thread
            if thread is not None:
                thread.join(10)
        self.assertEqual(started, [['fireshare', 'transcode-videos', '--video', vid, '--asked']])

    def test_a_crop_remakes_only_the_copies_the_video_had(self):
        from fireshare.api.video import _wanted_heights
        with self.app.app_context():
            self.assertEqual(_wanted_heights(SimpleNamespace(played_size=(3840, 2160), edit=None), self.app.config['PATHS'],
                                             True, False, True), [480, 1080])


class LockedCacheSettingsTest(_LiveAppTestCase):
    env = {'LIVE_TRANSCODE_CPU': 'true', 'LIVE_TRANSCODE_CACHE_SIZE_GB': '25'}

    def test_a_save_keeps_what_the_variable_holds(self):
        self.login()
        config = self.client.get('/api/admin/config').json
        live = config.pop('transcoding_status')['live']
        self.assertEqual(live['mode'], 'cpu')
        self.assertEqual(live['cache']['size_gb'], 25)
        self.assertEqual(live['cache']['locked'], ['live_cache_size_gb'])
        self.assertEqual(live['locked'], ['live_cpu', 'live_cache_size_gb'])
        self.assertEqual(live['env'], {'live_cpu': True, 'live_cache_size_gb': 25.0})
        config['transcoding'].update(live_cache=False, live_cache_size_gb=99, live_cpu=True)
        response = self.client.put('/api/admin/config', json={'config': config})
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        stored = json.loads((self.data / 'config.json').read_text())['transcoding']
        self.assertIs(stored['live_cache'], False)
        self.assertEqual(stored['live_cache_size_gb'], 10)
        self.assertIs(stored['live_cpu'], False)


class CacheUsageAndClearTest(_LiveAppTestCase):
    HASH = '0123456789ab'

    def rendition(self, video_id, height, segments, remote=None, runs=None):
        """A rendition on disk: segments maps n to its size, remote the segments kept in the
        bucket as state.json records them."""
        rdir = self.processed / 'live' / video_id / f'{height}p-cpu-{self.HASH}'
        rdir.mkdir(parents=True)
        (rdir / 'lock').touch()  # made with every rendition
        for n, size in segments.items():
            (rdir / f'{n}.ts').write_bytes(b'x' * size)
        state = live_transcode._empty_state()
        state['remote'] = remote or {}
        state['runs'] = runs or {}
        (rdir / 'state.json').write_text(json.dumps(state))
        return rdir

    def test_usage_counts_a_segment_in_both_places_once(self):
        self.login()
        self.assertEqual(self.client.get('/api/admin/live/cache').json, {'used_bytes': 0, 'videos': 0})
        # Segment 0 is local and in the bucket, 1 only local, 2 only in the bucket.
        self.rendition('vid1', 720, {0: 100, 1: 50},
                       remote={'0': {'key': 'live/vid1/a/0.ts', 'size': 100}, '2': {'key': 'live/vid1/a/2.ts', 'size': 30}})
        self.rendition('vid1', 480, {0: 7})
        self.rendition('vid2', 720, {0: 20})
        self.rendition('vid3', 720, {})  # nothing made yet
        self.assertEqual(self.client.get('/api/admin/live/cache').json, {'used_bytes': 207, 'videos': 2})

    def test_clearing_keeps_what_is_being_streamed(self):
        self.login()
        me = os.getpid()  # alive, so the run counts as going and its worker as there
        idle = self.rendition('vid1', 720, {0: 10}, remote={'1': {'key': 'live/vid1/a/1.ts', 'size': 10}})
        busy = self.rendition('vid2', 720, {0: 15}, runs={'r1': {'pid': me, 'owner': me, 'start': 0}})
        with mock.patch.object(remote_storage, 'enabled', return_value=True), \
                mock.patch.object(remote_storage, 'delete_keys', return_value=set()) as delete:
            response = self.client.post('/api/admin/live/cache/clear')
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        self.assertEqual(response.json, {'cleared': 1, 'in_use': 1, 'failed': 0,
                                         'usage': {'used_bytes': 15, 'videos': 1}})
        delete.assert_called_once_with(['live/vid1/a/1.ts'])
        self.assertFalse(idle.parent.exists())
        self.assertTrue((busy / '0.ts').exists())

    def test_what_the_bucket_wont_delete_is_kept_for_the_sweep(self):
        self.login()
        rdir = self.rendition('vid1', 720, {0: 10}, remote={'0': {'key': 'k0', 'size': 10},
                                                             '1': {'key': 'k1', 'size': 10}})
        with mock.patch.object(remote_storage, 'enabled', return_value=True), \
                mock.patch.object(remote_storage, 'delete_keys', return_value={'k1'}):
            response = self.client.post('/api/admin/live/cache/clear')
        self.assertEqual(response.json['failed'], 1)
        self.assertEqual(json.loads((rdir / 'state.json').read_text())['remote'], {'1': {'key': 'k1', 'size': 10}})

    def test_only_an_administrator(self):
        self.rendition('vid1', 720, {0: 10})
        self.assertIn(self.client.get('/api/admin/live/cache').status_code, (401, 403))
        self.assertIn(self.client.post('/api/admin/live/cache/clear').status_code, (401, 403))
        self.assertTrue((self.processed / 'live' / 'vid1').exists())


if __name__ == '__main__':
    unittest.main()
