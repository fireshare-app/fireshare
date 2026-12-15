"""Tests for moving files to the S3 bucket from a list rather than on a clock:
what goes on the list, what a run moves, when the web app's timer runs one, and
the tidy-up a deletion asks for.

Run from app/server, with the server's requirements installed:

    python -m unittest discover -s tests
"""
import os
import shutil
import tempfile
import threading
import time
from pathlib import Path
from unittest import mock

from apptest import AppTestCase

DELAY = 10 * 60


class _ListTestCase(AppTestCase):
    """A server with a bucket that tests stand in for: uploads copy into a folder."""

    env = {'S3_BUCKET': 'bucket'}

    def setUp(self):
        super().setUp()
        from fireshare import remote_storage
        self.rs = remote_storage
        self.bucket = Path(tempfile.mkdtemp(prefix='bucket-', dir=self.tmp))
        self._patch(mock.patch.object(remote_storage, 'check_bucket', lambda app: True))
        self._patch(mock.patch.object(remote_storage, 'upload',
                                      lambda path, key: shutil.copyfile(path, self.bucket / key.replace('/', '_'))))
        self.app.config['S3_OFFLOAD_DELAY_MINUTES'] = DELAY // 60

    def queue_dir(self):
        return self.data / 'offload-queue'

    def listed(self):
        return sorted(os.listdir(self.queue_dir())) if self.queue_dir().exists() else []

    def age(self, path, seconds):
        """Make a file look `seconds` old."""
        when = time.time() - seconds
        os.utime(path, (when, when))

    def processed_video(self, content, path='clips/a.mp4'):
        """A probed video with its poster, on local disk."""
        from fireshare import db
        from fireshare.models import VideoInfo
        video_id = self.add_video(content, path=path)
        with self.app.app_context():
            vi = VideoInfo.query.filter_by(video_id=video_id).one()
            vi.info = '{}'
            db.session.commit()
        derived = Path(self.app.config['PATHS']['processed']) / 'derived' / video_id
        derived.mkdir(parents=True, exist_ok=True)
        (derived / 'poster.jpg').write_bytes(b'poster')
        return video_id

    def make_old(self, video_id, path='clips/a.mp4'):
        """Its files, and its place on the list, older than the delay."""
        derived = Path(self.app.config['PATHS']['processed']) / 'derived' / video_id
        for f in [self.videos / path, *derived.iterdir()]:
            self.age(f, DELAY + 60)
        entry = self.queue_dir() / f'video-{video_id}'
        if entry.exists():
            self.age(entry, DELAY + 60)

    def run_due(self):
        with self.app.app_context():
            self.rs.offload_due()


class QueueTest(_ListTestCase):
    def test_listing_marks_the_item_and_restarts_its_wait(self):
        with self.app.app_context():
            self.rs.queue('video', 'abc')
            entry = self.queue_dir() / 'video-abc'
            self.age(entry, 300)
            first_due = self.rs.next_due(self.app)
            self.assertAlmostEqual(first_due, time.time() - 300 + DELAY, delta=2)
            self.rs.queue('video', 'abc')
            self.assertAlmostEqual(self.rs.next_due(self.app), time.time() + DELAY, delta=2)
        self.assertEqual(self.listed(), ['video-abc'])

    def test_a_tidy_up_is_due_within_a_minute(self):
        with self.app.app_context():
            self.rs._mark(self.app, self.rs.TIDY)
            self.assertLess(self.rs.next_due(self.app), time.time() + 60)

    def test_nothing_is_listed_without_a_bucket(self):
        self.app.config['S3_BUCKET'] = None
        with self.app.app_context():
            self.rs.queue('video', 'abc')
            self.rs.queue_tidy()
        self.assertEqual(self.listed(), [])


class OffloadDueTest(_ListTestCase):
    def test_moves_what_is_listed_and_due_and_nothing_else(self):
        listed = self.processed_video(b'a' * 64, 'clips/a.mp4')
        unlisted = self.processed_video(b'b' * 64, 'clips/b.mp4')
        with self.app.app_context():
            self.rs.queue('video', listed)
        self.make_old(listed, 'clips/a.mp4')
        self.make_old(unlisted, 'clips/b.mp4')

        self.run_due()

        self.assertFalse((self.videos / 'clips/a.mp4').exists())
        self.assertTrue((self.videos / 'clips/b.mp4').exists())
        self.assertEqual(self.listed(), [])
        with self.app.app_context():
            self.assertEqual(set(self.rs.rows_for('video', listed)), {'original'})
            self.assertEqual(self.rs.rows_for('video', unlisted), {})

    def test_leaves_what_is_not_due_yet(self):
        video_id = self.processed_video(b'a' * 64)
        with self.app.app_context():
            self.rs.queue('video', video_id)
        self.run_due()
        self.assertTrue((self.videos / 'clips/a.mp4').exists())
        self.assertEqual(self.listed(), [f'video-{video_id}'])

    def test_files_changed_since_listing_wait_until_they_are_old_enough(self):
        video_id = self.processed_video(b'a' * 64)
        with self.app.app_context():
            self.rs.queue('video', video_id)
        self.make_old(video_id)
        poster = Path(self.app.config['PATHS']['processed']) / 'derived' / video_id / 'poster.jpg'
        self.age(poster, 120)  # retaken two minutes ago

        self.run_due()

        self.assertTrue((self.videos / 'clips/a.mp4').exists())
        entry = self.queue_dir() / f'video-{video_id}'
        self.assertAlmostEqual(entry.stat().st_mtime, poster.stat().st_mtime, delta=1)
        with self.app.app_context():
            self.assertAlmostEqual(self.rs.next_due(self.app), poster.stat().st_mtime + DELAY, delta=1)

    def test_a_video_with_a_transcode_waiting_stays_on_the_list(self):
        from fireshare import db
        from fireshare.models import TranscodeJob
        video_id = self.processed_video(b'a' * 64)
        with self.app.app_context():
            self.rs.queue('video', video_id)
            db.session.add(TranscodeJob(video_id=video_id, status='pending'))
            db.session.commit()
        self.make_old(video_id)

        self.run_due()

        self.assertTrue((self.videos / 'clips/a.mp4').exists())
        self.assertEqual(self.listed(), [f'video-{video_id}'])
        with self.app.app_context():
            self.assertGreater(self.rs.next_due(self.app), time.time() + DELAY - 60)

    def test_listed_again_while_moving_stays_on_the_list(self):
        video_id = self.processed_video(b'a' * 64)
        with self.app.app_context():
            self.rs.queue('video', video_id)
        self.make_old(video_id)
        real = self.rs._offload_video

        def offload_and_relist(video, delay, now):
            result = real(video, delay, now)
            self.rs.queue('video', video.video_id)  # a crop saved meanwhile
            return result

        with mock.patch.object(self.rs, '_offload_video', offload_and_relist):
            self.run_due()
        self.assertEqual(self.listed(), [f'video-{video_id}'])

    def test_a_deleted_video_comes_off_the_list(self):
        with self.app.app_context():
            self.rs.queue('video', 'gone')
        self.age(self.queue_dir() / 'video-gone', DELAY + 60)
        self.run_due()
        self.assertEqual(self.listed(), [])

    def test_an_unreachable_bucket_puts_everything_off_a_delay(self):
        video_id = self.processed_video(b'a' * 64)
        with self.app.app_context():
            self.rs.queue('video', video_id)
        self.make_old(video_id)
        with mock.patch.object(self.rs, 'check_bucket', lambda app: False):
            self.run_due()
        self.assertTrue((self.videos / 'clips/a.mp4').exists())
        with self.app.app_context():
            self.assertGreater(self.rs.next_due(self.app), time.time() + DELAY - 60)

    def test_a_run_that_fails_puts_everything_off_a_delay(self):
        with self.app.app_context():
            self.rs._mark(self.app, self.rs.TIDY)
            self.rs.queue('video', 'abc')
        self.age(self.queue_dir() / 'tidy', 120)
        self.age(self.queue_dir() / 'video-abc', DELAY + 60)
        with mock.patch.object(self.rs, 'forget_stale', side_effect=RuntimeError('boom')):
            self.run_due()
        self.assertEqual(self.listed(), ['tidy', 'video-abc'])
        with self.app.app_context():
            self.assertGreater(self.rs.next_due(self.app), time.time() + 20)

    def test_a_tidy_up_removes_a_deleted_videos_bucket_copy(self):
        from fireshare import db
        from fireshare.models import RemoteObject
        self.add_remote_object('video', 'deleted-video')
        with self.app.app_context():
            self.rs._mark(self.app, self.rs.TIDY)
        self.age(self.queue_dir() / 'tidy', 120)
        with mock.patch.object(self.rs, 'delete_keys', return_value=set()) as delete_keys:
            self.run_due()
        delete_keys.assert_called_once_with(['video/deleted-video/original'])
        with self.app.app_context():
            self.assertEqual(db.session.query(RemoteObject).count(), 0)
        self.assertEqual(self.listed(), [])


class SeedTest(_ListTestCase):
    def test_the_first_start_lists_the_library_once(self):
        a = self.processed_video(b'a' * 64, 'clips/a.mp4')
        b = self.processed_video(b'b' * 64, 'clips/b.mp4')
        shutil.rmtree(self.queue_dir(), ignore_errors=True)
        with self.app.app_context():
            self.rs._seed_list(self.app)
            self.assertEqual(self.listed(), sorted([f'video-{a}', f'video-{b}']))
            (self.queue_dir() / f'video-{a}').unlink()
            self.rs._seed_list(self.app)
        self.assertEqual(self.listed(), [f'video-{b}'])


class DeletionTest(_ListTestCase):
    """A deletion asks for a tidy-up, whichever way it's made."""

    def setUp(self):
        super().setUp()
        with self.app.app_context():
            self.rs.start_waking(self.app)
        shutil.rmtree(self.queue_dir(), ignore_errors=True)

    def test_deleting_a_video_row(self):
        from fireshare import db
        from fireshare.models import Video, VideoInfo
        video_id = self.add_video(b'a' * 64)
        with self.app.app_context():
            db.session.delete(VideoInfo.query.filter_by(video_id=video_id).one())
            db.session.delete(Video.query.filter_by(video_id=video_id).one())
            db.session.commit()
        self.assertEqual(self.listed(), ['tidy'])

    def test_a_bulk_delete(self):
        from fireshare import db
        from fireshare.models import Video, VideoInfo
        video_id = self.add_video(b'a' * 64)
        with self.app.app_context():
            VideoInfo.query.filter_by(video_id=video_id).delete()
            Video.query.filter_by(video_id=video_id).delete()
            db.session.commit()
        self.assertEqual(self.listed(), ['tidy'])

    def test_dropping_a_derived_file_but_not_making_one(self):
        from fireshare import db
        from fireshare.models import VideoInfo
        video_id = self.add_video(b'a' * 64)
        with self.app.app_context():
            vi = VideoInfo.query.filter_by(video_id=video_id).one()
            vi.has_720p = True
            vi.title = 'Renamed'
            db.session.commit()
        self.assertEqual(self.listed(), [])
        with self.app.app_context():
            vi = VideoInfo.query.filter_by(video_id=video_id).one()
            vi.has_720p = False
            db.session.commit()
        self.assertEqual(self.listed(), ['tidy'])

    def test_a_bulk_title_change_is_not_a_deletion(self):
        from fireshare import db
        from fireshare.models import VideoInfo
        video_id = self.add_video(b'a' * 64)
        with self.app.app_context():
            VideoInfo.query.filter_by(video_id=video_id).update({'title': 'x'})
            db.session.commit()
        self.assertEqual(self.listed(), [])


class TimerTest(_ListTestCase):
    def setUp(self):
        super().setUp()
        self.started = threading.Event()
        fake = self._fake_due_run

        def start():
            proc = fake()
            self.started.set()
            return proc

        self._patch(mock.patch.object(self.rs, '_start_due_run', start))

    def test_nothing_is_armed_while_the_list_is_empty(self):
        with self.app.app_context():
            self.rs.start_waking(self.app)
        self.assertIsNone(self.rs._waker['timer'])

    def test_arms_for_the_first_entry_due_and_runs_it(self):
        with self.app.app_context():
            self.rs.start_waking(self.app)
            self.rs.queue('video', 'later')
            self.rs.queue('video', 'sooner')
        self.age(self.queue_dir() / 'video-sooner', DELAY - 30)
        self.rs.wake(self.app)
        self.assertAlmostEqual(self.rs._waker['at'], time.time() + 30, delta=2)

        self.age(self.queue_dir() / 'video-sooner', DELAY + 1)
        self.rs.wake(self.app)
        self.assertTrue(self.started.wait(5))
        self.assertEqual(len(self.due_runs), 1)

    def test_runs_start_at_most_once_a_minute(self):
        with self.app.app_context():
            self.rs.start_waking(self.app)
            self.rs.queue('video', 'stuck')
        self.age(self.queue_dir() / 'video-stuck', DELAY + 1)
        self.rs.wake(self.app)
        self.assertTrue(self.started.wait(5))
        # The fake run moved nothing, so the entry is still due: the next waits.
        deadline = time.time() + 5
        while self.rs._waker['timer'] is None and time.time() < deadline:
            time.sleep(0.05)
        self.assertGreater(self.rs._waker['at'], time.time() + 50)
        self.assertEqual(len(self.due_runs), 1)

    def test_a_cli_process_only_marks_the_list(self):
        # A `fireshare` command, not a web worker: start_waking never ran.
        self.rs._reset_waker()
        with self.app.app_context():
            self.rs.queue('video', 'abc')
            self.rs.wake(self.app)
        self.assertIsNone(self.rs._waker['timer'])


class ScheduleTest(_ListTestCase):
    def test_the_scheduler_has_no_offload_clock(self):
        from fireshare.schedule import init_schedule
        url = f"sqlite:///{self.tmp}/jobs.sqlite"
        for minutes in (0, 5):
            scheduler = init_schedule(url, minutes, offload=True, upload_roots=[self.tmp])
            try:
                self.assertIsNone(scheduler.get_job('fireshare_offload'))
            finally:
                scheduler.shutdown(wait=False)

    def test_an_offload_clock_left_by_an_earlier_version_is_removed(self):
        from apscheduler.schedulers.background import BackgroundScheduler
        from apscheduler.jobstores.sqlalchemy import SQLAlchemyJobStore
        from fireshare.schedule import fireshare_offload, init_schedule
        url = f"sqlite:///{self.tmp}/old-jobs.sqlite"
        old = BackgroundScheduler(jobstores={'default': SQLAlchemyJobStore(url=url)})
        old.add_job(fireshare_offload, 'interval', minutes=5, id='fireshare_offload')
        old.start(paused=True)
        old.shutdown(wait=False)
        scheduler = init_schedule(url, 0, offload=True, upload_roots=[self.tmp])
        try:
            self.assertIsNone(scheduler.get_job('fireshare_offload'))
        finally:
            scheduler.shutdown(wait=False)
