"""A Fireshare app in a temporary directory, for tests that go through the API.

Not a test module itself (unittest discovers test*.py); the test modules import it.
"""
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock


class AppTestCase(unittest.TestCase):
    """An app with empty media folders, a database, and an admin account that
    self.login() signs self.client in as."""

    env = {}

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='fireshare-test-')
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        # claim_sentinel() goes in the temp directory off Linux, and upload claims
        # go here on any system, so none is left in /dev/shm.
        self._patch(mock.patch.object(tempfile, 'tempdir', self.tmp))
        from fireshare import upload_claims
        self._patch(mock.patch.object(upload_claims, '_claim_dir', lambda: self.tmp))
        # The failed sign-ins and passwords too, so no test's count towards another's limit.
        from fireshare import failure_throttle
        self._patch(mock.patch.object(failure_throttle, '_store_dir', lambda: self.tmp))
        # The video locks and rebuild markers: their directory is set when util is
        # first imported, in the system temp directory, which other tests share.
        from fireshare import util
        self._patch(mock.patch.object(util, '_VIDEO_LOCK_DIR', Path(self.tmp, 'video-locks')))
        # Upload routes refuse a file ffprobe can't open as a real video
        # (api.upload._reject_unreadable, for GHSA-ccq4-hh84-9v79). Route tests here send
        # stand-in bytes, not real videos, so the check is bypassed; it is exercised for
        # real, with an ffmpeg present, in test_upload_security.
        # Upload routes refuse a file ffprobe can't open as a real video, by calling
        # util.get_media_info(path, formats=...) (api.upload._reject_unreadable, for
        # GHSA-ccq4-hh84-9v79). Route tests here send stand-in bytes, not real videos, so
        # that one call is stubbed to accept; every other get_media_info call runs for
        # real. The real check is exercised in test_upload_security, which restores it.
        self._real_get_media_info = util.get_media_info
        self._patch(mock.patch.object(
            util, 'get_media_info',
            lambda path, formats=None, _r=self._real_get_media_info:
                ([{'codec_type': 'video'}] if formats else _r(path))))
        # With S3_BUCKET set, the web app's timer starts `fireshare offload --due`:
        # never from a test, and no timer outlives the test that armed it.
        from fireshare import remote_storage
        remote_storage._reset_waker()
        self.due_runs = []
        self._patch(mock.patch.object(remote_storage, '_start_due_run', self._fake_due_run))
        self.addCleanup(remote_storage._reset_waker)
        # Live transcoding's sweep timer, likewise.
        from fireshare import live_transcode
        live_transcode._reset_sweeper()
        self.addCleanup(live_transcode._reset_sweeper)
        self.videos = Path(self.tmp, 'videos')
        self.images = Path(self.tmp, 'images')
        self.data = Path(self.tmp, 'data')
        env = {
            'DATA_DIRECTORY': str(self.data),
            'VIDEO_DIRECTORY': str(self.videos),
            'PROCESSED_DIRECTORY': os.path.join(self.tmp, 'processed'),
            'IMAGE_DIRECTORY': str(self.images),
            'ENVIRONMENT': 'test',
            'SECRET_KEY': 'test',
        }
        env.update(self.env)
        self._patch(mock.patch.dict(os.environ, env))
        self.app = self.make_app()
        from fireshare import db
        from fireshare.models import User
        from werkzeug.security import generate_password_hash
        with self.app.app_context():
            db.create_all()
            db.session.add(User(username='owner', admin=True,
                                password=generate_password_hash('secret', method='pbkdf2:sha256')))
            db.session.commit()
        self.client = self.app.test_client()

    def make_app(self):
        from fireshare import create_app
        app = create_app()
        app.config['TESTING'] = True
        return app

    def _fake_due_run(self):
        """Stands in for starting `fireshare offload --due`: a finished process."""
        self.due_runs.append(True)
        proc = mock.Mock()
        proc.wait.return_value = 0
        proc.poll.return_value = 0
        return proc

    def _patch(self, patcher):
        patcher.start()
        self.addCleanup(patcher.stop)

    def login(self):
        response = self.client.post('/api/login', json={'username': 'owner', 'password': 'secret'})
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))

    def add_user(self, name, permissions=(), admin=False):
        from fireshare import db
        from fireshare.models import User
        from werkzeug.security import generate_password_hash
        with self.app.app_context():
            user = User(username=name, admin=admin, permissions=json.dumps(list(permissions)),
                        password=generate_password_hash('secret', method='pbkdf2:sha256'))
            db.session.add(user)
            db.session.commit()
            return user.id

    def as_user(self, name):
        client = self.app.test_client()
        self.assertEqual(client.post('/api/login', json={'username': name, 'password': 'secret'}).status_code, 200)
        return client

    def add_video(self, content, path='clips/existing.mp4', private=False, duration=None, title='Existing title'):
        """A video in the library whose file holds `content`; returns its id."""
        from fireshare import db, util
        from fireshare.models import Video, VideoInfo
        file_path = self.videos / path
        file_path.parent.mkdir(parents=True, exist_ok=True)
        file_path.write_bytes(content)
        video_id = util.video_id(file_path)
        with self.app.app_context():
            db.session.add(Video(video_id=video_id, extension=file_path.suffix, path=path, available=True))
            db.session.add(VideoInfo(video_id=video_id, title=title, private=private,
                                     duration=duration))
            db.session.commit()
        return video_id

    def add_remote_object(self, media_type, media_id, name='original', size=1024):
        from fireshare import db
        from fireshare.models import RemoteObject
        with self.app.app_context():
            db.session.add(RemoteObject(media_type=media_type, media_id=media_id, name=name,
                                        key=f'{media_type}/{media_id}/{name}', size=size))
            db.session.commit()
