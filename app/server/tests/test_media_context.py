"""Tests for what surrounds a video or an image: its session, game, collections, recording,
file and colours, and who is told.

Run from app/server, with the server's requirements installed:

    python -m unittest discover -s tests
"""
import json
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from apptest import AppTestCase

NIGHT = datetime(2026, 3, 8, 20, 0)


def key(name):
    return name.encode().hex().ljust(32, '0')


class ContextTestCase(AppTestCase):
    """mara may upload and edit their own; jonk is someone else."""

    def setUp(self):
        super().setUp()
        from fireshare import db
        from fireshare.models import GameMetadata, User
        from werkzeug.security import generate_password_hash
        with self.app.app_context():
            password = generate_password_hash('pw', method='pbkdf2:sha256')
            for name in ('mara', 'jonk'):
                db.session.add(User(username=name, password=password, permissions=json.dumps(['upload', 'edit_own'])))
            db.session.add(GameMetadata(name='Drift Protocol', steamgriddb_id=77))
            db.session.commit()
            self.uids = {u.username: u.id for u in User.query.all()}
            self.game = GameMetadata.query.one().id
        self.clients = {None: self.app.test_client()}

    def as_(self, name):
        if name not in self.clients:
            self.clients[name] = self.app.test_client()
            r = self.clients[name].post('/api/login', json={
                'username': name, 'password': 'secret' if name == 'owner' else 'pw'})
            self.assertEqual(r.status_code, 200)
        return self.clients[name]

    def video(self, name, minutes=None, by='mara', game=False, duration=60, private=False, **info):
        from fireshare import db
        from fireshare.models import Video, VideoGameLink, VideoInfo
        with self.app.app_context():
            db.session.add(Video(video_id=key(name), extension='.mp4', path=f'{name}.mp4', available=True,
                                 uploaded_by=self.uids.get(by),
                                 recorded_at=None if minutes is None else NIGHT + timedelta(minutes=minutes)))
            db.session.add(VideoInfo(video_id=key(name), title=name, private=private, duration=duration,
                                     width=1920, height=1080, **info))
            if game:
                db.session.add(VideoGameLink(video_id=key(name), game_id=self.game))
            db.session.commit()

    def image(self, name, minutes, by='mara', game=False, private=False):
        from fireshare import db
        from fireshare.models import Image, ImageGameLink, ImageInfo
        with self.app.app_context():
            db.session.add(Image(image_id=key(name), extension='.png', path=f'{name}.png', available=True,
                                 uploaded_by=self.uids.get(by), created_at=NIGHT + timedelta(minutes=minutes)))
            db.session.add(ImageInfo(image_id=key(name), title=name, private=private, width=3440, height=1440))
            if game:
                db.session.add(ImageGameLink(image_id=key(name), game_id=self.game))
            db.session.commit()

    def context(self, name, who=None, kind='video', status=200):
        r = self.as_(who).get(f'/api/{kind}/{key(name)}/context')
        self.assertEqual(r.status_code, status, r.get_data(as_text=True))
        return r.get_json(silent=True)

    def session(self, *args, **kwargs):
        found = self.context(*args, **kwargs)['session']
        return found and [i['title'] for i in found['items']]

    def set_config(self, section, **values):
        path = self.data / 'config.json'
        config = json.loads(path.read_text())
        config.setdefault(section, {}).update(values)
        path.write_text(json.dumps(config))


class SessionTest(ContextTestCase):
    def test_what_is_around_it(self):
        self.video('earlier', -300)
        self.video('one', 0)
        self.image('two', 30)
        self.video('three', 100)
        self.video('later', 300)
        self.video('undated')
        self.video('theirs', 40, by='jonk')
        self.assertEqual(self.session('one'), ['one', 'two', 'three'])
        self.assertEqual(self.session('two', kind='image'), ['one', 'two', 'three'])
        self.assertIsNone(self.session('later'))
        self.assertIsNone(self.session('undated'))
        found = self.context('two', kind='image')['session']
        self.assertEqual((found['from'], found['to']), ('2026-03-08T20:00:00', '2026-03-08T21:40:00'))
        self.assertEqual(found['items'][1], {
            'type': 'image', 'id': key('two'), 'title': 'two', 'at': '2026-03-08T20:30:00', 'width': 3440,
            'height': 1440, 'duration': None, 'private': False})
        self.assertEqual((found['items'][0]['type'], found['items'][0]['duration']), ('video', 60))

    def test_people_in_the_same_game_were_there_together(self):
        self.video('mine', 0, game=True)
        self.image('theirs', 5, by='jonk', game=True)
        self.image('something else', 5, by='jonk')
        self.assertEqual(self.session('mine'), ['mine', 'theirs'])

    def test_a_long_recording_is_not_a_break(self):
        self.video('stream', 0, duration=3 * 3600)
        self.video('after', 200)
        self.assertEqual(self.session('after'), ['stream', 'after'])

    def test_what_was_taken_during_a_long_recording(self):
        self.video('before', -60)
        self.video('stream', 0, duration=4 * 3600)
        self.image('early', 5)
        self.image('late', 180)
        self.video('after', 350)
        night = ['before', 'stream', 'early', 'late', 'after']
        self.assertEqual(self.session('late', kind='image'), night)
        self.assertEqual(self.session('early', kind='image'), night)
        self.assertEqual(self.session('after'), night)

    def test_only_the_nearest(self):
        from unittest import mock
        from fireshare import media_context
        for i in range(9):
            self.video(f'v{i}', i)
        with mock.patch.object(media_context, 'MOST', 4):
            self.assertEqual(self.session('v0'), ['v0', 'v1', 'v2', 'v3'])
            self.assertEqual(self.session('v5'), ['v3', 'v4', 'v5', 'v6'])
            self.assertEqual(self.session('v8'), ['v5', 'v6', 'v7', 'v8'])

    def test_who_is_told_of_what(self):
        self.video('open', 0)
        self.video('hidden', 1, private=True)
        self.video('locked', 2, password_hash='x')
        self.video('chat', 3, chat_only=True)
        self.image('secret', 4, private=True)
        self.assertIsNone(self.session('open'))
        self.assertEqual(self.session('open', 'jonk'), ['open', 'locked'])
        self.assertEqual(self.session('open', 'owner'), ['open', 'hidden', 'locked', 'secret'])
        # A link to a private video opens it, and it alone is added to what anyone sees.
        self.assertEqual(self.session('hidden'), ['open', 'hidden'])
        self.context('secret', kind='image', status=401)
        self.context('nothing', status=404)
        self.context('nothing', kind='image', status=404)

    def test_nothing_for_visitors_where_browsing_takes_an_account(self):
        self.video('a', 0, game=True)
        self.video('b', 1, game=True)
        self.set_config('app_config', website_access='accounts')
        got = self.context('a')
        self.assertEqual((got['session'], got['collections'], got['game']['listed']), (None, [], False))
        self.assertEqual(self.session('a', 'jonk'), ['a', 'b'])


class GameAndCollectionsTest(ContextTestCase):
    def test_counts_are_what_the_games_page_shows(self):
        self.video('a', 0, game=True)
        self.video('b', 1, game=True, private=True)
        self.image('c', 2, game=True)
        self.video('none', 3)
        game = self.context('a')['game']
        self.assertEqual((game['name'], game['listed'], game['videos'], game['images']), ('Drift Protocol', True, 1, 1))
        self.assertEqual(self.context('c', 'owner', kind='image')['game']['videos'], 2)
        self.assertIsNone(self.context('none')['game'])

    def test_collections(self):
        from fireshare import db
        from fireshare.models import Collection, CollectionVideo
        self.video('a', 0)
        self.video('hidden', 1, private=True)
        with self.app.app_context():
            for title, mode in (('Clean laps', 'public'), ('Unlisted', 'private'), ('Staff', 'users'), ('Locked', 'password')):
                c = Collection(title=title, access=mode, audience='all' if mode == 'users' else None, password_hash='x')
                db.session.add(c)
                db.session.flush()
                for video in ('a', 'hidden'):
                    db.session.add(CollectionVideo(collection_id=c.id, video_id=key(video)))
            db.session.commit()

        def titles(*args):
            return [c['title'] for c in self.context(*args)['collections']]
        self.assertEqual(titles('a'), ['Clean laps'])
        self.assertEqual(titles('a', 'jonk'), ['Clean laps', 'Locked', 'Staff'])
        self.assertEqual(titles('a', 'owner'), ['Clean laps', 'Locked', 'Staff', 'Unlisted'])
        # A collection doesn't say which private video it holds, and neither does the video.
        self.assertEqual(titles('hidden'), [])
        self.assertEqual(len(titles('hidden', 'mara')), 3)


class RecordingTest(ContextTestCase):
    def test_the_video_it_was_taken_during(self):
        self.video('run', 0, duration=600)
        self.video('theirs', 1, by='jonk', duration=600)
        self.image('shot', 2)
        self.image('after', 11)
        self.assertEqual(self.context('shot', kind='image')['recording'],
                         {'id': key('run'), 'title': 'run', 'width': 1920, 'height': 1080, 'at': 120})
        self.assertIsNone(self.context('after', kind='image')['recording'])

    def test_a_video_dated_by_its_files_time(self):
        # It was written last as the recording ended, twenty minutes in.
        self.video('run', 20, duration=1200)
        self.image('during', 5)
        self.image('after', 21)
        self.assertIsNone(self.context('during', kind='image')['recording'])
        from fireshare import db
        from fireshare.models import Video
        ended = NIGHT + timedelta(minutes=20)
        for values in ({'scan_mtime_ns': int(ended.timestamp() * 1e9)},
                       {'scan_mtime_ns': None, 'recorded_at': ended.replace(microsecond=250000)}):
            with self.app.app_context():
                Video.query.filter_by(video_id=key('run')).update(values)
                db.session.commit()
            self.assertAlmostEqual(self.context('during', kind='image')['recording']['at'], 300, delta=0.5)
            self.assertIsNone(self.context('after', kind='image')['recording'])

    def test_a_cut_moves_it(self):
        self.video('cut', 0, duration=600, has_crop=True, start_time=100, end_time=300)
        self.image('in', 2)
        self.image('out', 6)
        self.assertEqual(self.context('in', kind='image')['recording']['at'], 20)
        self.assertIsNone(self.context('out', kind='image')['recording'])

    def test_an_edit_moves_it(self):
        edit = {'segments': [{'in': 0, 'out': 10}, {'in': 100, 'out': 200, 'speed': 2}],
                'transitions': [{'type': 'fade', 'duration': 1}], 'audio': None}
        self.video('edited', 0, duration=600, has_crop=True, edit=json.dumps(edit))
        self.image('in', 2)
        self.assertEqual(self.context('in', kind='image')['recording']['at'], 19)

    def test_only_one_the_visitor_may_open(self):
        self.video('run', 0, duration=600, private=True)
        self.image('shot', 2)
        self.assertIsNone(self.context('shot', kind='image')['recording'])
        self.assertEqual(self.context('shot', 'owner', kind='image')['recording']['title'], 'run')


class FileAndColorsTest(ContextTestCase):
    def test_the_file(self):
        streams = [{'codec_type': 'video', 'codec_name': 'hevc', 'r_frame_rate': '60/1', 'width': 1920, 'height': 1080},
                   {'codec_type': 'audio', 'tags': {'title': 'Game'}}, {'codec_type': 'audio'}]
        self.video('a', 0, info=json.dumps(streams))
        self.videos.mkdir(exist_ok=True)
        (self.videos / 'a.mp4').write_bytes(b'x' * 123)
        shared = {'size': 123, 'width': 1920, 'height': 1080, 'framerate': 60, 'codec': 'hevc'}
        self.assertEqual(self.context('a')['file'], shared)
        self.assertEqual(self.context('a', 'jonk')['file'], shared)
        self.assertEqual(self.context('a', 'mara')['file'], {**shared, 'name': 'a.mp4', 'audio': ['Game', 'Track 2']})

    def test_one_that_is_in_the_bucket_or_gone(self):
        from fireshare import db
        from fireshare.models import RemoteObject
        self.video('a', 0)
        self.assertIsNone(self.context('a')['file']['size'])
        with self.app.app_context():
            db.session.add(RemoteObject(media_type='video', media_id=key('a'), name='original', key='k', size=456))
            db.session.commit()
        self.assertEqual(self.context('a')['file']['size'], 456)

    def test_the_colours_of_an_image(self):
        from PIL import Image as Picture
        self.image('a', 0)
        self.assertEqual(self.context('a', kind='image')['colors'], [])
        folder = Path(self.tmp, 'processed', 'derived', key('a'))
        folder.mkdir(parents=True)
        picture = Picture.new('RGB', (96, 48), (0, 0, 200))
        picture.paste((250, 250, 250), (0, 0, 30, 48))
        picture.save(folder / 'thumbnail.webp', lossless=True)
        self.assertEqual(self.context('a', kind='image')['colors'], ['#0000C8', '#FAFAFA'])


if __name__ == '__main__':
    unittest.main()
