"""Tests for steam_appid on token uploads: the game is found on SteamGridDB by
Steam app id, and added to the library if it is not there yet.

Run from app/server, with the server's requirements installed:

    python -m unittest discover -s tests
"""
from unittest import mock

import test_upload_routes

ASSETS_OK = {'success': True, 'assets': {'heroes': 1, 'logos': 1, 'icons': 1}}


class SteamAppIdUploadTest(test_upload_routes.TokenUploadTest):
    # The base class's own tests run once already; only the ones below belong here.
    test_media_goes_to_the_upload_folder_or_the_one_chosen = None
    test_the_options_offer_the_default_folder = None

    def setUp(self):
        super().setUp()
        from fireshare.api import upload_tokens
        from fireshare.steamgrid import SteamGridDBClient
        self.lookup = mock.Mock(return_value={'id': 777, 'name': 'Crimson Desert', 'release_date': None})
        self._patch(mock.patch.object(SteamGridDBClient, 'get_game_by_steam_appid', self.lookup))
        self._patch(mock.patch.object(SteamGridDBClient, 'download_and_save_assets', return_value=ASSETS_OK))
        self.key = mock.patch.object(upload_tokens, 'get_steamgriddb_api_key', return_value='key')
        self._patch(self.key)

    def linked_game(self):
        """The game id the upload's scan was told to tag the video with."""
        args, kwargs = self.scan_video.call_args
        return kwargs.get('game_id', args[3] if len(args) > 3 else None)

    def games(self):
        from fireshare.models import GameMetadata
        with self.app.app_context():
            return [(g.name, g.steamgriddb_id) for g in GameMetadata.query.all()]

    def test_an_app_id_adds_the_game_and_tags_the_upload(self):
        self.assertCreated(self.send('Crimson Desert Enhanced 2026-08-13 03-47-24.mp4', steam_appid='3321460'))
        self.lookup.assert_called_once_with(3321460)
        self.assertEqual(self.games(), [('Crimson Desert', 777)])
        self.assertIsNotNone(self.linked_game())

    def test_an_app_id_reuses_a_game_already_in_the_library(self):
        from fireshare import db
        from fireshare.models import GameMetadata
        with self.app.app_context():
            game = GameMetadata(name='Crimson Desert', steamgriddb_id=777)
            db.session.add(game)
            db.session.commit()
            game_id = game.id
        self.assertCreated(self.send('clip.mp4', steam_appid='3321460'))
        self.assertEqual(self.linked_game(), game_id)
        self.assertEqual(len(self.games()), 1)

    def test_game_id_wins_over_an_app_id(self):
        self.assertCreated(self.send('clip.mp4', steam_appid='3321460', game_id='5'))
        self.lookup.assert_not_called()

    def test_an_unknown_app_id_falls_back_to_the_game_name(self):
        from fireshare import db
        from fireshare.models import GameMetadata
        self.lookup.return_value = None
        with self.app.app_context():
            game = GameMetadata(name='Fall Guys', steamgriddb_id=5)
            db.session.add(game)
            db.session.commit()
            game_id = game.id
        self.assertCreated(self.send('clip.mp4', steam_appid='1097150', game='Fall Guys'))
        self.assertEqual(self.linked_game(), game_id)

    def test_an_unknown_app_id_alone_is_refused(self):
        self.lookup.return_value = None
        response = self.send('clip.mp4', steam_appid='123')
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.get_json()['error'], 'unknown_steam_app')

    def test_a_non_numeric_app_id_is_refused(self):
        response = self.send('clip.mp4', steam_appid='abc')
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.get_json()['error'], 'invalid_steam_appid')

    def test_no_api_key_is_refused_with_how_to_fix_it(self):
        self.key.stop()
        from fireshare.api import upload_tokens
        with mock.patch.object(upload_tokens, 'get_steamgriddb_api_key', return_value=None):
            response = self.send('clip.mp4', steam_appid='3321460')
        self.key.start()
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.get_json()['error'], 'steamgriddb_not_configured')
