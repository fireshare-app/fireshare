import React, { createContext, useContext } from 'react'

import { audioText } from '@videojs/core/i18n/text/menu'
import { Menu, Text } from '@videojs/react'
import GraphicEqIcon from '@mui/icons-material/GraphicEq'

import { MenuChevron } from '../videojs/ui/menu-chevron'
import { RadioItem } from '../videojs/ui/radio-item'

/** The audio tracks a viewer may pick, and which plays: { tracks, current, onSelect(index) }.
 * VideoJSPlayer provides it when the video's owner offers them. */
export const AudioMenuContext = createContext(null)

/**
 * The audio submenu for a recording with several tracks. Video.js's own only lists what the
 * browser says is in the file, which is one track in most of them, so this one takes its
 * place, with the same look. Each track is a file of its own (see useAudioTrack).
 */
export function AudioMenu() {
  const context = useContext(AudioMenuContext)
  if (!context) return null
  const { tracks, current, onSelect } = context
  return (
    <Menu.Root>
      <Menu.Trigger className="media-menu-trigger-item">
        <GraphicEqIcon className="media-menu-trigger-item-icon" />
        <Text token={audioText.key}>{audioText.text}</Text>
        <span className="media-menu-hint">
          <span className="media-menu-hint-label">{tracks.find((t) => t.index === current)?.name}</span>
          <MenuChevron />
        </span>
      </Menu.Trigger>
      <Menu.Content className="media-menu-content">
        <Menu.Item className="media-menu-back-item">
          <MenuChevron back />
          <Text token={audioText.key}>{audioText.text}</Text>
        </Menu.Item>
        <Menu.Separator className="media-menu-separator" />
        <Menu.RadioGroup
          className="media-menu-radio-group"
          value={String(current)}
          onValueChange={(value) => onSelect(tracks.find((t) => String(t.index) === value)?.index)}
          aria-label={audioText.text}
        >
          {tracks.map((track) => (
            <RadioItem key={track.index} value={String(track.index)}>
              <span>
                {track.name}
                {track.default && <span style={{ marginLeft: 8, fontSize: '0.92em', opacity: 0.5 }}>Default</span>}
              </span>
            </RadioItem>
          ))}
        </Menu.RadioGroup>
      </Menu.Content>
    </Menu.Root>
  )
}
