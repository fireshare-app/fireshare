"""Creating an account without an invite: who may, what the account gets, when one waits for an
administrator though the server is open, and waiting in Hearth until one answers."""
import json
import os
import unittest
from datetime import datetime, timedelta
from unittest import mock

from apptest import AppTestCase

PASSWORD = 'long enough'
HOME, AWAY = '203.0.113.5', '198.51.100.7'


class SignupCase(AppTestCase):
    mode = 'open'

    def setUp(self):
        super().setUp()
        self.set(account_signup=self.mode)
        self.login()

    def set(self, **values):
        path = self.data / 'config.json'
        config = json.loads(path.read_text())
        config['app_config'].update(values)
        path.write_text(json.dumps(config))

    def post(self, path, ip=HOME, device=None, **body):
        headers = {'Authorization': f'Bearer {device}'} if device else {}
        return self.app.test_client().post(path, json=body, headers=headers, environ_base={'REMOTE_ADDR': ip})

    def app_signup(self, username='newbie', ip=HOME, **more):
        return self.post('/api/app/signup', ip, **{'username': username, 'password': PASSWORD, 'device': 'PC', **more})

    def check(self, claim, ip=HOME):
        return self.post('/api/app/signup/check', ip, claim=claim, device_name='PC')

    def website(self, username='newbie', ip=HOME, headers=None, **more):
        return self.app.test_client().post('/api/account/request', data={'username': username, 'password': PASSWORD, **more},
                                           headers=headers, content_type='multipart/form-data', environ_base={'REMOTE_ADDR': ip})

    def waiting(self):
        return self.client.get('/api/admin/account-requests').get_json()['requests']

    def approve(self, permissions=('use_rooms',)):
        request, = self.waiting()
        r = self.client.post(f"/api/admin/account-requests/{request['id']}/approve", json={'permissions': list(permissions)})
        self.assertEqual(r.status_code, 201)
        return r.get_json()['user']

    def user(self, username):
        return next((u for u in self.client.get('/api/admin/users').get_json()['users'] if u['username'] == username), None)

    def change(self, change):
        """change(db, models) in the app's own context, committed."""
        from fireshare import db, models
        with self.app.app_context():
            change(db, models)
            db.session.commit()


class SettingTest(unittest.TestCase):
    def mode(self, app=None, **environ):
        from fireshare import env_settings, signup
        return signup.mode(env_settings.apply({'app_config': app or {}}, environ))

    def test_it_is_off_until_someone_chooses(self):
        from fireshare.constants import DEFAULT_CONFIG
        from fireshare import signup
        self.assertEqual(signup.mode(DEFAULT_CONFIG), 'off')
        for broken in (None, [], {'app_config': None}, {'app_config': {'account_signup': 'yes', 'allow_account_requests': 'yes'}}):
            self.assertEqual(signup.mode(broken), 'off')

    def test_the_setting_from_before_means_approval(self):
        self.assertEqual(self.mode({'allow_account_requests': True}), 'approval')
        self.assertEqual(self.mode({'allow_account_requests': True, 'account_signup': 'off'}), 'off')
        self.assertEqual(self.mode({'account_signup': 'open'}, ALLOW_ACCOUNT_REQUESTS='true'), 'approval')
        self.assertEqual(self.mode({'account_signup': 'open'}, ALLOW_ACCOUNT_REQUESTS='false'), 'off')
        self.assertEqual(self.mode(ALLOW_ACCOUNT_REQUESTS='false', ACCOUNT_SIGNUP='Open'), 'open')

    def test_the_variables(self):
        from fireshare import env_settings, signup
        environ = {'SIGNUP_PERMISSIONS': 'upload, use_rooms', 'SIGNUP_PER_ADDRESS': '3', 'SIGNUP_DAYS': '30', 'SIGNUP_PER_HOUR': '5'}
        config = env_settings.apply({'app_config': {}}, environ)
        self.assertEqual(signup.permissions(config), ['upload', 'use_rooms'])
        self.assertEqual(signup.limits(config), {'signup_per_address': 3, 'signup_days': 30, 'signup_per_hour': 5})
        self.assertEqual(signup.permissions(env_settings.apply({}, {'SIGNUP_PERMISSIONS': 'none'})), [])
        bad = {'ACCOUNT_SIGNUP': 'yes', 'SIGNUP_PERMISSIONS': 'edit_any', 'SIGNUP_PER_ADDRESS': '0', 'SIGNUP_DAYS': '366', 'SIGNUP_PER_HOUR': 'x'}
        self.assertEqual(len(env_settings.validate(bad)), 5)
        self.assertEqual(env_settings.locks({'ALLOW_ACCOUNT_REQUESTS': 'true'})['app_config.account_signup']['variable'], 'ALLOW_ACCOUNT_REQUESTS')

    def test_what_is_never_given(self):
        from fireshare import permissions as perms, signup
        every = {'app_config': {'signup_permissions': list(perms.GRANTABLE_PERMISSIONS)}}
        given = signup.permissions(every)
        for p in (perms.VIEW_PRIVATE, perms.EDIT_ANY, perms.DELETE_ANY, perms.MANAGE_ROOMS, perms.MODERATE_ROOMS, perms.INVITE_PEOPLE):
            self.assertNotIn(p, given)
        self.assertIsNotNone(signup.wrong(every))

    def test_new_accounts_are_uploaders_and_members_who_can_go_live(self):
        from fireshare import permissions as perms, signup
        from fireshare.constants import DEFAULT_CONFIG
        for config in ({}, DEFAULT_CONFIG):
            given = signup.permissions(config)
            self.assertEqual(given, ['upload', 'edit_own', 'delete_own', 'use_rooms', 'write_in_rooms', 'use_voice',
                                     'share_screen', 'private_messages', 'live_stream'])
            self.assertEqual(perms.levels_of(given), {'library': 'uploader', 'hearth': 'member'})


class SavingTest(SignupCase):
    mode = None

    def save(self, **values):
        config = self.client.get('/api/admin/config').get_json()
        config['app_config'].update(values)
        return self.client.put('/api/admin/config', json={'config': config})

    def stored(self):
        return json.loads((self.data / 'config.json').read_text())['app_config']

    def test_saving_keeps_the_setting_from_before_in_step(self):
        for mode, old in (('open', True), ('off', False), ('approval', True)):
            self.assertEqual(self.save(account_signup=mode).status_code, 200)
            self.assertIs(self.stored()['allow_account_requests'], old)
            public = self.app.test_client().get('/api/config').get_json()
            self.assertEqual((public['account_signup'], public['account_requests']), (mode, old))

    def test_what_is_no_choice_is_refused(self):
        for values in ({'account_signup': 'yes'}, {'signup_days': 0}, {'signup_per_address': '2'}, {'signup_per_hour': True},
                       {'signup_permissions': ['view_private']}, {'signup_permissions': 'upload'}):
            self.assertEqual(self.save(**values).status_code, 400, values)

    def test_a_variable_holds_it(self):
        with mock.patch.dict(os.environ, {'ACCOUNT_SIGNUP': 'approval'}):
            self.save(account_signup='open')
            self.assertEqual(self.app.test_client().get('/api/app/info').get_json()['signup'], 'approval')
        self.assertIsNone(self.stored()['account_signup'])

    def test_what_settings_offers_to_give(self):
        offered = self.client.get('/api/admin/signup-permissions').get_json()
        keys = {p['key'] for p in offered['permissions']}
        self.assertIn('upload', keys)
        self.assertFalse(keys & {'view_private', 'edit_any', 'manage_rooms'})
        self.assertEqual([l['key'] for l in offered['levels']['library']], ['none', 'uploader'])
        self.assertEqual([l['key'] for l in offered['levels']['hearth']], ['none', 'member'])
        self.assertEqual(self.app.test_client().get('/api/admin/signup-permissions').status_code, 401)


class OffTest(SignupCase):
    mode = 'off'

    def test_nobody_can(self):
        self.assertEqual(self.app_signup().status_code, 403)
        self.assertEqual(self.website().status_code, 403)
        info = self.app.test_client().get('/api/app/info').get_json()
        self.assertEqual((info['signup'], info['account_requests']), ('off', False))
        self.assertEqual(self.waiting(), [])


class OpenTest(SignupCase):
    def test_hearth_is_signed_in_at_once(self):
        r = self.app_signup(display_name='New Person')
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        self.assertTrue(r.get_json()['token'].startswith('fsd_'))
        self.assertEqual(r.headers['Cache-Control'], 'no-store')
        user = self.user('newbie')
        self.assertEqual((user['name'], user['admin'], user['signup_ip']), ('New Person', False, HOME))
        self.assertEqual(user['permissions'], ['delete_own', 'edit_own', 'live_stream', 'private_messages', 'share_screen',
                                               'upload', 'use_rooms', 'use_voice', 'write_in_rooms'])
        self.assertIsNone(self.user('owner')['signup_ip'])

    def test_it_gets_what_the_administrator_chose_and_nothing_it_asks_for(self):
        self.set(signup_permissions=['upload', 'view_private'])
        self.app_signup(permissions=['edit_any'], admin=True)
        self.assertEqual((self.user('newbie')['permissions'], self.user('newbie')['admin']), (['upload'], False))

    def test_the_website_makes_one_to_sign_in_with(self):
        r = self.website(bio='Hello')
        self.assertEqual((r.status_code, r.get_json()), (201, {'created': True}))
        self.assertNotIn('Set-Cookie', r.headers)
        signed_in = self.app.test_client().post('/api/login', json={'username': 'newbie', 'password': PASSWORD})
        self.assertEqual(signed_in.status_code, 200)

    def test_not_from_another_website(self):
        self.assertEqual(self.website(headers={'Sec-Fetch-Site': 'cross-site'}).status_code, 403)
        self.assertEqual(self.website(headers={'Sec-Fetch-Site': 'same-origin'}).status_code, 201)

    def test_bad_details_and_taken_names(self):
        for field, value in (('username', 'a/b'), ('username', 5), ('password', 'short'), ('password', None), ('display_name', 'x' * 99)):
            r = self.app_signup(**{field: value})
            self.assertEqual((r.status_code, r.get_json()['field']), (400, field))
        self.assertEqual(self.app_signup('Owner').status_code, 409)
        self.set(account_signup='approval')
        self.assertEqual(self.app_signup('waits', ip=AWAY).status_code, 202)
        self.set(account_signup='open')
        self.assertEqual(self.app_signup('Waits').status_code, 409)

    def test_the_next_from_an_address_waits(self):
        self.assertEqual(self.app_signup('first').status_code, 201)
        self.assertEqual(self.app_signup('second').status_code, 202)
        self.assertEqual(self.waiting()[0]['reason'], 'address')
        self.assertEqual(self.app_signup('elsewhere', ip=AWAY).status_code, 201)
        self.change(lambda db, m: m.AccountSignup.query.filter_by(ip=HOME).update({'created_at': datetime.utcnow() - timedelta(days=8)}))
        self.assertEqual(self.app_signup('later').status_code, 201)

    def test_an_ipv6_network_is_one_address(self):
        self.assertEqual(self.app_signup('first', ip='2001:db8:1:2::1').status_code, 201)
        self.assertEqual(self.app_signup('second', ip='2001:db8:1:2:ffff::9').status_code, 202)
        self.assertEqual(self.app_signup('third', ip='2001:db8:1:3::1').status_code, 201)

    def test_more_from_an_address_where_the_administrator_says_so(self):
        self.set(signup_per_address=2)
        self.assertEqual([self.app_signup(f'person{i}').status_code for i in range(3)], [201, 201, 202])

    def test_everyone_waits_in_a_busy_hour(self):
        self.set(signup_per_hour=2)
        self.assertEqual([self.app_signup(f'person{i}', ip=f'192.0.2.{i}').status_code for i in range(3)], [201, 201, 202])
        self.assertEqual(self.waiting()[0]['reason'], 'busy')
        # One an administrator let in is no part of the rush.
        self.approve()
        self.change(lambda db, m: m.AccountSignup.query.filter_by(ip='192.0.2.0').update({'created_at': datetime.utcnow() - timedelta(hours=2)}))
        self.assertEqual(self.app_signup('after', ip=AWAY).status_code, 201)

    def test_two_at_once_are_not_both_the_last_one(self):
        """The limits hold where another request got in between the first look and the account."""
        from fireshare import signup
        real, looks = signup.reason_to_wait, []

        def look(config, ip, now=None):
            looks.append(ip)
            return None if len(looks) == 1 else real(config, ip, now)
        self.app_signup('first')
        with mock.patch.object(signup, 'reason_to_wait', look):
            self.assertEqual(self.app_signup('second').status_code, 202)
        self.assertEqual(len(looks), 2)
        self.assertIsNone(self.user('second'))

    def test_who_was_disabled_or_deleted_is_not_right_back_in(self):
        self.set(signup_per_address=50)
        self.app_signup('trouble')
        url = f"/api/admin/users/{self.user('trouble')['id']}"
        self.client.put(url, json={'disabled': True})
        self.assertEqual(self.app_signup('trouble2').status_code, 202)
        self.assertEqual(self.waiting()[0]['reason'], 'removed')
        self.client.put(url, json={'disabled': False})
        self.assertEqual(self.app_signup('trouble3').status_code, 201)
        self.client.delete(url)
        self.assertEqual(self.app_signup('trouble4').status_code, 202)
        # Nobody is held to it for good.
        self.change(lambda db, m: m.AccountSignup.query.filter_by(user_id=None).update({'removed_at': datetime.utcnow() - timedelta(days=91)}))
        self.app_signup('someone', ip=AWAY)
        self.assertEqual(self.app_signup('trouble5').status_code, 201)

    def test_a_disabled_account_from_an_invite_counts_too(self):
        from fireshare import models
        gone = self.add_user('invited')
        self.change(lambda db, m: db.session.add(models.ServerInviteUse(user_id=gone, ip=HOME, created_at=datetime.utcnow())))
        self.client.put(f'/api/admin/users/{gone}', json={'disabled': True})
        self.assertEqual(self.app_signup().status_code, 202)

    def test_only_a_few_wait_from_one_address(self):
        codes = [self.app_signup(f'person{i}').status_code for i in range(5)]
        self.assertEqual(codes, [201, 202, 202, 202, 429])

    def test_everyone_from_an_address_at_once(self):
        self.set(signup_per_address=2)
        tokens = [self.app_signup(f'person{i}').get_json().get('token') for i in range(3)]
        self.app_signup('bystander', ip=AWAY)
        self.change(lambda db, m: m.User.query.filter_by(username='person1').update({'admin': True}))
        r = self.client.post('/api/admin/account-signups/disable', json={'ip': HOME})
        self.assertEqual(r.get_json(), {'disabled': ['person0'], 'denied': 1})
        self.assertEqual([self.user(n)['disabled'] for n in ('person0', 'person1', 'bystander')], [True, False, False])
        self.assertEqual(self.waiting(), [])
        me = self.app.test_client().get('/api/app/me', headers={'Authorization': f'Bearer {tokens[0]}'})
        self.assertEqual(me.status_code, 401)
        self.assertEqual(self.client.post('/api/admin/account-signups/disable', json={}).status_code, 400)
        self.assertEqual(self.app.test_client().post('/api/admin/account-signups/disable', json={'ip': HOME}).status_code, 401)

    def test_with_the_website_for_administrators_only(self):
        self.set(website_access='admins')
        self.assertEqual(self.app_signup().status_code, 201)
        self.assertEqual(self.website('another', ip=AWAY).status_code, 201)


class ApprovalTest(SignupCase):
    mode = 'approval'

    def ask(self, **more):
        r = self.app_signup(**more)
        self.assertEqual(r.status_code, 202, r.get_data(as_text=True))
        self.assertNotIn('token', r.get_json())
        return r.get_json()['claim']

    def test_hearth_waits_and_is_then_signed_in_once(self):
        claim = self.ask()
        self.assertIsNone(self.user('newbie'))
        self.assertEqual(self.check(claim).get_json(), {'waiting': True})
        self.assertIsNone(self.waiting()[0]['reason'])
        self.assertNotIn(claim, json.dumps(self.waiting()))
        self.approve(['use_rooms', 'upload'])
        r = self.check(claim, ip=AWAY)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json()['me']['permissions'], ['upload', 'use_rooms'])
        gone = self.check(claim)
        # Hearth stops asking at `over`, and not at any 404.
        self.assertEqual((gone.status_code, gone.get_json()['over']), (404, True))

    def test_a_denied_one_is_told(self):
        claim = self.ask()
        self.client.delete(f"/api/admin/account-requests/{self.waiting()[0]['id']}")
        r = self.check(claim)
        self.assertEqual(r.status_code, 404)
        self.assertIn('ask again', r.get_json()['error'])

    def test_it_takes_the_password_where_that_changed_or_two_factor_is_on(self):
        claim = self.ask()
        user = self.approve()
        self.change(lambda db, m: m.User.query.filter_by(id=user['id']).update({'mfa_enabled': True, 'totp_secret': 'x'}))
        self.assertEqual(self.check(claim).get_json(), {'sign_in': True})
        self.change(lambda db, m: m.User.query.filter_by(id=user['id']).update({'mfa_enabled': False, 'totp_secret': None}))
        self.client.post(f"/api/admin/users/{user['id']}/password", json={'password': 'another long one'})
        self.assertEqual(self.check(claim).get_json(), {'sign_in': True})

    def test_a_claim_ends(self):
        claim = self.ask()
        self.approve()
        self.change(lambda db, m: m.AccountSignup.query.update({'claim_until': datetime.utcnow() - timedelta(seconds=1)}))
        self.assertEqual(self.check(claim).status_code, 404)

    def test_a_disabled_or_deleted_account_is_not_signed_in_to(self):
        claim = self.ask()
        user = self.approve()
        self.client.put(f"/api/admin/users/{user['id']}", json={'disabled': True})
        self.assertEqual(self.check(claim).status_code, 404)
        self.client.put(f"/api/admin/users/{user['id']}", json={'disabled': False})
        self.client.delete(f"/api/admin/users/{user['id']}")
        self.assertEqual(self.check(claim).status_code, 404)

    def test_guessing_claims_is_throttled(self):
        for bad in (None, 5, 'fsw_x', 'fsw_' + 'a' * 43):
            self.assertEqual(self.check(bad).status_code, 404)
        codes = {self.check('fsw_' + 'a' * 43).status_code for _ in range(40)}
        self.assertEqual(codes, {404, 429})

    def test_the_administrator_starts_from_the_permissions_for_new_accounts(self):
        self.set(signup_permissions=['upload'])
        self.assertEqual(self.client.get('/api/admin/account-requests').get_json()['default_permissions'], ['upload'])

    def test_denying_everyone_from_an_address(self):
        for i in range(2):
            self.ask(username=f'person{i}')
        self.ask(username='elsewhere', ip=AWAY)
        self.assertEqual(self.client.delete('/api/admin/account-requests', query_string={'ip': HOME}).get_json(), {'denied': 2})
        self.assertEqual([r['username'] for r in self.waiting()], ['elsewhere'])
        self.assertEqual(self.client.delete('/api/admin/account-requests').status_code, 400)


class WithoutHearthTest(SignupCase):
    env = {'ENABLE_HEARTH': 'false'}

    def test_only_the_website_takes_them(self):
        self.assertEqual(self.app_signup().status_code, 404)
        self.assertEqual(self.website().status_code, 201)


class WhitelistTest(SignupCase):
    env = {'LOGIN_IP_WHITELIST': '127.0.0.1,10.0.0.0/8'}

    def test_an_address_that_may_not_log_in_can_not(self):
        self.assertEqual(self.app_signup().status_code, 403)
        self.assertEqual(self.check('fsw_' + 'a' * 43).status_code, 403)
        self.assertEqual(self.app_signup(ip='10.0.0.5').status_code, 201)


if __name__ == '__main__':
    unittest.main()
