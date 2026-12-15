"""Tests that a password-protected collection's password opens the videos in it
that have a password of their own, when whoever added each one can edit it.

Anyone who manages collections may add someone else's public video, so without
that last part the collection's password would stand in for the video's own.

Run from app/server, with the server's requirements installed:

    python -m unittest discover -s tests
"""
import os
from pathlib import Path

from apptest import AppTestCase


class CollectionPasswordTest(AppTestCase):
    def setUp(self):
        super().setUp()
        from fireshare import db, permissions as P
        from fireshare.models import User
        from werkzeug.security import generate_password_hash
        with self.app.app_context():
            for username, permissions in (
                # Manages collections, but can't edit anyone's videos.
                ('curator', [P.MANAGE_COLLECTIONS]),
                # Manages collections, and may edit any video.
                ('editor', [P.MANAGE_COLLECTIONS, P.EDIT_ANY]),
            ):
                db.session.add(User(username=username, admin=False,
                                    password=generate_password_hash('secret', method='pbkdf2:sha256'),
                                    permissions=P.serialize_permissions(permissions)))
            db.session.commit()
        self.curator = self.signed_in('curator')
        self.editor = self.signed_in('editor')
        self.visitor = self.app.test_client()
        self.login()

    # -- helpers ---------------------------------------------------------------

    def signed_in(self, username):
        client = self.app.test_client()
        response = client.post('/api/login', json={'username': username, 'password': 'secret'})
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        return client

    def video(self, password='letmein'):
        """A public video with its own password, and its file where the server
        plays it from; returns its id."""
        content = os.urandom(4096)
        video_id = self.add_video(content, path=f'{os.urandom(4).hex()}.mp4', duration=30)
        from fireshare import db
        from fireshare.models import VideoInfo
        from werkzeug.security import generate_password_hash
        with self.app.app_context():
            info = VideoInfo.query.filter_by(video_id=video_id).first()
            info.password_hash = generate_password_hash(password, method='pbkdf2:sha256')
            db.session.commit()
        links = Path(self.tmp, 'processed', 'video_links')
        links.mkdir(parents=True, exist_ok=True)
        (links / f'{video_id}.mp4').write_bytes(content)
        return video_id

    def collection(self, client, access, video_ids, title='Series', **settings):
        """A collection made, and its videos added, by `client`; returns its uuid."""
        response = client.post('/api/collections', json={'title': title, 'access': access, **settings})
        self.assertEqual(response.status_code, 201, response.get_data(as_text=True))
        uuid = response.get_json()['collection']['uuid']
        response = client.post(f'/api/collections/{uuid}/videos', json={'video_ids': list(video_ids)})
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        return uuid

    def link(self, uuid, video_id):
        body = self.client.get(f'/api/collections/{uuid}').get_json()
        return next(v['id'] for v in body['videos'] if v['video_id'] == video_id)

    def unlock(self, uuid, password='hunter2'):
        response = self.visitor.post(f'/api/collections/{uuid}/unlock', json={'password': password})
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))

    def plays(self, uuid, link):
        """Whether the visitor is given the file, asked here and as nginx asks."""
        media = self.visitor.get(f'/api/collections/{uuid}/videos/{link}/media').status_code
        self.app.config['ENVIRONMENT'] = 'production'
        try:
            nginx = self.visitor.get('/api/collections/nginx-auth', headers={
                'X-Fireshare-Collection': uuid, 'X-Fireshare-Link': link,
                'X-Fireshare-Quality': 'cropped'}).status_code
        finally:
            self.app.config['ENVIRONMENT'] = 'test'
        self.assertEqual(media == 200, nginx == 200, (media, nginx))
        return media == 200

    def page_says_unlocked(self, uuid):
        body = self.visitor.get(f'/api/collections/{uuid}').get_json()
        return body['videos'][0]['info']['session_unlocked']

    def set_permissions(self, username, permissions):
        from fireshare import db, permissions as P
        from fireshare.models import User
        with self.app.app_context():
            User.query.filter_by(username=username).first().permissions = P.serialize_permissions(permissions)
            db.session.commit()

    # -- tests -----------------------------------------------------------------

    def test_the_collections_password_opens_a_video_its_adder_can_edit(self):
        video_id = self.video()
        uuid = self.collection(self.client, 'password', [video_id], password='hunter2')
        link = self.link(uuid, video_id)
        self.assertFalse(self.plays(uuid, link))

        self.unlock(uuid)
        self.assertTrue(self.plays(uuid, link))
        self.assertTrue(self.page_says_unlocked(uuid))

        # A new password for the collection shuts the visitor out again.
        response = self.client.put(f'/api/collections/{uuid}', json={'access': 'password', 'password': 'changed'})
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        self.assertFalse(self.plays(uuid, link))

    def test_a_video_added_by_someone_who_cant_edit_it_keeps_its_password(self):
        video_id = self.video()
        uuid = self.collection(self.curator, 'password', [video_id], password='hunter2')
        link = self.link(uuid, video_id)

        self.unlock(uuid)
        self.assertFalse(self.plays(uuid, link))
        self.assertFalse(self.page_says_unlocked(uuid))

        # Its own password still opens it.
        response = self.visitor.post(f'/api/collections/{uuid}/videos/{link}/unlock', json={'password': 'letmein'})
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        self.assertTrue(self.plays(uuid, link))

    def test_it_follows_the_adders_rights(self):
        from fireshare import permissions as P
        video_id = self.video()
        uuid = self.collection(self.editor, 'password', [video_id], password='hunter2')
        link = self.link(uuid, video_id)
        self.unlock(uuid)
        self.assertTrue(self.plays(uuid, link))

        self.set_permissions('editor', [P.MANAGE_COLLECTIONS])
        self.assertFalse(self.plays(uuid, link))

        self.set_permissions('editor', [P.MANAGE_COLLECTIONS, P.EDIT_ANY])
        self.assertTrue(self.plays(uuid, link))
        from fireshare import db
        from fireshare.models import User
        with self.app.app_context():
            User.query.filter_by(username='editor').first().disabled = True
            db.session.commit()
        self.assertFalse(self.plays(uuid, link))

    def test_collections_anyone_can_open_still_ask(self):
        video_id = self.video()
        for access in ('public', 'private'):
            uuid = self.collection(self.client, access, [video_id])
            self.assertFalse(self.plays(uuid, self.link(uuid, video_id)), access)
            self.assertFalse(self.page_says_unlocked(uuid), access)

    def test_the_videos_editors_are_told_which_collections_open_it(self):
        video_id = self.video()
        opens = self.collection(self.client, 'password', [video_id], title='Opens', password='hunter2')
        self.collection(self.curator, 'password', [video_id], title='Asks', password='hunter2')
        self.collection(self.client, 'public', [video_id], title='Public')

        details = self.client.get(f'/api/video/details/{video_id}').get_json()
        self.assertEqual(details['password_collections'], [{'uuid': opens, 'title': 'Opens'}])
        for client in (self.visitor, self.curator):
            details = client.get(f'/api/video/details/{video_id}').get_json()
            self.assertNotIn('password_collections', details)

    def test_managers_are_told_which_videos_still_ask(self):
        opened, asks = self.video(), self.video()
        plain = self.add_video(os.urandom(300), path='plain.mp4')
        uuid = self.collection(self.client, 'password', [opened, plain], password='hunter2')
        response = self.curator.post(f'/api/collections/{uuid}/videos', json={'video_ids': [asks]})
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))

        def told(client, uuid):
            body = client.get(f'/api/collections/{uuid}').get_json()
            by_link = {v['id']: v.get('asks_password') for v in body['videos']}
            return {video_id: by_link[self.link(uuid, video_id)] for video_id in self.link_ids_of(uuid)}

        expected = {opened: False, asks: True, plain: None}
        self.assertEqual(told(self.client, uuid), expected)
        self.assertEqual(told(self.curator, uuid), expected)
        # Visitors aren't told: they see the lock itself.
        self.unlock(uuid)
        self.assertEqual(set(told(self.visitor, uuid).values()), {None})

        # A public collection asks for every one; one for accounts only, none.
        self.assertEqual(told(self.client, self.collection(self.client, 'public', [opened])), {opened: True})
        self.assertEqual(told(self.client, self.collection(self.client, 'users', [opened], audience='all')),
                         {opened: False})

    def link_ids_of(self, uuid):
        body = self.client.get(f'/api/collections/{uuid}').get_json()
        return [v['video_id'] for v in body['videos']]
