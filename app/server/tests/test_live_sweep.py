"""Tests for live transcoding's sweep running only when it has something to do:
what the sweep says it needs next, and the web worker's timer that runs it.

Run from app/server, with the server's requirements installed:

    python -m unittest discover -s tests
"""
import json
import os
import shutil
import time
from pathlib import Path
from unittest import mock

from fireshare import live_transcode, remote_storage

from test_live_transcode import _LiveAppTestCase

IDLE = live_transcode.RENDITION_IDLE_SECONDS
MARGIN = live_transcode.SWEEP_MARGIN_SECONDS


class _SweepTestCase(_LiveAppTestCase):
    def rendition(self, video_id='gone', name='720p-cpu-0123456789ab', last_access=None, runs=None, remote=None):
        rdir = self.processed / 'live' / video_id / name
        rdir.mkdir(parents=True)
        (rdir / 'lock').touch()
        (rdir / '0.ts').write_bytes(b'x' * 10)
        state = live_transcode._empty_state()
        state['last_access'] = time.time() - 2 * IDLE if last_access is None else last_access
        state['runs'] = runs or {}
        state['remote'] = remote or {}
        (rdir / 'state.json').write_text(json.dumps(state))
        return rdir

    def current_rendition(self, last_access):
        """A rendition of a video in the library, made with today's settings."""
        from fireshare.models import Video
        video_id = self.add_live_video()
        with self.app.app_context():
            enc, _, source_hash = live_transcode._rendition(Video.query.filter_by(video_id=video_id).one(), 720)
        return self.rendition(video_id, f'720p-{enc}-{source_hash}', last_access=last_access)

    def sweep(self):
        with self.app.app_context():
            return live_transcode.run_sweep(self.app)


class SweepNextTest(_SweepTestCase):
    def test_nothing_streamed_ever_means_nothing_to_do(self):
        self.assertIsNone(self.sweep())

    def test_nothing_left_once_idle_renditions_are_dealt_with(self):
        rdir = self.rendition()  # of a deleted video, idle
        self.assertIsNone(self.sweep())
        self.assertFalse(rdir.exists())

    def test_a_rendition_in_use_is_looked_at_again_just_after_it_goes_idle(self):
        last = time.time() - 120
        rdir = self.current_rendition(last_access=last)
        self.assertAlmostEqual(self.sweep(), last + IDLE + MARGIN, delta=1)
        self.assertTrue(rdir.exists())

    def test_a_rendition_being_streamed_is_looked_at_again_later(self):
        run = {'pid': os.getpid(), 'owner': os.getpid(), 'dir': '', 'start': 0}
        self.rendition(runs={'abc': run}, last_access=time.time())
        self.assertAlmostEqual(self.sweep(), time.time() + IDLE + MARGIN, delta=2)

    def test_what_the_bucket_wont_delete_is_tried_again(self):
        self.rendition(remote={'0': {'key': 'k0', 'size': 10}})
        with mock.patch.object(remote_storage, 'enabled', return_value=True), \
                mock.patch.object(remote_storage, 'delete_keys', return_value={'k0'}):
            next_at = self.sweep()
        self.assertAlmostEqual(next_at, time.time() + live_transcode.SWEEP_RETRY_SECONDS, delta=2)

    def test_another_process_sweeping_means_a_look_again_soon(self):
        import fcntl
        self.rendition()
        fd = os.open(self.processed / 'live' / '.sweep.lock', os.O_RDWR | os.O_CREAT)
        self.addCleanup(os.close, fd)
        fcntl.flock(fd, fcntl.LOCK_EX)
        next_at = self.sweep()
        self.assertGreater(next_at, time.time())
        self.assertLess(next_at, time.time() + 5 * 60)


class SweepTimerTest(_SweepTestCase):
    def setUp(self):
        super().setUp()
        live_transcode._reset_sweeper()

    def test_a_worker_with_nothing_ever_streamed_arms_nothing(self):
        live_transcode.start_sweeping(self.app)
        self.assertIsNone(live_transcode._sweeper['timer'])

    def test_a_worker_sweeps_once_soon_after_it_starts(self):
        (self.processed / 'live').mkdir(parents=True)
        live_transcode.start_sweeping(self.app)
        self.assertAlmostEqual(live_transcode._sweeper['at'], time.time() + live_transcode.START_SWEEP_SECONDS,
                               delta=2)

    def test_the_sooner_time_wins(self):
        live_transcode.start_sweeping(self.app)
        live_transcode.sweep_at(time.time() + 600)
        live_transcode.sweep_at(time.time() + 300)
        live_transcode.sweep_at(time.time() + 900)
        self.assertAlmostEqual(live_transcode._sweeper['at'], time.time() + 300, delta=2)

    def test_sweeps_are_at_least_half_a_minute_apart(self):
        live_transcode.start_sweeping(self.app)
        live_transcode._sweeper['last'] = time.time()
        live_transcode.sweep_at(time.time())
        self.assertAlmostEqual(live_transcode._sweeper['at'],
                               time.time() + live_transcode.MIN_SWEEP_GAP_SECONDS, delta=2)

    def test_a_cli_process_arms_nothing(self):
        live_transcode.sweep_at(time.time() + 60)
        self.assertIsNone(live_transcode._sweeper['timer'])

    def test_a_sweep_arms_the_next_only_when_something_is_left(self):
        live_transcode.start_sweeping(self.app)
        last = time.time() - 120
        self.current_rendition(last_access=last)
        live_transcode._sweep_now(self.app)
        self.assertAlmostEqual(live_transcode._sweeper['at'], last + IDLE + MARGIN, delta=1)

        live_transcode._reset_sweeper()
        live_transcode.start_sweeping(self.app)
        shutil.rmtree(self.processed / 'live')
        self.rendition()  # idle, of a deleted video: the sweep deletes it
        live_transcode._sweep_now(self.app)
        self.assertIsNone(live_transcode._sweeper['timer'])

    def test_a_settings_change_sweeps_soon(self):
        live_transcode.start_sweeping(self.app)
        live_transcode.sweep_soon()
        self.assertLess(live_transcode._sweeper['at'], time.time() + 10)


class LiveSweepScheduleTest(_SweepTestCase):
    def test_the_scheduler_has_no_live_sweep(self):
        from fireshare.schedule import init_schedule
        scheduler = init_schedule(f"sqlite:///{self.tmp}/jobs.sqlite", 0, upload_roots=[self.tmp])
        try:
            self.assertEqual(sorted(job.id for job in scheduler.get_jobs()),
                             ['fireshare_purge_trash', 'fireshare_sweep_uploads'])
        finally:
            scheduler.shutdown(wait=False)

    def test_a_live_sweep_job_left_by_an_earlier_version_is_removed(self):
        from apscheduler.schedulers.background import BackgroundScheduler
        from apscheduler.jobstores.sqlalchemy import SQLAlchemyJobStore
        from fireshare.schedule import fireshare_live_sweep, init_schedule
        url = f"sqlite:///{self.tmp}/old-jobs.sqlite"
        old = BackgroundScheduler(jobstores={'default': SQLAlchemyJobStore(url=url)})
        old.add_job(fireshare_live_sweep, 'interval', minutes=2, args=[str(Path(self.tmp, 'live'))],
                    id='fireshare_live_sweep')
        old.start(paused=True)
        old.shutdown(wait=False)
        scheduler = init_schedule(url, 0, upload_roots=[self.tmp])
        try:
            self.assertIsNone(scheduler.get_job('fireshare_live_sweep'))
        finally:
            scheduler.shutdown(wait=False)
