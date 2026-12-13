"""Tests that new-video webhooks hold a private video until it is made public,
unless "Announce private videos" is on.

Run from app/server, with the server's requirements installed:

    python -m unittest discover -s tests
"""
import json
import os
from unittest import mock

from apptest import AppTestCase


class PrivateVideoWebhookTest(AppTestCase):
    def setUp(self):
        super().setUp()
        from fireshare import cli
        self.posted = []
        self._patch(mock.patch.object(cli, '_post_new_video_webhooks',
                                      lambda video_id, config, domain: self.posted.append(video_id)))

    def configure(self, announce_private):
        path = self.data / 'config.json'
        config = json.loads(path.read_text())
        config['integrations']['discord_webhook_url'] = 'https://discord.com/api/webhooks/1/x'
        config['integrations']['webhook_announce_private'] = announce_private
        path.write_text(json.dumps(config))
        return config

    def notify(self, video_id, config):
        from fireshare import cli
        with self.app.app_context():
            cli._notify_new_video(video_id, config)

    def pending(self, video_id):
        from fireshare.models import VideoInfo
        with self.app.app_context():
            return VideoInfo.query.filter_by(video_id=video_id).one().webhook_pending

    def test_a_private_video_is_held_by_default(self):
        video_id = self.add_video(os.urandom(200), private=True)
        self.notify(video_id, self.configure(announce_private=False))
        self.assertEqual(self.posted, [])
        self.assertTrue(self.pending(video_id))

    def test_a_public_video_is_posted(self):
        video_id = self.add_video(os.urandom(200), private=False)
        self.notify(video_id, self.configure(announce_private=False))
        self.assertEqual(self.posted, [video_id])

    def test_announce_private_posts_a_private_video_when_it_is_added(self):
        video_id = self.add_video(os.urandom(200), private=True)
        self.notify(video_id, self.configure(announce_private=True))
        self.assertEqual(self.posted, [video_id])
        self.assertFalse(self.pending(video_id))

    def test_turning_it_on_posts_the_held_ones_at_the_next_run(self):
        from fireshare import cli
        video_id = self.add_video(os.urandom(200), private=True)
        self.notify(video_id, self.configure(announce_private=False))
        self.configure(announce_private=True)
        with self.app.app_context():
            cli._transcodes_done()
            cli._transcodes_done()
        # Once only.
        self.assertEqual(self.posted, [video_id])
