"""Tests for share links that end and "Only links I create" (api/sharing.py, access.py).

Run from app/server, with the server's requirements installed:

    python -m unittest discover -s tests
"""
from datetime import datetime, timedelta
from pathlib import Path

from apptest import AppTestCase


class SharingTest(AppTestCase):
    def setUp(self):
        super().setUp()
        self.video_id = self.add_video(b'shared', 'a/shared.mp4')
        links = Path(self.tmp, 'processed', 'video_links')
        links.mkdir(parents=True, exist_ok=True)
        (links / f'{self.video_id}.mp4').write_bytes(b'video')
        self.derived = Path(self.tmp, 'processed', 'derived', self.video_id)
        self.derived.mkdir(parents=True, exist_ok=True)
        (self.derived / 'poster.jpg').write_bytes(b'poster')
        self.info(private=False)
        self.owner = self.app.test_client()
        self.owner.post('/api/login', json={'username': 'owner', 'password': 'secret'})
        self.visitor = self.app.test_client()

    def info(self, **values):
        from fireshare import db
        from fireshare.models import VideoInfo
        with self.app.app_context():
            if values:
                VideoInfo.query.filter_by(video_id=self.video_id).update(values)
                db.session.commit()
            info = VideoInfo.query.filter_by(video_id=self.video_id).one()
            return info.private, info.links_only

    def only_links(self, access='links'):
        response = self.owner.put(f'/api/video/{self.video_id}/link-access', json={'access': access})
        self.assertEqual(response.status_code, 200)
        return response.get_json()

    def make(self, **body):
        response = self.owner.post(f'/api/video/{self.video_id}/share-links', json={'hours': 24, **body})
        self.assertEqual(response.status_code, 201, response.get_data(as_text=True))
        return response.get_json()['link']

    def end(self, link, hours_ago=1):
        from fireshare import db
        from fireshare.models import ShareLink
        with self.app.app_context():
            ShareLink.query.filter_by(id=link['id']).update({'expires_at': datetime.utcnow() - timedelta(hours=hours_ago)})
            db.session.commit()

    def answers(self, client, share=None):
        """What the visitor gets at each address of the video, {address: allowed}."""
        q = f'share={share}' if share else ''
        vid = self.video_id

        def nginx(uri):
            return client.get('/api/video/nginx-auth', headers={
                'X-Original-URI': f'{uri}?{q}', 'X-Fireshare-Video-Id': vid}).status_code
        codes = {
            'details': client.get(f'/api/video/details/{vid}?{q}').status_code,
            'file': client.get(f'/api/video?id={vid}&{q}').status_code,
            'poster': client.get(f'/api/video/poster?id={vid}&{q}').status_code,
            'nginx': nginx(f'/_content/video/{vid}.mp4'),
            'nginx download': nginx(f'/_content/derived/{vid}/{vid}-720p.mp4'),
            'nginx poster': nginx(f'/_content/derived/{vid}/thumbnail'),
            'comments': client.get(f'/api/video/{vid}/comments?{q}').status_code,
            'game': client.get(f'/api/videos/{vid}/game?{q}').status_code,
            'tags': client.get(f'/api/videos/{vid}/tags?{q}').status_code,
        }
        return {name: code not in (401, 403, 404) for name, code in codes.items()}

    def assert_all(self, answers, allowed):
        self.assertEqual({k: v for k, v in answers.items() if v is not allowed}, {})

    def test_only_links_closes_the_videos_own_link(self):
        self.assert_all(self.answers(self.visitor), True)
        self.assertEqual(self.only_links()['links_only'], True)
        self.assertEqual(self.info(), (True, True))
        self.assert_all(self.answers(self.visitor), False)
        self.assert_all(self.answers(self.owner), True)
        self.assertTrue((self.derived / '.links-only').exists())
        answer = self.visitor.get(f'/api/video/details/{self.video_id}').get_json()
        self.assertEqual((answer['reason'], set(answer)), ('links_only', {'reason', 'message'}))
        self.assertNotIn(b'og:title', self.visitor.get(f'/w/{self.video_id}').data)
        self.assertEqual(self.visitor.post('/api/video/view', json={'video_id': self.video_id}).status_code, 404)

    def test_an_account_that_could_not_find_it_is_a_visitor(self):
        self.add_user('other', [])
        other = self.as_user('other')
        self.only_links()
        self.assert_all(self.answers(other), False)
        self.add_user('sees', ['view_private'])
        sees = self.as_user('sees')
        self.assert_all(self.answers(sees), True)

    def test_a_link_opens_it_until_it_ends(self):
        self.only_links()
        link = self.make(name=' For the Discord ')
        self.assertEqual((link['name'], link['state'], link['views']), ('For the Discord', 'on', 0))
        page = self.visitor.get(link['path'])
        token = link['path'].split('/')[-1]
        self.assertEqual(page.status_code, 200)
        self.assertIn('no-store', page.headers['Cache-Control'])
        self.assertIn(f'/watch/{self.video_id}?share={token}'.encode(), page.data)
        # The card's own picture and file carry the token: Discord has no session.
        self.assertIn(f'poster.jpg?share={token}'.encode(), page.data)
        self.assertIn(f'/s/{token}"'.encode(), page.data)
        self.assert_all(self.answers(self.app.test_client(), token), True)
        # The visitor's session has it from here on.
        self.assert_all(self.answers(self.visitor), True)
        self.end(link)
        self.assert_all(self.answers(self.visitor), False)
        self.assert_all(self.answers(self.app.test_client(), token), False)
        self.assertEqual(self.visitor.get(f'/api/video/details/{self.video_id}?share={token}').get_json()['reason'], 'expired')
        self.assertEqual(self.visitor.get(link['path']).headers['Location'], '/link-ended')
        self.assertEqual(self.visitor.get('/s/neverwas99').headers['Location'], '/link-ended')

    def test_turning_one_off_leaves_the_others(self):
        self.only_links()
        first, second = self.make(), self.make()
        one, two = self.app.test_client(), self.app.test_client()
        one.get(first['path'])
        two.get(second['path'])
        url = f'/api/video/{self.video_id}/share-links/{first["id"]}'
        links = self.owner.delete(url).get_json()['links']
        self.assertEqual([(x['id'], x['state']) for x in links], [(second['id'], 'on'), (first['id'], 'off')])
        self.assert_all(self.answers(one), False)
        self.assert_all(self.answers(two), True)
        self.assertEqual([x['id'] for x in self.owner.delete(url).get_json()['links']], [second['id']])

    def test_a_link_opens_only_its_own_video(self):
        other = self.add_video(b'another', 'a/another.mp4')
        token = self.owner.post(f'/api/video/{other}/share-links', json={'hours': 1}).get_json()['link']['path'].split('/')[-1]
        self.only_links()
        self.assert_all(self.answers(self.visitor, token), False)

    def test_a_password_is_still_asked_for(self):
        self.only_links()
        self.owner.put(f'/api/video/details/{self.video_id}', json={'password': 'open sesame'})
        self.visitor.get(self.make()['path'])
        answers = self.answers(self.visitor)
        self.assertEqual((answers['details'], answers['file'], answers['nginx']), (True, False, False))
        self.visitor.post(f'/api/video/{self.video_id}/unlock', json={'password': 'open sesame'})
        self.assertTrue(self.answers(self.visitor)['file'])

    def test_opening_it_again_puts_it_back_where_it_was(self):
        self.only_links()
        self.only_links('anyone')
        self.assertEqual(self.info(), (False, False))
        self.assertFalse((self.derived / '.links-only').exists())
        self.info(private=True)
        self.only_links()
        self.only_links('anyone')
        self.assertEqual(self.info(), (True, False))
        self.assert_all(self.answers(self.visitor), True)

    def test_publishing_it_any_other_way_opens_it_too(self):
        for publish in (lambda: self.owner.put(f'/api/video/details/{self.video_id}', json={'private': False}),
                        lambda: self.owner.post('/api/admin/files/bulk-set-privacy',
                                                json={'video_ids': [self.video_id], 'private': False})):
            self.only_links()
            self.assertIn(publish().status_code, (200, 201))
            self.assertEqual(self.info(), (False, False))
            self.assertFalse((self.derived / '.links-only').exists())
            self.info(private=True)
            self.assert_all(self.answers(self.visitor), True)

    def test_views_through_a_link_are_counted_on_it(self):
        link = self.make()
        self.visitor.post('/api/video/view', json={'video_id': self.video_id, 'share': link['path'].split('/')[-1]})
        self.visitor.post('/api/video/view', json={'video_id': self.video_id})
        links = self.owner.get(f'/api/video/{self.video_id}/share-links').get_json()['links']
        self.assertEqual(links[0]['views'], 1)

    def test_only_those_who_may_edit_make_and_see_links(self):
        self.add_user('other', ['edit_own', 'upload'])
        other = self.as_user('other')
        link = self.make()
        base = f'/api/video/{self.video_id}'
        for client, status in ((other, 403), (self.visitor, 401)):
            self.assertEqual(client.get(f'{base}/share-links').status_code, status)
            self.assertEqual(client.post(f'{base}/share-links', json={'hours': 1}).status_code, status)
            self.assertEqual(client.delete(f'{base}/share-links/{link["id"]}').status_code, status)
            self.assertEqual(client.put(f'{base}/link-access', json={'access': 'links'}).status_code, status)

    def test_how_long_a_link_may_last(self):
        url = f'/api/video/{self.video_id}/share-links'
        for body in ({}, {'hours': 0}, {'hours': 'x'}, {'hours': -3}, {'hours': 1e9}, {'hours': float('nan')},
                     {'until': 'soon'}, {'until': '2001-01-01T00:00:00Z'}):
            self.assertEqual(self.owner.post(url, json=body).status_code, 400, body)
        until = (datetime.utcnow() + timedelta(days=3)).replace(microsecond=0)
        # A time with its own offset is that moment.
        link = self.make(until=(until + timedelta(hours=2)).isoformat() + '+02:00')
        self.assertEqual(link['ended_at'], until.isoformat() + 'Z')

    def test_the_buckets_address_ends_with_the_link(self):
        from fireshare import access
        from fireshare.models import VideoInfo
        self.only_links()
        token = self.make(hours=1)['path'].split('/')[-1]
        with self.app.test_request_context(f'/?share={token}'):
            left = access.seconds_left(VideoInfo.query.filter_by(video_id=self.video_id).one())
            self.assertTrue(3500 < left <= 3600, left)
        self.only_links('anyone')
        with self.app.test_request_context(f'/?share={token}'):
            self.assertIsNone(access.seconds_left(VideoInfo.query.filter_by(video_id=self.video_id).one()))

    def test_a_collection_does_not_open_it(self):
        made = self.owner.post('/api/collections', json={'title': 'Best', 'access': 'users'}).get_json()
        uuid = made['collection']['uuid']
        added = self.owner.post(f'/api/collections/{uuid}/videos', json={'video_ids': [self.video_id]})
        self.assertIn(added.status_code, (200, 201), added.get_data(as_text=True))
        self.add_user('member', [])
        member = self.as_user('member')

        def shown():
            return len(member.get(f'/api/collections/{uuid}').get_json()['videos'])
        self.assertEqual(shown(), 1)
        self.only_links()
        self.assertEqual(shown(), 0)

    def test_a_lost_thumbnail_lock_is_made_again_at_startup(self):
        from fireshare import access
        self.only_links()
        (self.derived / '.links-only').unlink()
        with self.app.app_context():
            access.lock_posters(self.app)
        self.assertTrue((self.derived / '.links-only').exists())
