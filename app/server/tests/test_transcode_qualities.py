"""Tests for TRANSCODE_QUALITIES, the env var that restricts the transcode qualities.

Run from app/server, with the server's requirements installed:

    python -m unittest discover -s tests
"""
import json
import os
import shutil
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

from fireshare.transcode_qualities import (
    TRANSCODE_HEIGHTS,
    effective_transcoding_config,
    enabled_heights,
    locked_keys,
    parse_transcode_qualities,
)


class ParseTranscodeQualitiesTest(unittest.TestCase):
    def test_unset_or_blank_allows_every_quality(self):
        for value in (None, '', '   ', ' , '):
            self.assertEqual(parse_transcode_qualities(value), (1080, 720, 480), repr(value))

    def test_lists_heights_highest_first(self):
        self.assertEqual(parse_transcode_qualities('720p,1080p'), (1080, 720))
        self.assertEqual(parse_transcode_qualities('480p'), (480,))

    def test_ignores_case_spaces_the_p_and_repeats(self):
        self.assertEqual(parse_transcode_qualities(' 1080P , 720 ,720p,'), (1080, 720))

    def test_none_allows_nothing(self):
        self.assertEqual(parse_transcode_qualities('none'), ())
        self.assertEqual(parse_transcode_qualities(' NONE '), ())

    def test_rejects_anything_else(self):
        for value in ('4k', '360p', '1440p', 'p', '720i', 'none,720p', 'all'):
            with self.assertRaises(ValueError, msg=value):
                parse_transcode_qualities(value)


class EnabledHeightsTest(unittest.TestCase):
    def test_unrestricted_follows_settings_as_before(self):
        self.assertEqual(enabled_heights({}, TRANSCODE_HEIGHTS), [1080, 720, 480])
        self.assertEqual(enabled_heights({'enable_720p': False}, TRANSCODE_HEIGHTS), [1080, 480])

    def test_a_left_out_quality_is_never_made_even_when_switched_on(self):
        config = {'enable_1080p': True, 'enable_720p': True, 'enable_480p': True}
        self.assertEqual(enabled_heights(config, (1080, 720)), [1080, 720])
        self.assertEqual(enabled_heights(config, ()), [])

    def test_settings_can_still_switch_an_allowed_quality_off(self):
        self.assertEqual(enabled_heights({'enable_1080p': False}, (1080, 720)), [720])

    def test_locked_keys(self):
        self.assertEqual(locked_keys(TRANSCODE_HEIGHTS), [])
        self.assertEqual(locked_keys((1080, 720)), ['enable_480p'])
        self.assertEqual(locked_keys(()), ['enable_1080p', 'enable_720p', 'enable_480p'])


class EffectiveTranscodingConfigTest(unittest.TestCase):
    def test_unrestricted_is_unchanged(self):
        config = {'enable_480p': True, 'auto_transcode': False}
        self.assertEqual(effective_transcoding_config(config, allowed=TRANSCODE_HEIGHTS), config)
        self.assertEqual(effective_transcoding_config(config, on_disk={}, allowed=TRANSCODE_HEIGHTS), config)

    def test_shows_left_out_qualities_as_off(self):
        config = {'enable_1080p': True, 'enable_720p': True, 'enable_480p': True, 'auto_transcode': True}
        self.assertEqual(effective_transcoding_config(config, allowed=(1080, 720)),
                         {**config, 'enable_480p': False})

    def test_a_save_keeps_the_stored_value_of_left_out_qualities(self):
        sent = {'enable_720p': False, 'enable_480p': True}
        self.assertEqual(effective_transcoding_config(sent, on_disk={'enable_480p': False}, allowed=(1080, 720)),
                         {'enable_720p': False, 'enable_480p': False})
        # Stored on: stays as it was, so removing the variable later brings it back.
        self.assertEqual(effective_transcoding_config({'enable_480p': False}, on_disk={'enable_480p': True},
                                                      allowed=(1080, 720)),
                         {'enable_480p': True})
        # Never stored: stays unset.
        self.assertEqual(effective_transcoding_config({'enable_480p': True}, on_disk={}, allowed=(1080, 720)), {})


class _AppTestCase(unittest.TestCase):
    """A Fireshare app in a temporary directory, with an admin signed in."""

    env = {}
    # Written as config.json before the app starts, to stand for an existing install.
    existing_config = None

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='fireshare-test-')
        # claim_sentinel() drops its files in the temp directory.
        patcher = mock.patch.object(tempfile, 'tempdir', self.tmp)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        env = {
            'DATA_DIRECTORY': os.path.join(self.tmp, 'data'),
            'VIDEO_DIRECTORY': os.path.join(self.tmp, 'videos'),
            'PROCESSED_DIRECTORY': os.path.join(self.tmp, 'processed'),
            'IMAGE_DIRECTORY': os.path.join(self.tmp, 'images'),
            'ENVIRONMENT': 'test',
            'SECRET_KEY': 'test',
            'ENABLE_TRANSCODING': 'true',
        }
        env.update(self.env)
        patcher = mock.patch.dict(os.environ, env)
        patcher.start()
        self.addCleanup(patcher.stop)
        for name in ('TRANSCODE_QUALITIES', 'AUTO_TRANSCODE_DEFAULT'):
            if name not in self.env:
                os.environ.pop(name, None)
        if self.existing_config is not None:
            os.makedirs(env['DATA_DIRECTORY'], exist_ok=True)
            with open(os.path.join(env['DATA_DIRECTORY'], 'config.json'), 'w') as f:
                json.dump(self.existing_config, f)

        from fireshare import create_app, db
        from fireshare.models import User
        from werkzeug.security import generate_password_hash
        self.app = create_app()
        self.app.config['TESTING'] = True
        with self.app.app_context():
            db.create_all()
            db.session.add(User(username='owner', admin=True,
                                password=generate_password_hash('secret', method='pbkdf2:sha256')))
            db.session.commit()
        self.client = self.app.test_client()
        response = self.client.post('/api/login', json={'username': 'owner', 'password': 'secret'})
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        self.config_path = os.path.join(env['DATA_DIRECTORY'], 'config.json')

    def stored(self):
        with open(self.config_path) as f:
            return json.load(f)

    def store_transcoding(self, **values):
        config = self.stored()
        config['transcoding'].update(values)
        with open(self.config_path, 'w') as f:
            json.dump(config, f)

    def get_config(self):
        response = self.client.get('/api/admin/config')
        self.assertEqual(response.status_code, 200)
        return response.get_json()

    def put_config(self, config):
        response = self.client.put('/api/admin/config', json={'config': config})
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))


class UnrestrictedServerTest(_AppTestCase):
    def test_offers_every_quality_and_saves_what_it_is_sent(self):
        config = self.get_config()
        self.assertEqual(config['transcoding_status']['qualities'], ['1080p', '720p', '480p'])
        self.assertEqual(config['transcoding']['enable_480p'], True)
        config['transcoding']['enable_480p'] = False
        self.put_config(config)
        self.assertEqual(self.stored()['transcoding']['enable_480p'], False)
        config['transcoding']['enable_480p'] = True
        self.put_config(config)
        self.assertEqual(self.stored()['transcoding']['enable_480p'], True)


class RestrictedServerTest(_AppTestCase):
    env = {'TRANSCODE_QUALITIES': '1080p,720p'}

    def test_reports_the_allowed_qualities(self):
        self.assertEqual(self.app.config['TRANSCODE_QUALITIES'], (1080, 720))
        config = self.get_config()
        self.assertEqual(config['transcoding_status']['qualities'], ['1080p', '720p'])
        # Stored on (the default), shown off.
        self.assertEqual(self.stored()['transcoding']['enable_480p'], True)
        self.assertEqual(config['transcoding']['enable_480p'], False)
        self.assertEqual(config['transcoding']['enable_720p'], True)

    def test_the_api_cannot_switch_a_left_out_quality_on(self):
        self.store_transcoding(enable_480p=False)
        config = self.get_config()
        config['transcoding']['enable_480p'] = True
        config['transcoding']['enable_720p'] = False
        self.put_config(config)
        stored = self.stored()['transcoding']
        self.assertEqual(stored['enable_480p'], False)
        self.assertEqual(stored['enable_720p'], False)  # allowed ones still save
        self.assertEqual(self.get_config()['transcoding']['enable_480p'], False)

    def test_a_save_keeps_the_choice_made_before_the_variable(self):
        config = self.get_config()  # enable_480p shown off, stored on
        self.put_config(config)
        self.assertEqual(self.stored()['transcoding']['enable_480p'], True)

    def test_transcode_runs_skip_left_out_qualities(self):
        from fireshare.transcode_qualities import enabled_heights
        with self.app.app_context():
            self.assertEqual(enabled_heights({'enable_480p': True}), [1080, 720])

    def test_crop_and_tone_map_rebuilds_do_not_remake_left_out_qualities(self):
        from fireshare.api.video import _wanted_heights
        paths = self.app.config['PATHS']
        video = SimpleNamespace(height=2160, edit=None, played_size=(3840, 2160))
        with self.app.app_context():
            # A video transcoded to 480p before the variable was set.
            self.store_transcoding(auto_transcode=True)
            self.assertEqual(_wanted_heights(video, paths, True, True, False), [720, 1080])
            self.store_transcoding(auto_transcode=False)
            self.assertEqual(_wanted_heights(video, paths, True, False, False), [])


class NoQualitiesServerTest(_AppTestCase):
    env = {'TRANSCODE_QUALITIES': 'none'}

    def test_offers_and_makes_nothing(self):
        from fireshare.api.video import _wanted_heights
        from fireshare.transcode_qualities import enabled_heights
        config = self.get_config()
        self.assertEqual(config['transcoding_status']['qualities'], [])
        self.assertFalse(any(config['transcoding'][f'enable_{h}p'] for h in TRANSCODE_HEIGHTS))
        with self.app.app_context():
            self.assertEqual(enabled_heights({}), [])
            video = SimpleNamespace(height=2160, edit=None, played_size=(3840, 2160))
            self.assertEqual(_wanted_heights(video, self.app.config['PATHS'], True, True, True), [])


class InvalidValueTest(unittest.TestCase):
    def test_refuses_to_start(self):
        tmp = tempfile.mkdtemp(prefix='fireshare-test-')
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        env = {'DATA_DIRECTORY': tmp, 'VIDEO_DIRECTORY': tmp, 'PROCESSED_DIRECTORY': tmp,
               'TRANSCODE_QUALITIES': '1080p,4k'}
        from fireshare import create_app
        with mock.patch.dict(os.environ, env), mock.patch.object(tempfile, 'tempdir', tmp):
            with self.assertRaises(SystemExit):
                create_app()


if __name__ == '__main__':
    unittest.main()
