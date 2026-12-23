"""features.py: a feature is on unless its variable is set to a falsey word, and the
switch overrides everything else."""
import unittest
from unittest import mock

from fireshare import features


class FeatureSwitchTests(unittest.TestCase):
    def test_on_by_default_when_unset(self):
        for name in features.VARIABLES:
            self.assertTrue(features.enabled(name, environ={}), name)

    def test_the_falsey_words_turn_it_off(self):
        var = features.VARIABLES['live_clips']
        for word in ('false', 'FALSE', '0', 'no', 'off', ' Off ', 'nO'):
            self.assertFalse(features.enabled('live_clips', environ={var: word}), word)

    def test_other_values_leave_it_on(self):
        var = features.VARIABLES['live_clips']
        for word in ('true', '1', 'yes', 'on', '', 'anything'):
            self.assertTrue(features.enabled('live_clips', environ={var: word}), word)

    def test_each_switch_is_independent(self):
        env = {features.VARIABLES['live_polls']: 'off'}
        self.assertFalse(features.enabled('live_polls', environ=env))
        self.assertTrue(features.enabled('live_clips', environ=env))

    def test_all_features_reports_every_name(self):
        env = {features.VARIABLES['share_links']: 'false'}
        got = features.all_features(environ=env)
        self.assertEqual(set(got), set(features.VARIABLES))
        self.assertFalse(got['share_links'])
        self.assertTrue(got['audio_tracks'])

    def test_an_unknown_name_is_an_error(self):
        with self.assertRaises(KeyError):
            features.enabled('no_such_feature', environ={})

    def test_reads_the_real_environment_by_default(self):
        var = features.VARIABLES['audio_tracks']
        with mock.patch.dict('os.environ', {var: 'off'}):
            self.assertFalse(features.enabled('audio_tracks'))


if __name__ == '__main__':
    unittest.main()
