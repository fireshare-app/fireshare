/** @jsxImportSource react */

'use client';

import '../styles/base.css';
import '../styles/audio/theme.css';
import '../styles/video/captions.css';
import '../styles/video/theme.css';
import '../styles/context-menu.css';
import '../styles/menus.css';
import '../styles/popups.css';
import { muteText, pauseText, playText } from '@videojs/core/i18n/text/buttons';
import { showText as showControlsText } from '@videojs/core/i18n/text/controls';
import { loopText } from '@videojs/core/i18n/text/menu';
import { fullscreenText, pipText } from '@videojs/core/i18n/text/status';
import { ContextMenu as ContextMenuPrimitive } from '@videojs/react';
import { Text as TextPrimitive } from '@videojs/react';
import {
  PlayButton,
  MuteButton,
  LoopButton,
  PiPButton,
  FullscreenButton,
  ShowControlsButton,
  VideoJsVersion,
} from '@videojs/react';
import {
  PlayIcon as PlayIconPrimitive,
  PauseIcon as PauseIconPrimitive,
  VolumeOffIcon as VolumeOffIconPrimitive,
  CheckIcon as CheckIconPrimitive,
  LoopIcon as LoopIconPrimitive,
  PipEnterIcon as PipEnterIconPrimitive,
  FullscreenEnterIcon as FullscreenEnterIconPrimitive,
  ControlsIcon as ControlsIconPrimitive,
  MinusIcon as MinusIconPrimitive,
} from '@videojs/react/icons';
import type { ClassValue } from 'cn';

import { cn, resolveClassName } from '@/lib/resolve-class-name';

/** Where the about item links, tagged so videojs.org can tell visits from the player apart. */
const ABOUT_URL = 'https://videojs.org/?utm_source=player&utm_medium=context-menu&utm_campaign=vjs10';

export interface ContextMenuProps extends Omit<ContextMenuPrimitive.RootProps, 'children'> {
  className?: ClassValue;

  children?: ContextMenuPrimitive.ContentProps['children'];
}

export function ContextMenu({ children, className, ...props }: ContextMenuProps) {
  return (
    <ContextMenuPrimitive.Root {...props}>
      <ContextMenuPrimitive.Popup
        keepMounted
        className={(state) =>
          cn(
            'media-popup',
            'media-popup-surface',
            'media-menu-popup',
            'media-context-menu-popup',
            resolveClassName(className, state)
          )
        }
      >
        <ContextMenuPrimitive.Content className={cn('media-menu-content', 'media-context-menu-content')}>
          <PlayButton role="menuitem" className={cn('media-menu-item', 'media-context-menu-item')}>
            <PlayIconPrimitive className={cn('media-context-menu-icon', 'media-context-menu-play-label')} />
            <PauseIconPrimitive className={cn('media-context-menu-icon', 'media-context-menu-pause-label')} />
            <TextPrimitive className={'media-context-menu-play-label'} token={playText.key}>
              {playText.text}
            </TextPrimitive>
            <TextPrimitive className={'media-context-menu-pause-label'} token={pauseText.key}>
              {pauseText.text}
            </TextPrimitive>
          </PlayButton>
          <ContextMenuPrimitive.Separator className={cn('media-menu-separator', 'media-context-menu-separator')} />
          <MuteButton role="menuitemcheckbox" className={cn('media-menu-checkbox-item', 'media-context-menu-item')}>
            <VolumeOffIconPrimitive className={'media-context-menu-icon'} />
            <TextPrimitive token={muteText.key}>{muteText.text}</TextPrimitive>
            <ContextMenuPrimitive.ItemIndicator forceMount className={'media-menu-checkbox-item-indicator'}>
              <CheckIconPrimitive className={'media-menu-checkbox-item-icon'} />
            </ContextMenuPrimitive.ItemIndicator>
          </MuteButton>
          <LoopButton role="menuitemcheckbox" className={cn('media-menu-checkbox-item', 'media-context-menu-item')}>
            <LoopIconPrimitive className={'media-context-menu-icon'} />
            <TextPrimitive token={loopText.key}>{loopText.text}</TextPrimitive>
            <ContextMenuPrimitive.ItemIndicator forceMount className={'media-menu-checkbox-item-indicator'}>
              <CheckIconPrimitive className={'media-menu-checkbox-item-icon'} />
            </ContextMenuPrimitive.ItemIndicator>
          </LoopButton>
          <PiPButton role="menuitemcheckbox" className={cn('media-menu-checkbox-item', 'media-context-menu-item')}>
            <PipEnterIconPrimitive className={'media-context-menu-icon'} />
            <TextPrimitive token={pipText.key}>{pipText.text}</TextPrimitive>
            <ContextMenuPrimitive.ItemIndicator forceMount className={'media-menu-checkbox-item-indicator'}>
              <CheckIconPrimitive className={'media-menu-checkbox-item-icon'} />
            </ContextMenuPrimitive.ItemIndicator>
          </PiPButton>
          <FullscreenButton
            role="menuitemcheckbox"
            className={cn('media-menu-checkbox-item', 'media-context-menu-item')}
          >
            <FullscreenEnterIconPrimitive className={'media-context-menu-icon'} />
            <TextPrimitive token={fullscreenText.key}>{fullscreenText.text}</TextPrimitive>
            <ContextMenuPrimitive.ItemIndicator forceMount className={'media-menu-checkbox-item-indicator'}>
              <CheckIconPrimitive className={'media-menu-checkbox-item-icon'} />
            </ContextMenuPrimitive.ItemIndicator>
          </FullscreenButton>
          {/* Mixed while the skin hides the controls until playback starts; selecting it shows them now. */}
          <ShowControlsButton
            role="menuitemcheckbox"
            className={cn('media-menu-checkbox-item', 'media-context-menu-item')}
          >
            <ControlsIconPrimitive className={'media-context-menu-icon'} />
            <TextPrimitive token={showControlsText.key}>{showControlsText.text}</TextPrimitive>
            <ContextMenuPrimitive.ItemIndicator
              forceMount
              className={cn('media-menu-checkbox-item-indicator', 'media-context-menu-mixed-indicator')}
            >
              <CheckIconPrimitive className={cn('media-menu-checkbox-item-icon', 'media-context-menu-checked-icon')} />
              <MinusIconPrimitive className={cn('media-menu-checkbox-item-icon', 'media-context-menu-mixed-icon')} />
            </ContextMenuPrimitive.ItemIndicator>
          </ShowControlsButton>
          {children}
          <ContextMenuPrimitive.Separator className={cn('media-menu-separator', 'media-context-menu-separator')} />
          <a
            href={ABOUT_URL}
            target="_blank"
            rel="noopener"
            role="menuitem"
            className={cn('media-menu-item', 'media-context-menu-item', 'media-context-menu-about')}
          >
            <span>Video.js</span>
            <VideoJsVersion className={'media-context-menu-version'} />
          </a>
        </ContextMenuPrimitive.Content>
      </ContextMenuPrimitive.Popup>
    </ContextMenuPrimitive.Root>
  );
}
