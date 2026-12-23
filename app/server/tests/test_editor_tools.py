"""Tests for the editor's frame, speed, text and montage: what an edit list may hold of
them, the render they ask ffmpeg for, and the routes behind them. ffmpeg is stood in for
here; test_video_editor renders them for real where it is installed.

Run from app/server, with the server's requirements installed:

    python -m unittest discover -s tests
"""
import io
import json
import re
import unittest
from unittest import mock

from PIL import Image

from fireshare import edit_text, video_edit

import test_save_as_new as saving
from test_save_as_new import edit

ENCODER = video_edit.render_encoders(False, False)[0]
FULL_HD = (1920, 1080)


def normalize(spec, duration=60, tracks=2, size=FULL_HD, **more):
    return video_edit.normalize(spec, duration, tracks, size=size, **more)


def graph_of(cmd):
    return cmd[cmd.index('-filter_complex') + 1]


def command(spec, **more):
    options = {'video_index': 0, 'audio_tracks': 2, 'default_audio': 0, 'encoder': ENCODER, 'framerate': '60/1',
               'size': FULL_HD, **more}
    return video_edit.render_command('in.mp4', 'out.mp4', spec, **options)


class EditListTest(unittest.TestCase):
    def test_an_edit_without_them_is_kept_as_it_was(self):
        spec = edit((1, 5), (6, 9))
        spec['segments'][0].update(speed=1, focus=0.5, source=None)
        spec.update(frame={'shape': '16:9', 'mode': 'fill'}, texts=[])
        self.assertEqual(normalize(spec), normalize(edit((1, 5), (6, 9))))
        self.assertEqual(set(normalize(spec)), {'segments', 'transitions', 'audio'})
        self.assertEqual(set(normalize(spec)['segments'][0]), {'id', 'name', 'in', 'out', 'audio'})

    def test_speed_changes_the_length_and_what_a_transition_may_take(self):
        spec = edit((0, 4), (10, 14))
        spec['segments'][0]['speed'] = 0.5
        spec['segments'][1]['speed'] = 4
        self.assertEqual(video_edit.output_duration(normalize(spec)), 8 + 1 - 0.5)
        spec['transitions'] = [{'type': 'fade', 'duration': 0.6}]  # more than half of one second
        with self.assertRaises(video_edit.EditError):
            normalize(spec)

    def test_what_is_no_longer_a_plain_crop(self):
        self.assertTrue(video_edit.is_crop(normalize(edit((1, 5)))))
        for change in ({'frame': {'shape': '1:1'}}, {'texts': [{'text': 'Hi'}]}):
            self.assertFalse(video_edit.is_crop(normalize({**edit((1, 5)), **change})), change)
        spec = edit((1, 5))
        spec['segments'][0]['speed'] = 2
        self.assertFalse(video_edit.is_crop(normalize(spec)))

    def test_refused(self):
        def segment(**fields):
            spec = edit((1, 5))
            spec['segments'][0].update(fields)
            return spec
        for spec in (segment(speed=0.1), segment(speed=5), segment(speed='fast'), segment(focus='left'),
                     segment(source='gone'), {**edit((1, 5)), 'frame': {'shape': '3:2'}},
                     {**edit((1, 5)), 'frame': {'shape': '1:1', 'mode': 'stretch'}},
                     {**edit((1, 5)), 'texts': [{'text': 'x', 'color': 'red;'}]},
                     {**edit((1, 5)), 'texts': [{'text': 'x' * 301}]},
                     {**edit((1, 5)), 'texts': [{'text': 'x'}] * 31},
                     {**edit((1, 5)), 'texts': [{'start': 1}]}):
            with self.assertRaises(video_edit.EditError, msg=spec):
                normalize(spec)

    def test_the_size_a_shape_comes_out_at(self):
        def size(shape, of=FULL_HD):
            return video_edit.frame_size(normalize({**edit((1, 5)), 'frame': {'shape': shape}}, size=of), of)
        self.assertEqual([size(s) for s in ('9:16', '1:1', '4:5')], [(1080, 1920), (1080, 1080), (1080, 1350)])
        self.assertEqual(size('16:9', (3440, 1440)), (2560, 1440))
        self.assertEqual(size('9:16', (7680, 4320)), (2160, 3840))
        self.assertEqual(size('16:9', (1366, 768)), (1366, 768))  # its own shape, near enough: left alone

    def test_a_text_past_the_end_is_left_out(self):
        spec = {**edit((0, 5)), 'texts': [{'text': 'in', 'start': 4, 'end': 9}, {'text': 'out', 'start': 6, 'end': 9},
                                          {'text': '  ', 'start': 0, 'end': 3}]}
        [text] = normalize(spec)['texts']
        self.assertEqual((text['text'], text['start'], text['end'], text['color'], text['fade']), ('in', 4, 5, '#FFFFFF', True))

    def test_a_segment_saved_by_itself_keeps_the_texts_over_it(self):
        spec = {**edit((0, 10), (20, 30)), 'texts': [{'text': 'first', 'start': 1, 'end': 3}, {'text': 'both', 'start': 8, 'end': 12}]}
        spec = normalize(spec)  # the second plays from 9.5
        self.assertEqual([(t['text'], t['start'], t['end']) for t in video_edit.only(spec, 0)['texts']], [('first', 1, 3), ('both', 8, 10)])
        self.assertEqual([(t['text'], t['start'], t['end']) for t in video_edit.only(spec, 1)['texts']], [('both', 0, 2.5)])

    def test_the_way_a_phone_was_held(self):
        self.assertEqual(video_edit.stream_size({'width': 1920, 'height': 1080}), FULL_HD)
        self.assertEqual(video_edit.stream_size({'width': 1920, 'height': 1080, 'side_data_list': [{'rotation': -90}]}), (1080, 1920))
        self.assertEqual(video_edit.stream_size({'width': 1920, 'height': 1080, 'tags': {'rotate': '180'}}), FULL_HD)


class RenderCommandTest(unittest.TestCase):
    def test_speed(self):
        spec = edit((0, 4), (10, 14))
        spec['segments'][0]['speed'] = 0.25
        spec['transitions'] = [{'type': 'cut'}]
        cmd = command(normalize(spec))
        graph = graph_of(cmd)
        self.assertIn('setpts=(PTS-STARTPTS)/0.25,fps=60/1', graph)
        self.assertIn(f'trim=end_frame={16 * 60}', graph)
        self.assertIn('atempo=0.5,atempo=0.5,apad,atrim=end=16.000000', graph)
        self.assertEqual(graph.count('atempo'), 2)  # the other one plays as it is
        self.assertEqual(cmd[cmd.index('-t') + 1], '4.100000')  # four seconds of the file, and a little
        self.assertEqual([video_edit._tempo(s) for s in (1, 1.5, 4)], ['', 'atempo=1.5,', 'atempo=2,atempo=2,'])

    def test_every_segment_keeps_the_frame_rate(self):
        # setpts drops it in ffmpeg 7.0 and 7.1: a fade then fails, and cuts come out at 25 fps.
        for speed in (1, 2):
            for transition in ({'type': 'cut'}, {'type': 'fade', 'duration': 0.5}):
                with self.subTest(speed=speed, transition=transition['type']):
                    spec = edit((0, 4), (5, 9))
                    spec['segments'][0]['speed'] = speed
                    spec['transitions'] = [transition]
                    graph = graph_of(command(normalize(spec)))
                    self.assertEqual(graph.count('setpts=PTS-STARTPTS,fps=60/1,'), 2)

    def test_a_frame_filled_around_its_focus_or_fitted_over_a_blur(self):
        spec = {**edit((0, 4)), 'frame': {'shape': '9:16', 'mode': 'fill'}}
        spec['segments'][0]['focus'] = 0.61
        graph = graph_of(command(normalize(spec)))
        self.assertIn("x='clip(iw*0.6100-ow/2,0,iw-ow)'", graph)
        self.assertIn('scale=1080:1920', graph)
        self.assertNotIn('gblur', graph)
        spec['frame']['mode'] = 'fit'
        graph = graph_of(command(normalize(spec)))
        self.assertIn('gblur', graph)
        self.assertIn('overlay=(W-w)/2:(H-h)/2', graph)

    def test_text_is_laid_over_for_its_time(self):
        spec = normalize({**edit((0, 9)), 'texts': [{'text': 'Hi', 'start': 2, 'end': 5}]})
        cmd = command(spec, text_images=[('t.png', 10, 20)])
        graph = graph_of(cmd)
        self.assertEqual(cmd[cmd.index('-loop'):cmd.index('-loop') + 8], ['-loop', '1', '-framerate', '60/1', '-t', '3.000000', '-i', 't.png'])
        self.assertIn('[1:v]trim=end=3.000000', graph)
        self.assertIn('setpts=PTS-STARTPTS+2.000000/TB', graph)
        self.assertIn("overlay=10:20:eof_action=pass:format=yuv420:enable='between(t,2.000000,5.000000)'", graph)
        self.assertIn('fade=t=out:st=2.700:d=0.300:alpha=1', graph)

    def test_a_montage_reads_each_file_and_fits_them_together(self):
        spec = edit((0, 4), (1, 3), (2, 6), audio={'mode': 'one', 'one': 1})
        spec['segments'][1]['source'] = 'other'
        spec['segments'][2]['source'] = 'silent'
        spec['transitions'] = [{'type': 'cut'}] * 2
        spec = normalize(spec, others={'other': 10, 'silent': 10})
        others = {'other': {'path': 'tall.mp4', 'video_index': 1, 'audio_tracks': 3, 'default_audio': 2, 'size': (1080, 1920), 'tonemap': 'MAP'},
                  'silent': {'path': 'silent.mp4', 'video_index': 0, 'audio_tracks': 0, 'default_audio': 0, 'size': (1280, 720), 'tonemap': None}}
        cmd = command(spec, others=others)
        graph = graph_of(cmd)
        self.assertEqual([cmd[n + 1] for n, part in enumerate(cmd) if part == '-i'], ['in.mp4', 'tall.mp4', 'silent.mp4'])
        self.assertIn('[1:1]settb', graph)
        self.assertIn(',MAP,format=yuv420p,split', graph)         # another shape: over a blurred copy of itself
        self.assertIn('scale=1920:1080,setsar=1,format=yuv420p[v2]', graph)
        self.assertIn('[0:a:1]', graph)                           # the original's sound is as it was set
        self.assertIn('[1:a:2]', graph)                           # the other plays its own
        self.assertIn('anullsrc=r=48000:cl=stereo,atrim=end=4.000000[a2]', graph)
        labels = re.findall(r'\[([a-z]+\d*[a-z]*)\]', graph)
        self.assertTrue(all(labels.count(name) == 2 for name in labels if name not in ('vout', 'aout')), graph)

    def test_every_label_is_made_once_and_used_once(self):
        spec = edit((0, 4), (10, 14), (20, 24), audio={'mode': 'mix', 'keep_originals': True, 'loudnorm': True})
        spec['segments'][1]['speed'] = 3
        spec.update(frame={'shape': '4:5', 'mode': 'fit'}, texts=[{'text': 'a'}, {'text': 'b', 'fade': False}])
        spec = normalize(spec)
        cmd = command(spec, text_images=[('a.png', 0, 0), ('b.png', 0, 0)])
        labels = re.findall(r'\[([a-z]+\d*[a-z]*\d*[a-z]*)\]', graph_of(cmd)) + [m.strip('[]') for m in cmd if re.fullmatch(r'\[\w+\]', m)]
        self.assertEqual({name: labels.count(name) for name in labels if labels.count(name) != 2}, {})


class TextImageTest(unittest.TestCase):
    def draw(self, frame=FULL_HD, transfer=None, **style):
        return edit_text.draw(video_edit.normalize_text_style({'text': 'RANKED, GAME 7', **style}), frame, transfer)

    def test_it_is_as_large_as_asked_and_sees_through(self):
        image = self.draw(size=64)
        self.assertEqual(image.mode, 'RGBA')
        self.assertAlmostEqual(image.height, 64 * (1.15 + 0.24), delta=2)
        self.assertEqual(image.getpixel((0, 0))[3], 0)
        self.assertAlmostEqual(self.draw(size=128).height, image.height * 2, delta=3)
        # The same size of a tall frame, whose shorter side is as long.
        self.assertEqual(self.draw(frame=(1080, 1920), size=64).size, image.size)
        self.assertAlmostEqual(self.draw(frame=(3840, 2160), size=64).height, image.height * 2, delta=3)

    def test_long_lines_wrap_inside_the_frame(self):
        image = self.draw(text='A rather long line that has to be broken somewhere, and W' + 'o' * 60 + 'w', size=100)
        self.assertLessEqual(image.width, 1920 * 0.84 + 1)
        self.assertGreater(image.height, 300)

    def test_colours(self):
        def inks(image):
            return {p[:3] for _, p in image.getcolors(1 << 20) if p[3] == 255}
        self.assertIn((255, 220, 72), inks(self.draw(color='#FFDC48', back='none')))
        self.assertIn((4, 18, 35), inks(self.draw(color='#FFFFFF')))     # a dark outline
        self.assertIn((255, 255, 255), inks(self.draw(color='#041223')))  # and a light one behind dark text
        # White beside an HDR picture is not its brightest.
        self.assertEqual(edit_text._for_screen((255, 255, 255), 'smpte2084'), (148, 148, 148))
        self.assertAlmostEqual(edit_text._for_screen((255, 255, 255), 'arib-std-b67')[0], 191, delta=2)

    def test_where_it_goes(self):
        image = Image.new('RGBA', (200, 100))
        at = {'x': 0.5, 'y': 0.5}
        self.assertEqual([edit_text.place({**at, 'align': a}, image, FULL_HD) for a in ('left', 'center', 'right')],
                         [(960, 490), (860, 490), (760, 490)])

    def test_what_the_font_lacks(self):
        self.assertEqual(edit_text.undrawable('Größe Жук 😀 naïve\n中'), '😀中')


class EditorToolsRoutesTest(saving.SaveAsNewCase):
    def setUp(self):
        super().setUp()
        self.other = self.add_video(b'y' * 3000, path='clips/other.mp4', title='Other', duration=30)
        self.describe(self.other)

    def describe(self, video_id, hdr=False, **fields):
        from fireshare import db
        from fireshare.models import Video, VideoInfo
        with self.app.app_context():
            info = VideoInfo.query.filter_by(video_id=video_id).one()
            info.info, info.width, info.height, info.is_hdr = json.dumps(saving.MEDIA_INFO), 1280, 720, hdr
            owner = fields.pop('uploaded_by', None)
            if owner:
                Video.query.filter_by(video_id=video_id).one().uploaded_by = owner
            for key, value in fields.items():
                setattr(info, key, value)
            db.session.commit()

    def montage(self, *segments):
        spec = edit((5, 15), *segments)
        for segment in spec['segments'][1:]:
            segment['source'] = self.other
        return spec

    def editor(self, name='kim', *permissions):
        """An account that may edit and upload its own, signed in."""
        from fireshare import permissions as P
        user = self.add_user(name, permissions=(P.UPLOAD, P.EDIT_OWN, *permissions))
        return user, self.as_user(name)

    def test_the_text_preview_is_the_renders_image(self):
        response = self.client.get('/api/editor/text', query_string={'text': 'GG 😀', 'size': 80, 'back': 'box', 'w': 1080, 'h': 1920})
        self.assertEqual((response.status_code, response.mimetype, response.headers['X-Undrawable']), (200, 'image/png', '1'))
        style = video_edit.normalize_text_style({'text': 'GG 😀', 'size': 80, 'back': 'box'})
        self.assertEqual(Image.open(io.BytesIO(response.data)).size, edit_text.draw(style, (1080, 1920)).size)
        for bad in ({'text': ''}, {'text': 'x', 'color': 'red'}, {'text': 'x', 'w': 100000}):
            self.assertEqual(self.client.get('/api/editor/text', query_string=bad).status_code, 400)
        self.assertEqual(self.app.test_client().get('/api/editor/text?text=x').status_code, 401)

    def test_a_montage_is_only_ever_a_new_video(self):
        spec = self.montage((0, 10))
        response = self.save(edit=spec)
        self.assertEqual(response.status_code, 400)
        self.assertIn('Save it as a new video', response.get_json()['message'])
        job = self.job(self.save(edit=spec, output='new', title='Best of'))
        self.assertEqual((job['status'], job['error']), ('done', None))
        self.assertIn('from 2 videos', job['steps'][1]['label'])
        inputs = [self.commands[0][n + 1] for n, part in enumerate(self.commands[0]) if part == '-i']
        self.assertEqual([self.video_id in inputs[0], self.other in inputs[1]], [True, True])
        self.assertEqual(self.video(job['results'][0]['video_id'])['source'], ('video', self.video_id, 5.0))

    def test_a_montage_with_a_video_that_is_gone(self):
        spec = self.montage((0, 10))
        spec['segments'][1]['source'] = 'f' * 32
        response = self.save(edit=spec, output='new')
        self.assertEqual(response.status_code, 400)
        self.assertIn('gone', response.get_json()['message'])

    def test_a_montage_of_split_videos_says_where_each_is_from(self):
        job = self.job(self.save(edit=self.montage((2, 10)), output='split'))
        self.assertEqual([self.video(r['video_id'])['source'] for r in job['results']],
                         [('video', self.video_id, 5.0), ('video', self.other, 2.0)])

    def test_hdr_becomes_sdr_beside_sdr(self):
        from fireshare import util
        self.describe(self.other, hdr=True, tonemap='hable')
        with mock.patch.object(util, 'tonemap_filter', return_value=(['-init'], 'TONEMAP')) as mapped:
            job = self.job(self.save(edit=self.montage((0, 10)), output='new'))
        self.assertEqual(job['status'], 'done', job)
        self.assertEqual(mapped.call_args.args[0], 'hable')
        self.assertIn('TONEMAP', graph_of(self.commands[0]))
        self.assertIn('-init', self.commands[0])
        self.assertIn('libx264', self.commands[0])

    def test_hdr_stays_hdr_when_all_of_it_is(self):
        self.describe(self.other, hdr=True)
        self.set_info(saving.MEDIA_INFO, hdr=True)
        self.job(self.save(edit=self.montage((0, 10)), output='new'))
        self.assertIn('libx265', self.commands[0])
        self.assertNotIn('tonemap', graph_of(self.commands[0]))

    def test_another_persons_video_is_used_as_viewers_see_it(self):
        from fireshare import db
        from fireshare.models import Video
        user, client = self.editor()
        with self.app.app_context():
            Video.query.filter_by(video_id=self.video_id).one().uploaded_by = user
            db.session.commit()
        # Cut to ten seconds by its owner: the rest is not there to be used.
        self.describe(self.other, has_crop=True, start_time=5.0, end_time=15.0)
        cropped = self.app.config['PATHS']['processed'] / 'derived' / self.other / f'{self.other}-cropped.mp4'
        cropped.parent.mkdir(parents=True, exist_ok=True)
        cropped.write_bytes(b'cut')
        facts = client.get(f'/api/video/{self.other}/clip-source').get_json()
        self.assertEqual((facts['editable'], facts['source']['duration'], facts['source']['size']), (False, 10, None))
        self.assertEqual(self.client.get(f'/api/video/{self.other}/clip-source').get_json()['source']['duration'], 30)
        response = self.save(client, edit=self.montage((0, 30)), output='new')
        self.assertEqual(response.status_code, 201, response.get_data(as_text=True))
        inputs = [self.commands[0][n + 1] for n, part in enumerate(self.commands[0]) if part == '-i']
        self.assertEqual(inputs[1], str(cropped))
        self.assertEqual(response.get_json()['render']['edit']['segments'][1]['out'], 10)

    def test_the_library_of_add_clips(self):
        from fireshare import db
        from fireshare.models import Video
        user, client = self.editor()
        with self.app.app_context():
            Video.query.filter_by(video_id=self.video_id).one().uploaded_by = user
            db.session.commit()
        self.describe(self.other, title='The other one', has_crop=True, start_time=5.0, end_time=15.0)
        clips = {c['id']: c for c in client.get('/api/editor/library').get_json()['videos']}
        self.assertEqual((clips[self.video_id]['editable'], clips[self.other]['editable']), (True, False))
        self.assertEqual((clips[self.other]['title'], clips[self.other]['duration']), ('The other one', 10))
        self.describe(self.other, private=True)
        self.describe(self.video_id, private=True)
        self.assertEqual([c['id'] for c in client.get('/api/editor/library').get_json()['videos']], [self.video_id])
        self.assertEqual(self.app.test_client().get('/api/editor/library').status_code, 401)

    def test_a_private_video_of_someone_else_is_not_offered(self):
        _, client = self.editor()
        self.describe(self.other, private=True)
        for path in ('clip-source', 'filmstrip', 'peaks'):
            self.assertEqual(client.get(f'/api/video/{self.other}/{path}').status_code, 404, path)

    def test_the_strips_of_the_viewers_version_are_their_own(self):
        from fireshare import util
        _, client = self.editor()
        self.describe(self.other, private=False)
        made = []

        def extract(source, out, track=None):
            made.append(out.name)
            out.write_bytes(b'mp3')
            return True
        with mock.patch.object(util, 'create_audio_extract', side_effect=extract), \
                mock.patch('fireshare.api.editor._read_peaks', return_value=[0.5]):
            self.assertEqual(client.get(f'/api/video/{self.other}/peaks?track=1').get_json(), {'peaks': [0.5]})
            self.assertEqual(self.client.get(f'/api/video/{self.other}/peaks').status_code, 200)
            self.describe(self.other, has_crop=True, start_time=1.0)
            client.get(f'/api/video/{self.other}/peaks')
        self.assertEqual(len(set(made)), 3)
        folder = self.app.config['PATHS']['processed'] / 'editor' / self.other
        self.assertEqual(len(list(folder.glob('*-audio-v*.mp3'))), 1)  # the one before the cut is gone


if __name__ == '__main__':
    unittest.main()
