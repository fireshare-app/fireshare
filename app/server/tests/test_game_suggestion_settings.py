"""Tests for game suggestions: the clip names left to match a game by, and the
settings that turn suggestions off or ignore a game.

Run from app/server, with the server's requirements installed:

    python -m unittest discover -s tests
"""
import json
import unittest
from unittest import mock

from apptest import AppTestCase


class CleanFilenameTest(unittest.TestCase):
    def clean(self, name):
        from fireshare.util import clean_filename_for_game_match
        return clean_filename_for_game_match(name)

    def test_an_obs_replay_names_no_game(self):
        self.assertEqual(self.clean('Replay_2026-12-16_23-42-34'), '')

    def test_a_macos_screen_recording_names_no_game(self):
        self.assertEqual(self.clean('Screen Recording 2024-01-14 at 10.11.12'), '')

    def test_the_date_and_time_after_a_game_go(self):
        self.assertEqual(self.clean('Apex Legends_20240114_213011'), 'Apex Legends')
        self.assertEqual(self.clean('Overwatch 2 2024.01.14 - 20.31.22.01.DVR'), 'Overwatch 2')
        self.assertEqual(self.clean('Left 4 Dead 2 2023-05-02'), 'Left 4 Dead 2')

    def test_recording_words_go(self):
        self.assertEqual(self.clean('Battlefield 2042 gameplay'), 'Battlefield 2042')

    def test_numbers_in_a_game_name_stay_when_there_is_no_date(self):
        self.assertEqual(self.clean('Cyberpunk 2077'), 'Cyberpunk 2077')

    def test_nothing_left_means_no_lookup(self):
        from fireshare.util import detect_game_from_filename
        self.assertIsNone(detect_game_from_filename('Replay_2026-12-16_23-42-34', steamgriddb_api_key='key'))


class SuggestionAllowedTest(unittest.TestCase):
    def allowed(self, name, **app_config):
        from fireshare.util import game_suggestion_allowed
        return game_suggestion_allowed({'game_name': name}, {'app_config': app_config})

    def test_on_by_default(self):
        self.assertTrue(self.allowed('Halo'))

    def test_off_turns_all_of_them_off(self):
        self.assertFalse(self.allowed('Halo', game_suggestions=False))

    def test_an_ignored_game_is_not_suggested_whatever_its_case(self):
        self.assertFalse(self.allowed('Halo Infinite', ignored_suggestion_games=['halo infinite ']))
        self.assertTrue(self.allowed('Halo', ignored_suggestion_games=['halo infinite']))

    def test_no_suggestion_is_not_allowed(self):
        from fireshare.util import game_suggestion_allowed
        self.assertFalse(game_suggestion_allowed(None, {}))


class SuggestionRoutesTest(AppTestCase):
    def setUp(self):
        super().setUp()
        self.video_id = self.add_video(b'clip')
        from fireshare import cli
        self.suggestion = {'game_name': 'Replay', 'steamgriddb_id': 5, 'confidence': 0.9, 'source': 'steamgriddb'}
        self._patch(mock.patch.object(cli, 'get_game_suggestion', lambda video_id: self.suggestion))

    def app_config(self):
        return json.loads((self.data / 'config.json').read_text())['app_config']

    def set_app_config(self, **values):
        path = self.data / 'config.json'
        config = json.loads(path.read_text())
        config['app_config'].update(values)
        path.write_text(json.dumps(config))

    def suggestion_shown(self):
        response = self.client.get(f'/api/videos/{self.video_id}/game/suggestion')
        self.assertEqual(response.status_code, 200)
        return response.get_json()

    def test_a_suggestion_is_shown(self):
        self.assertEqual(self.suggestion_shown()['game_name'], 'Replay')

    def test_none_is_shown_with_suggestions_off(self):
        self.set_app_config(game_suggestions=False)
        self.assertIsNone(self.suggestion_shown())

    def test_ignoring_a_game_hides_its_suggestions(self):
        self.login()
        response = self.client.post('/api/games/suggestions/ignored', json={'name': 'Replay'})
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        self.assertEqual(response.get_json(), ['Replay'])
        self.assertEqual(self.app_config()['ignored_suggestion_games'], ['Replay'])
        self.assertIsNone(self.suggestion_shown())

    def test_a_game_is_listed_once(self):
        self.login()
        self.client.post('/api/games/suggestions/ignored', json={'name': 'Replay'})
        response = self.client.post('/api/games/suggestions/ignored', json={'name': 'replay'})
        self.assertEqual(response.get_json(), ['Replay'])

    def test_ignoring_needs_a_name(self):
        self.login()
        self.assertEqual(self.client.post('/api/games/suggestions/ignored', json={'name': ' '}).status_code, 400)

    def test_a_list_set_by_the_environment_is_not_changed(self):
        self.login()
        with mock.patch.dict('os.environ', {'IGNORED_SUGGESTION_GAMES': 'Clip, Replay'}):
            response = self.client.post('/api/games/suggestions/ignored', json={'name': 'Halo'})
            self.assertEqual(response.status_code, 409)
            self.assertIn('IGNORED_SUGGESTION_GAMES', response.get_data(as_text=True))
            # The variable's games aren't suggested.
            self.assertIsNone(self.suggestion_shown())

    def test_ignoring_needs_an_account_that_manages_games(self):
        response = self.client.post('/api/games/suggestions/ignored', json={'name': 'Replay'})
        self.assertIn(response.status_code, (401, 403))
        self.assertNotIn('Replay', self.app_config().get('ignored_suggestion_games') or [])


class FolderSuggestionAccessTest(AppTestCase):
    """A folder's suggestion holds the ids of the private videos in it, so only those
    who can act on it may read it (GHSA-vgpj-g659-9xv8)."""

    def setUp(self):
        super().setUp()
        from fireshare import permissions as P
        self.video_id = self.add_video(b'clip', 'Halo/clip.mp4', private=True)
        (self.data / 'game_suggestions.json').write_text(json.dumps({'_folders': {'Halo': {
            'game_name': 'Halo', 'game_id': 1, 'steamgriddb_id': None, 'confidence': 1.0, 'source': 'local',
            'video_ids': [self.video_id], 'video_count': 1}}}))
        self.add_user('basic')
        self.add_user('librarian', [P.MANAGE_LIBRARY, P.VIEW_PRIVATE])
        self.add_user('games', [P.MANAGE_GAMES])

    def test_they_are_refused_to_everyone_else(self):
        self.assertEqual(self.client.get('/api/folder-suggestions').status_code, 401)
        for name in ('basic', 'librarian'):
            response = self.as_user(name).get('/api/folder-suggestions')
            self.assertEqual(response.status_code, 403, name)
            self.assertNotIn(self.video_id, response.get_data(as_text=True))

    def test_those_who_manage_games_get_them(self):
        self.login()
        for client in (self.client, self.as_user('games')):
            response = client.get('/api/folder-suggestions')
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.get_json()['Halo']['video_ids'], [self.video_id])


if __name__ == '__main__':
    unittest.main()
