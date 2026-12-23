"""Tests for turning a file Fireshare made into a library video (library_video.add), as
clips, edits saved as new videos and montages do. The scan it starts runs here in place
of the background process, through the same command line.

Run from app/server, with the server's requirements installed:

    python -m unittest discover -s tests
"""
from pathlib import Path
from unittest import mock

from apptest import AppTestCase


# What ffprobe says of a playable file. Without it the scan waits a minute to try again.
MEDIA_INFO = [{'codec_type': 'video', 'codec_name': 'h264', 'width': 1280, 'height': 720, 'duration': '5.0',
               'r_frame_rate': '60/1', 'avg_frame_rate': '60/1'}]


class LibraryVideoTest(AppTestCase):
    def setUp(self):
        super().setUp()
        self.context = self.app.app_context()
        self.context.push()
        self.addCleanup(self.context.pop)
        from fireshare.models import User
        self.owner = User.query.filter_by(username='owner').one()

    def made(self, content=b'made'):
        path = Path(self.tmp, 'render.mp4')
        path.write_bytes(content)
        return path

    def add(self, made, scan=None, **kwargs):
        """library_video.add, with scan-video run in place, or with `scan` standing in."""
        from fireshare import cli, library_video, util
        from fireshare.api import upload

        def run(cmd, **_):
            self.assertEqual(cmd[:2], ['fireshare', 'scan-video'])
            result = self.app.test_cli_runner().invoke(cli.cli, cmd[1:])
            self.assertIsNone(result.exception, result.output)
            process = mock.Mock(pid=1)
            process.poll.return_value = 0
            return process

        kwargs = {'user': self.owner, 'title': 'My clip', 'folder': 'clips', **kwargs}
        with mock.patch.object(upload, 'Popen', scan or run), \
                mock.patch.object(cli, 'create_app', return_value=self.app), \
                mock.patch.object(util, 'get_media_info', return_value=MEDIA_INFO), \
                mock.patch.object(util, 'create_poster'):
            return library_video.add(made, **kwargs)

    def files(self):
        return sorted(p.relative_to(self.videos).as_posix() for p in self.videos.glob('**/*') if p.is_file())

    def test_it_is_listed_with_what_it_was_made_from(self):
        from fireshare.models import Video
        made = self.made()
        video_id = self.add(made, source_kind='vod', source_id='abc', source_start=12.5)
        video = Video.query.filter_by(video_id=video_id).one()
        self.assertEqual((video.source_kind, video.source_id, video.source_start), ('vod', 'abc', 12.5))
        self.assertEqual((video.uploaded_by, video.info.title), (self.owner.id, 'My clip'))
        self.assertEqual(self.files(), ['clips/My-clip.mp4'])
        self.assertFalse(made.exists())

    def test_it_starts_as_open_as_the_video_it_came_from(self):
        from fireshare import db
        from fireshare.models import CustomTag, GameMetadata, Video, VideoGameLink, VideoInfo, VideoTagLink
        sources = {}
        tag, game = CustomTag(name='clutch'), GameMetadata(steamgriddb_id=7, name='Game')
        db.session.add_all([tag, game])
        db.session.commit()
        for private in (True, False):
            source = self.add_video(b'source %d' % private, f'clips/source{private}.mp4', private=private)
            VideoInfo.query.filter_by(video_id=source).update({'password_hash': 'hash'})
            db.session.add_all([VideoTagLink(video_id=source, tag_id=tag.id),
                                VideoGameLink(video_id=source, game_id=game.id)])
            db.session.commit()
            sources[private] = source
        for private, source in sources.items():
            made = self.add(self.made(b'cut %d' % private), copy_from=source)
            video = Video.query.filter_by(video_id=made).one()
            self.assertEqual((video.info.private, video.info.password_hash), (private, 'hash'))
            self.assertEqual([t.tag_id for t in VideoTagLink.query.filter_by(video_id=made)], [tag.id])
            self.assertEqual([g.game_id for g in VideoGameLink.query.filter_by(video_id=made)], [game.id])
        kept = self.add(self.made(b'mine'), copy_from=sources[False], private=True)
        self.assertTrue(Video.query.filter_by(video_id=kept).one().info.private)

    def test_a_taken_name_gets_a_new_one(self):
        self.add(self.made(b'one'))
        self.add(self.made(b'two'))
        files = self.files()
        self.assertEqual(len(files), 2)
        self.assertEqual((self.videos / 'clips/My-clip.mp4').read_bytes(), b'one')

    def test_nothing_is_left_when_it_is_not_listed(self):
        from fireshare import library_video, upload_claims
        ended = mock.Mock(pid=1)
        ended.poll.return_value = 1
        still = mock.Mock(pid=1)
        still.poll.return_value = None
        for process, wait in ((ended, 60), (still, 0)):
            made = self.made()
            with self.assertRaises(library_video.LibraryVideoError):
                self.add(made, scan=lambda *a, process=process, **k: process, wait=wait)
            self.assertEqual((self.files(), made.exists()), ([], False))
            self.assertFalse(upload_claims.is_claimed(self.videos / 'clips/My-clip.mp4'))
        still.terminate.assert_called_once()

    def test_refusals_start_no_scan(self):
        from fireshare import library_video, storage_usage, trash
        from flask import Response
        self.add_video(b'here')
        gone = self.add_video(b'trashed', 'clips/trashed.mp4')
        from fireshare.models import Video
        trash.trash(Video.query.filter_by(video_id=gone).one())
        before = self.files()
        scan = mock.Mock()
        for content, kwargs, status in ((b'here', {}, 409), (b'trashed', {}, 409), (b'new', {'folder': '../out'}, 400),
                                        (b'new', {'folder': '.fireshare-trash'}, 400)):
            with self.assertRaises(library_video.LibraryVideoError) as refused:
                self.add(self.made(content), scan=scan, **kwargs)
            self.assertEqual(refused.exception.status, status, (content, kwargs))
        with mock.patch.object(storage_usage, 'check_room', return_value=Response('Full.', status=507)), \
                self.assertRaises(library_video.LibraryVideoError) as refused:
            self.add(self.made(b'new'), scan=scan)
        self.assertEqual((refused.exception.status, str(refused.exception)), (507, 'Full.'))
        scan.assert_not_called()
        self.assertEqual(self.files(), before)

    def test_file_names(self):
        from fireshare.library_video import NAME_BYTES, file_name
        self.assertEqual(file_name('../../etc/passwd').count('/'), 0)
        for title in ('', '...', None, '/'):
            self.assertEqual(file_name(title), 'clip.mp4', title)
        # The scan passes over a name that looks like one of its old transcodes.
        self.assertEqual(file_name('ace-1080p'), 'ace-1080p-clip.mp4')
        self.assertLessEqual(len(file_name('\u00e9' * 400).encode()), NAME_BYTES + 4)
