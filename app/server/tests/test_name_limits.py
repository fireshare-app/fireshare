"""Tests for how long usernames and display names may be (permissions.py), and that accounts
from before those limits keep working.

Run from app/server, with the server's requirements installed:

    python -m unittest discover -s tests
"""
import unittest

from apptest import AppTestCase


class NameLimitsTest(AppTestCase):
    def test_a_new_account_needs_five_to_twenty(self):
        from fireshare import permissions as perms
        for name in ('', 'a', 'four', 'a' * 21, '-five-', 'fi ve'):
            self.assertIsNotNone(perms.username_error(name), name)
        for name in ('fiver', ' fiver ', 'a' * 20):
            self.assertIsNone(perms.username_error(name), name)

    def test_a_display_name_needs_three_to_thirty_two(self):
        from fireshare import permissions as perms
        for name in ('ab', ' ab ', 'x' * 33):
            self.assertIsNotNone(perms.display_name_error(name), name)
        for name in (None, '', '  ', 'abc', 'x' * 32, '\u00e9\u00e9\u00e9'):
            self.assertIsNone(perms.display_name_error(name), name)

    def test_an_administrator_is_held_to_them_too(self):
        self.login()
        make = lambda **body: self.client.post('/api/admin/users', json={'invite': True, 'permissions': [], **body})
        self.assertEqual(make(username='four').status_code, 400)
        self.assertEqual(make(username='fiver', display_name='ab').status_code, 400)
        made = make(username='fiver', display_name='Fay')
        self.assertEqual(made.status_code, 201, made.get_data(as_text=True))
        path = f"/api/admin/users/{made.get_json()['user']['id']}"
        self.assertEqual(self.client.put(path, json={'display_name': 'x' * 33, 'admin': True}).status_code, 400)
        self.assertEqual(self.client.put(path, json={'display_name': ''}).status_code, 200)

    def test_accounts_from_before_keep_their_names(self):
        from fireshare import db
        from fireshare.models import User
        with self.app.app_context():
            for name, shown in (('al', 'Al'), ('b' * 32, 'B' * 64)):
                self.add_user(name)
                User.query.filter_by(username=name).one().display_name = shown
            db.session.commit()
        for name, shown in (('al', 'Al'), ('b' * 32, 'B' * 64)):
            client = self.as_user(name)
            self.assertEqual(client.get(f'/api/users/{name}/profile').status_code, 200)
            save = lambda **body: client.put('/api/account/profile', json=body)
            kept = save(display_name=shown, bio='Hello')
            self.assertEqual((kept.status_code, kept.get_json()['display_name']), (200, shown))
            refused = save(display_name='ab')
            self.assertEqual((refused.status_code, refused.get_json()['field']), (400, 'display_name'))
            self.assertEqual(save(display_name='Longer').get_json()['display_name'], 'Longer')

    def test_a_posters_username_follows_them(self):
        from fireshare import permissions as perms
        from fireshare.poster_profiles import _free_username
        with self.app.app_context():
            for name in ('Al', 'Bilbo', 'A very long name that goes on', '\u6771\u4eac', ''):
                self.assertIsNone(perms.username_error(_free_username(name)), name)
            self.assertEqual(_free_username('Al'), 'al-member')


if __name__ == '__main__':
    unittest.main()
