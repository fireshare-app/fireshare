"""Tests for what live chat has beside messages: markers, polls, the pinned message and
the blocked words, and markers on saved streams.

Run from app/server, with the server's requirements installed:

    python -m unittest discover -s tests
"""
import json
import unittest
import unittest.mock
from datetime import datetime, timedelta

from test_live_stream import OWNER, LiveTestCase as _LiveTestCase, _FakeWS


class BlockedWordsTest(unittest.TestCase):
    def blocked(self, text, *words):
        from fireshare import moderation
        return moderation.blocked(text, moderation.clean_words(words or ('garbage', 'trash player')))

    def test_whole_words_in_any_case(self):
        for text in ('garbage', 'what GARBAGE!', '(garbage)', 'pure garbage, man', 'this,garbage,that'):
            self.assertTrue(self.blocked(text), text)
        for text in ('garbages', 'ungarbage', 'gar bage', '', '!!!', 'a fine message'):
            self.assertFalse(self.blocked(text), text)
        self.assertFalse(self.blocked('trashed', 'trash'))

    def test_the_usual_swaps(self):
        for text in ('g4rbage', 'G@RB4GE', 'garbagé', 'g.a.r.b.a.g.e', 'gar\u200bbage'):
            self.assertTrue(self.blocked(text), text)
        self.assertTrue(self.blocked('ki11 it', 'kill'))
        self.assertTrue(self.blocked('1diot', 'idiot'))
        # An i and an l are only the same where a sign stands for one.
        self.assertFalse(self.blocked('slit', 'silt'))

    def test_phrases_need_every_word_in_order(self):
        self.assertTrue(self.blocked('you trash  player'))
        self.assertTrue(self.blocked('tr4sh pl4yer.'))
        self.assertFalse(self.blocked('player trash'))
        self.assertFalse(self.blocked('trash, and a good player'))

    def test_the_list_is_tidied(self):
        from fireshare import moderation
        self.assertEqual(moderation.clean_words(['  Trash   Player ', 'trash player', '', 7]), ['trash player', '7'])
        self.assertEqual(moderation.clean_words('word'), [])
        self.assertFalse(self.blocked('anything', '   '))


class ExtrasTestCase(_LiveTestCase):
    """nova streams, with a moderator and a viewer in the room. What each connection is
    sent is in self.got[conn]."""

    def setUp(self):
        super().setUp()
        from fireshare import live_service
        self.ls = live_service
        self.svc = live_service.LiveService(self.app)
        self.svc.broadcast = self._broadcast
        self.svc.send = self._send
        self._patch(unittest.mock.patch.object(live_service.asyncio, 'ensure_future', lambda x: x))
        self.nova = self.add_streamer('nova')
        self.mod_uid = self.add_user('mod', permissions=['moderate_live_chat'])
        self.user_uid = self.add_user('plain')
        self.bid = self.go_live(self.nova, bid='d' * 32, started_at=datetime.utcnow() - timedelta(seconds=30))
        self.room = self.svc.room(self.nova)
        self.room.broadcast_id = self.bid
        self.got = {}
        self.host = self.conn('host', 'nova', self.nova)
        self.mod = self.conn('mod', 'mod', self.mod_uid)
        self.viewer = self.conn('user', 'plain', self.user_uid)
        self.ctx = self.app.app_context()
        self.ctx.push()
        self.addCleanup(self.ctx.pop)

    def _broadcast(self, uid, payload, only=None):
        for c in list(self.svc.conns):
            if c.ch == uid and (only is None or only(c)):
                self.got[c].append(json.loads(json.dumps(payload)))

    def _send(self, conn, payload):
        self.got[conn].append(json.loads(json.dumps(payload)))

    def conn(self, role, name, uid=None, ip='10.0.0.9'):
        c = self.ls.Conn(_FakeWS(), {'ch': self.nova, 'uid': uid, 'name': name, 'role': role, 'ip': ip})
        self.svc.conns.add(c)
        self.got[c] = []
        return c

    def of_type(self, conn, kind):
        return [p for p in self.got[conn] if p['type'] == kind]

    def b(self):
        from fireshare import db
        from fireshare.models import LiveBroadcast
        db.session.expire_all()
        return db.session.get(LiveBroadcast, self.bid)

    def tick(self):
        self.svc._tick_room(self.room, {'ready': True, 'ready_time': None}, self.ls.live.settings(), 'direct', [])

    def set_blocked(self, *words):
        path = self.data / 'config.json'
        config = json.loads(path.read_text())
        config['community'] = {'blocked_words': list(words)}
        path.write_text(json.dumps(config))

    def say(self, conn, text):
        reply = self.svc.on_send(conn, text)
        messages = self.of_type(conn, 'msg')
        return reply if reply else messages[-1]['message'] if messages else None


class BlockedInChatTest(ExtrasTestCase):
    def test_the_sender_is_told_and_moderators_are_not_checked(self):
        self.set_blocked('garbage')
        reply = self.say(self.viewer, 'this lobby is g4rbage')
        self.assertEqual(reply['code'], 'blocked')
        self.assertIn('Not sent', reply['text'])
        self.assertEqual(self.of_type(self.host, 'msg'), [])
        self.assertEqual(self.say(self.viewer, 'this lobby is fine')['text'], 'this lobby is fine')
        self.assertEqual(self.say(self.mod, 'garbage day')['text'], 'garbage day')

    def test_a_guest_cannot_wear_one_as_a_name(self):
        self.set_blocked('garbage')
        url = '/api/live-stream/chat-ticket?room=nova'
        self.assertEqual(self.client.post(url, json={'name': 'Garbage 1'}).status_code, 400)
        self.assertEqual(self.client.post(url, json={'name': 'Owl'}).status_code, 200)


class PinTest(ExtrasTestCase):
    def pinned(self, conn):
        rooms = self.of_type(conn, 'room')
        return rooms[-1]['room']['pinned'] if rooms else None

    def test_a_moderator_pins_and_unpins(self):
        said = self.say(self.host, 'Viewer lobbies start at 9')
        self.assertEqual(self.svc.on_mod(self.viewer, {'action': 'pin', 'id': said['id']})['code'], 'forbidden')
        self.assertIsNone(self.svc.on_mod(self.mod, {'action': 'pin', 'id': said['id']}))
        pin = self.pinned(self.viewer)
        self.assertEqual((pin['text'], pin['name'], pin['role'], pin['by']),
                         ('Viewer lobbies start at 9', 'nova', 'host', 'mod'))
        self.assertIsNone(self.svc.on_mod(self.host, {'action': 'unpin'}))
        self.assertIsNone(self.pinned(self.viewer))

    def test_it_goes_with_its_message(self):
        for remove in ({'action': 'delete'}, {'action': 'ban'}, {'action': 'clear'}):
            said = self.say(self.conn('user', 'plain', self.user_uid), 'pin me')
            self.svc.on_mod(self.host, {'action': 'pin', 'id': said['id']})
            self.assertEqual(self.pinned(self.mod)['text'], 'pin me')
            self.assertIsNone(self.svc.on_mod(self.host, {**remove, 'id': said['id']}))
            self.assertIsNone(self.pinned(self.mod), remove)
            self.svc.on_mod(self.host, {'action': 'unpin'})
            from fireshare import db
            from fireshare.models import LiveChatRestriction
            LiveChatRestriction.query.delete()
            db.session.commit()

    def test_only_a_message_of_this_stream(self):
        from fireshare import db
        from fireshare.models import LiveChatMessage
        other = self.add_broadcast(OWNER, bid='e' * 32)
        m = LiveChatMessage(broadcast_id=other, name='x', role='user', text='hi')
        db.session.add(m)
        db.session.commit()
        for bad in (m.id, 999, 'x', None):
            self.assertEqual(self.svc.on_mod(self.host, {'action': 'pin', 'id': bad})['code'], 'target')


class PollTest(ExtrasTestCase):
    def start(self, conn=None, **changes):
        return self.svc.on_mod(conn or self.host, {'action': 'poll', 'question': 'What next?', 'seconds': 120,
                                                   'options': ['Stay', 'Leave', 'Nap'], **changes})

    def poll(self, conn):
        return self.of_type(conn, 'poll')[-1]['poll']

    def vote(self, conn, choice, poll=None):
        reply = self.svc.on_vote(conn, {'poll': poll or self.poll(conn)['id'], 'choice': choice})
        if reply:
            self._send(conn, reply)
        return reply

    def test_who_may_start_one_and_what_it_takes(self):
        self.assertEqual(self.start(self.viewer)['code'], 'forbidden')
        for bad in ({'question': ' '}, {'options': ['one']}, {'options': list('abcdef')}, {'options': 'ab'},
                    {'options': ['Yes', 'yes ']}, {'seconds': 45}, {'seconds': '60'}):
            self.assertEqual(self.start(**bad)['code'], 'poll', bad)
        self.assertIsNone(self.start(self.mod, options=['Stay', '', 'Leave']))
        self.assertEqual(self.poll(self.viewer)['options'], ['Stay', 'Leave'])
        self.assertEqual(self.start()['text'], 'End the poll that is on first.')

    def test_results_are_for_moderators_and_voters_until_it_ends(self):
        self.start()
        self.assertIsNone(self.poll(self.viewer)['counts'])
        self.assertEqual(self.poll(self.host)['counts'], [0, 0, 0])
        self.assertAlmostEqual(self.poll(self.viewer)['left'], 120, delta=5)
        guest = self.conn('guest', 'Owl')
        self.vote(self.viewer, 1)
        self.assertEqual((self.poll(self.viewer)['counts'], self.poll(self.viewer)['mine']), ([0, 1, 0], 1))
        self.assertEqual(self.of_type(guest, 'poll'), [])
        self.tick()
        self.assertEqual((self.poll(guest)['counts'], self.poll(guest)['votes'], self.poll(guest)['mine']),
                         (None, 1, None))
        self.assertEqual(self.poll(self.host)['counts'], [0, 1, 0])
        self.assertIsNone(self.svc.on_mod(self.mod, {'action': 'end_poll'}))
        self.assertEqual((self.poll(guest)['counts'], self.poll(guest)['ended']), ([0, 1, 0], True))
        self.assertEqual(self.vote(self.viewer, 0)['code'], 'poll')

    def test_one_vote_each_that_can_change(self):
        self.start()
        poll = self.poll(self.host)['id']
        again = self.conn('user', 'plain', self.user_uid)
        self.vote(self.viewer, 0)
        # Another window of theirs shows the vote, and changing it there moves it.
        self.assertEqual(self.poll(again)['mine'], 0)
        self.vote(again, 2)
        self.assertEqual(self.poll(self.viewer)['mine'], 2)
        # Guests by address: two at one address are one vote.
        a, same, b = self.conn('guest', 'A'), self.conn('guest', 'B'), self.conn('guest', 'C', ip='10.0.0.7')
        for c in (a, same, b):
            self.vote(c, 1, poll)
        self.tick()
        self.assertEqual(self.poll(self.host)['counts'], [0, 2, 1])
        for bad in (3, -1, '1', None, True):
            self.viewer.recent = []
            self.assertEqual(self.vote(self.viewer, bad, poll)['code'], 'poll', bad)

    def test_votes_are_held_to_the_chats_rules(self):
        from fireshare import db
        from fireshare.models import LiveChatRestriction
        self.start()
        poll = self.poll(self.host)['id']
        guest = self.conn('guest', 'Owl')
        self.svc.on_mod(self.host, {'action': 'set', 'guests_can_chat': False})
        self.assertEqual(self.vote(guest, 0, poll)['code'], 'guests')
        db.session.add(LiveChatRestriction(kind='ban', user_id=self.user_uid, name='plain'))
        db.session.commit()
        self.assertEqual(self.vote(self.viewer, 0, poll)['type'], 'you')
        for _ in range(5):
            self.vote(self.mod, 0, poll)
        self.assertEqual(self.vote(self.mod, 1, poll)['code'], 'burst')

    def test_it_ends_on_time_and_forgets_addresses(self):
        from fireshare import db, live_polls
        from fireshare.models import LivePoll, LivePollVote
        self.start(seconds=30)
        guest = self.conn('guest', 'Owl')
        self.vote(guest, 1, self.poll(self.host)['id'])
        row = LivePoll.query.one()
        row.ends_at = datetime.utcnow() - timedelta(seconds=1)
        db.session.commit()
        self.assertEqual(self.vote(guest, 0, row.id)['code'], 'poll')
        self.tick()
        self.assertTrue(self.poll(self.viewer)['ended'])
        self.assertEqual(LivePoll.query.one().closed_at, row.ends_at)
        self.assertIsNone(LivePollVote.query.one().ip)
        # Someone who comes in just after still sees the result, and later nobody does.
        self.assertEqual(self.svc._hello_poll(self.viewer, self.room)['counts'], [0, 1, 0])
        row.closed_at -= timedelta(seconds=live_polls.SHOW_RESULT_SECONDS + 5)
        db.session.commit()
        self.assertIsNone(self.svc._hello_poll(self.viewer, self.room))
        self.assertIsNone(self.start())

    def test_the_streams_end_ends_it_and_the_replay_has_it(self):
        from fireshare import db
        from fireshare.models import LivePoll
        self.start()
        self.vote(self.viewer, 2)
        self.svc.finalizer.submit = lambda *a: None
        self.svc._end_broadcast(self.room)
        self.assertIsNotNone(LivePoll.query.one().closed_at)
        b = self.b()
        b.status, b.duration = 'ready', 30
        db.session.commit()
        polls = self.client.get(f'/api/live-stream/vods/{self.bid}').get_json()['polls']
        self.assertEqual((polls[0]['question'], polls[0]['counts'], polls[0]['ended'], polls[0]['mine']),
                         ('What next?', [0, 0, 1], True, None))
        self.assertAlmostEqual(polls[0]['at'], 30000, delta=3000)


class MarkerTest(ExtrasTestCase):
    def markers(self):
        from fireshare import live_markers
        return [(m.label, round(m.offset_ms / 1000)) for m in live_markers.of(self.bid)]

    def test_marking_from_chat(self):
        self.assertEqual(self.say(self.viewer, '/marker nope')['code'], 'marker')
        self.assertIsNone(self.svc.on_send(self.mod, '/marker  Last ring   clutch'))
        self.assertIsNone(self.svc.on_send(self.host, '/marker'))
        self.assertEqual(self.markers(), [('Last ring clutch', 30), (None, 30)])
        self.assertEqual(self.of_type(self.host, 'msg'), [])
        line = self.of_type(self.host, 'marker')[0]['marker']
        self.assertEqual((line['by'], line['label'], round(line['at'])), ('mod', 'Last ring clutch', 30))
        self.assertEqual(self.of_type(self.viewer, 'marker'), [])
        # Not said twice by the tick, and "/markers" is only a message.
        self.tick()
        self.assertEqual(len(self.of_type(self.host, 'marker')), 2)
        self.assertEqual(self.say(self.mod, '/markers are neat')['text'], '/markers are neat')

    def test_the_flag_marks_what_was_on_screen(self):
        url = '/api/live-stream/markers?room=nova'
        self.assertEqual(self.client.post(url, json={}).status_code, 403)
        self.login_as('plain')
        self.assertFalse(self.status('nova')['can_mark'])
        self.assertEqual(self.client.post(url, json={}).status_code, 403)
        self.login_as('mod')
        self.assertTrue(self.status('nova')['can_mark'])
        r = self.client.post(url, json={'behind': 8})
        self.assertEqual(r.status_code, 201)
        self.assertAlmostEqual(r.get_json()['at'], 22, delta=4)
        self.tick()
        self.assertEqual(self.of_type(self.host, 'marker')[-1]['marker']['label'], None)
        # Named, then taken back: the chat follows.
        one = f"/api/live-stream/markers/{r.get_json()['id']}"
        self.assertEqual(self.client.put(one, json={'label': ' Clutch '}).get_json()['label'], 'Clutch')
        self.tick()
        self.assertEqual(self.of_type(self.host, 'marker')[-1]['marker']['label'], 'Clutch')
        self.assertEqual(self.client.delete(one).status_code, 204)
        self.tick()
        self.assertEqual(self.of_type(self.host, 'unmarked'), [{'type': 'unmarked', 'id': r.get_json()['id']}])
        self.assertEqual(self.client.delete(one).status_code, 404)

    def test_the_time_the_stream_was_gone_is_left_out(self):
        from fireshare import db
        self.b().gap_ms = 10_000
        db.session.commit()
        self.login_as('nova')
        at = self.client.post('/api/live-stream/markers?room=nova', json={}).get_json()['at']
        self.assertAlmostEqual(at, 20, delta=2)

    def test_a_stream_that_is_not_saved_cannot_be_marked(self):
        from fireshare import db
        self.b().save = False
        db.session.commit()
        self.assertIn("isn't being saved", self.svc.on_send(self.host, '/marker x')['text'])
        self.login_as('nova')
        self.assertFalse(self.status('nova')['can_mark'])
        self.assertEqual(self.client.post('/api/live-stream/markers?room=nova', json={}).status_code, 403)

    def test_there_is_a_most(self):
        from fireshare import live_markers
        with unittest.mock.patch.object(live_markers, 'MAX_PER_STREAM', 1):
            self.assertIsNone(self.svc.on_send(self.host, '/marker a'))
            self.assertIn('at most', self.svc.on_send(self.host, '/marker b')['text'])


class SavedMarkerTest(_LiveTestCase):
    def setUp(self):
        super().setUp()
        self.nova = self.add_streamer('nova')
        self.add_user('mod', permissions=['moderate_live_chat'])
        self.vod = self.add_vod(uid=self.nova)
        self.url = f'/api/live-stream/vods/{self.vod}'

    def test_the_streamer_adds_renames_and_removes(self):
        self.assertEqual(self.client.post(f'{self.url}/markers', json={'at': 5}).status_code, 403)
        self.login_as('mod')
        self.assertEqual(self.client.post(f'{self.url}/markers', json={'at': 5}).status_code, 403)
        self.login_as('nova')
        late = self.client.post(f'{self.url}/markers', json={'at': 3000, 'label': 'Promo'}).get_json()
        early = self.client.post(f'{self.url}/markers', json={'at': 312.4}).get_json()
        for bad in (-1, 4000, 'x', None, float('nan')):
            self.assertEqual(self.client.post(f'{self.url}/markers', json={'at': bad}).status_code, 400, bad)
        self.logout()
        seen = self.client.get(self.url).get_json()['markers']
        self.assertEqual(seen, [{'id': early['id'], 'at': 312.4, 'label': None},
                                {'id': late['id'], 'at': 3000, 'label': 'Promo'}])
        # Nobody else changes them, a moderator of live chats included.
        one = f"/api/live-stream/markers/{early['id']}"
        self.assertEqual(self.client.delete(one).status_code, 403)
        self.login_as('mod')
        self.assertEqual(self.client.put(one, json={'label': 'x'}).status_code, 403)
        self.login_as('nova')
        self.assertEqual(self.client.put(one, json={}).status_code, 400)
        self.assertEqual(self.client.put(one, json={'label': 'First drop'}).get_json()['label'], 'First drop')
        self.assertEqual(self.client.delete(one).status_code, 204)
        self.assertEqual(len(self.client.get(self.url).get_json()['markers']), 1)

    def test_everything_goes_with_the_stream(self):
        from fireshare import db
        from fireshare.models import LiveMarker, LivePoll, LivePollVote
        with self.app.app_context():
            poll = LivePoll(broadcast_id=self.vod, question='?', options='["a","b"]', ends_at=datetime.utcnow())
            db.session.add_all([poll, LiveMarker(broadcast_id=self.vod, offset_ms=1)])
            db.session.flush()
            db.session.add(LivePollVote(poll_id=poll.id, ip='10.0.0.1', choice=0))
            db.session.commit()
        self.login_as('nova')
        self.assertIn(self.client.delete(self.url).status_code, (200, 204))
        with self.app.app_context():
            self.assertEqual([m.query.count() for m in (LiveMarker, LivePoll, LivePollVote)], [0, 0, 0])


if __name__ == '__main__':
    unittest.main()
