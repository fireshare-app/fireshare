"""Tests for adding a SteamGridDB game to the library, which downloads its artwork
while whoever accepted a game suggestion waits.

Run from app/server, with the server's requirements installed:

    python -m unittest discover -s tests
"""
import io
import json
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image

from apptest import AppTestCase

CDN = 'https://cdn2.steamgriddb.com/'


def png():
    out = io.BytesIO()
    Image.new('RGB', (64, 32), 'red').save(out, 'PNG')
    return out.getvalue()


class FakeSteamGridDB:
    """Stands in for requests.get. `failing` holds the parts of URLs that error."""

    def __init__(self, failing=(), barriers=None):
        self.failing = failing
        self.barriers = barriers or {}
        self.urls = []

    def get(self, url, **kwargs):
        self.urls.append(url)
        lookup = '/api/v2/' in url
        barrier = self.barriers.get('lookup' if lookup else 'download')
        if barrier:
            # Broken, and so an error, unless the others are asked for meanwhile.
            barrier.wait(timeout=5)
        if any(part in url for part in self.failing):
            raise OSError('unreachable')
        response = mock.Mock()
        if lookup:
            kind = url.split('/api/v2/')[1].split('/')[0]
            count = 3 if kind == 'heroes' else 1
            response.json.return_value = {
                'success': True, 'data': [{'url': f'{CDN}{kind}{n}.png'} for n in range(1, count + 1)]}
        else:
            response.iter_content.return_value = [png()]
        return response


class DownloadAssetsTest(unittest.TestCase):
    def download(self, fake):
        from fireshare.steamgrid import SteamGridDBClient
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        with mock.patch('fireshare.steamgrid.requests.get', fake.get):
            result = SteamGridDBClient('key').download_and_save_assets(5, Path(tmp.name))
        return result, sorted(p.name for p in Path(tmp.name, '5').iterdir())

    def test_two_heroes_a_logo_and_an_icon_are_saved_as_webp(self):
        result, files = self.download(FakeSteamGridDB())
        self.assertEqual(result['assets'], {'heroes': 2, 'logos': 1, 'icons': 1})
        self.assertEqual(files, ['hero_1.webp', 'hero_2.webp', 'icon_1.webp', 'logo_1.webp'])

    def test_lookups_and_downloads_each_run_at_the_same_time(self):
        fake = FakeSteamGridDB(barriers={'lookup': threading.Barrier(3), 'download': threading.Barrier(4)})
        result, _ = self.download(fake)
        self.assertEqual(result['assets'], {'heroes': 2, 'logos': 1, 'icons': 1})

    def test_one_that_cannot_be_downloaded_leaves_the_others(self):
        result, files = self.download(FakeSteamGridDB(failing=('heroes1.png', 'logos/game')))
        self.assertTrue(result['success'])
        self.assertEqual(result['assets'], {'heroes': 1, 'logos': 0, 'icons': 1})
        self.assertEqual(files, ['hero_2.webp', 'icon_1.webp'])


class AddGameTest(AppTestCase):
    def setUp(self):
        super().setUp()
        self._patch(mock.patch('fireshare.api.game.get_steamgriddb_api_key', lambda: 'key'))
        self.login()

    def test_adding_it_again_while_it_downloads_waits_for_the_same_game(self):
        from fireshare.models import GameMetadata
        from fireshare.steamgrid import SteamGridDBClient
        started, finish, downloads = threading.Event(), threading.Event(), []

        def slow(client, game_id, base_path):
            downloads.append(game_id)
            started.set()
            finish.wait(10)
            return {'success': True, 'error': None, 'assets': {'heroes': 2, 'logos': 1, 'icons': 1}}

        answers = []

        def add(client):
            response = client.post('/api/games', json={'steamgriddb_id': 5, 'name': 'Halo'})
            answers.append((response.status_code, json.loads(response.data)['id']))

        clients = [self.as_user('owner'), self.as_user('owner')]
        with mock.patch.object(SteamGridDBClient, 'download_and_save_assets', slow):
            first = threading.Thread(target=add, args=(clients[0],))
            first.start()
            self.assertTrue(started.wait(10))
            second = threading.Thread(target=add, args=(clients[1],))
            second.start()
            time.sleep(0.5)  # long enough for the second to have started its own
            finish.set()
            first.join(10)
            second.join(10)

        self.assertEqual(downloads, [5])
        self.assertEqual(sorted(status for status, _ in answers), [200, 201])
        self.assertEqual(len({game_id for _, game_id in answers}), 1)
        with self.app.app_context():
            self.assertEqual(GameMetadata.query.filter_by(steamgriddb_id=5).count(), 1)


if __name__ == '__main__':
    unittest.main()
