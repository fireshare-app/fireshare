"""Tests that a public collection never lists a private video to the public
unless someone who could publish it put it there.

Run from app/server, with the server's requirements installed:

    python -m unittest discover -s tests
"""
import os

from apptest import AppTestCase


class CollectionPrivacyTest(AppTestCase):
    def setUp(self):
        super().setUp()
        from fireshare import db, permissions as P
        from fireshare.models import User
        from werkzeug.security import generate_password_hash
        with self.app.app_context():
            # Manages collections, but can't edit anyone's videos.
            db.session.add(User(username='curator', admin=False,
                                password=generate_password_hash('secret', method='pbkdf2:sha256'),
                                permissions=P.serialize_permissions([P.MANAGE_COLLECTIONS])))
            db.session.commit()
        self.curator = self.app.test_client()
        response = self.curator.post('/api/login', json={'username': 'curator', 'password': 'secret'})
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        self.visitor = self.app.test_client()
        self.login()

    def collection(self, access, video_ids=()):
        response = self.client.post('/api/collections', json={'title': 'Series', 'access': access})
        self.assertEqual(response.status_code, 201, response.get_data(as_text=True))
        uuid = response.get_json()['collection']['uuid']
        if video_ids:
            response = self.client.post(f'/api/collections/{uuid}/videos', json={'video_ids': list(video_ids)})
            self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        return uuid

    def shown_to(self, client, uuid):
        """(the ids of the videos the client is shown, the count on the card). The
        page names videos by their link's id; the admin, who sees every video in
        the library, is also told each one's own id."""
        response = client.get(f'/api/collections/{uuid}')
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        body = response.get_json()
        admin_view = self.client.get(f'/api/collections/{uuid}').get_json()
        video_ids = {v['id']: v['video_id'] for v in admin_view['videos']}
        return [video_ids[v['id']] for v in body['videos']], body['collection']['video_count']

    def make_private(self, video_id):
        response = self.client.put(f'/api/video/details/{video_id}', json={'private': True})
        self.assertLess(response.status_code, 300, response.get_data(as_text=True))

    def test_a_video_made_private_leaves_the_public_listing(self):
        public = self.add_video(os.urandom(300), path='a.mp4', private=False)
        other = self.add_video(os.urandom(300), path='b.mp4', private=False)
        uuid = self.collection('public', [public, other])
        self.assertEqual(self.shown_to(self.visitor, uuid), ([public, other], 2))

        self.make_private(public)
        self.assertEqual(self.shown_to(self.visitor, uuid), ([other], 1))
        # Those who manage it still see it, flagged.
        body = self.client.get(f'/api/collections/{uuid}').get_json()
        flags = {v['video_id']: v['withheld'] for v in body['videos']}
        self.assertEqual(flags, {public: True, other: False})

        # Adding it again, with the rights it takes, shows it to everyone again.
        response = self.client.post(f'/api/collections/{uuid}/videos', json={'video_ids': [public]})
        self.assertEqual(response.get_json()['added'], [public])
        self.assertEqual(sorted(self.shown_to(self.visitor, uuid)[0]), sorted([public, other]))

    def test_set_private_in_the_file_manager_does_the_same(self):
        video_id = self.add_video(os.urandom(300), path='a.mp4', private=False)
        uuid = self.collection('public', [video_id])
        response = self.client.post('/api/admin/files/bulk-set-privacy',
                                    json={'video_ids': [video_id], 'private': True})
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        self.assertEqual(self.shown_to(self.visitor, uuid), ([], 0))

    def test_a_private_video_linked_on_purpose_stays(self):
        video_id = self.add_video(os.urandom(300), path='a.mp4', private=True)
        uuid = self.collection('public', [video_id])
        self.assertEqual(self.shown_to(self.visitor, uuid), ([video_id], 1))
        # Saving its details with private still on is not a change of privacy.
        response = self.client.put(f'/api/video/details/{video_id}', json={'title': 'New', 'private': True})
        self.assertLess(response.status_code, 300, response.get_data(as_text=True))
        self.assertEqual(self.shown_to(self.visitor, uuid), ([video_id], 1))

    def test_only_someone_who_could_publish_its_private_videos_makes_it_public(self):
        private = self.add_video(os.urandom(300), path='a.mp4', private=True)
        uuid = self.collection('users', [private])

        response = self.curator.put(f'/api/collections/{uuid}', json={'access': 'public'})
        self.assertEqual(response.status_code, 403, response.get_data(as_text=True))
        self.assertIn("can't be made public", response.get_json()['error'])
        self.assertEqual(self.client.get(f'/api/collections/{uuid}').get_json()['collection']['access'], 'users')
        self.assertEqual(self.visitor.get(f'/api/collections/{uuid}').status_code, 401)

        # An admin, who can edit the video, may.
        response = self.client.put(f'/api/collections/{uuid}', json={'access': 'public'})
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        self.assertEqual(self.shown_to(self.visitor, uuid), ([private], 1))

    def test_a_withheld_video_doesnt_stop_it_being_made_public(self):
        video_id = self.add_video(os.urandom(300), path='a.mp4', private=False)
        uuid = self.collection('users', [video_id])
        self.make_private(video_id)
        # It stays out of sight once public, so nothing is published.
        response = self.curator.put(f'/api/collections/{uuid}', json={'access': 'public'})
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        self.assertEqual(self.shown_to(self.visitor, uuid), ([], 0))

    def test_the_card_skips_a_withheld_first_video(self):
        first = self.add_video(os.urandom(300), path='a.mp4', private=False)
        second = self.add_video(os.urandom(300), path='b.mp4', private=False)
        uuid = self.collection('public', [first, second])
        self.make_private(first)
        cards = {c['uuid']: c for c in self.visitor.get('/api/collections').get_json()}
        self.assertEqual(cards[uuid]['video_count'], 1)
        managed = {c['uuid']: c for c in self.client.get('/api/collections').get_json()}
        # The picture stands in the first video the visitor is shown.
        self.assertNotEqual(cards[uuid]['thumbnail_url'], managed[uuid]['thumbnail_url'])
