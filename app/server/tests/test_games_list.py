"""Tests for which games the Games page lists: a game with no media yet is shown
to accounts that can manage games, so one added from the Games page appears
before any video or image is tagged with it.

Run from app/server, with the server's requirements installed:

    python -m unittest discover -s tests
"""
import os

from apptest import AppTestCase


class GamesListTest(AppTestCase):
    def setUp(self):
        super().setUp()
        from fireshare import db, permissions as P
        from fireshare.models import User
        from werkzeug.security import generate_password_hash
        users = {
            # Can add and edit games, but not see private media.
            'curator': [P.MANAGE_GAMES],
            # Sees private media, but can't manage games.
            'viewer': [P.VIEW_PRIVATE],
        }
        with self.app.app_context():
            for name, perms in users.items():
                db.session.add(User(username=name, admin=False,
                                    password=generate_password_hash('secret', method='pbkdf2:sha256'),
                                    permissions=P.serialize_permissions(perms)))
            db.session.commit()
        self.curator = self.signed_in('curator')
        self.viewer = self.signed_in('viewer')
        self.login()

    def signed_in(self, username):
        client = self.app.test_client()
        response = client.post('/api/login', json={'username': username, 'password': 'secret'})
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        return client

    def add_game(self, name, steamgriddb_id, video_id=None):
        from fireshare import db
        from fireshare.models import GameMetadata, VideoGameLink
        with self.app.app_context():
            game = GameMetadata(name=name, steamgriddb_id=steamgriddb_id)
            db.session.add(game)
            db.session.flush()
            if video_id:
                db.session.add(VideoGameLink(video_id=video_id, game_id=game.id))
            db.session.commit()

    def listed_to(self, client):
        response = client.get('/api/games')
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        return sorted(g['name'] for g in response.get_json())

    def test_a_game_with_no_media_is_listed_to_whoever_can_manage_games(self):
        self.add_game('Satisfactory', 101)
        self.assertEqual(self.listed_to(self.client), ['Satisfactory'])
        self.assertEqual(self.listed_to(self.curator), ['Satisfactory'])

    def test_a_game_with_no_media_is_not_listed_to_a_viewer(self):
        self.add_game('Satisfactory', 101)
        self.assertEqual(self.listed_to(self.viewer), [])

    def test_a_game_with_only_private_media_stays_hidden_from_a_curator(self):
        private = self.add_video(os.urandom(300), path='a.mp4', private=True)
        self.add_game('Secret Game', 102, video_id=private)
        self.assertEqual(self.listed_to(self.curator), [])
        self.assertEqual(self.listed_to(self.client), ['Secret Game'])
        self.assertEqual(self.listed_to(self.viewer), ['Secret Game'])

    def test_a_game_with_public_media_is_listed_to_everyone_signed_in(self):
        public = self.add_video(os.urandom(300), path='b.mp4', private=False)
        self.add_game('Rocket League', 103, video_id=public)
        for client in (self.client, self.curator, self.viewer):
            self.assertEqual(self.listed_to(client), ['Rocket League'])
