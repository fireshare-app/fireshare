/** @jsxImportSource react */

import type { ComponentProps } from 'react';

import { AudioMenu } from '@/components/player/AudioMenu';
import { SourceMenu } from '@/components/player/SourceMenu';
import { AudioTrackMenu } from '@/components/videojs/ui/audio-track-menu';
import { CaptionsSubmenu } from '@/components/videojs/ui/captions-submenu';
import { PlaybackRateSubmenu } from '@/components/videojs/ui/playback-rate-submenu';
import { QualityMenu } from '@/components/videojs/ui/quality-menu';
import { SettingsMenu } from '@/components/videojs/ui/settings-menu';

export type VideoSettingsMenuProps = Omit<NonNullable<ComponentProps<typeof SettingsMenu>>, 'children'>;

export function VideoSettingsMenu(props: VideoSettingsMenuProps = {}) {
  return (
    <SettingsMenu {...props}>
      {/* Fireshare: its separate files (original, SDR copy, transcodes) as the quality list. */}
      <SourceMenu />
      <QualityMenu />
      {/* Fireshare: the audio tracks a video's owner offers, each a file of its own. */}
      <AudioMenu />
      <AudioTrackMenu />
      <PlaybackRateSubmenu />
      <CaptionsSubmenu />
    </SettingsMenu>
  );
}
