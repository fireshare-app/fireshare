"""Tests for the upload routes: where each puts a file, what it turns away, and the
folder lists the upload forms offer.

Run from app/server, with the server's requirements installed:

    python -m unittest discover -s tests
"""
import io
import json
import os
from unittest import mock

from apptest import AppTestCase


class _UploadTest(AppTestCase):
    def setUp(self):
        super().setUp()
        from fireshare.api import image, upload, upload_tokens
        self.scan_video = mock.Mock()
        self.scan_image = mock.Mock()
        self._patch(mock.patch.object(upload, '_launch_scan_video', self.scan_video))
        self._patch(mock.patch.object(upload_tokens, '_launch_scan_video', self.scan_video))
        self._patch(mock.patch.object(image, '_launch_scan_image', self.scan_image))
        self._patch(mock.patch.object(upload_tokens, '_launch_scan_image', self.scan_image))

    def set_app_config(self, **values):
        path = self.data / 'config.json'
        config = json.loads(path.read_text())
        config['app_config'].update(values)
        path.write_text(json.dumps(config))

    def break_config(self):
        (self.data / 'config.json').write_text('{not json')

    def send_whole(self, route, filename='clip.mp4', **form):
        data = {'file': (io.BytesIO(os.urandom(64)), filename), **form}
        return self.client.post(route, data=data, content_type='multipart/form-data')

    def send_chunked(self, route, filename='clip.mp4', name_in_form=True, check_sum='abc123', **form):
        content = os.urandom(64)
        data = {
            'chunkPart': '1',
            'totalChunks': '1',
            'checkSum': check_sum,
            'fileSize': str(len(content)),
            'blob': (io.BytesIO(content), 'blob' if name_in_form else filename),
            **form,
        }
        if name_in_form:
            data['fileName'] = filename
        return self.client.post(route, data=data, content_type='multipart/form-data')

    def assertCreated(self, response):
        self.assertEqual(response.status_code, 201, response.get_data(as_text=True))


class MemberVideoUploadTest(_UploadTest):
    def setUp(self):
        super().setUp()
        self.login()

    def test_a_whole_upload_goes_to_the_upload_folder(self):
        self.assertCreated(self.send_whole('/api/upload'))
        self.assertTrue((self.videos / 'uploads' / 'clip.mp4').is_file())
        self.scan_video.assert_called_once()

    def test_a_chunked_upload_goes_to_the_upload_folder(self):
        self.assertCreated(self.send_chunked('/api/uploadChunked', filename='parts.mp4'))
        self.assertTrue((self.videos / 'uploads' / 'parts.mp4').is_file())
        self.scan_video.assert_called_once()

    def test_an_mkv_is_refused_with_how_to_fix_it(self):
        for response in (self.send_whole('/api/upload', filename='clip.mkv'),
                         self.send_chunked('/api/uploadChunked', filename='parts.mkv')):
            self.assertEqual(response.status_code, 400)
            self.assertIn('Remux it to MP4', response.get_data(as_text=True))
        self.scan_video.assert_not_called()

    def test_another_unsupported_type_names_the_supported_ones(self):
        response = self.send_whole('/api/upload', filename='clip.avi')
        self.assertEqual(response.status_code, 400)
        self.assertIn('AVI files aren', response.get_data(as_text=True))
        self.assertIn('MP4, M4V, MOV, WEBM', response.get_data(as_text=True))

    def test_a_chosen_folder_is_used(self):
        self.assertCreated(self.send_whole('/api/upload', folder='Halo'))
        self.assertCreated(self.send_chunked('/api/uploadChunked', filename='b.mp4', folder='Halo'))
        self.assertTrue((self.videos / 'Halo' / 'clip.mp4').is_file())
        self.assertTrue((self.videos / 'Halo' / 'b.mp4').is_file())

    def test_the_scan_is_told_the_collection(self):
        from fireshare import db
        from fireshare.models import Collection
        with self.app.app_context():
            collection = Collection(title='Best of', uuid='c0ffee00c0ffee00c0ffee00c0ffee00')
            db.session.add(collection)
            db.session.commit()
            collection_id = collection.id
        uuid = 'c0ffee00c0ffee00c0ffee00c0ffee00'
        self.assertCreated(self.send_whole('/api/upload', collection=uuid))
        self.assertCreated(self.send_chunked('/api/uploadChunked', filename='b.mp4', collection=uuid))
        self.assertEqual(self.scan_video.call_count, 2)
        for call in self.scan_video.call_args_list:
            self.assertEqual(call.kwargs['collection_id'], collection_id)

    def test_an_unknown_collection_is_refused_before_the_file_is_kept(self):
        self.assertEqual(self.send_whole('/api/upload', collection='nope').status_code, 404)
        self.assertEqual(self.send_chunked('/api/uploadChunked', collection='nope').status_code, 404)
        self.assertFalse((self.videos / 'uploads').exists())

    def test_unsupported_and_nameless_files_are_refused(self):
        self.assertEqual(self.send_whole('/api/upload', filename='notes.txt').status_code, 400)
        self.assertEqual(self.send_chunked('/api/uploadChunked', filename='notes.txt').status_code, 400)
        self.assertEqual(self.send_chunked('/api/uploadChunked', filename='').status_code, 400)
        self.scan_video.assert_not_called()

    def test_a_chunked_upload_needs_its_fields(self):
        self.assertEqual(self.send_chunked('/api/uploadChunked', check_sum='!!!').status_code, 400)
        response = self.client.post('/api/uploadChunked', data={'chunkPart': '1'},
                                    content_type='multipart/form-data')
        self.assertEqual(response.status_code, 400)

    def test_a_damaged_config_is_an_error(self):
        self.break_config()
        self.assertEqual(self.send_whole('/api/upload').status_code, 500)
        self.assertEqual(self.send_chunked('/api/uploadChunked').status_code, 500)

    def test_a_visitor_cannot_use_them(self):
        self.client.post('/api/logout')
        self.assertEqual(self.send_whole('/api/upload').status_code, 401)
        self.assertEqual(self.send_chunked('/api/uploadChunked').status_code, 401)


class PublicVideoUploadTest(_UploadTest):
    def test_a_whole_upload_goes_to_the_public_folder(self):
        self.assertCreated(self.send_whole('/api/upload/public'))
        self.assertTrue((self.videos / 'public uploads' / 'clip.mp4').is_file())

    def test_a_chunked_upload_is_named_by_its_blob(self):
        self.assertCreated(self.send_chunked('/api/uploadChunked/public', filename='mine.mp4', name_in_form=False))
        self.assertTrue((self.videos / 'public uploads' / 'mine.mp4').is_file())

    def test_a_chunked_blob_without_a_name_is_refused(self):
        response = self.send_chunked('/api/uploadChunked/public', filename='blob', name_in_form=False)
        self.assertEqual(response.status_code, 400)

    def test_the_folder_choice_follows_the_setting(self):
        self.assertCreated(self.send_whole('/api/upload/public', folder='Halo'))
        self.assertTrue((self.videos / 'Halo' / 'clip.mp4').is_file())
        self.set_app_config(allow_public_folder_selection=False)
        self.assertCreated(self.send_chunked('/api/uploadChunked/public', filename='b.mp4',
                                             name_in_form=False, folder='Halo'))
        self.assertTrue((self.videos / 'public uploads' / 'b.mp4').is_file())

    def test_they_are_refused_when_public_uploads_are_off(self):
        self.set_app_config(allow_public_upload=False)
        self.assertEqual(self.send_whole('/api/upload/public').status_code, 401)
        self.assertEqual(self.send_chunked('/api/uploadChunked/public', name_in_form=False).status_code, 401)
        self.scan_video.assert_not_called()

    def test_a_damaged_config_is_refused(self):
        # Read once while it was whole. Before that the website is closed to visitors altogether.
        self.client.get('/api/config')
        self.break_config()
        self.assertEqual(self.send_whole('/api/upload/public').status_code, 400)
        self.assertEqual(self.send_chunked('/api/uploadChunked/public', name_in_form=False).status_code, 400)


class ImageUploadTest(_UploadTest):
    def send_images(self, route, *names, **form):
        files = [(io.BytesIO(os.urandom(32)), name) for name in names]
        return self.client.post(route, data={'file': files, **form}, content_type='multipart/form-data')

    def test_a_member_upload_goes_to_the_upload_folder_with_its_title(self):
        self.login()
        self.assertCreated(self.send_images('/api/upload/image', 'shot.png', title='  Ace  '))
        self.assertTrue((self.images / 'uploads' / 'shot.png').is_file())
        self.assertEqual(self.scan_image.call_args.kwargs['title'], 'Ace')

    def test_a_title_is_given_only_to_a_single_image(self):
        self.login()
        self.assertCreated(self.send_images('/api/upload/image', 'a.png', 'b.jpg', title='Ace', folder='Halo'))
        self.assertEqual(sorted(p.name for p in (self.images / 'Halo').iterdir()), ['a.png', 'b.jpg'])
        self.assertEqual([c.kwargs['title'] for c in self.scan_image.call_args_list], [None, None])

    def test_unsupported_files_are_skipped(self):
        self.login()
        self.assertCreated(self.send_images('/api/upload/image', 'a.png', 'notes.txt'))
        self.assertEqual(self.scan_image.call_count, 1)
        self.assertEqual(self.send_images('/api/upload/image', 'notes.txt').status_code, 400)

    def test_tags_and_game_are_passed_to_the_scan(self):
        self.login()
        self.assertCreated(self.send_images('/api/upload/image', 'a.png', tag_ids='3, x,7', game_id='12'))
        kwargs = self.scan_image.call_args.kwargs
        self.assertEqual(kwargs['tag_ids'], [3, 7])
        self.assertEqual(kwargs['game_id'], 12)

    def test_a_public_upload_goes_to_the_public_folder_without_a_title(self):
        self.assertCreated(self.send_images('/api/upload/image/public', 'shot.png', title='Ace'))
        self.assertTrue((self.images / 'public uploads' / 'shot.png').is_file())
        kwargs = self.scan_image.call_args.kwargs
        self.assertIsNone(kwargs.get('title'))
        self.assertIsNone(kwargs['uploaded_by'])

    def test_a_public_upload_follows_the_settings(self):
        self.set_app_config(allow_public_folder_selection=False)
        self.assertCreated(self.send_images('/api/upload/image/public', 'shot.png', folder='Halo'))
        self.assertTrue((self.images / 'public uploads' / 'shot.png').is_file())
        self.set_app_config(allow_public_upload=False)
        self.assertEqual(self.send_images('/api/upload/image/public', 'b.png').status_code, 401)

    def test_a_damaged_config_is_an_error(self):
        self.login()
        self.break_config()
        self.assertEqual(self.send_images('/api/upload/image', 'a.png').status_code, 500)
        self.assertEqual(self.send_images('/api/upload/image/public', 'a.png').status_code, 500)


class ImageUploadWithoutImagesTest(_UploadTest):
    env = {'IMAGE_DIRECTORY': ''}

    def test_they_answer_that_images_are_not_set_up(self):
        self.login()
        for route in ('/api/upload/image', '/api/upload/image/public'):
            with self.subTest(route=route):
                response = self.client.post(route, data={'file': (io.BytesIO(b'x'), 'a.png')},
                                            content_type='multipart/form-data')
                self.assertEqual(response.status_code, 503)


class UploadFolderListTest(_UploadTest):
    def setUp(self):
        super().setUp()
        for root in (self.videos, self.images):
            (root / 'Zelda').mkdir(parents=True)
            (root / 'Apex').mkdir()

    def folders(self, route):
        response = self.client.get(route)
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        return response.get_json()

    def test_a_member_is_offered_the_folders_and_the_default(self):
        self.login()
        for route in ('/api/upload-folders', '/api/upload/image/folders'):
            with self.subTest(route=route):
                self.assertEqual(self.folders(route),
                                 {'folders': ['Apex', 'Zelda', 'uploads'], 'default_folder': 'uploads'})

    def test_a_visitor_is_offered_the_public_default(self):
        for route in ('/api/upload-folders/public', '/api/upload/image-folders/public'):
            with self.subTest(route=route):
                self.assertEqual(self.folders(route),
                                 {'folders': ['Apex', 'Zelda', 'public uploads'], 'default_folder': 'public uploads'})

    def test_a_default_already_on_disk_is_listed_once(self):
        (self.videos / 'uploads').mkdir()
        self.login()
        self.assertEqual(self.folders('/api/upload-folders')['folders'], ['Apex', 'Zelda', 'uploads'])

    def test_the_public_lists_are_closed_when_choosing_is_off(self):
        self.set_app_config(allow_public_folder_selection=False)
        for route in ('/api/upload-folders/public', '/api/upload/image-folders/public'):
            with self.subTest(route=route):
                self.assertEqual(self.client.get(route).status_code, 403)

    def test_a_damaged_config_still_lists_the_folders(self):
        self.login()
        self.break_config()
        self.assertEqual(self.folders('/api/upload-folders'), {'folders': ['Apex', 'Zelda'], 'default_folder': None})
        self.assertEqual(self.folders('/api/upload/image/folders'), {'folders': ['Apex', 'Zelda'], 'default_folder': None})
        self.assertEqual(self.folders('/api/upload-folders/public'), {'folders': [], 'default_folder': None})


class TokenUploadTest(_UploadTest):
    def setUp(self):
        super().setUp()
        self.login()
        response = self.client.post('/api/account/upload-tokens', json={'name': 'OBS'})
        self.assertEqual(response.status_code, 201, response.get_data(as_text=True))
        self.headers = {'Authorization': f"Bearer {response.get_json()['token']['secret']}"}
        self.client.post('/api/logout')

    def send(self, filename, **form):
        data = {'file': (io.BytesIO(os.urandom(64)), filename), **form}
        return self.client.post('/api/upload/token', data=data, headers=self.headers,
                                content_type='multipart/form-data')

    def test_media_goes_to_the_upload_folder_or_the_one_chosen(self):
        self.assertCreated(self.send('clip.mp4'))
        self.assertCreated(self.send('shot.png', folder='Halo'))
        self.assertTrue((self.videos / 'uploads' / 'clip.mp4').is_file())
        self.assertTrue((self.images / 'Halo' / 'shot.png').is_file())

    def test_the_options_offer_the_default_folder(self):
        (self.videos / 'Zelda').mkdir(parents=True)
        response = self.client.get('/api/upload/token/options', headers=self.headers)
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        body = response.get_json()
        self.assertEqual(body['default_folder'], 'uploads')
        self.assertEqual(body['folders']['video'], ['Zelda', 'uploads'])
        self.assertEqual(body['folders']['image'], ['uploads'])


if __name__ == '__main__':
    import unittest
    unittest.main()
