"""Tests for what this server can render: the memory and CPU it reads, the check before a
render, the watch while one runs, and the size recommended for uploads.

Run from app/server, with the server's requirements installed:

    python -m unittest discover -s tests
"""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fireshare import render_limits, video_edit

from apptest import AppTestCase

GIB = 1024 ** 3
MIB = 1024 ** 2
HD, QHD, UHD, WIDE = (1920, 1080), (2560, 1440), (3840, 2160), (5120, 2160)


def edit(count=2, transition='fade'):
    joined = {'type': 'cut'} if transition == 'cut' else {'type': transition, 'duration': 0.5}
    return {'segments': [{'id': str(n), 'name': '', 'in': n * 5, 'out': n * 5 + 4, 'audio': True} for n in range(count)],
            'transitions': [joined] * (count - 1), 'audio': None}


def server(case, memory, cpus=1, cores=4, firm=True):
    """Stand in for a container with this much memory and CPU on a machine of 4 cores."""
    for name, value in (('memory', render_limits.Memory(memory, firm) if memory else None), ('cpus', cpus)):
        patch = mock.patch.object(render_limits, name, return_value=value)
        patch.start()
        case.addCleanup(patch.stop)
    patch = mock.patch.object(render_limits.os, 'cpu_count', return_value=cores)
    patch.start()
    case.addCleanup(patch.stop)


class ReadingLimitsTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / 'cgroup' / 'memory').mkdir(parents=True)
        (self.root / 'cgroup' / 'cpu').mkdir()
        for name, path in (('_CGROUP', self.root / 'cgroup'), ('_MEMINFO', self.root / 'meminfo')):
            patch = mock.patch.object(render_limits, name, path)
            patch.start()
            self.addCleanup(patch.stop)
        self.write('../meminfo', 'MemTotal:        8388608 kB\nSwapTotal:       0 kB\n')

    def write(self, name, text):
        (self.root / 'cgroup' / name).write_text(text)

    def test_a_containers_limit_is_firm(self):
        self.write('memory.max', '1073741824\n')
        self.write('memory.swap.max', '0\n')
        self.assertEqual(render_limits.memory(), (GIB, True))

    def test_swap_the_container_may_use_counts(self):
        self.write('../meminfo', 'MemTotal: 8388608 kB\nSwapTotal: 524288 kB\n')
        self.write('memory.max', '1073741824\n')
        self.write('memory.swap.max', '1073741824\n')
        self.assertEqual(render_limits.memory(), (GIB + 512 * MIB, True))

    def test_without_a_limit_it_is_the_machines_and_not_firm(self):
        self.write('memory.max', 'max\n')
        self.assertEqual(render_limits.memory(), (8 * GIB, False))

    def test_a_limit_past_the_machines_memory_is_none(self):
        self.write('memory.max', str(64 * GIB))
        self.assertEqual(render_limits.memory(), (8 * GIB, False))

    def test_the_older_cgroup_files(self):
        self.write('memory/memory.limit_in_bytes', str(2 * GIB))
        self.assertEqual(render_limits.memory(), (2 * GIB, True))
        self.write('memory/memory.limit_in_bytes', '9223372036854771712')
        self.assertEqual(render_limits.memory(), (8 * GIB, False))

    def test_nothing_to_read(self):
        (self.root / 'meminfo').unlink()
        self.assertIsNone(render_limits.memory())
        self.assertIsNone(render_limits.memory_used())
        self.assertTrue(render_limits.check(edit(), WIDE).fits)
        self.assertIsNone(render_limits.recommended())

    def test_cached_files_are_not_use(self):
        self.write('memory.stat', 'anon 300\nfile 90000\nshmem 20\ninactive_file 80000\n')
        self.write('memory.swap.current', '5')
        self.assertEqual(render_limits.memory_used(), 325)

    def test_cpus(self):
        with mock.patch.object(render_limits.os, 'cpu_count', return_value=4):
            self.assertEqual(render_limits.cpus(), 4)
            self.write('cpu.max', '50000 100000')
            self.assertEqual(render_limits.cpus(), 0.5)
            self.write('cpu.max', 'max 100000')
            self.assertEqual(render_limits.cpus(), 4)


class EstimateTest(unittest.TestCase):
    def test_it_is_close_to_what_ffmpeg_was_measured_at(self):
        # Peak MB of renders on 4 cores: size, segments, threads, encoder, measured.
        cases = [
            (HD, 2, None, 'libx264', 547), (HD, 2, 1, 'libx264', 354), (HD, 1, 2, 'libx264', 249),
            (QHD, 2, None, 'libx264', 876), (QHD, 2, 2, 'libx264', 667), (QHD, 2, 1, 'libx264', 596),
            (UHD, 2, None, 'libx264', 1958), (UHD, 2, 1, 'libx264', 1381), (WIDE, 1, None, 'libx264', 1599),
            (HD, 2, None, 'libx265', 1274), (HD, 2, 1, 'libx265', 906), (QHD, 1, 2, 'libx265', 1029),
        ]
        with mock.patch.object(render_limits.os, 'cpu_count', return_value=4):
            for size, count, threads, codec, measured in cases:
                with self.subTest(size=size, count=count, threads=threads, codec=codec):
                    guess = render_limits.estimate([size] * count, size, transitions=count - 1, codec=codec,
                                                   ten_bit=codec == 'libx265', threads=threads) / MIB
                    self.assertLess(abs(guess - measured) / measured, 0.2, f'{guess:.0f} MB for {measured} MB')


class CheckTest(unittest.TestCase):
    def test_a_1080p_edit_fits_in_1_gb_as_it_is(self):
        server(self, GIB)
        self.assertEqual(render_limits.check(edit(), HD)[2:], (True, False, None))
        self.assertIsNone(render_limits.check(edit(), HD).threads)

    def test_a_1440p_edit_fits_in_1_gb_with_fewer_threads(self):
        server(self, GIB)
        verdict = render_limits.check(edit(), QHD)
        self.assertTrue(verdict.fits)
        self.assertIn(verdict.threads, (1, 2))

    def test_a_5k_edit_is_refused_in_1_gb(self):
        server(self, GIB)
        verdict = render_limits.check(edit(), WIDE)
        self.assertTrue(verdict.refused)
        self.assertIn('1.0 GB in all', verdict.message)
        self.assertIn('1080p or smaller', verdict.message)

    def test_without_a_firm_limit_it_is_only_a_warning(self):
        server(self, GIB, firm=False)
        verdict = render_limits.check(edit(), WIDE)
        self.assertEqual((verdict.fits, verdict.refused, verdict.threads), (False, False, 1))
        self.assertIn('may be very slow or fail', verdict.message)

    def test_a_smaller_frame_and_a_montages_sizes_count(self):
        server(self, GIB)
        spec = edit()
        spec['segments'][1]['source'] = 'other'
        small = render_limits.check(spec, HD, others={'other': HD}).needed
        self.assertGreater(render_limits.check(spec, HD, others={'other': UHD}).needed, small)

    def test_a_size_that_is_not_known_is_let_through(self):
        server(self, GIB)
        self.assertTrue(render_limits.check(edit(), (None, None)).fits)
        self.assertTrue(render_limits.check(edit(), None).fits)


class RecommendedTest(unittest.TestCase):
    def best(self, memory, cpus, disk=None, **kwargs):
        with mock.patch.object(render_limits, 'memory', return_value=render_limits.Memory(memory, True)), \
                mock.patch.object(render_limits, 'cpus', return_value=cpus):
            found = render_limits.recommended(disk_total=disk, **kwargs)
        return found and (found['label'], found['max_bytes'])

    def test_by_memory_and_cpu(self):
        self.assertEqual(self.best(GIB, 1), ('1080p', None))
        self.assertEqual(self.best(2 * GIB, 1), ('1080p', None))
        self.assertEqual(self.best(4 * GIB, 2), ('1440p', None))
        self.assertEqual(self.best(512 * MIB, 1), ('720p', None))
        self.assertIsNone(self.best(8 * GIB, 4))

    def test_a_gpu_makes_up_for_the_cpu(self):
        self.assertEqual(self.best(2 * GIB, 1, gpu=True), None)

    def test_the_disk_work_is_done_on(self):
        self.assertEqual(self.best(GIB, 1, disk=1792 * MIB), ('1080p', 500 * MIB))
        self.assertEqual(self.best(8 * GIB, 4, disk=40 * GIB - 256 * MIB), ('4K', 13 * GIB))


class ThreadsInTheCommandTest(unittest.TestCase):
    def command(self, threads, hdr=False, gpu=False):
        spec = video_edit.normalize(edit(), 12, 0)
        return video_edit.render_command('in.mp4', 'out.mp4', spec, video_index=0, audio_tracks=0, default_audio=0,
                                         encoder=video_edit.render_encoders(hdr, gpu)[0], framerate='60/1', threads=threads)

    def test_left_to_ffmpeg(self):
        self.assertNotIn('-threads', self.command(None))

    def test_held(self):
        cmd = self.command(2)
        self.assertEqual(cmd.count('-threads'), 3)  # two inputs and the encoder
        self.assertLess(cmd.index('-threads'), cmd.index('-i'))
        self.assertEqual(cmd[cmd.index('-filter_complex_threads') + 1], '2')

    def test_x265_is_told_its_own_way(self):
        cmd = self.command(2, hdr=True)
        self.assertTrue(cmd[cmd.index('-x265-params') + 1].endswith(':pools=2:frame-threads=1'))
        self.assertEqual(cmd.count('-threads'), 2)
        self.assertNotIn('pools', str(video_edit.render_encoders(True, False)))


class MemoryWatchTest(unittest.TestCase):
    def run_beside(self, used, memory=render_limits.Memory(GIB, True)):
        from fireshare import util
        code = "import time\nfor n in range(10): print('progress=continue', flush=True); time.sleep(0.05)"
        lines, popen = [], subprocess.Popen
        with mock.patch.object(render_limits, 'memory', return_value=memory), \
                mock.patch.object(render_limits, 'memory_used', return_value=used), \
                mock.patch.object(util, 'background_priority', lambda cmd: cmd), \
                mock.patch.object(util.sp, 'Popen', lambda cmd, **kw: popen([sys.executable, '-c', code], **kw)), \
                util.ffmpeg_listener(lambda value: None, lambda code, found: lines.extend(found)):
            process = util.run_ffmpeg_with_progress(['ffmpeg', 'out.mp4'], 1)
        return process.returncode, lines

    def test_ffmpeg_is_stopped_before_the_container_is(self):
        code, lines = self.run_beside(1000 * MIB)
        self.assertNotEqual(code, 0)
        self.assertIn('about to use all of the 1.0 GB', lines[-1])

    def test_it_is_left_alone_while_there_is_room(self):
        self.assertEqual(self.run_beside(600 * MIB), (0, []))

    def test_only_a_firm_limit_stops_it(self):
        self.assertEqual(self.run_beside(2 * GIB, render_limits.Memory(GIB, False)), (0, []))


class RoutesTest(AppTestCase):
    def setUp(self):
        super().setUp()
        from fireshare import db
        from fireshare.api import editor
        from fireshare.models import VideoInfo
        self.login()
        self.video_id = self.add_video(b'x' * 6000, path='clips/wide.mp4', title='Wide', duration=60)
        with self.app.app_context():
            info = VideoInfo.query.filter_by(video_id=self.video_id).one()
            info.info = json.dumps([{'index': 0, 'codec_type': 'video', 'codec_name': 'h264', 'width': 5120, 'height': 2160}])
            info.width, info.height, info.is_hdr = 5120, 2160, False
            db.session.commit()
        self.thread = mock.Mock()
        self._patch(mock.patch.object(editor.threading, 'Thread', self.thread))

    def post(self, path, **body):
        return self.client.post(f'/api/video/{self.video_id}/{path}', json=body)

    def jobs(self):
        from fireshare.models import EditRender
        with self.app.app_context():
            return EditRender.query.count()

    def test_one_that_does_not_fit_is_never_started(self):
        server(self, GIB)
        for output in ('replace', 'new'):
            response = self.post('render', edit=edit(), output=output)
            self.assertEqual((response.status_code, response.get_json()['reason']), (422, 'memory'))
        self.assertEqual(self.jobs(), 0)
        self.thread.assert_not_called()

    def test_a_plain_trim_always_may(self):
        server(self, GIB)
        self.assertEqual(self.post('render', edit=edit(1)).status_code, 201)

    def test_splitting_into_plain_cuts_may_too(self):
        server(self, GIB)
        self.assertEqual(self.post('render', edit=edit(3), output='split').status_code, 201)

    def test_with_the_memory_it_starts(self):
        server(self, 8 * GIB)
        self.assertEqual(self.post('render', edit=edit(), output='new').status_code, 201)

    def test_a_retry_is_checked_too(self):
        from fireshare import db
        from fireshare.models import EditRender
        with mock.patch.object(render_limits, 'memory', return_value=None):
            job_id = self.post('render', edit=edit(), output='new').get_json()['render']['id']
        with self.app.app_context():
            db.session.get(EditRender, job_id).status = 'failed'
            db.session.commit()
        server(self, GIB)
        self.assertEqual(self.client.post(f'/api/renders/{job_id}/retry', json={}).status_code, 422)

    def test_asking_first(self):
        server(self, GIB)
        answer = self.post('render-check', edit=edit()).get_json()
        self.assertTrue(answer['refused'])
        self.assertIn('memory', answer['message'])
        self.assertEqual(self.post('render-check', edit=edit(1)).get_json(), {'refused': False, 'message': None})
        self.assertEqual(self.jobs(), 0)

    def test_the_upload_dialog_is_told_what_edits_well(self):
        server(self, GIB)
        best = self.client.get('/api/config').get_json()['best_for_editing']
        self.assertEqual((best['label'], best['max_bytes']), ('1080p', None))


if __name__ == '__main__':
    unittest.main()
