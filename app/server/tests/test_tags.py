"""Tests for tags: duplicate names, the colour a new tag gets, and the game a tag
belongs to.

Run from app/server, with the server's requirements installed:

    python -m unittest discover -s tests
"""
from apptest import AppTestCase


class TagTestCase(AppTestCase):
    def setUp(self):
        super().setUp()
        self.login()

    def add_game(self, name='Rocket League'):
        from fireshare import db
        from fireshare.models import GameMetadata
        with self.app.app_context():
            game = GameMetadata(name=name, steamgriddb_id=1234)
            db.session.add(game)
            db.session.commit()
            return game.id


class DuplicateTagTest(TagTestCase):
    def test_a_taken_name_is_refused_with_a_message_and_the_tag_that_has_it(self):
        first = self.client.post('/api/tags', json={'name': 'clutch'})
        self.assertEqual(first.status_code, 201)
        again = self.client.post('/api/tags', json={'name': 'clutch'})
        self.assertEqual(again.status_code, 409)
        self.assertEqual(again.json['id'], first.json['id'])
        self.assertEqual(again.json['error'], 'A tag named "clutch" already exists.')

    def test_names_match_whatever_their_case_or_spacing(self):
        first = self.client.post('/api/tags', json={'name': 'my tag'})
        again = self.client.post('/api/tags', json={'name': 'My_Tag'})
        self.assertEqual(again.status_code, 409)
        self.assertEqual(again.json['id'], first.json['id'])
        self.assertEqual(again.json['error'], 'A tag named "my tag" already exists.')

    def test_renaming_onto_another_tag_is_refused_with_a_message(self):
        self.client.post('/api/tags', json={'name': 'clutch'})
        other = self.client.post('/api/tags', json={'name': 'ace'}).json
        response = self.client.put(f"/api/tags/{other['id']}", json={'name': 'Clutch'})
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.get_data(as_text=True), 'A tag named "clutch" already exists.')

    def test_names_outside_ascii_match_whatever_their_case_too(self):
        first = self.client.post('/api/tags', json={'name': 'Ärger'})
        self.assertEqual(first.status_code, 201)
        again = self.client.post('/api/tags', json={'name': 'ärger'})
        self.assertEqual(again.status_code, 409)
        self.assertEqual(again.json['id'], first.json['id'])
        other = self.client.post('/api/tags', json={'name': 'other'}).json
        for name in ('Ärger', 'ärger'):
            response = self.client.put(f"/api/tags/{other['id']}", json={'name': name})
            self.assertEqual(response.status_code, 409)
            self.assertEqual(response.get_data(as_text=True), 'A tag named "Ärger" already exists.')

    def test_a_tag_can_be_saved_under_its_own_name(self):
        tag = self.client.post('/api/tags', json={'name': 'clutch'}).json
        response = self.client.put(f"/api/tags/{tag['id']}", json={'name': 'clutch', 'color': '#112233'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json['color'], '#112233')

    def test_a_blank_name_is_refused(self):
        self.assertEqual(self.client.post('/api/tags', json={'name': '   '}).status_code, 400)


class TagColorTest(TagTestCase):
    def test_a_tag_made_without_a_color_gets_one_of_the_suggested_ones(self):
        from fireshare.api.tag import TAG_COLORS
        tag = self.client.post('/api/tags', json={'name': 'clutch'}).json
        self.assertIn(tag['color'], TAG_COLORS)

    def test_new_tags_get_different_colors_while_there_are_unused_ones(self):
        from fireshare.api.tag import TAG_COLORS
        colors = [self.client.post('/api/tags', json={'name': f'tag{i}'}).json['color']
                  for i in range(len(TAG_COLORS))]
        self.assertEqual(sorted(colors), sorted(TAG_COLORS))
        # Every one is taken now; the next still gets a suggested colour.
        self.assertIn(self.client.post('/api/tags', json={'name': 'onemore'}).json['color'], TAG_COLORS)

    def test_a_chosen_color_is_kept(self):
        tag = self.client.post('/api/tags', json={'name': 'clutch', 'color': '#1a3a5c'}).json
        self.assertEqual(tag['color'], '#1a3a5c')

    def test_a_color_that_is_not_hex_is_refused(self):
        response = self.client.post('/api/tags', json={'name': 'clutch', 'color': 'red; x'})
        self.assertEqual(response.status_code, 400)


class TagGameTest(TagTestCase):
    def test_a_tag_can_be_made_for_a_game(self):
        game_id = self.add_game()
        tag = self.client.post('/api/tags', json={'name': 'aerial', 'game_id': game_id}).json
        self.assertEqual(tag['game_id'], game_id)
        self.assertEqual(tag['game']['name'], 'Rocket League')
        listed = self.client.get('/api/tags').json
        self.assertEqual(listed[0]['game']['id'], game_id)

    def test_a_tag_is_general_unless_given_a_game(self):
        tag = self.client.post('/api/tags', json={'name': 'funny'}).json
        self.assertIsNone(tag['game_id'])
        self.assertIsNone(tag['game'])

    def test_a_tag_can_be_moved_to_a_game_and_back(self):
        game_id = self.add_game()
        tag = self.client.post('/api/tags', json={'name': 'aerial'}).json
        moved = self.client.put(f"/api/tags/{tag['id']}", json={'game_id': game_id})
        self.assertEqual(moved.json['game_id'], game_id)
        back = self.client.put(f"/api/tags/{tag['id']}", json={'game_id': None})
        self.assertIsNone(back.json['game_id'])

    def test_a_game_with_no_public_media_is_not_named_to_a_signed_out_viewer(self):
        from fireshare import db
        from fireshare.models import VideoGameLink, VideoTagLink
        game_id = self.add_game()
        tag = self.client.post('/api/tags', json={'name': 'aerial', 'game_id': game_id}).json
        public = self.add_video(b'public', path='clips/public.mp4')
        private = self.add_video(b'private', path='clips/private.mp4', private=True)
        with self.app.app_context():
            # The tag is on a public video; the game is only on a private one.
            db.session.add(VideoTagLink(video_id=public, tag_id=tag['id']))
            db.session.add(VideoGameLink(video_id=private, game_id=game_id))
            db.session.commit()
        visitor = self.app.test_client()
        listed = visitor.get('/api/tags').json
        self.assertEqual([(t['name'], t['game_id'], t['game']) for t in listed], [('aerial', None, None)])
        # Whoever sees private media sees the game too.
        self.assertEqual(self.client.get('/api/tags').json[0]['game']['name'], 'Rocket League')
        # And so does the visitor once the game has a public video.
        with self.app.app_context():
            db.session.add(VideoGameLink(video_id=public, game_id=game_id))
            db.session.commit()
        self.assertEqual(visitor.get('/api/tags').json[0]['game']['name'], 'Rocket League')

    def test_a_game_that_is_not_in_the_library_is_refused(self):
        response = self.client.post('/api/tags', json={'name': 'aerial', 'game_id': 999})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.client.get('/api/tags').json, [])

    def test_deleting_the_game_leaves_its_tags_as_general_ones(self):
        game_id = self.add_game()
        tag = self.client.post('/api/tags', json={'name': 'aerial', 'game_id': game_id}).json
        response = self.client.delete('/api/games/1234')
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        listed = self.client.get('/api/tags').json
        self.assertEqual([(t['id'], t['game_id'], t['game']) for t in listed], [(tag['id'], None, None)])
