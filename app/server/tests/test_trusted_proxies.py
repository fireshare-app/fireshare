"""Tests for how many proxies are trusted for a visitor's address (ip_whitelist.py):
the setting, the variable that locks it, and what Settings refuses.

Run from app/server, with the server's requirements installed:

    python -m unittest discover -s tests
"""
import json
import unittest

from apptest import AppTestCase

# What gunicorn sees behind the bundled nginx and one more proxy.
VIA = {'X-Forwarded-For': '6.6.6.6, 203.0.113.5, 172.18.0.1'}


class Base(AppTestCase):
    def setUp(self):
        super().setUp()
        self.login()

    def save(self, proxies):
        config = self.client.get('/api/admin/config').get_json()
        config['app_config']['trusted_proxies'] = proxies
        return self.client.put('/api/admin/config', json={'config': config}, headers=VIA)

    def seen(self):
        summary = self.client.get('/api/admin/client-address', headers=VIA).get_json()
        return summary['addresses'][min(summary['trusted_proxies'], len(summary['addresses']) - 1)]

    def client_ip(self):
        from fireshare.ip_whitelist import get_client_ip
        with self.app.test_request_context(headers=VIA, environ_base={'REMOTE_ADDR': '127.0.0.1'}):
            return get_client_ip()


class SettingTest(Base):
    env = {'ENVIRONMENT': 'production'}

    def test_the_setting_picks_the_address_at_once(self):
        self.assertEqual(self.client_ip(), '172.18.0.1')
        self.assertEqual(self.save(2).status_code, 200)
        self.assertEqual(self.client_ip(), '203.0.113.5')
        self.assertEqual(self.seen(), '203.0.113.5')
        self.assertEqual(self.save(None).status_code, 200)
        self.assertEqual(self.client_ip(), '172.18.0.1')

    def test_more_than_there_are_takes_the_furthest(self):
        self.save(9)
        self.assertEqual(self.client_ip(), '6.6.6.6')

    def test_refuses_what_is_not_a_count(self):
        for value in (-1, 1.5, '2', True):
            self.assertEqual(self.save(value).status_code, 400, value)
        self.assertEqual(self.client_ip(), '172.18.0.1')

    def test_a_damaged_file_keeps_the_last_number(self):
        self.save(2)
        self.assertEqual(self.client_ip(), '203.0.113.5')
        (self.data / 'config.json').write_text('{')
        self.assertEqual(self.client_ip(), '203.0.113.5')


class WizardTest(Base):
    def test_the_step_can_be_saved_and_is_offered(self):
        state = self.client.put('/api/admin/setup', json={
            'status': 'in_progress', 'step': 'proxies', 'done': ['proxies']}).get_json()
        self.assertEqual((state['step'], state['done']), ('proxies', ['proxies']))
        self.assertIs(state['proxies_locked'], False)


class ViewerTest(Base):
    env = {'ENVIRONMENT': 'production'}

    def viewer(self):
        from fireshare.ip_whitelist import get_viewer_ip
        with self.app.test_request_context(headers=VIA, environ_base={'REMOTE_ADDR': '127.0.0.1'}):
            return get_viewer_ip()

    def test_views_take_the_furthest_until_a_number_is_chosen(self):
        self.assertEqual(self.viewer(), '6.6.6.6')
        self.save(2)
        self.assertEqual(self.viewer(), '203.0.113.5')


class LockedTest(Base):
    env = {'TRUSTED_PROXIES': '2', 'LOGIN_IP_WHITELIST_TRUSTED_PROXIES': '1'}
    variable = 'TRUSTED_PROXIES'

    def test_the_variable_wins(self):
        self.assertEqual(self.save(1).status_code, 200)
        self.assertEqual(self.client_ip(), '203.0.113.5')
        self.assertIsNone(json.loads((self.data / 'config.json').read_text())['app_config']['trusted_proxies'])
        locked = self.client.get('/api/admin/config').get_json()['locked']
        self.assertEqual(locked['app_config.trusted_proxies']['variable'], self.variable)

    def test_the_wizard_is_told(self):
        state = self.client.put('/api/admin/setup', json={'status': 'in_progress'}).get_json()
        self.assertIs(state['proxies_locked'], True)


class OldNameTest(LockedTest):
    env = {'LOGIN_IP_WHITELIST_TRUSTED_PROXIES': '2', 'TRUSTED_PROXIES': ''}
    variable = 'LOGIN_IP_WHITELIST_TRUSTED_PROXIES'


class WhitelistTest(Base):
    env = {'LOGIN_IP_WHITELIST': '127.0.0.1,203.0.113.5'}

    def test_refuses_a_number_that_locks_the_admin_out(self):
        refused = self.save(1)
        self.assertEqual(refused.status_code, 400)
        self.assertIn('172.18.0.1', refused.get_data(as_text=True))
        self.assertEqual(self.save(2).status_code, 200)


if __name__ == '__main__':
    unittest.main()
