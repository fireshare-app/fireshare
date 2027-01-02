import * as React from 'react'
import {
  Modal,
  Box,
  Typography,
  Button,
  Stack,
  TextField,
  InputAdornment,
  IconButton,
  Divider,
  Chip,
  Autocomplete,
  CircularProgress,
} from '@mui/material'
import TagChip from '../ui/TagChip'
import CloseIcon from '@mui/icons-material/Close'
import CheckIcon from '@mui/icons-material/Check'
import RefreshIcon from '@mui/icons-material/Refresh'
import LockIcon from '@mui/icons-material/Lock'
import ContentCopyIcon from '@mui/icons-material/ContentCopy'
import { VideoService, GameService, TagService } from '../../services'
import Api from '../../services/Api'
import GameSearch from '../game/GameSearch'
import { tagKey, tagNamed, tagOptionProps } from '../../common/tagGroups'
import DateField from './DateField'
import { UploaderSelect, useUploaderCandidates } from '../user/UploaderPicker'
import { labelSx, inputSx, rowBoxSx, dialogPaperSx } from '../../common/modalStyles'
import TonemapControls from './TonemapControls'
import PasswordCollectionsNote from './PasswordCollectionsNote'

const modalSx = {
  position: 'absolute',
  top: '50%',
  left: '50%',
  transform: 'translate(-50%, -50%)',
  width: 500,
  maxWidth: 'calc(100vw - 32px)',
  maxHeight: 'calc(100svh - 32px)',
  overflowY: 'auto',
  p: 4,
  ...dialogPaperSx,
}

// ─── Sub-components ───────────────────────────────────────────────────────────

const LabeledField = ({ label, children }) => (
  <Box>
    <Typography sx={labelSx}>{label}</Typography>
    {children}
  </Box>
)

const LinkedGameField = ({ game, onLink, onUnlink, alertHandler }) => {
  if (game) {
    return (
      <Box sx={rowBoxSx}>
        {game.icon_url && (
          <img
            src={game.icon_url}
            alt=""
            onError={(e) => {
              e.currentTarget.style.display = 'none'
            }}
            style={{ width: 28, height: 28, borderRadius: 4, objectFit: 'contain' }}
          />
        )}
        <Typography sx={{ color: 'rgb(var(--fs-text))', fontSize: 14, flex: 1 }}>{game.name}</Typography>
        <IconButton size="small" onClick={onUnlink} sx={{ color: 'rgb(var(--fs-text) / max(0.4, var(--fs-least, 0)))', '&:hover': { color: 'rgb(var(--fs-text))' }, p: 0.5 }}>
          <CloseIcon fontSize="small" />
        </IconButton>
      </Box>
    )
  }

  return (
    <Box
      sx={{
        ...rowBoxSx,
        py: 0,
        overflow: 'hidden',
        '& .MuiInputBase-root': { color: 'rgb(var(--fs-text))', px: 0 },
        '& input::placeholder': { color: 'rgb(var(--fs-text) / max(0.4, var(--fs-least, 0)))', opacity: 1 },
        '& .MuiSvgIcon-root': { color: 'rgb(var(--fs-text) / max(0.4, var(--fs-least, 0)))' },
      }}
    >
      <GameSearch
        onGameLinked={onLink}
        onError={() => alertHandler?.({ open: true, type: 'error', message: 'Failed to find game.' })}
        onWarning={(msg) => alertHandler?.({ open: true, type: 'warning', message: msg })}
        placeholder="Search for a game..."
        sx={{ flex: 1 }}
      />
    </Box>
  )
}

const TagsField = ({ localTags, allTags, game, tagInput, setTagInput, setLocalTags, inputSx }) => (
  <Autocomplete
    multiple
    freeSolo
    componentsProps={{ root: { sx: { '& .MuiAutocomplete-tag': { my: 0.25 } } } }}
    sx={{ '& .MuiOutlinedInput-root': { gap: 0.5 } }}
    // Grouped by game once any tag has one, with this video's game first.
    {...tagOptionProps(allTags, localTags, game)}
    getOptionLabel={(o) => (typeof o === 'string' ? o : o.name)}
    value={localTags}
    inputValue={tagInput}
    onInputChange={(_, v) => setTagInput(v)}
    onChange={(_, values) => {
      const seen = new Set()
      setLocalTags(
        values
          .map((v) => (typeof v === 'string' ? tagNamed(v, allTags) : v))
          .filter((t) => {
            const key = tagKey(t.name)
            if (!key || seen.has(key)) return false
            seen.add(key)
            return true
          }),
      )
      setTagInput('')
    }}
    renderTags={(value, getTagProps) =>
      value.map((tag, idx) => {
        const { onDelete } = getTagProps({ index: idx })
        return (
          <TagChip key={tag.id ?? `new-${idx}`} name={tag.name} color={tag.color} size="small" onDelete={onDelete} />
        )
      })
    }
    renderInput={(params) => (
      <TextField
        {...params}
        size="small"
        placeholder="Add clip tags..."
        sx={inputSx}
        inputProps={{ ...params.inputProps, maxLength: 12 }}
        onKeyDown={(e) => {
          if ((e.key === 'Enter' || e.key === ',') && tagInput.trim()) {
            e.preventDefault()
            const parts = tagInput
              .split(',')
              .map((s) => s.trim())
              .filter(Boolean)
            setTagInput('')
            setLocalTags((prev) => {
              const merged = [...prev]
              parts.forEach((p) => {
                if (!merged.some((t) => tagKey(t.name) === tagKey(p))) merged.push(tagNamed(p, allTags))
              })
              return merged
            })
          }
        }}
      />
    )}
  />
)

const PasswordField = ({ videoId, hasPassword, onPasswordChange, alertHandler }) => {
  const [customInput, setCustomInput] = React.useState('')
  const [loading, setLoading] = React.useState(false)
  const [reveal, setReveal] = React.useState(null)

  const handleSet = async () => {
    if (!customInput.trim()) return
    setLoading(true)
    try {
      await VideoService.setPassword(videoId, customInput.trim())
      setCustomInput('')
      onPasswordChange(true)
      alertHandler?.({ open: true, type: 'success', message: 'Password set.' })
    } catch {
      alertHandler?.({ open: true, type: 'error', message: 'Failed to set password.' })
    }
    setLoading(false)
  }

  const handleGenerate = async () => {
    setLoading(true)
    try {
      const res = await VideoService.generatePassword(videoId)
      setReveal(res.data?.generated_password)
      onPasswordChange(true)
    } catch {
      alertHandler?.({ open: true, type: 'error', message: 'Failed to generate password.' })
    }
    setLoading(false)
  }

  const handleClear = async () => {
    setLoading(true)
    try {
      await VideoService.removePassword(videoId)
      setReveal(null)
      onPasswordChange(false)
      alertHandler?.({ open: true, type: 'info', message: 'Password removed.' })
    } catch {
      alertHandler?.({ open: true, type: 'error', message: 'Failed to remove password.' })
    }
    setLoading(false)
  }

  const adornmentBtnSx = { color: 'rgb(var(--fs-text) / max(0.4, var(--fs-least, 0)))', '&:hover': { color: 'rgb(var(--fs-text))' }, p: 0.5 }

  if (reveal) {
    return (
      <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1 }}>
        <TextField
          value={reveal}
          fullWidth
          size="small"
          inputProps={{ readOnly: true }}
          sx={{ ...inputSx, '& input': { fontFamily: 'monospace', letterSpacing: 1 } }}
          InputProps={{
            endAdornment: (
              <InputAdornment position="end" sx={{ gap: 0.25 }}>
                <IconButton
                  size="small"
                  onClick={() => {
                    navigator.clipboard.writeText(reveal)
                    alertHandler?.({ open: true, type: 'info', message: 'Copied to clipboard.' })
                  }}
                  sx={adornmentBtnSx}
                >
                  <ContentCopyIcon sx={{ fontSize: 16 }} />
                </IconButton>
                <IconButton size="small" onClick={() => setReveal(null)} sx={adornmentBtnSx}>
                  <CloseIcon sx={{ fontSize: 16 }} />
                </IconButton>
              </InputAdornment>
            ),
          }}
        />
      </Box>
    )
  }

  if (hasPassword) {
    return (
      <TextField
        value="••••••••"
        fullWidth
        size="small"
        inputProps={{ readOnly: true }}
        sx={inputSx}
        InputProps={{
          startAdornment: (
            <InputAdornment position="start">
              <LockIcon sx={{ fontSize: 15, color: 'rgb(var(--fs-text) / max(0.4, var(--fs-least, 0)))' }} />
            </InputAdornment>
          ),
          endAdornment: (
            <InputAdornment position="end">
              {loading ? (
                <CircularProgress size={16} sx={{ color: 'rgb(var(--fs-text) / max(0.4, var(--fs-least, 0)))' }} />
              ) : (
                <IconButton
                  size="small"
                  onClick={handleClear}
                  sx={{ ...adornmentBtnSx, '&:hover': { color: 'var(--fs-bad, #EF9A9A)' } }}
                >
                  <CloseIcon sx={{ fontSize: 16 }} />
                </IconButton>
              )}
            </InputAdornment>
          ),
        }}
      />
    )
  }

  return (
    <TextField
      value={customInput}
      onChange={(e) => setCustomInput(e.target.value)}
      onKeyDown={(e) => e.key === 'Enter' && handleSet()}
      placeholder="Set a password..."
      size="small"
      fullWidth
      sx={inputSx}
      InputProps={{
        endAdornment: (
          <InputAdornment position="end" sx={{ gap: 0.25 }}>
            {loading ? (
              <CircularProgress size={16} sx={{ color: 'rgb(var(--fs-text) / max(0.4, var(--fs-least, 0)))' }} />
            ) : (
              <>
                <IconButton
                  size="small"
                  onClick={handleGenerate}
                  sx={{ ...adornmentBtnSx, '&:hover': { color: 'rgb(var(--fs-pale))' } }}
                >
                  <RefreshIcon sx={{ fontSize: 16 }} />
                </IconButton>
                <IconButton size="small" onClick={handleSet} disabled={!customInput.trim()} sx={adornmentBtnSx}>
                  <CheckIcon sx={{ fontSize: 16 }} />
                </IconButton>
              </>
            )}
          </InputAdornment>
        ),
      }}
    />
  )
}

// The server answers with a sentence, or with one inside a JSON object.
const errorMessage = (err) => {
  const data = err.response?.data
  return (typeof data === 'string' ? data : data?.message) || 'An unknown error occurred.'
}

// ─── Main component ───────────────────────────────────────────────────────────

const UpdateDetailsModal = ({
  open,
  close,
  videoId,
  currentTitle,
  currentDescription,
  currentRecordedAt,
  currentGame,
  currentHasPassword,
  currentUploader,
  // The video's info (is_hdr, tonemap, has_sdr...) and how to push tone map changes
  // back, so the Dynamic Range controls can live here too.
  currentInfo,
  onInfoChange,
  alertHandler,
}) => {
  const [title, setTitle] = React.useState(currentTitle)
  const [description, setDescription] = React.useState(currentDescription)
  const [selectedDate, setSelectedDate] = React.useState(null)
  const [selectedTime, setSelectedTime] = React.useState('')
  // The game picked here, or undefined until one is picked or taken off. Until then it is the
  // video's own, which can arrive after the dialog opened.
  const [pickedGame, setPickedGame] = React.useState(undefined)
  const linkedGame = pickedGame === undefined ? currentGame || null : pickedGame
  const [loading, setLoading] = React.useState(false)
  const [localTags, setLocalTags] = React.useState([])
  const [allTags, setAllTags] = React.useState([])
  const [tagInput, setTagInput] = React.useState('')
  const [hasPassword, setHasPassword] = React.useState(currentHasPassword || false)
  // The password-protected collections whose password opens this video too.
  const [passwordCollections, setPasswordCollections] = React.useState([])
  const [uploader, setUploader] = React.useState(currentUploader?.username ?? null)
  const initialTagsRef = React.useRef([])
  const initialDateRef = React.useRef(null)
  const { users: uploaderCandidates, forbidden: uploaderForbidden } = useUploaderCandidates(open)

  React.useEffect(() => {
    if (!open) return
    setTitle(currentTitle)
    setDescription(currentDescription)
    setPickedGame(undefined)
    setHasPassword(currentHasPassword || false)
    setUploader(currentUploader?.username ?? null)
    setTagInput('')
    setPasswordCollections([])
    VideoService.getDetails(videoId)
      .then((res) => {
        setPasswordCollections(res.data?.password_collections || [])
        // A password is set or removed at once, so what the card was given can be old.
        setHasPassword(Boolean(res.data?.info?.has_password))
      })
      .catch(() => {})
    Promise.all([TagService.getVideoTags(videoId), TagService.getTags()])
      .then(([videoTagsRes, allTagsRes]) => {
        const tags = videoTagsRes.data || []
        initialTagsRef.current = tags
        setLocalTags(tags)
        setAllTags(allTagsRes.data || [])
      })
      .catch(() => {})
    const d = currentRecordedAt ? new Date(currentRecordedAt) : null
    const pad = (n) => n.toString().padStart(2, '0')
    const time = d ? `${pad(d.getHours())}:${pad(d.getMinutes())}` : ''
    setSelectedDate(d)
    setSelectedTime(time)
    initialDateRef.current = toRecordedAtISO(d, time)
  }, [open])

  const toRecordedAtISO = (date, time) => {
    // An empty string, not null, is what clears the date on the server.
    if (!date) return ''
    const d = new Date(date)
    if (time) {
      const [h, m] = time.split(':')
      d.setHours(+h, +m, 0, 0)
    }
    // Return a naive local ISO string (no Z/offset) so the server stores the
    // time exactly as the user entered it, without any timezone conversion.
    const pad = (n) => n.toString().padStart(2, '0')
    return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}:00`
  }

  const handleSave = async () => {
    setLoading(true)
    try {
      // The date only when it was changed: the field has no seconds, so sending it back
      // as it was would still move the video.
      const recordedAt = toRecordedAtISO(selectedDate, selectedTime)
      const dateChanged = recordedAt !== initialDateRef.current
      await VideoService.updateDetails(videoId, {
        title: title || currentTitle,
        description: description ?? currentDescription,
        ...(dateChanged && { recorded_at: recordedAt }),
      })

      if ((linkedGame?.id ?? null) !== (currentGame?.id ?? null)) {
        if (linkedGame) await GameService.linkVideoToGame(videoId, linkedGame.id)
        else await GameService.unlinkVideoFromGame(videoId)
      }

      // Apply tag changes: diff localTags vs what was on the video when modal opened
      const initialTags = initialTagsRef.current
      const toRemove = initialTags.filter((it) => !localTags.find((lt) => lt.id && lt.id === it.id))
      const toAdd = localTags.filter((lt) => !initialTags.find((it) => it.id && it.id === lt.id))
      const toCreate = toAdd.filter((t) => !t.id)
      const toLink = toAdd.filter((t) => !!t.id)

      const createdTags = await Promise.all(
        toCreate.map(async (t) => {
          const res = await TagService.findOrCreateTag(t)
          return res.data
        }),
      )
      await Promise.all([
        ...toLink.map((t) => TagService.addTagToVideo(videoId, t.id)),
        ...createdTags.map((t) => TagService.addTagToVideo(videoId, t.id)),
        ...toRemove.map((t) => TagService.removeTagFromVideo(videoId, t.id)),
      ])

      const finalTags = [...localTags.filter((lt) => lt.id && !toRemove.find((t) => t.id === lt.id)), ...createdTags]

      // Attribution goes through the admin bulk route rather than the details
      // PUT, which deliberately whitelists only title/description/private.
      const uploaderChanged = !uploaderForbidden && uploader !== (currentUploader?.username ?? null)
      let finalUploader = currentUploader ?? null
      if (uploaderChanged) {
        await Api().post('/api/admin/files/bulk-set-uploader', {
          video_ids: [videoId],
          username: uploader,
        })
        finalUploader = uploader
          ? uploaderCandidates.find((u) => u.username === uploader) || { username: uploader }
          : null
      }

      alertHandler?.({ open: true, type: 'success', message: 'Video details updated!' })
      close({
        title: title || currentTitle,
        description: description ?? currentDescription,
        game: linkedGame,
        tags: finalTags,
        recorded_at: dateChanged ? recordedAt || null : currentRecordedAt,
        has_password: hasPassword,
        uploader: finalUploader,
      })
    } catch (err) {
      alertHandler?.({ open: true, type: 'error', message: errorMessage(err) })
    }
    setLoading(false)
  }

  return (
    <Modal open={open} onClose={() => close(null)}>
      <Box className="fs-window" sx={modalSx}>
        <Typography variant="h6" sx={{ fontWeight: 800, color: 'rgb(var(--fs-text))', mb: 3 }}>
          Edit Video
        </Typography>

        <Stack spacing={2.5}>
          <LabeledField label="Title">
            <TextField value={title ?? ''} onChange={(e) => setTitle(e.target.value)} fullWidth sx={inputSx} />
          </LabeledField>

          <LabeledField label="Description">
            <TextField
              value={description ?? ''}
              onChange={(e) => setDescription(e.target.value)}
              multiline
              rows={3}
              fullWidth
              sx={inputSx}
            />
          </LabeledField>

          <LabeledField label="Recorded Date">
            <DateField
              selectedDate={selectedDate}
              selectedTime={selectedTime}
              onDateChange={setSelectedDate}
              onTimeChange={setSelectedTime}
            />
          </LabeledField>

          <Divider sx={{ borderColor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.078)' }} />

          <LabeledField label="Linked Game">
            <LinkedGameField
              game={linkedGame}
              onLink={setPickedGame}
              onUnlink={() => setPickedGame(null)}
              alertHandler={alertHandler}
            />
          </LabeledField>

          <LabeledField label="Tags">
            <TagsField
              localTags={localTags}
              allTags={allTags}
              game={linkedGame}
              tagInput={tagInput}
              setTagInput={setTagInput}
              setLocalTags={setLocalTags}
              inputSx={inputSx}
            />
          </LabeledField>

          {!uploaderForbidden && (
            <>
              <Divider sx={{ borderColor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.078)' }} />

              <LabeledField label="Uploader">
                <UploaderSelect users={uploaderCandidates} value={uploader} onChange={setUploader} disabled={loading} />
              </LabeledField>
            </>
          )}

          {currentInfo?.is_hdr && (
            <>
              <Divider sx={{ borderColor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.078)' }} />

              <LabeledField label="Dynamic Range">
                <TonemapControls
                  videoId={videoId}
                  videoInfo={currentInfo}
                  onInfoChange={onInfoChange}
                  alertHandler={alertHandler}
                />
              </LabeledField>
            </>
          )}

          <Divider sx={{ borderColor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.078)' }} />

          <LabeledField label="Password Protection">
            <PasswordField
              videoId={videoId}
              hasPassword={hasPassword}
              onPasswordChange={setHasPassword}
              alertHandler={alertHandler}
            />
            {hasPassword && <PasswordCollectionsNote collections={passwordCollections} />}
          </LabeledField>
        </Stack>

        <Stack direction="row" spacing={1.5} sx={{ mt: 4 }}>
          <Button
            fullWidth
            variant="outlined"
            onClick={() => close(null)}
            disabled={loading}
            sx={{ color: 'rgb(var(--fs-text))', borderColor: 'rgb(var(--fs-text))', '&:hover': { borderColor: 'rgb(var(--fs-text))', bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.071)' } }}
          >
            Cancel
          </Button>
          <Button
            fullWidth
            variant="contained"
            onClick={handleSave}
            disabled={loading}
            sx={{ bgcolor: 'rgb(var(--fs-accent))', '&:hover': { bgcolor: 'rgb(var(--fs-button-hover))' } }}
          >
            {loading ? 'Saving…' : 'Save'}
          </Button>
        </Stack>
      </Box>
    </Modal>
  )
}

export default UpdateDetailsModal
