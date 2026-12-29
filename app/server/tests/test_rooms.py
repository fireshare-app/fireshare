"""Tests for the desktop app's rooms: the API (api/rooms.py), the service that carries
messages (rooms_service.py) over real WebSockets, and voice, against a stand-in for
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
    """The calls rooms.livekit makes, answered from memory."""
    def __init__(self):
        self.rooms = {}
        self.down = False
        self.removed = []

    def __call__(self, method, body, app=None, timeout=3):
        from fireshare import rooms
        if self.down:
            raise rooms.LiveKitError('down')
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


class RoomsTestCase(DesktopTestCase):
    env = {'ENABLE_ROOMS': 'true'}

    def setUp(self):
        super().setUp()
        from fireshare import rooms
        self.lk = FakeLiveKit()
        self._patch(mock.patch.object(rooms, 'livekit', self.lk))
        rooms.make_key(self.app)
        self.uid = {'owner': 1}
        for name, permissions in (('sam', ['use_rooms', 'share_screen']), ('ana', ['use_rooms']),
                                  ('mod', ['use_rooms', 'moderate_live_chat']), ('out', ['upload'])):
            self.uid[name] = self.add_user(name, permissions)
        self.dev = {name: self.device(name) for name in self.uid}
        self.text = self.make_room('general')
        self.voice = self.make_room('Lounge', 'voice')

    def make_room(self, name, kind='text', **fields):
        r = self.api('POST', '/api/rooms', self.dev['owner'], json={'name': name, 'kind': kind, **fields})
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        return r.json['rooms'][-1]['id']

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
                  ('PUT', '/api/rooms/order'), ('GET', '/api/rooms/settings'), ('PUT', '/api/rooms/settings'),
                  ('GET', '/api/rooms/check')]
        for method, path in use + manage:
            self.assertEqual(self.api(method, path, json={} if method != 'GET' else None).status_code, 401, path)
            self.assertEqual(self.api(method, path, self.dev['out'], json={} if method != 'GET' else None).status_code, 403, path)
        for method, path in manage:
            self.assertEqual(self.api(method, path, self.dev['sam'], json={} if method != 'GET' else None).status_code, 403, path)
        # Someone in voice without share_screen.
        self.lk.join(v, f"u{self.uid['ana']}", self.session_id('ana'))
        self.assertEqual(self.api('POST', f'/api/rooms/{v}/share', self.dev['ana']).status_code, 403)

    def test_all_of_it_is_gone_with_rooms_off(self):
        with mock.patch.dict(os.environ, {'ENABLE_ROOMS': 'false'}):
            for rule in self.app.url_map.iter_rules():
                if rule.rule.startswith('/api/rooms'):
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
        r = self.api('PUT', '/api/rooms/settings', self.dev['owner'],
                     json={'max_people': 900, 'share_height': 99, 'share_mbps': 'x', 'keep_messages_days': -4, 'other': 1})
        self.assertEqual(r.json['settings'], {'max_people': 25, 'share_height': 1080, 'share_fps': 60,
                                              'share_mbps': 8, 'keep_messages_days': 0})
        with open(self.data / 'config.json') as f:
            self.assertNotIn('other', json.load(f)['rooms'])

    def test_a_setting_a_variable_holds(self):
        with mock.patch.dict(os.environ, {'ROOMS_MAX_PEOPLE': '5'}):
            r = self.api('PUT', '/api/rooms/settings', self.dev['owner'], json={'max_people': 20, 'share_mbps': 12}).json
            self.assertEqual((r['settings']['max_people'], r['settings']['share_mbps'], r['locked']), (5, 12, ['max_people']))
        self.assertEqual(self.api('GET', '/api/rooms/settings', self.dev['owner']).json['settings']['max_people'], 10)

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
        self.assertFalse(self.api('GET', '/api/rooms/check', self.dev['owner']).json['running'])


class LiveKitConfigTest(RoomsTestCase):
    def test_the_key_is_the_apps_alone(self):
        from fireshare import rooms
        path = self.data / '.livekit_key'
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        first = rooms.key(self.app)
        self.assertEqual(rooms.make_key(self.app), first)
        self.assertGreaterEqual(len(first[1]), 32)

    def test_what_livekit_is_told(self):
        from fireshare import rooms
        conf = json.loads(rooms.livekit_config(self.app, {}))
        self.assertEqual((conf['bind_addresses'], conf['room']['auto_create'], conf['turn']['enabled']), (['127.0.0.1'], False, False))
        self.assertEqual(conf['rtc']['stun_servers'], ['stun.cloudflare.com:3478'])
        conf = json.loads(rooms.livekit_config(self.app, {'ROOMS_PUBLIC_IP': '203.0.113.9'}))
        self.assertEqual((conf['rtc']['node_ip'], conf['rtc']['use_external_ip']), ('203.0.113.9', False))
        with self.assertRaises(ValueError):
            rooms.livekit_config(self.app, {'ROOMS_PUBLIC_IP': 'example.com'})


class ServiceTestCase(RoomsTestCase):
    """Runs the service for real, on a port of its own, looking around often."""

    def serve(self, scenario):
        from fireshare import rooms_service

        async def go():
            self.service = rooms_service.RoomsService(self.app)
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
        with mock.patch.object(rooms_service, 'LOOK_SECONDS', 0.1):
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
        from fireshare.rooms_service import RoomsService
        self.api('PUT', '/api/rooms/settings', self.dev['owner'], json={'keep_messages_days': 30})
        with self.app.app_context():
            for days in (31, 29):
                db.session.add(RoomMessage(room_id=self.text, user_id=1, name='o', text=str(days), deleted=False,
                                           created_at=datetime.utcnow() - timedelta(days=days)))
            db.session.commit()
            RoomsService(self.app).sweep()
        self.assertEqual([m['text'] for m in self.rows('RoomMessage')], ['29'])


class VoiceWatchTest(RoomsTestCase):
    """What the service does each second about who is in voice."""

    def look(self):
        from fireshare.rooms_service import RoomsService
        return RoomsService(self.app)._look_at_voice()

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
        self.change_user('sam', permissions='["use_rooms"]')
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
        self.change_user('sam', permissions='["use_rooms", "share_screen"]')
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


@unittest.skipUnless(LIVEKIT, 'livekit-server is not installed')
class RealLiveKitTest(ServiceTestCase):
    def setUp(self):
        super().setUp()
        from fireshare import rooms
        self._patch(mock.patch.object(rooms, 'livekit', REAL_LIVEKIT))
        # No address to look up from a test: this machine's own.
        conf = rooms.livekit_config(self.app, {'ROOMS_PUBLIC_IP': '127.0.0.1'})
        path = self.data / 'livekit.yaml'
        path.write_text(conf)
        self.log = open(self.data / 'livekit.log', 'w+')
        proc = subprocess.Popen([LIVEKIT, '--config', str(path)], stdout=self.log, stderr=subprocess.STDOUT)
        self.addCleanup(self.log.close)
        self.addCleanup(proc.wait)
        self.addCleanup(proc.terminate)
        for _ in range(100):
            try:
                if requests.get(rooms.LIVEKIT_API, timeout=1).ok:
                    return
            except requests.RequestException:
                time.sleep(0.1)
        self.fail(open(self.log.name).read())

    def signal(self, token):
        from websockets.asyncio.client import connect
        return connect(f'ws://127.0.0.1:7880/rtc?access_token={token}&protocol=15&auto_subscribe=1')

    def test_in_and_out(self):
        from fireshare import rooms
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
                unopened = rooms.voice_token(db.session.get(User, 1), AppSession.query.first(), db.session.get(Room, other))
            with self.assertRaises(InvalidStatus):
                await self.signal(unopened)
        self.serve(scenario)


from fireshare.rooms import livekit as REAL_LIVEKIT  # noqa: E402  before any test replaces it
