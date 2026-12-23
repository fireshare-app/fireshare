"""Tests for the share pages' Open Graph tags, which Discord and other apps read to
preview a link: their links are absolute, and the video they point to is one an
embed can play.

Run from app/server, with the server's requirements installed:

    python -m unittest discover -s tests
"""
import json
import re
import unittest
from unittest import mock

from apptest import AppTestCase


def _meta(html, prop):
    found = re.search(rf'<meta property="{re.escape(prop)}" content="([^"]*)"', html)
    return found.group(1) if found else None


class ShareMetadataTest(AppTestCase):
    def page(self, path, **headers):
        response = self.client.get(path, headers=headers)
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        return response.get_data(as_text=True)

    def set_info(self, video_id, **values):
        from fireshare import db
        from fireshare.models import VideoInfo
        with self.app.app_context():
            vi = VideoInfo.query.filter_by(video_id=video_id).one()
            for key, value in values.items():
                setattr(vi, key, value)
            db.session.commit()

    def test_links_are_absolute_without_a_domain(self):
        video_id = self.add_video(b'clip')
        html = self.page(f'/w/{video_id}', Host='clips.example.com', **{'X-Forwarded-Proto': 'https'})
        self.assertEqual(_meta(html, 'og:url'), f'https://clips.example.com/w/{video_id}')
        self.assertEqual(_meta(html, 'og:video'), f'https://clips.example.com/_content/video/{video_id}.mp4')
        self.assertTrue(_meta(html, 'og:image').startswith('https://clips.example.com/_content/derived/'))
        self.assertEqual(_meta(html, 'og:video:type'), 'video/mp4')

    def test_the_domain_wins(self):
        video_id = self.add_video(b'clip')
        self.app.config['DOMAIN'] = 'v.example.com'
        html = self.page(f'/w/{video_id}', Host='10.0.0.5:8080')
        self.assertEqual(_meta(html, 'og:url'), f'https://v.example.com/w/{video_id}')

    def test_an_hevc_original_is_embedded_from_its_transcode(self):
        video_id = self.add_video(b'clip')
        self.set_info(video_id, width=2560, height=1440, has_720p=True, has_1080p=True,
                      info=json.dumps([{'codec_type': 'video', 'codec_name': 'hevc', 'r_frame_rate': '60/1'}]))
        html = self.page(f'/w/{video_id}')
        self.assertTrue(_meta(html, 'og:video').endswith(f'/_content/derived/{video_id}/{video_id}-1080p.mp4'))
        self.assertEqual((_meta(html, 'og:video:width'), _meta(html, 'og:video:height')), ('1920', '1080'))

    def test_an_hevc_original_with_no_transcode_keeps_the_original(self):
        video_id = self.add_video(b'clip')
        self.set_info(video_id, info=json.dumps([{'codec_type': 'video', 'codec_name': 'hevc', 'r_frame_rate': '60/1'}]))
        self.assertTrue(_meta(self.page(f'/w/{video_id}'), 'og:video').endswith(f'/_content/video/{video_id}.mp4'))

    def test_a_quicktime_original_says_so(self):
        video_id = self.add_video(b'clip', path='clips/a.mov')
        self.assertEqual(_meta(self.page(f'/w/{video_id}'), 'og:video:type'), 'video/quicktime')

    def test_a_password_protected_video_shows_no_video(self):
        video_id = self.add_video(b'clip')
        self.set_info(video_id, password_hash='x')
        self.assertIsNone(_meta(self.page(f'/w/{video_id}'), 'og:video'))

    def test_image_links_are_absolute(self):
        from fireshare import db
        from fireshare.models import Image, ImageInfo
        with self.app.app_context():
            db.session.add(Image(image_id='i1', extension='.png', path='a.png', available=True))
            db.session.add(ImageInfo(image_id='i1', title='shot'))
            db.session.commit()
        html = self.page('/i/i1', Host='clips.example.com')
        self.assertEqual(_meta(html, 'og:image'), 'http://clips.example.com/_content/derived/i1/thumbnail.webp')

    def test_the_site_name_is_fireshare(self):
        self.assertEqual(_meta(self.page(f"/w/{self.add_video(b'clip')}"), 'og:site_name'), 'Fireshare')


class SiteNameTest(ShareMetadataTest):
    env = {'SHARE_SITE_NAME': '  Hosted on "Clips" & Co\n '}
    NAME = 'Hosted on &#34;Clips&#34; &amp; Co'

    def test_the_site_name_is_fireshare(self):
        from fireshare import db
        from fireshare.models import Image, ImageInfo
        with self.app.app_context():
            db.session.add(Image(image_id='i1', extension='.png', path='a.png', available=True))
            db.session.add(ImageInfo(image_id='i1', title='shot'))
            db.session.commit()
        for path in (f"/w/{self.add_video(b'clip')}", '/i/i1', '/u/owner'):
            with self.subTest(path):
                self.assertEqual(_meta(self.page(path), 'og:site_name'), self.NAME)
        self.assertEqual(self.client.get('/api/config').get_json()['share_site_name'], 'Hosted on "Clips" & Co')


if __name__ == '__main__':
    unittest.main()
