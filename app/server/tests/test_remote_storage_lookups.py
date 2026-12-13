"""Tests for the S3 tier's bookkeeping: what is in the bucket stays known while
S3_BUCKET is unset, transcode runs don't fetch more than the disk holds, and
browser links to the bucket last only as long as they're needed.

Run from app/server, with the server's requirements installed:

    python -m unittest discover -s tests
"""
import os
from unittest import mock

from click.testing import CliRunner

from apptest import AppTestCase

GIB = 1024 ** 3


class _OffloadedTestCase(AppTestCase):
    """Videos offloaded to the bucket, on a server whose S3 settings are gone."""

    env = {'S3_BUCKET': ''}

    def offloaded_video(self, path='clips/a.mp4', size=1024):
        video_id = self.add_video(os.urandom(64), path=path)
        (self.videos / path).unlink()
        self.add_remote_object('video', video_id, size=size)
        return video_id

    def video(self, video_id):
        from fireshare.models import Video
        return Video.query.filter_by(video_id=video_id).one()


class BucketUnsetTest(_OffloadedTestCase):
    def test_the_lookups_still_see_the_bucket(self):
        from fireshare import remote_storage
        video_id = self.offloaded_video()
        with self.app.app_context():
            self.assertFalse(remote_storage.enabled())
            self.assertEqual(remote_storage.remote_original_ids('video'), {video_id})
            self.assertTrue(remote_storage.has_original('video', video_id))
            self.assertEqual(set(remote_storage.rows_for('video', video_id)), {'original'})
            self.assertEqual(remote_storage.remote_names_by_id('video'), {video_id: {'original'}})

    def test_a_reset_that_would_lose_them_is_still_refused(self):
        from fireshare.models import Video
        self.offloaded_video()
        self.login()
        response = self.client.post('/api/admin/reset-database', json={'options': {'videos': True}})
        self.assertEqual(response.status_code, 409, response.get_data(as_text=True))
        with self.app.app_context():
            self.assertEqual(Video.query.count(), 1)

    def test_a_scan_keeps_them_available_and_brings_back_hidden_ones(self):
        from fireshare import db
        from fireshare.cli import cli
        from fireshare.models import Video
        kept = self.offloaded_video('clips/kept.mp4')
        hidden = self.offloaded_video('clips/hidden.mp4')
        with self.app.app_context():
            Video.query.filter_by(video_id=hidden).update({'available': False})
            db.session.commit()
        result = CliRunner().invoke(cli, ['scan-videos'], catch_exceptions=False)
        self.assertEqual(result.exit_code, 0, result.output)
        with self.app.app_context():
            self.assertTrue(self.video(kept).available)
            self.assertTrue(self.video(hidden).available)

    def test_fetching_a_source_back_fails_rather_than_pretending(self):
        from fireshare import remote_storage
        video_id = self.offloaded_video()
        with self.app.app_context():
            self.assertFalse(remote_storage.ensure_local_video(self.video(video_id)))


class RoomToFetchTest(_OffloadedTestCase):
    def free(self, gib):
        from fireshare import remote_storage
        return mock.patch.object(remote_storage.shutil, 'disk_usage', return_value=mock.Mock(free=gib * GIB))

    def test_fetches_only_while_the_reserve_stays_free(self):
        from fireshare import remote_storage
        video_id = self.offloaded_video(size=10 * GIB)
        with self.app.app_context():
            video = self.video(video_id)
            with self.free(14):
                self.assertFalse(remote_storage.room_to_fetch(video))
            with self.free(16):
                self.assertTrue(remote_storage.room_to_fetch(video))

    def test_nothing_to_fetch_always_fits(self):
        from fireshare import remote_storage
        video_id = self.add_video(os.urandom(64))
        self.add_remote_object('video', video_id, size=10 * GIB)  # and still on disk
        with self.app.app_context(), self.free(0):
            self.assertTrue(remote_storage.room_to_fetch(self.video(video_id)))


class LinkLifetimeTest(AppTestCase):
    env = {'S3_BUCKET': 'bucket'}

    def setUp(self):
        super().setUp()
        from fireshare import remote_storage
        self.s3 = mock.Mock()
        self.s3.generate_presigned_url.return_value = 'https://bucket.example/object'
        self._patch(mock.patch.object(remote_storage, '_client', return_value=self.s3))

    def link_seconds(self, duration):
        from fireshare import remote_storage
        from fireshare.models import Video
        video_id = self.add_video(os.urandom(64), path=f'clips/{duration}.mp4', duration=duration)
        (self.videos / 'clips' / f'{duration}.mp4').unlink()
        self.add_remote_object('video', video_id)
        with self.app.app_context():
            response = remote_storage.video_redirect(Video.query.filter_by(video_id=video_id).one(), None)
        self.assertEqual(response.status_code, 302)
        return self.s3.generate_presigned_url.call_args.kwargs['ExpiresIn']

    def test_a_clip_link_lasts_an_hour(self):
        self.assertEqual(self.link_seconds(30), 3600)

    def test_a_long_video_link_lasts_twice_its_length(self):
        self.assertEqual(self.link_seconds(2 * 3600), 4 * 3600 + 15 * 60)

    def test_s3_url_ttl_caps_every_link(self):
        self.assertEqual(self.link_seconds(5 * 3600), 21600)
        self.app.config['S3_URL_TTL'] = 600
        self.assertEqual(self.link_seconds(30.5), 600)

    def test_an_image_link_lasts_a_quarter_hour(self):
        from fireshare import remote_storage
        with self.app.app_context():
            remote_storage.presigned_url('image/x/original', ttl=remote_storage.IMAGE_URL_TTL)
        self.assertEqual(self.s3.generate_presigned_url.call_args.kwargs['ExpiresIn'], 15 * 60)
