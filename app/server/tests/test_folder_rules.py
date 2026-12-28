"""Tests for folder rules (folder_rules.py): which game a video or image gets for the folder
it is in, however it came to be there.

Run from app/server, with the server's requirements installed:

    python -m unittest discover -s tests
"""
import json
from unittest import mock

from apptest import AppTestCase

GAMES = ('Valorant', 'Hades', 'Celeste')


class FolderRulesTest(AppTestCase):
    def setUp(self):
        super().setUp()
        from fireshare import cli, db
        from fireshare.models import GameMetadata
        with self.app.app_context():
            games = [GameMetadata(steamgriddb_id=n, name=name) for n, name in enumerate(GAMES, 1)]
            db.session.add_all(games)
            db.session.commit()
            self.valorant, self.hades, self.celeste = (g.id for g in games)
        self._patch(mock.patch.object(cli, 'create_app', return_value=self.app))
        self.login()

    def image(self, name, path):
        """An image in the library whose id is its name."""
        from fireshare import db
        from fireshare.models import Image, ImageInfo
        file = self.images / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(name.encode())
        with self.app.app_context():
            db.session.add(Image(image_id=name, extension='.png', path=path, available=True))
            db.session.add(ImageInfo(image_id=name, title=name, private=False))
            db.session.commit()
        return name

    def rule(self, folder, game, images=False, status=201):
        response = self.client.post(f"/api/{'image-' if images else ''}folder-rules", json={'folder_path': folder, 'game_id': game})
        self.assertEqual(response.status_code, status, response.get_data(as_text=True))
        return response.get_json()

    def game_of(self, media_id):
        from fireshare.models import ImageGameLink, VideoGameLink
        with self.app.app_context():
            links = [*VideoGameLink.query.filter_by(video_id=media_id), *ImageGameLink.query.filter_by(image_id=media_id)]
            self.assertLessEqual(len(links), 1)
            return links[0].game_id if links else None

    def folders(self, images=False):
        rows = self.client.get(f"/api/{'image-' if images else ''}folder-rules").get_json()
        return {row['folder_path']: row for row in rows}

    def scan(self, *command):
        from fireshare import cli
        result = self.app.test_cli_runner().invoke(cli.cli, list(command))
        self.assertIsNone(result.exception, result.output)

    # ----- a new or changed rule -----

    def test_a_rule_leaves_a_subfolder_with_its_own_alone(self):
        for images, add in ((False, lambda name, path: self.add_video(name.encode(), f'{path}.mp4')),
                            (True, lambda name, path: self.image(name, f'{path}.png'))):
            with self.subTest(images=images):
                top, own, deep, beside = (add(p, p) for p in ('discord/a', 'discord/valorant/b', 'discord/valorant/aces/c', 'discord/hades/d'))
                self.assertEqual(self.rule('discord/valorant', self.valorant, images)['backfilled'], 2)
                self.assertEqual([self.game_of(m) for m in (top, own, deep, beside)], [None, self.valorant, self.valorant, None])
                rule = self.rule('discord', self.celeste, images)
                self.assertEqual(rule['backfilled'], 2)
                self.assertEqual([self.game_of(m) for m in (top, own, deep, beside)],
                                 [self.celeste, self.valorant, self.valorant, self.celeste])
                # Changed, it moves only what it covers too.
                self.rule('discord', self.valorant, images, status=200)
                self.rule('discord/valorant', self.hades, images, status=200)
                self.assertEqual([self.game_of(m) for m in (top, own, deep, beside)],
                                 [self.valorant, self.hades, self.hades, self.valorant])
                # Removed with its tags, the subfolder keeps its own, even one for the same game.
                self.rule('discord/valorant', self.valorant, images, status=200)
                untag = 'unlink_images' if images else 'unlink_videos'
                answer = self.client.delete(f"/api/{'image-' if images else ''}folder-rules/{rule['id']}?{untag}=true").get_json()
                self.assertEqual(answer['unlinked_count'], 2)
                self.assertEqual([self.game_of(m) for m in (top, own, deep, beside)], [None, self.valorant, self.valorant, None])

    def test_a_folders_name_is_taken_as_it_is(self):
        ids = [self.add_video(p.encode(), f'{p}/clip.mp4') for p in ('my_clips', 'my-clips', 'MY_CLIPS2', '100%', '100 more')]
        self.rule('my_clips', self.valorant)
        self.rule('/100%/', self.hades)
        self.assertEqual([self.game_of(i) for i in ids], [self.valorant, None, None, self.hades, None])
        for bad in ({'game_id': 1}, {'folder_path': '/', 'game_id': 1}, {'folder_path': 5, 'game_id': 1}, ['x']):
            self.assertEqual(self.client.post('/api/folder-rules', json=bad).status_code, 400, bad)

    # ----- what a rule does to something new -----

    def test_scans_use_the_closest_rule(self):
        for folder, game in (('clips', self.celeste), ('clips/valorant', self.valorant)):
            self.rule(folder, game)
            self.rule(folder, game, images=True)
        found = {}
        for n, (folder, game) in enumerate((('clips', self.celeste), ('clips/hades', self.celeste), ('clips/valorant', self.valorant),
                                            ('clips/valorant/2026', self.valorant), ('other/clips', None), ('', None))):
            for root, suffix in ((self.videos, 'mp4'), (self.images, 'png')):
                file = root / folder / f'{n}.{suffix}'
                file.parent.mkdir(parents=True, exist_ok=True)
                if suffix == 'png':
                    from PIL import Image
                    Image.new('RGB', (40 + n, 40), 'red').save(file)
                else:
                    file.write_bytes(f'video {n}'.encode())
                found[file.relative_to(root).as_posix()] = game
        with mock.patch('fireshare.util.create_poster', return_value=True):
            self.scan('scan-videos')
        self.scan('scan-images')
        from fireshare.models import Image, Video
        with self.app.app_context():
            ids = {v.path.replace('\\', '/'): v.video_id for v in Video.query} | {i.path.replace('\\', '/'): i.image_id for i in Image.query}
        self.assertEqual({path: self.game_of(ids[path]) for path in found}, found)

    def test_moves_use_the_closest_rule(self):
        self.rule('clips', self.celeste)
        self.rule('clips/valorant', self.valorant)
        self.rule('clips', self.hades, images=True)
        for root in (self.videos, self.images):
            for folder in ('clips/valorant', 'clips/other', 'plain'):
                (root / folder).mkdir(parents=True, exist_ok=True)
        one, two = self.add_video(b'one', 'one.mp4'), self.add_video(b'two', 'two.mp4')
        picture = self.image('picture', 'picture.png')
        with mock.patch('os.symlink'):
            def move(folder):
                self.assertEqual(self.client.post(f'/api/video/move/{one}', json={'folder': folder}).status_code, 200)
                moved = self.client.post('/api/admin/files/bulk-move', json={'video_ids': [two], 'folder': folder}).get_json()
                self.assertEqual(moved['moved'], [two], moved)
                self.assertEqual(self.client.post(f'/api/image/move/{picture}', json={'folder': folder}).status_code, 200)
                return [self.game_of(m) for m in (one, two, picture)]
            self.assertEqual(move('clips/valorant'), [self.valorant, self.valorant, self.hades])
            self.assertEqual(move('clips/other'), [self.celeste, self.celeste, self.hades])
            # A folder without one takes no tag off.
            self.assertEqual(move('plain'), [self.celeste, self.celeste, self.hades])

    def test_a_tool_that_uploads_is_told_of_top_folders_only(self):
        self.rule('clips', self.hades)
        self.rule('clips/valorant', self.valorant)
        token = self.client.post('/api/account/upload-tokens', json={'name': 'tool'}).get_json()['token']['secret']
        told = self.app.test_client().get('/api/upload/token/options', headers={'Authorization': f'Bearer {token}'}).get_json()
        self.assertEqual([r['folder'] for r in told['folder_rules']['video']], ['clips'])

    # ----- the list -----

    def test_the_list_has_subfolders_and_what_covers_them(self):
        for path in ('clips/a', 'clips/valorant/b', 'clips/valorant/2026/c', 'clips/hades/d', 'uploads/e', 'f'):
            self.add_video(path.encode(), f'{path}.mp4')
        self.rule('clips/valorant', self.valorant)
        rows = self.folders()
        self.assertEqual([(p, r['parent'], r['video_count'], r['uncovered']) for p, r in rows.items()], [
            ('clips', None, 4, 2), ('clips/hades', 'clips', 1, 1), ('clips/valorant', 'clips', 2, 0),
            ('clips/valorant/2026', 'clips/valorant', 1, 0)])
        self.assertEqual(rows['clips/valorant']['rule']['game']['name'], 'Valorant')
        self.assertEqual({p: r['inherited_game'] and r['inherited_game']['name'] for p, r in rows.items()},
                         {'clips': None, 'clips/hades': None, 'clips/valorant': None, 'clips/valorant/2026': 'Valorant'})
        self.assertEqual(self.folders(images=True), {})

    def suggested(self):
        return {p: r['suggested_game']['name'] for p, r in self.folders().items() if r['suggested_game']}

    def tag(self, media_id, game):
        self.assertIn(self.client.post(f'/api/videos/{media_id}/game', json={'game_id': game}).status_code, (200, 201))

    def test_a_subfolder_is_suggested_only_what_differs(self):
        for n, (path, game) in enumerate((('clips/1', self.hades), ('clips/2', self.hades), ('clips/old/3', self.hades),
                                          ('clips/valorant/4', self.valorant),
                                          ('discord/general/5', self.hades), ('discord/clips/6', self.hades))):
            self.tag(self.add_video(path.encode(), f'{path}.mp4'), game)
        self.assertEqual(self.suggested(), {'clips': 'Hades', 'clips/valorant': 'Valorant',
                                            'discord/general': 'Hades', 'discord/clips': 'Hades'})
        self.rule('clips', self.hades)
        self.assertEqual(self.suggested(), {'discord/general': 'Hades', 'discord/clips': 'Hades'})

    # ----- games suggested by a folder's name -----

    def test_the_discord_folder_names_no_game_but_a_channel_can(self):
        from fireshare import util
        from fireshare.steamgrid import SteamGridDBClient
        found = [{'id': 9, 'name': 'Something'}]
        with self.app.app_context(), mock.patch.object(SteamGridDBClient, 'search_games', return_value=found) as search:
            def looked(path):
                search.reset_mock()
                game = util.detect_game_from_filename('Replay_2026-12-16_23-42-34', 'key', path=path)
                return game and game['game_name'], [c.args[0] for c in search.call_args_list]
            self.assertEqual(looked('discord/a.mp4'), (None, []))
            self.assertEqual(looked('Discord/general/a.mp4'), (None, []))
            self.assertEqual(looked('discord/valorant/a.mp4'), ('Valorant', []))
            self.assertEqual(looked('uploads/valorant/a.mp4'), (None, []))
            self.assertEqual(looked('Tetris/a.mp4'), ('Something', ['Tetris']))
