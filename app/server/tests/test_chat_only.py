"""Tests for what Hearth sends to a room only (VideoInfo.chat_only and
ImageInfo.chat_only): the website's lists leave it out, the app's don't, and an
administrator can put it in the library.

Run from app/server, with the server's requirements installed:

    python -m unittest discover -s tests
"""
import io
import json
import os
from unittest import mock

from test_desktop_app import DesktopTestCase


class ChatOnlyTestCase(DesktopTestCase):
    def mark(self, model, **which):
        self.set(model, which, chat_only=True)

    def set(self, model, which, **values):
        from fireshare import db, models
        with self.app.app_context():
            getattr(models, model).query.filter_by(**which).update(values)
            db.session.commit()

    def info(self, model, **which):
        from fireshare import models
        with self.app.app_context():
            row = getattr(models, model).query.filter_by(**which).one()
            return {'chat_only': row.chat_only, 'title': row.title}

    def add_image(self, content, path='shots/one.png', private=False):
        from fireshare import db, util
        from fireshare.models import Image, ImageInfo
        file_path = self.images / path
        file_path.parent.mkdir(parents=True, exist_ok=True)
        file_path.write_bytes(content)
        image_id = util.image_id(file_path)
        with self.app.app_context():
            db.session.add(Image(image_id=image_id, extension='.png', path=path, available=True, uploaded_by=1))
            db.session.add(ImageInfo(image_id=image_id, title='One', private=private))
            db.session.commit()
        return image_id


class ListsTest(ChatOnlyTestCase):
    LISTS = {
        'videos': ('/api/videos?sort=updated_at desc', '/api/videos/public?sort=updated_at desc', '/api/users/owner/videos'),
        'images': ('/api/images', '/api/images/public', '/api/users/owner/images'),
    }

    def setUp(self):
        super().setUp()
        self.video = self.add_video(os.urandom(200))
        self.set('Video', {'video_id': self.video}, uploaded_by=1)
        self.image = self.add_image(b'a picture')
        self.login()
        self.dev = self.device('owner')

    def ids(self, kind, path, device=None):
        r = self.api('GET', path, device) if device else self.client.get(path)
        self.assertEqual(r.status_code, 200, path)
        return [x[f'{kind[:-1]}_id'] for x in r.get_json()[kind]]

    def test_the_website_leaves_them_out_and_the_app_does_not(self):
        for marked in (False, True):
            if marked:
                self.mark('VideoInfo', video_id=self.video)
                self.mark('ImageInfo', image_id=self.image)
            for kind, one in (('videos', self.video), ('images', self.image)):
                for path in self.LISTS[kind]:
                    self.assertEqual(self.ids(kind, path), [] if marked else [one], path)
                    self.assertEqual(self.ids(kind, path, self.dev), [one], path)

    def test_the_app_lists_them_only_for_who_may_use_rooms(self):
        self.mark('VideoInfo', video_id=self.video)
        self.mark('ImageInfo', image_id=self.image)
        self.add_user('in', ['use_rooms'])
        self.add_user('out', ['upload'])
        for name, there in (('in', True), ('out', False)):
            dev = self.device(name)
            for kind, one in (('videos', self.video), ('images', self.image)):
                self.assertEqual(self.ids(kind, self.LISTS[kind][1], dev), [one] if there else [], (name, kind))

    def test_games_tags_and_profiles_leave_them_out(self):
        from fireshare import db
        from fireshare.models import CustomTag, GameMetadata, ImageTagLink, VideoGameLink, VideoTagLink
        with self.app.app_context():
            game = GameMetadata(steamgriddb_id=7, name='Game')
            tag = CustomTag(name='tag')
            db.session.add_all([game, tag])
            db.session.flush()
            db.session.add_all([VideoGameLink(video_id=self.video, game_id=game.id),
                                VideoTagLink(video_id=self.video, tag_id=tag.id),
                                ImageTagLink(image_id=self.image, tag_id=tag.id)])
            db.session.commit()
            tag_id = tag.id
        get = lambda path, device=None: (self.api('GET', path, device) if device else self.client.get(path)).get_json()
        self.assertEqual(len(get('/api/games')), 1)
        self.mark('VideoInfo', video_id=self.video)
        self.mark('ImageInfo', image_id=self.image)
        self.assertEqual((len(get('/api/games')), len(get('/api/games', self.dev))), (0, 1))
        self.assertEqual((len(get('/api/games/7/videos')), len(get('/api/games/7/videos', self.dev))), (0, 1))
        for kind in ('videos', 'images'):
            path = f'/api/tags/{tag_id}/{kind}'
            self.assertEqual((len(get(path)), len(get(path, self.dev))), (0, 1), path)
        self.assertEqual([(t['video_count'], t['image_count']) for t in get('/api/tags')], [(0, 0)])
        stats = get('/api/users/owner/profile')['stats']
        self.assertEqual((stats['videos'], stats['images']), (0, 0))

    def test_a_link_to_one_still_opens(self):
        self.mark('VideoInfo', video_id=self.video)
        self.mark('ImageInfo', image_id=self.image)
        visitor = self.app.test_client()
        self.assertTrue(visitor.get(f'/api/video/details/{self.video}').get_json()['info']['chat_only'])
        self.assertTrue(visitor.get(f'/api/image/details/{self.image}').get_json()['info']['chat_only'])

    def test_no_random_video_when_there_is_none_to_list(self):
        self.mark('VideoInfo', video_id=self.video)
        for path in ('/api/video/random', '/api/video/public/random'):
            self.assertEqual(self.client.get(path).status_code, 404, path)

    def test_an_administrator_finds_them_and_puts_them_in_the_library(self):
        self.mark('VideoInfo', video_id=self.video)
        self.mark('ImageInfo', image_id=self.image)
        for route, ids, one, kind in (('files', 'video_ids', self.video, 'videos'),
                                      ('image-files', 'image_ids', self.image, 'images')):
            self.assertEqual([f['chat_only'] for f in self.client.get(f'/api/admin/{route}').get_json()['files']], [True])
            path = f'/api/admin/{route}/bulk-set-chat-only'
            self.assertEqual(self.client.post(path, json={ids: [one]}).status_code, 400)
            r = self.client.post(path, json={ids: [one, 'none'], 'chat_only': False}).get_json()
            self.assertEqual((r['updated'], len(r['errors'])), ([one], 1))
            self.assertEqual(self.ids(kind, self.LISTS[kind][0]), [one])

    def test_an_administrator_has_a_list_of_them_alone(self):
        ids = lambda: [[x[f'{kind}_id'] for x in self.client.get('/api/admin/chat-only').get_json()[f'{kind}s']]
                       for kind in ('video', 'image')]
        self.assertEqual(ids(), [[], []])
        self.mark('VideoInfo', video_id=self.video)
        self.mark('ImageInfo', image_id=self.image)
        self.assertEqual(ids(), [[self.video], [self.image]])
        self.client.post('/api/media/delete', json={'items': [{'type': 'video', 'id': self.video}]})
        self.assertEqual(ids(), [[], [self.image]])

    def test_only_an_administrator_changes_many(self):
        self.add_user('sam', ['upload', 'edit_own'])
        for route in ('files', 'image-files'):
            r = self.as_user('sam').post(f'/api/admin/{route}/bulk-set-chat-only', json={})
            self.assertIn(r.status_code, (401, 403))

    def test_it_can_be_changed_with_the_other_details(self):
        self.mark('VideoInfo', video_id=self.video)
        self.mark('ImageInfo', image_id=self.image)
        self.client.put(f'/api/video/details/{self.video}', json={'chat_only': False})
        self.client.put(f'/api/image/details/{self.image}', json={'chat_only': False})
        self.assertFalse(self.info('VideoInfo', video_id=self.video)['chat_only'])
        self.assertFalse(self.info('ImageInfo', image_id=self.image)['chat_only'])


class UploadTest(ChatOnlyTestCase):
    def setUp(self):
        super().setUp()
        from fireshare.api import image, upload
        self.scan_video, self.scan_image = mock.Mock(), mock.Mock()
        self._patch(mock.patch.object(upload, '_launch_scan_video', self.scan_video))
        self._patch(mock.patch.object(image, '_launch_scan_image', self.scan_image))
        self.login()

    def send(self, path, name, content, **form):
        return self.client.post(path, data={'file': (io.BytesIO(content), name), **form}, content_type='multipart/form-data')

    def test_an_upload_says_so(self):
        for form, expected in (({}, False), ({'chat_only': '1'}, True), ({'chat_only': '0'}, False)):
            self.assertEqual(self.send('/api/upload', 'a.mp4', os.urandom(64), **form).status_code, 201)
            self.assertEqual(self.scan_video.call_args.kwargs['chat_only'], expected)
            self.assertEqual(self.send('/api/upload/image', 'a.png', os.urandom(64), **form).status_code, 201)
            self.assertEqual(self.scan_image.call_args.kwargs['chat_only'], expected)

    def test_uploading_one_again_to_the_library_puts_it_there(self):
        content, picture = os.urandom(200), os.urandom(200)
        video, image = self.add_video(content), self.add_image(picture)
        self.mark('VideoInfo', video_id=video)
        self.mark('ImageInfo', image_id=image)
        for form, still in (({'chat_only': '1'}, True), ({}, False)):
            self.assertEqual(self.send('/api/upload', 'b.mp4', content, **form).status_code, 409)
            self.assertEqual(self.send('/api/upload/image', 'b.png', picture, **form).status_code, 409)
            self.assertEqual(self.info('VideoInfo', video_id=video)['chat_only'], still)
            self.assertEqual(self.info('ImageInfo', image_id=image)['chat_only'], still)

    def test_a_room_upload_of_a_library_item_leaves_it_there(self):
        content = os.urandom(200)
        video = self.add_video(content)
        self.assertEqual(self.send('/api/upload', 'b.mp4', content, chat_only='1').status_code, 409)
        self.assertFalse(self.info('VideoInfo', video_id=video)['chat_only'])


class KnownFileTest(ChatOnlyTestCase):
    def setUp(self):
        super().setUp()
        self.video, self.image = self.add_video(os.urandom(200)), self.add_image(b'a picture')
        self.dev = self.device('owner')

    def known(self, kind, file_hash, device=None, status=200, **more):
        r = self.api('POST', '/api/app/known-file', device or self.dev, json={'kind': kind, 'hash': file_hash, **more})
        self.assertEqual(r.status_code, status, r.get_data(as_text=True))
        return r.get_json()['id'] if status == 200 else None

    def test_one_that_is_here_is_found_by_its_hash(self):
        from fireshare import db, video_hashes
        self.assertEqual(self.known('video', self.video, chat_only=True), self.video)
        self.assertEqual(self.known('image', self.image, chat_only=True), self.image)
        self.assertIsNone(self.known('image', self.video))
        self.assertIsNone(self.known('video', 'a' * 32))
        with self.app.app_context():
            video_hashes.remember('b' * 32, self.video)
            db.session.commit()
        self.assertEqual(self.known('video', 'b' * 32), self.video)
        for kind, bad in (('video', 'x'), ('video', None), ('video', ['a']), ('file', 'a' * 32), (['video'], 'a' * 32)):
            self.known(kind, bad, status=400)

    def test_one_whose_file_is_gone_is_sent_again_but_not_one_in_the_bucket(self):
        for kind, one, path in (('video', self.video, self.videos / 'clips/existing.mp4'), ('image', self.image, self.images / 'shots/one.png')):
            path.unlink()
            self.assertIsNone(self.known(kind, one), kind)
            self.add_remote_object(kind, one)
            self.assertEqual(self.known(kind, one), one)

    def test_a_private_one_is_not_named_to_who_cannot_see_it(self):
        self.set('VideoInfo', {'video_id': self.video}, private=True)
        self.set('ImageInfo', {'image_id': self.image}, private=True)
        self.add_user('sam', ['upload'])
        sam = self.device('sam')
        self.assertIsNone(self.known('video', self.video, sam))
        self.assertIsNone(self.known('image', self.image, sam))
        self.assertEqual(self.known('video', self.video), self.video)

    def test_only_who_may_upload_asks(self):
        self.add_user('ana')
        self.known('video', self.video, self.device('ana'), status=403)

    def test_one_from_a_room_joins_the_library_when_it_is_meant_to(self):
        self.mark('ImageInfo', image_id=self.image)
        self.known('image', self.image, chat_only=True)
        self.assertTrue(self.info('ImageInfo', image_id=self.image)['chat_only'])
        self.known('image', self.image)
        self.assertFalse(self.info('ImageInfo', image_id=self.image)['chat_only'])

    def test_an_image_sent_again_from_the_app_is_named(self):
        send = lambda device: self.api('POST', '/api/upload/image', device, data={'file': (io.BytesIO(b'a picture'), 'b.png')},
                                       content_type='multipart/form-data')
        r = send(self.dev)
        self.assertEqual((r.status_code, r.get_json()['error'], r.get_json()['image_id']), (409, 'duplicate', self.image))
        # The website gets the words it always got.
        self.login()
        r = self.client.post('/api/upload/image', data={'file': (io.BytesIO(b'a picture'), 'b.png')}, content_type='multipart/form-data')
        self.assertEqual((r.status_code, r.get_data(as_text=True)), (409, 'This image is already in the library.'))


class ScanTest(ChatOnlyTestCase):
    def scan(self, *args):
        from fireshare.cli import cli
        with mock.patch('fireshare.cli.create_app', return_value=self.app, create=True):
            result = self.app.test_cli_runner().invoke(cli, ['scan-image', *args])
        self.assertEqual(result.exit_code, 0, result.output)

    def picture(self, colour):
        from PIL import Image
        path = self.images / 'shots' / 'new.png'
        path.parent.mkdir(parents=True, exist_ok=True)
        Image.new('RGB', (8, 8), colour).save(path)
        return path

    def test_a_scanned_image_keeps_the_mark(self):
        from fireshare import util
        path = self.picture('red')
        self.scan('--path=shots/new.png', '--chat-only')
        self.assertTrue(self.info('ImageInfo', image_id=util.image_id(path))['chat_only'])

    def test_one_a_scheduled_scan_found_first_is_marked_and_an_older_one_is_not(self):
        from fireshare import util
        path = self.picture('blue')
        self.scan('--path=shots/new.png')
        image_id = util.image_id(path)
        self.scan('--path=shots/new.png', '--chat-only')
        self.assertTrue(self.info('ImageInfo', image_id=image_id)['chat_only'])
        self.set('ImageInfo', {'image_id': image_id}, chat_only=False)
        os.utime(path, (1, 1))  # another copy of it, saved at another time
        self.scan('--path=shots/new.png', '--chat-only')
        self.assertFalse(self.info('ImageInfo', image_id=image_id)['chat_only'])

    def private(self, path):
        from fireshare import models, util
        with self.app.app_context():
            return models.ImageInfo.query.filter_by(image_id=util.image_id(path)).one().private

    def test_a_scanned_image_is_as_private_as_was_asked(self):
        for colour, said, private in (('red', [], True), ('green', ['--public'], False), ('blue', ['--private'], True)):
            path = self.picture(colour)
            self.scan('--path=shots/new.png', *said)
            self.assertIs(self.private(path), private, colour)

    def test_one_a_scheduled_scan_found_first_is_as_private_as_was_asked(self):
        path = self.picture('blue')
        self.scan('--path=shots/new.png')
        self.assertTrue(self.private(path))
        self.scan('--path=shots/new.png', '--public')
        self.assertFalse(self.private(path))
        self.scan('--path=shots/new.png')
        self.assertFalse(self.private(path))
        os.utime(path, (1, 1))  # another copy of it, saved at another time
        self.scan('--path=shots/new.png', '--private')
        self.assertFalse(self.private(path))


class WebhookTest(ChatOnlyTestCase):
    def test_one_is_announced_once_it_is_in_the_library(self):
        from fireshare import cli
        posted = []
        self._patch(mock.patch.object(cli, '_post_new_video_webhooks', lambda video_id, config, domain: posted.append(video_id)))
        path = self.data / 'config.json'
        config = json.loads(path.read_text())
        config['integrations'].update(discord_webhook_url='https://discord.com/api/webhooks/1/x', webhook_announce_private=True)
        path.write_text(json.dumps(config))
        video = self.add_video(os.urandom(200))
        self.mark('VideoInfo', video_id=video)
        with self.app.app_context():
            cli._notify_new_video(video, config)
            self.assertEqual(posted, [])
        self.set('VideoInfo', {'video_id': video}, chat_only=False)
        with self.app.app_context():
            cli._post_pending_webhooks()
        self.assertEqual(posted, [video])
