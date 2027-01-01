/** @jsxImportSource react */

import { Controls, BufferingIndicator, Time, Tooltip } from '@videojs/react';
import type { ComponentProps } from 'react';

import { TheaterButton } from '@/components/player/TheaterButton';
import { AirPlayButton } from '@/components/videojs/ui/airplay-button';
import { ButtonTooltip } from '@/components/videojs/ui/button-tooltip';
import { CaptionsButton } from '@/components/videojs/ui/captions-button';
import { CastButton } from '@/components/videojs/ui/cast-button';
import { FullscreenButton } from '@/components/videojs/ui/fullscreen-button';
import { PlayButton } from '@/components/videojs/ui/play-button';
import { SeekButton } from '@/components/videojs/ui/seek-button';
import { TimeSlider } from '@/components/videojs/ui/time-slider';
import { VolumePopover } from '@/components/videojs/ui/volume-popover';
import { cn } from '@/lib/resolve-class-name';

import { VideoSettingsMenu } from '../menus/settings-menu';

export interface DefaultVideoControlsProps {
  renderThumbnail?: NonNullable<ComponentProps<typeof TimeSlider>>['renderThumbnail'];
}

export function DefaultVideoControls({ renderThumbnail }: DefaultVideoControlsProps = {}) {
  return (
    <Controls.Root>
      <BufferingIndicator className={'video-controls-center-buffering'}>
        <Controls.Group className={'video-controls-center'}>
          <SeekButton className={cn('video-controls-center-button', 'video-controls-center-seek')} seconds={-10} />
          <PlayButton
            className={cn('video-controls-center-button', 'video-controls-center-play')}
            iconClassName={'video-controls-center-play-icon'}
          />
          <SeekButton className={cn('video-controls-center-button', 'video-controls-center-seek')} seconds={10} />
        </Controls.Group>
      </BufferingIndicator>
      <Controls.Backdrop className={'video-controls-backdrop'} />
      <Controls.Content className={cn('video-controls', 'video-controls-content')}>
        <Tooltip.Provider>
          <Controls.Group className={cn('video-controls-primary', 'video-controls-compact-primary')}>
            <ButtonTooltip side="top">
              <PlayButton />
            </ButtonTooltip>
            <VolumePopover className={'video-controls-volume-button'} />

            <Controls.Group className={'video-time-slider-group'}>
              <Time.Value className={cn('media-time-value', 'video-controls-current-time-value')} type="current" />
              <TimeSlider className={'video-controls-time-slider'} renderThumbnail={renderThumbnail} />
              <Time.Value
                className={cn('media-time-toggle', 'video-controls-remaining-time-value')}
                type="remaining"
                toggle
              />
            </Controls.Group>

            <ButtonTooltip side="top">
              <CaptionsButton className={'video-controls-captions-button'} />
            </ButtonTooltip>
            <VideoSettingsMenu className={'video-controls-settings-button'} />
          </Controls.Group>

          <Controls.Group className={cn('video-controls-secondary', 'video-controls-top-controls')}>
            <ButtonTooltip side="top">
              <CastButton />
            </ButtonTooltip>
            <ButtonTooltip side="top">
              <AirPlayButton />
            </ButtonTooltip>
            {/* Fireshare: no picture-in-picture button, and one for theater mode on pages with room for it. */}
            <TheaterButton />
            <ButtonTooltip side="top">
              <FullscreenButton />
            </ButtonTooltip>
          </Controls.Group>
        </Tooltip.Provider>
      </Controls.Content>
    </Controls.Root>
  );
}
