"""Files in private messages: who may upload one and who may download it, what is counted, and
when it is gone. The server never sees more than encrypted bytes, so here they are made up."""
import os
import unittest
from datetime import datetime, timedelta
from unittest import mock

from test_hearth import RoomsTestCase, ServiceTestCase
from test_private_messages import PrivateTestCase, uid

MB = 1024 * 1024


class FilesTestCase(PrivateTestCase):
    def register(self, name, dev=None, files=True, **kwargs):
        pc, body = super().register(name, dev, **kwargs)
        if files:
            self.api('PUT', '/api/private/device', dev or self.dev[name], json=body | {'files': True})
        return pc, body

    def begin(self, frm='sam', to='ana', size=1000, dev=None):
        return self.api('POST', '/api/private/files', dev or self.dev[frm], json={'to': self.uid[to], 'size': size})

    def part(self, id_, data, offset=0, dev=None):
        return self.api('PUT', f'/api/private/files/{id_}/data?offset={offset}', dev or self.dev['sam'], data=data,
                        content_type='application/octet-stream')

    def upload(self, data, frm='sam', to='ana', dev=None):
        r = self.begin(frm, to, len(data), dev)
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        r2 = self.part(r.json['id'], data, dev=dev or self.dev[frm])
        self.assertEqual(r2.json, {'received': len(data)})
        return r.json['id']

    def fetch(self, id_, name='ana', offset=0, dev=None):
        return self.api('GET', f'/api/private/files/{id_}/data?offset={offset}', dev or self.dev[name])

    def got(self, id_, name='ana', dev=None):
        return self.api('POST', f'/api/private/files/{id_}/got', dev or self.dev[name])

    def put(self, file, frm='sam', to='ana', copies=None, id_=None, **more):
        """Send the message, as the service does."""
        from fireshare import db, hearth, private_messages
        from fireshare.models import PrivateDevice, User
        with self.app.app_context():
            seen = [d.id for d in PrivateDevice.query.all() if d.user_id in (self.uid[frm], self.uid[to]) and d.id != self.pc[frm]]
            msg = {'id': id_ or uid(), 'to': self.uid[to], 'seen': seen, 'file': file,
                   'copies': [{'device': d, 'kind': 0, 'body': 'aGk'} for d in (copies or seen)]} | more
            return private_messages.put(db.session.get(User, self.uid[frm]), db.session.get(PrivateDevice, self.pc[frm]),
                                        msg, hearth.settings())[1]

    def take(self, name='ana', pc=None):
        from fireshare import private_messages
        with self.app.app_context():
            device = pc or self.pc[name]
            return private_messages.take(device, [m.id for m in private_messages.waiting_for(device, 0)])

    def sweep(self):
        from fireshare import private_messages
        with self.app.app_context():
            return private_messages.sweep()

    def change(self, model, **values):
        from fireshare import db, models
        with self.app.app_context():
            getattr(models, model).query.update(values)
            db.session.commit()

    def folder(self):
        return self.app.config['PATHS']['processed'] / 'private_files'

    def there(self):
        return sorted(p.name for p in self.folder().iterdir()) if self.folder().exists() else []

    def states(self):
        return sorted((m['to_device'], m['state']) for m in self.rows('PrivateMail'))

    def sent_today(self, name='sam'):
        from fireshare import private_files
        with self.app.app_context():
            return private_files.sent_today(self.uid[name])


class PrivateFilesTest(FilesTestCase, RoomsTestCase):
    def setUp(self):
        super().setUp()
        self.everyone('sam', 'ana', 'mod')

    def refused(self, r, status, code):
        self.assertEqual((r.status_code, r.json.get('code')), (status, code), r.get_data(as_text=True))

    def test_who_may(self):
        id_ = self.upload(b'x' * 100)
        routes = [('POST', ''), ('GET', f'/{id_}'), ('DELETE', f'/{id_}'), ('GET', f'/{id_}/data?offset=0'),
                  ('PUT', f'/{id_}/data?offset=0'), ('POST', f'/{id_}/got')]

        def codes(dev=None):
            return [self.api(m, '/api/private/files' + p, dev, json={} if m != 'GET' else None).status_code for m, p in routes]
        self.assertEqual(set(codes()), {401})
        self.assertEqual(set(codes(self.dev['out'])), {403})
        self.login()  # on the website
        self.assertEqual({self.client.open('/api/private/files' + p, method=m, json={} if m != 'GET' else None).status_code
                          for m, p in routes}, {403})
        # Signed in, but without keys, and someone else, whom it's neither from nor for.
        self.assertEqual(set(codes(self.dev['owner'])), {409})
        self.assertEqual(codes(self.dev['mod']), [400, 404, 404, 404, 404, 404])
        # Not even who it is for, before it is sent, nor whoever sends it.
        self.assertEqual((self.fetch(id_).status_code, self.fetch(id_, 'sam').status_code), (404, 404))
        self.save(private_messages=False)
        self.assertEqual(set(codes(self.dev['sam'])), {404})

    def test_only_with_permission_for_private_messages(self):
        id_ = self.upload(b'x' * 100)
        self.change_user('ana', permissions='["use_rooms", "write_in_rooms"]')
        self.refused(self.begin(), 403, 'private_closed')
        self.assertEqual(self.put(id_)[0], 'private_closed')
        self.change_user('sam', permissions='["use_rooms", "write_in_rooms"]')
        self.assertEqual({self.begin().status_code, self.part(id_, b'x').status_code, self.fetch(id_).status_code,
                          self.got(id_).status_code}, {403})

    def test_there_and_gone(self):
        data = os.urandom(20 * 1000)
        id_ = self.begin(size=len(data)).json['id']
        self.assertEqual(self.part(id_, data[:8000]).json, {'received': 8000})
        # Not before all of it is here.
        self.assertEqual(self.put(id_)[0], 'private_file')
        self.refused(self.part(id_, data[9000:], 9000), 409, 'offset')
        self.assertEqual(self.part(id_, data[9000:], 9000).json['received'], 8000)
        self.assertEqual(self.api('GET', f'/api/private/files/{id_}', self.dev['sam']).json['received'], 8000)
        # One sent again writes over itself.
        self.assertEqual(self.part(id_, data[4000:12000], 4000).json, {'received': 12000})
        self.refused(self.part(id_, data[12000:] + b'x', 12000), 413, 'size')
        self.refused(self.part(id_, b'', 12000), 413, 'size')
        self.assertEqual(self.part(id_, data[12000:], 12000).json, {'received': 20000})
        self.assertIsNone(self.put(id_))
        # Sent, it is nobody's to change.
        self.refused(self.part(id_, b'x'), 404, 'private_file')
        self.refused(self.api('DELETE', f'/api/private/files/{id_}', self.dev['sam']), 404, 'private_file')

        self.assertEqual(self.take(), set())  # no receipt for the message alone
        self.assertEqual([(m['state'], m['body']) for m in self.rows('PrivateMail')], [('fetching', '')])
        r = self.fetch(id_)
        self.assertEqual((r.data, r.headers['X-File-Size'], r.headers['Cache-Control']), (data, '20000', 'no-store'))
        self.assertEqual(self.fetch(id_, offset=15000).data, data[15000:])
        for offset in (20000, -1, 'x'):
            self.assertEqual(self.fetch(id_, offset=offset).status_code, 416)
        self.assertEqual(self.there(), [id_])
        self.assertEqual(self.got(id_).status_code, 200)
        self.assertEqual((self.there(), self.rows('PrivateFile')), ([], []))
        self.assertEqual([m['state'] for m in self.rows('PrivateMail')], ['taken'])
        self.assertEqual((self.fetch(id_).status_code, self.got(id_).status_code), (404, 404))

    def test_large_ones_go_in_parts(self):
        from fireshare import private_files
        with mock.patch.object(private_files, 'PART_BYTES', 1000):
            id_ = self.begin(size=2500).json['id']
            self.refused(self.part(id_, b'a' * 1001), 413, 'size')
            for i in range(3):
                self.part(id_, bytes([i]) * min(1000, 2500 - i * 1000), i * 1000)
            self.put(id_)
            self.assertEqual([len(self.fetch(id_, offset=o).data) for o in (0, 1000, 2000)], [1000, 1000, 500])

    def test_the_same_message_again(self):
        id_, message = self.upload(b'x' * 100), uid()
        for _ in range(2):
            self.assertIsNone(self.put(id_, id_=message))
        self.assertEqual(len(self.rows('PrivateMail')), 1)
        # Another one can't have it as well.
        self.assertEqual(self.put(id_)[0], 'private_file')
        self.got(id_)
        # The answer was lost, and by now they have it.
        self.assertIsNone(self.put(id_, id_=message))
        self.assertEqual(len(self.rows('PrivateMail')), 1)
        for bad in ('x', 5, id_ + '\n'):
            self.assertEqual(self.put(bad)[0], 'private')

    def test_someone_elses_upload(self):
        id_ = self.upload(b'x' * 100, frm='mod')
        self.assertEqual(self.put(id_)[0], 'private_file')
        # Or to someone it wasn't for: that they take it was asked about someone else.
        mine = self.upload(b'x' * 100, to='mod')
        self.assertEqual(self.put(mine, to='ana')[0], 'private_file')

    def test_every_pc_gets_it_before_it_goes(self):
        laptop, second = self.device('sam'), self.device('ana')
        mine, _ = self.register('sam', laptop)
        theirs, _ = self.register('ana', second)
        id_ = self.upload(b'x' * 100)
        self.assertEqual(self.sent_today(), 3 * 4096)
        self.assertIsNone(self.put(id_))
        for dev in (self.dev['ana'], laptop):
            self.assertEqual(self.fetch(id_, dev=dev).status_code, 200)
            self.assertEqual(self.got(id_, dev=dev).status_code, 200)
            self.assertEqual(self.there(), [id_])
        # Each once: that PC has it now.
        self.assertEqual(self.fetch(id_, dev=laptop).status_code, 404)
        self.assertEqual(self.states(), [(self.pc['ana'], 'taken'), (theirs, 'waiting')])
        # The last one is taken off, so nobody is left to wait for.
        self.assertEqual(self.api('DELETE', f'/api/private/device/{theirs}', self.dev['ana']).status_code, 200)
        self.assertEqual((self.there(), self.rows('PrivateFile')), ([], []))

    def test_copies_that_come_later(self):
        second = self.device('ana')
        theirs, _ = self.register('ana', second)
        id_, message = self.upload(b'x' * 100), uid()
        self.assertIsNone(self.put(id_, copies=[self.pc['ana']], id_=message, more=True))
        self.got(id_)
        self.assertEqual(self.there(), [id_])
        self.assertIsNone(self.put(id_, copies=[theirs], id_=message))
        self.assertEqual(self.fetch(id_, dev=second).status_code, 200)
        self.got(id_, dev=second)
        self.assertEqual(self.there(), [])
        # The app never came back with the rest.
        id_ = self.upload(b'x' * 100)
        self.put(id_, copies=[self.pc['ana']], more=True)
        self.got(id_)
        self.change('PrivateFile', active_at=datetime.utcnow() - timedelta(hours=25))
        self.sweep()
        self.assertEqual(self.there(), [])

    def test_a_pc_that_cant_take_files(self):
        old = self.device('ana')
        pc, _ = self.register('ana', old, files=False)
        self.assertEqual({d['id']: d['files'] for d in self.people('sam', 'ana')[str(self.uid['ana'])]}, {self.pc['ana']: True, pc: False})
        id_ = self.upload(b'x' * 100)
        self.put(id_)
        self.assertEqual({m['to_device']: m['file'] for m in self.rows('PrivateMail')}, {self.pc['ana']: id_, pc: None})
        self.assertEqual(self.fetch(id_, dev=old).status_code, 404)
        self.assertEqual(len(self.take(pc=pc)), 1)  # it has all it will get
        self.got(id_)
        self.assertEqual(self.there(), [])
        # Nobody to download it at all.
        self.change('PrivateDevice', files=False)
        self.refused(self.begin(), 409, 'private_old')

    def test_who_it_may_go_to(self):
        self.refused(self.begin(to='sam'), 403, 'private_gone')
        self.refused(self.begin(to='out'), 403, 'private_gone')
        self.api('PUT', '/api/private/who', self.dev['ana'], json={'who': 'known', 'known': []})
        self.refused(self.begin(), 403, 'private_closed')
        self.api('PUT', '/api/private/who', self.dev['ana'], json={'who': 'everyone'})
        self.api('PUT', '/api/private/block', self.dev['sam'], json={'user': self.uid['ana'], 'on': True})
        self.refused(self.begin(), 403, 'private_blocked')

    def test_blocking_is_not_told(self):
        laptop = self.device('sam')
        mine, _ = self.register('sam', laptop)
        self.api('PUT', '/api/private/block', self.dev['ana'], json={'user': self.uid['sam'], 'on': True})
        id_ = self.upload(b'x' * 5000)
        self.assertIsNone(self.put(id_))
        self.assertEqual(self.states(), sorted([(self.pc['ana'], 'held'), (mine, 'waiting')]))
        self.assertEqual(self.fetch(id_).status_code, 404)
        # Their own other PC gets it, or they'd notice.
        self.assertEqual(self.fetch(id_, dev=laptop).status_code, 200)
        self.got(id_, dev=laptop)
        self.assertEqual((self.there(), [f['state'] for f in self.rows('PrivateFile')]), ([], ['held']))
        from fireshare import private_messages
        with self.app.app_context():
            self.assertGreater(private_messages.waiting_bytes(self.uid['sam']), 5000)
        self.change('PrivateMail', created_at=datetime.utcnow() - timedelta(days=15))
        self.sweep()
        self.assertEqual((self.states(), self.rows('PrivateFile')), ([(self.pc['ana'], 'expired')], []))

    def test_blocked_while_it_waits(self):
        id_ = self.upload(b'x' * 100)
        self.put(id_)
        for who, other in (('ana', 'sam'), ('sam', 'ana')):
            self.api('PUT', '/api/private/block', self.dev[who], json={'user': self.uid[other], 'on': True})
        # As with text, what was sent before arrives.
        self.assertEqual((self.fetch(id_).status_code, self.got(id_).status_code), (200, 200))

    def test_the_restricted(self):
        from fireshare import moderation
        id_ = self.begin().json['id']
        with self.app.app_context():
            moderation.restrict(self.uid['sam'], None, 'sam', 600, by=1)
        self.refused(self.begin(), 403, 'restricted')
        self.refused(self.part(id_, b'x' * 1000), 403, 'restricted')

    def test_how_large(self):
        self.save(private_upload_mb=2)
        self.assertEqual(self.api('GET', '/api/private', self.dev['sam']).json['files'], {'max': 2 * MB, 'part': 8 * MB})
        full = 2 * MB + 16 * 32
        self.refused(self.begin(size=full + 1), 413, 'private_large')
        self.assertEqual(self.begin(size=full).status_code, 201)
        for bad in (0, -1, None, '5', True, 1.5):
            self.assertEqual(self.begin(size=bad).status_code, 400, bad)
        # The other limits hold for one file too, and so does the one on every upload.
        self.save(private_upload_mb=100, private_waiting_mb=1)
        self.assertEqual(self.api('GET', '/api/private', self.dev['sam']).json['files']['max'], MB)
        self.save(private_waiting_mb=500)
        with mock.patch.dict(self.app.config, {'MAX_UPLOAD_SIZE_GB': 0.01}):
            self.assertLess(self.api('GET', '/api/private', self.dev['sam']).json['files']['max'], 11 * MB)
        self.save(private_upload_mb=0)
        self.assertEqual(self.api('GET', '/api/private', self.dev['sam']).json['files']['max'], 0)
        self.refused(self.begin(), 403, 'private_no_files')

    def test_how_much_waits(self):
        self.save(private_waiting_mb=3)
        ids = [self.begin(size=MB).json['id'] for _ in range(2)]
        # Counted from the start, whatever arrived.
        self.refused(self.begin(size=int(1.1 * MB)), 409, 'private_full')
        self.assertEqual(self.begin('ana', 'sam', size=2 * MB).status_code, 201)
        self.assertEqual(self.api('GET', '/api/hearth/settings', self.dev['owner']).json['private_waiting_now'], 4 * MB)
        self.assertEqual(self.api('DELETE', f'/api/private/files/{ids[0]}', self.dev['sam']).status_code, 200)
        self.assertEqual(self.begin(size=int(1.1 * MB)).status_code, 201)
        from fireshare import private_files
        with mock.patch.object(private_files, 'MAX_OPEN', 2):
            self.refused(self.begin(size=1), 409, 'private_full')

    def test_how_much_in_a_day(self):
        self.save(private_daily_mb=3)
        a = self.begin(size=MB).json['id']
        self.assertEqual(self.sent_today(), MB)
        self.begin(size=MB)
        self.refused(self.begin(size=int(1.1 * MB)), 429, 'private_day')
        # What arrives twice counts twice.
        self.part(a, b'x' * (MB // 2))
        self.assertEqual(self.sent_today(), 2 * MB)
        self.part(a, b'x' * (MB // 2))
        self.assertEqual(self.sent_today(), 2 * MB + MB // 2)
        self.part(a, b'x' * (MB // 2))
        self.refused(self.part(a, b'x' * (MB // 2)), 429, 'private_day')
        # Cancelled: what never arrived is given back.
        self.api('DELETE', f'/api/private/files/{a}', self.dev['sam'])
        self.assertEqual(self.sent_today(), 2 * MB + MB // 2)
        self.change('PrivateTraffic', hour=datetime.utcnow() - timedelta(hours=25))
        self.assertEqual(self.sent_today(), 0)
        self.assertEqual(self.begin(size=2 * MB).status_code, 201)

    def test_downloading_over_and_over(self):
        from fireshare import private_files
        id_ = self.upload(b'x' * 1000)
        self.put(id_)
        with mock.patch.object(private_files, 'PART_BYTES', 1000):
            self.assertEqual([self.fetch(id_).status_code for _ in range(4)], [200, 200, 200, 429])

    def test_the_servers_own_room(self):
        from fireshare import storage_usage, upload_limits
        with mock.patch.dict(self.app.config, {'STORAGE_LIMIT_GB': 0.001}):
            self.refused(self.begin(size=2 * MB), 507, 'private_room')
        with mock.patch.object(upload_limits, 'disk_space', return_value=(10**12, 1000)):
            self.refused(self.begin(), 507, 'private_room')
        self.assertEqual((self.rows('PrivateFile'), self.there(), self.sent_today()), ([], [], 0))
        self.upload(b'x' * 1000)
        with self.app.app_context():
            storage_usage.invalidate()
            usage = storage_usage.library_usage()
        self.assertEqual(usage['private_bytes'], 1000)
        self.assertGreaterEqual(usage['used_bytes'], 1000)

    def test_nothing_waits_for_ever(self):
        old = self.upload(b'x' * 100)
        self.put(old)
        self.take()
        begun = self.begin().json['id']
        self.change('PrivateFile', active_at=datetime.utcnow() - timedelta(hours=23))
        self.sweep()
        self.assertEqual(self.there(), sorted([old, begun]))
        self.change('PrivateFile', active_at=datetime.utcnow() - timedelta(hours=25))
        self.sweep()
        self.assertEqual(self.there(), [old])
        self.assertEqual(self.sent_today(), 4096)
        # Its PC has the message, and never came for the file: whoever sent it hears that.
        self.change('PrivateMail', created_at=datetime.utcnow() - timedelta(days=15))
        self.assertEqual(self.sweep(), 1)
        self.assertEqual((self.there(), self.states()), ([], [(self.pc['ana'], 'expired')]))
        # A file without a row, and a row without its file.
        stray = self.folder() / ('a' * 32)
        stray.write_bytes(b'x')
        self.sweep()
        self.assertTrue(stray.exists())
        os.utime(stray, (1, 1))
        self.sweep()
        self.assertFalse(stray.exists())
        lost = self.upload(b'x' * 100)
        self.put(lost)
        (self.folder() / lost).unlink()
        self.refused(self.fetch(lost), 404, 'private_file')

    def test_an_account_takes_its_files_along(self):
        self.put(self.upload(b'x' * 100))
        self.put(self.upload(b'x' * 100, 'mod', 'sam'), 'mod', 'sam')
        self.begin()
        kept = self.upload(b'x' * 100, 'mod', 'ana')
        self.login()
        self.assertEqual(self.client.delete(f"/api/admin/users/{self.uid['sam']}").status_code, 200)
        self.assertEqual((self.there(), [f['id'] for f in self.rows('PrivateFile')]), ([kept], [kept]))
        self.assertEqual({t['user_id'] for t in self.rows('PrivateTraffic')}, {self.uid['mod']})

    def test_the_limits_from_variables(self):
        with mock.patch.dict(os.environ, {'HEARTH_MAX_PRIVATE_UPLOAD_MB': '0', 'HEARTH_MAX_PRIVATE_DAILY_MB': '250'}):
            from fireshare import env_settings, hearth
            with self.app.app_context():
                conf = hearth.settings(env_settings.apply({}))
            self.assertEqual((conf['private_upload_mb'], conf['private_daily_mb']), (0, 250))
            self.assertEqual(self.api('GET', '/api/hearth/settings', self.dev['owner']).json['locked'], ['private_daily_mb', 'private_upload_mb'])


class FilesServiceTest(FilesTestCase, ServiceTestCase):
    async def ready(self, ws, name):
        await self.get(ws, 'hello')
        await self.say(ws, type='private_ready', ed=self.ed[name])

    async def send_file(self, ws, id_):
        await self.say(ws, type='private_send', id=uid(), to=self.uid['ana'], seen=[self.pc['ana']], file=id_,
                       copies=[{'device': self.pc['ana'], 'kind': 0, 'body': 'aGk'}])

    def test_the_receipt_comes_once_the_file_is_there(self):
        self.everyone('sam', 'ana')

        async def scenario():
            async with self.connect('sam') as sam:
                await self.ready(sam, 'sam')
                id_ = await self.off(self.upload, b'x' * 100)
                await self.send_file(sam, id_)
                await self.get(sam, 'private_sent')
                # Whoever it is for wasn't here.
                async with self.connect('ana') as ana:
                    await self.ready(ana, 'ana')
                    mail = (await self.get(ana, 'private'))['mail'][0]
                    self.assertEqual(mail['file'], id_)
                    await self.say(ana, type='private_got', mail=[mail['n']])
                    await self.nothing(sam, 'private_receipts')
                    self.assertEqual((await self.off(self.fetch, id_)).data, b'x' * 100)
                    await self.off(self.got, id_)
                    receipt = (await self.get(sam, 'private_receipts'))['receipts'][0]
                    self.assertEqual(receipt['is'], 'taken')
                    # Once, however long it takes the app to say it heard.
                    await self.nothing(sam, 'private_receipts')
                    await self.say(sam, type='private_told', receipts=[receipt['n']])
                    await self.nothing(sam, 'private')
                    self.assertEqual((self.rows('PrivateMail'), self.rows('PrivateFile'), self.there()), ([], [], []))
        self.serve(scenario)

    def test_a_ban_ends_what_waits(self):
        self.everyone('sam', 'ana', 'mod')

        async def scenario():
            async with self.connect('sam') as sam, self.connect('mod') as mod:
                await self.ready(sam, 'sam'), await self.get(mod, 'hello')
                await self.send_file(sam, await self.off(self.upload, b'x' * 100))
                await self.get(sam, 'private_sent')
                await self.off(self.take)
                await self.off(self.begin)
                await self.say(mod, type='mod', action='ban', user=self.uid['sam'])
                await self.nothing(mod, 'error')
                self.assertEqual((self.rows('PrivateMail'), self.rows('PrivateFile'), self.there()), ([], [], []))
        self.serve(scenario)


del RoomsTestCase, ServiceTestCase  # or their tests run here as well


if __name__ == '__main__':
    unittest.main()
