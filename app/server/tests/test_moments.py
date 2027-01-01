"""Tests for moments in videos: the ones editors add, and the ones comments make.

Run from app/server, with the server's requirements installed:

    python -m unittest discover -s tests
"""
import unittest

from test_comments import CommentsTestCase, V, W


class MomentsTestCase(CommentsTestCase):
    def setUp(self):
        super().setUp()
        self.uids['editor'] = self.add_user('editor', ['upload', 'edit_own'])
        self.add_video('c' * 32, 'editor')
        self.video = 'c' * 32

    def moments(self, name=None, video=None):
        r = self.as_(name).get(f'/api/video/{video or self.video}/moments')
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return r.get_json()

    def listed_moments(self, name=None, video=None):
        return [(m['at'], m['text'], m['name']) for m in self.moments(name, video)['moments']]

    def mark(self, who, at, text, status=201, video=None):
        r = self.as_(who).post(f'/api/video/{video or self.video}/moments', json={'at': at, 'text': text})
        self.assertEqual(r.status_code, status, r.get_data(as_text=True))
        return r.get_json(silent=True)


class SplitTest(unittest.TestCase):
    def test_a_time_at_the_start(self):
        from fireshare.moments import clock, split
        for text, want in (
            ('3:48 that dodge', (228, 'that dodge')),
            ('0:09 - wait for it', (9, 'wait for it')),
            ('1:02:03, the end', (3723, 'the end')),
            ('(3:48) that', (None, '(3:48) that')),
            ('that dodge at 3:48', (None, 'that dodge at 3:48')),
            ('3:48', (None, '3:48')), ('3:48 ...', (None, '3:48 ...')),
            ('3:75 no such time', (None, '3:75 no such time')),
            ('9:14pm was late', (None, '9:14pm was late')),
            ('0:05 two\nlines', (5, 'two\nlines')), ('', (None, '')),
        ):
            self.assertEqual(split(text), want, text)
        self.assertEqual(split('3:48 past the end', 30), (None, '3:48 past the end'))
        self.assertEqual([clock(s) for s in (0, 228.9, 3723)], ['0:00', '3:48', '1:02:03'])


class EditorsMomentsTest(MomentsTestCase):
    def test_who_may_add_change_and_remove(self):
        # mika may upload but not edit, so not even their own.
        for who in (None, 'kestrel', 'mika', 'mod'):
            self.mark(who, 3, 'no', status=403)
            self.assertFalse(self.moments(who)['can_add'])
        self.mark('mika', 3, 'no', status=403, video=V)
        m = self.mark('editor', 12.345, '  The   dodge ')
        self.assertEqual((m['kind'], m['at'], m['text'], m['name'], m['can_edit']), ('video', 12.35, 'The dodge', 'editor', True))
        self.mark('owner', 4, 'By an administrator')
        self.assertTrue(self.moments('editor')['can_add'])
        self.assertEqual(self.listed_moments(), [(4, 'By an administrator', 'owner'), (12.35, 'The dodge', 'editor')])
        self.assertFalse(any(m['can_edit'] for m in self.moments()['moments']))

        url = f"/api/moments/{m['id']}"
        self.assertEqual(self.as_('kestrel').put(url, json={'text': 'x'}).status_code, 403)
        self.assertEqual(self.as_('kestrel').delete(url).status_code, 403)
        r = self.as_('editor').put(url, json={'at': 2})
        self.assertEqual((r.get_json()['at'], r.get_json()['text']), (2, 'The dodge'))
        self.assertEqual(self.as_('editor').put(url, json={'text': ''}).status_code, 400)
        self.assertEqual(self.as_('editor').delete(url).status_code, 204)
        self.assertEqual(self.as_('editor').delete(url).status_code, 404)
        self.assertEqual(self.listed_moments(), [(4, 'By an administrator', 'owner')])

    def test_what_is_refused(self):
        from unittest import mock
        from fireshare import moments
        for at, text in ((-1, 'x'), (31, 'x'), ('3', 'x'), (True, 'x'), (None, 'x'), (float('nan'), 'x'),
                         (3, ''), (3, None), (3, 'x' * 101), (3, 7)):
            self.assertTrue(self.mark('editor', at, text, status=400)['message'])
        with mock.patch.object(moments, 'MAX_PER_VIDEO', 1):
            self.mark('editor', 3, 'one')
            self.mark('editor', 4, 'two', status=400)

    def test_a_shorter_video_leaves_out_what_was_cut(self):
        self.mark('editor', 5, 'kept')
        self.mark('editor', 25, 'cut')
        from fireshare import db
        from fireshare.models import VideoInfo
        with self.app.app_context():
            info = VideoInfo.query.filter_by(video_id=self.video).one()
            info.has_crop, info.end_time = True, 10
            db.session.commit()
        self.assertEqual(self.listed_moments(), [(5, 'kept', 'editor')])

    def test_they_follow_what_they_are_about(self):
        import json
        ids = [self.mark('editor', at, text)['id'] for at, text in ((5, 'early'), (20.5, 'late'))]

        def cut(**info):
            from fireshare import db
            from fireshare.models import VideoInfo
            with self.app.app_context():
                row = VideoInfo.query.filter_by(video_id=self.video).one()
                for name, value in {'has_crop': True, 'start_time': None, 'end_time': None, 'edit': None, **info}.items():
                    setattr(row, name, value)
                db.session.commit()
            return [(at, text) for at, text, _ in self.listed_moments()]
        self.assertEqual(cut(start_time=10, end_time=25), [(10.5, 'late')])
        # One that is cut can be changed, and is still where it was.
        r = self.as_('editor').put(f'/api/moments/{ids[0]}', json={'text': 'the start'}).get_json()
        self.assertEqual((r['at'], r['text']), (None, 'the start'))
        # One added now is about what plays there now, and so is a new time.
        self.mark('editor', 2, 'added')
        self.as_('editor').put(f'/api/moments/{ids[1]}', json={'at': 11, 'text': 'late'})
        self.assertEqual(cut(has_crop=False), [(5, 'the start'), (12, 'added'), (21, 'late')])
        edit = {'segments': [{'in': 18, 'out': 28, 'speed': 2}, {'in': 0, 'out': 10}],
                'transitions': [{'type': 'fade', 'duration': 1}], 'audio': None}
        self.assertEqual(cut(edit=json.dumps(edit)), [(1.5, 'late'), (9, 'the start')])
        self.mark('editor', 4, 'in the second')
        self.assertEqual(cut(has_crop=False)[0], (0, 'in the second'))

    def test_at_the_very_end(self):
        from fireshare import db
        from fireshare.models import VideoInfo
        with self.app.app_context():
            VideoInfo.query.filter_by(video_id=self.video).one().duration = 29.126
            db.session.commit()
        self.mark('editor', 29.126, 'the end')
        self.assertEqual(self.listed_moments(), [(29.126, 'the end', 'editor')])

    def test_a_password_keeps_them(self):
        from fireshare import db
        from fireshare.models import VideoInfo
        with self.app.app_context():
            VideoInfo.query.filter_by(video_id=self.video).one().password_hash = 'x'
            db.session.commit()
        self.assertEqual(self.as_(None).get(f'/api/video/{self.video}/moments').status_code, 403)
        self.assertEqual(self.as_(None).get(f'/api/video/{self.video}/context').status_code, 403)
        self.assertEqual(self.as_(None).get('/api/video/nope/moments').status_code, 404)

    def test_an_account_that_goes_leaves_its_moments(self):
        self.mark('editor', 5, 'kept')
        from fireshare import account_rows, db
        with self.app.app_context():
            account_rows.forget(self.uids['editor'])
            db.session.commit()
        self.assertEqual(self.listed_moments(), [(5, 'kept', None)])


class CommentMomentsTest(MomentsTestCase):
    def test_a_comment_that_starts_with_a_time(self):
        c = self.say('kestrel', '0:12 that dodge')
        self.assertEqual((c['moment'], c['text']), (12, '0:12 that dodge'))
        self.assertIsNone(self.say('kestrel', 'that dodge at 0:12')['moment'])
        self.assertIsNone(self.say('mika', '0:05 a reply', parent_id=c['id'])['moment'])
        self.mark('owner', 3, 'Start', video=V)
        got = self.moments('kestrel', V)['moments']
        self.assertEqual([(m['kind'], m['at'], m['text'], m['name'], m['can_edit']) for m in got],
                         [('video', 3, 'Start', 'owner', False), ('comment', 12, 'that dodge', 'kestrel', True)])
        self.assertEqual(got[1]['id'], c['id'])

        # Changing the comment changes the moment, and deleting it takes it away.
        self.as_('kestrel').put(f"/api/comments/{c['id']}", json={'text': '0:14 that dodge'})
        self.assertEqual(self.listed_moments(video=V)[1][0], 14)
        self.as_('kestrel').delete(f"/api/comments/{c['id']}")
        self.assertEqual(self.listed_moments(video=V), [(3, 'Start', 'owner')])

    def test_tagging_one_with_at(self):
        self.assertEqual(self.say('kestrel', 'nice', at=9.8)['text'], '0:09 nice')
        # One that has a time keeps it.
        self.assertEqual(self.say('kestrel', '0:04 nice', at=9)['text'], '0:04 nice')
        self.say('kestrel', 'nice', at=31, status=400)
        self.say('kestrel', 'nice', at='9', status=400)
        self.say('kestrel', '', at=9, status=400)
        self.assertEqual([m[0] for m in self.listed_moments(video=V)], [4, 9])

    def test_with_comments_off_only_the_videos_own_are_left(self):
        self.say('kestrel', '0:12 that dodge')
        self.mark('owner', 3, 'Start', video=V)
        self.set_community(comments=False)
        self.assertEqual(self.listed_moments(video=V), [(3, 'Start', 'owner')])

    def test_a_guests(self):
        self.set_community(guests_can_comment=True)
        self.say(None, '0:03 hi', name='Wren')
        self.assertEqual(self.listed_moments(video=V), [(3, 'hi', 'Wren')])
        self.assertTrue(self.moments(None, V)['moments'][0]['can_edit'])
        self.assertFalse(self.moments('kestrel', V)['moments'][0]['can_edit'])


if __name__ == '__main__':
    unittest.main()
