"""Tests for Hearth's sign-in, devices and invites (device_tokens.py,
server_invites.py, api/desktop.py).

Run from app/server, with the server's requirements installed:

    python -m unittest discover -s tests
"""
import base64
import io
import json
import os
import re
import threading
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

import pyotp
from apptest import AppTestCase

GOOD_PASSWORD = 'correct horse battery'


class DesktopTestCase(AppTestCase):
    def device(self, name, client=None):
        """Sign in as the app does; returns request arguments that carry the token."""
        r = (client or self.app.test_client()).post(
            '/api/app/login', json={'username': name, 'password': 'secret', 'device': 'PC'})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return {'headers': {'Authorization': f"Bearer {r.json['token']}"}}

    def api(self, method, path, device=None, **kwargs):
        return self.app.test_client().open(path, method=method, **(device or {}), **kwargs)

    def change_user(self, name, **fields):
        from fireshare import db
        from fireshare.models import User
        with self.app.app_context():
            user = User.query.filter_by(username=name).one()
            for key, value in fields.items():
                setattr(user, key, value)
            db.session.commit()


class RouteListTest(DesktopTestCase):
    def test_every_route_is_allowed_or_refused(self):
        from fireshare import device_tokens as d
        rules = list(self.app.url_map.iter_rules())
        undecided = [f'{r.endpoint} {r.rule}' for r in rules if r.endpoint not in d.ALLOWED and not d.refused(r)]
        self.assertEqual(undecided, [], 'Add these to ALLOWED or REFUSED in device_tokens.py')
        both = [r.endpoint for r in rules if r.endpoint in d.ALLOWED and d.refused(r)]
        self.assertEqual(both, [])

    def test_the_lists_name_only_routes_there_are(self):
        from fireshare import device_tokens as d
        there = {r.endpoint for r in self.app.url_map.iter_rules()}
        self.assertEqual(set(d.ALLOWED) - there, set())
        self.assertEqual(d.REFUSED - there, set())

    def test_an_administrators_token_opens_nothing_that_runs_the_server(self):
        admin = self.device('owner')
        for method, path in (('GET', '/api/admin/config'), ('PUT', '/api/admin/config'), ('GET', '/api/admin/users'),
                             ('POST', '/api/admin/users'), ('POST', '/api/admin/reset-database'),
                             ('GET', '/api/admin/files'), ('GET', '/api/account/upload-tokens'),
                             ('POST', '/api/account/upload-tokens'), ('GET', '/api/live-stream/key'),
                             ('POST', '/api/mfa/disable'), ('POST', '/api/account/password'), ('GET', '/api/manual/scan'),
                             ('GET', '/'), ('GET', '/api/no-such-route')):
            r = self.api(method, path, admin, json={} if method != 'GET' else None)
            self.assertEqual(r.status_code, 403, f'{method} {path}')


class SignInTest(DesktopTestCase):
    def test_signing_in_and_out(self):
        self.add_user('sam', ['upload'])
        sam = self.device('sam')
        me = self.api('GET', '/api/app/me', sam).json
        self.assertEqual((me['username'], me['permissions'], me['admin']), ('sam', ['upload'], False))
        self.assertEqual(self.api('POST', '/api/app/logout', sam).status_code, 200)
        r = self.api('GET', '/api/app/me', sam)
        self.assertEqual((r.status_code, r.json['signed_out']), (401, True))

    def test_only_a_hash_of_the_token_is_kept(self):
        sam = self.device('owner')
        token = sam['headers']['Authorization'].split()[1]
        self.assertRegex(token, r'^fsd_[A-Za-z0-9_-]{43}$')
        with self.app.app_context():
            from fireshare.models import AppSession
            row = AppSession.query.one()
            self.assertNotIn(token, [str(v) for v in vars(row).values()])
            self.assertEqual(len(row.token_hash), 64)

    def test_wrong_details_all_answer_alike(self):
        self.add_user('sam')
        self.add_user('gone')
        self.change_user('gone', disabled=True)
        answers = {(r.status_code, r.get_data()) for r in (
            self.api('POST', '/api/app/login', json={'username': u, 'password': p})
            for u, p in (('sam', 'nope'), ('nobody', 'secret'), ('gone', 'secret'), ('sam', None), (['sam'], 'secret')))}
        self.assertEqual(len(answers), 1)
        self.assertEqual(answers.pop()[0], 401)

    def test_guessing_is_stopped(self):
        self.add_user('sam')
        codes = [self.api('POST', '/api/app/login', json={'username': 'sam', 'password': str(i)}).status_code
                 for i in range(12)]
        self.assertEqual(codes, [401] * 10 + [429] * 2)
        self.assertEqual(self.api('POST', '/api/app/login', json={'username': 'sam', 'password': 'secret'}).status_code, 429)

    def test_two_factor_is_asked_for_only_after_the_password(self):
        secret = pyotp.random_base32()
        self.add_user('sam')
        self.change_user('sam', totp_secret=secret, mfa_enabled=True)
        r = self.api('POST', '/api/app/login', json={'username': 'sam', 'password': 'wrong'})
        self.assertNotIn('mfa', r.get_data(as_text=True))
        r = self.api('POST', '/api/app/login', json={'username': 'sam', 'password': 'secret'})
        self.assertTrue(r.json['mfa_required'])
        self.assertNotIn('token', r.json)
        step, code = r.json['step'], pyotp.TOTP(secret).now()
        wrong = '000000' if code != '000000' else '111111'
        self.assertEqual(self.api('POST', '/api/app/login/mfa', json={'step': step, 'code': wrong}).status_code, 401)
        self.assertEqual(self.api('POST', '/api/app/login/mfa', json={'step': step + 'x', 'code': code}).status_code, 401)
        r = self.api('POST', '/api/app/login/mfa', json={'step': step, 'code': code})
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json['token'].startswith('fsd_'))
        # The code, and with it the step, is good once.
        self.assertEqual(self.api('POST', '/api/app/login/mfa', json={'step': step, 'code': code}).status_code, 401)

    def test_a_two_factor_step_ends_with_the_password_it_began_with(self):
        secret = pyotp.random_base32()
        self.add_user('sam')
        self.change_user('sam', totp_secret=secret, mfa_enabled=True)
        step = self.api('POST', '/api/app/login', json={'username': 'sam', 'password': 'secret'}).json['step']
        from werkzeug.security import generate_password_hash
        self.change_user('sam', password=generate_password_hash('other', method='pbkdf2:sha256'))
        r = self.api('POST', '/api/app/login/mfa', json={'step': step, 'code': pyotp.TOTP(secret).now()})
        self.assertEqual((r.status_code, r.json['restart']), (401, True))

    def test_what_ends_every_device(self):
        from werkzeug.security import generate_password_hash
        for i, change in enumerate(({'password': generate_password_hash('new', method='pbkdf2:sha256')},
                                    {'totp_secret': 'A' * 32, 'mfa_enabled': True}, {'disabled': True})):
            name = f'user{i}'
            self.add_user(name)
            device = self.device(name)
            self.change_user(name, display_name='Still in')
            self.assertEqual(self.api('GET', '/api/app/me', device).status_code, 200)
            self.change_user(name, **change)
            self.assertEqual(self.api('GET', '/api/app/me', device).status_code, 401, change)
        # Turned back on, the account's old devices stay signed out.
        self.change_user('user2', disabled=False)
        self.assertEqual(self.api('GET', '/api/app/me', device).status_code, 401)

    def test_the_websites_ways_of_changing_a_password_end_them_too(self):
        uid = self.add_user('sam')
        self.login()
        device = self.device('sam')
        self.assertEqual(self.client.post(f'/api/admin/users/{uid}/password', json={'password': GOOD_PASSWORD}).status_code, 200)
        self.assertEqual(self.api('GET', '/api/app/me', device).status_code, 401)

    def test_devices_expire(self):
        from fireshare import db
        from fireshare.models import AppSession
        for change in ({'expires_at': datetime.utcnow() - timedelta(seconds=1)},
                       {'last_used_at': datetime.utcnow() - timedelta(days=61)}):
            device = self.device('owner')
            with self.app.app_context():
                AppSession.query.update(change)
                db.session.commit()
            self.assertEqual(self.api('GET', '/api/app/me', device).status_code, 401)

    def test_a_token_that_is_not_good_is_refused_even_with_a_login_cookie(self):
        self.login()
        for token in ('fsd_' + 'a' * 43, 'fsd_', 'fsd_../../x'):
            r = self.client.get('/api/videos/public', headers={'Authorization': f'Bearer {token}'})
            self.assertEqual(r.status_code, 401, token)

    def test_the_token_counts_and_not_the_cookie_beside_it(self):
        self.login()
        self.add_user('sam')
        sam = self.device('sam')
        self.assertEqual(self.client.get('/api/app/me', **sam).json['username'], 'sam')
        self.assertEqual(self.client.get('/api/admin/users', **sam).status_code, 403)

    def test_a_device_can_end_only_its_own_accounts_devices(self):
        self.add_user('sam')
        sam, sam2, owner = self.device('sam'), self.device('sam'), self.device('owner')
        listed = self.api('GET', '/api/app/sessions', sam).json['devices']
        self.assertEqual((len(listed), sum(d['this'] for d in listed)), (2, 1))
        owners = self.api('GET', '/api/app/sessions', owner).json['devices'][0]['id']
        self.assertEqual(self.api('DELETE', f'/api/app/sessions/{owners}', sam).status_code, 404)
        other = next(d['id'] for d in listed if not d['this'])
        self.assertEqual(self.api('DELETE', f'/api/app/sessions/{other}', sam).status_code, 200)
        self.assertEqual(self.api('GET', '/api/app/me', sam2).status_code, 401)
        self.assertEqual(self.api('GET', '/api/app/me', sam).status_code, 200)
        self.assertEqual(self.api('GET', '/api/app/me', owner).status_code, 200)

    def test_only_from_the_addresses_logins_may_come_from(self):
        code = self.api('POST', '/api/app/invites', self.device('owner'), json={}).json['code']
        from fireshare import ip_whitelist
        with mock.patch.object(ip_whitelist, 'is_ip_permitted', lambda ip: False):
            for path, body in (('login', {'username': 'owner', 'password': 'secret'}), ('login/mfa', {'step': 'x', 'code': '1'}),
                               ('invite/look', {'code': code}), ('invite/accept', {'code': code, 'username': 'newbie', 'password': GOOD_PASSWORD})):
                self.assertEqual(self.api('POST', f'/api/app/{path}', json=body).status_code, 403, path)

    def test_what_a_server_says_to_anyone(self):
        r = self.api('GET', '/api/app/info')
        self.assertEqual(set(r.json), {'fireshare', 'api', 'api_oldest', 'name', 'picture', 'hearth', 'voice', 'signup', 'account_requests'})
        self.assertTrue(1 <= r.json['api_oldest'] <= r.json['api'])
        self.assertEqual((r.json['hearth'], r.json['voice']), ('unset', False))


class ServerNameTest(DesktopTestCase):
    def put(self, device, name):
        return self.api('PUT', '/api/app/server-name', device, json={'name': name})

    def shown(self):
        return self.api('GET', '/api/app/info').json['name']

    def test_an_administrator_names_the_server_in_the_app_only(self):
        owner = self.device('owner')
        before = self.shown()
        self.assertEqual(self.api('GET', '/api/app/server-name', owner).json,
                         {'name': '', 'shown': before, 'default': before, 'locked': False, 'picture': None})
        r = self.put(owner, '  Frag\n House\u200b ')
        self.assertEqual((r.status_code, r.json['name'], self.shown()), (200, 'Frag House', 'Frag House'))
        # The website's own pages keep theirs.
        self.assertNotIn('Frag House', self.api('GET', '/join').get_data(as_text=True))
        self.assertEqual(self.app.config['SHARE_SITE_NAME'], before)
        self.assertEqual(self.put(owner, '').json['shown'], before)

    def test_the_other_settings_stay(self):
        path = self.data / 'config.json'
        before = json.loads(path.read_text())
        self.put(self.device('owner'), 'Frag House')
        after = json.loads(path.read_text())
        self.assertEqual(after.pop('hearth'), before.pop('hearth') | {'server_name': 'Frag House'})
        self.assertEqual(after, before)

    def test_what_is_refused(self):
        owner = self.device('owner')
        for name in (None, 5, 'x' * 49):
            self.assertEqual(self.put(owner, name).status_code, 400, name)
        self.add_user('sam', ['manage_rooms', 'invite_people'])
        self.assertEqual(self.put(self.device('sam'), 'Mine').status_code, 403)
        self.assertEqual(self.put(None, 'Mine').status_code, 401)

    def test_a_variable_holds_it(self):
        owner = self.device('owner')
        with mock.patch.dict('os.environ', {'HEARTH_SERVER_NAME': 'Held'}):
            self.assertEqual(self.shown(), 'Held')
            self.assertTrue(self.api('GET', '/api/app/server-name', owner).json['locked'])
            self.assertEqual(self.put(owner, 'Mine').status_code, 409)


class ServerPictureTest(DesktopTestCase):
    def put(self, device, picture):
        return self.api('PUT', '/api/app/server-picture', device, json={'picture': picture})

    def shown(self):
        return self.api('GET', '/api/app/info').json['picture']

    def png(self, mode='RGBA', color=(255, 0, 0, 0), size=(300, 200)):
        from PIL import Image
        out = io.BytesIO()
        Image.new(mode, size, color).save(out, 'PNG')
        return base64.b64encode(out.getvalue()).decode()

    def test_an_administrator_sets_it_and_takes_it_off(self):
        from PIL import Image
        owner = self.device('owner')
        self.assertIsNone(self.shown())
        r = self.put(owner, self.png())
        self.assertEqual((r.status_code, r.json['picture']), (200, self.shown()))
        kind, data = self.shown().split(',')
        self.assertEqual(kind, 'data:image/webp;base64')
        image = Image.open(io.BytesIO(base64.b64decode(data)))
        # Square, and a logo's empty parts stay empty.
        self.assertEqual((image.size, image.mode), ((160, 160), 'RGBA'))
        self.assertEqual(self.api('GET', '/api/app/server-name', owner).json['picture'], self.shown())
        # The page an invite opens shows it, which its policy has to allow.
        code = self.api('POST', '/api/app/invites', owner, json={}).json['code']
        look = lambda: self.api('POST', '/api/app/invite/look', json={'code': code}).json['picture']
        self.assertEqual(look(), self.shown())
        self.assertIn("img-src 'self' data:;", self.api('GET', '/join').headers['Content-Security-Policy'])
        self.assertEqual(self.api('DELETE', '/api/app/server-picture', owner).json, {'picture': None})
        self.assertIsNone(self.shown())
        self.assertIsNone(look())
        self.assertEqual(self.api('DELETE', '/api/app/server-picture', owner).status_code, 200)

    def test_what_is_refused(self):
        owner = self.device('owner')
        for picture in (None, 5, '', 'not base64!', base64.b64encode(b'<svg/>').decode(), 'A' * (3 * 1024 * 1024)):
            self.assertEqual(self.put(owner, picture).status_code, 400, str(picture)[:20])
        self.add_user('sam', ['manage_rooms', 'invite_people'])
        self.assertEqual(self.put(self.device('sam'), self.png()).status_code, 403)
        self.assertEqual(self.put(None, self.png()).status_code, 401)
        self.assertIsNone(self.shown())


class OwnPictureTest(DesktopTestCase):
    def png(self, size=(1200, 700)):
        from PIL import Image
        out = io.BytesIO()
        Image.new('RGB', size, (200, 30, 40)).save(out, 'PNG')
        return base64.b64encode(out.getvalue()).decode()

    def test_a_picture_and_a_banner(self):
        self.add_user('sam', [])
        sam = self.device('sam')
        for what, url, off in (('my-picture', 'avatar_url', 'avatar'), ('my-banner', 'banner_url', 'banner')):
            r = self.api('PUT', f'/api/app/{what}', sam, json={'picture': self.png()})
            self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
            first = r.json[url]
            self.assertTrue(first)
            # Another address each time, or the old one would stay on people's screens.
            self.assertNotEqual(self.api('PUT', f'/api/app/{what}', sam, json={'picture': self.png()}).json[url], first)
            self.assertEqual(self.api('DELETE', f'/api/account/{off}', sam).json, {url: None})

    def moving(self, kind='GIF', frames=6, ms=100, size=(300, 200)):
        from PIL import Image
        out = io.BytesIO()
        made = [Image.new('RGB', size, (40 * i % 256, 30, 200)) for i in range(frames)]
        made[0].save(out, kind, save_all=True, append_images=made[1:], duration=ms, loop=0)
        return base64.b64encode(out.getvalue()).decode()

    def shown(self, url):
        from PIL import Image
        r = self.app.test_client().get(url)
        self.assertEqual((r.status_code, r.mimetype), (200, 'image/webp'))
        picture = Image.open(io.BytesIO(r.data))
        self.assertEqual(picture.size, (256, 256))
        return getattr(picture, 'n_frames', 1)

    def test_one_that_moves(self):
        self.add_user('sam', [])
        sam = self.device('sam')
        self.assertIn('animated_pictures', self.api('GET', '/api/app/me', sam).json['features'])
        put = lambda picture: self.api('PUT', '/api/app/my-picture', sam, json={'picture': picture}).json['avatar_url']
        for kind in ('GIF', 'PNG', 'WEBP'):
            with self.subTest(kind=kind):
                url = put(self.moving(kind))
                self.assertIn('&animated=1', url)
                # Still, unless it is asked to move.
                self.assertEqual((self.shown(url), self.shown(url + '&play=1')), (1, 6))
        # 50 frames a second are more than an avatar needs, and it takes as long as before.
        url = put(self.moving(frames=10, ms=20))
        self.assertEqual(self.shown(url + '&play=1'), 5)
        # A still one after it: nothing of the old one is left to play.
        url = put(self.png())
        self.assertNotIn('animated', url)
        self.assertEqual(self.shown(url + '&play=1'), 1)
        put(self.moving())
        self.api('DELETE', '/api/account/avatar', sam)
        self.assertEqual(list(Path(self.tmp).rglob('avatars/*')), [])
        self.assertNotIn('animated', put(self.png()))

    def test_one_that_moves_too_much_stands_still(self):
        from fireshare.api import profile
        self.add_user('sam', [])
        sam = self.device('sam')
        for limit, value in (('ANIMATION_MAX_READ', 5), ('ANIMATION_MAX_FRAMES', 5), ('ANIMATION_MAX_PIXELS', 300 * 200 * 5)):
            with self.subTest(limit=limit), mock.patch.object(profile, limit, value):
                url = self.api('PUT', '/api/app/my-picture', sam, json={'picture': self.moving()}).json['avatar_url']
                self.assertNotIn('animated', url)
                self.assertEqual(self.shown(url), 1)

    def test_a_large_one_fits(self):
        self.add_user('sam', [])
        sam = self.device('sam')
        # What comes after a GIF's end isn't kept, but it does count towards its size.
        gif = base64.b64decode(self.moving())
        for size, status in ((5 * 1024 * 1024, 200), (5 * 1024 * 1024 + 1500, 400)):
            sent = base64.b64encode(gif.ljust(size, b'\0')).decode()
            self.assertEqual(self.api('PUT', '/api/app/my-picture', sam, json={'picture': sent}).status_code, status, size)

    def test_what_is_refused(self):
        self.add_user('sam', [])
        sam = self.device('sam')
        for what in ('my-picture', 'my-banner'):
            for picture in (None, 5, 'not base64!', base64.b64encode(b'<svg/>').decode(), 'A' * (3 * 1024 * 1024)):
                self.assertEqual(self.api('PUT', f'/api/app/{what}', sam, json={'picture': picture}).status_code, 400, str(picture)[:20])
            self.assertEqual(self.api('PUT', f'/api/app/{what}', None, json={'picture': self.png()}).status_code, 401)


class InviteTest(DesktopTestCase):
    def setUp(self):
        super().setUp()
        self.add_user('host', ['invite_people', 'permanent_invites', 'upload', 'edit_own', 'use_rooms', 'edit_any', 'manage_rooms'])
        self.host = self.device('host')

    def invite(self, device=None, **body):
        r = self.api('POST', '/api/app/invites', device or self.host, json=body)
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        return r.json

    def accept(self, code, username, password=GOOD_PASSWORD, **kwargs):
        return self.api('POST', '/api/app/invite/accept',
                        json={'code': code, 'username': username, 'password': password, **kwargs})

    def test_names_of_new_accounts_have_limits(self):
        code = self.invite(permissions=['upload'], uses=5)['code']
        for username, shown, field in (('four', None, 'username'), ('a' * 21, None, 'username'),
                                       ('fiver', 'ab', 'display_name'), ('fiver', 'x' * 33, 'display_name')):
            r = self.accept(code, username, display_name=shown)
            self.assertEqual((r.status_code, r.json['field']), (400, field), (username, shown))
        for username, shown in (('fiver', 'abc'), ('b' * 20, 'x' * 32), ('third', '')):
            self.assertEqual(self.accept(code, username, display_name=shown).status_code, 201, (username, shown))

    def test_new_accounts_get_the_hearth_preset(self):
        from fireshare import permissions as perms
        owner, preset = self.device('owner'), set(perms.PRESETS['hearth'])
        listed = self.api('GET', '/api/app/invites', owner).json['may_give']
        self.assertEqual({p['key'] for p in listed if p['default']}, preset)
        for code, username in ((self.invite(owner)['code'], 'first'), (self.invite(owner, link='our-crew')['code'], 'second')):
            r = self.accept(code, username)
            self.assertEqual((r.status_code, set(r.json['me']['permissions'])), (201, preset), username)

    def test_an_invite_makes_an_account_and_signs_it_in(self):
        made = self.invite(permissions=['upload', 'use_rooms'])
        look = self.api('POST', '/api/app/invite/look', json={'code': made['code']})
        self.assertEqual((look.status_code, look.json['from']), (200, 'host'))
        r = self.accept(made['code'], 'newbie', display_name='New')
        self.assertEqual(r.status_code, 201)
        me = self.api('GET', '/api/app/me', {'headers': {'Authorization': f"Bearer {r.json['token']}"}}).json
        self.assertEqual((me['name'], me['admin'], me['permissions']), ('New', False, ['upload', 'use_rooms']))
        listed = self.api('GET', '/api/app/invites', self.host).json['invites']
        self.assertEqual((listed[0]['uses'], listed[0]['accounts']), (1, ['newbie']))
        self.assertNotIn(made['code'], str(listed))

    def test_an_invite_gives_nothing_its_maker_lacks_or_may_never_give(self):
        for permission in ('delete_own', 'edit_any', 'manage_rooms', 'invite_people', 'permanent_invites', 'manage_settings', 'admin'):
            r = self.api('POST', '/api/app/invites', self.host, json={'permissions': ['upload', permission]})
            self.assertEqual(r.status_code, 403, permission)
        # Nor does an administrator's.
        r = self.api('POST', '/api/app/invites', self.device('owner'), json={'permissions': ['delete_any']})
        self.assertEqual(r.status_code, 403)

    def test_it_follows_what_its_maker_loses(self):
        code = self.invite(permissions=['upload', 'use_rooms'])['code']
        self.change_user('host', permissions='["invite_people", "use_rooms"]')
        r = self.accept(code, 'first')
        self.assertEqual(r.json['me']['permissions'], ['use_rooms'])
        self.change_user('host', permissions='["use_rooms"]')
        self.assertEqual(self.accept(code, 'second').status_code, 404)

    def test_what_stops_an_invite(self):
        from fireshare import db
        from fireshare.models import ServerInvite
        used = self.invite(max_uses=1)['code']
        self.assertEqual(self.accept(used, 'first').status_code, 201)
        revoked = self.invite()
        self.assertEqual(self.api('DELETE', f"/api/app/invites/{revoked['invite']['id']}", self.host).status_code, 200)
        expired = self.invite()
        with self.app.app_context():
            db.session.get(ServerInvite, expired['invite']['id']).expires_at = datetime.utcnow()
            db.session.commit()
        answers = {(r.status_code, r.get_data()) for r in (
            self.accept(code, 'second') for code in (used, revoked['code'], expired['code'], 'x' * 22, None))}
        self.assertEqual(len(answers), 1)
        self.assertEqual(answers.pop()[0], 404)

    def test_a_disabled_makers_invites_stop(self):
        code = self.invite()['code']
        self.change_user('host', disabled=True)
        self.assertEqual(self.accept(code, 'latecomer').status_code, 404)

    def test_two_people_cant_share_the_last_use(self):
        code = self.invite(max_uses=1)['code']
        start, codes = threading.Barrier(6), []

        def go(i):
            start.wait()
            codes.append(self.accept(code, f'racer{i}').status_code)
        threads = [threading.Thread(target=go, args=(i,)) for i in range(6)]
        [t.start() for t in threads]
        [t.join() for t in threads]
        self.assertEqual(sorted(codes), [201] + [404] * 5)
        from fireshare.models import User
        with self.app.app_context():
            self.assertEqual(User.query.filter(User.username.like('racer%')).count(), 1)

    def test_a_name_that_is_taken_costs_no_use(self):
        code = self.invite(max_uses=1)['code']
        self.add_user('taken')
        for name in ('taken', 'TAKEN'):
            self.assertEqual(self.accept(code, name).status_code, 409)
        self.assertEqual(self.accept(code, 'admin').status_code, 400)
        self.assertEqual(self.accept(code, 'newbie', password='short').status_code, 400)
        self.assertEqual(self.accept(code, 'newbie').status_code, 201)

    def test_only_so_many_accounts_an_hour_from_one_address(self):
        code = self.invite(max_uses=20)['code']
        codes = [self.accept(code, f'person{i}').status_code for i in range(7)]
        self.assertEqual(codes, [201] * 5 + [429] * 2)

    def test_an_invite_has_nothing_of_one_that_went_with_its_maker(self):
        from fireshare import account_rows, db
        from fireshare.api.users import delete_account
        from fireshare.models import ServerInviteUse, User
        self.add_user('maker', ['invite_people', 'use_rooms'])
        owner = self.device('owner')
        made = self.invite(self.device('maker'))
        self.assertEqual(self.accept(made['code'], 'guest').status_code, 201)
        with self.app.test_request_context():
            delete_account(User.query.filter_by(username='maker').one())
        new = self.invite(owner)['invite']['id']
        self.assertEqual(new, made['invite']['id'])  # SQLite's doing
        self.assertEqual(self.api('GET', '/api/app/invites', owner).json['invites'][0]['accounts'], [])
        self.assertEqual(self.api('DELETE', f'/api/app/invites/{new}?accounts=disable', owner).json['disabled'], 0)
        # Ones left by a version that didn't clear them go at the next start.
        with self.app.app_context():
            ServerInviteUse.query.update({'invite_id': 99})
            db.session.commit()
            self.assertEqual((account_rows.sweep(), account_rows.sweep()), (1, 0))
            self.assertIsNone(ServerInviteUse.query.one().invite_id)

    def test_guessing_codes_is_stopped(self):
        codes = {self.api('POST', '/api/app/invite/look', json={'code': f'{i:022d}'}).status_code for i in range(31)}
        self.assertEqual(codes, {404, 429})

    def test_limits(self):
        for body in ({'max_uses': 0}, {'max_uses': 101}, {'days': 31}, {'max_uses': True}, {'days': '7'}, {'permissions': 'upload'}):
            self.assertEqual(self.api('POST', '/api/app/invites', self.host, json=body).status_code, 400, body)
        for _ in range(20):
            self.invite()
        self.assertEqual(self.api('POST', '/api/app/invites', self.host, json={}).status_code, 409)

    def test_a_permanent_one_works_until_it_is_turned_off(self):
        made = self.invite(link=' Our-Crew ', permissions=['upload'])
        one = made['invite']
        self.assertEqual((made['code'], one['link'], one['on'], one['max_uses'], one['expires_at']), ('our-crew', 'our-crew', True, None, None))
        look = lambda: self.api('POST', '/api/app/invite/look', json={'code': 'OUR-crew'})
        self.assertEqual((look().status_code, look().json['uses_left'], look().json['expires_at']), (200, None, None))
        self.assertEqual(self.accept('our-crew', 'first').status_code, 201)
        path = f"/api/app/invites/{one['id']}"
        listed = lambda: self.api('GET', '/api/app/invites', self.host).json['invites']
        for on, status, name in ((False, 404, 'second'), (True, 201, 'third')):
            self.assertEqual(self.api('PUT', path, self.host, json={'on': on}).json, {'on': on})
            self.assertEqual([(i['link'], i['on']) for i in listed()], [('our-crew', on)])
            self.assertEqual(self.accept('our-crew', name).status_code, status)
        self.assertEqual(listed()[0]['accounts'], ['first', 'third'])
        # Deleted, it is gone, and what it ended with can be chosen again.
        self.assertEqual(self.api('DELETE', path, self.host).status_code, 200)
        self.assertEqual((listed(), look().status_code), ([], 404))
        self.assertEqual(self.api('PUT', path, self.host, json={'on': True}).status_code, 404)
        self.assertEqual(self.invite(link='our-crew')['invite']['uses'], 0)

    def test_what_a_permanent_one_may_end_with(self):
        make = lambda link: self.api('POST', '/api/app/invites', self.host, json={'link': link})
        for link in ('', 'ab', 'a' * 33, '-crew', 'crew_', 'our crew', 'cr/ew', 'cr\u00e8we', 7, ['crew']):
            self.assertEqual((make(link).status_code, make(link).json['field']), (400, 'link'), link)
        for link in ('abc', 'a' * 32, 'b' * 22):
            self.assertEqual(make(link).status_code, 201, link)
            self.assertEqual(self.api('POST', '/api/app/invite/look', json={'code': link}).status_code, 200, link)
        self.assertEqual((make('ABC').status_code, make('abc').json['field']), (409, 'link'))

    def test_who_turns_one_off(self):
        self.add_user('other', ['invite_people'])
        permanent, temporary = self.invite(link='crew')['invite']['id'], self.invite()['invite']['id']
        put = lambda i, device, **body: self.api('PUT', f'/api/app/invites/{i}', device, json=body).status_code
        self.assertEqual(put(permanent, self.device('other'), on=False), 404)
        self.assertEqual(put(permanent, self.device('owner'), on=False), 200)
        self.assertEqual((put(permanent, self.host), put(permanent, self.host, on='no')), (400, 400))
        self.assertEqual(put(temporary, self.host, on=False), 404)

    def test_a_permanent_one_follows_its_maker_too(self):
        self.invite(link='crew')
        self.change_user('host', permissions='["use_rooms"]')
        self.assertEqual(self.accept('crew', 'first').status_code, 404)

    def test_permanent_ones_take_a_permission_of_their_own(self):
        made = self.invite(link='crew')['invite']['id']
        self.change_user('host', permissions='["invite_people", "use_rooms"]')
        self.assertEqual(self.accept('crew', 'first').status_code, 404)
        self.assertEqual(self.api('POST', '/api/app/invites', self.host, json={'link': 'other'}).status_code, 403)
        put = lambda on: self.api('PUT', f'/api/app/invites/{made}', self.host, json={'on': on}).status_code
        self.assertEqual((put(False), put(True)), (200, 403))
        self.assertEqual(self.accept(self.invite()['code'], 'second').status_code, 201)

    def test_others_invites_are_an_administrators_business(self):
        self.add_user('other', ['invite_people'])
        other, owner = self.device('other'), self.device('owner')
        made = self.invite()
        invite_id = made['invite']['id']
        self.assertEqual(self.api('GET', '/api/app/invites', other).json['invites'], [])
        self.assertEqual(self.api('DELETE', f'/api/app/invites/{invite_id}', other).status_code, 404)
        self.assertEqual(len(self.api('GET', '/api/app/invites', owner).json['invites']), 1)
        self.accept(made['code'], 'guest')
        self.assertEqual(self.api('DELETE', f'/api/app/invites/{invite_id}?accounts=disable', self.host).status_code, 403)
        r = self.api('DELETE', f'/api/app/invites/{invite_id}?accounts=disable', owner)
        self.assertEqual(r.json, {'revoked': True, 'disabled': 1})
        self.assertEqual(self.api('POST', '/api/app/login', json={'username': 'guest', 'password': GOOD_PASSWORD}).status_code, 401)

    def test_without_the_permission(self):
        self.add_user('sam', ['upload'])
        self.assertEqual(self.api('GET', '/api/app/invites', self.device('sam')).status_code, 403)
        self.assertEqual(self.api('POST', '/api/app/invites', json={}).status_code, 401)

    def test_what_the_join_page_shows_of_an_invite(self):
        shown = self.add_video(b'one', 'clips/one.mp4')
        self.add_video(b'two', 'clips/two.mp4', private=True)
        locked = self.add_video(b'three', 'clips/three.mp4')
        from fireshare import db
        from fireshare.models import VideoInfo
        with self.app.app_context():
            VideoInfo.query.filter_by(video_id=locked).one().password_hash = 'x'
            db.session.commit()
        code = self.invite(max_uses=3)['code']
        look = lambda: self.api('POST', '/api/app/invite/look', json={'code': code}).json
        self.assertEqual((look()['uses_left'], look()['from_avatar']), (3, None))
        self.assertEqual(look()['pictures'], [f'/_content/derived/{shown}/thumbnail'])
        self.accept(code, 'newbie')
        self.assertEqual(look()['uses_left'], 2)
        with mock.patch('fireshare.api.desktop.browse_requires_login', lambda: True):
            self.assertEqual(look()['pictures'], [])

    def test_the_join_page(self):
        r = self.api('GET', '/join')
        policy, page = r.headers['Content-Security-Policy'], r.get_data(as_text=True)
        self.assertIn("frame-ancestors 'none'", policy)
        self.assertEqual((r.headers['Referrer-Policy'], r.headers['Cache-Control']), ('no-referrer', 'no-store'))
        nonces = set(re.findall(r'nonce="([^"]+)"', page))
        self.assertEqual(len(nonces), 1)
        self.assertIn(f"'nonce-{nonces.pop()}'", policy)
        self.assertNotIn('unsafe-inline', policy)
        # tools/release.ps1 in the hearth repository gives the files these names.
        for name in ('Hearth-Windows-x64.exe', 'Hearth-macOS.dmg', 'Hearth-Linux-x64.tar.gz'):
            self.assertIn(f'https://github.com/fireshare-app/hearth/releases/latest/download/{name}"', page)


class UploadPartsTest(DesktopTestCase):
    def test_which_parts_are_here(self):
        self.add_user('sam', ['upload'])
        sam = self.device('sam')
        folder = self.videos / 'uploads'
        folder.mkdir(parents=True)
        for name in ('a' * 32 + '.part0001', 'a' * 32 + '.part0003', 'a' * 32 + '.part0002.ff.tmp', 'b' * 32 + '.part0002'):
            (folder / name).write_bytes(b'x')
        r = self.api('GET', f"/api/app/upload-parts?id={'a' * 32}&folder=uploads", sam)
        self.assertEqual(r.json, {'parts': [1, 3]})
        for bad in ('', 'a', '../' + 'a' * 32, '*' * 20):
            self.assertEqual(self.api('GET', '/api/app/upload-parts', sam, query_string={'id': bad}).status_code, 400)
        self.add_user('viewer')
        self.assertEqual(self.api('GET', f"/api/app/upload-parts?id={'a' * 32}", self.device('viewer')).status_code, 403)


class CaptureTest(DesktopTestCase):
    """What the app keeps of game capture with the account, and uploads that start private."""

    def test_an_account_keeps_its_own(self):
        self.add_user('viewer')
        owner, viewer = self.device('owner'), self.device('viewer')
        self.assertIsNone(self.api('GET', '/api/app/capture', owner).json['settings'])
        for height in (1440, 1080):
            self.assertEqual(self.api('PUT', '/api/app/capture', owner, json={'settings': {'height': height}}).status_code, 204)
        self.assertEqual(self.api('GET', '/api/app/capture', owner).json['settings'], {'height': 1080})
        self.assertIsNone(self.api('GET', '/api/app/capture', viewer).json['settings'])
        self.assertEqual(self.api('GET', '/api/app/capture').status_code, 401)

    def test_what_isnt_kept(self):
        owner = self.device('owner')
        for body, status in (({}, 400), ({'settings': [1]}, 400), ({'settings': {'x': 'y' * 40000}}, 413)):
            self.assertEqual(self.api('PUT', '/api/app/capture', owner, json=body).status_code, status)
        self.assertIsNone(self.api('GET', '/api/app/capture', owner).json['settings'])

    def test_what_the_server_offers(self):
        owner = self.device('owner')
        me = self.api('GET', '/api/app/me', owner).json
        me = me.get('me', me)
        self.assertLessEqual({'private_uploads', 'capture'}, set(me['features']))
        self.assertIs(me['steamgriddb'], False)
        with mock.patch('fireshare.api.desktop.get_steamgriddb_api_key', return_value='key'):
            me = self.api('GET', '/api/app/me', owner).json
            self.assertIs(me.get('me', me)['steamgriddb'], True)

    def test_an_image_says_whether_it_is_private(self):
        from fireshare.api import image
        owner = self.device('owner')
        self.add_user('sender', permissions=['upload'])
        sender = self.device('sender')
        with mock.patch.object(image, 'Popen') as scan, mock.patch.object(image.remote_storage, 'wake_after'):
            for who, said, flag in ((owner, None, None), (owner, 'true', '--private'), (owner, 'false', '--public'),
                                    (sender, 'true', '--private'), (sender, 'false', None)):
                form = {'file': (io.BytesIO(os.urandom(50)), 'a.png'), **({'private': said} if said else {})}
                r = self.api('POST', '/api/upload/image', who, data=form)
                self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
                command = scan.call_args.args[0]
                self.assertEqual([x for x in command if x in ('--private', '--public')], [flag] if flag else [])

    def test_an_upload_says_whether_it_is_private(self):
        from fireshare.api import upload
        owner = self.device('owner')
        with mock.patch.object(upload, '_launch_scan_video') as scan, mock.patch.object(upload, '_reject_unreadable', return_value=None), \
                mock.patch.object(upload, '_faststart_upload', return_value=None), mock.patch.object(upload, '_reject_duplicate', return_value=None):
            for said, private in ((None, None), ('true', True), ('false', False), ('maybe', None)):
                form = {'file': (io.BytesIO(b'video'), 'a.mp4'), **({'private': said} if said else {})}
                self.assertEqual(self.api('POST', '/api/upload', owner, data=form).status_code, 201)
                self.assertIs(scan.call_args.kwargs['private'], private)
            # Someone who can't change their own videos can't show one to everyone either.
            self.add_user('sender', permissions=['upload'])
            sender = self.device('sender')
            for said, private in (('true', True), ('false', None)):
                form = {'file': (io.BytesIO(b'video'), 'a.mp4'), 'private': said}
                self.assertEqual(self.api('POST', '/api/upload', sender, data=form).status_code, 201)
                self.assertIs(scan.call_args.kwargs['private'], private)
