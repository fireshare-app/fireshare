"""The mailbox for private messages: whose keys and whose messages, what waits, for how long,
and what is left once it was picked up. What is in the messages is the apps' business, so
here it is made up."""
import base64
import json
import os
import unittest
from datetime import datetime, timedelta
from unittest import mock

from test_hearth import RoomsTestCase, ServiceTestCase


def b64(n, seed=None):
    raw = os.urandom(n) if seed is None else bytes([seed]) * n
    return base64.b64encode(raw).decode().rstrip('=')


def signed(id_='a'):
    return {'id': id_, 'key': b64(32), 'sig': b64(64)}


def uid():
    return os.urandom(16).hex()


class PrivateTestCase:
    def setUp(self):
        super().setUp()
        self.ed, self.pc = {}, {}

    def register(self, name, dev=None, keys=2, ed=None, curve=None):
        dev = dev or self.dev[name]
        body = {'curve': curve or b64(32), 'ed': ed or b64(32), 'sig': b64(64), 'fallback': signed('f'),
                'one_time': [signed(f'k{i}') for i in range(keys)]}
        r = self.api('PUT', '/api/private/device', dev, json=body)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return r.json['device'], body

    def everyone(self, *names):
        for name in names:
            self.pc[name], body = self.register(name)
            self.ed[name] = body['ed']

    def people(self, name, *others):
        r = self.api('POST', '/api/private/devices', self.dev[name], json={'people': [self.uid[o] for o in others]})
        return r.json['people']


class KeysTest(PrivateTestCase, RoomsTestCase):
    def test_who_may(self):
        routes = [('GET', ''), ('PUT', '/device'), ('DELETE', '/device/1'), ('POST', '/devices'), ('POST', '/claim'),
                  ('POST', '/approve'), ('PUT', '/who'), ('PUT', '/block')]

        def codes(dev=None):
            return {self.api(m, '/api/private' + p, dev, json={} if m != 'GET' else None).status_code for m, p in routes}
        self.assertEqual(codes(), {401})
        self.assertEqual(codes(self.dev['out']), {403})
        self.change_user('mod', permissions='["use_rooms", "write_in_rooms"]')
        self.assertEqual(codes(self.dev['mod']), {403})
        self.assertNotIn('private', self.api('GET', '/api/app/me', self.dev['mod']).json['features'])
        self.login()  # on the website, where there are no keys
        self.assertEqual({self.client.open('/api/private' + p, method=m, json={} if m != 'GET' else None).status_code
                          for m, p in routes}, {403})
        self.assertIn('private', self.api('GET', '/api/app/me', self.dev['sam']).json['features'])
        self.save(private_messages=False)
        self.assertEqual(codes(self.dev['sam']), {404})
        self.assertNotIn('private', self.api('GET', '/api/app/me', self.dev['sam']).json['features'])
        self.save(private_messages=True)
        with mock.patch.dict(os.environ, {'ENABLE_HEARTH': ''}):
            self.assertEqual(codes(self.dev['sam']), {404})

    def test_a_pcs_keys(self):
        sam = self.dev['sam']
        self.assertEqual(self.api('GET', '/api/private', sam).json['device'], None)
        good = {'curve': b64(32), 'ed': b64(32), 'sig': b64(64), 'fallback': signed('f'), 'one_time': [signed('1'), signed('2')]}
        for change in ({'curve': 'x'}, {'ed': None}, {'sig': b64(32)}, {'fallback': None}, {'one_time': 'x'}, {'one_time': [{}]},
                       {'one_time': [signed(str(i)) for i in range(101)]}, {'ed': b64(32) + '\n'}):
            self.assertEqual(self.api('PUT', '/api/private/device', sam, json=good | change).status_code, 400, change)
        first = self.api('PUT', '/api/private/device', sam, json=good).json
        self.assertEqual((first['keys'], first['able']), (2, [self.uid['sam']]))
        # Again, with one it has and one it hasn't.
        again = self.api('PUT', '/api/private/device', sam, json=good | {'one_time': [signed('2'), signed('3')]}).json
        self.assertEqual((again['device'], again['keys']), (first['device'], 3))
        # Another account can't take them for its own.
        self.assertEqual(self.api('PUT', '/api/private/device', self.dev['ana'], json=good).status_code, 400)
        # Each key goes to one person, and then it's the one for when there are none.
        ask = lambda: self.api('POST', '/api/private/claim', self.dev['ana'], json={'devices': [first['device'], 999]}).json['keys']
        got = [ask()[str(first['device'])]['id'] for _ in range(5)]
        self.assertEqual(got, ['1', '2', '3', 'f', 'f'])
        self.assertEqual(self.api('GET', '/api/private', sam).json['keys'], 0)
        for bad in (None, 'x', [True], ['1'], list(range(61))):
            self.assertEqual(self.api('POST', '/api/private/claim', sam, json={'devices': bad}).status_code, 400, bad)

    def test_nobody_uses_up_a_pcs_keys(self):
        from fireshare import private_messages
        pc, _ = self.register('sam', keys=30)

        def claim(name):
            return self.api('POST', '/api/private/claim', self.dev[name], json={'devices': [pc]}).json['keys'][str(pc)]['id']
        got = [claim('ana') for _ in range(private_messages.CLAIMS_A_DAY + 3)]
        self.assertEqual((got.count('f'), len(set(got))), (3, private_messages.CLAIMS_A_DAY + 1))
        self.assertNotEqual(claim('mod'), 'f')

    def test_a_pc_goes_though_another_account_has_the_number_of_its_sign_in(self):
        from fireshare import db, private_messages
        from fireshare.models import AppSession, PrivateDevice
        dev = self.device('sam')
        pc, _ = self.register('sam', dev)
        with self.app.app_context():
            number = db.session.get(PrivateDevice, pc).session_id
            db.session.delete(db.session.get(AppSession, number))
            db.session.commit()
        self.device('ana')
        with self.app.app_context():
            self.assertEqual(db.session.get(AppSession, number).user_id, self.uid['ana'])
            db.session.get(PrivateDevice, pc).seen_at = datetime.utcnow() - timedelta(days=13)
            db.session.commit()
            private_messages.sweep()
            self.assertEqual((datetime.utcnow() - db.session.get(PrivateDevice, pc).seen_at).days, 13)
            db.session.get(PrivateDevice, pc).seen_at = datetime.utcnow() - timedelta(days=15)
            db.session.commit()
            private_messages.sweep()
            self.assertIsNone(db.session.get(PrivateDevice, pc))

    def test_a_pc_keeps_its_place_when_its_sign_in_ends(self):
        from fireshare import db
        from fireshare.models import User
        from werkzeug.security import generate_password_hash
        device, body = self.register('sam')
        with self.app.app_context():
            db.session.get(User, self.uid['sam']).password = generate_password_hash('secret', method='pbkdf2:sha256', salt_length=9)
            db.session.commit()
        self.assertEqual(self.rows('AppSession', user_id=self.uid['sam']), [])
        self.dev['sam'] = self.device('sam')
        again, _ = self.register('sam', ed=body['ed'], curve=body['curve'])
        self.assertEqual(again, device)
        # Someone else on this PC, or the same one with new keys: the old ones let go of the sign-in.
        other, _ = self.register('sam')
        self.assertEqual({d['id']: d['session_id'] is None for d in self.rows('PrivateDevice')}, {device: True, other: False})

    def test_signing_out_takes_the_pc_off(self):
        second = self.device('sam')
        self.everyone('sam', 'ana')
        other, _ = self.register('sam', second)
        self.assertEqual(len(self.people('ana', 'sam')[str(self.uid['sam'])]), 2)
        self.assertEqual(self.api('POST', '/api/app/logout', second).status_code, 200)
        self.assertEqual([d['id'] for d in self.people('ana', 'sam')[str(self.uid['sam'])]], [self.pc['sam']])
        self.assertEqual(self.rows('PrivateKey', device_id=other), [])
        # From the list of devices, and from the list of PCs.
        for how in ('/api/app/sessions/{session}', '/api/private/device/{pc}'):
            dev = self.device('sam')
            pc, _ = self.register('sam', dev)
            session = next(d['id'] for d in self.api('GET', '/api/app/sessions', dev).json['devices'] if d['this'])
            self.assertEqual(self.api('DELETE', how.format(pc=pc, session=session), self.dev['ana']).status_code, 404)
            self.assertEqual(self.api('DELETE', how.format(pc=pc, session=session), self.dev['sam']).status_code, 200)
            self.assertEqual(self.api('GET', '/api/app/me', dev).status_code, 401)
            self.assertEqual([d['id'] for d in self.people('ana', 'sam')[str(self.uid['sam'])]], [self.pc['sam']])
        self.assertEqual(self.api('DELETE', f"/api/private/device/{self.pc['sam']}", self.dev['sam']).status_code, 400)

    def test_one_pc_speaks_for_another_of_the_same_account(self):
        self.everyone('sam', 'ana')
        dev = self.device('sam')
        new, _ = self.register('sam', dev)
        sig = b64(64)
        for who, device, s in (('ana', new, sig), ('sam', self.pc['sam'], sig), ('sam', new, 'x'), ('sam', 99, sig), ('sam', 'x', sig)):
            r = self.api('POST', '/api/private/approve', self.dev[who], json={'device': device, 'sig': s})
            self.assertEqual(r.status_code, 409, (who, device))
        for s in (b64(64), sig):
            self.assertEqual(self.api('POST', '/api/private/approve', self.dev['sam'], json={'device': new, 'sig': s}).status_code, 200)
        found = {d['id']: d for d in self.people('ana', 'sam')[str(self.uid['sam'])]}
        self.assertEqual(found[new]['approvals'], [{'by': self.ed['sam'], 'sig': sig}])
        # What someone calls their PCs is theirs to know.
        self.assertNotIn('name', found[new])
        self.assertEqual(self.people('sam', 'sam')[str(self.uid['sam'])][1]['name'], 'PC')

    def test_an_account_takes_all_of_it_along(self):
        self.everyone('sam', 'ana')
        self.api('PUT', '/api/private/block', self.dev['ana'], json={'user': self.uid['sam'], 'on': True})
        self.login()
        self.assertEqual(self.client.delete(f"/api/admin/users/{self.uid['sam']}").status_code, 200)
        self.assertEqual([d['user_id'] for d in self.rows('PrivateDevice')], [self.uid['ana']])
        self.assertEqual({k['device_id'] for k in self.rows('PrivateKey')}, {self.pc['ana']})
        self.assertEqual(self.rows('PrivatePerson'), [])

    def test_the_limits(self):
        with mock.patch.dict(os.environ, {'HEARTH_MAX_PRIVATE_WAITING_MB': '50', 'HEARTH_PRIVATE_KEEP_DAYS': '3',
                                          'HEARTH_PRIVATE_MESSAGES': 'false'}):
            from fireshare import env_settings, hearth
            with self.app.app_context():
                conf = hearth.settings(env_settings.apply({}))
        self.assertEqual((conf['private_messages'], conf['private_waiting_mb'], conf['private_keep_days']), (False, 50, 3))


class MailTest(PrivateTestCase, ServiceTestCase):
    async def ready(self, ws, name):
        await self.get(ws, 'hello')
        await self.say(ws, type='private_ready', ed=self.ed[name])

    def message(self, frm, to, copies=None, body='aGk', seen=None, id_=None):
        return dict(type='private_send', id=id_ or uid(), to=self.uid[to], seen=seen if seen is not None else [self.pc[to]],
                    copies=[{'device': d, 'kind': 0, 'body': body} for d in (copies or [self.pc[to]])])

    def test_from_one_to_the_other_and_nobody_else(self):
        self.everyone('sam', 'ana', 'mod')

        async def scenario():
            async with self.connect('sam') as sam, self.connect('ana') as ana, self.connect('mod') as mod:
                for ws, name in ((sam, 'sam'), (ana, 'ana'), (mod, 'mod')):
                    await self.ready(ws, name)
                m = self.message('sam', 'ana')
                await self.say(sam, **m)
                self.assertEqual((await self.get(sam, 'private_sent'))['id'], m['id'])
                got = (await self.get(ana, 'private'))['mail'][0]
                self.assertEqual((got['id'], got['user'], got['device'], got['body']), (m['id'], self.uid['sam'], self.pc['sam'], 'aGk'))
                await self.nothing(mod, 'private')
                # Not anyone's to say that it has.
                await self.say(mod, type='private_got', mail=[got['n']])
                await self.nothing(sam, 'private_receipts')
                self.assertEqual(self.rows('PrivateMail')[0]['body'], 'aGk')
                await self.say(ana, type='private_got', mail=[got['n']])
                receipt = (await self.get(sam, 'private_receipts'))['receipts'][0]
                self.assertEqual((receipt['id'], receipt['device'], receipt['is']), (m['id'], self.pc['ana'], 'taken'))
                self.assertEqual([(r['body'], r['size']) for r in self.rows('PrivateMail')], [('', 0)])
                await self.say(ana, type='private_told', receipts=[receipt['n']])
                await self.nothing(ana, 'private')
                self.assertEqual(len(self.rows('PrivateMail')), 1)
                await self.say(sam, type='private_told', receipts=[receipt['n']])
                await self.nothing(sam, 'private')
                self.assertEqual(self.rows('PrivateMail'), [])
        self.serve(scenario)

    def test_it_waits_and_comes_in_order(self):
        self.everyone('sam', 'ana')
        ids = [uid() for _ in range(70)]

        async def scenario():
            from fireshare import private_messages
            from fireshare.models import PrivateDevice, User
            from fireshare import db, hearth

            def put():
                with self.app.app_context():
                    user, device = db.session.get(User, self.uid['sam']), db.session.get(PrivateDevice, self.pc['sam'])
                    for id_ in ids:
                        self.assertIsNone(private_messages.put(user, device, self.message('sam', 'ana', id_=id_), hearth.settings())[1])
            await self.off(put)
            async with self.connect('ana') as ana:
                await self.ready(ana, 'ana')
                first = (await self.get(ana, 'private'))['mail']
                self.assertEqual([m['id'] for m in first], ids[:30])
                await self.nothing(ana, 'private')
            # Cut off before it said so: the same ones again.
            async with self.connect('ana') as ana:
                await self.ready(ana, 'ana')
                got = []
                while len(got) < 70:
                    mail = (await self.get(ana, 'private'))['mail']
                    got += [m['id'] for m in mail]
                    await self.say(ana, type='private_got', mail=[m['n'] for m in mail])
                self.assertEqual(got, ids)
            async with self.connect('sam') as sam:
                await self.ready(sam, 'sam')
                self.assertEqual(len((await self.get(sam, 'private_receipts'))['receipts']), 70)
        self.serve(scenario)

    def test_what_is_refused(self):
        self.everyone('sam', 'ana', 'mod')

        async def scenario():
            async with self.connect('sam') as sam:
                await self.get(sam, 'hello')

                async def no(code, **change):
                    m = self.message('sam', 'ana') | change
                    await self.say(sam, **m)
                    e = await self.get(sam, 'error')
                    self.assertEqual((e['code'], e.get('nonce')), (code, m['id'] if isinstance(m['id'], str) else None), change)
                    self.service.conns and [c.sent.clear() for c in self.service.conns]
                await no('private_device')  # before it said which it is
                await self.say(sam, type='private_ready', ed=self.ed['ana'])
                self.assertEqual((await self.get(sam, 'error'))['code'], 'private_device')
                await self.say(sam, type='private_ready', ed=self.ed['sam'])
                copy = {'device': self.pc['ana'], 'kind': 0, 'body': 'aGk'}
                for bad in ([], 'x', [copy, copy], [copy | {'kind': 2}], [copy | {'kind': True}], [copy | {'body': ''}], [copy | {'body': '<b>'}],
                            [copy | {'device': '1'}], [copy | {'body': 'a' * (24 * 1024 + 1)}], [dict(copy, device=i) for i in range(13)]):
                    await no('private', copies=bad)
                await no('private', id='x')
                await no('private', seen='x')
                await no('private_gone', to=999)
                await no('private_gone', to=self.uid['sam'])
                await no('private_gone', to=self.uid['out'])
                # A PC it doesn't know of, one that isn't there, and one of someone else.
                await no('private_devices', seen=[])
                await no('private_devices', seen=[self.pc['ana'], 99])
                await no('private_devices', copies=[dict(copy, device=self.pc['mod'])])
                await no('private_devices', copies=[dict(copy, device=self.pc['sam'])])
                self.assertEqual(self.rows('PrivateMail'), [])
                self.save(private_waiting_mb=1)
                big = [dict(copy, body='a' * 24 * 1024)]
                for _ in range(42):
                    await self.say(sam, **self.message('sam', 'ana') | {'copies': big})
                    await self.get(sam, 'private_sent')
                    for c in self.service.conns:
                        c.sent.clear(), c.all.clear()
                await no('private_full', copies=big)
                # Nothing is sent twice.
                self.save(private_waiting_mb=500)
                m = self.message('sam', 'ana')
                for _ in range(2):
                    await self.say(sam, **m)
                    await self.get(sam, 'private_sent')
                self.assertEqual(len(self.rows('PrivateMail', uid=m['id'])), 1)
                self.save(private_messages=False)
                await no('private_device')
        self.serve(scenario)

    def test_to_all_of_someones_pcs_and_ones_own(self):
        self.everyone('sam', 'ana')
        laptop = self.device('sam')

        async def scenario():
            async with self.connect('sam') as sam, self.connect('ana') as ana:
                await self.ready(sam, 'sam'), await self.ready(ana, 'ana')
                await self.nothing(sam, 'private_devices')
                second, body = await self.off(self.register, 'sam', laptop)
                await self.get(sam, 'private_devices')
                await self.nothing(ana, 'private_devices')
                await self.say(sam, **self.message('sam', 'ana'))
                self.assertEqual((await self.get(sam, 'error'))['code'], 'private_devices')
                await self.say(sam, **self.message('sam', 'ana', copies=[self.pc['ana'], second], seen=[self.pc['ana'], second]))
                await self.get(ana, 'private')
                async with self.connect(headers=laptop['headers']) as other:
                    await self.get(other, 'hello')
                    await self.say(other, type='private_ready', ed=body['ed'])
                    mine = (await self.get(other, 'private'))['mail'][0]
                    self.assertEqual(mine['user'], self.uid['sam'])
                    await self.say(other, type='private_got', mail=[mine['n']])
                    await self.nothing(sam, 'private_receipts')
                    self.assertEqual([m['to_user'] for m in self.rows('PrivateMail')], [self.uid['ana']])
        self.serve(scenario)

    def test_blocking_is_not_told(self):
        self.everyone('sam', 'ana')
        self.assertEqual(self.api('PUT', '/api/private/block', self.dev['ana'],
                                  json={'user': self.uid['sam'], 'on': True}).json['blocked'], [self.uid['sam']])
        for bad in ({'user': self.uid['ana'], 'on': True}, {'user': 99, 'on': True}, {'user': '2', 'on': True}, {'user': 1}):
            self.assertEqual(self.api('PUT', '/api/private/block', self.dev['ana'], json=bad).status_code, 400, bad)

        async def scenario():
            async with self.connect('sam') as sam, self.connect('ana') as ana:
                await self.ready(sam, 'sam'), await self.ready(ana, 'ana')
                await self.say(sam, **self.message('sam', 'ana'))
                await self.get(sam, 'private_sent')
                await self.nothing(ana, 'private')
                self.assertEqual([(m['state'], m['body']) for m in self.rows('PrivateMail')], [('held', '')])
                await self.say(ana, **self.message('ana', 'sam'))
                self.assertEqual((await self.get(ana, 'error'))['code'], 'private_blocked')
                await self.off(self.api, 'PUT', '/api/private/block', self.dev['ana'], json={'user': self.uid['sam'], 'on': False})
                # Let back, what was held stays unread, and goes the way of what nobody picked up.
                await self.say(sam, **self.message('sam', 'ana'))
                self.assertEqual(len((await self.get(ana, 'private'))['mail']), 1)
                self.age(20)
                await self.off(self.sweep)
                self.assertEqual({m['state'] for m in self.rows('PrivateMail')}, {'expired'})
        self.serve(scenario)

    def test_only_from_people_they_know(self):
        self.everyone('sam', 'ana', 'mod')
        r = self.api('PUT', '/api/private/who', self.dev['ana'], json={'who': 'known', 'known': [self.uid['mod'], 99]})
        self.assertEqual(r.json['who'], 'known')
        self.assertEqual(self.api('PUT', '/api/private/who', self.dev['ana'], json={'who': 'x'}).status_code, 400)

        async def scenario():
            async with self.connect('sam') as sam, self.connect('ana') as ana, self.connect('mod') as mod:
                await self.ready(sam, 'sam'), await self.ready(ana, 'ana'), await self.ready(mod, 'mod')
                await self.say(mod, **self.message('mod', 'ana'))
                await self.get(mod, 'private_sent')
                await self.say(sam, **self.message('sam', 'ana'))
                self.assertEqual((await self.get(sam, 'error'))['code'], 'private_closed')
                # Whoever they write to can answer.
                await self.say(ana, **self.message('ana', 'sam'))
                await self.get(ana, 'private_sent')
                await self.say(sam, **self.message('sam', 'ana'))
                await self.get(sam, 'private_sent')
                await self.off(self.api, 'PUT', '/api/private/who', self.dev['ana'], json={'who': 'everyone'})
                self.assertEqual(self.rows('PrivatePerson'), [])
        self.serve(scenario)

    def age(self, days):
        from fireshare import db
        from fireshare.models import PrivateMail
        with self.app.app_context():
            PrivateMail.query.update({PrivateMail.created_at: datetime.utcnow() - timedelta(days=days)})
            db.session.commit()

    def sweep(self):
        from fireshare import private_messages
        with self.app.app_context():
            return private_messages.sweep()

    def test_nothing_waits_for_ever(self):
        from fireshare import db
        from fireshare.models import AppSession, PrivateDevice
        self.everyone('sam', 'ana')
        second, _ = self.register('sam', self.device('sam'))

        async def scenario():
            async with self.connect('sam') as sam:
                await self.ready(sam, 'sam')
                both = [self.pc['ana'], second]
                await self.say(sam, **self.message('sam', 'ana', copies=both, seen=both))
                await self.get(sam, 'private_sent')
                self.age(13)
                self.assertEqual(self.sweep(), 0)
                self.age(15)
                self.assertEqual(self.sweep(), 1)
                self.assertEqual([(m['state'], m['body'], m['size']) for m in self.rows('PrivateMail')], [('expired', '', 0)])
                await self.say(sam, type='private_ready', ed=self.ed['sam'])
                self.assertEqual((await self.get(sam, 'private_receipts'))['receipts'][0]['is'], 'expired')
        self.serve(scenario)
        self.age(80)
        self.sweep()
        self.assertEqual(self.rows('PrivateMail'), [])
        # A PC whose sign-in ended stays a while, and one that is signed in stays.
        with self.app.app_context():
            AppSession.query.filter_by(user_id=self.uid['ana']).delete()
            PrivateDevice.query.update({PrivateDevice.seen_at: datetime.utcnow() - timedelta(days=13)})
            db.session.commit()
        self.sweep()
        self.assertEqual(len(self.rows('PrivateDevice')), 3)
        with self.app.app_context():
            PrivateDevice.query.update({PrivateDevice.seen_at: datetime.utcnow() - timedelta(days=15)})
            db.session.commit()
        self.sweep()
        self.assertEqual({d['user_id'] for d in self.rows('PrivateDevice')}, {self.uid['sam']})
        self.assertNotIn(self.pc['ana'], {k['device_id'] for k in self.rows('PrivateKey')})

    def test_a_ban_ends_what_waits(self):
        self.everyone('sam', 'ana', 'mod')

        async def scenario():
            async with self.connect('sam') as sam, self.connect('mod') as mod:
                await self.ready(sam, 'sam'), await self.get(mod, 'hello')
                await self.say(sam, **self.message('sam', 'ana'))
                await self.get(sam, 'private_sent')
                await self.say(mod, type='mod', action='ban', user=self.uid['sam'])
                await self.nothing(mod, 'error')
                self.assertEqual(self.rows('PrivateMail'), [])
                await self.say(sam, **self.message('sam', 'ana'))
                self.assertEqual((await self.get(sam, 'error'))['code'], 'restricted')
        self.serve(scenario)


del RoomsTestCase, ServiceTestCase  # or their tests run here as well


if __name__ == '__main__':
    unittest.main()
