"""Asking for an account, and an administrator approving or denying it."""
import io
import json
import unittest

from apptest import AppTestCase


def picture():
    from PIL import Image
    out = io.BytesIO()
    Image.new('RGB', (40, 20), 'red').save(out, 'PNG')
    out.seek(0)
    return out


class AccountRequestTest(AppTestCase):
    def setUp(self):
        super().setUp()
        from fireshare import login_throttle
        login_throttle.reset()
        self.addCleanup(login_throttle.reset)
        self.allow(True)
        self.visitor = self.app.test_client()

    def allow(self, on):
        path = self.data / 'config.json'
        config = json.loads(path.read_text())
        config['app_config']['allow_account_requests'] = on
        path.write_text(json.dumps(config))

    def ask(self, username='newbie', password='long enough', ip='203.0.113.5', **more):
        return self.visitor.post('/api/account/request', data={'username': username, 'password': password, **more},
                                 content_type='multipart/form-data', environ_base={'REMOTE_ADDR': ip})

    def sign_in(self, username='newbie', password='long enough'):
        return self.app.test_client().post('/api/login', json={'username': username, 'password': password})

    def waiting(self):
        return self.client.get('/api/admin/account-requests').get_json()['requests']

    def test_it_is_off_unless_turned_on(self):
        from fireshare.constants import DEFAULT_CONFIG
        self.assertFalse(DEFAULT_CONFIG['app_config']['allow_account_requests'])
        self.assertTrue(self.visitor.get('/api/config').get_json()['account_requests'])
        self.allow(False)
        self.assertFalse(self.visitor.get('/api/config').get_json()['account_requests'])
        self.assertEqual(self.ask().status_code, 403)

    def test_an_approved_request_becomes_the_account_asked_for(self):
        response = self.ask(display_name='New Person', bio='Hello', file=(picture(), 'me.png'))
        self.assertEqual(response.status_code, 201, response.get_data(as_text=True))
        refused = self.sign_in()
        self.assertEqual(refused.status_code, 403)
        self.assertIn('approve', refused.get_data(as_text=True))
        self.assertEqual(self.visitor.get('/api/users/newbie/profile').status_code, 404)

        self.login()
        self.assertEqual(self.client.get('/api/loggedin').get_json()['account_requests_waiting'], 1)
        waiting, = self.waiting()
        self.assertEqual((waiting['username'], waiting['display_name'], waiting['bio']),
                         ('newbie', 'New Person', 'Hello'))
        self.assertNotIn('password', waiting)
        self.assertEqual(self.client.get(waiting['avatar_url']).mimetype, 'image/webp')

        response = self.client.post(f"/api/admin/account-requests/{waiting['id']}/approve",
                                    json={'permissions': ['upload', 'admin']})
        self.assertEqual(response.status_code, 201)
        user = response.get_json()['user']
        self.assertFalse(user['admin'])
        self.assertEqual(user['permissions'], ['upload'])
        self.assertEqual(self.waiting(), [])
        self.assertEqual(self.sign_in().status_code, 200)
        self.assertEqual(self.visitor.get('/api/users/newbie/avatar').status_code, 200)

    def test_a_denied_request_is_gone_and_can_be_made_again(self):
        self.ask()
        self.login()
        waiting, = self.waiting()
        self.assertEqual(self.client.delete(f"/api/admin/account-requests/{waiting['id']}").status_code, 200)
        self.assertEqual(self.waiting(), [])
        self.assertEqual(self.sign_in().status_code, 401)
        self.assertEqual(self.ask().status_code, 201)

    def test_only_the_right_password_is_told_of_the_wait(self):
        self.ask()
        self.assertEqual(self.sign_in(password='something else').status_code, 401)

    def test_a_taken_name_is_refused_in_any_case(self):
        self.assertEqual(self.ask('Owner').status_code, 409)
        self.ask('newbie')
        self.assertEqual(self.ask('NewBie').status_code, 409)

    def test_bad_details_are_refused(self):
        self.assertEqual(self.ask('a/b').status_code, 400)
        self.assertEqual(self.ask(password='short').status_code, 400)
        self.assertEqual(self.ask(file=(io.BytesIO(b'not a picture'), 'me.png')).status_code, 400)

    def test_approving_a_name_taken_since_is_refused(self):
        self.ask()
        self.add_user('Newbie')
        self.login()
        waiting, = self.waiting()
        response = self.client.post(f"/api/admin/account-requests/{waiting['id']}/approve", json={})
        self.assertEqual(response.status_code, 409)
        self.assertEqual(len(self.waiting()), 1)

    def test_one_address_can_only_have_a_few_waiting(self):
        self.assertEqual([self.ask(f'person{i}').status_code for i in range(4)], [201, 201, 201, 429])
        self.assertEqual(self.ask('elsewhere', ip='203.0.113.6').status_code, 201)

    def test_going_through_names_is_throttled(self):
        codes = [self.ask('owner').status_code for _ in range(11)]
        self.assertEqual(codes, [409] * 10 + [429])

    def test_only_administrators_see_and_answer_requests(self):
        self.ask()
        self.add_user('member')
        member = self.app.test_client()
        member.post('/api/login', json={'username': 'member', 'password': 'secret'})
        for client, status in ((self.visitor, 401), (member, 403)):
            self.assertEqual(client.get('/api/admin/account-requests').status_code, status)
            self.assertEqual(client.get('/api/admin/account-requests/1/avatar').status_code, status)
            self.assertEqual(client.post('/api/admin/account-requests/1/approve', json={}).status_code, status)
            self.assertEqual(client.delete('/api/admin/account-requests/1').status_code, status)
        self.assertEqual(member.get('/api/loggedin').get_json()['account_requests_waiting'], 0)
        self.assertEqual(member.post('/api/account/request', data={'username': 'two'}).status_code, 400)


class WhitelistedRequestTest(AppTestCase):
    env = {'ALLOW_ACCOUNT_REQUESTS': 'true', 'LOGIN_IP_WHITELIST': '10.0.0.0/8',
           'LOGIN_IP_WHITELIST_TRUSTED_PROXIES': '0'}

    def test_an_address_that_may_not_log_in_can_not_ask(self):
        for ip, status in (('203.0.113.5', 403), ('10.0.0.5', 201)):
            response = self.client.post('/api/account/request', environ_base={'REMOTE_ADDR': ip},
                                        data={'username': 'newbie', 'password': 'long enough'})
            self.assertEqual(response.status_code, status, response.get_data(as_text=True))


if __name__ == '__main__':
    unittest.main()
