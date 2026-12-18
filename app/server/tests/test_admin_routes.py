"""Tests for who may reach the File Manager's admin routes, and for creating and
deleting media folders through them.

Run from app/server, with the server's requirements installed:

    python -m unittest discover -s tests
"""
import json

from apptest import AppTestCase

# Every route that admits administrators only, with the demo-mode exception that
# admin_required keeps (see api/decorators.py).
ADMIN_ROUTES = [
    ('GET', '/api/admin/files'),
    ('POST', '/api/admin/files/bulk-delete'),
    ('POST', '/api/admin/files/bulk-move'),
    ('POST', '/api/admin/folders/create'),
    ('POST', '/api/admin/folders/delete'),
    ('POST', '/api/admin/files/bulk-remove-transcodes'),
    ('POST', '/api/admin/files/bulk-remove-crop'),
    ('POST', '/api/admin/files/bulk-set-privacy'),
    ('POST', '/api/admin/files/bulk-set-password'),
    ('POST', '/api/admin/files/bulk-remove-password'),
    ('POST', '/api/admin/files/bulk-rename'),
    ('GET', '/api/admin/files/orphaned-derived'),
    ('POST', '/api/admin/files/cleanup-orphaned-derived'),
    ('GET', '/api/admin/image-files'),
    ('POST', '/api/admin/image-files/bulk-delete'),
    ('POST', '/api/admin/image-files/bulk-move'),
    ('POST', '/api/admin/image-files/bulk-set-privacy'),
    ('POST', '/api/admin/image-files/bulk-rename'),
    ('POST', '/api/admin/image-folders/create'),
    ('POST', '/api/admin/image-folders/delete'),
    ('POST', '/api/admin/files/bulk-set-uploader'),
    ('POST', '/api/admin/image-files/bulk-set-uploader'),
    ('GET', '/api/admin/uploaders'),
]

# Of those, the ones the demo account may never use, admin bypass or not.
DEMO_RESTRICTED = {
    '/api/admin/files/bulk-delete',
    '/api/admin/files/bulk-move',
    '/api/admin/files/bulk-remove-transcodes',
    '/api/admin/files/cleanup-orphaned-derived',
    '/api/admin/image-files/bulk-delete',
    '/api/admin/image-files/bulk-move',
    '/api/admin/files/bulk-set-uploader',
    '/api/admin/image-files/bulk-set-uploader',
}


class _AccountsTest(AppTestCase):
    def add_user(self, username, password='hunter22', admin=False):
        from fireshare import db
        from fireshare.models import User
        from werkzeug.security import generate_password_hash
        with self.app.app_context():
            db.session.add(User(username=username, admin=admin,
                                password=generate_password_hash(password, method='pbkdf2:sha256')))
            db.session.commit()

    def login_as(self, username, password='hunter22'):
        response = self.client.post('/api/login', json={'username': username, 'password': password})
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))

    def call(self, method, route):
        if method == 'GET':
            return self.client.get(route)
        return self.client.post(route, json={})


class AdminGateTest(_AccountsTest):
    def test_a_visitor_is_asked_to_sign_in(self):
        for method, route in ADMIN_ROUTES:
            with self.subTest(route=route):
                self.assertEqual(self.call(method, route).status_code, 401)

    def test_a_member_is_refused(self):
        self.add_user('member')
        self.login_as('member')
        for method, route in ADMIN_ROUTES:
            with self.subTest(route=route):
                response = self.call(method, route)
                self.assertEqual(response.status_code, 403)
                self.assertEqual(response.get_data(as_text=True), 'Admin access required.')

    def test_an_admin_gets_past_the_gate(self):
        self.login()
        for method, route in ADMIN_ROUTES:
            with self.subTest(route=route):
                self.assertNotIn(self.call(method, route).status_code, (401, 403))


class DemoModeGateTest(_AccountsTest):
    """The read-only demo instance lets any signed-in account through the admin
    gate, and demo_restrict then turns the demo account away from what changes things."""

    def setUp(self):
        super().setUp()
        self.app.config['DEMO_MODE'] = True

    def test_a_member_gets_past_the_gate(self):
        self.add_user('member')
        self.login_as('member')
        for method, route in ADMIN_ROUTES:
            with self.subTest(route=route):
                self.assertNotIn(self.call(method, route).status_code, (401, 403))

    def test_the_demo_account_is_kept_from_changes(self):
        self.add_user('demo')
        self.login_as('demo')
        for method, route in ADMIN_ROUTES:
            with self.subTest(route=route):
                response = self.call(method, route)
                if route in DEMO_RESTRICTED:
                    self.assertEqual(response.status_code, 403)
                    self.assertEqual(response.get_data(as_text=True), 'This action is disabled in demo mode.')
                else:
                    self.assertNotIn(response.status_code, (401, 403))


class _FolderRoutesTest(AppTestCase):
    media_type = 'video'
    create_route = '/api/admin/folders/create'
    delete_route = '/api/admin/folders/delete'

    def setUp(self):
        super().setUp()
        self.root = self.videos if self.media_type == 'video' else self.images
        self.root.mkdir(parents=True, exist_ok=True)
        self.login()

    def create(self, name):
        return self.client.post(self.create_route, json={'name': name})

    def delete(self, *names):
        return self.client.post(self.delete_route, json={'folders': list(names)})

    def errors(self, response):
        return {e['folder']: e['error'] for e in response.get_json()['errors']}

    def test_a_folder_is_created_in_the_root(self):
        response = self.create('  clips  ')
        self.assertEqual(response.status_code, 201, response.get_data(as_text=True))
        self.assertTrue((self.root / 'clips').is_dir())

    def test_a_name_is_required(self):
        self.assertEqual(self.create('   ').status_code, 400)

    def test_names_that_leave_the_root_or_hide_are_refused(self):
        for name in ('a/b', 'a\\b', '.hidden', '..'):
            with self.subTest(name=name):
                self.assertEqual(self.create(name).status_code, 400)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_an_existing_folder_is_a_conflict(self):
        (self.root / 'clips').mkdir()
        self.assertEqual(self.create('clips').status_code, 409)

    def test_an_empty_folder_is_deleted(self):
        (self.root / 'old').mkdir()
        response = self.delete('old')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()['deleted'], ['old'])
        self.assertFalse((self.root / 'old').exists())

    def test_what_may_not_be_deleted_is_reported(self):
        (self.root / 'full').mkdir()
        (self.root / 'full' / 'thing.bin').write_bytes(b'x')
        (self.root / 'uploads').mkdir()
        response = self.delete('full', 'uploads', 'Public Uploads', 'missing', '../x')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()['deleted'], [])
        self.assertEqual(self.errors(response), {
            'full': 'Folder is not empty',
            'uploads': 'Cannot delete protected folder',
            'Public Uploads': 'Cannot delete protected folder',
            'missing': 'Folder not found',
            '../x': 'Invalid folder name',
        })
        self.assertTrue((self.root / 'full').is_dir())
        self.assertTrue((self.root / 'uploads').is_dir())

    def test_the_protected_folders_follow_the_settings(self):
        path = self.data / 'config.json'
        config = json.loads(path.read_text())
        config['app_config']['admin_upload_folder_name'] = 'Inbox'
        path.write_text(json.dumps(config))
        (self.root / 'uploads').mkdir()
        (self.root / 'inbox').mkdir()
        response = self.delete('uploads', 'inbox')
        self.assertEqual(response.get_json()['deleted'], ['uploads'])
        self.assertEqual(self.errors(response), {'inbox': 'Cannot delete protected folder'})

    def test_a_folder_list_is_required(self):
        self.assertEqual(self.delete().status_code, 400)


class VideoFolderRoutesTest(_FolderRoutesTest):
    pass


class ImageFolderRoutesTest(_FolderRoutesTest):
    media_type = 'image'
    create_route = '/api/admin/image-folders/create'
    delete_route = '/api/admin/image-folders/delete'


class ImageFolderRoutesWithoutImagesTest(_AccountsTest):
    env = {'IMAGE_DIRECTORY': ''}

    def test_they_answer_that_images_are_not_set_up(self):
        self.login()
        for route in ('/api/admin/image-folders/create', '/api/admin/image-folders/delete'):
            with self.subTest(route=route):
                self.assertEqual(self.client.post(route, json={'name': 'x'}).status_code, 503)


if __name__ == '__main__':
    import unittest
    unittest.main()
