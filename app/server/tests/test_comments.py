"""Tests for comments and reactions under videos, and who may moderate them.

Run from app/server, with the server's requirements installed:

    python -m unittest discover -s tests
"""
import json
import unittest
from datetime import datetime, timedelta

from apptest import AppTestCase

V = 'a' * 32
W = 'b' * 32
GUEST = {'REMOTE_ADDR': '10.0.0.5'}


class CommentsTestCase(AppTestCase):
    """mika uploaded V, kestrel is anyone, mod moderates comments, and owner is the
    administrator."""

    def setUp(self):
        super().setUp()
        self.uids = {'owner': 1}
        for name, may in (('mika', ['upload']), ('kestrel', []), ('mod', ['moderate_comments']),
                          ('chatmod', ['moderate_live_chat'])):
            self.uids[name] = self.add_user(name, may)
        self.add_video(V, 'mika')
        self.add_video(W, 'kestrel')
        self.clients = {}

    def add_user(self, username, permissions=()):
        from fireshare import db
        from fireshare.models import User
        from werkzeug.security import generate_password_hash
        with self.app.app_context():
            u = User(username=username, admin=False, permissions=json.dumps(list(permissions)),
                     password=generate_password_hash('pw', method='pbkdf2:sha256'))
            db.session.add(u)
            db.session.commit()
            return u.id

    def add_video(self, video_id, by, **info):
        from fireshare import db
        from fireshare.models import Video, VideoInfo
        with self.app.app_context():
            db.session.add(Video(video_id=video_id, extension='.mp4', path=f'{video_id}.mp4', available=True,
                                 uploaded_by=self.uids[by]))
            db.session.add(VideoInfo(video_id=video_id, title='A clip', private=False, duration=30, **info))
            db.session.commit()

    def row(self, model, *key):
        from fireshare import db, models
        return db.session.get(getattr(models, model), *key)

    def set_community(self, **values):
        path = self.data / 'config.json'
        config = json.loads(path.read_text())
        config.setdefault('community', {}).update(values)
        path.write_text(json.dumps(config))

    def as_(self, name):
        """A signed-in browser for an account; None is a visitor's."""
        if name not in self.clients:
            self.clients[name] = self.app.test_client()
            if name:
                password = 'secret' if name == 'owner' else 'pw'
                self.clients[name].post('/api/login', json={'username': name, 'password': password})
        return self.clients[name]

    def say(self, who, text='gg', status=201, video=V, environ=None, **body):
        self.age()
        r = self.as_(who).post(f'/api/video/{video}/comments', json={'text': text, **body}, environ_base=environ or {})
        self.assertEqual(r.status_code, status, r.get_data(as_text=True))
        return r.get_json()

    def age(self, seconds=120):
        """Every comment so far was written this much earlier, for the rate limit."""
        from fireshare import db
        from fireshare.models import VideoComment
        with self.app.app_context():
            for c in VideoComment.query.all():
                c.created_at -= timedelta(seconds=seconds)
            db.session.commit()

    def listed(self, name=None, video=V, **query):
        r = self.as_(name).get(f'/api/video/{video}/comments', query_string=query)
        self.assertEqual(r.status_code, 200)
        return r.get_json()

    def texts(self, name=None, **query):
        return [(c.get('text'), [r['text'] for r in c['replies']]) for c in self.listed(name, **query)['comments']]


class WritingTest(CommentsTestCase):
    def test_threads_are_one_deep_and_newest_first(self):
        first = self.say('kestrel', 'first')
        self.say('mika', 'second')
        reply = self.say('mika', 'reply', parent_id=first['id'])
        nested = self.say('kestrel', 'reply to the reply', parent_id=reply['id'])
        self.assertEqual(nested['parent_id'], first['id'])
        self.assertEqual(self.texts(), [('second', []), ('first', ['reply', 'reply to the reply'])])
        self.assertEqual([t for t, _ in self.texts(sort='oldest')], ['first', 'second'])
        got = self.listed()
        self.assertEqual((got['total'], got['state'], got['more']), (4, 'on', False))
        second, first = got['comments']
        self.assertEqual((second['name'], second['uploader'], second['role']), ('mika', True, 'user'))
        self.assertFalse(first['uploader'])
        # A reply goes to a comment of the same video.
        self.say('kestrel', 'x', status=409, video=W, parent_id=first['id'])
        self.say('kestrel', 'x', status=409, parent_id=999)

    def test_pages(self):
        from fireshare import comments
        from unittest import mock
        for i in range(5):
            self.say('kestrel', str(i))
        with mock.patch.object(comments, 'PAGE', 2):
            for sort, want in (('newest', '43210'), ('oldest', '01234')):
                got, after = [], None
                while True:
                    page = self.listed(sort=sort, **({'after': after} if after else {}))
                    self.assertEqual('reactions' in page, after is None)
                    got += [c['text'] for c in page['comments']]
                    after = page['comments'][-1]['id']
                    if not page['more']:
                        break
                self.assertEqual(''.join(got), want)

    def test_the_text_is_tidied_and_limited(self):
        self.assertEqual(self.say('kestrel', '  one\r\n\n\n\n two\x00\u202e ')['text'], 'one\n\ntwo')
        self.assertEqual(self.say('kestrel', '<b>hi</b>')['text'], '<b>hi</b>')
        self.say('kestrel', ' \n ', status=400)
        self.say('kestrel', 'x' * 1001, status=400)
        self.assertEqual(len(self.say('kestrel', 'x' * 1000)['text']), 1000)

    def test_not_too_fast(self):
        url = f'/api/video/{V}/comments'
        sent = [self.as_('kestrel').post(url, json={'text': 'gg'}).status_code for _ in range(4)]
        self.assertEqual(sent, [201, 201, 201, 429])
        # Others aren't held up by it.
        self.assertEqual(self.as_('mika').post(url, json={'text': 'gg'}).status_code, 201)

    def test_only_your_own_can_be_edited(self):
        c = self.say('kestrel', 'befor')
        url = f"/api/comments/{c['id']}"
        self.assertEqual(self.as_('owner').put(url, json={'text': 'x'}).status_code, 403)
        self.assertEqual(self.as_(None).put(url, json={'text': 'x'}).status_code, 403)
        self.assertEqual(self.as_('kestrel').put(url, json={'text': ' '}).status_code, 400)
        r = self.as_('kestrel').put(url, json={'text': 'before'}).get_json()
        self.assertEqual((r['text'], r['edited']), ('before', True))

    def test_guests_when_they_may(self):
        self.assertEqual(self.listed()['stopped'], 'signin')
        self.say(None, status=401, name='Owl')
        self.set_community(guests_can_comment=True)
        self.assertIsNone(self.listed()['stopped'])
        self.say(None, status=400)
        self.say(None, status=409, name='Mika')
        c = self.say(None, name='Owl', environ=GUEST)
        self.assertEqual((c['name'], c['role'], c['username'], c['can_edit'], c['can_delete']),
                         ('Owl', 'guest', None, True, True))
        # Their address is kept for moderating, and told to nobody.
        self.assertEqual(self.listed_ip(c['id']), '10.0.0.5')
        self.assertNotIn('10.0.0.5', json.dumps(self.listed('owner')))

    def test_a_guest_changes_what_their_browser_wrote(self):
        self.set_community(guests_can_comment=True)
        c = self.say(None, name='Owl', environ=GUEST)
        url = f"/api/comments/{c['id']}"
        # Another browser at the same address isn't them, nor is an account.
        other = self.app.test_client()
        self.assertEqual(other.put(url, json={'text': 'mine now'}, environ_base=GUEST).status_code, 403)
        self.assertEqual(other.delete(url, environ_base=GUEST).status_code, 403)
        self.assertEqual(self.as_('kestrel').put(url, json={'text': 'mine now'}).status_code, 403)
        mine = {x['id']: (x['can_edit'], x['can_delete']) for x in self.listed()['comments']}
        self.assertEqual(mine[c['id']], (True, True))
        theirs = other.get(f'/api/video/{V}/comments', environ_base=GUEST).get_json()['comments']
        self.assertEqual([(x['can_edit'], x['can_delete']) for x in theirs], [(False, False)])
        r = self.as_(None).put(url, json={'text': 'fixed'}, environ_base=GUEST)
        self.assertEqual((r.status_code, r.get_json()['text'], r.get_json()['edited']), (200, 'fixed', True))
        # Not once guests may no longer comment, nor while they are banned; deleting stays.
        self.set_community(guests_can_comment=False)
        self.assertEqual(self.as_(None).put(url, json={'text': 'again'}, environ_base=GUEST).status_code, 403)
        self.set_community(guests_can_comment=True)
        again = self.say(None, name='Owl', environ={'REMOTE_ADDR': '10.0.0.6'})
        stopped = self.as_('mod').post(f"/api/comments/{again['id']}/restrict", json={'seconds': 600})
        self.assertEqual(stopped.status_code, 200)
        self.assertEqual(self.as_(None).put(f"/api/comments/{again['id']}", json={'text': 'x'},
                                            environ_base={'REMOTE_ADDR': '10.0.0.6'}).status_code, 403)
        self.assertEqual(self.as_(None).delete(f"/api/comments/{again['id']}",
                                               environ_base={'REMOTE_ADDR': '10.0.0.6'}).status_code, 204)

    def listed_ip(self, cid):
        with self.app.app_context():
            return self.row('VideoComment', cid).ip

    def test_blocked_words(self):
        self.set_community(blocked_words=['garbage'])
        r = self.say('kestrel', 'absolute g4rbage', status=400)
        self.assertEqual(r['code'], 'blocked')
        c = self.say('kestrel', 'fine')
        self.assertEqual(self.as_('kestrel').put(f"/api/comments/{c['id']}", json={'text': 'garbage'}).status_code, 400)
        # Who moderates here isn't checked: the uploader, and those who moderate all.
        for name in ('mika', 'mod', 'owner'):
            self.say(name, 'garbage')


class AccessTest(CommentsTestCase):
    def test_only_who_may_watch(self):
        from fireshare import db
        from fireshare.models import VideoInfo
        c = self.say('kestrel')
        with self.app.app_context():
            VideoInfo.query.filter_by(video_id=V).one().password_hash = 'x'
            db.session.commit()
        guest = self.as_(None)
        self.assertEqual(guest.get(f'/api/video/{V}/comments').status_code, 403)
        self.assertEqual(guest.put(f'/api/video/{V}/reactions', json={'kind': 'fire'}).status_code, 403)
        self.assertEqual(guest.delete(f"/api/comments/{c['id']}").status_code, 403)
        self.assertEqual(self.listed('kestrel')['total'], 1)
        self.assertEqual(guest.get(f"/api/video/{'9' * 32}/comments").status_code, 404)

    def test_in_the_trash_they_are_gone_and_come_back(self):
        c = self.say('kestrel')
        self.videos.joinpath(f'{V}.mp4').write_bytes(b'x')
        self.assertEqual(self.as_('owner').post('/api/media/delete', json={'items': [{'type': 'video', 'id': V}]}).status_code, 200)
        self.assertEqual(self.as_('owner').get(f'/api/video/{V}/comments').status_code, 404)
        self.assertEqual(self.as_('kestrel').put(f"/api/comments/{c['id']}", json={'text': 'x'}).status_code, 404)

    def test_off_for_one_video(self):
        c = self.say('kestrel')
        r = self.as_('mika').put(f'/api/video/details/{V}', json={'comments_off': True})
        self.assertEqual(r.status_code, 403)  # mika may not edit; an administrator does it
        self.as_('owner').put(f'/api/video/details/{V}', json={'comments_off': True})
        got = self.listed('kestrel')
        self.assertEqual((got['state'], got['comments'], got['can_react']), ('off', [], True))
        self.assertTrue(self.client.get(f'/api/video/details/{V}').get_json()['info']['comments_off'])
        self.say('kestrel', status=409)
        self.assertEqual(self.as_('kestrel').put(f"/api/comments/{c['id']}", json={'text': 'x'}).status_code, 409)
        # Hidden, not deleted.
        self.as_('owner').put(f'/api/video/details/{V}', json={'comments_off': False})
        self.assertEqual(self.listed()['total'], 1)

    def test_off_for_the_server(self):
        self.set_community(comments=False, guests_can_comment=True)
        self.assertEqual(self.listed()['state'], 'disabled')
        self.assertFalse(self.listed()['can_react'])
        self.assertTrue(self.listed('kestrel')['can_react'])
        self.assertFalse(self.client.get('/api/config').get_json()['comments_enabled'])
        self.say('kestrel', status=409)


class DeletingTest(CommentsTestCase):
    def delete(self, name, c):
        return self.as_(name).delete(f"/api/comments/{c['id']}").status_code

    def test_who_may(self):
        for by, may in (('kestrel', 204), ('mika', 204), ('mod', 204), ('owner', 204), ('chatmod', 403), (None, 403)):
            self.assertEqual(self.delete(by, self.say('kestrel')), may, by)
        self.assertEqual(self.delete('kestrel', self.say('mika')), 403)
        # An administrator's: the uploader may, a moderator may not.
        admins = self.say('owner')
        self.assertEqual(self.delete('mod', admins), 403)
        self.assertEqual(self.delete('mika', admins), 204)

    def test_one_with_replies_keeps_its_place_until_they_go(self):
        top = self.say('kestrel', 'top')
        a, b = [self.say('mika', t, parent_id=top['id']) for t in 'ab']
        self.assertEqual(self.delete('kestrel', top), 204)
        got = self.listed()
        self.assertEqual((got['total'], got['comments'][0].get('text'), got['comments'][0]['deleted']), (2, None, True))
        self.assertNotIn('kestrel', json.dumps(got))
        self.assertEqual(self.delete('kestrel', top), 404)
        self.say('mika', 'x', status=409, parent_id=top['id'])
        self.assertEqual((self.delete('mika', a), self.delete('mika', b)), (204, 204))
        self.assertEqual(self.listed()['comments'], [])
        with self.app.app_context():
            self.assertIsNone(self.row('VideoComment', top['id']))


class ModeratingTest(CommentsTestCase):
    def restrict(self, name, c, status=200, **body):
        r = self.as_(name).post(f"/api/comments/{c['id']}/restrict", json=body)
        self.assertEqual(r.status_code, status, (name, r.get_data(as_text=True)))
        return r.get_json()

    def test_a_timeout_and_lifting_it(self):
        c = self.say('kestrel')
        self.restrict('mika', c, status=400, seconds=5)
        r = self.restrict('mika', c, seconds=600)
        stopped = self.listed('kestrel')['stopped']
        self.assertEqual(stopped['kind'], 'timeout')
        left = datetime.fromisoformat(stopped['until'].rstrip('Z')) - datetime.utcnow()
        self.assertAlmostEqual(left.total_seconds(), 600, delta=30)
        self.assertEqual(self.say('kestrel', status=403)['code'], 'timeout')
        self.assertEqual(self.as_('kestrel').put(f"/api/comments/{c['id']}", json={'text': 'x'}).status_code, 403)
        # Reading and reacting go on, here and under every other video alike.
        self.assertTrue(self.listed('kestrel')['can_react'])
        self.say('kestrel', status=403, video=W)
        # Who made it may lift it, and sees nobody else's.
        other = self.restrict('mod', self.say('chatmod', video=W), status=403, seconds=600)
        self.assertEqual(other['code'], 'rank')
        self.assertEqual([x['id'] for x in self.as_('mika').get('/api/restrictions').get_json()], [r['id']])
        self.assertEqual(self.as_('kestrel').get('/api/restrictions').get_json(), [])
        self.assertEqual(self.as_(None).get('/api/restrictions').status_code, 403)
        self.assertEqual(self.as_('kestrel').delete(f"/api/restrictions/{r['id']}").status_code, 403)
        self.assertEqual(self.as_('mika').delete(f"/api/restrictions/{r['id']}").status_code, 204)
        self.say('kestrel')

    def test_a_ban_takes_what_they_said_here(self):
        self.set_community(guests_can_comment=True)
        first = self.say(None, 'one', name='Owl', environ=GUEST)
        self.say('kestrel', 'a reply', parent_id=first['id'])
        self.say(None, 'two', name='Owl again', environ=GUEST)
        self.say(None, 'elsewhere', name='Owl', environ=GUEST, video=W)
        self.say(None, 'someone else', name='Fox', environ={'REMOTE_ADDR': '10.0.0.6'})
        self.assertEqual(self.restrict('mod', first, ban=True)['removed'], 2)
        self.assertEqual(self.texts(), [('someone else', []), (None, ['a reply'])])
        self.assertEqual(len(self.listed(video=W)['comments']), 1)
        self.assertEqual(self.say(None, name='Owl', status=403, environ=GUEST)['code'], 'ban')
        react = self.as_(None).put(f'/api/video/{V}/reactions', json={'kind': 'fire'}, environ_base=GUEST)
        self.assertEqual(react.status_code, 403)
        self.assertEqual([(x['name'], x['guest']) for x in self.as_('mod').get('/api/restrictions').get_json()],
                         [('Owl', True)])

    def test_rank(self):
        by_mod, by_admin, by_uploader = self.say('mod'), self.say('owner'), self.say('mika')
        self.restrict('mika', by_mod, status=403, ban=True)
        self.restrict('mod', by_admin, status=403, ban=True)
        self.restrict('mika', by_uploader, status=403, ban=True)
        self.restrict('kestrel', by_uploader, status=403, ban=True)
        # A moderator's reach covers everyone but administrators, uploaders on their own
        # videos included (V is mika's).
        self.restrict('mod', by_uploader, seconds=600)
        self.restrict('owner', by_mod, seconds=600)
        # A moderator can't be stopped by what was put on them before, nor lift it.
        flags = {c['name']: (c['can_delete'], c['can_restrict']) for c in self.listed('mod')['comments']}
        self.assertEqual(flags, {'mod': (True, False), 'owner': (False, False), 'mika': (True, True)})


class ReactionTest(CommentsTestCase):
    def react(self, name, kind='fire', on=True, status=200, environ=None):
        r = self.as_(name).put(f'/api/video/{V}/reactions', json={'kind': kind, 'on': on}, environ_base=environ or {})
        self.assertEqual(r.status_code, status)
        return r.get_json()

    def test_one_of_each_per_person(self):
        self.assertEqual(self.react('kestrel'), {'fire': [1, True]})
        self.assertEqual(self.react('kestrel'), {'fire': [1, True]})
        self.assertEqual(self.react('mika', 'skull'), {'fire': [1, False], 'skull': [1, True]})
        self.assertEqual(self.react('kestrel', on=False), {'skull': [1, False]})
        self.react('kestrel', 'poop', status=400)
        self.assertEqual(self.listed()['reactions'], {'skull': [1, False]})

    def test_guests_where_they_may_comment(self):
        self.react(None, status=403)
        self.set_community(guests_can_comment=True)
        self.react(None, environ=GUEST)
        self.clients.pop(None)
        # Another browser at the same address is the same guest.
        self.assertEqual(self.react(None, environ=GUEST), {'fire': [1, True]})
        self.assertEqual(self.react(None, environ={'REMOTE_ADDR': '10.0.0.6'}), {'fire': [2, True]})


if __name__ == '__main__':
    unittest.main()
