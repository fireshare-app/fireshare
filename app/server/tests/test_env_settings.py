"""Tests for the environment variables that lock a setting or set its default
(fireshare/env_settings.py).

Run from app/server, with the server's requirements installed:

    python -m unittest discover -s tests
"""
import io
import json
import os
import unittest
from unittest import mock

from fireshare import env_settings
from fireshare.constants import DEFAULT_CONFIG, default_config
from apptest import AppTestCase


def _leaves(config, prefix=()):
    for key, value in config.items():
        if isinstance(value, dict) and value:
            yield from _leaves(value, prefix + (key,))
        else:
            yield prefix + (key,)


class ParseTest(unittest.TestCase):
    def test_booleans_take_the_usual_spellings(self):
        for raw in ('true', 'TRUE', ' 1 ', 'yes', 'on'):
            self.assertIs(env_settings.parse_bool(raw), True, raw)
        for raw in ('false', 'False', '0', 'no', ' off '):
            self.assertIs(env_settings.parse_bool(raw), False, raw)
        for raw in ('ture', '2', 'maybe'):
            with self.assertRaises(ValueError, msg=raw):
                env_settings.parse_bool(raw)

    def test_unset_or_blank_is_unset(self):
        setting = env_settings.BY_VAR['ALLOW_PUBLIC_UPLOAD']
        self.assertIsNone(setting.read({}))
        self.assertIsNone(setting.read({'ALLOW_PUBLIC_UPLOAD': '  '}))

    def test_choices_folders_json_and_sidebar(self):
        read = lambda var, raw: env_settings.BY_VAR[var].read({var: raw})
        self.assertEqual(read('DEFAULT_QUALITY', '720P'), '720p')
        self.assertEqual(read('ENCODER_PREFERENCE', 'av1'), 'av1')
        self.assertEqual(read('TONEMAP_DEFAULT', 'hable'), 'hable')
        self.assertEqual(read('PUBLIC_UPLOAD_FOLDER_NAME', ' visitors '), 'visitors')
        self.assertEqual(read('GENERIC_WEBHOOK_PAYLOAD', '{"a": 1}'), {'a': 1})
        self.assertEqual(read('SIDEBAR_PAGES', 'videos, games,videos'), ['videos', 'games'])
        self.assertEqual(read('SIDEBAR_PAGES', 'none'), [])
        for var, raw in (('DEFAULT_QUALITY', '4k'), ('ENCODER_PREFERENCE', 'hevc'),
                         ('TONEMAP_DEFAULT', 'magic'), ('PUBLIC_UPLOAD_FOLDER_NAME', '../etc'),
                         ('GENERIC_WEBHOOK_PAYLOAD', '[1]'), ('GENERIC_WEBHOOK_PAYLOAD', '{'),
                         ('SIDEBAR_PAGES', 'videos,settings')):
            with self.assertRaises(ValueError, msg=f'{var}={raw}'):
                read(var, raw)

    def test_validate_names_each_bad_variable(self):
        errors = env_settings.validate({'ALLOW_PUBLIC_UPLOAD': 'ture', 'AUTOPLAY': 'yes',
                                        'DEFAULT_QUALITY': '4k'})
        self.assertEqual(len(errors), 2)
        self.assertTrue(errors[0].startswith('ALLOW_PUBLIC_UPLOAD:'), errors)
        self.assertTrue(errors[1].startswith('DEFAULT_QUALITY:'), errors)
        self.assertEqual(env_settings.validate({}), [])

    def test_every_setting_has_a_variable(self):
        covered = {s.path for s in env_settings.SETTINGS}
        # Kept in config.json for old installs, but nothing reads them any more, and the
        # sidebar ones are all held by SIDEBAR_PAGES.
        unused = {('ui_config', k) for k in ('show_my_videos', 'show_public_videos', 'show_public_upload',
                                             'show_games', 'show_images')}
        # Live transcoding's settings have their LIVE_TRANSCODE_* variables in live_transcode.py.
        from fireshare.live_transcode import SETTING_ENV
        live = {('transcoding', k) for k in SETTING_ENV}
        missing = set(_leaves(DEFAULT_CONFIG)) - covered - unused - live
        self.assertEqual(missing, set())

    def test_variable_names_are_unique(self):
        names = [s.var for s in env_settings.SETTINGS]
        self.assertEqual(len(names), len(set(names)))


class PrecedenceTest(unittest.TestCase):
    stored = {
        'app_config': {'allow_public_upload': True, 'video_defaults': {'private': False}},
        'ui_config': {'autoplay': False},
    }

    def test_a_locking_variable_wins_over_the_file(self):
        env = {'ALLOW_PUBLIC_UPLOAD': 'false', 'AUTOPLAY': 'on', 'RSS_TITLE': 'Clips'}
        result = env_settings.apply(self.stored, env)
        self.assertIs(result['app_config']['allow_public_upload'], False)
        self.assertIs(result['ui_config']['autoplay'], True)
        self.assertEqual(result['rss_config'], {'title': 'Clips'})
        # The file's copy is untouched.
        self.assertIs(self.stored['app_config']['allow_public_upload'], True)

    def test_unset_leaves_the_file_as_it_is(self):
        self.assertEqual(env_settings.apply(self.stored, {}), self.stored)

    def test_a_default_only_variable_does_not_override(self):
        result = env_settings.apply(self.stored, {'VIDEO_DEFAULTS_PRIVATE': 'true'})
        self.assertIs(result['app_config']['video_defaults']['private'], False)

    def test_a_default_only_variable_sets_the_default(self):
        with mock.patch.dict(os.environ, {'VIDEO_DEFAULTS_PRIVATE': 'false', 'IMAGE_DEFAULTS_PRIVATE': 'no'}):
            defaults = default_config()
        self.assertIs(defaults['app_config']['video_defaults']['private'], False)
        self.assertIs(defaults['app_config']['image_defaults']['private'], False)
        self.assertIs(DEFAULT_CONFIG['app_config']['video_defaults']['private'], True)

    def test_sidebar_pages_writes_the_list_and_the_old_flags(self):
        ui = env_settings.apply({}, {'SIDEBAR_PAGES': 'games,videos'})['ui_config']
        self.assertEqual([p['key'] for p in ui['sidebar_pages'] if p['enabled']], ['games', 'videos'])
        self.assertEqual(len(ui['sidebar_pages']), len(env_settings.SIDEBAR_PAGES))
        self.assertIs(ui['show_games'], True)
        self.assertIs(ui['show_home'], False)

    def test_locks_lists_locking_variables_only(self):
        locks = env_settings.locks({'ALLOW_PUBLIC_UPLOAD': 'false', 'VIDEO_DEFAULTS_PRIVATE': 'true',
                                    'AUTOPLAY': ''})
        self.assertEqual(locks, {'app_config.allow_public_upload':
                                 {'source': 'env', 'variable': 'ALLOW_PUBLIC_UPLOAD'}})

    def test_keep_locked_puts_back_the_stored_value(self):
        env = {'ALLOW_PUBLIC_UPLOAD': 'false', 'AUTOPLAY': 'true'}
        submitted = {'app_config': {'allow_public_upload': False, 'require_login_to_browse': True},
                     'ui_config': {'autoplay': True}}
        kept = env_settings.keep_locked(submitted, self.stored, env)
        self.assertIs(kept['app_config']['allow_public_upload'], True)
        self.assertIs(kept['app_config']['require_login_to_browse'], True)
        self.assertIs(kept['ui_config']['autoplay'], False)


class SettingsApiTest(AppTestCase):
    env = {'ALLOW_PUBLIC_UPLOAD': 'false', 'AUTOPLAY': 'true', 'STEAMGRIDDB_API_KEY': 'secret-key',
           'VIDEO_DEFAULTS_PRIVATE': 'false'}

    def stored(self):
        return json.loads((self.data / 'config.json').read_text())

    def store(self, **app_config):
        config = self.stored()
        config['app_config'].update(app_config)
        (self.data / 'config.json').write_text(json.dumps(config))

    def test_the_variables_never_reach_config_json(self):
        config = self.stored()
        self.assertIs(config['app_config']['allow_public_upload'], True)
        self.assertIs(config['ui_config']['autoplay'], False)
        self.assertEqual(config['integrations']['steamgriddb_api_key'], '')
        # A default-only variable does: it is the value a new install starts with.
        self.assertIs(config['app_config']['video_defaults']['private'], False)

    def test_settings_get_the_effective_values_and_the_locked_list(self):
        self.login()
        config = self.client.get('/api/admin/config').get_json()
        self.assertIs(config['app_config']['allow_public_upload'], False)
        self.assertIs(config['ui_config']['autoplay'], True)
        self.assertEqual(config['locked']['app_config.allow_public_upload'],
                         {'source': 'env', 'variable': 'ALLOW_PUBLIC_UPLOAD'})
        self.assertIn('ui_config.autoplay', config['locked'])
        self.assertNotIn('app_config.video_defaults.private', config['locked'])
        # The key itself is the deployment's and is not sent.
        self.assertNotIn('secret-key', json.dumps(config))
        self.assertTrue(config['integrations']['steamgriddb_api_key'])

    def test_public_config_has_the_effective_values(self):
        config = self.client.get('/api/config').get_json()
        self.assertIs(config['allow_public_upload'], False)
        self.assertIs(config['autoplay'], True)
        self.assertIs(config['steamgriddb_configured'], True)

    def test_a_save_cannot_change_a_locked_setting(self):
        self.login()
        config = self.client.get('/api/admin/config').get_json()
        config['app_config']['allow_public_upload'] = True
        config['ui_config']['autoplay'] = False
        config['app_config']['require_login_to_browse'] = True
        response = self.client.put('/api/admin/config', json={'config': config})
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        stored = self.stored()
        # The stored values are kept as they were, not replaced by what was shown...
        self.assertIs(stored['app_config']['allow_public_upload'], True)
        self.assertIs(stored['ui_config']['autoplay'], False)
        self.assertEqual(stored['integrations']['steamgriddb_api_key'], '')
        # ...the rest is saved, and what the page added is not.
        self.assertIs(stored['app_config']['require_login_to_browse'], True)
        self.assertNotIn('locked', stored)
        self.assertNotIn('transcoding_status', stored)
        # And the server still answers with the variable's value.
        self.assertIs(self.client.get('/api/admin/config').get_json()['app_config']['allow_public_upload'], False)

    def test_public_uploads_are_refused_when_locked_off(self):
        self.store(allow_public_upload=True)
        video = self.client.post('/api/upload/public', data={'file': (io.BytesIO(b'x'), 'clip.mp4')},
                                 content_type='multipart/form-data')
        self.assertEqual(video.status_code, 401)
        chunked = self.client.post('/api/uploadChunked/public', data={
            'blob': (io.BytesIO(b'x'), 'clip.mp4'), 'chunkPart': '1', 'totalChunks': '1',
            'checkSum': 'abc', 'fileSize': '1'}, content_type='multipart/form-data')
        self.assertEqual(chunked.status_code, 401)
        image = self.client.post('/api/upload/image/public', data={'file': (io.BytesIO(b'x'), 'shot.png')},
                                 content_type='multipart/form-data')
        self.assertEqual(image.status_code, 401)
        self.assertEqual(list(self.videos.rglob('*.mp4')), [])
        self.assertEqual(list(self.images.rglob('*.png')), [])


class PublicFolderAndGameTagLockTest(AppTestCase):
    env = {'ALLOW_PUBLIC_FOLDER_SELECTION': 'false', 'ALLOW_PUBLIC_GAME_TAG': 'false'}

    def test_folder_list_and_game_tagging_are_refused(self):
        config = json.loads((self.data / 'config.json').read_text())
        self.assertIs(config['app_config']['allow_public_folder_selection'], True)
        self.assertIs(config['app_config']['allow_public_game_tag'], True)
        self.assertEqual(self.client.get('/api/upload-folders/public').status_code, 403)
        from fireshare.api.helpers import public_game_tagging_enabled
        with self.app.test_request_context():
            self.assertIs(public_game_tagging_enabled(), False)


class PublicUploadUnlockedTest(AppTestCase):
    """The same request goes through when no variable holds the setting, so the refusals
    above are the variable's doing."""

    def test_config_json_decides_without_the_variable(self):
        os.environ.pop('ALLOW_PUBLIC_UPLOAD', None)
        with mock.patch('fireshare.api.upload._launch_scan_video'):
            response = self.client.post('/api/upload/public',
                                        data={'file': (io.BytesIO(b'video'), 'clip.mp4')},
                                        content_type='multipart/form-data')
        self.assertEqual(response.status_code, 201, response.get_data(as_text=True))


class BadValueTest(AppTestCase):
    env = {'ALLOW_PUBLIC_UPLOAD': 'ture'}

    def make_app(self):
        with self.assertRaises(SystemExit):
            super().make_app()
        # setUp goes on to make a database; give it an app that starts.
        os.environ.pop('ALLOW_PUBLIC_UPLOAD')
        return super().make_app()

    def test_the_server_refuses_to_start(self):
        pass  # make_app asserted it


if __name__ == '__main__':
    unittest.main()
