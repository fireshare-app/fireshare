"""Tests for AUTO_TRANSCODE_DEFAULT, the env var that sets whether automatic transcoding
starts on or off where config.json doesn't say.

Run from app/server, with the server's requirements installed:

    python -m unittest discover -s tests
"""
import os
import shutil
import tempfile
import unittest
from unittest import mock

from fireshare.constants import (
    DEFAULT_CONFIG,
    auto_transcode_default,
    default_config,
    parse_auto_transcode_default,
)
from test_transcode_qualities import _AppTestCase


class ParseAutoTranscodeDefaultTest(unittest.TestCase):
    def test_unset_or_blank_is_none(self):
        for value in (None, '', '   '):
            self.assertIsNone(parse_auto_transcode_default(value), repr(value))

    def test_reads_the_usual_spellings(self):
        for value in ('true', 'TRUE', ' 1 ', 'yes', 'on'):
            self.assertIs(parse_auto_transcode_default(value), True, value)
        for value in ('false', 'False', '0', 'no', ' off '):
            self.assertIs(parse_auto_transcode_default(value), False, value)

    def test_rejects_anything_else(self):
        for value in ('flase', '2', 'maybe', 'none'):
            with self.assertRaises(ValueError, msg=value):
                parse_auto_transcode_default(value)


class DefaultConfigTest(unittest.TestCase):
    def test_unset_keeps_the_built_in_default(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop('AUTO_TRANSCODE_DEFAULT', None)
            self.assertIs(auto_transcode_default(), DEFAULT_CONFIG['transcoding']['auto_transcode'])
            self.assertEqual(default_config(), DEFAULT_CONFIG)

    def test_the_variable_sets_it_without_touching_the_constant(self):
        built_in = DEFAULT_CONFIG['transcoding']['auto_transcode']
        with mock.patch.dict(os.environ, {'AUTO_TRANSCODE_DEFAULT': 'false'}):
            self.assertIs(auto_transcode_default(), False)
            self.assertIs(default_config()['transcoding']['auto_transcode'], False)
        with mock.patch.dict(os.environ, {'AUTO_TRANSCODE_DEFAULT': 'true'}):
            self.assertIs(default_config()['transcoding']['auto_transcode'], True)
        self.assertIs(DEFAULT_CONFIG['transcoding']['auto_transcode'], built_in)


class NewInstallUnsetTest(_AppTestCase):
    def test_starts_on_as_before(self):
        self.assertIsNone(self.app.config['AUTO_TRANSCODE_DEFAULT'])
        self.assertIs(self.stored()['transcoding']['auto_transcode'], True)


class NewInstallOffTest(_AppTestCase):
    env = {'AUTO_TRANSCODE_DEFAULT': 'false'}

    def test_starts_off_and_the_admin_can_turn_it_on(self):
        self.assertIs(self.app.config['AUTO_TRANSCODE_DEFAULT'], False)
        self.assertIs(self.stored()['transcoding']['auto_transcode'], False)
        config = self.get_config()
        self.assertIs(config['transcoding']['auto_transcode'], False)
        config['transcoding']['auto_transcode'] = True
        self.put_config(config)
        self.assertIs(self.stored()['transcoding']['auto_transcode'], True)

    def test_a_restart_keeps_the_admins_choice(self):
        self.store_transcoding(auto_transcode=True)
        from fireshare import create_app
        create_app()
        self.assertIs(self.stored()['transcoding']['auto_transcode'], True)


class ExistingInstallTest(_AppTestCase):
    """An install whose config.json says auto_transcode keeps it, whatever the variable says."""
    env = {'AUTO_TRANSCODE_DEFAULT': 'false'}
    existing_config = {'transcoding': {'auto_transcode': True, 'enable_480p': False}}

    def test_keeps_what_its_settings_say(self):
        stored = self.stored()['transcoding']
        self.assertIs(stored['auto_transcode'], True)
        self.assertIs(stored['enable_480p'], False)
        self.assertIs(stored['enable_720p'], True)  # missing keys are still filled in


class ExistingInstallWithoutTheSettingTest(_AppTestCase):
    """One from before the setting existed gets it from the variable."""
    env = {'AUTO_TRANSCODE_DEFAULT': 'off'}
    existing_config = {'transcoding': {'enable_480p': True}}

    def test_fills_it_in_from_the_variable(self):
        self.assertIs(self.stored()['transcoding']['auto_transcode'], False)


class BadValueTest(unittest.TestCase):
    def test_refuses_to_start(self):
        tmp = tempfile.mkdtemp(prefix='fireshare-test-')
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        env = {'DATA_DIRECTORY': tmp, 'VIDEO_DIRECTORY': tmp, 'PROCESSED_DIRECTORY': tmp,
               'AUTO_TRANSCODE_DEFAULT': 'flase'}
        from fireshare import create_app
        with mock.patch.dict(os.environ, env), mock.patch.object(tempfile, 'tempdir', tmp):
            os.environ.pop('TRANSCODE_QUALITIES', None)
            with self.assertLogs('fireshare', level='ERROR') as logs, self.assertRaises(SystemExit):
                create_app()
        self.assertIn("AUTO_TRANSCODE_DEFAULT has 'flase'", '\n'.join(logs.output))


if __name__ == '__main__':
    unittest.main()
