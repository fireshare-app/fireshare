"""Tests for who can use the website and what the others see (fireshare/website.py): each
access level by cookie, by a device's token and signed out, the settings and variables from
before it, and the list of what is left for everyone where only administrators may use it.

Run from app/server, with the server's requirements installed:

    python -m unittest discover -s tests
"""
import json
import os
import unittest
from datetime import datetime
from types import SimpleNamespace
from unittest import mock

import pyotp
from werkzeug.security import generate_password_hash

from fireshare import env_settings, website
from fireshare.constants import default_config
from apptest import AppTestCase

SORT = '?sort=updated_at desc'
LISTS = (f'/api/videos/public{SORT}', '/api/images/public', '/api/tags', '/api/folders', '/api/collections', '/api/games', '/api/feed/rss')


def config_of(app=None, quick=None):
    config = default_config()
    config['app_config'].update(app or {})
    config['quick_share'].update(quick or {})
    return config


class ReadTest(unittest.TestCase):
    """What a config.json means, with and without the variables."""

    def read(self, app=None, quick=None, **env):
        with mock.patch.dict(os.environ, env):
            return website.read(env_settings.apply(config_of(app, quick)))

    def locks(self, **env):
        return {key.split('.')[1]: lock['variable'] for key, lock in env_settings.locks(env).items() if key.startswith('app_config.')}

    def test_a_server_from_before_keeps_what_it_had(self):
        for login, enabled, only, expected in (
                (False, False, False, ('everyone', 'login')),
                (True, False, False, ('accounts', 'login')),
                (False, True, False, ('everyone', 'login')),
                (True, True, False, ('accounts', 'login')),
                (False, True, True, ('accounts', 'quick_share')),
                (True, True, True, ('accounts', 'quick_share')),
                # "Only Quick Share" meant nothing while Quick Share was off.
                (False, False, True, ('everyone', 'login')),
                (True, False, True, ('accounts', 'login'))):
            got = self.read({'require_login_to_browse': login}, {'enabled': enabled, 'only': only})
            self.assertEqual(got, expected, (login, enabled, only))

    def test_a_config_from_before_the_keys(self):
        self.assertEqual(website.read({'app_config': {'require_login_to_browse': True}}), ('accounts', 'login'))
        self.assertEqual(website.read({}), ('everyone', 'login'))

    def test_the_new_settings_win(self):
        old = {'require_login_to_browse': False}
        self.assertEqual(self.read({**old, 'website_access': 'admins', 'website_front_page': 'hearth'}), ('admins', 'hearth'))
        self.assertEqual(self.read({'require_login_to_browse': True, 'website_access': 'everyone', 'website_front_page': 'login'},
                                   {'enabled': True, 'only': True}), ('everyone', 'login'))

    def test_a_front_page_that_is_off_is_the_sign_in_page(self):
        app = {'website_access': 'admins', 'website_front_page': 'quick_share'}
        self.assertEqual(self.read(app, {'enabled': False}), ('admins', 'login'))
        self.assertEqual(self.read(app, {'enabled': True}), ('admins', 'quick_share'))
        app['website_front_page'] = 'hearth'
        self.assertEqual(self.read(app, ENABLE_HEARTH='false'), ('admins', 'login'))
        self.assertEqual(self.read(app, ENABLE_HEARTH='true'), ('admins', 'hearth'))

    def test_the_new_variables(self):
        self.assertEqual(self.read(WEBSITE_ACCESS='Admins', WEBSITE_FRONT_PAGE='hearth'), ('admins', 'hearth'))
        self.assertEqual(self.read(WEBSITE_ACCESS='accounts', REQUIRE_LOGIN_TO_BROWSE='false'), ('accounts', 'login'))
        self.assertEqual(self.read(quick={'enabled': True}, WEBSITE_FRONT_PAGE='login', QUICK_SHARE_ONLY='true')[1], 'login')
        self.assertEqual(self.locks(WEBSITE_ACCESS='admins', WEBSITE_FRONT_PAGE='hearth', HEARTH_PAGE_INVITE='friends'),
                         {'website_access': 'WEBSITE_ACCESS', 'website_front_page': 'WEBSITE_FRONT_PAGE',
                          'hearth_page_invite': 'HEARTH_PAGE_INVITE'})
        self.assertEqual(len(env_settings.validate({'WEBSITE_ACCESS': 'nobody', 'WEBSITE_FRONT_PAGE': 'x', 'HEARTH_PAGE_INVITE': '!'})), 3)
        self.assertEqual(env_settings.BY_VAR['HEARTH_PAGE_INVITE'].read({'HEARTH_PAGE_INVITE': 'https://a.example/join#Friends'}), 'friends')

    def test_the_old_variables_work_and_lock(self):
        self.assertEqual(self.read(REQUIRE_LOGIN_TO_BROWSE='true'), ('accounts', 'login'))
        self.assertEqual(self.read({'website_access': 'everyone'}, REQUIRE_LOGIN_TO_BROWSE='true')[0], 'accounts')
        self.assertEqual(self.read({'website_access': 'accounts', 'require_login_to_browse': True}, REQUIRE_LOGIN_TO_BROWSE='false')[0], 'everyone')
        for access in (None, 'everyone', 'accounts'):
            self.assertEqual(self.read({'website_access': access}, {'enabled': True}, QUICK_SHARE_ONLY='true'), ('accounts', 'quick_share'), access)
        self.assertEqual(self.read(quick={'enabled': False}, QUICK_SHARE_ONLY='true'), ('everyone', 'login'))
        self.assertEqual(self.read({'website_front_page': 'quick_share', 'website_access': 'accounts'}, {'enabled': True},
                                   QUICK_SHARE_ONLY='false'), ('accounts', 'login'))
        self.assertEqual(self.locks(REQUIRE_LOGIN_TO_BROWSE='true')['website_access'], 'REQUIRE_LOGIN_TO_BROWSE')
        locks = self.locks(QUICK_SHARE_ONLY='true')
        self.assertEqual((locks['website_access'], locks['website_front_page']), ('QUICK_SHARE_ONLY',) * 2)
        self.assertNotIn('website_access', self.locks(QUICK_SHARE_ONLY='false'))

    def test_a_variable_that_asks_for_an_account_lets_nobody_back_in(self):
        closed = {'website_access': 'admins', 'website_front_page': 'hearth'}
        self.assertEqual(self.read(closed, REQUIRE_LOGIN_TO_BROWSE='true'), ('admins', 'hearth'))
        self.assertEqual(self.read(closed, {'enabled': True}, QUICK_SHARE_ONLY='true'), ('admins', 'quick_share'))
        # That one says so.
        self.assertEqual(self.read(closed, REQUIRE_LOGIN_TO_BROWSE='false')[0], 'everyone')


class WebsiteCase(AppTestCase):
    env = {'ENABLE_HEARTH': 'true', 'ENABLE_LIVE_STREAMING': 'true'}

    def setUp(self):
        super().setUp()
        self.admin = self.browser('owner')
        self.add_user('sam')
        self.sam, self.visitor = self.browser('sam'), self.app.test_client()

    def add_user(self, name, permissions=('upload', 'edit_own', 'use_rooms'), **fields):
        from fireshare import db, permissions as perms
        from fireshare.models import User
        with self.app.app_context():
            db.session.add(User(username=name, admin=False, password=generate_password_hash('secret', method='pbkdf2:sha256'),
                                permissions=perms.serialize_permissions(permissions), created_at=datetime.utcnow(), **fields))
            db.session.commit()

    def browser(self, name):
        client = self.app.test_client()
        self.assertEqual(client.post('/api/login', json={'username': name, 'password': 'secret'}).status_code, 200)
        return client

    def device(self, name):
        r = self.app.test_client().post('/api/app/login', json={'username': name, 'password': 'secret', 'device': 'PC'})
        self.assertEqual(r.status_code, 200, r.get_data())
        client = self.app.test_client()
        client.environ_base['HTTP_AUTHORIZATION'] = f"Bearer {r.json['token']}"
        return client

    def set(self, access=None, front=None, section='app_config', **values):
        """Saved as the Access page saves it."""
        config = self.admin.get('/api/admin/config').get_json()
        chosen = {k: v for k, v in (('website_access', access), ('website_front_page', front)) if v}
        config['app_config'].update(chosen)
        config.setdefault(section, {}).update(values)
        r = self.admin.put('/api/admin/config', json={'config': config})
        self.assertEqual(r.status_code, 200, r.get_data())

    def stored(self):
        return json.loads((self.data / 'config.json').read_text())

    def add_video(self, video_id='a' * 32, private=False):
        from fireshare import db
        from fireshare.models import Video, VideoInfo
        with self.app.app_context():
            db.session.add(Video(video_id=video_id, path=f'uploads/{video_id}.mp4', extension='.mp4', available=True, created_at=datetime.utcnow()))
            db.session.add(VideoInfo(video_id=video_id, title='A clip', private=private))
            db.session.commit()
        return video_id


class LevelsTest(WebsiteCase):
    def statuses(self, client):
        return {client.get(url).status_code for url in LISTS}

    def test_everyone(self):
        self.set('everyone', 'login')
        for client in (self.visitor, self.sam, self.admin):
            self.assertEqual(self.statuses(client), {200})
        self.assertEqual(self.sam.get('/api/account/upload-tokens').status_code, 200)

    def test_people_with_an_account(self):
        self.set('accounts', 'login')
        self.assertEqual(self.statuses(self.visitor), {401})
        self.assertEqual(self.statuses(self.sam), {200})
        self.assertEqual(self.sam.get('/api/account/upload-tokens').status_code, 200)

    def test_administrators_only(self):
        self.add_video()
        hearth_sam, hearth_admin = self.device('sam'), self.device('owner')
        self.set('admins', 'hearth')
        self.assertEqual(self.statuses(self.visitor), {401})
        self.assertEqual(self.statuses(self.sam), {403})
        self.assertEqual(self.statuses(self.admin), {200})
        self.assertIs(self.sam.get(f'/api/videos{SORT}').get_json()['website_closed'], True)
        # Hearth goes on as it did, for both, and what it may not do is still so.
        for client in (hearth_sam, hearth_admin):
            self.assertEqual({client.get(url).status_code for url in LISTS if 'rss' not in url}, {200})
            self.assertEqual(client.get('/api/app/me').status_code, 200)
            self.assertEqual(client.get('/api/rooms').status_code, 200)
            self.assertEqual(client.get('/api/admin/config').status_code, 403)
        self.assertEqual(self.device('sam').get('/api/app/me').get_json()['username'], 'sam')
        # With a token, the cookie beside it counts for nothing, one way or the other.
        self.sam.environ_base['HTTP_AUTHORIZATION'] = hearth_sam.environ_base['HTTP_AUTHORIZATION']
        self.assertEqual(self.sam.get(f'/api/videos{SORT}').status_code, 200)

    def test_it_ends_and_comes_back_at_once(self):
        self.assertEqual(self.sam.get(f'/api/videos{SORT}').status_code, 200)
        self.set('admins', 'login')
        self.assertEqual(self.sam.get(f'/api/videos{SORT}').status_code, 403)
        self.set('accounts', 'login')
        self.assertEqual(self.sam.get(f'/api/videos{SORT}').status_code, 200)

    def test_no_warning_about_a_whitelist_there_is_not(self):
        self.assertIs(self.admin.get('/api/admin/client-address').get_json()['login_limited'], False)

    def test_an_administrator_always_gets_in(self):
        self.set('admins', 'hearth')
        fresh = self.browser('owner')
        self.assertEqual(fresh.get('/api/admin/config').status_code, 200)
        said = fresh.get('/api/loggedin').get_json()
        self.assertEqual((said['authenticated'], said['admin'], said['login_allowed']), (True, True, True))

    def test_what_the_page_is_told(self):
        self.set('admins', 'hearth')
        said = self.visitor.get('/api/loggedin').get_json()
        self.assertEqual((said['authenticated'], said['front'], said['admins_only'], said['browse_requires_login']), (False, 'hearth', True, True))
        self.assertNotIn('account', said)
        said = self.sam.get('/api/loggedin').get_json()
        self.assertEqual((said['authenticated'], said['account']['username']), (False, 'sam'))
        self.assertEqual(self.visitor.get('/api/config').get_json()['website'], {'access': 'admins', 'front': 'hearth'})

    def test_public_uploads_are_off(self):
        self.set('accounts', 'login', allow_public_upload=True, allow_public_folder_selection=True)
        self.assertIs(self.visitor.get('/api/config').get_json()['allow_public_upload'], True)
        self.assertEqual(self.visitor.get('/api/upload-folders/public').status_code, 200)
        for access, front in (('accounts', 'hearth'), ('admins', 'login'), ('admins', 'hearth')):
            self.set(access, front)
            for client in (self.visitor, self.sam):
                self.assertIs(client.get('/api/config').get_json()['allow_public_upload'], False)
                for url in ('/api/upload/public', '/api/uploadChunked/public', '/api/upload/image/public'):
                    self.assertIn(client.post(url).status_code, (401, 403), (access, front, url))
                self.assertIn(client.get('/api/upload-folders/public').status_code, (401, 403))

    def test_closed_while_the_settings_cannot_be_read(self):
        self.set('admins', 'login')
        self.assertEqual(self.sam.get(f'/api/videos{SORT}').status_code, 403)
        (self.data / 'config.json').write_text('{"app_config": {"website_ac')
        self.assertEqual(self.sam.get(f'/api/videos{SORT}').status_code, 403)
        self.app.extensions.pop('fireshare_website')
        self.assertEqual(self.sam.get(f'/api/videos{SORT}').status_code, 403)


class OwnAccountTest(WebsiteCase):
    def setUp(self):
        super().setUp()
        self.set('admins', 'hearth')

    def test_the_password_and_two_factor(self):
        sam = self.browser('sam')
        self.assertEqual(sam.get('/api/mfa/status').get_json(), {'enabled': False})
        secret = sam.post('/api/mfa/setup').get_json()['secret']
        self.assertEqual(sam.post('/api/mfa/confirm', json={'code': pyotp.TOTP(secret).now()}).status_code, 200)
        r = sam.post('/api/account/password', json={'current_password': 'secret', 'new_password': 'a-longer-one-now'})
        self.assertEqual(r.status_code, 200, r.get_data())
        # The new one, and the code, are asked for in Hearth from here on.
        r = self.app.test_client().post('/api/app/login', json={'username': 'sam', 'password': 'a-longer-one-now'})
        self.assertIs(r.get_json()['mfa_required'], True)
        self.assertEqual(sam.post('/api/logout').status_code, 200)
        self.assertNotIn('account', sam.get('/api/loggedin').get_json())

    def test_a_password_that_has_to_be_changed(self):
        self.add_user('new', must_change_password=True)
        new = self.browser('new')
        self.assertIs(new.get('/api/loggedin').get_json()['account']['must_change_password'], True)
        self.assertEqual(new.post('/api/account/password', json={'current_password': 'secret', 'new_password': 'a-longer-one-now'}).status_code, 200)
        self.assertIs(new.get('/api/loggedin').get_json()['account']['must_change_password'], False)

    def test_a_setup_link(self):
        self.admin.post('/api/admin/users', json={'username': 'later', 'invite': True})
        with self.app.app_context():
            from fireshare.models import User
            uid = User.query.filter_by(username='later').one().id
        link = json.dumps(self.admin.post(f'/api/admin/users/{uid}/invite').get_json())
        token = link.split('token=')[1].split('"')[0]
        self.assertIs(self.visitor.get(f'/api/account/setup-password?token={token}').get_json()['valid'], True)
        r = self.visitor.post('/api/account/setup-password', json={'token': token, 'password': 'a-longer-one-now'})
        self.assertEqual(r.status_code, 200, r.get_data())

    def test_nothing_else_of_theirs(self):
        for method, url in (('PUT', '/api/account/profile'), ('POST', '/api/account/avatar'), ('GET', '/api/account/upload-tokens'),
                            ('POST', '/api/account/upload-tokens'), ('GET', '/api/app/sessions'), ('GET', '/api/app/me'), ('GET', '/api/rooms'),
                            ('POST', '/api/upload'), ('GET', '/api/live-stream/key'), ('GET', '/api/admin/stream'), ('GET', '/api/trash')):
            self.assertEqual(self.sam.open(url, method=method, json={} if method != 'GET' else None).status_code, 403, url)


class DirectLinksTest(WebsiteCase):
    def test_a_video_opens_and_nobody_acts_as_themselves(self):
        video_id = self.add_video(private=True)
        with self.app.app_context():
            from fireshare import db
            from fireshare.models import User, Video
            Video.query.filter_by(video_id=video_id).one().uploaded_by = User.query.filter_by(username='sam').one().id
            db.session.commit()
        self.set('admins', 'login')
        for client in (self.visitor, self.sam):
            self.assertEqual(client.get(f'/w/{video_id}').status_code, 200)
            self.assertEqual(client.get(f'/api/video/details/{video_id}').status_code, 200)
            self.assertEqual(client.get(f'/api/video/suggestions?video_id={video_id}').get_json(), [])
            # Theirs or not.
            self.assertIn(client.put(f'/api/video/details/{video_id}', json={'title': 'x'}).status_code, (401, 403))
            self.assertIn(client.delete(f'/api/video/delete/{video_id}').status_code, (401, 403))
        self.assertEqual(self.device('sam').put(f'/api/video/details/{video_id}', json={'title': 'Mine'}).status_code, 201)

    def test_comments_are_as_for_guests(self):
        video_id = self.add_video()
        self.set('admins', 'login', 'community', comments=True, guests_can_comment=False)
        url = f'/api/video/{video_id}/comments'
        for client in (self.visitor, self.sam):
            self.assertIsNone(client.get(url).get_json()['me'])
            self.assertIn(client.post(url, json={'text': 'Hi'}).status_code, (401, 403))
        self.set('admins', 'login', 'community', guests_can_comment=True)
        r = self.sam.post(url, json={'text': 'Hi', 'name': 'Someone'})
        self.assertEqual(r.status_code, 201, r.get_data())
        with self.app.app_context():
            from fireshare.models import VideoComment
            self.assertIsNone(VideoComment.query.one().user_id)
        self.assertEqual(self.device('sam').post(url, json={'text': 'From Hearth'}).status_code, 201)

    def test_live_chat_is_as_for_guests(self):
        from fireshare import live_streaming as live
        from fireshare.models import LiveChannel, User
        with self.app.app_context():
            live.ensure_channel(User.query.filter_by(username='owner').one())
        ask = lambda client: client.post('/api/live-stream/chat-ticket?room=owner', json={'name': 'Guest'})
        with mock.patch('fireshare.live_streaming.paths_state', return_value={}):
            before = ask(self.sam).get_json()
            self.set('admins', 'login')
            after = ask(self.sam).get_json()
            with self.app.app_context():
                self.assertEqual(LiveChannel.query.count(), 1)
                self.assertEqual(live.read_chat_ticket(before['ticket'], self.app)['role'], 'user')
                self.assertEqual(live.read_chat_ticket(after['ticket'], self.app)['role'], 'guest')

    def test_nobody_is_told_to_sign_in_for_a_clip(self):
        from fireshare import live_clips
        room = SimpleNamespace(user_id=0, clips_by='anyone')
        with self.app.app_context(), mock.patch('fireshare.live_clips.features.enabled', return_value=True), \
                mock.patch('fireshare.live_clips.clips_by', return_value='anyone'):
            self.assertEqual(live_clips.may_clip(None, room), 'signin')
            self.set('admins', 'login')
            self.assertIsNone(live_clips.may_clip(None, room))

    def test_a_chat_already_open_stops_being_the_accounts(self):
        from fireshare.live_service import LiveService
        from fireshare.models import User
        with self.app.app_context():
            ids = {u.username: u.id for u in User.query.all()}
        conn = lambda name: SimpleNamespace(uid=ids[name], ch=ids['owner'], role='user')
        allowed = lambda name: LiveService._refresh_role(None, conn(name))
        with self.app.app_context():
            self.assertTrue(allowed('sam'))
            self.set('admins', 'login')
            self.assertFalse(allowed('sam'))
            self.assertTrue(allowed('owner'))

    def test_quick_share_goes_on(self):
        self.set('admins', 'hearth', 'quick_share', enabled=True, embed_sites=['https://blog.example.com'])
        for client in (self.visitor, self.sam):
            self.assertIs(client.get('/api/quick').get_json()['enabled'], True)
            r = client.post('/api/quick', json={'name': 'a.png', 'size': 100})
            self.assertEqual(r.status_code, 201, r.get_data())
            with mock.patch.dict(self.app.config, {'ENVIRONMENT': 'production'}):
                self.assertIn('https://blog.example.com', client.get('/quick/embed').headers['Content-Security-Policy'])


class KeysTest(WebsiteCase):
    env = {**WebsiteCase.env, 'INTEGRATION_API_TOKEN': 'x' * 40, 'USAGE_API_TOKEN': 'y' * 40}

    def test_what_has_a_key_of_its_own_goes_on(self):
        token = self.sam.post('/api/account/upload-tokens', json={'name': 'ShareX'}).get_json()
        raw = next(v for v in [*token.values(), *(token.get('token') or {}).values()] if isinstance(v, str) and len(v) > 30) \
            if isinstance(token.get('token'), dict) else token['token']
        self.set('admins', 'hearth')
        bearer = lambda t: {'Authorization': f'Bearer {t}'}
        # With and without someone's cookie in the same request.
        for client in (self.visitor, self.sam):
            self.assertEqual(client.get('/api/upload/token', headers=bearer(raw)).status_code, 200)
            self.assertEqual(client.get('/api/integration', headers=bearer('x' * 40)).status_code, 200)
            self.assertEqual(client.get('/api/usage', headers=bearer('y' * 40)).status_code, 200)
            for url in ('/api/upload/token', '/api/integration', '/api/usage'):
                self.assertEqual(client.get(url).status_code, 401, url)
        # What MediaMTX asks when OBS connects: a wrong key is refused by the route itself.
        with mock.patch('fireshare.api.live_stream._supplied_key', return_value='wrong') as asked:
            self.visitor.post('/api/live-stream/mediamtx-auth', json={'action': 'publish', 'path': 'live/u1', 'protocol': 'rtmp'})
        self.assertTrue(asked.called)


class SavingTest(WebsiteCase):
    def test_the_old_settings_are_kept_in_step(self):
        for access, front, login, only in (('admins', 'hearth', True, False), ('accounts', 'quick_share', True, True),
                                           ('everyone', 'quick_share', False, False), ('admins', 'login', True, False)):
            self.set(access, front)
            stored = self.stored()
            self.assertEqual((stored['app_config']['require_login_to_browse'], stored['quick_share']['only']), (login, only), access)

    def test_another_save_decides_nothing(self):
        config = self.stored()
        config['quick_share'].update(enabled=False, only=True)
        (self.data / 'config.json').write_text(json.dumps(config))
        self.set(trash_retention_days=20)
        self.assertIsNone(self.stored()['app_config']['website_access'])
        self.assertIs(self.stored()['quick_share']['only'], True)

    def test_a_locked_choice_is_not_saved(self):
        with mock.patch.dict(os.environ, {'REQUIRE_LOGIN_TO_BROWSE': 'true'}):
            self.set('everyone', 'hearth')
            self.assertEqual(self.visitor.get('/api/config').get_json()['website'], {'access': 'accounts', 'front': 'hearth'})
        self.assertIsNone(self.stored()['app_config']['website_access'])

    def test_what_is_no_choice_is_refused(self):
        for values in ({'website_access': 'nobody'}, {'website_front_page': '/'}, {'hearth_page_invite': 'a b'}):
            config = self.admin.get('/api/admin/config').get_json()
            config['app_config'].update(values)
            self.assertEqual(self.admin.put('/api/admin/config', json={'config': config}).status_code, 400, values)


class LoginWhitelistTest(WebsiteCase):
    env = {**WebsiteCase.env, 'LOGIN_IP_WHITELIST': '127.0.0.1'}

    def test_the_access_page_can_warn_about_it(self):
        self.assertIs(self.admin.get('/api/admin/client-address').get_json()['login_limited'], True)


class HearthPageTest(WebsiteCase):
    def page(self, client=None):
        return (client or self.visitor).get('/api/hearth-page')

    def test_the_link_shows_only_while_it_works(self):
        invite = self.admin.post('/api/app/invites', json={'link': 'friends'}).get_json()['invite']
        self.set('admins', 'hearth')
        self.assertIsNone(self.page().get_json()['invite'])
        self.set(hearth_page_invite='friends')
        self.assertEqual((self.page().get_json()['invite'], self.page(self.sam).get_json()['invite']), ('friends', 'friends'))
        self.set(section='hearth', invites=False)
        self.assertIsNone(self.page().get_json()['invite'])
        self.set(section='hearth', invites=True)
        self.admin.put(f"/api/app/invites/{invite['id']}", json={'on': False})
        self.assertIsNone(self.page().get_json()['invite'])
        self.admin.put(f"/api/app/invites/{invite['id']}", json={'on': True})
        self.assertEqual(self.page().get_json()['invite'], 'friends')
        # Not where that page isn't what people get.
        self.set('admins', 'login')
        self.assertIsNone(self.page().get_json()['invite'])
        self.set('everyone', 'hearth')
        self.assertIsNone(self.page().get_json()['invite'])
        self.set('accounts', 'hearth')
        self.assertEqual(self.page().get_json()['invite'], 'friends')
        # Deleted, it is off for good, whoever takes the same end next.
        self.admin.delete(f"/api/app/invites/{invite['id']}")
        self.assertEqual(self.stored()['app_config']['hearth_page_invite'], '')
        self.admin.post('/api/app/invites', json={'link': 'friends'})
        self.assertIsNone(self.page().get_json()['invite'])

    def test_the_invites_page_and_joining_go_on(self):
        self.admin.post('/api/app/invites', json={'link': 'friends'})
        self.set('admins', 'hearth')
        for client in (self.visitor, self.sam):
            self.assertEqual(client.get('/join').status_code, 200)
            self.assertEqual(client.post('/api/app/invite/look', json={'code': 'friends'}).status_code, 200)
        r = self.visitor.post('/api/app/invite/accept', json={'code': 'friends', 'username': 'newcomer', 'password': 'a-longer-one-now'})
        self.assertEqual(r.status_code, 201, r.get_data())

    def test_no_page_without_hearth(self):
        with mock.patch.dict(os.environ, {'ENABLE_HEARTH': 'false'}):
            self.assertEqual(self.page().status_code, 404)


class RouteListTest(WebsiteCase):
    """A route that nobody decided about is closed, and fails here until someone does."""

    # Refused to everyone but administrators there, by the path or else by name.
    CLOSED_PATHS = ('/api/admin/', '/api/manual/', '/api/trash', '/api/folder-rules', '/api/image-folder-rules',
                    '/api/folder-suggestions', '/api/editor/', '/api/renders', '/api/account/upload-tokens', '/api/rooms',
                    '/api/private', '/api/hearth/', '/api/steamgrid/', '/api/live-stream/captures', '/api/games')
    CLOSED = set('''
        add_moment change_moment delete_moment
        account_request_avatar add_collection_videos add_image_tag add_tag_to_video app_capture app_end_session app_known_file
        app_logout app_me app_own_picture app_server_name app_server_picture app_sessions app_upload_parts audio_peaks bucket_check
        bulk_assign_tag bulk_remove_tag change_marker check_render clear_all_corrupt_status clear_corrupt_status clip_room clip_source
        clip_vod collection_member_options create_collection create_share_link create_tag crop_tonemap delete_collection
        delete_collection_thumbnail delete_custom_poster delete_image delete_media delete_own_avatar delete_own_banner delete_tag
        delete_user_avatar delete_user_banner delete_video delete_vod download_emotes editor_state emote_cache end_share_link filmstrip
        folder_size get_corrupt_videos get_folder_by_path get_folders get_game_scan_status get_image_upload_folders get_images
        get_live_stream_key get_public_image_upload_folders get_public_images get_public_upload_folders get_public_videos
        get_random_public_video get_random_video get_release_notes get_releases get_room_link get_tag_images get_tag_videos get_tags
        get_upload_folders get_user_games get_user_images get_user_profile get_user_videos get_video_dates get_video_game_suggestion
        get_videos get_videos_by_date lift_restriction link_image_game link_video_to_game list_collections list_moderators
        list_restrictions list_streamers list_streams mark_live mark_vod move_image move_video nginx_video_auth_admin order_collection
        public_upload_video public_upload_videoChunked regenerate_live_stream_key regenerate_room_link reject_game_suggestion
        remove_collection_video remove_image_tag remove_tag_from_video restrict_collection_commenter restrict_commenter revert_edit revoke_server_invite rss_feed
        server_invites set_link_access share_links start_render storage switch_server_invite test_discord_webhook test_webhook
        tonemap_capabilities tonemap_frames tonemap_preview unlink_image_game unlink_video_from_game update_collection update_folder
        update_image_details update_own_profile update_room update_tag update_vod upload_collection_thumbnail upload_custom_poster
        upload_image upload_image_public upload_own_avatar upload_own_banner upload_room upload_video upload_videoChunked
        user_last_seen_version
    '''.split())

    def closed(self, rule):
        return rule.endpoint.removeprefix('api.') in self.CLOSED or rule.rule.startswith(self.CLOSED_PATHS)

    def test_every_route_is_open_or_closed(self):
        opened = set(website.VISITORS) | website.OWN_ACCOUNT | website.OWN_KEY
        rules = list(self.app.url_map.iter_rules())
        undecided = [f'{r.endpoint} {r.rule}' for r in rules if r.endpoint not in opened and not self.closed(r)]
        self.assertEqual(undecided, [], 'Open these in website.py, or name them in CLOSED here')
        self.assertEqual([r.endpoint for r in rules if r.endpoint in opened and self.closed(r)], [])

    def test_the_lists_name_only_routes_there_are(self):
        there = {r.endpoint for r in self.app.url_map.iter_rules()}
        self.assertEqual((set(website.VISITORS) | website.OWN_ACCOUNT | website.OWN_KEY) - there, set())
        self.assertEqual({f'api.{name}' for name in self.CLOSED} - there, set())

    def test_every_closed_route_is_refused(self):
        self.set('admins', 'hearth')
        adapter_args = {'int': '1', 'default': 'x', 'path': 'x', 'any': 'video'}
        for rule in self.app.url_map.iter_rules():
            if not self.closed(rule):
                continue
            values = {name: 'video' if name == 'kind_name' else 1 if type(rule._converters[name]).__name__ == 'IntegerConverter' else adapter_args['default']
                      for name in rule.arguments if name in rule._converters}
            url = rule.build({**(rule.defaults or {}), **values})[1]
            for method in rule.methods - {'HEAD', 'OPTIONS'}:
                self.assertEqual(self.sam.open(url, method=method).status_code, 403, f'{method} {url}')
                self.assertEqual(self.visitor.open(url, method=method).status_code, 401, f'{method} {url}')


if __name__ == '__main__':
    unittest.main()
