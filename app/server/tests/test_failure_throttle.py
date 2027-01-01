"""The throttles count one address's failures across every worker process."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from apptest import AppTestCase
from fireshare import failure_throttle, login_throttle
from fireshare.failure_throttle import FailureThrottle

SERVER_DIR = Path(__file__).resolve().parent.parent
IP = '203.0.113.7'


class LoginThrottleTest(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='fireshare-throttle-')
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        patcher = mock.patch.object(failure_throttle, '_store_dir', lambda: self.tmp)
        patcher.start()
        self.addCleanup(patcher.stop)
        # A fresh one, so a test that makes the file fail leaves nothing behind.
        patcher = mock.patch.object(login_throttle, '_throttle', FailureThrottle('login'))
        patcher.start()
        self.addCleanup(patcher.stop)

    def worker(self, code):
        """Run code in a process of its own, as a gunicorn worker is; it ends right after."""
        return subprocess.Popen(
            [sys.executable, '-c',
             'import sys\nfrom fireshare import failure_throttle, login_throttle as t\n'
             'failure_throttle._store_dir = lambda: sys.argv[1]\n' + code, self.tmp],
            cwd=SERVER_DIR, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)

    def finish(self, process):
        out, err = process.communicate(timeout=60)
        self.assertEqual(process.returncode, 0, err)
        return out.strip()

    def fail_login(self, times, ip=IP, username='admin'):
        for _ in range(times):
            login_throttle.record_failure(ip, username)

    def test_failures_in_two_workers_add_up(self):
        half = login_throttle.MAX_FAILURES_PER_ACCOUNT // 2
        self.fail_login(login_throttle.MAX_FAILURES_PER_ACCOUNT - half)
        self.assertEqual(login_throttle.retry_after(IP, 'admin'), 0)
        self.finish(self.worker(f'for _ in range({half}): t.record_failure({IP!r}, "admin")'))
        self.assertGreater(login_throttle.retry_after(IP, 'admin'), 0)

    def test_a_lockout_outlives_the_worker_that_counted_it(self):
        self.finish(self.worker(
            f'for _ in range(t.MAX_FAILURES_PER_ACCOUNT): t.record_failure({IP!r}, "admin")'))
        self.assertGreater(int(self.finish(self.worker(f'print(t.retry_after({IP!r}, "admin"))'))), 0)

    def test_simultaneous_failures_are_all_counted(self):
        # 4 x 7 = 28, two short of the address limit; different usernames keep the
        # account limit out of it.
        workers = [self.worker(f'for i in range(7): t.record_failure({IP!r}, "user{n}-%d" % i)')
                   for n in range(4)]
        for process in workers:
            self.finish(process)
        self.fail_login(1, username='x')
        self.assertEqual(login_throttle.retry_after(IP, 'new'), 0)
        self.fail_login(1, username='y')
        self.assertGreater(login_throttle.retry_after(IP, 'new'), 0)

    def test_limits_apply_per_account_and_per_address(self):
        self.fail_login(login_throttle.MAX_FAILURES_PER_ACCOUNT)
        self.assertGreater(login_throttle.retry_after(IP, ' ADMIN '), 0)
        self.assertEqual(login_throttle.retry_after(IP, 'someone'), 0)
        # Nobody else is locked out of the account.
        self.assertEqual(login_throttle.retry_after('198.51.100.1', 'admin'), 0)

    def test_success_clears_and_failures_expire(self):
        self.fail_login(login_throttle.MAX_FAILURES_PER_ACCOUNT)
        login_throttle.clear(IP, 'admin')
        self.assertEqual(login_throttle.retry_after(IP, 'admin'), 0)
        self.fail_login(login_throttle.MAX_FAILURES_PER_ACCOUNT)
        later = failure_throttle.time.time() + failure_throttle.WINDOW_SECONDS + 1
        with mock.patch.object(failure_throttle.time, 'time', lambda: later):
            self.assertEqual(login_throttle.retry_after(IP, 'admin'), 0)

    def test_tracked_keys_are_bounded_and_keep_the_most_recent(self):
        with mock.patch.object(failure_throttle, '_MAX_TRACKED_KEYS', 10):
            for n in range(20):
                self.fail_login(1, ip=f'198.51.100.{n}')
            self.fail_login(login_throttle.MAX_FAILURES_PER_ACCOUNT)
            self.assertGreater(login_throttle.retry_after(IP, 'admin'), 0)
            count = login_throttle._throttle._run(
                lambda conn: conn.execute('SELECT COUNT(DISTINCT key) FROM failures').fetchone()[0])
            self.assertLessEqual(count, 10)

    def test_still_throttles_when_the_store_cannot_be_used(self):
        with mock.patch.object(failure_throttle, '_store_dir',
                               lambda: os.path.join(self.tmp, 'missing')):
            self.fail_login(login_throttle.MAX_FAILURES_PER_ACCOUNT)
            self.assertGreater(login_throttle.retry_after(IP, 'admin'), 0)


class RouteTest(AppTestCase):
    """Each route, with half its failures counted by another process."""

    def elsewhere(self, code):
        subprocess.run(
            [sys.executable, '-c',
             'import sys\nfrom fireshare import failure_throttle, login_throttle\n'
             'from fireshare.api import collection, upload_tokens, video\n'
             'failure_throttle._store_dir = lambda: sys.argv[1]\n' + code, self.tmp],
            cwd=SERVER_DIR, check=True, capture_output=True, timeout=60)

    def assertThrottled(self, response):
        self.assertEqual(response.status_code, 429)
        self.assertGreater(int(response.headers['Retry-After']), 0)

    def test_login(self):
        self.elsewhere('for _ in range(5): login_throttle.record_failure("127.0.0.1", "owner")')
        bad = {'username': 'owner', 'password': 'wrong'}
        for _ in range(5):
            self.assertEqual(self.client.post('/api/login', json=bad).status_code, 401)
        # Even with the right password.
        self.assertThrottled(self.client.post('/api/login', json={'username': 'owner', 'password': 'secret'}))

    def test_collection_password(self):
        from fireshare import db
        from fireshare.models import Collection
        from werkzeug.security import generate_password_hash
        uuid = 'a' * 32
        with self.app.app_context():
            db.session.add(Collection(uuid=uuid, title='Locked', access='password',
                                      password_hash=generate_password_hash('right', method='pbkdf2:sha256')))
            db.session.commit()
        self.elsewhere(f'for _ in range(5): collection._throttle_record_failure("127.0.0.1", "{uuid}")')
        url = f'/api/collections/{uuid}/unlock'
        for _ in range(5):
            self.assertEqual(self.client.post(url, json={'password': 'wrong'}).status_code, 403)
        self.assertThrottled(self.client.post(url, json={'password': 'right'}))
        # A collection's failures do not lock anyone out of signing in.
        self.login()

    def test_video_password(self):
        # GHSA-5rh4-jch5-g8p5
        from fireshare import db
        from fireshare.models import VideoInfo
        from werkzeug.security import generate_password_hash
        locked, other = (self.add_video(name.encode(), f'a/{name}.mp4') for name in ('locked', 'other'))
        with self.app.app_context():
            VideoInfo.query.update({'password_hash': generate_password_hash('right', method='pbkdf2:sha256')})
            db.session.commit()
        self.elsewhere('for _ in range(5): video._unlock_throttle.record_failure('
                       f'video._unlock_limits("127.0.0.1", "{locked}"))')
        url = f'/api/video/{locked}/unlock'
        # Anything that isn't the password counts, not only a wrong one.
        for body in ({'password': 'wrong'}, {'password': 'wrong'}, {'password': ''}, {'password': 1}, {}):
            self.assertEqual(self.client.post(url, json=body).status_code, 403, body)
        self.assertThrottled(self.client.post(url, json={'password': 'right'}))
        self.assertFalse(self.client.get(f'/api/video/details/{locked}').get_json()['info']['session_unlocked'])
        # Another video still opens, and signing in is not locked.
        self.assertEqual(self.client.post(f'/api/video/{other}/unlock', json={'password': 'right'}).status_code, 200)
        self.login()

    def test_video_passwords_have_a_ceiling_across_videos(self):
        from fireshare import db
        from fireshare.models import VideoInfo
        from werkzeug.security import generate_password_hash
        locked = self.add_video(b'locked', 'a/locked.mp4')
        with self.app.app_context():
            VideoInfo.query.update({'password_hash': generate_password_hash('right', method='pbkdf2:sha256')})
            db.session.commit()
        self.elsewhere('for n in range(30): video._unlock_throttle.record_failure('
                       'video._unlock_limits("127.0.0.1", f"video{n}"))')
        self.assertThrottled(self.client.post(f'/api/video/{locked}/unlock', json={'password': 'right'}))

    def test_upload_token(self):
        self.login()
        secret = self.client.post('/api/account/upload-tokens', json={'name': 't'}).get_json()['token']['secret']
        self.elsewhere('for _ in range(15): upload_tokens._throttle.record_failure('
                       'upload_tokens._throttle_limits("127.0.0.1"))')

        def upload(token):
            return self.client.post('/api/upload/token', headers={'Authorization': f'Bearer {token}'})
        # A valid token forgets the failures before it.
        self.assertNotIn(upload(secret).status_code, (401, 429))
        for _ in range(16):
            self.assertEqual(upload('wrong').status_code, 401)
        self.elsewhere('for _ in range(14): upload_tokens._throttle.record_failure('
                       'upload_tokens._throttle_limits("127.0.0.1"))')
        self.assertThrottled(upload(secret))


if __name__ == '__main__':
    unittest.main()
