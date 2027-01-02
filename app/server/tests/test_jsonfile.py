"""Tests for write_json_atomic and for the startup check of config.json, which
replaces the file it has just read.

Run from app/server, with the server's requirements installed:

    python -m unittest discover -s tests
"""
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fireshare.jsonfile import write_json_atomic


class WriteJsonAtomicTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix='fireshare-test-'))
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)

    def test_the_file_is_replaced_and_nothing_else_is_left(self):
        path = self.dir / 'state.json'
        path.write_text('{"old": true}')
        write_json_atomic(path, {'new': [1, 2]})
        self.assertEqual(json.loads(path.read_text()), {'new': [1, 2]})
        self.assertEqual(os.listdir(self.dir), ['state.json'])

    def test_indent_is_passed_on(self):
        path = self.dir / 'config.json'
        write_json_atomic(str(path), {'a': 1}, indent=2)
        self.assertEqual(path.read_text(), '{\n  "a": 1\n}')

    def test_a_failed_write_keeps_the_old_file_and_cleans_up(self):
        path = self.dir / 'state.json'
        path.write_text('{"old": true}')
        with self.assertRaises(TypeError):
            write_json_atomic(path, {'bad': object()})
        self.assertEqual(json.loads(path.read_text()), {'old': True})
        self.assertEqual(os.listdir(self.dir), ['state.json'])


class UpdateConfigTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix='fireshare-test-'))
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.path = self.dir / 'config.json'
        patcher = mock.patch.dict(os.environ, {'IMAGE_DEFAULTS_PRIVATE': ''})
        patcher.start()
        self.addCleanup(patcher.stop)

    def update(self):
        from fireshare import update_config
        update_config(self.path)
        return json.loads(self.path.read_text())

    def test_a_fresh_install_gets_the_defaults_and_the_wizard(self):
        config = self.update()
        self.assertIn('app_config', config)
        self.assertEqual(config['setup_wizard'], {'status': 'pending'})

    def test_saved_values_are_kept_and_missing_ones_filled_in(self):
        self.path.write_text(json.dumps({'app_config': {'admin_upload_folder_name': 'Inbox',
                                                        'video_defaults': {'private': False}}}))
        config = self.update()
        self.assertEqual(config['app_config']['admin_upload_folder_name'], 'Inbox')
        self.assertIn('public_upload_folder_name', config['app_config'])
        self.assertEqual(config['app_config']['image_defaults'], {'private': False})
        self.assertEqual(config['setup_wizard'], {'status': 'dismissed'})

    def test_a_saved_list_stays_as_it_is_over_restarts(self):
        for chosen in (['use_rooms'], []):
            self.path.write_text(json.dumps({'app_config': {'signup_permissions': chosen}}))
            self.update()
            self.assertEqual(self.update()['app_config']['signup_permissions'], chosen)

    def test_a_damaged_file_is_backed_up_and_reset(self):
        self.path.write_text('{not json')
        config = self.update()
        self.assertIn('app_config', config)
        self.assertEqual((self.dir / 'config.json.bak').read_text(), '{not json')
        self.assertEqual(sorted(os.listdir(self.dir)), ['config.json', 'config.json.bak'])


if __name__ == '__main__':
    unittest.main()
