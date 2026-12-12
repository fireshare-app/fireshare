"""Tests that "Require login to browse" stays on when config.json can't be read.

Run from app/server, with the server's requirements installed:

    python -m unittest discover -s tests
"""
import json
from unittest import mock

from apptest import AppTestCase

HALF_WRITTEN = '{"app_config": {"require_login_to_br'


class BrowseGateTest(AppTestCase):
    def setUp(self):
        super().setUp()
        from fireshare.api import decorators
        self._patch(mock.patch.dict(decorators._browse_setting_cache, {'mtime': None, 'value': None}))
        self.config_path = self.data / 'config.json'
        self.good_config = json.loads(self.config_path.read_text())
        self.mtime = 1_700_000_000

    def write(self, text):
        """config.json as it stands, with a new modified time, as after any write."""
        import os
        self.mtime += 10
        self.config_path.write_text(text)
        os.utime(self.config_path, (self.mtime, self.mtime))

    def set_gate(self, on):
        self.good_config['app_config']['require_login_to_browse'] = on
        self.write(json.dumps(self.good_config))

    def gate(self):
        from fireshare.api.decorators import browse_requires_login
        with self.app.app_context():
            return browse_requires_login()

    def test_follows_the_setting(self):
        self.set_gate(True)
        self.assertTrue(self.gate())
        self.set_gate(False)
        self.assertFalse(self.gate())

    def test_a_half_written_file_keeps_the_last_answer(self):
        self.set_gate(True)
        self.assertTrue(self.gate())
        self.write(HALF_WRITTEN)
        self.assertTrue(self.gate())
        self.set_gate(False)
        self.assertFalse(self.gate())
        self.write(HALF_WRITTEN)
        self.assertFalse(self.gate())

    def test_closed_when_nothing_has_been_read_yet(self):
        self.write(HALF_WRITTEN)
        self.assertTrue(self.gate())

    def test_a_failed_read_is_tried_again(self):
        self.write(HALF_WRITTEN)
        self.gate()
        # The write finishes within the same tick of the clock.
        self.mtime -= 10
        self.set_gate(False)
        self.assertFalse(self.gate())

    def test_listings_stay_behind_the_login(self):
        self.set_gate(True)
        self.assertEqual(self.client.get('/api/videos/public').status_code, 401)
        self.write(HALF_WRITTEN)
        self.assertEqual(self.client.get('/api/videos/public').status_code, 401)
