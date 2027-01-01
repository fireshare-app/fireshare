"""Tests for Hearth's rooms: the API (api/rooms.py), the service that carries
messages (hearth_service.py) over real WebSockets, and voice, against a stand-in for
LiveKit, and against LiveKit itself where `livekit-server` is installed or
LIVEKIT_SERVER names it.

Run from app/server, with the server's requirements installed:

    python -m unittest discover -s tests
"""
import asyncio
import base64
import json
import os
import shutil
import stat
import subprocess
import time
import unittest
from datetime import datetime, timedelta
from unittest import mock

import requests
from test_desktop_app import DesktopTestCase

LIVEKIT = os.environ.get('LIVEKIT_SERVER') or shutil.which('livekit-server')


class FakeLiveKit:
    """The calls hearth.livekit makes, answered from memory."""
    def __init__(self):
        self.rooms = {}
        self.down = False
        self.removed = []

    def __call__(self, method, body, app=None, timeout=3):
        from fireshare import hearth
        if self.down:
            raise hearth.LiveKitError('down')
        if method == 'CreateRoom':
            self.rooms.setdefault(body['name'], [])
        elif method == 'ListRooms':
            return {'rooms': [{'name': n} for n in self.rooms]}
        elif method == 'ListParticipants':
            return {'participants': list(self.rooms.get(body['room'], []))}
        elif method == 'RemoveParticipant':
            self.removed.append((body['room'], body['identity']))
            self.rooms[body['room']] = [p for p in self.rooms[body['room']] if p['identity'] != body['identity']]
        elif method == 'DeleteRoom':
            self.rooms.pop(body['room'], None)
        return {}

    def join(self, room_id, identity, device, joined=None, tracks=()):
        self.rooms.setdefault(f'room-{room_id}', []).append({
            'identity': identity, 'metadata': json.dumps({'device': device}),
            'joined_at': str(joined or int(time.time())), 'tracks': list(tracks)})

    def who(self, room_id):
        return sorted(p['identity'] for p in self.rooms.get(f'room-{room_id}', []))


def claims(token):
    body = token.split('.')[1]
    return json.loads(base64.urlsafe_b64decode(body + '=' * (-len(body) % 4)))


# What everyone in Hearth may do, but for sharing a screen.
MEMBER = ['use_rooms', 'write_in_rooms', 'use_voice', 'private_messages']


class RoomsTestCase(DesktopTestCase):
    env = {'ENABLE_HEARTH': 'true'}

    def setUp(self):
        super().setUp()
        from fireshare import hearth
        self.lk = FakeLiveKit()
        self._patch(mock.patch.object(hearth, 'livekit', self.lk))
        self.find_public_ip = hearth.find_public_ip
        self._patch(mock.patch.object(hearth, 'find_public_ip', return_value='198.51.100.7'))
        hearth.make_key(self.app)
        self.uid = {'owner': 1}
        for name, permissions in (('sam', [*MEMBER, 'share_screen']), ('ana', MEMBER),
                                  ('mod', [*MEMBER, 'moderate_rooms']), ('out', ['upload'])):
            self.uid[name] = self.add_user(name, permissions)
        self.dev = {name: self.device(name) for name in self.uid}
        self.text = self.make_room('general')
        self.voice = self.make_room('Lounge', 'voice')

    def make_room(self, name, kind='text', **fields):
        r = self.api('POST', '/api/rooms', self.dev['owner'], json={'name': name, 'kind': kind, **fields})
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        return r.json['rooms'][-1]['id']

    def save(self, **fields):
        """As an administrator saves them on the website."""
        with open(self.data / 'config.json') as f:
            config = json.load(f)
        config['hearth'].update(fields)
        (self.data / 'config.json').write_text(json.dumps(config))

    def session_id(self, name):
        return next(d['id'] for d in self.api('GET', '/api/app/sessions', self.dev[name]).json['devices'] if d['this'])

    def rows(self, model, **filters):
        import fireshare.models as models
        with self.app.app_context():
            return [dict((c.key, getattr(r, c.key)) for c in r.__mapper__.column_attrs)
                    for r in getattr(models, model).query.filter_by(**filters).all()]


class RoomsApiTest(RoomsTestCase):
    def test_who_may_do_what(self):
        t, v = self.text, self.voice
        use = [('GET', '/api/rooms'), ('GET', f'/api/rooms/{t}/messages'), ('GET', f'/api/rooms/{t}/pins'), ('POST', f'/api/rooms/{v}/voice'),
               ('POST', f'/api/rooms/{v}/share'), ('POST', f'/api/rooms/{v}/watch'), ('DELETE', f'/api/rooms/{v}/voice/1')]
        manage = [('POST', '/api/rooms'), ('PUT', f'/api/rooms/{t}'), ('DELETE', f'/api/rooms/{t}'),
                  ('PUT', '/api/rooms/order'), ('GET', '/api/hearth/settings'), ('PUT', '/api/hearth/settings'),
                  ('GET', '/api/hearth/check')]
        for method, path in use + manage:
            self.assertEqual(self.api(method, path, json={} if method != 'GET' else None).status_code, 401, path)
            self.assertEqual(self.api(method, path, self.dev['out'], json={} if method != 'GET' else None).status_code, 403, path)
        for method, path in manage:
            self.assertEqual(self.api(method, path, self.dev['sam'], json={} if method != 'GET' else None).status_code, 403, path)
        # Someone in voice without share_screen.
        self.lk.join(v, f"u{self.uid['ana']}", self.session_id('ana'))
        self.assertEqual(self.api('POST', f'/api/rooms/{v}/share', self.dev['ana']).status_code, 403)

    def test_voice_takes_a_permission_of_its_own(self):
        v, sam = self.voice, self.dev['sam']
        self.change_user('sam', permissions='["use_rooms", "write_in_rooms", "share_screen"]')
        for path in ('voice', 'share', 'watch'):
            r = self.api('POST', f'/api/rooms/{v}/{path}', sam, json={})
            self.assertEqual((r.status_code, 'permission' in r.json['error']), (403, True), path)
        # Sharing does nothing without it, so the app isn't told of it either.
        self.assertEqual(self.api('GET', '/api/app/me', sam).json['permissions'], ['use_rooms', 'write_in_rooms'])
        # They can still read, there too.
        self.assertEqual(self.api('GET', f'/api/rooms/{v}/messages', sam).status_code, 200)

    def test_moderating_live_chat_is_not_moderating_rooms(self):
        self.lk.join(self.voice, f"u{self.uid['sam']}", self.session_id('sam'))
        kick = lambda: self.api('DELETE', f"/api/rooms/{self.voice}/voice/{self.uid['sam']}", self.dev['mod']).status_code
        me = lambda: self.api('GET', '/api/app/me', self.dev['mod']).json['moderator']
        self.change_user('mod', permissions=json.dumps([*MEMBER, 'moderate_live_chat']))
        self.assertEqual((kick(), me()), (403, False))
        self.change_user('mod', permissions=json.dumps([*MEMBER, 'moderate_rooms']))
        self.assertEqual((kick(), me()), (200, True))

    def test_the_limits_are_apart_from_the_rooms(self):
        from fireshare import hearth
        sam = self.dev['sam']
        ask = lambda method, path, **body: self.api(method, path, sam, json=body or None)
        self.change_user('sam', permissions='["use_rooms", "manage_rooms"]')
        self.assertEqual(ask('POST', '/api/rooms', name='mine', kind='text').status_code, 201)
        # An app from before shows them on the page about rooms: locked, and not an error.
        self.assertEqual(ask('GET', '/api/hearth/settings').json['locked'], sorted(hearth.LIMITS))
        self.assertEqual(ask('PUT', '/api/hearth/settings', max_people=5).status_code, 403)
        self.change_user('sam', permissions='["use_rooms", "manage_hearth"]')
        self.assertEqual(ask('POST', '/api/rooms', name='mine', kind='text').status_code, 403)
        r = ask('PUT', '/api/hearth/settings', max_people=5)
        self.assertEqual((r.status_code, r.json['settings']['max_people'], r.json['locked']), (200, 5, []))

    def test_permissions_in_groups_and_levels(self):
        from fireshare import permissions as perms
        self.assertEqual(len(set(perms.GRANTABLE_PERMISSIONS)), len(perms.GRANTABLE_PERMISSIONS))
        for texts in (perms.PERMISSION_LABELS, perms.PERMISSION_ABOUT):
            self.assertEqual(set(texts), set(perms.GRANTABLE_PERMISSIONS))
        for levels in perms.LEVELS.values():
            for key, _, level in levels:
                self.assertEqual(perms.working(level), set(level), key)
        self.assertEqual(perms.working(['share_screen', 'use_rooms', 'permanent_invites', 'upload']), {'use_rooms', 'upload'})
        self.login()
        r = self.client.get('/api/admin/users').json
        self.assertEqual([g['key'] for g in r['groups']], ['library', 'hearth', 'live'])
        self.assertEqual(next(p for p in r['permissions'] if p['key'] == 'share_screen')['needs'], 'use_voice')
        levels = {u['username']: u['levels'] for u in r['users']}
        self.assertEqual((levels['owner'], levels['mod'], levels['out']),
                         (None, {'library': 'none', 'hearth': None}, {'library': None, 'hearth': 'none'}))
        for permissions, level in (([*MEMBER, 'share_screen'], 'member'), ([*MEMBER, 'share_screen', 'moderate_rooms'], 'moderator')):
            self.assertEqual(perms.levels_of([*permissions, 'view_private', 'live_stream']), {'library': 'viewer', 'hearth': level})

    def test_the_hearth_preset(self):
        self.login()
        preset = next(p for p in self.client.get('/api/admin/users').json['presets'] if p['key'] == 'hearth')
        self.assertEqual(preset, {'key': 'hearth', 'label': 'Hearth', 'permissions': [
            'upload', 'edit_own', 'delete_own', 'use_rooms', 'write_in_rooms', 'use_voice', 'share_screen', 'private_messages']})
        r = self.client.post('/api/admin/users', json={
            'username': 'newbie', 'permissions': preset['permissions'], 'password': 'correct horse battery'})
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        user = next(u for u in self.client.get('/api/admin/users').json['users'] if u['username'] == 'newbie')
        self.assertEqual((user['preset'], user['permissions_label']), ('hearth', 'Hearth'))

    def test_all_of_it_is_gone_while_hearth_is_unset(self):
        with mock.patch.dict(os.environ, {'ENABLE_HEARTH': ''}):
            for rule in self.app.url_map.iter_rules():
                # The website's page about getting Hearth isn't part of it: that shows while unset.
                if rule.rule.startswith(('/api/rooms', '/api/hearth')) and rule.endpoint != 'api.hearth_page':
                    path = rule.rule.replace('<int:room_id>', '1').replace('<int:user_id>', '1')
                    for method in rule.methods - {'HEAD', 'OPTIONS'}:
                        self.assertEqual(self.api(method, path, self.dev['owner'], json={} if method != 'GET' else None).status_code,
                                         404, path)

    def test_managing_rooms(self):
        owner = self.dev['owner']
        for bad in ({'kind': 'x', 'name': 'a'}, {'kind': 'text'}, {'kind': 'text', 'name': ' \u202e '}, {'kind': 'text', 'name': 5},
                    {'kind': 'voice', 'name': 'a', 'people_limit': 26}, {'kind': 'voice', 'name': 'a', 'people_limit': True}):
            self.assertEqual(self.api('POST', '/api/rooms', owner, json=bad).status_code, 400, bad)
        r = self.api('PUT', f'/api/rooms/{self.voice}', owner, json={'name': 'Den', 'people_limit': 4})
        self.assertEqual((r.json['rooms'][1]['name'], r.json['rooms'][1]['people_limit']), ('Den', 4))
        r = self.api('PUT', '/api/rooms/order', owner, json={'ids': [self.voice, self.text]})
        self.assertEqual([x['id'] for x in r.json['rooms']], [self.voice, self.text])
        for ids in ([self.voice], [self.voice, self.voice], [self.voice, 99], 'x', [True, self.text]):
            self.assertEqual(self.api('PUT', '/api/rooms/order', owner, json={'ids': ids}).status_code, 409, ids)
        self.lk.join(self.voice, 'u1', 1)
        self.assertEqual(self.api('DELETE', f'/api/rooms/{self.voice}', owner).status_code, 200)
        self.assertEqual(self.lk.rooms, {})

    def test_deleting_a_room_leaves_nothing_to_the_next_with_its_id(self):
        from fireshare import db
        from fireshare.models import RoomMessage, RoomRead
        room = self.make_room('secret')
        with self.app.app_context():
            db.session.add(RoomMessage(room_id=room, user_id=1, name='o', text='private', created_at=datetime.utcnow(), deleted=False))
            db.session.add(RoomRead(user_id=1, room_id=room, message_id=1))
            db.session.commit()
        self.api('DELETE', f'/api/rooms/{room}', self.dev['owner'])
        again = self.make_room('new')
        self.assertEqual(self.api('GET', f'/api/rooms/{again}/messages', self.dev['sam']).json['messages'], [])
        self.assertEqual(self.rows('RoomRead'), [])

    def test_settings_stay_in_range(self):
        r = self.api('PUT', '/api/hearth/settings', self.dev['owner'],
                     json={'max_people': 900, 'max_shares': -1, 'share_size': '99p', 'share_fps': 61, 'share_mbps': 'x',
                           'keep_messages_days': -4, 'other': 1})
        self.assertEqual(r.json['settings'], {'max_people': 25, 'max_shares': 0, 'share_size': '1080p', 'share_fps': 60,
                                              'share_mbps': 8, 'keep_messages_days': 0, 'private_upload_mb': 100, 'private_waiting_mb': 500,
                                              'private_daily_mb': 1000, 'private_keep_days': 14})
        with open(self.data / 'config.json') as f:
            self.assertNotIn('other', json.load(f)['hearth'])

    def test_the_app_changes_limits_and_not_what_there_is(self):
        self.api('PUT', '/api/hearth/settings', self.dev['owner'],
                 json={'voice': False, 'screen_share': False, 'invites': False, 'server_name': 'x', 'public_ip': '1.2.3.4', 'max_shares': 3})
        with open(self.data / 'config.json') as f:
            kept = json.load(f)['hearth']
        self.assertEqual((kept['voice'], kept['screen_share'], kept['invites'], kept['server_name'], kept['public_ip'], kept['max_shares']),
                         (True, True, True, '', '', 3))

    def test_a_setting_a_variable_holds(self):
        with mock.patch.dict(os.environ, {'HEARTH_MAX_PEOPLE': '5'}):
            r = self.api('PUT', '/api/hearth/settings', self.dev['owner'], json={'max_people': 20, 'share_mbps': 12}).json
            self.assertEqual((r['settings']['max_people'], r['settings']['share_mbps'], r['locked']), (5, 12, ['max_people']))
        self.assertEqual(self.api('GET', '/api/hearth/settings', self.dev['owner']).json['settings']['max_people'], 10)

    def test_paging_back(self):
        from fireshare import db
        from fireshare.models import RoomMessage
        with self.app.app_context():
            for i in range(1, 121):
                db.session.add(RoomMessage(room_id=self.text, user_id=1, name='o', text=str(i), created_at=datetime.utcnow(),
                                           deleted=False, reply_to=1 if i == 120 else None))
            db.session.commit()
        seen, before = [], None
        while True:
            r = self.api('GET', f'/api/rooms/{self.text}/messages', self.dev['sam'], query_string={'before': before} if before else {}).json
            if before is None:
                self.assertEqual([m['text'] for m in r['quoted']], ['1'])
            seen = [int(m['text']) for m in r['messages']] + seen
            before = r['messages'][0]['id']
            if not r['more']:
                break
        self.assertEqual(seen, list(range(1, 121)))


class VoiceTokenTest(RoomsTestCase):
    def test_a_voice_token_lets_one_account_into_one_room_to_talk(self):
        r = self.api('POST', f'/api/rooms/{self.voice}/voice', self.dev['sam'])
        c = claims(r.json['token'])
        self.assertEqual((c['sub'], c['video']['room']), (f"u{self.uid['sam']}", f'room-{self.voice}'))
        self.assertEqual(c['video']['canPublishSources'], ['microphone'])
        for grant in ('roomAdmin', 'roomCreate', 'roomList', 'roomRecord', 'canPublishData', 'canUpdateOwnMetadata'):
            self.assertFalse(c['video'].get(grant), grant)
        self.assertLessEqual(c['exp'] - time.time(), 121)
        self.assertEqual(json.loads(c['metadata'])['device'], self.session_id('sam'))

    def test_a_login_cookie_gets_no_voice(self):
        self.login()
        self.assertEqual(self.client.post(f'/api/rooms/{self.voice}/voice', json={}).status_code, 403)

    def test_sharing_and_watching_take_being_in_the_room(self):
        sam, other = self.dev['sam'], self.make_room('Other', 'voice')
        self.assertEqual(self.api('POST', f'/api/rooms/{self.voice}/share', sam).status_code, 409)
        self.assertEqual(self.api('POST', f'/api/rooms/{self.voice}/watch', sam).status_code, 409)
        self.lk.join(self.voice, f"u{self.uid['sam']}", self.session_id('sam'))
        share = claims(self.api('POST', f'/api/rooms/{self.voice}/share', sam).json['token'])
        self.assertEqual((share['sub'], share['video']['canSubscribe']), (f"u{self.uid['sam']}-share", False))
        watch = claims(self.api('POST', f'/api/rooms/{self.voice}/watch', sam).json['token'])
        self.assertEqual((watch['video']['canPublish'], watch['video']['hidden']), (False, True))
        self.assertEqual(self.api('POST', f'/api/rooms/{other}/share', sam).status_code, 409)
        self.lk.join(self.voice, f"u{self.uid['sam']}-share", self.session_id('sam'))
        self.assertEqual(self.api('POST', f'/api/rooms/{self.voice}/share', sam).status_code, 409)

    def test_a_full_room(self):
        self.api('PUT', f'/api/rooms/{self.voice}', self.dev['owner'], json={'people_limit': 2})
        for name in ('ana', 'mod'):
            self.lk.join(self.voice, f'u{self.uid[name]}', self.session_id(name))
        self.assertEqual(self.api('POST', f'/api/rooms/{self.voice}/voice', self.dev['sam']).status_code, 409)
        # Whoever is in already comes back in.
        self.assertEqual(self.api('POST', f'/api/rooms/{self.voice}/voice', self.dev['ana']).status_code, 200)

    def test_joining_leaves_the_last_room(self):
        other = self.make_room('Other', 'voice')
        for identity in ('u%d', 'u%d-share'):
            self.lk.join(self.voice, identity % self.uid['sam'], self.session_id('sam'))
        self.lk.join(self.voice, f"u{self.uid['ana']}", self.session_id('ana'))
        self.assertEqual(self.api('POST', f'/api/rooms/{other}/voice', self.dev['sam']).status_code, 200)
        self.assertEqual(self.lk.who(self.voice), [f"u{self.uid['ana']}"])

    def test_the_restricted_get_no_voice(self):
        from fireshare import moderation
        with self.app.app_context():
            moderation.restrict(self.uid['sam'], None, 'sam', 600, by=1)
        self.assertEqual(self.api('POST', f'/api/rooms/{self.voice}/voice', self.dev['sam']).status_code, 403)

    def test_removing_people(self):
        sam, ana, mod = (self.uid[n] for n in ('sam', 'ana', 'mod'))
        for uid, name in ((sam, 'sam'), (ana, 'ana'), (mod, 'mod'), (1, 'owner')):
            self.lk.join(self.voice, f'u{uid}', self.session_id(name))
        self.lk.join(self.voice, f'u{sam}-share', self.session_id('sam'))
        path = f'/api/rooms/{self.voice}/voice/'
        self.assertEqual(self.api('DELETE', path + str(sam), self.dev['ana']).status_code, 403)
        self.assertEqual(self.api('DELETE', path + '1', self.dev['mod']).status_code, 403)
        self.assertEqual(self.api('DELETE', path + f'{sam}?only=share', self.dev['sam']).status_code, 200)
        self.assertIn(f'u{sam}', self.lk.who(self.voice))
        self.assertNotIn(f'u{sam}-share', self.lk.who(self.voice))
        self.assertEqual(self.api('DELETE', path + str(sam), self.dev['mod']).status_code, 200)
        self.assertNotIn(f'u{sam}', self.lk.who(self.voice))

    def test_livekit_not_answering(self):
        self.lk.down = True
        self.assertEqual(self.api('POST', f'/api/rooms/{self.voice}/voice', self.dev['sam']).status_code, 503)
        self.assertFalse(self.api('GET', '/api/hearth/check', self.dev['owner']).json['running'])


class PublicAddressTest(RoomsTestCase):
    def test_the_check_says_what_the_server_finds(self):
        def found():
            return self.api('GET', '/api/hearth/check', self.dev['owner']).json['found_ip']
        self.assertEqual(found(), '198.51.100.7')
        self.save(voice=False)
        self.assertIsNone(found())

    def test_asking_a_stun_server(self):
        import socket
        import struct
        import threading
        xor = bytes(a ^ b for a, b in zip(socket.inet_aton('203.0.113.77'), b'\x21\x12\xa4\x42'))
        good = struct.pack('!HH4s', 0x8022, 2, b'ab') + struct.pack('!HHBBH4s', 0x20, 8, 0, 1, 9, xor)

        def ask(body, lose=0, other_id=False):
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.bind(('127.0.0.1', 0))
                s.settimeout(3)

                def serve():
                    for n in range(lose + 1):
                        asked, who = s.recvfrom(100)
                        if n == lose:
                            s.sendto(struct.pack('!HH', 0x101, len(body)) + (bytes(16) if other_id else asked[4:20]) + body, who)
                t = threading.Thread(target=serve)
                t.start()
                with mock.patch.dict(os.environ, {'HEARTH_STUN_SERVERS': f'127.0.0.1:{s.getsockname()[1]}'}):
                    got = self.find_public_ip(0.8)
                t.join()
                return got
        self.assertEqual(ask(good), '203.0.113.77')
        self.assertEqual(ask(good, lose=1), '203.0.113.77')
        self.assertIsNone(ask(good, other_id=True))
        self.assertIsNone(ask(good[:-3]))
        with mock.patch.dict(os.environ, {'HEARTH_STUN_SERVERS': '127.0.0.1:x, 127.0.0.1:99999'}):
            self.assertIsNone(self.find_public_ip(0.5))


class LiveKitConfigTest(RoomsTestCase):
    def test_the_key_is_the_apps_alone(self):
        from fireshare import hearth
        path = self.data / '.livekit_key'
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        first = hearth.key(self.app)
        self.assertEqual(hearth.make_key(self.app), first)
        self.assertGreaterEqual(len(first[1]), 32)

    def test_what_livekit_is_told(self):
        from fireshare import hearth

        def told(**env):
            with mock.patch.dict(os.environ, env), self.app.app_context():
                return json.loads(hearth.livekit_config(self.app))
        conf = told()
        self.assertEqual((conf['bind_addresses'], conf['room']['auto_create'], conf['turn']['enabled']), (['127.0.0.1'], False, False))
        self.assertEqual(conf['rtc']['stun_servers'], ['stun.cloudflare.com:3478'])
        self.assertTrue(conf['rtc']['use_external_ip'])
        self.assertEqual(conf['rtc']['external_ip_validation_timeout'], '1s')
        conf = told(HEARTH_PUBLIC_IP='203.0.113.9', HEARTH_STUN_SERVERS='a:1, b:2')
        self.assertEqual((conf['rtc']['node_ip'], conf['rtc']['use_external_ip']), ('203.0.113.9', False))
        self.assertEqual(conf['rtc']['stun_servers'], ['a:1', 'b:2'])
        # Chosen in Settings, and before there is a config.json at all.
        self.save(public_ip='198.51.100.4')
        self.assertEqual(told()['rtc']['node_ip'], '198.51.100.4')
        self.save(public_ip='example.com')
        self.assertNotIn('node_ip', told()['rtc'])
        (self.data / 'config.json').unlink()
        self.assertEqual(told(HEARTH_PUBLIC_IP='203.0.113.9')['rtc']['node_ip'], '203.0.113.9')

    def test_livekit_may_take_a_while_to_start(self):
        from fireshare.hearth_service import HearthService
        service = HearthService(self.app)
        self.lk.down = True
        with self.assertNoLogs('fireshare', 'WARNING'):
            self.assertIsNone(service._look_at_voice())
        self.assertFalse(service.livekit_down)
        # Too long, or down after it had answered: said once.
        for until in (time.monotonic() - 1, None):
            service.livekit_down, service.livekit_starting = False, until
            with self.assertLogs('fireshare', 'WARNING') as logs:
                self.assertIsNone(service._look_at_voice())
                self.assertIsNone(service._look_at_voice())
            self.assertEqual(len(logs.output), 1)
            self.assertIn('LiveKit is not answering', logs.output[0])

    def test_the_relay(self):
        import ipaddress
        from fireshare import hearth
        with (mock.patch.dict(os.environ, HEARTH_TURN_DOMAIN=' Turn.Example.com '), self.app.app_context(),
              mock.patch.object(hearth, 'own_ip', return_value=ipaddress.IPv4Address('10.1.2.3'))):
            conf = json.loads(hearth.livekit_config(self.app))
        turn = conf['turn']
        self.assertEqual((turn['enabled'], turn['domain'], turn['tls_port'], turn['external_tls']), (True, 'turn.example.com', 5349, True))
        # What it passes on goes to LiveKit's own address, and nowhere else.
        self.assertEqual(turn['allow_restricted_peer_cidrs'], ['10.1.2.3/32'])
        denied = [ipaddress.ip_network(n) for n in turn['deny_peer_cidrs']]
        for ip, refused in (('10.1.2.3', False), ('10.1.2.2', True), ('10.1.2.4', True), ('127.0.0.1', True), ('1.1.1.1', True),
                            ('169.254.169.254', True), ('255.255.255.255', True), ('2001:db8::1', True)):
            self.assertEqual(any(ipaddress.ip_address(ip) in n for n in denied), refused, ip)
        # The ports stay as they are, for whoever reaches them.
        self.assertEqual((conf['rtc']['udp_port'], conf['rtc']['tcp_port']), (7882, 7881))

    def test_the_relays_name(self):
        from fireshare import env_settings, hearth
        for unset in ({}, {'HEARTH_TURN_DOMAIN': ''}, {'HEARTH_TURN_DOMAIN': '  '}):
            self.assertIsNone(hearth.turn_domain(unset))
            self.assertEqual(env_settings.validate(unset), [])
        for good in ('turn.example.com', 'a-b.c1.example', ' TURN.example.com\n'):
            self.assertEqual(env_settings.validate({'HEARTH_TURN_DOMAIN': good}), [], good)
        for bad in ('turn', 'https://turn.example.com', 'turn.example.com:443', 'turn.example.com/', '203.0.113.9', '2001:db8::1',
                    'turn..com', '-a.example.com', 'a b.example.com', '*.example.com', 'true'):
            errors = env_settings.validate({'HEARTH_TURN_DOMAIN': bad})
            self.assertEqual(len(errors), 1, bad)
            self.assertIn('HEARTH_TURN_DOMAIN', errors[0])


class SwitchesTest(RoomsTestCase):
    """What a variable or an administrator turns off, and the limits on sharing."""

    def me(self, name='owner'):
        return self.api('GET', '/api/app/me', self.dev[name]).json

    def test_without_voice(self):
        owner, v = self.dev['owner'], self.voice
        self.lk.join(v, f"u{self.uid['sam']}", self.session_id('sam'))
        self.save(voice=False)
        self.assertEqual([r['kind'] for r in self.api('GET', '/api/rooms', owner).json['rooms']], ['text'])
        self.assertEqual(self.api('POST', '/api/rooms', owner, json={'name': 'x', 'kind': 'voice'}).status_code, 403)
        for path in ('voice', 'watch'):
            self.assertEqual(self.api('POST', f'/api/rooms/{v}/{path}', self.dev['sam']).status_code, 404)
        self.assertEqual(self.api('POST', f'/api/rooms/{v}/share', self.dev['sam']).status_code, 403)
        self.assertEqual(self.api('GET', f'/api/rooms/{v}/messages', owner).status_code, 404)
        self.assertNotIn('voice', self.me()['features'])
        self.assertIn('rooms', self.me()['features'])
        self.assertNotIn('share_screen', self.me()['permissions'])
        self.assertFalse(self.api('GET', '/api/app/info').json['voice'])
        self.assertEqual(self.api('GET', '/api/hearth/check', owner).json['voice'], False)
        from fireshare.hearth_service import HearthService
        service = HearthService(self.app)
        self.assertEqual(service._look_at_voice(), {})
        self.assertEqual(self.lk.rooms, {})
        self.lk.down = True
        self.assertEqual(service._look_at_voice(), {})
        self.assertFalse(service.livekit_down)
        # Kept for when it is turned on again.
        self.save(voice=True)
        self.assertEqual([r['kind'] for r in self.api('GET', '/api/rooms', owner).json['rooms']], ['text', 'voice'])
        self.assertIn('voice', self.me()['features'])

    def test_without_screen_sharing(self):
        sam, d = f"u{self.uid['sam']}", self.session_id('sam')
        self.lk.join(self.voice, sam, d)
        self.lk.join(self.voice, f'{sam}-share', d)
        with mock.patch.dict(os.environ, {'HEARTH_SCREEN_SHARE': 'false'}):
            r = self.api('POST', f'/api/rooms/{self.voice}/share', self.dev['sam'])
            self.assertEqual((r.status_code, r.json['error']), (403, 'Screen sharing is turned off on this server.'))
            self.assertNotIn('share_screen', self.me('sam')['permissions'])
            self.assertIn('use_rooms', self.me('sam')['permissions'])
            from fireshare.hearth_service import HearthService
            HearthService(self.app)._look_at_voice()
        self.assertEqual(self.lk.who(self.voice), [sam])
        self.assertIn('share_screen', self.me('sam')['permissions'])

    def test_without_invites(self):
        code = self.api('POST', '/api/app/invites', self.dev['owner'], json={}).json['code']
        with mock.patch.dict(os.environ, {'HEARTH_INVITES': 'false'}):
            self.assertEqual(self.api('POST', '/api/app/invites', self.dev['owner'], json={}).status_code, 403)
            self.assertEqual(self.api('POST', '/api/app/invite/look', json={'code': code}).status_code, 404)
            self.assertEqual(self.api('POST', '/api/app/invite/accept', json={
                'code': code, 'username': 'newbie', 'password': 'correct horse battery'}).status_code, 404)
            self.assertEqual((self.me()['may_invite_with'], 'invite_people' in self.me()['permissions']), ([], False))
        self.assertEqual(self.api('POST', '/api/app/invite/look', json={'code': code}).status_code, 200)

    def test_so_many_screens_at_once(self):
        den = self.make_room('Den', 'voice')
        self.save(max_shares=1)
        for name, room in (('sam', self.voice), ('owner', den)):
            self.lk.join(room, f'u{self.uid[name]}', self.session_id(name))
        self.assertEqual(self.api('POST', f'/api/rooms/{self.voice}/share', self.dev['sam']).status_code, 200)
        self.lk.join(self.voice, f"u{self.uid['sam']}-share", self.session_id('sam'))
        self.assertEqual(self.api('POST', f'/api/rooms/{den}/share', self.dev['owner']).status_code, 409)
        self.save(max_shares=0)
        self.assertEqual(self.api('POST', f'/api/rooms/{den}/share', self.dev['owner']).status_code, 200)

    def test_what_a_share_may_be(self):
        self.lk.join(self.voice, f"u{self.uid['sam']}", self.session_id('sam'))

        def limits():
            told = self.api('GET', '/api/rooms', self.dev['sam']).json['share']
            self.assertEqual(self.api('POST', f'/api/rooms/{self.voice}/share', self.dev['sam']).json['limits'], told)
            return told['height'], told['fps'], told['mbps']
        self.assertEqual(limits(), (1080, 60, 8))
        for size, height in (('720p', 720), ('1440', 1440), ('4K', 2160), ('2160p', 2160), ('source', None)):
            with mock.patch.dict(os.environ, {'HEARTH_SHARE_MAX_SIZE': size, 'HEARTH_SHARE_MAX_FPS': '15', 'HEARTH_SHARE_MAX_MBPS': '3'}):
                self.assertEqual(limits(), (height, 15, 3))


class StatesTest(DesktopTestCase):
    """ENABLE_HEARTH: on, unset, which isn't off but up to Settings, and off."""

    def states(self):
        self.login()
        setup = self.client.put('/api/admin/setup', json={'status': 'in_progress', 'step': 'hearth'})
        self.assertEqual((setup.status_code, setup.json['step']), (200, 'hearth'))
        return (self.client.get('/api/config').json['hearth'], setup.json['hearth'],
                self.api('GET', '/api/app/info').json['hearth'])

    def test_what_each_value_means(self):
        for value, state in (('true', 'on'), (' ON ', 'on'), ('1', 'on'), ('', 'unset'), ('  ', 'unset'),
                             ('false', 'off'), ('0', 'off'), ('No', 'off'), ('off', 'off')):
            with mock.patch.dict(os.environ, {'ENABLE_HEARTH': value}):
                self.assertEqual(self.states(), (state,) * 3, value)

    def switch(self, on):
        """As the Settings page and the setup wizard save it."""
        config = self.client.get('/api/admin/config').json
        config['hearth']['enabled'] = on
        self.assertEqual(self.client.put('/api/admin/config', json={'config': config}).status_code, 200)

    def stored(self):
        return json.loads((self.data / 'config.json').read_text())['hearth'].get('enabled')

    def test_settings_turn_it_on_and_off_while_unset(self):
        device = self.device('owner')
        self.assertEqual(self.states(), ('unset',) * 3)
        self.switch(True)
        self.assertEqual(self.states(), ('on',) * 3)
        self.assertEqual(self.api('GET', '/api/rooms', device).status_code, 200)
        self.assertIn('rooms', self.api('GET', '/api/app/me', device).json['features'])
        self.switch(False)
        # Not 'off': the app still gets in.
        self.assertEqual(self.states(), ('unset',) * 3)
        self.assertEqual(self.api('GET', '/api/rooms', device).status_code, 404)
        self.assertEqual(self.api('GET', '/api/app/me', device).status_code, 200)

    def test_the_variable_wins_over_settings(self):
        self.login()
        for chosen, value, state in ((True, 'false', 'off'), (False, 'true', 'on')):
            self.switch(chosen)
            with mock.patch.dict(os.environ, {'ENABLE_HEARTH': value}):
                self.assertEqual(self.states(), (state,) * 3)
                self.assertEqual(self.client.get('/api/admin/config').json['locked']['hearth.enabled'],
                                 {'source': 'env', 'variable': 'ENABLE_HEARTH'})
                # A save can't change it, and what was chosen is there once the variable is gone.
                self.switch(not chosen)
                self.assertIs(self.stored(), chosen)
            self.assertEqual(self.states(), ('on' if chosen else 'unset',) * 3)

    def test_only_true_in_the_file_turns_it_on(self):
        from fireshare import hearth
        with self.app.app_context():
            for config in ({}, {'hearth': None}, {'hearth': []}, {'hearth': {}}, {'hearth': {'enabled': 'true'}}, []):
                self.assertEqual(hearth.state(config), 'unset', config)
            (self.data / 'config.json').write_text('{')
            self.assertEqual(hearth.state(), 'unset')

    def test_an_administrator_alone_turns_it_on(self):
        self.add_user('sam', ['manage_hearth', 'manage_rooms', 'use_rooms'])
        device = self.device('sam')
        self.assertEqual(self.api('PUT', '/api/hearth/settings', device, json={'enabled': True}).status_code, 404)
        self.assertEqual(self.api('PUT', '/api/admin/config', device, json={'config': {'hearth': {'enabled': True}}}).status_code, 403)
        self.login()
        self.switch(True)
        self.assertEqual(self.api('PUT', '/api/hearth/settings', device, json={'enabled': False, 'max_people': 5}).status_code, 200)
        self.assertIs(self.stored(), True)

    def test_unset_still_lets_the_app_in(self):
        device = self.device('owner')
        me = self.api('GET', '/api/app/me', device)
        self.assertEqual((me.status_code, {'rooms', 'voice'} & set(me.json['features'])), (200, set()))
        self.assertEqual(self.api('GET', '/api/videos?sort=updated_at desc', device).status_code, 200)
        self.assertEqual(self.api('GET', '/api/rooms', device).status_code, 404)

    def test_off_keeps_the_app_out_and_the_website_as_it_was(self):
        device = self.device('owner')
        with mock.patch.dict(os.environ, {'ENABLE_HEARTH': 'false'}):
            # 403, not 401: the app would throw its sign-in away.
            for path in ('/api/app/me', '/api/videos', '/api/rooms'):
                self.assertEqual(self.api('GET', path, device).status_code, 403, path)
            for path in ('login', 'login/mfa', 'invite/look', 'invite/accept'):
                self.assertEqual(self.api('POST', f'/api/app/{path}', json={}).status_code, 404, path)
            self.login()
            self.assertEqual(self.client.get('/api/videos?sort=updated_at desc').status_code, 200)
        self.assertEqual(self.api('GET', '/api/app/me', device).status_code, 200)

    def test_a_typo_stops_the_start(self):
        from fireshare import env_settings
        self.assertEqual(env_settings.validate({'ENABLE_HEARTH': 'ture'}), ["ENABLE_HEARTH: 'ture' is not true or false"])
        self.assertEqual(env_settings.validate({'ENABLE_HEARTH': ' '}), [])
        for name, value in (('HEARTH_SHARE_MAX_SIZE', '900p'), ('HEARTH_SHARE_MAX_FPS', '61'), ('HEARTH_SHARE_MAX_MBPS', '0'),
                            ('HEARTH_PUBLIC_IP', 'example.com'), ('HEARTH_VOICE', 'maybe'), ('HEARTH_MAX_SHARES', '-1')):
            self.assertEqual(len(env_settings.validate({name: value})), 1, name)


class ServiceTestCase(RoomsTestCase):
    """Runs the service for real, on a port of its own, looking around often."""

    def serve(self, scenario):
        from fireshare import hearth_service

        async def go():
            self.service = hearth_service.HearthService(self.app)
            task = asyncio.ensure_future(self.service.run(port=0))
            while not hasattr(self.service, 'port'):
                await asyncio.sleep(0.01)
                if task.done():
                    task.result()
            try:
                await asyncio.wait_for(scenario(), 40)
            finally:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
        with mock.patch.object(hearth_service, 'LOOK_SECONDS', 0.1):
            asyncio.run(go())

    def connect(self, name=None, headers=None):
        from websockets.asyncio.client import connect
        if headers is None:
            headers = self.dev[name]['headers']
        return connect(f'ws://127.0.0.1:{self.service.port}/', additional_headers=headers)

    @staticmethod
    async def get(ws, kind, seconds=5):
        async def wait():
            while True:
                m = json.loads(await ws.recv())
                if m['type'] == kind:
                    return m
        return await asyncio.wait_for(wait(), seconds)

    async def nothing(self, ws, kind, seconds=0.4):
        with self.assertRaises(asyncio.TimeoutError):
            await self.get(ws, kind, seconds)

    @staticmethod
    async def say(ws, **msg):
        await ws.send(json.dumps(msg))

    @staticmethod
    async def off(f, *args, **kwargs):
        """Run something of Flask's outside the service's loop."""
        return await asyncio.get_running_loop().run_in_executor(None, lambda: f(*args, **kwargs))


class AdmitTest(ServiceTestCase):
    def test_who_gets_a_connection(self):
        from websockets.exceptions import InvalidStatus

        async def scenario():
            token = self.dev['sam']['headers']['Authorization']
            for headers, status in (({}, 401), ({'Authorization': 'Bearer fsd_' + 'a' * 43}, 401), ({'Authorization': 'Basic x'}, 401),
                                    (self.dev['out']['headers'], 403), ({'Authorization': token, 'Origin': 'https://evil.example'}, 403),
                                    ({'Authorization': token, 'Origin': 'null'}, 403),
                                    ([('Authorization', token), ('Authorization', token)], 401)):
                with self.assertRaises(InvalidStatus) as e:
                    async with self.connect(headers=headers):
                        pass
                self.assertEqual(e.exception.response.status_code, status, headers)
            async with self.connect('sam') as ws:
                hello = await self.get(ws, 'hello')
                self.assertEqual(hello['me']['username'], 'sam')
                self.assertEqual([r['name'] for r in hello['rooms']], ['general', 'Lounge'])
                people = {p['username']: p['online'] for p in hello['people']}
                self.assertEqual(people, {'owner': False, 'sam': True, 'ana': False, 'mod': False})
            open_ones = [await self.connect('ana') for _ in range(5)]
            with self.assertRaises(InvalidStatus) as e:
                await self.connect('ana')
            self.assertEqual(e.exception.response.status_code, 429)
            for ws in open_ones:
                await ws.close()
        self.serve(scenario)

    def test_what_ends_a_connection(self):
        from websockets.exceptions import ConnectionClosed

        async def ends(name, code, do, *args, **kwargs):
            async with self.connect(name) as ws:
                await self.get(ws, 'hello')
                await self.off(do, *args, **kwargs)
                with self.assertRaises(ConnectionClosed) as e:
                    while True:
                        await asyncio.wait_for(ws.recv(), 5)
                self.assertEqual(e.exception.rcvd.code, code)

        async def scenario():
            await ends('sam', 4401, self.api, 'POST', '/api/app/logout', self.dev['sam'])
            await ends('ana', 4403, self.change_user, 'ana', permissions='[]')
            await ends('mod', 4401, self.change_user, 'mod', disabled=True)
        self.serve(scenario)

    def test_changes_reach_everyone(self):
        async def scenario():
            async with self.connect('sam') as sam:
                await self.get(sam, 'hello')
                await self.off(self.make_room, 'clips')
                self.assertEqual((await self.get(sam, 'rooms'))['rooms'][-1]['name'], 'clips')
                await self.off(self.change_user, 'sam', permissions='["use_rooms"]')
                self.assertEqual((await self.get(sam, 'me'))['me']['permissions'], ['use_rooms'])
                async with self.connect('ana'):
                    people = (await self.get(sam, 'people'))['people']
                    while not any(p['username'] == 'ana' and p['online'] for p in people):
                        people = (await self.get(sam, 'people'))['people']
        self.serve(scenario)

    def test_how_someone_chose_to_be_shown(self):
        async def scenario():
            async with self.connect('sam') as sam, self.connect('ana') as ana:
                hello = await self.get(sam, 'hello')
                self.assertEqual(hello['me']['status'], 'online')

                async def choose(status):
                    await self.say(ana, type='status', status=status)
                    while (await self.get(ana, 'me'))['me']['status'] != status:
                        pass

                async def seen(want):
                    while True:
                        person = next(p for p in (await self.get(sam, 'people'))['people'] if p['username'] == 'ana')
                        if (person['online'], person['away']) == want:
                            return
                await choose('away')
                await seen((True, True))
                await choose('invisible')
                await seen((False, False))
                await self.say(ana, type='status', status='elsewhere')
                await choose('online')
                await seen((True, False))
        self.serve(scenario)

    def test_away_once_every_device_was_left(self):
        async def scenario():
            async with self.connect('sam') as sam:
                await self.get(sam, 'hello')

                async def seen(*want):
                    while True:
                        person = next(p for p in (await self.get(sam, 'people'))['people'] if p['username'] == 'ana')
                        if (person['online'], person['away']) == want:
                            return

                def shown():
                    with self.app.app_context():
                        person = next(p for p in self.service._people() if p['username'] == 'ana')
                        return person['online'], person['away']

                async def left(ws, conn, idle):
                    await self.say(ws, type='idle', idle=idle)
                    while conn.idle is not idle:
                        await asyncio.sleep(0.01)

                def newest(before):
                    return next(c for c in self.service.conns if c.uid == self.uid['ana'] and c not in before)
                async with self.connect('ana') as pc:
                    await self.get(pc, 'hello')
                    first = newest(())
                    async with self.connect('ana') as laptop:
                        self.assertEqual((await self.get(laptop, 'hello'))['me']['status'], 'online')
                        second = newest((first,))
                        await left(pc, first, True)
                        self.assertEqual(await self.off(shown), (True, False))
                        await left(laptop, second, True)
                        await seen(True, True)
                        await left(laptop, second, False)
                        await seen(True, False)
                    # The one still in use was closed.
                    await seen(True, True)
                    await left(pc, first, False)
                    await seen(True, False)
                    # What was chosen is no matter of whether someone is there.
                    await self.say(pc, type='status', status='invisible')
                    await seen(False, False)
                    await left(pc, first, True)
                    self.assertEqual(await self.off(shown), (False, False))
                    self.assertEqual(self.rows('User', id=self.uid['ana'])[0]['presence'], 'invisible')
        self.serve(scenario)

    def test_someone_connecting_hides_no_change_from_the_others(self):
        async def scenario():
            async with self.connect('sam') as sam:
                await self.get(sam, 'hello')
                with mock.patch.object(self.service, 'look'):  # between two looks
                    await self.off(self.make_room, 'clips')
                    async with self.connect('ana') as ana:
                        self.assertEqual(len((await self.get(ana, 'hello'))['rooms']), 3)
                self.assertEqual(len((await self.get(sam, 'rooms'))['rooms']), 3)
        self.serve(scenario)


class MessagesTest(ServiceTestCase):
    def test_a_conversation(self):
        async def scenario():
            async with self.connect('sam') as sam, self.connect('ana') as ana:
                await self.get(sam, 'hello'), await self.get(ana, 'hello')
                await self.say(sam, type='send', room=self.text, text='hi  \n\n\n\nthere\u202e\x00', nonce='n1')
                mine, theirs = await self.get(sam, 'message'), await self.get(ana, 'message')
                self.assertEqual((mine['nonce'], theirs.get('nonce'), theirs['message']['text']), ('n1', None, 'hi\n\nthere'))
                first = mine['message']['id']
                await self.say(ana, type='send', room=self.text, text='yo', reply_to=first)
                self.assertEqual((await self.get(sam, 'message'))['message']['reply_to'], first)
                await self.say(sam, type='edit', id=first, text='hello')
                edited = (await self.get(ana, 'edited'))['message']
                self.assertEqual((edited['text'], edited['edited_at'] is None), ('hello', False))
                await self.say(sam, type='delete', id=first)
                self.assertEqual((await self.get(ana, 'deleted'))['id'], first)
                self.assertEqual(self.rows('RoomMessage', id=first)[0]['text'], '')
                await self.say(ana, type='typing', room=self.text)
                self.assertEqual((await self.get(sam, 'typing'))['user'], self.uid['ana'])
        self.serve(scenario)

    def test_no_one_changes_anothers_words(self):
        async def scenario():
            async with self.connect('sam') as sam, self.connect('ana') as ana, self.connect('mod') as mod, self.connect('owner') as owner:
                await self.say(sam, type='send', room=self.text, text='mine')
                id_ = (await self.get(ana, 'message'))['message']['id']
                await self.say(ana, type='edit', id=id_, text='not yours')
                self.assertEqual((await self.get(ana, 'error'))['code'], 'target')
                await self.say(ana, type='delete', id=id_)
                self.assertEqual((await self.get(ana, 'error'))['code'], 'forbidden')
                # Nor may a moderator edit it, only delete it.
                await self.say(mod, type='edit', id=id_, text='not yours')
                self.assertEqual((await self.get(mod, 'error'))['code'], 'target')
                await self.say(mod, type='delete', id=id_)
                self.assertEqual((await self.get(sam, 'deleted'))['id'], id_)
                # Nor delete what an administrator said.
                await self.say(owner, type='send', room=self.text, text='rules')
                await self.get(owner, 'message')  # sam's
                id_ = (await self.get(owner, 'message'))['message']['id']
                await self.say(mod, type='delete', id=id_)
                self.assertEqual((await self.get(mod, 'error'))['code'], 'forbidden')
        self.serve(scenario)

    def test_a_voice_room_has_a_chat(self):
        async def scenario():
            async with self.connect('sam') as sam:
                await self.say(sam, type='send', room=self.voice, text='mic is broken')
                self.assertEqual((await self.get(sam, 'message'))['message']['room'], self.voice)
                r = await self.off(self.api, 'GET', f'/api/rooms/{self.voice}/messages', self.dev['ana'])
                self.assertEqual([m['text'] for m in r.json['messages']], ['mic is broken'])
        self.serve(scenario)

    def test_what_is_refused(self):
        async def scenario():
            async with self.connect('sam') as sam:
                for code, fields in (('room', {'room': 999, 'text': 'x'}),
                                     ('room', {'room': '1', 'text': 'x'}), ('room', {'room': True, 'text': 'x'}),
                                     ('long', {'room': self.text, 'text': 'x' * 2001}), ('long', {'room': self.text, 'text': ['x']}),
                                     ('media', {'room': self.text, 'media': {'type': 'video', 'id': 'nope'}}),
                                     ('media', {'room': self.text, 'media': {'type': ['video'], 'id': 'nope'}})):
                    await self.say(sam, type='send', nonce='q', **fields)
                    e = await self.get(sam, 'error')
                    self.assertEqual((e['code'], e['nonce']), (code, 'q'), fields)
                for junk in ('', 'x', '[]', '{}', '{"type": ["send"]}', '{"type": "run"}', '[' * 5000, b'\x00'):
                    await sam.send(junk)
                await self.say(sam, type='send', room=self.text, text='still here')
                self.assertEqual((await self.get(sam, 'message'))['message']['text'], 'still here')
                self.assertEqual(len(self.rows('RoomMessage')), 1)
        self.serve(scenario)

    def test_going_too_fast(self):
        from websockets.exceptions import ConnectionClosed

        async def scenario():
            async with self.connect('sam') as sam:
                for i in range(6):
                    await self.say(sam, type='send', room=self.text, text=str(i))
                self.assertEqual((await self.get(sam, 'error'))['code'], 'fast')
                with self.assertRaises(ConnectionClosed) as e:
                    for _ in range(80):
                        await self.say(sam, type='typing', room=self.text)
                    while True:
                        await asyncio.wait_for(sam.recv(), 5)
                self.assertEqual(e.exception.rcvd.code, 4429)
            async with self.connect('ana') as ana:
                with self.assertRaises(ConnectionClosed):
                    await ana.send('x' * 20000)
                    while True:
                        await asyncio.wait_for(ana.recv(), 5)
        self.serve(scenario)

    def test_reading_without_writing(self):
        self.change_user('ana', permissions='["use_rooms"]')

        async def scenario():
            async with self.connect('sam') as sam, self.connect('ana') as ana:
                await self.say(sam, type='send', room=self.text, text='news')
                first = (await self.get(ana, 'message'))['message']
                for what in ({'type': 'send', 'room': self.text, 'text': 'hi', 'nonce': 'n'},
                             {'type': 'react', 'id': first['id'], 'emoji': '\U0001f44d', 'on': True}):
                    await self.say(ana, **what)
                    no = await self.get(ana, 'error')
                    self.assertEqual((no['code'], no['text'], no.get('nonce')),
                                     ('forbidden', 'You don\'t have permission to write in rooms here.', what.get('nonce')))
                # Given it, they can at once.
                await self.off(self.change_user, 'ana', permissions='["use_rooms", "write_in_rooms"]')
                await self.say(ana, type='send', room=self.text, text='hi')
                self.assertEqual((await self.get(ana, 'message'))['message']['text'], 'hi')
        self.serve(scenario)

    def test_moderating(self):
        async def scenario():
            async with self.connect('sam') as sam, self.connect('ana') as ana, self.connect('mod') as mod:
                await self.say(sam, type='send', room=self.text, text='rude')
                await self.get(ana, 'message')
                await self.say(ana, type='mod', action='ban', user=self.uid['sam'])
                self.assertEqual((await self.get(ana, 'error'))['code'], 'forbidden')
                for user in (1, self.uid['mod'], None, 999):
                    await self.say(mod, type='mod', action='ban', user=user)
                    self.assertEqual((await self.get(mod, 'error'))['code'], 'forbidden')
                await self.say(mod, type='mod', action='timeout', user=self.uid['sam'], seconds=5)
                self.assertEqual((await self.get(mod, 'error'))['code'], 'action')
                await self.say(mod, type='mod', action='ban', user=self.uid['sam'])
                await self.get(ana, 'deleted')
                await self.say(sam, type='send', room=self.text, text='again')
                self.assertEqual((await self.get(sam, 'error'))['code'], 'restricted')
                await self.say(mod, type='mod', action='lift', user=self.uid['sam'])
                await asyncio.sleep(0.2)
                await self.say(sam, type='send', room=self.text, text='sorry')
                self.assertEqual((await self.get(ana, 'message'))['message']['text'], 'sorry')
        self.serve(scenario)

    def test_reactions(self):
        async def scenario():
            async with self.connect('sam') as sam, self.connect('ana') as ana:
                await self.say(sam, type='send', room=self.text, text='look')
                first = (await self.get(ana, 'message'))['message']
                self.assertEqual((first['reactions'], first['pinned']), ([], False))
                await self.say(ana, type='react', id=first['id'], emoji='\U0001f44d', on=True)
                self.assertEqual((await self.get(sam, 'reactions'))['reactions'],
                                 [{'emoji': '\U0001f44d', 'users': [self.uid['ana']]}])
                await self.say(sam, type='react', id=first['id'], emoji='\U0001f44d', on=True)
                self.assertEqual(sorted((await self.get(sam, 'reactions'))['reactions'][0]['users']),
                                 sorted([self.uid['ana'], self.uid['sam']]))
                # An edit keeps them.
                await self.say(sam, type='edit', id=first['id'], text='look here')
                self.assertEqual(len((await self.get(sam, 'edited'))['message']['reactions'][0]['users']), 2)
                await self.say(ana, type='react', id=first['id'], emoji='\U0001f44d', on=False)
                self.assertEqual((await self.get(sam, 'reactions'))['reactions'][0]['users'], [self.uid['sam']])
                got = await self.off(self.api, 'GET', f'/api/rooms/{self.text}/messages', self.dev['ana'])
                self.assertEqual(got.json['messages'][0]['reactions'][0]['users'], [self.uid['sam']])
                for bad in ('words', '', '1', None, '\U0001f44d' * 20):
                    await self.say(sam, type='react', id=first['id'], emoji=bad, on=True)
                    self.assertEqual((await self.get(sam, 'error'))['code'], 'emoji')
                await self.say(sam, type='delete', id=first['id'])
                await self.get(sam, 'deleted')
                self.assertEqual(self.rows('RoomReaction'), [])
                await self.say(sam, type='react', id=first['id'], emoji='\U0001f44d', on=True)
                self.assertEqual((await self.get(sam, 'error'))['code'], 'target')
        self.serve(scenario)

    def test_pinning(self):
        async def scenario():
            async with self.connect('sam') as sam, self.connect('mod') as mod:
                pins = lambda: self.off(self.api, 'GET', f'/api/rooms/{self.text}/pins', self.dev['sam'])
                await self.say(sam, type='send', room=self.text, text='rules')
                id_ = (await self.get(mod, 'message'))['message']['id']
                await self.say(sam, type='pin', id=id_, on=True)
                self.assertEqual((await self.get(sam, 'error'))['code'], 'forbidden')
                await self.say(mod, type='pin', id=id_, on=True)
                self.assertTrue((await self.get(sam, 'pinned'))['pinned'])
                self.assertEqual([m['text'] for m in (await pins()).json['messages']], ['rules'])
                await self.say(mod, type='pin', id=id_, on=False)
                self.assertFalse((await self.get(sam, 'pinned'))['pinned'])
                self.assertEqual((await pins()).json['messages'], [])
                await self.say(mod, type='pin', id=id_, on=True)
                await self.get(sam, 'pinned')
                await self.say(sam, type='delete', id=id_)
                await self.get(sam, 'deleted')
                self.assertEqual((await pins()).json['messages'], [])
        self.serve(scenario)

    def test_a_reply_brings_what_it_answers(self):
        async def scenario():
            async with self.connect('sam') as sam, self.connect('ana') as ana:
                await self.say(sam, type='send', room=self.text, text='first')
                got = await self.get(ana, 'message')
                self.assertNotIn('quoted', got)
                await self.say(ana, type='send', room=self.text, text='yo', reply_to=got['message']['id'])
                answer = await self.get(sam, 'message')
                while answer['message']['text'] != 'yo':
                    answer = await self.get(sam, 'message')
                quoted = answer['quoted']
                self.assertEqual((quoted['id'], quoted['name'], quoted['text']), (got['message']['id'], 'sam', 'first'))
                await self.say(ana, type='send', room=self.text, text='what?', reply_to=9999)
                answer = await self.get(sam, 'message')
                self.assertEqual((answer['message']['reply_to'], answer.get('quoted')), (None, None))
        self.serve(scenario)

    def test_who_was_mentioned_while_away(self):
        def mentions(name):
            rooms = self.api('GET', '/api/rooms', self.dev[name]).json['rooms']
            return next(r['mentions'] for r in rooms if r['id'] == self.text)

        async def scenario():
            ids = []
            async with self.connect('sam') as sam:
                for text in ('hi @ana', 'hi @Ana, and @mod.', 'hi @anabel', 'me@ana.com https://x.com/@ana', '@sam'):
                    await self.say(sam, type='send', room=self.text, text=text)
                    ids.append((await self.get(sam, 'message'))['message']['id'])
                self.assertEqual(await self.off(mentions, 'ana'), ids[:2])
                self.assertEqual(await self.off(mentions, 'mod'), ids[1:2])
                self.assertEqual(await self.off(mentions, 'sam'), [])  # their own
                await self.say(sam, type='delete', id=ids[1])
                await self.get(sam, 'deleted')
                self.assertEqual(await self.off(mentions, 'ana'), ids[:1])
            async with self.connect('ana') as ana:
                await self.say(ana, type='read', room=self.text, id=ids[0])
                await self.say(ana, type='send', room=self.text, text='here')
                await self.get(ana, 'message')
            self.assertEqual(await self.off(mentions, 'ana'), [])
        self.serve(scenario)

    def test_reading_on_one_device_marks_it_on_the_other(self):
        async def scenario():
            async with self.connect('sam') as one, self.connect('sam') as two, self.connect('ana') as ana:
                await self.say(ana, type='send', room=self.text, text='x')
                id_ = (await self.get(one, 'message'))['message']['id']
                await self.say(one, type='read', room=self.text, id=id_ + 50)  # there is none
                await self.say(one, type='read', room=self.text, id=id_)
                self.assertEqual((await self.get(two, 'read'))['id'], id_)
                await self.nothing(ana, 'read')
        self.serve(scenario)

    def test_old_messages_go(self):
        from fireshare import db
        from fireshare.models import RoomMessage
        from fireshare.hearth_service import HearthService
        self.api('PUT', '/api/hearth/settings', self.dev['owner'], json={'keep_messages_days': 30})
        with self.app.app_context():
            for days in (31, 29):
                db.session.add(RoomMessage(room_id=self.text, user_id=1, name='o', text=str(days), deleted=False,
                                           created_at=datetime.utcnow() - timedelta(days=days)))
            db.session.commit()
            HearthService(self.app).sweep()
        self.assertEqual([m['text'] for m in self.rows('RoomMessage')], ['29'])

    def test_what_comes_after_all_old_messages_went_is_unread(self):
        from fireshare import db
        from fireshare.models import RoomMessage, RoomRead
        from fireshare.hearth_service import HearthService
        self.save(keep_messages_days=7)

        def add(days):
            m = RoomMessage(room_id=self.text, user_id=1, name='o', text='x', deleted=False,
                            created_at=datetime.utcnow() - timedelta(days=days))
            db.session.add(m)
            db.session.flush()
            return m.id
        with self.app.app_context():
            last = [add(8) for _ in range(3)][-1]
            db.session.add(RoomRead(user_id=self.uid['sam'], room_id=self.text, message_id=last))
            db.session.commit()
            HearthService(self.app).sweep()
            add(0)
            db.session.commit()
        room = self.api('GET', '/api/rooms', self.dev['sam']).json['rooms'][0]
        self.assertGreater(room['newest'], room['read'])


class VoiceWatchTest(RoomsTestCase):
    """What the service does each second about who is in voice."""

    def look(self):
        from fireshare.hearth_service import HearthService
        return HearthService(self.app)._look_at_voice()

    def test_who_is_told_to_be_in_voice(self):
        sam = self.uid['sam']
        d = self.session_id('sam')
        self.lk.join(self.voice, f'u{sam}', d, tracks=[{'muted': False}])
        self.lk.join(self.voice, f'u{sam}-share', d, tracks=[{'type': 'VIDEO'}, {}])
        self.lk.join(self.voice, f'u{sam}-watch-00ff00ff', d)
        who = self.look()[self.voice]
        self.assertEqual([(w['user'], w['muted'], w['sharing'], w['watching']) for w in who], [(sam, False, True, True)])
        self.assertEqual(self.lk.removed, [])

    def test_who_is_removed(self):
        from fireshare import moderation
        sam, d = self.uid['sam'], self.session_id('sam')

        def fresh():
            self.lk.rooms, self.lk.removed = {}, []
            for identity in (f'u{sam}', f'u{sam}-share', f'u{sam}-watch-00ff00ff'):
                self.lk.join(self.voice, identity, d)
        fresh()
        self.change_user('sam', permissions=json.dumps(MEMBER))
        self.look()
        self.assertEqual(self.lk.removed, [(f'room-{self.voice}', f'u{sam}-share')])
        fresh()
        with self.app.app_context():
            r = moderation.restrict(sam, None, 'sam', 600, by=1)
        self.look()
        self.assertEqual(self.lk.who(self.voice), [])
        with self.app.app_context():
            from fireshare import db
            from fireshare.models import LiveChatRestriction
            LiveChatRestriction.query.delete()
            db.session.commit()
        fresh()
        self.change_user('sam', permissions='[]')
        self.look()
        self.assertEqual(self.lk.who(self.voice), [])
        self.change_user('sam', permissions=json.dumps([*MEMBER, 'share_screen']))
        fresh()
        self.look()
        self.assertEqual(len(self.lk.who(self.voice)), 3)
        self.api('POST', '/api/app/logout', self.dev['sam'])
        self.look()
        self.assertEqual(self.lk.who(self.voice), [])

    def test_others_devices_and_odd_names_are_removed(self):
        self.lk.join(self.voice, f"u{self.uid['sam']}", self.session_id('ana'))
        self.lk.join(self.voice, 'someone', self.session_id('ana'))
        self.lk.join(self.voice, f"u{self.uid['ana']}", None)
        self.look()
        self.assertEqual(self.lk.who(self.voice), [])

    def test_one_room_at_a_time(self):
        other, sam, d = self.make_room('Other', 'voice'), self.uid['sam'], self.session_id('sam')
        self.lk.join(self.voice, f'u{sam}', d, joined=100)
        self.lk.join(self.voice, f'u{sam}-share', d, joined=101)
        self.lk.join(other, f'u{sam}', d, joined=200)
        self.assertEqual(list(self.look()), [other])
        self.assertEqual(self.lk.who(self.voice), [])

    def test_people_past_the_limit_are_removed(self):
        from fireshare.hearth_service import HearthService
        self.save(max_people=2)
        service = HearthService(self.app)
        service._look_at_voice()

        def join(name, joined):
            self.lk.join(self.voice, f'u{self.uid[name]}', self.session_id(name), joined=joined)

        def there():
            return {w['user'] for w in service._look_at_voice().get(self.voice, [])}
        # All of them had a token from when there was room.
        for n, name in enumerate(('owner', 'sam', 'ana', 'mod')):
            join(name, 100 + n)
        first = {self.uid['owner'], self.uid['sam']}
        self.assertEqual(there(), first)
        self.assertEqual(self.lk.who(self.voice), sorted(f'u{u}' for u in first))
        # Who was there stays, whoever comes and whatever clock they come with.
        join('ana', 1)
        self.assertEqual(there(), first)
        # So too with a lower limit, which new people are held to.
        self.save(max_people=3)
        join('ana', 200)
        self.assertEqual(len(there()), 3)
        self.save(max_people=2)
        self.assertEqual(len(there()), 3)
        join('mod', 300)
        self.assertEqual(there(), first | {self.uid['ana']})
        # And with a service that has just started.
        self.assertEqual(len(HearthService(self.app)._look_at_voice()[self.voice]), 3)

    def test_screens_past_the_limit_are_removed(self):
        from fireshare.hearth_service import HearthService
        self.save(max_shares=1)
        service = HearthService(self.app)
        for name in ('owner', 'sam'):
            self.lk.join(self.voice, f'u{self.uid[name]}', self.session_id(name), joined=100)
        service._look_at_voice()
        sam, d = self.uid['sam'], self.session_id('sam')
        direct = {'key': (sam, 'share'), 'identity': f'u{sam}-direct-share', 'uid': sam, 'kind': 'share', 'device': d,
                  'room': self.voice, 'joined': 101, 'muted': False, 'sending': True, 'of': None, 'server': False}
        gone = []
        service._look_at_voice([direct], gone)
        # The same screen over the server as well is no second one. Someone else's is.
        self.lk.join(self.voice, f'u{sam}-share', d, joined=102)
        self.lk.join(self.voice, f"u{self.uid['owner']}-share", self.session_id('owner'), joined=102)
        service._look_at_voice([direct], gone)
        self.assertEqual((gone, self.lk.removed), ([], [(f'room-{self.voice}', f"u{self.uid['owner']}-share")]))
        # Once it ended, the other may.
        self.lk.rooms[f'room-{self.voice}'] = [p for p in self.lk.rooms[f'room-{self.voice}'] if not p['identity'].endswith('-share')]
        service._look_at_voice([], gone)
        self.lk.join(self.voice, f"u{self.uid['owner']}-share", self.session_id('owner'), joined=103)
        self.assertEqual({w['user'] for w in service._look_at_voice([], gone)[self.voice] if w['sharing']}, set())
        self.assertIn(f"u{self.uid['owner']}-share", self.lk.who(self.voice))

    def test_a_share_goes_with_the_voice(self):
        self.lk.join(self.voice, f"u{self.uid['sam']}-share", self.session_id('sam'))
        self.look()
        self.assertEqual(self.lk.who(self.voice), [])

    def test_rooms_that_arent_there_are_closed(self):
        self.lk.join(77, f"u{self.uid['sam']}", self.session_id('sam'))
        self.look()
        self.assertEqual(self.lk.rooms, {})

    def test_livekit_not_answering_changes_nothing(self):
        self.lk.down = True
        self.assertIsNone(self.look())


class RoutesTest(RoomsTestCase):
    """HEARTH_SHARE_ROUTE and HEARTH_VOICE_ROUTE: what goes from app to app, and what through here."""

    def route(self, **env):
        self._patch(mock.patch.dict(os.environ, {f'HEARTH_{k.upper()}_ROUTE': v for k, v in env.items()}))

    def ask(self, what, name='sam', **body):
        return self.api('POST', f'/api/rooms/{self.voice}/{what}', self.dev[name], json=body)

    def test_what_each_value_means(self):
        from fireshare import hearth
        for env, share, voice in (({}, 'prefer-direct', 'server'), ({'HEARTH_SHARE_ROUTE': ' Direct '}, 'direct', 'server'),
                                  ({'HEARTH_SHARE_ROUTE': 'server'}, 'server', 'server'),
                                  ({'HEARTH_VOICE_ROUTE': 'prefer_direct'}, 'prefer-direct', 'prefer-direct'),
                                  # There is no LiveKit for a screen to go through then.
                                  ({'HEARTH_VOICE_ROUTE': 'direct'}, 'direct', 'direct')):
            self.assertEqual(hearth.routes(env), {'share': share, 'voice': voice}, env)
            self.assertEqual(hearth.uses_livekit(env), voice != 'direct')

    def test_a_typo_stops_the_start(self):
        from fireshare import env_settings
        for env, words in (({'HEARTH_SHARE_ROUTE': 'dircet'}, 'HEARTH_SHARE_ROUTE'), ({'HEARTH_VOICE_ROUTE': 'p2p'}, 'HEARTH_VOICE_ROUTE'),
                           ({'HEARTH_VOICE_ROUTE': 'direct', 'HEARTH_SHARE_ROUTE': 'server'}, 'needs LiveKit')):
            errors = env_settings.validate(env)
            self.assertEqual(len(errors), 1, env)
            self.assertIn(words, errors[0])
        self.assertEqual(env_settings.validate({'HEARTH_VOICE_ROUTE': 'direct', 'HEARTH_SHARE_ROUTE': 'direct'}), [])

    def test_a_share_as_it_comes(self):
        self.lk.join(self.voice, f"u{self.uid['sam']}", self.session_id('sam'))
        r = self.ask('share', direct=True)
        self.assertEqual((r.status_code, r.json['route'], r.json['stun']), (200, 'prefer-direct', ['stun.cloudflare.com:3478']))
        self.assertIn('token', r.json)
        # An app that knows nothing of it goes over the server, as it always did.
        self.assertEqual(self.ask('share').json['route'], 'server')
        self.assertEqual(claims(self.ask('watch', user=7).json['token'])['metadata'],
                         json.dumps({'device': self.session_id('sam'), 'kind': 'watch', 'of': 7}))

    def test_a_share_that_must_be_direct(self):
        self.route(share='direct')
        self.assertEqual(self.ask('share', direct=True).status_code, 409)  # not in the room
        self.lk.join(self.voice, f"u{self.uid['sam']}", self.session_id('sam'))
        r = self.ask('share', direct=True)
        self.assertEqual((r.status_code, r.json['route']), (200, 'direct'))
        self.assertNotIn('token', r.json)
        for r in (self.ask('share'), self.ask('watch', user=7)):
            self.assertEqual(r.status_code, 409)
            self.assertNotIn('token', r.json)
        self.assertIn('token', self.ask('voice', direct=True).json)

    def test_direct_voice_takes_no_livekit(self):
        self.route(voice='direct')
        self.lk.down = True
        r = self.ask('voice', direct=True)
        self.assertEqual((r.status_code, r.json['route']), (200, 'direct'))
        self.assertNotIn('token', r.json)
        self.assertEqual(self.ask('voice').status_code, 409)
        self.assertEqual(self.ask('share', direct=True).json['route'], 'direct')
        self.assertEqual(self.ask('share', 'ana', direct=True).status_code, 403)
        check = self.api('GET', '/api/hearth/check', self.dev['owner']).json
        self.assertEqual((check['running'], check['routes']), (True, {'share': 'direct', 'voice': 'direct'}))
        self.assertTrue(self.client.get('/api/app/info').json['voice'])
        self.assertEqual(self.api('DELETE', f'/api/rooms/{self.voice}', self.dev['owner'], json={}).status_code, 200)


class DirectTest(ServiceTestCase):
    """What the service does for apps that connect to each other, over real WebSockets."""

    def setUp(self):
        super().setUp()
        self.seen, self.kept = {}, {}

    def route(self, **env):
        self._patch(mock.patch.dict(os.environ, {f'HEARTH_{k.upper()}_ROUTE': v for k, v in env.items()}))

    async def until(self, ws, test):
        """The people in the voice room, once they are as wanted: only changes are told of,
        and what else comes meanwhile is kept for get()."""
        async def wait():
            while True:
                people = self.seen.get(ws)
                if people is not None and test(people):
                    return people
                m = await self.next(ws)
                if m['type'] not in ('hello', 'voice'):
                    self.kept.setdefault(ws, []).append(m)
        return await asyncio.wait_for(wait(), 5)

    async def next(self, ws):
        m = json.loads(await ws.recv())
        if m['type'] in ('hello', 'voice'):
            self.seen[ws] = m['voice'].get(str(self.voice), [])
        return m

    async def get(self, ws, kind, seconds=5):
        async def wait():
            kept = self.kept.setdefault(ws, [])
            for m in kept:
                if m['type'] == kind:
                    kept.remove(m)
                    return m
            while True:
                m = await self.next(ws)
                if m['type'] == kind:
                    return m
        return await asyncio.wait_for(wait(), seconds)

    async def enter(self, ws, name, **more):
        await self.say(ws, type='voice', on=True, room=self.voice, **more)
        await self.until(ws, lambda people: self.uid[name] in [p['user'] for p in people])

    def test_a_call_without_livekit(self):
        self.route(voice='direct')
        self.lk.down = True

        async def scenario():
            async with self.connect('sam') as sam, self.connect('ana') as ana, self.connect('mod') as mod:
                hello = await self.get(mod, 'hello')
                self.assertEqual((hello['routes'], hello['stun']), ({'share': 'direct', 'voice': 'direct'}, ['stun.cloudflare.com:3478']))
                await self.enter(sam, 'sam')
                await self.enter(ana, 'ana', muted=True)
                people = await self.until(mod, lambda p: len(p) == 2)
                self.assertEqual({p['user']: p['muted'] for p in people}, {self.uid['sam']: False, self.uid['ana']: True})
                await self.say(sam, type='signal', to=self.uid['ana'], data={'sdp': 'x'})
                got = await self.get(ana, 'signal')
                self.assertEqual((got['from'], got['data']), (self.uid['sam'], {'sdp': 'x'}))
                # Someone outside the room reaches nobody in it, and isn't reached.
                await self.say(mod, type='signal', to=self.uid['ana'], data={'sdp': 'y'})
                await self.say(sam, type='signal', to=self.uid['mod'], data={'sdp': 'z'})
                await self.nothing(ana, 'signal')
                await self.nothing(mod, 'signal')
                # A screen, and who watches it.
                await self.say(sam, type='share', on=True, room=self.voice)
                await self.until(mod, lambda p: any(x['sharing'] for x in p))
                await self.say(ana, type='watch', on=True, user=self.uid['sam'])
                await self.until(mod, lambda p: any(x['watching'] and x['user'] == self.uid['ana'] for x in p))
                # Put out by a moderator, which nobody else may do.
                await self.say(ana, type='mod', action='kick', user=self.uid['sam'])
                self.assertEqual((await self.get(ana, 'error'))['code'], 'forbidden')
                await self.say(mod, type='mod', action='kick', user=self.uid['sam'])
                self.assertEqual((await self.get(sam, 'voice_end'))['why'], 'removed')
                await self.until(mod, lambda p: [x['user'] for x in p] == [self.uid['ana']])
                await self.say(ana, type='voice', on=False)
                await self.until(mod, lambda p: p == [])
        self.serve(scenario)

    def test_who_may_not_stay(self):
        self.route(voice='direct')

        async def scenario():
            async with self.connect('sam') as sam, self.connect('mod') as mod:
                await self.enter(sam, 'sam')
                await self.say(sam, type='share', on=True, room=self.voice)
                await self.until(mod, lambda p: any(x['sharing'] for x in p))
                await self.off(self.change_user, 'sam', permissions=json.dumps(MEMBER))
                await self.get(sam, 'share_end')
                await self.until(mod, lambda p: [x['sharing'] for x in p] == [False])
                await self.say(sam, type='share', on=True, room=self.voice)
                self.assertIn('permission', (await self.get(sam, 'share_end'))['text'])
                await self.say(mod, type='mod', action='timeout', user=self.uid['sam'], seconds=60)
                self.assertEqual((await self.get(sam, 'voice_end'))['why'], 'removed')
                await self.say(sam, type='voice', on=True, room=self.voice)
                self.assertEqual((await self.get(sam, 'voice_end'))['why'], 'refused')
        self.serve(scenario)

    def test_voice_ends_with_the_permission_and_not_with_writing(self):
        self.route(voice='direct')

        async def scenario():
            async with self.connect('sam') as sam, self.connect('mod') as mod:
                await self.enter(sam, 'sam')
                await self.off(self.change_user, 'sam', permissions='["use_rooms", "use_voice", "share_screen"]')
                await self.say(sam, type='share', on=True, room=self.voice)
                await self.until(mod, lambda p: any(x['sharing'] for x in p))
                await self.off(self.change_user, 'sam', permissions='["use_rooms", "write_in_rooms", "share_screen"]')
                self.assertEqual((await self.get(sam, 'voice_end'))['why'], 'removed')
                await self.until(mod, lambda p: p == [])
                await self.say(sam, type='voice', on=True, room=self.voice)
                self.assertIn('permission', (await self.get(sam, 'voice_end'))['text'])
        self.serve(scenario)

    def test_a_full_room_and_a_second_device(self):
        self.route(voice='direct')
        self.save(max_people=2)
        second = self.device('sam')

        async def scenario():
            async with self.connect('sam') as sam, self.connect('ana') as ana, self.connect('mod') as mod:
                await self.enter(sam, 'sam')
                await self.enter(ana, 'ana')
                await self.say(mod, type='voice', on=True, room=self.voice)
                self.assertIn('full', (await self.get(mod, 'voice_end'))['text'])
                async with self.connect(headers=second['headers']) as other:
                    await self.enter(other, 'sam')
                    self.assertEqual((await self.get(sam, 'voice_end'))['why'], 'elsewhere')
                    # Only the device that is in the room speaks for them, and hears.
                    await self.say(sam, type='signal', to=self.uid['ana'], data={'n': 1})
                    await self.say(other, type='signal', to=self.uid['ana'], data={'n': 2})
                    self.assertEqual((await self.get(ana, 'signal'))['data'], {'n': 2})
        self.serve(scenario)

    def test_connecting_to_many_at_once(self):
        from fireshare import hearth_service
        from websockets.exceptions import ConnectionClosed
        self.route(voice='direct')
        self._patch(mock.patch.object(hearth_service, 'BURST_SIGNAL', (150, 10.0)))

        async def scenario():
            async with self.connect('sam') as sam, self.connect('ana') as ana:
                await self.enter(sam, 'sam')
                await self.enter(ana, 'ana')
                for n in range(150):
                    await self.say(sam, type='signal', to=self.uid['ana'], data={'n': n})
                for n in range(150):
                    self.assertEqual((await self.get(ana, 'signal'))['data'], {'n': n})
                # There is an end to it still.
                await self.say(sam, type='signal', to=self.uid['ana'], data={})
                with self.assertRaises(ConnectionClosed) as e:
                    await self.get(sam, 'signal')
                self.assertEqual(e.exception.rcvd.code, 4429)
        self.serve(scenario)

    def test_a_connection_that_was_cut(self):
        from fireshare import hearth_service
        self.route(voice='direct')
        self._patch(mock.patch.object(hearth_service, 'GRACE_SECONDS', 0.8))

        async def scenario():
            async with self.connect('mod') as mod:
                async with self.connect('sam') as sam:
                    await self.enter(sam, 'sam')
                await self.until(mod, lambda p: len(p) == 1)
                await self.nothing(mod, 'voice', 0.5)
                async with self.connect('sam') as sam:
                    await self.say(sam, type='voice', on=True, room=self.voice)
                    await self.nothing(mod, 'voice', 1.2)
                await self.until(mod, lambda p: p == [])
        self.serve(scenario)

    def test_a_screen_also_goes_over_the_server_while_someone_needs_it(self):
        def there(name, kind='', **about):
            self.lk.join(self.voice, f'u{self.uid[name]}{kind}', self.session_id(name))
            self.lk.rooms[f'room-{self.voice}'][-1]['metadata'] = json.dumps({'device': self.session_id(name), **about})
        there('sam')
        there('ana')

        async def scenario():
            async with self.connect('sam') as sam, self.connect('ana') as ana:
                await self.get(sam, 'hello')
                await self.until(ana, lambda p: len(p) == 2)
                await self.say(sam, type='share', on=True, room=self.voice)
                await self.until(ana, lambda p: any(x['sharing'] for x in p))
                await self.say(ana, type='signal', to=self.uid['sam'], data={'offer': 1})
                self.assertEqual((await self.get(sam, 'signal'))['from'], self.uid['ana'])
                # Watching someone else's asks nothing of this one.
                there('ana', '-watch-00ff00ff', of=self.uid['mod'])
                await self.nothing(sam, 'share_need')
                there('ana', '-watch-00ff00fe', of=self.uid['sam'])
                self.assertTrue((await self.get(sam, 'share_need'))['server'])
                self.lk.rooms[f'room-{self.voice}'] = self.lk.rooms[f'room-{self.voice}'][:2]
                self.assertFalse((await self.get(sam, 'share_need'))['server'])
        self.serve(scenario)

    def test_nothing_is_passed_on_where_all_goes_over_the_server(self):
        self.route(share='server')
        for name in ('sam', 'ana'):
            self.lk.join(self.voice, f'u{self.uid[name]}', self.session_id(name))

        async def scenario():
            async with self.connect('sam') as sam, self.connect('ana') as ana:
                await self.until(ana, lambda p: len(p) == 2)
                await self.say(sam, type='signal', to=self.uid['ana'], data={'offer': 1})
                await self.nothing(ana, 'signal')
                await self.say(sam, type='share', on=True, room=self.voice)
                self.assertIn('over the server', (await self.get(sam, 'share_end'))['text'])
        self.serve(scenario)


@unittest.skipUnless(LIVEKIT, 'livekit-server is not installed')
class RealLiveKitTest(ServiceTestCase):
    relay = {}

    def setUp(self):
        super().setUp()
        from fireshare import hearth
        self._patch(mock.patch.object(hearth, 'livekit', REAL_LIVEKIT))
        # No address to look up from a test: this machine's own.
        with mock.patch.dict(os.environ, {'HEARTH_PUBLIC_IP': '127.0.0.1'} | self.relay), self.app.app_context():
            conf = hearth.livekit_config(self.app)
        path = self.data / 'livekit.yaml'
        path.write_text(conf)
        self.log = open(self.data / 'livekit.log', 'w+')
        proc = subprocess.Popen([LIVEKIT, '--config', str(path)], stdout=self.log, stderr=subprocess.STDOUT)
        self.addCleanup(self.log.close)
        self.addCleanup(proc.wait)
        # Not terminate(): LiveKit answers before it is all up, and one asked to end then goes on.
        self.addCleanup(proc.kill)
        for _ in range(100):
            try:
                if requests.get(hearth.LIVEKIT_API, timeout=1).ok:
                    return
            except requests.RequestException:
                time.sleep(0.1)
        self.fail(open(self.log.name).read())

    def signal(self, token):
        from websockets.asyncio.client import connect
        return connect(f'ws://127.0.0.1:7880/rtc?access_token={token}&protocol=15&auto_subscribe=1')

    def test_in_and_out(self):
        from fireshare import hearth
        from websockets.exceptions import ConnectionClosed, InvalidStatus

        async def scenario():
            r = await self.off(self.api, 'POST', f'/api/rooms/{self.voice}/voice', self.dev['sam'])
            self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
            token = r.json['token']
            async with self.connect('ana') as ana:
                await self.get(ana, 'hello')
                async with self.signal(token) as sam:
                    await sam.recv()
                    voice = await self.get(ana, 'voice', 10)
                    self.assertEqual([w['user'] for w in voice['voice'][str(self.voice)]], [self.uid['sam']])
                    # Signed out: put out of voice, and out again with the same token.
                    await self.off(self.api, 'POST', '/api/app/logout', self.dev['sam'])
                    with self.assertRaises(ConnectionClosed):
                        while True:
                            await asyncio.wait_for(sam.recv(), 10)
                self.assertEqual((await self.get(ana, 'voice', 10))['voice'], {})
            # A room Fireshare did not open, a changed token, and none.
            other = await self.off(self.make_room, 'Other', 'voice')
            body = token.split('.')
            for bad in (token[:-4] + 'AAAA', f'{body[0]}.{body[1]}.', ''):
                with self.assertRaises(InvalidStatus) as e:
                    await self.signal(bad)
                self.assertEqual(e.exception.response.status_code, 401)
            with self.app.app_context():
                from fireshare import db
                from fireshare.models import AppSession, Room, User
                unopened = hearth.voice_token(db.session.get(User, 1), AppSession.query.first(), db.session.get(Room, other))
            with self.assertRaises(InvalidStatus):
                await self.signal(unopened)
        self.serve(scenario)


class RealRelayTest(RealLiveKitTest):
    """The same, with the relay on: LiveKit takes its configuration, and answers without TLS."""
    relay = {'HEARTH_TURN_DOMAIN': 'turn.example.com'}

    def test_it_answers_and_asks_who_it_is(self):
        import socket
        import struct
        from fireshare import hearth
        ask = struct.pack('!HHI', 3, 8, hearth.STUN_COOKIE) + os.urandom(12) + struct.pack('!HHB3x', 0x19, 4, 17)
        with socket.create_connection(('127.0.0.1', hearth.LIVEKIT_TURN_PORT), timeout=5) as s:
            s.sendall(ask)
            answer = s.recv(2048)
        # Allocate, refused: 401, as no credentials went along.
        self.assertEqual((answer[:2], answer[8:20]), (b'\x01\x13', ask[8:20]))
        self.assertIn(b'\x00\x00\x04\x01', answer)


from fireshare.hearth import livekit as REAL_LIVEKIT  # noqa: E402  before any test replaces it
