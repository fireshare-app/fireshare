"""Tests for the per-account storage limit: uploads count against the limit of the
account they are made as, alongside STORAGE_LIMIT_GB for the library.

Run from app/server, with the server's requirements installed:

    python -m unittest discover -s tests
"""
import io
import json
import os
from unittest import mock

from apptest import AppTestCase

GIB = 1024 ** 3
LIMIT_BYTES = 4096


class UserStorageTestCase(AppTestCase):
    def setUp(self):
        super().setUp()
        from fireshare.api import image, upload
        # The scans themselves don't run: a test adds the row a scan would make.
        self._patch(mock.patch.object(upload, 'Popen'))
        self._patch(mock.patch.object(image, 'Popen'))
        (self.data / 'config.json').write_text(json.dumps(self.config()))

    def config(self, default_gb=0):
        from fireshare.constants import DEFAULT_CONFIG
        import copy
        config = copy.deepcopy(DEFAULT_CONFIG)
        config['app_config']['default_user_storage_limit_gb'] = default_gb
        return config

    def set_default(self, limit_bytes):
        (self.data / 'config.json').write_text(json.dumps(self.config(limit_bytes / GIB)))

    def add_user(self, username='uploader', limit_bytes=None, admin=False):
        from fireshare import db
        from fireshare.models import User
        from werkzeug.security import generate_password_hash
        with self.app.app_context():
            user = User(username=username, admin=admin, permissions=json.dumps(['upload']),
                        password=generate_password_hash('secret', method='pbkdf2:sha256'),
                        storage_limit_bytes=limit_bytes)
            db.session.add(user)
            db.session.commit()
            return user.id

    def login_as(self, username):
        client = self.app.test_client()
        response = client.post('/api/login', json={'username': username, 'password': 'secret'})
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        return client

    def upload(self, client, data, name='clip.mp4'):
        return client.post('/api/upload', data={'file': (io.BytesIO(data), name)},
                           content_type='multipart/form-data')

    def chunk(self, client, part, total, file_size, data, check_sum='abc123', name='clip.mp4'):
        return client.post('/api/uploadChunked', data={
            'chunkPart': str(part), 'totalChunks': str(total), 'checkSum': check_sum,
            'fileSize': str(file_size), 'fileName': name, 'blob': (io.BytesIO(data), 'blob'),
        }, content_type='multipart/form-data')

    def scan(self, rel_path, user_id):
        """The row scan-video makes for an uploaded file."""
        from fireshare import db, util
        from fireshare.models import Video, VideoInfo
        file_path = self.videos / rel_path
        with self.app.app_context():
            video_id = util.video_id(file_path)
            db.session.add(Video(video_id=video_id, extension=file_path.suffix, path=rel_path, available=True,
                                 uploaded_by=user_id, scan_size=file_path.stat().st_size))
            db.session.add(VideoInfo(video_id=video_id, title='t', private=False))
            db.session.commit()
        return video_id

    def pending(self, user_id):
        from fireshare import user_storage
        with self.app.app_context():
            with user_storage._shared_state() as state:
                return user_storage._pending(state, user_id)


class AccountLimitTest(UserStorageTestCase):
    def test_uploads_are_refused_once_the_account_is_full(self):
        self.add_user(limit_bytes=LIMIT_BYTES)
        client = self.login_as('uploader')
        self.assertEqual(self.upload(client, b'a' * 3000).status_code, 201)
        response = self.upload(client, b'b' * 2000, 'second.mp4')
        self.assertEqual(response.status_code, 507)
        self.assertIn('of your 0.0 MB limit is free', response.get_data(as_text=True))
        self.assertEqual(sorted(os.listdir(self.videos / 'uploads')), ['clip.mp4'])

    def test_one_account_being_full_does_not_stop_another(self):
        self.add_user('full', limit_bytes=LIMIT_BYTES)
        self.add_user('other', limit_bytes=LIMIT_BYTES)
        self.assertEqual(self.upload(self.login_as('full'), b'a' * 4000).status_code, 201)
        self.assertEqual(self.upload(self.login_as('other'), b'b' * 4000, 'other.mp4').status_code, 201)

    def test_an_upload_counts_once_before_and_after_its_scan(self):
        user_id = self.add_user(limit_bytes=LIMIT_BYTES)
        client = self.login_as('uploader')
        self.assertEqual(self.upload(client, b'a' * 3000).status_code, 201)
        # Saved, not scanned yet: it is counted from the shared record.
        self.assertEqual(self.pending(user_id), 3000)
        self.scan('uploads/clip.mp4', user_id)
        # Scanned: the database counts it, and the record lets it go.
        self.assertEqual(self.pending(user_id), 0)
        self.assertEqual(self.upload(client, b'b' * 1000, 'fits.mp4').status_code, 201)
        self.assertEqual(self.upload(client, b'c' * 1000, 'toomuch.mp4').status_code, 507)

    def test_deleting_a_video_makes_room(self):
        user_id = self.add_user(limit_bytes=LIMIT_BYTES)
        client = self.login_as('uploader')
        self.assertEqual(self.upload(client, b'a' * 4000).status_code, 201)
        video_id = self.scan('uploads/clip.mp4', user_id)
        self.assertEqual(self.upload(client, b'b' * 1000, 'more.mp4').status_code, 507)
        from fireshare import db
        from fireshare.models import Video, VideoInfo
        with self.app.app_context():
            VideoInfo.query.filter_by(video_id=video_id).delete()
            Video.query.filter_by(video_id=video_id).delete()
            db.session.commit()
        os.remove(self.videos / 'uploads/clip.mp4')
        self.assertEqual(self.upload(client, b'b' * 1000, 'more.mp4').status_code, 201)

    def test_a_refused_upload_hands_its_room_back(self):
        user_id = self.add_user(limit_bytes=LIMIT_BYTES)
        client = self.login_as('uploader')
        # Not a type Fireshare takes, and a duplicate: neither is kept.
        self.assertEqual(self.upload(client, b'a' * 3000, 'notes.txt').status_code, 400)
        self.add_video(b'd' * 3000)
        self.assertEqual(self.upload(client, b'd' * 3000, 'copy.mp4').status_code, 409)
        self.assertEqual(self.pending(user_id), 0)
        self.assertEqual(self.upload(client, b'e' * 4000, 'real.mp4').status_code, 201)

    def test_images_count_too(self):
        user_id = self.add_user(limit_bytes=LIMIT_BYTES)
        client = self.login_as('uploader')
        self.assertEqual(self.upload(client, b'a' * 2000).status_code, 201)
        response = client.post('/api/upload/image', data={'file': (io.BytesIO(b'i' * 3000), 'shot.png')},
                               content_type='multipart/form-data')
        self.assertEqual(response.status_code, 507, response.get_data(as_text=True))
        response = client.post('/api/upload/image', data={'file': (io.BytesIO(b'i' * 500), 'shot.png')},
                               content_type='multipart/form-data')
        self.assertEqual(response.status_code, 201, response.get_data(as_text=True))
        # The request is counted with its multipart wrapping until the file is saved,
        # then as the file.
        self.assertEqual(self.pending(user_id), 2500)


class ChunkedAccountLimitTest(UserStorageTestCase):
    def test_part_one_turns_away_a_file_that_cannot_fit(self):
        self.add_user(limit_bytes=LIMIT_BYTES)
        client = self.login_as('uploader')
        self.assertEqual(self.chunk(client, 1, 3, LIMIT_BYTES * 2, b'a' * 1000).status_code, 507)
        self.assertFalse((self.videos / 'uploads').exists() and os.listdir(self.videos / 'uploads'))

    def test_parts_add_up_and_settle_as_one_file(self):
        user_id = self.add_user(limit_bytes=LIMIT_BYTES)
        client = self.login_as('uploader')
        self.assertEqual(self.chunk(client, 1, 2, 3000, b'a' * 1500).status_code, 202)
        self.assertEqual(self.pending(user_id), 1500)
        # Another upload meanwhile sees the room the first has taken.
        self.assertEqual(self.upload(client, b'x' * 3000, 'other.mp4').status_code, 507)
        self.assertEqual(self.chunk(client, 2, 2, 3000, b'b' * 1500).status_code, 201)
        self.assertEqual(self.pending(user_id), 3000)
        self.scan('uploads/clip.mp4', user_id)
        self.assertEqual(self.pending(user_id), 0)

    def test_a_part_sent_again_is_not_counted_twice(self):
        user_id = self.add_user(limit_bytes=LIMIT_BYTES)
        client = self.login_as('uploader')
        for _ in range(3):
            self.assertEqual(self.chunk(client, 1, 2, 3000, b'a' * 1500).status_code, 202)
        self.assertEqual(self.pending(user_id), 1500)

    def test_an_upload_that_goes_quiet_lets_its_room_go(self):
        from fireshare import user_storage
        user_id = self.add_user(limit_bytes=LIMIT_BYTES)
        client = self.login_as('uploader')
        self.assertEqual(self.chunk(client, 1, 2, 3000, b'a' * 1500).status_code, 202)
        self.assertEqual(self.upload(client, b'x' * 3000, 'other.mp4').status_code, 507)
        later = __import__('time').time() + user_storage._CHUNKED_HOLD_SECONDS + 1
        with mock.patch.object(user_storage.time, 'time', return_value=later):
            self.assertEqual(self.pending(user_id), 0)
            self.assertEqual(self.upload(client, b'x' * 3000, 'other.mp4').status_code, 201)

    def test_an_upload_that_carries_on_after_going_quiet_counts_its_parts_again(self):
        from fireshare import user_storage
        user_id = self.add_user(limit_bytes=LIMIT_BYTES)
        client = self.login_as('uploader')
        self.assertEqual(self.chunk(client, 1, 3, 3000, b'a' * 1000).status_code, 202)
        later = __import__('time').time() + user_storage._CHUNKED_HOLD_SECONDS + 1
        with mock.patch.object(user_storage.time, 'time', return_value=later):
            self.assertEqual(self.pending(user_id), 0)
            self.assertEqual(self.chunk(client, 2, 3, 3000, b'b' * 1000).status_code, 202)
            self.assertEqual(self.pending(user_id), 2000)

    def test_parts_past_the_limit_are_refused_and_let_go(self):
        user_id = self.add_user(limit_bytes=LIMIT_BYTES)
        client = self.login_as('uploader')
        self.assertEqual(self.chunk(client, 1, 3, 4000, b'a' * 2000).status_code, 202)
        self.assertEqual(self.chunk(client, 2, 3, 4000, b'b' * 3000).status_code, 507)
        self.assertEqual(self.pending(user_id), 0)


class WhichLimitTest(UserStorageTestCase):
    def test_the_default_applies_to_accounts_without_their_own(self):
        self.set_default(LIMIT_BYTES)
        self.add_user()
        self.assertEqual(self.upload(self.login_as('uploader'), b'a' * 5000).status_code, 507)

    def test_an_account_limit_of_zero_means_no_limit(self):
        self.set_default(LIMIT_BYTES)
        self.add_user(limit_bytes=0)
        self.assertEqual(self.upload(self.login_as('uploader'), b'a' * 5000).status_code, 201)

    def test_an_account_limit_overrides_the_default(self):
        self.set_default(LIMIT_BYTES)
        self.add_user(limit_bytes=LIMIT_BYTES * 2)
        self.assertEqual(self.upload(self.login_as('uploader'), b'a' * 5000).status_code, 201)

    def test_administrators_are_outside_the_default(self):
        self.set_default(LIMIT_BYTES)
        self.login()
        self.assertEqual(self.upload(self.client, b'a' * 5000).status_code, 201)

    def test_an_administrator_takes_a_limit_set_on_their_account(self):
        self.add_user('boss', limit_bytes=LIMIT_BYTES, admin=True)
        self.assertEqual(self.upload(self.login_as('boss'), b'a' * 5000).status_code, 507)

    def test_anonymous_public_uploads_have_no_account_limit(self):
        self.set_default(LIMIT_BYTES)
        response = self.client.post('/api/upload/public', data={'file': (io.BytesIO(b'a' * 5000), 'clip.mp4')},
                                    content_type='multipart/form-data')
        self.assertEqual(response.status_code, 201)

    def test_the_library_limit_still_applies(self):
        self.add_user(limit_bytes=LIMIT_BYTES * 10)
        with mock.patch.dict(self.app.config, {'STORAGE_LIMIT_GB': LIMIT_BYTES / GIB}):
            user_id = 2
            response = self.upload(self.login_as('uploader'), b'a' * 5000)
            self.assertEqual(response.status_code, 507)
            self.assertIn('of the', response.get_data(as_text=True))
            # Refused by the library's limit: the room in the account's goes back.
            self.assertEqual(self.pending(user_id), 0)


class TokenUploadLimitTest(UserStorageTestCase):
    def test_a_token_upload_counts_against_the_tokens_owner(self):
        self.add_user(limit_bytes=LIMIT_BYTES)
        client = self.login_as('uploader')
        created = client.post('/api/account/upload-tokens', json={'name': 'obs'})
        self.assertEqual(created.status_code, 201, created.get_data(as_text=True))
        token = created.json['token']['secret']
        anonymous = self.app.test_client()
        headers = {'Authorization': f'Bearer {token}'}
        ok = anonymous.post('/api/upload/token', headers=headers,
                            data={'file': (io.BytesIO(b'a' * 3000), 'clip.mp4')},
                            content_type='multipart/form-data')
        self.assertEqual(ok.status_code, 201, ok.get_data(as_text=True))
        full = anonymous.post('/api/upload/token', headers=headers,
                              data={'file': (io.BytesIO(b'b' * 3000), 'second.mp4')},
                              content_type='multipart/form-data')
        self.assertEqual(full.status_code, 507, full.get_data(as_text=True))


class ManageLimitsTest(UserStorageTestCase):
    def test_the_user_list_shows_usage_and_limits(self):
        self.set_default(10 * GIB)
        user_id = self.add_user()
        self.assertEqual(self.upload(self.login_as('uploader'), b'a' * 3000).status_code, 201)
        self.scan('uploads/clip.mp4', user_id)
        self.login()
        listed = self.client.get('/api/admin/users').json
        self.assertEqual(listed['default_storage_limit_bytes'], 10 * GIB)
        by_name = {u['username']: u['storage'] for u in listed['users']}
        self.assertEqual(by_name['uploader']['used_bytes'], 3000)
        self.assertEqual(by_name['uploader']['limit_bytes'], 10 * GIB)
        self.assertEqual(by_name['uploader']['limit_source'], 'default')
        self.assertIsNone(by_name['owner']['limit_bytes'])

    def test_an_administrator_sets_changes_and_clears_a_limit(self):
        user_id = self.add_user()
        self.login()
        put = lambda value: self.client.put(f'/api/admin/users/{user_id}', json={'storage_limit_gb': value})
        self.assertEqual(put(2.5).json['user']['storage']['limit_bytes'], int(2.5 * GIB))
        self.assertEqual(put(0).json['user']['storage']['limit_source'], 'unlimited')
        self.assertEqual(put(None).json['user']['storage']['limit_source'], 'default')
        self.assertEqual(put(-1).status_code, 400)
        self.assertEqual(put('lots').status_code, 400)

    def test_an_account_sees_its_own_usage(self):
        self.add_user(limit_bytes=LIMIT_BYTES)
        client = self.login_as('uploader')
        account = client.get('/api/folder-size').json['account']
        self.assertEqual(account['used_bytes'], 0)
        self.assertEqual(account['limit_bytes'], LIMIT_BYTES)

    def test_the_default_can_be_set_by_an_environment_variable(self):
        from fireshare import env_settings
        setting = env_settings.BY_VAR['DEFAULT_USER_STORAGE_LIMIT_GB']
        self.assertEqual(setting.read({'DEFAULT_USER_STORAGE_LIMIT_GB': '2.5'}), 2.5)
        self.assertEqual(env_settings.validate({'DEFAULT_USER_STORAGE_LIMIT_GB': '-1'}),
                         ["DEFAULT_USER_STORAGE_LIMIT_GB: '-1' is not 0 or more"])
