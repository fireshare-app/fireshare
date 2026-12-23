"""What keeps Fireshare's memory down: the scheduled scans take turns, only `flask db`
loads Alembic, and gunicorn's master imports the app's modules for the workers to share.

Run from app/server, with the server's requirements installed:

    python -m unittest discover -s tests
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from subprocess import TimeoutExpired
from unittest import mock

SERVER = Path(__file__).resolve().parents[1]


class ScheduledScanTest(unittest.TestCase):
    def run_scan(self, image_scan):
        """The commands a scheduled scan ran and what it waited for, in order."""
        from fireshare import schedule
        events = []

        def popen(args, **kwargs):
            events.append(args[1])
            if args[1] == 'scan-images' and isinstance(image_scan, OSError):
                raise image_scan
            proc = mock.Mock()

            def wait(timeout=None):
                self.assertEqual(timeout, schedule.IMAGE_SCAN_WAIT_SECONDS)
                events.append('waited')
                if image_scan is not None:
                    raise image_scan
                return 0
            proc.wait.side_effect = wait
            return proc

        with mock.patch.object(schedule, 'Popen', popen):
            schedule._scan_images_then_videos()
        return events

    def test_the_videos_wait_for_the_images(self):
        self.assertEqual(self.run_scan(None), ['scan-images', 'waited', 'bulk-import'])

    def test_a_long_image_scan_does_not_hold_the_videos_up(self):
        self.assertEqual(self.run_scan(TimeoutExpired('fireshare', 60)), ['scan-images', 'waited', 'bulk-import'])

    def test_the_videos_are_scanned_when_the_image_scan_cannot_start(self):
        self.assertEqual(self.run_scan(OSError('no such file')), ['scan-images', 'bulk-import'])

    def test_the_scheduler_is_not_kept_waiting(self):
        from fireshare import schedule
        with mock.patch.object(schedule.threading, 'Thread') as thread:
            schedule.fireshare_scan()
        self.assertIs(thread.call_args.kwargs['target'], schedule._scan_images_then_videos)
        # Not a daemon, it would be joined when the web worker exits.
        self.assertTrue(thread.call_args.kwargs['daemon'])
        thread.return_value.start.assert_called_once_with()


# Run in a fresh interpreter, since this one has everything loaded already. Prints one
# line of JSON.
PRELUDE = """
import json, logging, sys, threading
from unittest import mock
def loaded(name):
    return any(m == name or m.startswith(name + '.') for m in sys.modules)
"""

SHARED = PRELUDE + """
import runpy
connections = []
import sqlite3
connect = sqlite3.connect
sqlite3.connect = sqlite3.dbapi2.connect = lambda *a, **k: connections.append(a) or connect(*a, **k)
conf = runpy.run_path('gunicorn.conf.py')
log = mock.Mock()
conf['share_modules'](log)
result = {'warnings': len(log.warning.mock_calls), 'threads': threading.active_count(),
          'connections': len(connections)}
import fireshare
before = set(sys.modules)
with mock.patch.object(fireshare, 'claim_sentinel', return_value=False):
    fireshare.create_app(init_schedule=True)
result['missing'] = sorted(m for m in set(sys.modules) - before if m.startswith('fireshare'))
result['alembic'] = loaded('alembic')
# The patched connect is the one the app uses, or the count above says nothing.
result['connections_seen_later'] = len(connections) > 0
print(json.dumps(result))
"""

COMMAND = PRELUDE + """
import fireshare
app = fireshare.create_app(cli=True)
print(json.dumps({'alembic': loaded('alembic'), 'flask_db': 'db' in app.cli.commands}))
"""

FLASK = PRELUDE + """
import fireshare
app = fireshare.create_app()
print(json.dumps({'migrate': 'migrate' in app.extensions, 'flask_db': 'db' in app.cli.commands}))
"""


class ProcessMemoryTest(unittest.TestCase):
    def run_code(self, code):
        tmp = tempfile.mkdtemp(prefix='fireshare-test-')
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        env = {**os.environ, 'FS_LOGLEVEL': 'ERROR', 'ENVIRONMENT': 'test', 'SECRET_KEY': 'test',
               # claim_sentinel's folder off Linux.
               'TMP': tmp, 'TEMP': tmp, 'TMPDIR': tmp,
               'PYTHONPATH': os.pathsep.join(filter(None, [str(SERVER), os.environ.get('PYTHONPATH')]))}
        env.pop('S3_BUCKET', None)
        env.pop('FIRESHARE_START_SCHEDULER', None)
        for name in ('DATA', 'VIDEO', 'PROCESSED', 'IMAGE'):
            path = Path(tmp, name.lower())
            path.mkdir()
            env[f'{name}_DIRECTORY'] = str(path)
        result = subprocess.run([sys.executable, '-c', code], cwd=SERVER, env=env,
                                capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout.strip().splitlines()[-1])

    def test_the_master_imports_all_a_worker_needs_and_nothing_that_cannot_fork(self):
        self.assertEqual(self.run_code(SHARED), {
            'warnings': 0, 'threads': 1, 'connections': 0, 'missing': [], 'alembic': False,
            'connections_seen_later': True})

    def test_a_fireshare_command_leaves_alembic_out(self):
        self.assertEqual(self.run_code(COMMAND), {'alembic': False, 'flask_db': False})

    def test_flask_db_still_works(self):
        self.assertEqual(self.run_code(FLASK), {'migrate': True, 'flask_db': True})


if __name__ == '__main__':
    unittest.main()
