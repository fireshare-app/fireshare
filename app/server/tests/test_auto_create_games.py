"""Tests for creating and tagging games automatically when a clip's folder or file
name is exactly a game's name (app_config.auto_create_games).

Run from app/server, with the server's requirements installed:

    python -m unittest discover -s tests
"""
import os
import unittest
from unittest import mock

from apptest import AppTestCase

ON = {'app_config': {'game_suggestions': True, 'auto_create_games': True}}


class ExactMatchTest(unittest.TestCase):
    def exact(self, query, game_name):
        from fireshare.util import is_exact_game_match
        return is_exact_game_match({'query': query, 'game_name': game_name})

    def test_case_spacing_and_punctuation_do_not_matter(self):
        self.assertTrue(self.exact('Satisfactory', 'Satisfactory'))
        self.assertTrue(self.exact('counter strike 2', 'Counter-Strike 2'))
        self.assertTrue(self.exact("Assassins Creed", "Assassin's Creed"))

    def test_trademark_signs_do_not_matter(self):
        self.assertTrue(self.exact('EA SPORTS Madden NFL 27', 'EA SPORTS\u2122 Madden NFL 27'))

    def test_extra_or_missing_words_are_not_exact(self):
        self.assertFalse(self.exact('Grand Theft Auto V Legacy', 'Grand Theft Auto V'))
        self.assertFalse(self.exact('Crimson Desert', 'Crimson Desert Enhanced'))

    def test_nothing_to_compare_is_not_exact(self):
        from fireshare.util import is_exact_game_match
        self.assertFalse(self.exact('', ''))
        self.assertFalse(is_exact_game_match(None))
        self.assertFalse(is_exact_game_match({'game_name': 'Halo'}))


class EnabledTest(unittest.TestCase):
    def enabled(self, **app_config):
        from fireshare.util import auto_create_games_enabled
        return auto_create_games_enabled({'app_config': app_config})

    def test_off_by_default(self):
        self.assertFalse(self.enabled())

    def test_on_when_set(self):
        self.assertTrue(self.enabled(auto_create_games=True))

    def test_off_when_suggestions_are_off(self):
        self.assertFalse(self.enabled(auto_create_games=True, game_suggestions=False))


class AutoApplyTest(AppTestCase):
    def add_game(self, name, steamgriddb_id):
        from fireshare import db
        from fireshare.models import GameMetadata
        with self.app.app_context():
            game = GameMetadata(name=name, steamgriddb_id=steamgriddb_id)
            db.session.add(game)
            db.session.commit()
            return game.id

    def linked_game(self, video_id):
        from fireshare.models import VideoGameLink
        with self.app.app_context():
            link = VideoGameLink.query.filter_by(video_id=video_id).first()
            return link.game_id if link else None

    def apply(self, video_id, detected, config=ON):
        from fireshare import util
        with self.app.app_context():
            game = util.auto_apply_game(video_id, detected, config, api_key='key')
            return game.id if game else None

    def test_an_exact_match_to_a_game_in_the_library_tags_the_video(self):
        game_id = self.add_game('Satisfactory', 101)
        video = self.add_video(os.urandom(300), path='a.mp4')
        detected = {'game_id': game_id, 'game_name': 'Satisfactory', 'steamgriddb_id': 101,
                    'query': 'Satisfactory', 'source': 'local', 'confidence': 1.0}
        self.assertEqual(self.apply(video, detected), game_id)
        self.assertEqual(self.linked_game(video), game_id)

    def test_an_exact_steamgriddb_match_creates_the_game(self):
        from fireshare import util
        video = self.add_video(os.urandom(300), path='b.mp4')
        detected = {'game_id': None, 'game_name': 'Fall Guys', 'steamgriddb_id': 202,
                    'query': 'Fall Guys', 'source': 'steamgriddb', 'confidence': 0.75}

        def fake_ensure(steamgriddb_id, name, release_date=None, api_key=None):
            from fireshare import db
            from fireshare.models import GameMetadata
            game = GameMetadata(name=name, steamgriddb_id=steamgriddb_id)
            db.session.add(game)
            db.session.commit()
            return game, True, []

        with mock.patch.object(util, 'ensure_steamgrid_game', side_effect=fake_ensure) as ensure:
            game_id = self.apply(video, detected)
        ensure.assert_called_once()
        self.assertIsNotNone(game_id)
        self.assertEqual(self.linked_game(video), game_id)

    def test_a_partial_match_stays_a_suggestion(self):
        game_id = self.add_game('Grand Theft Auto V', 303)
        video = self.add_video(os.urandom(300), path='c.mp4')
        detected = {'game_id': game_id, 'game_name': 'Grand Theft Auto V', 'steamgriddb_id': 303,
                    'query': 'Grand Theft Auto V Legacy', 'source': 'local', 'confidence': 0.9}
        self.assertIsNone(self.apply(video, detected))
        self.assertIsNone(self.linked_game(video))

    def test_nothing_happens_with_the_setting_off(self):
        game_id = self.add_game('Satisfactory', 101)
        video = self.add_video(os.urandom(300), path='d.mp4')
        detected = {'game_id': game_id, 'game_name': 'Satisfactory', 'steamgriddb_id': 101,
                    'query': 'Satisfactory', 'source': 'local', 'confidence': 1.0}
        self.assertIsNone(self.apply(video, detected, config={'app_config': {}}))
        self.assertIsNone(self.linked_game(video))

    def test_an_ignored_game_is_never_applied(self):
        game_id = self.add_game('Replay', 404)
        video = self.add_video(os.urandom(300), path='e.mp4')
        detected = {'game_id': game_id, 'game_name': 'Replay', 'steamgriddb_id': 404,
                    'query': 'Replay', 'source': 'local', 'confidence': 1.0}
        config = {'app_config': {'auto_create_games': True, 'ignored_suggestion_games': ['replay']}}
        self.assertIsNone(self.apply(video, detected, config=config))

    def test_a_video_that_already_has_a_game_keeps_it(self):
        from fireshare import db
        from fireshare.models import VideoGameLink
        first = self.add_game('Rocket League', 505)
        other = self.add_game('Satisfactory', 101)
        video = self.add_video(os.urandom(300), path='f.mp4')
        with self.app.app_context():
            db.session.add(VideoGameLink(video_id=video, game_id=first))
            db.session.commit()
        detected = {'game_id': other, 'game_name': 'Satisfactory', 'steamgriddb_id': 101,
                    'query': 'Satisfactory', 'source': 'local', 'confidence': 1.0}
        self.assertIsNone(self.apply(video, detected))
        self.assertEqual(self.linked_game(video), first)

    def test_a_failed_download_leaves_a_suggestion(self):
        from fireshare import util
        video = self.add_video(os.urandom(300), path='g.mp4')
        detected = {'game_id': None, 'game_name': 'Fall Guys', 'steamgriddb_id': 202,
                    'query': 'Fall Guys', 'source': 'steamgriddb', 'confidence': 0.75}
        with mock.patch.object(util, 'ensure_steamgrid_game', side_effect=util.GameCreateError('down')):
            self.assertIsNone(self.apply(video, detected))
        self.assertIsNone(self.linked_game(video))


class DetectionRecordsQueryTest(AppTestCase):
    def test_a_local_match_records_the_name_it_was_looked_up_by(self):
        from fireshare import db, util
        from fireshare.models import GameMetadata
        with self.app.app_context():
            db.session.add(GameMetadata(name='Satisfactory', steamgriddb_id=101))
            db.session.commit()
            detected = util.detect_game_from_filename('Satisfactory 2026-06-06 04-22-41')
        self.assertEqual(detected['query'], 'Satisfactory')
        self.assertTrue(util.is_exact_game_match(detected))

    def test_a_folder_match_records_the_folder(self):
        from fireshare import db, util
        from fireshare.models import GameMetadata
        with self.app.app_context():
            db.session.add(GameMetadata(name='Fall Guys', steamgriddb_id=202))
            db.session.commit()
            detected = util.detect_game_from_filename('clip 2026-01-15 00-15-09', path='Fall Guys/clip.mp4')
        self.assertEqual(detected['query'], 'Fall Guys')
        self.assertEqual(detected['source'], 'folder_local')


class CreateGameRouteTest(AppTestCase):
    """POST /api/games now goes through util.ensure_steamgrid_game; it answers as before."""

    def setUp(self):
        super().setUp()
        self.login()

    def post(self, key='key', success=True):
        from fireshare.api import game as game_api
        from fireshare.steamgrid import SteamGridDBClient
        result = ({'success': True, 'assets': {'heroes': 1, 'logos': 0, 'icons': 1}} if success
                  else {'success': False, 'error': 'boom'})
        with mock.patch.object(game_api, 'get_steamgriddb_api_key', return_value=key), \
                mock.patch.object(SteamGridDBClient, 'download_and_save_assets', return_value=result):
            return self.client.post('/api/games', json={'name': 'Satisfactory', 'steamgriddb_id': 101})

    def test_creates_then_returns_the_existing_game(self):
        first = self.post()
        self.assertEqual(first.status_code, 201, first.get_data(as_text=True))
        self.assertEqual(first.get_json()['missing_assets'], ['logos'])
        again = self.post()
        self.assertEqual(again.status_code, 200)
        self.assertEqual(again.get_json()['id'], first.get_json()['id'])

    def test_no_api_key_is_503(self):
        self.assertEqual(self.post(key=None).status_code, 503)

    def test_a_failed_download_is_500(self):
        response = self.post(success=False)
        self.assertEqual(response.status_code, 500)
        self.assertIn('boom', response.get_data(as_text=True))


class AcronymLookupTest(AppTestCase):
    """A name like R.E.P.O. is cleaned to "R E P O", which SteamGridDB doesn't find."""

    def test_search_queries_rejoin_single_letters(self):
        from fireshare.util import _steamgrid_search_queries
        self.assertEqual(_steamgrid_search_queries('R E P O'), ['R E P O', 'R.E.P.O.', 'REPO'])
        self.assertEqual(_steamgrid_search_queries('Fall Guys'), ['Fall Guys'])
        self.assertEqual(_steamgrid_search_queries('F E A R 2'), ['F E A R 2', 'F.E.A.R.2.', 'FEAR2'])

    def test_a_dotted_name_is_found_and_is_an_exact_match(self):
        from fireshare import util
        from fireshare.steamgrid import SteamGridDBClient
        answers = {'R E P O': [], 'R.E.P.O.': [{'id': 9, 'name': 'R.E.P.O.'}], 'REPO': []}
        with mock.patch.object(SteamGridDBClient, 'search_games', side_effect=lambda q: answers.get(q, [])):
            with self.app.app_context():
                detected = util.detect_game_from_filename('R.E.P.O.-2026-11-17-02-51-48', steamgriddb_api_key='key')
        self.assertEqual(detected['game_name'], 'R.E.P.O.')
        self.assertEqual(detected['steamgriddb_id'], 9)
        self.assertTrue(util.is_exact_game_match(detected))

    def test_the_first_query_wins_when_it_is_exact(self):
        from fireshare import util
        from fireshare.steamgrid import SteamGridDBClient
        calls = []

        def search(q):
            calls.append(q)
            return [{'id': 5, 'name': 'Fall Guys'}]
        with mock.patch.object(SteamGridDBClient, 'search_games', side_effect=search):
            with self.app.app_context():
                detected = util.detect_game_from_filename('Fall Guys 2026-01-15 00-15-09', steamgriddb_api_key='key')
        self.assertEqual(detected['game_name'], 'Fall Guys')
        self.assertEqual(calls, ['Fall Guys'])

    def test_pick_prefers_a_punctuation_only_difference_to_the_top_hit(self):
        from fireshare.util import _pick_steamgrid_result
        results = [{'id': 1, 'name': 'Repo Man'}, {'id': 2, 'name': 'R.E.P.O.'}]
        self.assertEqual(_pick_steamgrid_result('R E P O', results)['id'], 2)


class ScanGamesJobTest(AppTestCase):
    """The manual Scan games job (Settings > Library tools)."""

    def setUp(self):
        super().setUp()
        self.login()
        from fireshare.api import scan
        # Run the job's thread inline, without its closing pause.
        class Inline:
            def __init__(self, target, **_):
                self.target = target
                self.daemon = True

            def start(self):
                self.target()
        self._patch(mock.patch.object(scan.threading, 'Thread', Inline))
        self._patch(mock.patch.object(scan.time, 'sleep', lambda _: None))

    def set_app_config(self, **values):
        import json
        path = self.data / 'config.json'
        config = json.loads(path.read_text())
        config['app_config'].update(values)
        path.write_text(json.dumps(config))

    def suggestions(self):
        import json
        path = self.data / 'game_suggestions.json'
        return json.loads(path.read_text()) if path.exists() else {}

    def test_an_already_suggested_clip_is_tagged_when_it_is_an_exact_match(self):
        import json
        from fireshare import db
        from fireshare.models import GameMetadata, VideoGameLink
        with self.app.app_context():
            game = GameMetadata(name='Satisfactory', steamgriddb_id=101)
            db.session.add(game)
            db.session.commit()
            game_id = game.id
        video = self.add_video(os.urandom(300), path='uploads/Satisfactory 2026-06-06 04-22-41.mp4')
        # Suggested before auto-create was on.
        (self.data / 'game_suggestions.json').write_text(json.dumps(
            {video: {'game_id': game_id, 'game_name': 'Satisfactory', 'steamgriddb_id': 101,
                     'confidence': 0.9, 'source': 'local'}}))
        self.set_app_config(auto_create_games=True)

        response = self.client.get('/api/manual/scan-games')
        self.assertEqual(response.status_code, 202, response.get_data(as_text=True))

        with self.app.app_context():
            link = VideoGameLink.query.filter_by(video_id=video).first()
        self.assertIsNotNone(link)
        self.assertEqual(link.game_id, game_id)
        self.assertNotIn(video, self.suggestions())

    def test_with_auto_create_off_an_already_suggested_clip_is_left_alone(self):
        import json
        from fireshare.models import VideoGameLink
        video = self.add_video(os.urandom(300), path='uploads/Satisfactory 2026-06-06 04-22-41.mp4')
        (self.data / 'game_suggestions.json').write_text(json.dumps(
            {video: {'game_id': None, 'game_name': 'Satisfactory', 'steamgriddb_id': 101,
                     'confidence': 0.75, 'source': 'steamgriddb'}}))
        self.client.get('/api/manual/scan-games')
        with self.app.app_context():
            self.assertIsNone(VideoGameLink.query.filter_by(video_id=video).first())
        self.assertIn(video, self.suggestions())


class GameStatusRouteTest(AppTestCase):
    """GET /api/videos/game-status, for the Videos page's Game filter."""

    def setUp(self):
        super().setUp()
        self.login()

    def status(self, client=None):
        response = (client or self.client).get('/api/videos/game-status')
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        return response.get_json()

    def suggest(self, suggestions):
        import json
        (self.data / 'game_suggestions.json').write_text(json.dumps(suggestions))

    def test_tagged_and_suggested_videos_are_listed_apart(self):
        from fireshare import db
        from fireshare.models import GameMetadata, VideoGameLink
        tagged = self.add_video(os.urandom(300), path='a.mp4')
        suggested = self.add_video(os.urandom(300), path='b.mp4')
        neither = self.add_video(os.urandom(300), path='c.mp4')
        with self.app.app_context():
            game = GameMetadata(name='Fall Guys', steamgriddb_id=5)
            db.session.add(game)
            db.session.flush()
            db.session.add(VideoGameLink(video_id=tagged, game_id=game.id))
            db.session.commit()
        self.suggest({
            suggested: {'game_name': 'Satisfactory', 'steamgriddb_id': 101},
            tagged: {'game_name': 'Fall Guys', 'steamgriddb_id': 5},  # tagged since: not listed
            '_folders': {},
        })
        body = self.status()
        self.assertEqual(body['tagged'], [tagged])
        self.assertEqual(body['suggested'], [suggested])
        self.assertNotIn(neither, body['tagged'] + body['suggested'])

    def test_ignored_games_and_suggestions_turned_off_are_not_listed(self):
        import json
        video = self.add_video(os.urandom(300), path='a.mp4')
        self.suggest({video: {'game_name': 'Replay', 'steamgriddb_id': 9}})
        path = self.data / 'config.json'
        config = json.loads(path.read_text())
        config['app_config']['ignored_suggestion_games'] = ['replay']
        path.write_text(json.dumps(config))
        self.assertEqual(self.status()['suggested'], [])
        config['app_config'].update({'ignored_suggestion_games': [], 'game_suggestions': False})
        path.write_text(json.dumps(config))
        self.assertEqual(self.status()['suggested'], [])

    def test_private_videos_are_left_out_for_an_account_that_cannot_see_them(self):
        from fireshare import db, permissions as P
        from fireshare.models import User
        from werkzeug.security import generate_password_hash
        private = self.add_video(os.urandom(300), path='a.mp4', private=True)
        public = self.add_video(os.urandom(300), path='b.mp4', private=False)
        self.suggest({private: {'game_name': 'Halo', 'steamgriddb_id': 1},
                      public: {'game_name': 'Halo', 'steamgriddb_id': 1}})
        with self.app.app_context():
            db.session.add(User(username='member', admin=False,
                                password=generate_password_hash('secret', method='pbkdf2:sha256'),
                                permissions=P.serialize_permissions([P.UPLOAD])))
            db.session.commit()
        member = self.app.test_client()
        member.post('/api/login', json={'username': 'member', 'password': 'secret'})
        self.assertEqual(self.status(member)['suggested'], [public])
        self.assertEqual(sorted(self.status()['suggested']), sorted([private, public]))

    def test_needs_a_signed_in_account(self):
        visitor = self.app.test_client()
        self.assertIn(visitor.get('/api/videos/game-status').status_code, (401, 302))
