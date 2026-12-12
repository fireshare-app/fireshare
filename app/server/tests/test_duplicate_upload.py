"""Tests that a duplicate upload's answer names the video it duplicates only to
someone who may see that video.

Run from app/server, with the server's requirements installed:

    python -m unittest discover -s tests
"""
import io
import os
from unittest import mock

from apptest import AppTestCase


class DuplicateUploadTest(AppTestCase):
    def setUp(self):
        super().setUp()
        from fireshare.api import upload
        self._patch(mock.patch.object(upload, '_launch_scan_video'))
        self.content = os.urandom(256)

    def upload(self, route='/api/upload/public'):
        response = self.client.post(route, data={'file': (io.BytesIO(self.content), 'copy.mp4')},
                                    content_type='multipart/form-data')
        self.assertEqual(response.status_code, 409, response.get_data(as_text=True))
        body = response.get_json()
        self.assertEqual(body['error'], 'duplicate')
        return body

    def test_a_private_video_is_not_named_to_an_anonymous_uploader(self):
        self.add_video(self.content, private=True)
        body = self.upload()
        for key in ('video_id', 'title', 'url'):
            self.assertNotIn(key, body)
        self.assertFalse((self.videos / 'public uploads' / 'copy.mp4').exists())

    def test_a_public_video_is_named(self):
        video_id = self.add_video(self.content, private=False)
        body = self.upload()
        self.assertEqual(body['video_id'], video_id)
        self.assertEqual(body['url'], f'/w/{video_id}')
        self.assertEqual(body['title'], 'Existing title')

    def test_a_private_video_is_named_to_an_admin(self):
        video_id = self.add_video(self.content, private=True)
        self.login()
        self.assertEqual(self.upload('/api/upload')['video_id'], video_id)
