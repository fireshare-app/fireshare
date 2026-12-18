"""Tests for keeping each video and image listed once: the merge tool for entries
listed twice, the scan that gives way to another listing the same file, and image
uploads already in the library.

Run from app/server, with the server's requirements installed:

    python -m unittest discover -s tests
"""
import io
import unittest
from unittest import mock

from apptest import AppTestCase


class MergeDuplicateEntriesTest(AppTestCase):
    def add_rows(self, model, info_model, id_attr, media_id, count, path='a.mp4', available=True, title='t'):
        from fireshare import db
        with self.app.app_context():
            ids = []
            for n in range(count):
                row = model(**{id_attr: media_id}, extension='.mp4', path=path, available=available)
                db.session.add(row)
                db.session.add(info_model(**{id_attr: media_id}, title=f'{title}{n}'))
                db.session.commit()
                ids.append(row.id)
            return ids

    def test_each_is_kept_once_with_its_first_details(self):
        from fireshare.models import Image, ImageInfo, Video, VideoInfo, VideoTagLink, CustomTag
        from fireshare import db
        self.add_rows(Video, VideoInfo, 'video_id', 'v1', 3)
        self.add_rows(Image, ImageInfo, 'image_id', 'i1', 2)
        self.add_rows(Video, VideoInfo, 'video_id', 'v2', 1)
        with self.app.app_context():
            db.session.add(CustomTag(id=1, name='tag'))
            db.session.add(VideoTagLink(video_id='v1', tag_id=1))
            db.session.commit()
        self.login()
        response = self.client.post('/api/manual/merge-duplicates')
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        self.assertEqual(response.get_json(), {'videos': 1, 'images': 1})
        with self.app.app_context():
            self.assertEqual(Video.query.filter_by(video_id='v1').count(), 1)
            self.assertEqual(VideoInfo.query.filter_by(video_id='v1').one().title, 't0')
            self.assertEqual(Image.query.filter_by(image_id='i1').count(), 1)
            self.assertEqual(ImageInfo.query.filter_by(image_id='i1').count(), 1)
            self.assertEqual(Video.query.filter_by(video_id='v2').count(), 1)
            self.assertEqual(VideoTagLink.query.filter_by(video_id='v1').count(), 1)

    def test_the_entry_whose_file_is_there_is_kept(self):
        from fireshare import db
        from fireshare.models import Video, VideoInfo
        missing = self.add_rows(Video, VideoInfo, 'video_id', 'v1', 1, path='gone.mp4', available=False)
        present = self.add_rows(Video, VideoInfo, 'video_id', 'v1', 1, path='here.mp4')
        self.login()
        self.client.post('/api/manual/merge-duplicates')
        with self.app.app_context():
            self.assertEqual([v.id for v in Video.query.filter_by(video_id='v1')], present)
            self.assertIsNone(db.session.get(Video, missing[0]))

    def test_nothing_to_merge(self):
        self.login()
        self.assertEqual(self.client.post('/api/manual/merge-duplicates').get_json(), {'videos': 0, 'images': 0})

    def test_only_library_managers_merge(self):
        self.assertIn(self.client.post('/api/manual/merge-duplicates').status_code, (401, 403))


class LostInsertRaceTest(AppTestCase):
    def test_the_second_row_gives_way(self):
        from fireshare import cli, db
        from fireshare.models import Video
        with self.app.app_context():
            first = Video(video_id='v1', extension='.mp4', path='a.mp4', available=True)
            second = Video(video_id='v1', extension='.mp4', path='a.mp4', available=True)
            db.session.add_all([first, second])
            db.session.commit()
            self.assertFalse(cli._lost_insert_race(Video, 'video_id', first))
            self.assertTrue(cli._lost_insert_race(Video, 'video_id', second))


class DuplicateImageUploadTest(AppTestCase):
    def setUp(self):
        super().setUp()
        from fireshare.api import image
        self.scan_image = mock.Mock()
        self._patch(mock.patch.object(image, '_launch_scan_image', self.scan_image))
        self.login()

    def add_image(self, content, path='shots/existing.png'):
        from fireshare import db, util
        from fireshare.models import Image, ImageInfo
        file_path = self.images / path
        file_path.parent.mkdir(parents=True, exist_ok=True)
        file_path.write_bytes(content)
        image_id = util.image_id(file_path)
        with self.app.app_context():
            db.session.add(Image(image_id=image_id, extension='.png', path=path, available=True))
            db.session.add(ImageInfo(image_id=image_id, title='existing'))
            db.session.commit()
        return image_id

    def upload(self, *files):
        data = {'file': [(io.BytesIO(content), name) for name, content in files]}
        return self.client.post('/api/upload/image', data=data, content_type='multipart/form-data')

    def test_an_image_already_in_the_library_is_turned_away(self):
        self.add_image(b'same bytes')
        response = self.upload(('copy.png', b'same bytes'))
        self.assertEqual(response.status_code, 409, response.get_data(as_text=True))
        self.assertIn('already in the library', response.get_data(as_text=True))
        self.scan_image.assert_not_called()
        self.assertEqual([p.name for p in self.images.rglob('*.png')], ['existing.png'])

    def test_the_new_ones_of_a_batch_are_kept(self):
        self.add_image(b'same bytes')
        response = self.upload(('copy.png', b'same bytes'), ('new.png', b'other bytes'))
        self.assertEqual(response.status_code, 201, response.get_data(as_text=True))
        self.assertEqual(self.scan_image.call_count, 1)

    def test_an_image_whose_file_is_gone_can_be_uploaded_again(self):
        image_id = self.add_image(b'same bytes')
        (self.images / 'shots' / 'existing.png').unlink()
        response = self.upload(('restore.png', b'same bytes'))
        self.assertEqual(response.status_code, 201, response.get_data(as_text=True))
        self.assertTrue(image_id)


if __name__ == '__main__':
    unittest.main()
