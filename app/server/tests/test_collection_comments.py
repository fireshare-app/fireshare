"""Tests for the comments a video has in a collection, which are kept apart from its own.

Run from app/server, with the server's requirements installed:

    python -m unittest discover -s tests
"""
from datetime import timedelta

from test_comments import GUEST, V, W, CommentsTestCase


class CollectionCommentsTest(CommentsTestCase):
    """curator made the collections; mika uploaded V and kestrel W."""

    def setUp(self):
        super().setUp()
        self.uids['curator'] = self.add_user('curator', ['manage_collections'])
        self.best = self.collection('Best')

    def collection(self, title, videos=(V, W), **settings):
        """A collection, as (its uuid, {video id: the id it has there})."""
        r = self.as_('curator').post('/api/collections', json={'title': title, 'access': 'public', **settings})
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        uuid = r.get_json()['collection']['uuid']
        r = self.as_('curator').post(f'/api/collections/{uuid}/videos', json={'video_ids': list(videos)})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return uuid, {v['video_id']: v['id'] for v in r.get_json()['videos']}

    def url(self, place=None, video=V, cid=None):
        uuid, links = place or self.best
        return f'/api/collections/{uuid}/videos/{links[video]}/comments' + (f'/{cid}' if cid else '')

    def age(self, seconds=120):
        super().age(seconds)
        from fireshare import db
        from fireshare.models import CollectionComment
        with self.app.app_context():
            for c in CollectionComment.query.all():
                c.created_at -= timedelta(seconds=seconds)
            db.session.commit()

    def say_in(self, who, text='gg', status=201, place=None, video=V, environ=None, **body):
        self.age()
        r = self.as_(who).post(self.url(place, video), json={'text': text, **body}, environ_base=environ or {})
        self.assertEqual(r.status_code, status, r.get_data(as_text=True))
        return r.get_json()

    def listed_in(self, who=None, place=None, video=V, **query):
        r = self.as_(who).get(self.url(place, video), query_string=query)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return r.get_json()

    def said(self, *args, **kwargs):
        return [c.get('text') for c in self.listed_in(*args, **kwargs)['comments']]

    def counts(self, place=None):
        uuid, links = place or self.best
        videos = self.as_('curator').get(f'/api/collections/{uuid}').get_json()['videos']
        return {v['video_id']: v['comment_count'] for v in videos}

    def settings(self, uuid, **settings):
        r = self.as_('curator').put(f'/api/collections/{uuid}', json=settings)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return r.get_json()['collection']

    # -- apart from everything else ---------------------------------------------

    def test_they_are_only_in_their_own_collection(self):
        other = self.collection('Other')
        self.say('kestrel', 'on the page')
        self.say_in('kestrel', 'in best')
        self.say_in('kestrel', 'in other', place=other)
        self.say_in('kestrel', 'best, another video', video=W)
        self.assertEqual([t for t, _ in self.texts()], ['on the page'])
        self.assertEqual(self.listed()['total'], 1)
        self.assertEqual(self.said(), ['in best'])
        self.assertEqual(self.said(place=other), ['in other'])
        self.assertEqual(self.said(video=W), ['best, another video'])
        self.assertEqual(self.counts(), {V: 1, W: 1})
        self.assertEqual(self.counts(other), {V: 1, W: 0})

    def test_one_that_starts_with_a_time_is_no_moment(self):
        self.assertIsNone(self.say_in('kestrel', '0:12 here')['moment'])
        self.assertEqual(self.as_(None).get(f'/api/video/{V}/moments').get_json()['moments'], [])
        self.assertEqual(self.say('kestrel', '0:12 here')['moment'], 12)

    def test_an_id_works_only_where_it_belongs(self):
        """Comments of both kinds are numbered from one, so the ids of one exist in the other."""
        other = self.collection('Other')
        on_page, here = self.say('kestrel', 'on the page'), self.say_in('kestrel', 'here')
        self.assertEqual(on_page['id'], here['id'])
        for url in (self.url(other, cid=here['id']), self.url(video=W, cid=here['id'])):
            for call in (self.as_('owner').delete, self.as_('owner').put):
                self.assertEqual(call(url, json={'text': 'x'}).status_code, 404)
        self.say_in('kestrel', 'x', status=409, place=other, parent_id=here['id'])
        self.say_in('kestrel', 'x', status=409, video=W, parent_id=here['id'])
        self.assertEqual(self.as_('kestrel').delete(self.url(cid=here['id'])).status_code, 204)
        self.assertEqual([t for t, _ in self.texts()], ['on the page'])
        self.assertEqual(self.said(), [])

    def test_threads_edits_and_what_a_deleted_one_leaves(self):
        top = self.say_in('kestrel', 'top')
        reply = self.say_in('mika', 'reply', parent_id=top['id'])
        self.assertEqual(self.say_in('kestrel', 'again', parent_id=reply['id'])['parent_id'], top['id'])
        r = self.as_('kestrel').put(self.url(cid=top['id']), json={'text': 'better'})
        self.assertEqual((r.status_code, r.get_json()['text'], r.get_json()['edited']), (200, 'better', True))
        self.assertEqual(self.as_('mika').put(self.url(cid=top['id']), json={'text': 'no'}).status_code, 403)
        self.assertEqual(self.as_('kestrel').delete(self.url(cid=top['id'])).status_code, 204)
        got = self.listed_in()
        self.assertTrue(got['comments'][0]['deleted'])
        self.assertEqual([c['text'] for c in got['comments'][0]['replies']], ['reply', 'again'])
        self.assertEqual(got['total'], 2)

    def test_nothing_names_the_video(self):
        """A collection's page is never told a video's own id."""
        self.say_in('kestrel', 'gg')
        self.assertNotIn(V, self.as_(None).get(self.url()).get_data(as_text=True))
        self.assertEqual(self.as_(None).get(f'/api/collections/{self.best[0]}/videos/{V}/comments').status_code, 404)

    # -- who may ----------------------------------------------------------------

    def test_only_those_who_may_open_it_read_them(self):
        locked = self.collection('Locked', access='password', password='open')
        members = self.collection('Members', access='users')
        self.say_in('kestrel', 'behind it', place=locked)
        for place in (locked, members):
            self.assertEqual(self.as_(None).get(self.url(place)).status_code, 403)
            self.assertEqual(self.as_(None).post(self.url(place), json={'text': 'x'}).status_code, 403)
        self.as_(None).post(f'/api/collections/{locked[0]}/unlock', json={'password': 'open'})
        self.assertEqual(self.said(place=locked), ['behind it'])

    def test_a_videos_own_password_is_asked_for(self):
        from werkzeug.security import generate_password_hash
        from fireshare import db
        with self.app.app_context():
            self.row('VideoInfo', 1).password_hash = generate_password_hash('own', method='pbkdf2:sha256')
            db.session.commit()
        self.say_in('kestrel', 'seen it')
        self.assertEqual(self.as_(None).get(self.url()).status_code, 403)
        uuid, links = self.best
        r = self.as_(None).post(f'/api/collections/{uuid}/videos/{links[V]}/unlock', json={'password': 'own'})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.said(), ['seen it'])

    def test_guests_write_where_they_may_and_keep_what_they_wrote(self):
        self.say_in(None, 'hi', status=401, name='Robin', environ=GUEST)
        self.set_community(guests_can_comment=True)
        on_page = self.say(None, 'page', name='Robin', environ=GUEST)
        mine = self.say_in(None, 'hi', name='Robin', environ=GUEST)
        self.assertEqual((mine['name'], mine['role'], mine['can_edit']), ('Robin', 'guest', True))
        theirs = self.say_in('kestrel', 'not theirs')
        # The page's comments are remembered apart from these: only its first is this browser's.
        self.assertEqual(on_page['id'], 1)
        self.say('kestrel', 'on the page too')
        self.assertEqual([c['can_edit'] for c in self.listed()['comments']], [False, True])
        self.assertEqual(self.as_(None).delete(self.url(cid=theirs['id'])).status_code, 403)
        self.assertEqual(self.as_(None).delete(self.url(cid=mine['id'])).status_code, 204)

    def test_who_moderates(self):
        """Whoever made the collection, in it; not the video's uploader, who does on its page."""
        said = self.say_in('kestrel', 'gg')
        may = {who: (c['can_delete'], c['can_restrict'])
               for who in ('curator', 'mod', 'owner', 'mika', None)
               for c in self.listed_in(who)['comments']}
        self.assertEqual(may, {'curator': (True, True), 'mod': (True, True), 'owner': (True, True),
                               'mika': (False, False), None: (False, False)})
        self.assertEqual(self.as_('mika').delete(self.url(cid=said['id'])).status_code, 403)
        self.say('kestrel', 'on the page')
        self.assertFalse(self.listed('curator')['comments'][0]['can_delete'])

    def test_whose_collection_it_is_shows(self):
        self.say_in('curator', 'welcome')
        self.say_in('mika', 'I uploaded this')
        self.assertEqual({c['name']: c['uploader'] for c in self.listed_in()['comments']},
                         {'curator': True, 'mika': False})

    def test_a_ban_takes_what_they_said_there(self):
        self.say('kestrel', 'on the page')
        first = self.say_in('kestrel', 'one')
        self.say_in('kestrel', 'two')
        self.say_in('mika', 'mine')
        r = self.as_('curator').post(self.url(cid=first['id']) + '/restrict', json={'ban': True})
        self.assertEqual((r.status_code, r.get_json()['removed']), (200, 2))
        self.assertEqual(self.said(), ['mine'])
        self.assertEqual([t for t, _ in self.texts()], ['on the page'])
        self.say_in('kestrel', 'again', status=403)
        self.say('kestrel', 'again', status=403)

    def test_the_rate_limit_counts_both_kinds(self):
        for i in range(3):
            url = self.url() if i % 2 else f'/api/video/{V}/comments'
            self.assertEqual(self.as_('kestrel').post(url, json={'text': str(i)}).status_code, 201)
        for url in (self.url(), f'/api/video/{V}/comments'):
            self.assertEqual(self.as_('kestrel').post(url, json={'text': 'x'}).status_code, 429)

    # -- off, and gone ----------------------------------------------------------

    def test_each_has_its_own_switch(self):
        self.say_in('kestrel', 'gg')
        self.assertIs(self.settings(self.best[0], comments_off=True)['comments_off'], True)
        self.assertEqual(self.listed_in()['state'], 'off')
        self.assertEqual(self.counts(), {V: 0, W: 0})
        self.say_in('kestrel', 'x', status=409)
        self.say('kestrel', 'on the page')
        # Another setting leaves it as it is.
        self.assertIs(self.settings(self.best[0], title='Better')['comments_off'], True)
        self.settings(self.best[0], comments_off=False)
        self.assertEqual(self.said(), ['gg'])
        r = self.as_('curator').put(f'/api/collections/{self.best[0]}', json={'comments_off': 'yes'})
        self.assertEqual(r.status_code, 400)
        from fireshare import db
        with self.app.app_context():
            self.row('VideoInfo', 1).comments_off = True
            db.session.commit()
        self.say('kestrel', 'x', status=409)
        self.say_in('kestrel', 'still here')
        self.set_community(comments=False)
        self.assertEqual(self.listed_in()['state'], 'disabled')

    def test_out_and_back_keeps_them_but_a_deleted_collection_does_not(self):
        from fireshare.models import CollectionComment
        uuid, links = self.best
        self.say_in('kestrel', 'gg')
        curator = self.as_('curator')
        self.assertEqual(curator.delete(f'/api/collections/{uuid}/videos/{links[V]}').status_code, 204)
        self.assertEqual(self.as_(None).get(self.url()).status_code, 404)
        r = curator.post(f'/api/collections/{uuid}/videos', json={'video_ids': [V]})
        links = {v['video_id']: v['id'] for v in r.get_json()['videos']}
        self.assertEqual(self.said(place=(uuid, links)), ['gg'])
        # The next collection may be given the same id, and would have come with them.
        self.assertEqual(curator.delete(f'/api/collections/{uuid}').status_code, 204)
        with self.app.app_context():
            self.assertEqual(CollectionComment.query.count(), 0)
