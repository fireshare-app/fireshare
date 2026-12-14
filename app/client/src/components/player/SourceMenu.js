import React, { createContext, useContext } from 'react'

import { qualityText } from '@videojs/core/i18n/text/menu'
import { Menu, Text, useMedia } from '@videojs/react'
import { SwitchesIcon } from '@videojs/react/icons'

import { MenuChevron } from '../videojs/ui/menu-chevron'
import { RadioItem } from '../videojs/ui/radio-item'

/**
 * The files a video can play from: the original, its SDR copy, and the 1080p, 720p and 480p
 * transcodes. VideoJSPlayer provides them; SourceMenu, inside the skin's settings menu, lists them.
 */
export const SourceMenuContext = createContext(null)

/**
 * The quality submenu for Fireshare's separate files. Video.js's own quality menu only lists the
 * renditions of a stream (HLS, DASH), and hides itself for a progressive file like these, so this
 * one takes its place in the settings menu, with the same look.
 */
export function SourceMenu() {
  const context = useContext(SourceMenuContext)
  const media = useMedia()

  if (!context?.sources || context.sources.length <= 1) return null
  const { sources, currentSourceIndex, onSelect } = context
  const current = sources[currentSourceIndex]

  const handleSelect = (value) => {
    const index = Number(value)
    if (index === currentSourceIndex || !sources[index]) return

    // Save current playback state so we can restore after source switch
    const savedTime = media?.currentTime ?? 0
    const wasPlaying = media && !media.paused

    onSelect(index)

    if (!media) return

    // Jump back to where the viewer was as soon as the new file's metadata is in, so
    // the browser fetches that part of the file first rather than the start, and
    // resume once it can play from there. Waiting for canplay to do both meant a
    // load from the beginning, a frame of it on screen, and a second fetch for the
    // real position, which on a slow link looked like a stall and triggered the
    // automatic step down.
    let restored = false
    const restorePosition = () => {
      if (restored) return
      restored = true
      if (savedTime > 0) {
        media.currentTime = media.duration > 0 ? Math.min(savedTime, media.duration) : savedTime
      }
    }
    const resume = () => {
      restorePosition()
      if (wasPlaying && media.paused) {
        const p = media.play()
        if (p) p.catch(() => {})
      }
    }
    media.addEventListener('loadedmetadata', restorePosition, { once: true })
    media.addEventListener('canplay', resume, { once: true })
  }

  return (
    <Menu.Root>
      <Menu.Trigger className="media-menu-trigger-item">
        <SwitchesIcon className="media-menu-trigger-item-icon" />
        <Text token={qualityText.key}>{qualityText.text}</Text>
        <span className="media-menu-hint">
          <span className="media-menu-hint-label">{current?.label || `Source ${currentSourceIndex + 1}`}</span>
          <MenuChevron />
        </span>
      </Menu.Trigger>
      <Menu.Content className="media-menu-content">
        <Menu.Item className="media-menu-back-item">
          <MenuChevron back />
          <Text token={qualityText.key}>{qualityText.text}</Text>
        </Menu.Item>
        <Menu.Separator className="media-menu-separator" />
        <Menu.RadioGroup
          className="media-menu-radio-group"
          value={String(currentSourceIndex)}
          onValueChange={handleSelect}
          aria-label={qualityText.text}
        >
          {sources.map((source, index) => (
            <RadioItem key={source.src || index} value={String(index)}>
              <span>{source.label || `Source ${index + 1}`}</span>
            </RadioItem>
          ))}
        </Menu.RadioGroup>
      </Menu.Content>
    </Menu.Root>
  )
}
