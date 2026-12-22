"""Tests for three things a security review of live streaming found:

- a deleted account left its room, stream key, private link, saved streams and bans
  behind, and SQLite gives the next new account the same id, so that account got them;
- a chat ticket from just before a room was made private (or its link replaced) still
  opened a chat socket for two minutes;
- one private room's link was put on the links of other rooms' saved streams.

Run from app/server, with the server's requirements installed:

    python -m unittest discover -s tests
"""
import asyncio
import json
from datetime import datetime, timedelta
from types import SimpleNamespace

from test_live_stream import LiveTestCase, OWNER, _FakeWS


class DeletedAccountTest(LiveTestCase):
    def delete(self, uid):
        self.login()
        r = self.client.delete(f'/api/admin/users/{uid}')
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.logout()

    def test_nothing_of_a_deleted_streamer_is_left_for_the_next_account(self):
        from fireshare import db, live_streaming
        from fireshare.models import (EditRender, LiveBroadcast, LiveChannel, LiveChatMessage,
                                      LiveChatRestriction, UploadToken)
        alice = self.add_streamer('alice', permissions=['upload'])
        was = self.channel(alice, access='private', title='Alice tonight')
        vod = self.add_vod(uid=alice, title='Alice only')
        owners = self.add_vod(title='Owner night')
        clip = self.add_video(b'a clip alice edited')
        with self.app.app_context():
            db.session.add(LiveChatMessage(broadcast_id=owners, offset_ms=1, user_id=alice, name='alice', text='hi'))
            db.session.add(LiveChatRestriction(kind='ban', user_id=alice, name='alice', created_by=OWNER))
            db.session.add(LiveChatRestriction(kind='ban', ip='10.0.0.7', name='Owl', created_by=alice))
            db.session.add(EditRender(video_id=clip, user_id=alice, status='queued'))
            db.session.add(UploadToken(user_id=alice, name='laptop', token_hash='h' * 64, prefix='fs_abc'))
            db.session.commit()

        self.delete(alice)

        with self.app.app_context():
            self.assertIsNone(db.session.get(LiveChannel, alice))
            self.assertIsNone(live_streaming.channel_by_key(was.stream_key))
            self.assertIsNone(db.session.get(LiveBroadcast, vod).user_id)
            self.assertEqual([(m.user_id, m.name) for m in LiveChatMessage.query.all()], [(None, 'alice')])
            # The ban on the account goes; the one it gave stays, with nobody named.
            self.assertEqual([(r.user_id, r.ip, r.created_by) for r in LiveChatRestriction.query.all()],
                             [(None, '10.0.0.7', None)])
            self.assertEqual([j.user_id for j in EditRender.query.all()], [None])
            self.assertEqual(UploadToken.query.count(), 0)

        # SQLite gives the next account the id of the one just deleted, which is
        # what made the rows left behind somebody else's.
        bob = self.add_streamer('bob', permissions=['edit_own'])
        self.assertEqual(bob, alice)
        now = self.channel(bob)
        self.assertNotEqual(now.stream_key, was.stream_key)
        self.assertNotEqual(now.room_token, was.room_token)
        self.assertEqual((now.access, now.title), ('public', None))
        self.assertEqual(self.client.get(f'/api/live-stream/status?room=bob&t={was.room_token}').status_code, 200)
        self.assertNotIn('room_token', self.status('bob', t=was.room_token))

        self.login_as('bob')
        self.assertEqual(self.client.get('/api/live-stream/vods?room=bob').get_json()['vods'], [])
        # Alice's VOD is for administrators now, not for whoever has her old id.
        self.assertEqual(self.client.get(f'/api/live-stream/vods/{vod}').status_code, 403)
        self.assertEqual(self.client.delete(f'/api/live-stream/vods/{vod}').status_code, 403)
        self.assertEqual(self.client.get('/api/renders').get_json(), {'renders': []})
        self.logout()
        self.login()
        self.assertEqual(self.client.get(f'/api/live-stream/vods/{vod}').status_code, 200)

    def test_a_streamer_deleted_while_live_is_disconnected(self):
        alice = self.add_streamer('alice')
        self.go_live(alice, viewers=2)
        self.delete(alice)
        self.assertEqual(self.kicked_publishers, [self.path(alice)])
        self.assertEqual(self.kicked_hls, [self.path(alice)])
        # And can't come back with the key OBS still has.
        self.assertNotEqual(
            self.hook(action='publish', protocol='rtmp', path=self.path(alice), query='key=whatever'), 204)

    def test_an_account_with_no_room_kicks_nothing(self):
        plain = self.add_user('plain')
        self.delete(plain)
        self.assertEqual((self.kicked_publishers, self.kicked_hls), ([], []))

    def test_the_stream_on_when_its_account_went_is_still_found_and_kept(self):
        """Its broadcast no longer names the account, so the service says where it
        streamed: without that the recording was looked for in the wrong folder,
        and left on disk for good."""
        from fireshare import db, live_service, live_streaming
        from fireshare.models import LiveBroadcast
        alice = self.add_streamer('alice')
        bid = self.go_live(alice, started_at=datetime.utcnow() - timedelta(minutes=1))
        svc = live_service.LiveService(self.app)
        submitted = []
        svc.finalizer = SimpleNamespace(submit=lambda fn, *args: submitted.append(args))
        with self.app.app_context():
            room = svc.room(alice)
            room.broadcast_id = bid
        self.delete(alice)
        with self.app.app_context():
            svc._end_broadcast(room)
            self.assertEqual(submitted, [(bid, self.path(alice))])

            folder = live_streaming.rec_dir(self.path(alice))
            folder.mkdir(parents=True, exist_ok=True)
            started = datetime.utcnow() - timedelta(seconds=30)
            segment = folder / (started.strftime('%Y-%m-%d_%H-%M-%S-%f') + '+0000.mp4')
            segment.write_bytes(b'not a video')
            seen = []
            real = live_streaming.recording_segments
            live_streaming.recording_segments = lambda path, *a, **k: seen.append(path) or real(path, *a, **k)
            try:
                live_streaming.finalize(bid, self.path(alice))
            finally:
                live_streaming.recording_segments = real
            self.assertEqual(seen, [self.path(alice)])
            b = db.session.get(LiveBroadcast, bid)
            # Found (ffmpeg can't join this stand-in, so it is kept as a failed
            # recording); with no path it would have been 'discarded' as empty.
            self.assertEqual((b.status, b.user_id), ('failed', None))
            self.assertFalse(segment.exists())
            kept = live_streaming.vod_dir(bid) / live_streaming.FAILED_RECORDING_DIR / segment.name
            self.assertTrue(kept.exists())


class _Socket(_FakeWS):
    """A chat socket as LiveService.handle sees it, which sends nothing."""

    def __init__(self, ticket):
        super().__init__()
        self.request = SimpleNamespace(path=f'/_chat/?ticket={ticket}')

    def __aiter__(self):
        return self

    async def __anext__(self):
        raise StopAsyncIteration


class ChatTicketAccessTest(LiveTestCase):
    def setUp(self):
        super().setUp()
        from fireshare import live_service
        self.svc = live_service.LiveService(self.app)

    def ticket(self, room='owner', token=None, name='Owl'):
        q = f'&t={token}' if token else ''
        r = self.client.post(f'/api/live-stream/chat-ticket?room={room}{q}', json={'name': name})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return r.get_json()['ticket']

    def connect(self, ticket):
        """(close code or None, the hello it was sent or None)."""
        ws = _Socket(ticket)
        asyncio.run(self.svc.handle(ws))
        hello = json.loads(ws.sent[0]) if ws.sent else None
        return (ws.closed[0] if ws.closed else None), hello

    def test_a_ticket_opens_the_chat_of_the_room_as_it_is(self):
        from fireshare import live_streaming
        ticket = self.ticket()
        ident = live_streaming.read_chat_ticket(ticket, self.app)
        self.assertEqual((ident['ch'], ident['v']), (OWNER, self.channel().ticket_version))
        code, hello = self.connect(ticket)
        self.assertIsNone(code)
        self.assertEqual(hello['type'], 'hello')

    def test_a_ticket_from_before_the_room_went_private_opens_nothing(self):
        before = self.ticket()
        self.login()
        self.assertEqual(self.client.put('/api/live-stream/room?room=owner', json={'access': 'private'}).status_code,
                         204)
        self.logout()
        code, hello = self.connect(before)
        self.assertEqual((code, hello), (4403, None))
        self.assertEqual(self.svc.conns, set())
        # Without the link there is no new ticket; with it, chat opens again.
        self.assertEqual(
            self.client.post('/api/live-stream/chat-ticket?room=owner', json={'name': 'Owl'}).status_code, 404)
        code, hello = self.connect(self.ticket(token=self.channel().room_token))
        self.assertEqual((code, hello['type']), (None, 'hello'))

    def test_a_ticket_from_the_old_private_link_opens_nothing(self):
        old = self.channel(access='private').room_token
        before = self.ticket(token=old)
        self.assertEqual(self.connect(before)[0], None)
        self.login()
        self.assertEqual(self.client.post('/api/live-stream/room/link?room=owner').status_code, 200)
        self.logout()
        self.assertEqual(self.connect(before), (4403, None))
        self.assertEqual(self.client.post(f'/api/live-stream/chat-ticket?room=owner&t={old}',
                                          json={'name': 'Owl'}).status_code, 403)

    def test_a_ticket_that_names_no_version_or_a_room_that_is_gone(self):
        from fireshare import live_streaming
        with self.app.app_context():
            unversioned = live_streaming.chat_ticket({'ch': OWNER, 'uid': None, 'name': 'x', 'role': 'guest'})
            nowhere = live_streaming.chat_ticket({'ch': 77, 'v': 1, 'uid': None, 'name': 'x', 'role': 'guest'})
            # The streamer's own is checked like anyone's: their page asks for a new one.
            stale_host = live_streaming.chat_ticket({'ch': OWNER, 'v': 0, 'uid': OWNER, 'name': 'owner',
                                                     'role': 'host'})
        self.assertEqual(self.connect(unversioned), (4401, None))
        self.assertEqual(self.connect(nowhere), (4403, None))
        self.assertEqual(self.connect(stale_host), (4403, None))
        self.assertNotIn(77, self.svc.rooms)

    def test_the_gate_keeps_who_came_in_under_the_new_rule_and_empties_a_room_that_is_gone(self):
        from fireshare import db, live_service, live_streaming
        from fireshare.models import LiveChannel
        alice = self.add_streamer('alice')

        def conn(role, v, ch=alice, uid=None):
            return live_service.Conn(_FakeWS(), {'ch': ch, 'v': v, 'uid': uid, 'name': role, 'role': role})

        async def tick():
            self.svc._check_gate()
            await asyncio.sleep(0)

        with self.app.app_context():
            v = self.channel(alice).ticket_version
            asyncio.run(tick())
            live_streaming.revoke_viewers(live_streaming.channel_of(alice))
            early, late = conn('guest', v), conn('guest', v + 1)
            host, elsewhere = conn('host', v, uid=alice), conn('guest', 1, ch=OWNER)
            self.svc.conns = {early, late, host, elsewhere}
            asyncio.run(tick())
            self.assertEqual(early.ws.closed[0], 4403)
            self.assertEqual([c.ws.closed for c in (late, host, elsewhere)], [None, None, None])

            LiveChannel.query.filter_by(user_id=alice).delete()
            db.session.commit()
            asyncio.run(tick())
            self.assertEqual([c.ws.closed[0] for c in (late, host)], [4403, 4403])
            self.assertIsNone(elsewhere.ws.closed)


class RoomTokenScopeTest(LiveTestCase):
    """A private room's link opens that room and goes on that room's links only."""

    def setUp(self):
        super().setUp()
        self.alice = self.add_streamer('alice')
        self.bob = self.add_streamer('bob')
        self.a_token = self.channel(self.alice, access='private').room_token
        self.b_token = self.channel(self.bob, access='private').room_token
        self.a_vod = self.add_vod(uid=self.alice, title='Alice')
        self.b_vod = self.add_vod(uid=self.bob, title='Bob')
        self.public_vod = self.add_vod(title='Owner')

    def vod(self, bid, token=None):
        r = self.client.get(f'/api/live-stream/vods/{bid}' + (f'?t={token}' if token else ''))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return r.get_json()

    def test_its_own_vods_carry_it(self):
        v = self.vod(self.a_vod, self.a_token)
        self.assertEqual(v['video_url'], f'/api/live-stream/vods/{self.a_vod}/video?t={self.a_token}')
        self.assertEqual(v['poster_url'], f'/api/live-stream/vods/{self.a_vod}/poster?t={self.a_token}')
        self.assertTrue(v['private'])
        self.assertNotIn('room_token', v)
        listed = self.client.get(f'/api/live-stream/vods?room=alice&t={self.a_token}').get_json()['vods']
        self.assertEqual([x['video_url'] for x in listed], [v['video_url']])

    def test_a_public_rooms_vods_never_carry_another_rooms_link(self):
        v = self.vod(self.public_vod, self.a_token)
        self.assertEqual(v['video_url'], f'/api/live-stream/vods/{self.public_vod}/video')
        self.assertEqual(v['poster_url'], f'/api/live-stream/vods/{self.public_vod}/poster')
        self.assertFalse(v['private'])
        for query in (f'?room=owner&t={self.a_token}', f'?t={self.a_token}'):
            listed = self.client.get('/api/live-stream/vods' + query).get_json()['vods']
            self.assertEqual([x['id'] for x in listed], [self.public_vod])
            self.assertNotIn(self.a_token, json.dumps(listed))

    def test_one_private_rooms_link_is_not_put_on_anothers_vods(self):
        self.assertEqual(self.client.get(f'/api/live-stream/vods/{self.b_vod}?t={self.a_token}').status_code, 403)
        # An administrator opens bob's without a link, and may arrive with alice's
        # in the address: bob's links get bob's own or none, never hers.
        self.login()
        v = self.vod(self.b_vod, self.a_token)
        self.assertNotIn(self.a_token, json.dumps(v))
        self.assertEqual((v['room_token'], v['private']), (self.b_token, True))
        listed = self.client.get(f'/api/live-stream/vods?t={self.a_token}').get_json()['vods']
        self.assertEqual({x['id'] for x in listed}, {self.a_vod, self.b_vod, self.public_vod})
        by_id = {x['id']: x['video_url'] for x in listed}
        self.assertTrue(by_id[self.a_vod].endswith(f'?t={self.a_token}'))
        self.assertNotIn('?', by_id[self.b_vod])
        self.assertNotIn('?', by_id[self.public_vod])

    def test_a_token_that_isnt_ascii_is_refused_not_an_error(self):
        self.assertEqual(self.client.get('/api/live-stream/status?room=alice&t=%C3%A9').status_code, 403)
        self.assertEqual(self.client.get(f'/api/live-stream/vods/{self.a_vod}?t=%C3%A9').status_code, 403)
