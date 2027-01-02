import React from 'react'
import Box from '@mui/material/Box'
import IconButton from '@mui/material/IconButton'
import useMediaQuery from '@mui/material/useMediaQuery'
import AddIcon from '@mui/icons-material/Add'
import ContentCutIcon from '@mui/icons-material/ContentCut'
import DeleteOutlineIcon from '@mui/icons-material/DeleteOutline'
import EditOutlinedIcon from '@mui/icons-material/EditOutlined'
import { LiveStreamService } from '../../services'
import { showToast } from '../../common/trash'
import { SButton } from '../settings/SettingsUI'
import { fieldSx } from './chat/parts'
import { FramePicture } from './videoFrames'
import { LIVE_COLORS as C, clock } from './liveUi'

export const nameOf = (marker) => marker.label || 'Marked moment'

const act = { color: C.muted, '&:hover': { color: 'rgb(var(--fs-text))' } }

function Row({ marker, first, now, phone, frame, editing, onEdit, onSeek, onClip, onSave, onRemove, owner }) {
  const [label, setLabel] = React.useState(marker.label || '')
  React.useEffect(() => {
    if (editing) setLabel(marker.label || '')
  }, [editing, marker.label])
  const stop = (fn) => (e) => {
    e.stopPropagation()
    fn()
  }
  return (
    <Box
      onClick={editing ? undefined : () => onSeek(marker.at)}
      sx={{
        position: 'relative',
        display: 'flex',
        alignItems: 'center',
        gap: phone ? '10px' : '14px',
        p: phone ? '9px 8px 9px 10px' : '9px 12px',
        borderTop: first ? 0 : `1px solid ${C.rowBorder}`,
        bgcolor: now ? 'rgb(var(--fs-accent) / 0.1)' : 'transparent',
        cursor: editing ? 'default' : 'pointer',
        '&:hover': { bgcolor: now ? 'rgb(var(--fs-accent) / 0.14)' : 'rgb(var(--fs-line) / 0.05)' },
      }}
    >
      <FramePicture frame={frame} sx={{ width: phone ? 72 : 88, borderRadius: '6px', flexShrink: 0 }} />
      {editing ? (
        <Box
          component="form"
          onSubmit={(e) => {
            e.preventDefault()
            onSave(label)
          }}
          onKeyDown={(e) => e.key === 'Escape' && onEdit(null)}
          sx={{ flex: 1, minWidth: 0, display: 'flex', gap: '8px', flexWrap: 'wrap' }}
        >
          <Box
            component="input"
            aria-label="Name"
            autoFocus
            autoComplete="off"
            maxLength={100}
            placeholder="Name this moment"
            value={label}
            onChange={(e) => setLabel(e.target.value)}
            sx={{ ...fieldSx, flex: '1 1 140px', width: 0 }}
          />
          <SButton size="sm" variant="primary" type="submit" sx={{ height: 38 }}>
            Save
          </SButton>
        </Box>
      ) : (
        <Box sx={{ flex: 1, minWidth: 0, display: phone ? 'block' : 'flex', alignItems: 'center', gap: '14px' }}>
          <Box
            component="button"
            type="button"
            aria-label={`Jump to ${nameOf(marker)}, ${clock(marker.at)}`}
            onClick={stop(() => onSeek(marker.at))}
            sx={{
              width: phone ? 'auto' : 62,
              flexShrink: 0,
              p: 0,
              border: 0,
              background: 'none',
              font: 'inherit',
              textAlign: 'left',
              cursor: 'pointer',
              fontSize: 13,
              fontWeight: 600,
              color: C.link,
              fontVariantNumeric: 'tabular-nums',
              '&:hover': { textDecoration: 'underline' },
            }}
          >
            {clock(marker.at)}
          </Box>
          <Box
            sx={{
              fontSize: 14,
              fontWeight: 600,
              color: marker.label ? 'rgb(var(--fs-text))' : C.muted,
              overflow: 'hidden',
              textOverflow: 'ellipsis',
              whiteSpace: 'nowrap',
            }}
          >
            {nameOf(marker)}
          </Box>
        </Box>
      )}
      {now && !editing && !phone && <Box sx={{ fontSize: 12, fontWeight: 700, color: 'rgb(var(--fs-pale))' }}>Playing</Box>}
      {!editing &&
        onClip &&
        (phone ? (
          <IconButton size="small" aria-label="Clip this" onClick={stop(() => onClip(marker.at))} sx={act}>
            <ContentCutIcon sx={{ fontSize: 19 }} />
          </IconButton>
        ) : (
          <SButton
            size="sm"
            startIcon={<ContentCutIcon sx={{ fontSize: 15 }} />}
            onClick={stop(() => onClip(marker.at))}
          >
            Clip this
          </SButton>
        ))}
      {owner && !editing && (
        <>
          <IconButton size="small" aria-label={`Rename ${nameOf(marker)}`} onClick={stop(() => onEdit(marker.id))} sx={act}>
            <EditOutlinedIcon sx={{ fontSize: 19 }} />
          </IconButton>
          {!phone && (
            <IconButton size="small" aria-label={`Remove ${nameOf(marker)}`} onClick={stop(onRemove)} sx={act}>
              <DeleteOutlineIcon sx={{ fontSize: 20 }} />
            </IconButton>
          )}
        </>
      )}
      {editing && (
        <IconButton size="small" aria-label="Remove" onClick={onRemove} sx={{ color: C.danger }}>
          <DeleteOutlineIcon sx={{ fontSize: 20 }} />
        </IconButton>
      )}
    </Box>
  )
}

/** The moments marked on a saved stream, under its player. `owner` may add, rename and
 * remove them; nobody else sees the list while it is empty. `onSeen` is called once it is
 * on screen, when its pictures are worth drawing. */
export default function Moments({ vodId, markers, onChange, time, owner, frames, onSeen, onSeek, onClip, token }) {
  const phone = useMediaQuery('(max-width: 599.95px)')
  const [editing, setEditing] = React.useState(null)
  const ref = React.useRef(null)
  React.useEffect(() => {
    if (!ref.current) return undefined
    const seen = new IntersectionObserver((entries) => entries.some((e) => e.isIntersecting) && onSeen())
    seen.observe(ref.current)
    return () => seen.disconnect()
  }, [onSeen])
  if (!owner && markers.length === 0) return null

  const failed = (what) => (e) => {
    const reason = typeof e.response?.data === 'string' && e.response.status < 500 ? e.response.data : null
    showToast({ severity: 'error', message: reason || `The moment couldn’t be ${what}. Try again.` })
  }
  const sorted = (list) => [...list].sort((a, b) => a.at - b.at)
  const add = () =>
    LiveStreamService.addMarker(vodId, time, token)
      .then(({ data }) => {
        onChange((list) => sorted([...list, data]))
        setEditing(data.id)
      })
      .catch(failed('added'))
  const save = (id, label) =>
    LiveStreamService.renameMarker(id, label)
      .then(({ data }) => {
        onChange((list) => list.map((m) => (m.id === id ? data : m)))
        setEditing(null)
      })
      .catch(failed('renamed'))
  const remove = (marker) =>
    LiveStreamService.removeMarker(marker.id)
      .then(() => {
        onChange((list) => list.filter((m) => m.id !== marker.id))
        setEditing(null)
        showToast({
          message: `${marker.label ? `“${marker.label}”` : 'The moment'} was removed.`,
          action: {
            label: 'Undo',
            onClick: () =>
              LiveStreamService.addMarker(vodId, marker.at, token, marker.label)
                .then(({ data }) => onChange((list) => sorted([...list, data])))
                .catch(failed('put back')),
          },
        })
      })
      .catch(failed('removed'))

  // The one being watched: the last one passed.
  const now = markers.reduce((found, m) => (m.at <= time + 0.5 ? m.id : found), null)
  return (
    <Box ref={ref} component="section" aria-label="Moments" sx={{ mb: 4 }}>
      <Box sx={{ display: 'flex', alignItems: 'center', mb: 2 }}>
        <Box sx={{ fontWeight: 700, fontSize: 17, flex: 1 }}>
          Moments
          {markers.length > 0 && (
            <Box component="span" sx={{ color: C.faint, fontWeight: 600, ml: '8px' }}>
              {markers.length}
            </Box>
          )}
        </Box>
        {owner && (
          <SButton size="sm" startIcon={<AddIcon sx={{ fontSize: 17 }} />} onClick={add}>
            Add at {clock(time)}
          </SButton>
        )}
      </Box>
      {markers.length === 0 ? (
        <Box
          sx={{
            p: '22px',
            borderRadius: '12px',
            border: `1px dashed ${C.border}`,
            textAlign: 'center',
            fontSize: 13.5,
            color: C.muted,
            lineHeight: 1.55,
          }}
        >
          No moments were marked on this stream.
          <br />
          Add one here, or press the flag while you’re live. Only you see this note.
        </Box>
      ) : (
        <Box sx={{ borderRadius: '12px', border: `1px solid ${C.rowBorder}`, bgcolor: 'rgb(var(--fs-card))', overflow: 'hidden' }}>
          {markers.map((m, i) => (
            <Row
              key={m.id}
              marker={m}
              first={i === 0}
              now={now === m.id}
              phone={phone}
              frame={frames[m.at]}
              editing={editing === m.id}
              onEdit={setEditing}
              onSeek={onSeek}
              onClip={onClip}
              owner={owner}
              onSave={(label) => save(m.id, label)}
              onRemove={() => remove(m)}
            />
          ))}
        </Box>
      )}
    </Box>
  )
}
