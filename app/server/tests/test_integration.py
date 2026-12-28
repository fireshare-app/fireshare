"""Tests for /api/integration: another service, such as a chat bot, saving videos and
images to the library and removing the ones it saved (api/integration.py, media_import.py).

Discord is a stand-in here, and the scan an import starts runs in place of the background
process, through the same command line.

Run from app/server, with the server's requirements installed:

    python -m unittest discover -s tests
"""
import threading
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

import requests

from apptest import AppTestCase

TOKEN = 'an-integration-token'
SIGNED = 'ex=1&is=2&hm=secret-signature'
URL = f'https://cdn.discordapp.com/attachments/1/2/My_clip.mp4?{SIGNED}'
MEDIA_INFO = [{'codec_type': 'video', 'codec_name': 'h264', 'width': 1280, 'height': 720, 'duration': '5.0',
               'r_frame_rate': '60/1', 'avg_frame_rate': '60/1'}]


class FakeResponse:
    def __init__(self, content=b'a video', status=200, headers=None, chunk=None):
        self.content, self.status_code, self.chunk = content, status, chunk
        self.headers = {'Content-Length': str(len(content))} if headers is None else headers

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def iter_content(self, size):
        size = self.chunk or size
        for at in range(0, len(self.content), size):
            yield self.content[at:at + size]


class IntegrationTest(AppTestCase):
    # Whether browsing needs a sign-in to start with isn't the same everywhere Fireshare is built.
    env = {'INTEGRATION_API_TOKEN': TOKEN, 'REQUIRE_LOGIN_TO_BROWSE': 'false'}

    def setUp(self):
        super().setUp()
        from fireshare import cli, util, media_import
        from fireshare.api import image, upload
        self.discord = mock.Mock(side_effect=lambda *a, **k: FakeResponse())
        self.media_info = MEDIA_INFO
        self._patch(mock.patch.object(media_import.requests, 'get', self.discord))
        self._patch(mock.patch.object(upload, 'Popen', self.scan))
        self._patch(mock.patch.object(image, 'Popen', self.scan))
        self._patch(mock.patch.object(cli, 'create_app', return_value=self.app))
        self._patch(mock.patch.object(util, 'get_media_info', lambda *a, **k: self.media_info))
        self._patch(mock.patch.object(util, 'create_poster', self.make_poster))
        self._patch(mock.patch.object(media_import, 'POSTER_SECONDS', 0.1))
        self.threads = []
        real = threading.Thread

        def started(*args, **kwargs):
            thread = real(*args, **kwargs)
            self.threads.append(thread)
            return thread
        self._patch(mock.patch.object(media_import.threading, 'Thread', started))
        self.addCleanup(self.settle)

    def scan(self, cmd, **_):
        from fireshare import cli
        result = self.app.test_cli_runner().invoke(cli.cli, cmd[1:])
        self.assertIsNone(result.exception, result.output)
        process = mock.Mock(pid=1)
        process.poll.return_value = 0
        return process

    def make_poster(self, source, path, *_):
        Path(path).write_bytes(b'poster')
        return True

    def settle(self):
        for thread in list(self.threads):
            thread.join(30)

    def png(self, color):
        import io
        from PIL import Image
        out = io.BytesIO()
        Image.new('RGB', (300, 200), color).save(out, 'PNG')
        return out.getvalue()

    def ask(self, method, path, token=TOKEN, **kwargs):
        headers = {'Authorization': f'Bearer {token}'} if token else {}
        return self.client.open(path, method=method, headers=headers, **kwargs)

    def start(self, url=URL, **body):
        return self.ask('POST', '/api/integration/import', json={'url': url, **body})

    def bring_in(self, url=URL, **body):
        """An import, waited for: what the service is told in the end."""
        response = self.start(url, **body)
        self.assertEqual(response.status_code, 202, response.get_data(as_text=True))
        self.settle()
        return self.ask('GET', f"/api/integration/import/{response.get_json()['id']}").get_json()

    def assertFailed(self, answer, error):
        self.assertEqual((answer['status'], answer.get('error')), ('failed', error), answer)
        self.assertTrue(answer['message'])

    def library(self):
        from fireshare.models import Video
        with self.app.app_context():
            return [(v.video_id, v.info.title, v.credited_to, v.uploader.username if v.uploader else None)
                    for v in Video.query.order_by(Video.id)]

    def leftovers(self):
        folder = Path(self.tmp, 'processed', 'imports')
        return list(folder.glob('*')) if folder.exists() else []


class TokenTest(IntegrationTest):
    ROUTES = (('GET', '/api/integration'), ('POST', '/api/integration/import'),
              ('GET', '/api/integration/import/x'), ('DELETE', '/api/integration/media/x'),
              ('DELETE', '/api/integration/media/x/credit'),
              ('PUT', '/api/integration/profiles/x'), ('DELETE', '/api/integration/profiles/x'),
              ('GET', '/api/integration/accounts'), ('POST', '/api/integration/gone'),
              ('PUT', '/api/integration/profiles/x/account'), ('DELETE', '/api/integration/profiles/x/account'))

    def test_every_route_wants_the_token(self):
        self.login()  # Being signed in as the owner doesn't stand in for it.
        for method, path in self.ROUTES:
            for token in (None, 'wrong', TOKEN + 'x', 't\u00f6ken'.encode().decode('latin-1')):
                self.assertEqual(self.ask(method, path, token).status_code, 401, (method, path, token))

    def test_the_token_opens_nothing_else(self):
        for path in ('/api/usage', '/api/admin/config', '/api/upload/token/options'):
            self.assertIn(self.ask('GET', path).status_code, (401, 403), path)


class OffTest(IntegrationTest):
    env = {}

    def test_without_a_token_set_the_routes_are_off(self):
        for method, path in TokenTest.ROUTES:
            for token in (None, '', 'None', TOKEN):
                self.assertEqual(self.ask(method, path, token).status_code, 404, (method, path, token))


class InfoTest(IntegrationTest):
    env = {**IntegrationTest.env, 'MAX_UPLOAD_SIZE_GB': '1', 'MAX_UPLOAD_RESOLUTION': '1440p'}

    def test_it_says_what_it_can_do_and_what_links_open(self):
        from fireshare import db
        from fireshare.models import VideoInfo
        self.add_video(b'public', 'a.mp4')
        self.add_video(b'private', 'b.mp4', private=True)
        locked = self.add_video(b'password', 'c.mp4')
        closed = self.add_video(b'links only', 'd.mp4', private=True)
        with self.app.app_context():
            VideoInfo.query.filter_by(video_id=locked).update({'password_hash': 'hash'})
            VideoInfo.query.filter_by(video_id=closed).update({'link_access': 'links'})
            db.session.commit()
        info = self.ask('GET', '/api/integration').get_json()
        self.assertEqual(info['features'], ['import', 'remove', 'uncredit', 'profiles', 'accounts', 'folders', 'gone', 'images'])
        self.assertEqual(info['videos'], {'public': 1, 'link_only': 1})
        self.assertEqual(info['limits']['upload_bytes'], 1024 ** 3)
        self.assertEqual(info['limits']['resolution']['width'], 2560)


class ImportTest(IntegrationTest):
    def test_a_video_is_saved_as_the_owners_with_its_posters_name(self):
        self.add_user('second', admin=True)
        answer = self.bring_in(credited_to='  Ana \u202e\n Banana ', posted_at=1700000000000)
        self.assertEqual((answer['status'], answer['already_there']), ('done', False))
        self.assertEqual(answer['url'], f"/w/{answer['media_id']}")
        self.assertEqual(self.library(), [(answer['media_id'], 'My_clip', 'Ana Banana', 'owner')])
        self.assertEqual(self.leftovers(), [])
        from fireshare.models import Video
        with self.app.app_context():
            self.assertEqual(Video.query.one().recorded_at, datetime.fromtimestamp(1700000000))
        self.assertIn('Posted by Ana Banana', self.client.get(answer['url']).get_data(as_text=True))

    def test_a_title_and_name_can_be_given(self):
        url = 'https://media.discordapp.net/attachments/1/2/blob'
        self.assertEqual(self.bring_in(url, filename='what.MOV', title='--private Ace')['status'], 'done')
        self.assertEqual(self.library()[0][1], '--private Ace')
        self.assertTrue(list(self.videos.glob('**/*.mov')))

    def test_it_goes_in_the_folder_asked_for(self):
        from fireshare import db
        from fireshare.models import FolderRule, GameMetadata, ImageFolderRule, ImageGameLink, MediaFolder, Video, VideoGameLink
        with self.app.app_context():
            game = GameMetadata(steamgriddb_id=1, name='Valorant')
            db.session.add(game)
            db.session.flush()
            db.session.add_all([FolderRule(folder_path='discord/valorant', game_id=game.id),
                                ImageFolderRule(folder_path='discord', game_id=game.id)])
            db.session.commit()
        self.assertEqual(self.bring_in(folder='discord/valorant')['status'], 'done')
        self.assertEqual([f.name for f in (self.videos / 'discord' / 'valorant').iterdir()], ['My_clip.mp4'])
        self.discord.side_effect = lambda *a, **k: FakeResponse(self.png('red'))
        self.assertEqual(self.bring_in(IMAGE_URL, folder='discord/valorant')['status'], 'done')
        self.assertEqual(len(list((self.images / 'discord' / 'valorant').iterdir())), 1)
        with self.app.app_context():
            self.assertEqual([VideoGameLink.query.count(), ImageGameLink.query.count()], [1, 1])
            # Whether visitors see a folder is set for the top one, closed to them at first.
            self.assertEqual([(f.path, f.private) for f in MediaFolder.query.filter_by(media_type='video')], [('discord', True)])
        # The same file for another folder stays where it is.
        self.discord.side_effect = lambda *a, **k: FakeResponse()
        self.assertTrue(self.bring_in(URL.replace('/2/', '/3/'), folder='discord/other')['already_there'])
        with self.app.app_context():
            self.assertEqual([v.path.replace('\\', '/') for v in Video.query], ['discord/valorant/My_clip.mp4'])

    def test_a_folder_is_always_inside_the_library(self):
        from fireshare.media_import import clean_folder
        for asked, folder in ((None, None), ('', None), (5, None), ('/', None), ('..', None), ('../..', None), ('discord', 'discord'),
                              ('../discord/../../etc', 'discord'), ('/etc/passwd', 'etc'), ('discord/.fireshare-trash', 'discord/fireshare-trash'),
                              ('discord\\..\\x', 'discord-..-x'), ('discord/a/b/c', 'discord/a'), ('discord/ . a . ', 'discord/a'),
                              ('discord/\u202egen\neral', 'discord/gen eral'), ('discord/🎮-clips', 'discord/🎮-clips'),
                              ('discord/' + '🎮' * 100, 'discord/' + '🎮' * 50)):
            self.assertEqual(clean_folder(asked), folder, asked)
        self.assertEqual(self.bring_in(folder='../../outside')['status'], 'done')
        self.assertEqual([f.relative_to(self.videos).as_posix() for f in self.videos.rglob('*.mp4')], ['uploads/My_clip.mp4'])

    def test_only_discords_files_are_fetched(self):
        for url in (None, 5, '', 'http://cdn.discordapp.com/a/b.mp4', 'https://evil.example/b.mp4',
                    'https://cdn.discordapp.com.evil.example/b.mp4', 'https://cdn.discordapp.com@evil.example/b.mp4',
                    'https://evil.example\\@cdn.discordapp.com/b.mp4', 'https://cdn.discordapp.com:8080/b.mp4',
                    'https://cdn.discordapp.com:x/b.mp4', 'https://169.254.169.254/b.mp4', 'https://localhost/b.mp4',
                    'file:///etc/b.mp4', 'https://cdn.discordapp.com/b.mp4\r\nX: y', 'https://[/b.mp4'):
            response = self.start(url)
            self.assertEqual((response.status_code, response.get_json()['error']), (400, 'bad_address'), url)
        self.discord.assert_not_called()

    def test_redirects_are_not_followed(self):
        self.discord.side_effect = lambda *a, **k: FakeResponse(status=302, headers={'Location': 'http://localhost/'})
        self.assertFailed(self.bring_in(), 'unreachable')
        self.assertIs(self.discord.call_args.kwargs['allow_redirects'], False)
        self.assertEqual(self.discord.call_count, 1)

    def test_other_kinds_of_file_are_refused(self):
        for name in ('a.pdf', 'a.mkv', 'a', 'mp4'):
            response = self.start(f'https://cdn.discordapp.com/attachments/1/2/{name}')
            self.assertEqual(response.get_json()['error'], 'unsupported_type', name)
        self.media_info = None
        self.assertFailed(self.bring_in(), 'not_a_video')
        self.assertEqual((self.library(), self.leftovers()), ([], []))

    def test_a_file_that_is_gone_or_cut_short_is_not_kept(self):
        def broken(*_, **__):
            raise requests.ConnectionError(f'Max retries exceeded with url: {URL}')
        for answer, error in ((lambda *a, **k: FakeResponse(status=404), 'gone'),
                              (lambda *a, **k: FakeResponse(headers={'Content-Length': '99'}), 'unreachable'),
                              (lambda *a, **k: FakeResponse(headers={'Content-Length': '3'}), 'unreachable'),
                              (lambda *a, **k: FakeResponse(content=b''), 'unreachable'),
                              (broken, 'unreachable')):
            self.discord.side_effect = answer
            self.assertFailed(self.bring_in(), error)
        self.assertEqual((self.library(), self.leftovers()), ([], []))

    def test_the_signed_address_is_neither_logged_nor_kept(self):
        from fireshare import db
        def broken(*_, **__):
            raise requests.ConnectionError(f'Max retries exceeded with url: {URL}')
        with self.assertLogs('fireshare', 'DEBUG') as logs:
            self.bring_in()
            self.discord.side_effect = broken
            self.bring_in(URL.replace('My_clip', 'other'))
        self.assertNotIn('secret-signature', '\n'.join(logs.output))
        with self.app.app_context():
            for table in db.metadata.sorted_tables:
                self.assertNotIn('secret-signature', str(db.session.execute(table.select()).all()), table.name)

    def test_asking_twice_makes_one_import(self):
        first = self.bring_in()
        again = self.start(URL.replace(SIGNED, 'ex=9&hm=another'))
        self.assertEqual(again.get_json(), first)
        self.assertEqual(self.discord.call_count, 1)

    def test_the_same_file_from_two_messages_is_one_video(self):
        first = self.bring_in()
        second = self.bring_in(URL.replace('/1/2/', '/3/4/'), credited_to='Someone else')
        self.assertEqual((second['media_id'], second['already_there']), (first['media_id'], True))
        self.assertEqual(len(self.library()), 1)
        self.assertIsNone(self.library()[0][2])

    def test_two_copies_at_the_same_moment_are_one_video(self):
        started = [self.start(URL.replace('/1/2/', f'/1/{n}/')).get_json()['id'] for n in (7, 8)]
        self.settle()
        answers = [self.ask('GET', f'/api/integration/import/{i}').get_json() for i in started]
        self.assertEqual([a['status'] for a in answers], ['done', 'done'], answers)
        self.assertEqual(sorted(a['already_there'] for a in answers), [False, True])
        self.assertEqual(len(self.library()), 1)

    def test_a_video_whose_link_is_closed_is_not_named(self):
        from fireshare import db
        from fireshare.models import VideoInfo
        video_id = self.add_video(b'a video', private=True)
        for values in ({'password_hash': 'hash'}, {'password_hash': None, 'link_access': 'links'}):
            with self.app.app_context():
                VideoInfo.query.filter_by(video_id=video_id).update(values)
                db.session.commit()
            answer = self.bring_in()
            self.assertFailed(answer, 'closed')
            self.assertNotIn(video_id, str(answer))

    def test_only_so_many_run_at_once(self):
        go = threading.Event()
        self.addCleanup(go.set)

        def slow(url, **_):
            go.wait(20)
            return FakeResponse(url.encode())
        self.discord.side_effect = slow
        for n in (1, 2):
            self.assertEqual(self.start(URL.replace('/1/2/', f'/1/{n}/')).status_code, 202)
        busy = self.start(URL.replace('/1/2/', '/1/3/'))
        self.assertEqual((busy.status_code, busy.get_json()['error']), (429, 'busy'))
        # One that is running already can still be asked about.
        self.assertEqual(self.start(URL.replace('/1/2/', '/1/2/')).status_code, 202)
        go.set()
        self.settle()
        self.assertEqual(len(self.library()), 2)

    def test_a_folder_that_was_deleted_is_made_again(self):
        import shutil
        self.bring_in(folder='discord/clips')
        shutil.rmtree(self.videos / 'discord')
        self.discord.side_effect = lambda *a, **k: FakeResponse(b'another')
        self.assertEqual(self.bring_in(URL.replace('/2/', '/3/'), folder='discord/clips')['status'], 'done')
        self.assertTrue(list((self.videos / 'discord' / 'clips').iterdir()))

    def test_one_that_cannot_be_made_costs_nobody_their_file(self):
        (self.videos / 'discord').write_bytes(b'a file with the name')
        (self.images / 'discord').write_bytes(b'a file with the name')
        self.assertEqual(self.bring_in(folder='discord/clips')['status'], 'done')
        self.discord.side_effect = lambda *a, **k: FakeResponse(self.png('red'))
        self.assertEqual(self.bring_in(IMAGE_URL, folder='discord')['status'], 'done')
        self.assertEqual([[f.relative_to(root).as_posix() for f in root.glob('uploads/*')] for root in (self.videos, self.images)],
                         [['uploads/My_clip.mp4'], ['uploads/' + Path(IMAGE_URL.split('?')[0]).name]])
        self.assertEqual((self.videos / 'discord').read_bytes(), b'a file with the name')

    def test_it_waits_for_an_owner(self):
        from fireshare import db
        from fireshare.models import User
        with self.app.app_context():
            User.query.update({'disabled': True})
            db.session.commit()
        self.assertEqual(self.start().get_json()['error'], 'not_set_up')

    def test_one_that_lost_its_thread_says_so(self):
        from fireshare import db, media_import
        from fireshare.models import MediaImport
        now = datetime.utcnow()
        with self.app.app_context():
            db.session.add_all([
                MediaImport(id='old', source='a', status='saving', created_at=now - timedelta(minutes=16)),
                MediaImport(id='before', source='b', status='downloading', created_at=now - timedelta(minutes=2)),
                MediaImport(id='after', source='c', status='downloading', created_at=now)])
            db.session.commit()
            folder = media_import._folder()
            folder.mkdir(parents=True)
            for name in ('before.mp4', 'after.mp4'):
                (folder / name).write_bytes(b'x')
        self.assertFailed(self.ask('GET', '/api/integration/import/old').get_json(), 'interrupted')
        with self.app.app_context():
            media_import.recover_interrupted(now - timedelta(minutes=1))
        self.assertFailed(self.ask('GET', '/api/integration/import/before').get_json(), 'interrupted')
        self.assertEqual(self.ask('GET', '/api/integration/import/after').get_json()['status'], 'downloading')
        self.assertEqual([p.name for p in self.leftovers()], ['after.mp4'])


class LimitTest(IntegrationTest):
    env = {**IntegrationTest.env, 'MAX_UPLOAD_SIZE_GB': '0.00001', 'MAX_UPLOAD_RESOLUTION': '720p'}

    def test_a_file_over_the_limit_is_refused_with_or_without_its_size(self):
        big = b'x' * 20000
        read = []

        class Counting(FakeResponse):
            def iter_content(self, size):
                for chunk in super().iter_content(size):
                    read.append(len(chunk))
                    yield chunk
        self.discord.side_effect = lambda *a, **k: Counting(big)
        self.assertFailed(self.bring_in(), 'too_large')
        self.assertEqual(read, [])  # Its size was enough to refuse it.
        self.discord.side_effect = lambda *a, **k: Counting(big, headers={}, chunk=6000)
        self.assertFailed(self.bring_in(), 'too_large')
        self.assertEqual((self.library(), self.leftovers()), ([], []))

    def test_a_picture_over_the_limit_says_which(self):
        self.media_info = [{**MEDIA_INFO[0], 'width': 3840, 'height': 2160}]
        answer = self.bring_in()
        self.assertFailed(answer, 'resolution')
        self.assertIn('3840x2160', answer['message'])
        self.assertEqual(self.leftovers(), [])


class FullTest(IntegrationTest):
    env = {**IntegrationTest.env, 'STORAGE_LIMIT_GB': '0.00001'}

    def test_a_full_library_takes_no_more(self):
        self.discord.side_effect = lambda *a, **k: FakeResponse(b'x' * 20000)
        self.assertFailed(self.bring_in(), 'no_room')
        self.assertEqual((self.library(), self.leftovers()), ([], []))


class RemoveTest(IntegrationTest):
    def remove(self, video_id):
        return self.ask('DELETE', f'/api/integration/media/{video_id}')

    def test_an_import_goes_to_the_trash_and_is_not_saved_again(self):
        video_id = self.bring_in()['media_id']
        response = self.remove(video_id)
        self.assertEqual((response.status_code, response.get_json()['trashed']), (200, True))
        self.assertEqual(self.library(), [])
        self.assertEqual(self.remove(video_id).status_code, 404)
        self.assertFailed(self.bring_in(), 'deleted')

    def test_no_other_video_can_be_removed(self):
        video_id = self.add_video(b'a video')
        # Not even after an import turned out to be it.
        self.assertEqual(self.bring_in()['media_id'], video_id)
        self.assertEqual(self.remove(video_id).status_code, 403)
        self.assertEqual(len(self.library()), 1)

    def test_a_posters_name_can_be_taken_off_an_import_only(self):
        video_id = self.bring_in(credited_to='Ana')['media_id']
        self.assertEqual(self.library()[0][2], 'Ana')
        for _ in range(2):
            self.assertEqual(self.ask('DELETE', f'/api/integration/media/{video_id}/credit').status_code, 200)
            self.assertIsNone(self.library()[0][2])
        other = self.add_video(b'the owner put this here')
        self.assertEqual(self.ask('DELETE', f'/api/integration/media/{other}/credit').status_code, 403)
        self.assertEqual(self.ask('DELETE', '/api/integration/media/nope/credit').status_code, 404)

    def test_it_says_what_was_deleted_for_good(self):
        from fireshare import trash
        from fireshare.models import Video

        def gone(ids):
            return self.ask('POST', '/api/integration/gone', json={'media': ids}).get_json()['media']
        kept = self.bring_in()['media_id']
        self.discord.side_effect = lambda *a, **k: FakeResponse(b'another video')
        binned = self.bring_in(URL.replace('/2/', '/3/'))['media_id']
        self.discord.side_effect = lambda *a, **k: FakeResponse(self.png('blue'))
        image = self.bring_in(URL.replace('My_clip.mp4', 'shot.png'))['media_id']
        self.assertEqual(len({kept, binned, image}), 3)
        self.assertEqual(gone([kept, binned, image, 'never']), ['never'])
        self.remove(binned)
        self.remove(image)
        # It can be restored yet.
        self.assertEqual(gone([kept, binned, image]), [])
        with self.app.app_context(), trash.included():
            trash.purge(Video.query.filter_by(video_id=binned).one())
        self.assertEqual(gone([kept, binned, image]), [binned])
        # What the owner put there isn't ours to say anything about.
        self.add_video(b'another video')
        self.assertEqual(gone([kept, binned]), [binned])
        self.assertEqual(len(self.library()), 2)

    def test_it_only_takes_short_lists_of_ids(self):
        for body in ({'media': 'x'}, {'media': [1]}, {'media': ['x'] * 501}, {'profiles': {'a': 1}}, {'profiles': ['x'] * 501}):
            self.assertEqual(self.ask('POST', '/api/integration/gone', json=body).status_code, 400, str(body)[:40])
        self.assertEqual(self.ask('POST', '/api/integration/gone', json={}).get_json(),
                         {'media': [], 'profiles': [], 'empty_profiles': []})


IMAGE_URL = f'https://cdn.discordapp.com/attachments/1/3/Screenshot.png?{SIGNED}'


class ImageTest(IntegrationTest):
    def setUp(self):
        super().setUp()
        self.sent = self.png('red')
        self.discord.side_effect = lambda *a, **k: FakeResponse(self.sent)

    def saved(self):
        from fireshare.models import Image
        with self.app.app_context():
            return [(i.info.title, i.credited_to, i.uploader.username if i.uploader else None, i.info.private)
                    for i in Image.query.order_by(Image.id)]

    def set_private(self, private):
        from fireshare import db
        from fireshare.models import ImageInfo
        with self.app.app_context():
            ImageInfo.query.update({'private': private})
            db.session.commit()

    def test_an_image_is_saved_as_the_owners_with_its_posters_name(self):
        answer = self.bring_in(IMAGE_URL, credited_to='Ana', title='Our win')
        self.assertEqual((answer['status'], answer['kind'], answer['already_there'], answer['profile']),
                         ('done', 'image', False, None))
        self.assertEqual(answer['url'], f"/i/{answer['media_id']}")
        self.assertEqual(self.saved(), [('Our win', 'Ana', 'owner', True)])
        self.assertEqual((self.library(), self.leftovers()), ([], []))
        self.assertTrue(Path(self.tmp, 'processed', 'derived', answer['media_id'], 'thumbnail.webp').is_file())
        self.assertEqual([f.read_bytes() for f in self.files()], [self.sent])
        self.assertIn('Posted by Ana', self.client.get(answer['url']).get_data(as_text=True))

    def files(self):
        return [f for f in Path(self.images).rglob('*') if f.is_file()]

    def test_it_says_whether_the_link_opens(self):
        answer = self.bring_in(IMAGE_URL)
        for private, opens in ((True, False), (False, True)):
            self.set_private(private)
            again = self.ask('GET', f"/api/integration/import/{answer['id']}").get_json()
            self.assertIs(again['opens'], opens)
            status = self.client.get(f"/api/image/details/{answer['media_id']}").status_code
            self.assertEqual(status == 200, opens)
        self.assertIs(self.bring_in()['opens'], True)  # A video's always does.

    def test_what_is_not_an_image_is_refused(self):
        for content in (b'<script>alert(1)</script>', self.sent[:200], b'GIF89a'):
            self.sent = content
            self.assertFailed(self.bring_in(IMAGE_URL), 'not_an_image')
        for name in ('a.svg', 'a.html', 'a.bmp', 'png'):
            self.assertEqual(self.start(filename=name).get_json()['error'], 'unsupported_type', name)
        self.assertEqual((self.saved(), self.leftovers(), self.files()), ([], [], []))

    def test_one_larger_than_is_opened_is_refused(self):
        with mock.patch.dict(self.app.config, {'MAX_IMAGE_PIXELS': 1}):
            self.assertFailed(self.bring_in(IMAGE_URL), 'resolution')
        self.assertEqual((self.saved(), self.leftovers(), self.files()), ([], [], []))

    def test_the_same_image_is_kept_once_and_can_be_removed(self):
        first = self.bring_in(IMAGE_URL, credited_to='Ana')
        copy = self.bring_in(IMAGE_URL.replace('/1/3/', '/1/4/'))
        self.assertEqual((copy['media_id'], copy['already_there']), (first['media_id'], True))
        self.assertEqual((len(self.saved()), len(self.files())), (1, 1))
        path = f"/api/integration/media/{first['media_id']}"
        self.assertEqual(self.ask('DELETE', f'{path}/credit').status_code, 200)
        self.assertIsNone(self.saved()[0][1])
        self.assertIs(self.ask('DELETE', path).get_json()['trashed'], True)
        self.assertEqual((self.saved(), self.ask('DELETE', path).status_code), ([], 404))
        self.assertFailed(self.bring_in(IMAGE_URL), 'deleted')

    def test_no_other_image_can_be_removed(self):
        from fireshare import cli
        path = Path(self.images, 'mine.png')
        path.write_bytes(self.sent)
        self.app.test_cli_runner().invoke(cli.cli, ['scan-image', '--path=mine.png'])
        answer = self.bring_in(IMAGE_URL)
        self.assertIs(answer['already_there'], True)
        self.assertEqual(self.ask('DELETE', f"/api/integration/media/{answer['media_id']}").status_code, 403)
        self.assertTrue(path.is_file())

    def test_it_goes_under_its_posters_profile_until_that_is_deleted(self):
        answer = self.bring_in(IMAGE_URL, poster_key='bilbo-key-0000000001', credited_to='Bilbo', source='Discord')
        self.assertEqual(answer['profile'], {'url': '/u/bilbo', 'listed': False})
        self.set_private(False)
        self.assertIs(self.ask('GET', f"/api/integration/import/{answer['id']}").get_json()['profile']['listed'], True)
        self.assertEqual(self.saved()[0][1:3], (None, 'bilbo'))
        self.ask('DELETE', '/api/integration/profiles/bilbo-key-0000000001')
        self.assertEqual(self.saved()[0][1:3], (None, 'owner'))

    def test_without_a_folder_for_images_only_videos_are_taken(self):
        self.assertIn('images', self.ask('GET', '/api/integration').get_json()['features'])
        with mock.patch.dict(self.app.config['PATHS']):
            del self.app.config['PATHS']['images']
            self.assertNotIn('images', self.ask('GET', '/api/integration').get_json()['features'])
            self.assertEqual(self.start(IMAGE_URL).get_json()['error'], 'unsupported_type')


BILBO, FRODO = 'bilbo-key-0000000001', 'frodo-key-0000000002'
PICTURE = 'https://cdn.discordapp.com/avatars/42/secret-picture.png?size=256'


class ProfileTest(IntegrationTest):
    def setUp(self):
        super().setUp()
        self.picture = self.png('red')
        self.discord.side_effect = self.answer
        self.videos_sent = 0

    def answer(self, url, **_):
        if '/avatars/' in url:
            return self.picture if isinstance(self.picture, FakeResponse) else FakeResponse(self.picture)
        return FakeResponse(url.encode())

    def save(self, n, key=BILBO, name='Bilbo', **body):
        return self.bring_in(URL.replace('/1/2/', f'/1/{n}/'), poster_key=key, credited_to=name, source='Discord', **body)

    def put(self, key=BILBO, **body):
        return self.ask('PUT', f'/api/integration/profiles/{key}', json=body)

    def account(self, username):
        from fireshare.models import User
        with self.app.app_context():
            user = User.query.filter_by(username=username).first()
            return user and {c.name: getattr(user, c.name) for c in User.__table__.columns} | {
                'profile_only': user.profile_only, 'can': [p for p in ('upload', 'edit_own', 'view_private') if user.can(p)]}

    def set_user(self, username, **values):
        from fireshare import db
        from fireshare.models import User
        with self.app.app_context():
            User.query.filter_by(username=username).update(values)
            db.session.commit()

    def avatar(self, username):
        response = self.client.get(f'/api/users/{username}/avatar')
        body = response.get_data()
        response.close()
        return response.status_code, body

    def test_one_persons_videos_are_under_one_profile(self):
        answers = [self.save(1), self.save(2, name='Bilbo Baggins'), self.save(3, key=FRODO, name='Bilbo')]
        self.assertEqual([a['profile']['url'] for a in answers], ['/u/bilbo', '/u/bilbo', '/u/bilbo-2'])
        self.assertEqual([(credit, who) for _, _, credit, who in self.library()],
                         [(None, 'bilbo'), (None, 'bilbo'), (None, 'bilbo-2')])
        self.assertEqual(self.account('bilbo')['display_name'], 'Bilbo Baggins')
        self.assertEqual(self.account('bilbo')['poster_source'], 'Discord')
        self.assertIn('Uploaded by Bilbo Baggins', self.client.get(answers[0]['url']).get_data(as_text=True))

    def test_a_name_never_ties_someone_to_an_account(self):
        self.add_user('bilbo')
        for n, (name, username) in enumerate((('Bilbo', 'bilbo-2'), ('OWNER', 'owner-2'), ('admin', 'member'),
                                              ('\u30d3\u30eb\u30dc', 'member-2'), ('Zo\u00eb  K.', 'zoe-k'), (None, 'member-3'))):
            self.assertEqual(self.save(n, key=f'someone-else-number-{n}', name=name)['profile']['url'], f'/u/{username}')
        self.assertFalse(self.account('bilbo')['poster_key'])

    def test_nobody_can_sign_in_to_it_and_it_may_do_nothing(self):
        self.save(1)
        self.set_user('bilbo', permissions='["upload", "edit_own", "view_private"]')
        self.assertEqual((self.account('bilbo')['profile_only'], self.account('bilbo')['can']), (True, []))
        for password in ('', 'None', 'null', 'bilbo'):
            response = self.client.post('/api/login', json={'username': 'bilbo', 'password': password})
            self.assertNotEqual(response.status_code, 200)

    def test_a_setup_link_makes_it_its_persons_account(self):
        self.save(1)
        self.login()
        listed = {u['username']: u for u in self.client.get('/api/admin/users').get_json()['users']}
        self.assertEqual((listed['bilbo']['profile_only'], listed['bilbo']['created_by']), (True, 'Discord'))
        self.assertFalse(listed['owner']['profile_only'])
        self.client.post(f"/api/admin/users/{listed['bilbo']['id']}/invite")
        self.assertFalse(self.account('bilbo')['profile_only'])
        # Theirs now: its videos keep coming, and nothing else about it changes.
        self.assertEqual(self.save(2, name='Renamed', poster_avatar=PICTURE)['profile']['url'], '/u/bilbo')
        self.assertEqual((self.account('bilbo')['display_name'], self.account('bilbo')['avatar_version']), ('Bilbo', 0))
        self.assertIs(self.ask('DELETE', f'/api/integration/profiles/{BILBO}').get_json()['deleted'], False)
        self.assertIsNone(self.account('bilbo')['poster_key'])
        self.assertEqual(len(self.library()), 2)

    def test_its_picture_is_theirs_and_follows_a_change(self):
        with self.assertLogs('fireshare', 'DEBUG') as logs:
            self.save(1, poster_avatar=PICTURE)
            status, red = self.avatar('bilbo')
            self.assertEqual((status, red[8:12]), (200, b'WEBP'))
            asked = self.discord.call_count
            self.save(2, poster_avatar=PICTURE)
            self.assertEqual(self.discord.call_count, asked + 1)  # The video only.
            self.picture = self.png('blue')
            self.save(3, poster_avatar=PICTURE.replace('secret-picture', 'secret-new'))
            self.assertNotEqual(self.avatar('bilbo')[1], red)
            self.assertEqual(self.account('bilbo')['avatar_version'], 2)
            self.save(4)
            self.assertEqual(self.avatar('bilbo')[0], 404)
        self.assertNotIn('secret-', '\n'.join(logs.output))
        self.assertNotIn('secret-', str(self.account('bilbo')))

    def test_a_bad_picture_costs_nobody_their_video(self):
        def broken(url, **_):
            if '/avatars/' in url:
                raise requests.ConnectionError(f'Max retries exceeded with url: {url}')
            return FakeResponse(url.encode())
        pictures = (FakeResponse(b'not a picture'), FakeResponse(status=302), FakeResponse(b''), FakeResponse(b'x' * (6 * 1024 * 1024)))
        with self.assertLogs('fireshare', 'DEBUG') as logs:
            for n, self.picture in enumerate(pictures):
                self.assertEqual(self.save(n, poster_avatar=PICTURE)['status'], 'done')
            self.discord.side_effect = broken
            self.assertEqual(self.save(8, poster_avatar=PICTURE)['status'], 'done')
        self.assertNotIn('secret-picture', '\n'.join(logs.output))
        self.discord.side_effect = self.answer
        before = self.discord.call_count
        for n, url in enumerate(('http://localhost/a.png', 'https://evil.example/a.png', 7)):
            self.assertEqual(self.save(20 + n, poster_avatar=url)['status'], 'done')
        self.assertEqual(self.discord.call_count, before + 3)
        self.assertEqual(self.account('bilbo')['avatar_version'], 0)

    def test_a_video_that_was_not_saved_leaves_no_profile(self):
        from fireshare import library_video
        with mock.patch.object(library_video, 'add', side_effect=library_video.LibraryVideoError('Full', status=507)):
            self.assertFailed(self.save(1), 'no_room')
        self.assertIsNone(self.account('bilbo'))
        self.save(2)
        with mock.patch.object(library_video, 'add', side_effect=library_video.LibraryVideoError('Full', status=507)):
            self.assertFailed(self.save(3), 'no_room')
        self.assertIsNotNone(self.account('bilbo'))

    def test_who_finds_the_video_there(self):
        from fireshare import db
        from fireshare.models import VideoInfo
        answer = self.save(1)

        def listed(**values):
            with self.app.app_context():
                VideoInfo.query.update(values)
                db.session.commit()
            return self.ask('GET', f"/api/integration/import/{answer['id']}").get_json()['profile']['listed']
        self.assertEqual([listed(private=True), listed(private=False)], [False, True])
        self.set_user('bilbo', profile_public=False)
        self.assertFalse(listed(private=False))
        self.assertIsNone(self.bring_in(URL.replace('/1/2/', '/9/9/'))['profile'])

    def test_a_profile_can_be_made_and_changed_without_a_video(self):
        made = self.put(name=' Bilbo \u202e', avatar=PICTURE, source='Discord')
        self.assertEqual((made.status_code, made.get_json()['url'], made.get_json()['name']), (201, '/u/bilbo', 'Bilbo'))
        self.assertEqual(self.avatar('bilbo')[0], 200)
        again = self.put(name='Mr. Baggins')
        self.assertEqual((again.status_code, again.get_json()['username'], again.get_json()['name']), (200, 'bilbo', 'Mr. Baggins'))
        self.assertEqual(self.avatar('bilbo')[0], 200)
        self.assertIsNone(self.put(avatar=None).get_json()['avatar_url'])
        self.assertEqual(self.account('bilbo')['display_name'], 'Mr. Baggins')
        self.assertEqual(self.save(1)['profile']['url'], '/u/bilbo')
        for key in ('short', 'x' * 65, 'has spaces in it, it does'):
            self.assertEqual(self.put(key, name='x').get_json()['error'], 'bad_poster', key)
            self.assertEqual(self.start(poster_key=key).get_json()['error'], 'bad_poster', key)

    def test_a_deleted_profiles_videos_stay_as_the_owners(self):
        from fireshare import db, trash
        from fireshare.models import Video
        kept, binned = self.save(1, poster_avatar=PICTURE), self.save(2)
        self.save(3, key=FRODO, name='Frodo')
        self.ask('DELETE', f"/api/integration/media/{binned['media_id']}")
        user_id = self.account('bilbo')['id']
        self.assertIs(self.ask('DELETE', f'/api/integration/profiles/{BILBO}').get_json()['deleted'], True)
        self.assertEqual(self.ask('DELETE', f'/api/integration/profiles/{BILBO}').status_code, 404)
        self.assertIsNone(self.account('bilbo'))
        self.assertFalse(Path(self.tmp, 'data', 'avatars', f'{user_id}.webp').exists())
        self.assertEqual([who for *_, who in self.library()], ['owner', 'frodo'])
        with self.app.app_context(), trash.included():
            self.assertEqual({v.uploader.username for v in Video.query}, {'owner', 'frodo'})

    def test_it_says_which_profiles_are_gone_or_empty(self):
        from fireshare import trash
        from fireshare.models import Video

        def unused():
            answer = self.ask('POST', '/api/integration/gone', json={'profiles': [BILBO, FRODO]}).get_json()
            return answer['profiles'], answer['empty_profiles']
        video_id = self.save(1)['media_id']
        self.assertEqual(unused(), ([FRODO], []))
        self.ask('DELETE', f'/api/integration/media/{video_id}')
        # Restoring it would put it back under the profile.
        self.assertEqual(unused(), ([FRODO], []))
        with self.app.app_context(), trash.included():
            trash.purge(Video.query.one())
        self.assertEqual(unused(), ([FRODO], [BILBO]))
        # A hidden one has to stay hidden, and an account is somebody's.
        self.login()
        user = f"/api/admin/users/{self.account('bilbo')['id']}"
        self.client.put(user, json={'disabled': True})
        self.assertEqual(unused(), ([FRODO], []))
        self.client.put(user, json={'disabled': False})
        self.assertEqual(unused(), ([FRODO], [BILBO]))
        self.add_user('sam')
        self.link()
        self.assertEqual(unused(), ([FRODO], []))

    # ----- accounts that are here already -----

    def link(self, username='sam', key=BILBO, **body):
        return self.ask('PUT', f'/api/integration/profiles/{key}/account', json={'username': username, 'source': 'Discord', **body})

    def whose(self):
        return [(credit, who) for _, _, credit, who in self.library()]

    def test_a_linked_persons_posts_go_under_their_account(self):
        self.add_user('sam', ['upload'])
        self.save(1, poster_avatar=PICTURE)
        binned = self.save(2)
        self.ask('DELETE', f"/api/integration/media/{binned['media_id']}")
        self.save(3, key=FRODO, name='Frodo')
        answer = self.link()
        self.assertEqual((answer.status_code, answer.get_json()), (200, {'url': '/u/sam', 'username': 'sam', 'name': 'sam'}))
        # The profile is gone and what it had is theirs, in the trash too.
        self.assertIsNone(self.account('bilbo'))
        from fireshare import trash
        from fireshare.models import Video
        with self.app.app_context(), trash.included():
            self.assertEqual([v.uploader.username for v in Video.query.order_by(Video.id)], ['sam', 'sam', 'frodo'])
        saved = self.save(4, name='Bilbo', poster_avatar=PICTURE)
        self.assertEqual(saved['profile']['url'], '/u/sam')
        sam = self.account('sam')
        self.assertEqual((sam['display_name'], sam['avatar_version'], sam['profile_only'], sam['can']), (None, 0, False, ['upload']))
        self.as_user('sam')
        self.assertEqual(self.link().status_code, 200)  # Again changes nothing.
        self.assertEqual(self.whose(), [(None, 'sam'), (None, 'frodo'), (None, 'sam')])

    def test_what_was_saved_before_they_had_a_profile_moves_too(self):
        from fireshare import db
        from fireshare.models import Video
        self.add_user('sam')
        ids = [self.bring_in(URL.replace('/1/2/', f'/8/{n}/'), credited_to=name)['media_id'] for n, name in enumerate(('Bilbo', 'Frodo', 'Bilbo'))]
        with self.app.app_context():
            # The owner's own upload, whatever a service says about it.
            Video.query.filter_by(video_id=ids[2]).update({'source_kind': None})
            db.session.commit()
        self.link(media=[ids[0], ids[2], 'gone', "x' OR 1=1"])
        self.assertEqual(self.whose(), [(None, 'sam'), ('Frodo', 'owner'), ('Bilbo', 'owner')])
        # Someone else's now: another link doesn't take it.
        self.add_user('rosie')
        self.link('rosie', key=FRODO, media=ids)
        self.assertEqual(self.whose(), [(None, 'sam'), (None, 'rosie'), ('Bilbo', 'owner')])

    def test_without_profiles_only_a_linked_account_gets_posts(self):
        self.add_user('sam')
        self.assertIsNone(self.save(1, make_profile=False)['profile'])
        self.link()
        self.assertEqual(self.save(2, make_profile=False)['profile']['url'], '/u/sam')
        # The link goes with the account, and nothing is made in its place.
        self.login()
        self.client.delete(f"/api/admin/users/{self.account('sam')['id']}")
        self.save(3, make_profile=False)
        self.assertIsNone(self.account('bilbo'))
        self.assertEqual(self.whose()[0], ('Bilbo', 'owner'))
        self.assertEqual(self.whose()[2], ('Bilbo', 'owner'))
        self.save(4)
        self.assertIsNone(self.save(5, make_profile=False)['profile'])

    def test_an_account_deleted_meanwhile_or_a_full_profile_is_no_obstacle(self):
        from fireshare import db
        from fireshare.models import User
        self.add_user('sam')
        self.link()

        def deleted_meanwhile(url, **_):
            with self.app.app_context():
                User.query.filter_by(username='sam').delete()
                db.session.commit()
            return FakeResponse(url.encode())
        self.discord.side_effect = deleted_meanwhile
        self.assertIsNone(self.save(1, make_profile=False)['profile'])
        self.assertIsNone(self.account('bilbo'))
        # A profile from when there were some: its limit isn't the owner's.
        self.discord.side_effect = self.answer
        self.save(2)
        self.set_user('bilbo', storage_limit_bytes=1)
        self.assertEqual(self.save(3, make_profile=False)['status'], 'done')
        self.assertEqual(self.whose(), [('Bilbo', 'owner'), (None, 'bilbo'), ('Bilbo', 'owner')])

    def test_one_person_for_an_account_and_one_account_for_a_person(self):
        for name in ('sam', 'rosie'):
            self.add_user(name)
        self.link('sam')
        self.save(1)
        self.link('rosie')
        self.save(2)
        self.assertEqual((self.account('sam')['poster_key'], self.account('rosie')['poster_key']), (None, BILBO))
        self.link('rosie', key=FRODO)
        self.assertEqual(self.save(3)['profile']['url'], '/u/bilbo')
        self.assertEqual(self.whose(), [(None, 'sam'), (None, 'rosie'), (None, 'bilbo')])

    def test_only_an_account_someone_signs_in_to(self):
        self.save(1, key=FRODO, name='Frodo')
        for name in ('sam', 'off', 'odd'):
            self.add_user(name)
        self.set_user('off', disabled=True)
        self.set_user('odd', password=None)  # Neither a password nor a setup link: a key would shut it.
        self.set_user('sam', password=None, invite_token_hash='x' * 64, display_name='Sam G.')
        for username in ('frodo', 'off', 'odd', 'nobody', None, 7, ''):
            answer = self.link(username)
            self.assertEqual((answer.status_code, answer.get_json()['error']), (404, 'no_account'), username)
        self.assertEqual(self.link(key='short').get_json()['error'], 'bad_poster')
        for media in ('abc', [1], {'a': 1}):
            self.assertEqual(self.link(media=media).get_json()['error'], 'bad_media')
        self.link('sam')
        self.assertFalse(self.account('sam')['profile_only'])
        self.assertEqual(self.ask('GET', '/api/integration/accounts').get_json(), {'accounts': [
            {'username': 'owner', 'name': 'owner', 'key': None, 'disabled': False},
            {'username': 'sam', 'name': 'Sam G.', 'key': BILBO, 'disabled': False}]})

    def test_a_disabled_account_keeps_its_link_and_says_so(self):
        self.add_user('sam')
        self.link()
        self.set_user('sam', disabled=True)
        self.assertEqual(self.save(1, make_profile=False)['profile'], {'url': '/u/sam', 'listed': False})
        self.assertEqual([(a['username'], a['disabled']) for a in self.ask('GET', '/api/integration/accounts').get_json()['accounts']],
                         [('owner', False), ('sam', True)])
        self.assertEqual(self.ask('DELETE', f'/api/integration/profiles/{BILBO}/account').status_code, 200)
        self.assertEqual([a['username'] for a in self.ask('GET', '/api/integration/accounts').get_json()['accounts']], ['owner'])

    def test_a_deleted_profile_comes_back_and_a_hidden_one_stays_hidden(self):
        first = self.save(1)
        self.login()
        self.client.delete(f"/api/admin/users/{self.account('bilbo')['id']}")
        self.assertEqual(self.whose(), [(None, None)])
        self.assertEqual(self.save(2)['profile']['url'], '/u/bilbo')
        self.client.put(f"/api/admin/users/{self.account('bilbo')['id']}", json={'disabled': True})
        self.assertIs(self.save(3)['profile']['listed'], False)
        self.assertTrue(self.account('bilbo')['disabled'])
        self.assertEqual(self.whose(), [(None, None), (None, 'bilbo'), (None, 'bilbo')])
        # What the deleted one left behind can still move, but not what nobody says is theirs.
        self.add_user('sam')
        self.save(4, key=FRODO, name='Frodo')
        self.client.delete(f"/api/admin/users/{self.account('frodo')['id']}")
        self.link(media=[first['media_id']])
        self.assertEqual(self.whose(), [(None, 'sam'), (None, 'sam'), (None, 'sam'), (None, None)])

    def test_what_the_owner_gets_for_others_is_not_called_theirs(self):
        self.link('owner')
        self.assertEqual(self.save(1, make_profile=False)['profile']['url'], '/u/owner')
        self.assertIsNone(self.save(2, key=FRODO, name='Frodo', make_profile=False)['profile'])
        self.assertIsNone(self.bring_in(URL.replace('/1/2/', '/8/1/'), credited_to='Frodo')['profile'])

    def test_no_room_in_an_account_says_whose_and_what_to_do(self):
        self.add_user('sam')
        self.link()
        self.set_user('sam', storage_limit_bytes=1, display_name='Sam G.')
        answer = self.save(1)
        self.assertFailed(answer, 'no_room')
        self.assertIn('Sam G. has reached the storage limit', answer['message'])
        self.assertIn('Settings > Users', answer['message'])
        # A profile made for this very post has the default limit.
        from fireshare import user_storage
        with mock.patch.object(user_storage, 'default_limit_bytes', return_value=1):
            answer = self.save(2, key=FRODO, name='Frodo')
        self.assertFailed(answer, 'no_room')
        self.assertIn('Settings > General', answer['message'])
        self.assertIsNone(self.account('frodo'))
        self.assertEqual((self.library(), self.leftovers()), ([], []))

    def test_unlinking_leaves_everything_where_it_is(self):
        self.add_user('sam')
        self.link()
        self.save(1)
        self.save(2, key=FRODO, name='Frodo')
        unlink = lambda key: self.ask('DELETE', f'/api/integration/profiles/{key}/account').status_code
        # A profile isn't a link, so it isn't deleted this way.
        self.assertEqual([unlink(BILBO), unlink(BILBO), unlink(FRODO)], [200, 404, 404])
        self.assertEqual(self.save(3)['profile']['url'], '/u/bilbo')
        self.assertEqual(self.whose(), [(None, 'sam'), (None, 'frodo'), (None, 'bilbo')])
        self.assertEqual((self.account('sam')['poster_key'], self.account('sam')['poster_source']), (None, None))

    def test_the_owner_can_be_linked_too(self):
        saved = self.bring_in(URL.replace('/1/2/', '/8/1/'), credited_to='Bilbo')
        self.link('owner', media=[saved['media_id']])
        self.assertEqual(self.save(2, make_profile=False)['profile']['url'], '/u/owner')
        self.assertEqual(self.whose(), [(None, 'owner'), (None, 'owner')])
        self.assertIs(self.ask('DELETE', f'/api/integration/profiles/{BILBO}').get_json()['deleted'], False)
        self.login()
