import * as React from 'react'
import { Box, TextField, Typography, useMediaQuery, useTheme } from '@mui/material'
import VisibilityIcon from '@mui/icons-material/Visibility'
import VisibilityOffIcon from '@mui/icons-material/VisibilityOff'
import ChevronLeftIcon from '@mui/icons-material/ChevronLeft'
import ChevronRightIcon from '@mui/icons-material/ChevronRight'
import { TransformWrapper, TransformComponent } from 'react-zoom-pan-pinch'
import { ImageService, TagService } from '../../services'
import { cardPictureUrl } from '../cards/CardPicture'
import Api from '../../services/Api'
import {
  applyImageUpdate,
  copyLink,
  copyToClipboard,
  downloadFile,
  downloadLabel,
  downloadName,
  getImageApiUrl,
  getImageUrl,
  getPosterUrl,
  getPublicImageUrl,
  getSetting,
  mediaTitle,
} from '../../common/utils'
import DateField from './DateField'
import { fmtBytes } from '../editor/ui'
import { startText } from '../share/shareText'
import { UploaderSelect, useUploaderCandidates } from '../user/UploaderPicker'
import { CopyIcon, DownloadIcon, EyeIcon, EyeOffIcon, LinkIcon, PenIcon, PlayIcon, ZoomIcon } from './icons'
import { aspectName, isTall, megapixels } from './mediaFacts'
import {
  Chips,
  GameCard,
  IconButton,
  MediaFrame,
  MediaHeading,
  MediaPanel,
  SessionStrip,
  Waiting,
  inputSx,
  labelSx,
  useStepKeys,
} from './MediaModalShell'
import { GameField, TagsField } from './MediaEditFields'

// Date and time fields from a stored timestamp, and back to the naive local ISO
// string the server stores as entered, without any timezone conversion.
const splitDate = (iso) => {
  if (!iso) return [null, '']
  const d = new Date(iso)
  const pad = (n) => n.toString().padStart(2, '0')
  return [d, `${pad(d.getHours())}:${pad(d.getMinutes())}`]
}

const joinDate = (dateVal, timeVal) => {
  if (!dateVal) return null
  const d = new Date(dateVal)
  if (timeVal) {
    const [h, m] = timeVal.split(':')
    d.setHours(+h, +m, 0, 0)
  }
  const pad = (n) => n.toString().padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}:00`
}

/** Loads the full image, and resolves to where it was had. nginx serves the WebP as a plain
 * file, with no fallback, so an image without one is asked of the API, which sends the original. */
const loadPicture = (id) =>
  new Promise((resolve) => {
    const url = getImageUrl(id)
    const img = new window.Image()
    img.onload = () => resolve(url)
    img.onerror = () => resolve(getImageApiUrl(id))
    img.src = url
  })

/** The picture at `src` on the clipboard, as the PNG every program takes. */
const copyPicture = async (src) => {
  const png = fetch(src)
    .then((res) => (res.ok ? res.blob() : Promise.reject(new Error(`${res.status}`))))
    .then((blob) => createImageBitmap(blob))
    .then((bitmap) => {
      const canvas = document.createElement('canvas')
      canvas.width = bitmap.width
      canvas.height = bitmap.height
      canvas.getContext('2d').drawImage(bitmap, 0, 0)
      return new Promise((resolve, reject) =>
        canvas.toBlob((blob) => (blob ? resolve(blob) : reject(new Error('No picture'))), 'image/png'),
      )
    })
  // Handed over as a promise: Safari only lets the click itself write.
  await navigator.clipboard.write([new window.ClipboardItem({ 'image/png': png })])
}
// Browsers offer it over https only.
const canCopyPicture = () => Boolean(window.isSecureContext && navigator.clipboard?.write && window.ClipboardItem)

/** Its shape, drawn, with its size, and its file in words. */
function SizeRow({ info, extension }) {
  const { width, height } = info || {}
  if (!width || !height) return null
  const aspect = aspectName(width, height)
  const kind = extension?.replace(/^\./, '').toUpperCase()
  const facts = [
    aspect && `${aspect}${width / height > 2.2 ? ' ultrawide' : ''}`,
    megapixels(width, height),
    [fmtBytes(info.file_size), kind].filter(Boolean).join(' '),
  ].filter(Boolean)
  // Within 64 by 48, whichever way it lies.
  const box = Math.min(64, (48 * width) / height)
  return (
    <div className="size">
      <span className="shape" style={{ width: box, aspectRatio: `${width} / ${height}` }} />
      <div style={{ minWidth: 0 }}>
        <b>
          {width} × {height}
        </b>
        <small>{facts.join(', ')}</small>
      </div>
    </div>
  )
}

function Colors({ colors, alertHandler }) {
  if (!colors?.length) return null
  const copy = (hex) =>
    Promise.resolve()
      .then(() => copyToClipboard(hex))
      .then(
        () => alertHandler({ type: 'info', message: `${hex} copied`, open: true }),
        () => alertHandler({ type: 'error', message: 'Your browser blocked copying.', open: true }),
      )
  return (
    <section aria-label="Colors">
      <h3>Colors</h3>
      <div className="pal">
        {colors.map((hex) => (
          <button key={hex} type="button" aria-label={`Copy ${hex}`} title={`Copy ${hex}`} onClick={() => copy(hex)}>
            <i style={{ background: hex }} />
            {hex.slice(1)}
          </button>
        ))}
      </div>
    </section>
  )
}

/** The video that was being recorded when this was taken, opening at that second. */
function Recording({ recording, onVisit }) {
  if (!recording) return null
  return (
    <section aria-label="Taken while recording">
      <h3>Taken while recording</h3>
      <button
        type="button"
        className="during"
        onClick={() => onVisit({ type: 'video', id: recording.id, start: recording.at })}
      >
        <span className="th" style={{ backgroundImage: `url("${getPosterUrl(recording.id)}")` }}>
          <PlayIcon size={24} />
        </span>
        <span style={{ minWidth: 0 }}>
          <b className="t">{recording.title}</b>
          <small>Watch from {startText(recording.at)}</small>
        </span>
      </button>
    </section>
  )
}

/**
 * An image in the window: it on the stage, which zooms, and beside it what it is of, when it
 * was taken and what it is made of. MediaViewer gives `item`, { id, details, context, edit }:
 * first as the page lists it, then another with all there is. A `brief` one has only what its
 * session says of it; the actions wait for the rest.
 *
 * Editing takes the panel's place. Title, description and date are saved together with
 * Save; game, tags, visibility and uploader take effect as soon as they change. Each change
 * is reported to `onUpdate(id, change)`, for the page to merge into its list.
 */
const ImageModal = ({ item, authenticated, alertHandler, onClose, onStep, onVisit, onUpdate }) => {
  const { id } = item
  const brief = Boolean(item.brief)
  const isMobile = useMediaQuery(useTheme().breakpoints.down('sm'))
  const [details, setDetails] = React.useState(item.details)
  const [context, setContext] = React.useState(item.context)
  // The full image, once it is here. Until then its card's picture shows, at the same size.
  const [src, setSrc] = React.useState(null)
  const [editMode, setEditMode] = React.useState(Boolean(item.edit))
  const [title, setTitle] = React.useState(() => mediaTitle(details))
  const [description, setDescription] = React.useState(details.info?.description || '')
  const [selectedDate, setSelectedDate] = React.useState(() => splitDate(details.created_at)[0])
  const [selectedTime, setSelectedTime] = React.useState(() => splitDate(details.created_at)[1])
  const [privateView, setPrivateView] = React.useState(Boolean(details.info?.private))
  const [selectedGame, setSelectedGame] = React.useState(details.game || context.game || null)
  const [tags, setTags] = React.useState(details.tags || [])
  const [allTags, setAllTags] = React.useState([])
  const [uploader, setUploader] = React.useState(details.uploader?.username ?? null)
  const [saving, setSaving] = React.useState(false)
  const [showSwipeHint, setShowSwipeHint] = React.useState(isMobile)
  const [zoomed, setZoomed] = React.useState(false)
  // How much the fitted image has to grow for one of its pixels to fill one of the screen's.
  const [actualScale, setActualScale] = React.useState(1)
  const { users: uploaderCandidates, forbidden: uploaderForbidden } = useUploaderCandidates(authenticated)
  const transformRef = React.useRef(null)
  const imgRef = React.useRef(null)

  const canTagGames = authenticated || getSetting('ui_config')?.allow_public_game_tag

  // The saved values, which the edit fields start from and Cancel returns to.
  const savedTitle = mediaTitle(details)
  const savedDescription = details.info?.description || ''
  const savedCreatedAt = details.created_at || null

  React.useEffect(() => {
    ImageService.addView(id).catch(() => {})
    let cancelled = false
    if (authenticated) {
      TagService.getTags()
        .then((res) => !cancelled && setAllTags(res.data || []))
        .catch(() => {})
    }
    const t = setTimeout(() => setShowSwipeHint(false), 3000)
    return () => {
      cancelled = true
      clearTimeout(t)
    }
    // Once: the window is made anew for another image.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  React.useEffect(() => {
    let cancelled = false
    loadPicture(id).then((url) => !cancelled && setSrc(url))
    return () => {
      cancelled = true
    }
  }, [id])

  const shownItem = React.useRef(item)
  React.useEffect(() => {
    if (shownItem.current === item) return
    shownItem.current = item
    const { details: next, context: nextContext } = item
    setDetails(next)
    setContext(nextContext)
    setPrivateView(Boolean(next.info?.private))
    setSelectedGame(next.game || nextContext.game || null)
    setTags(next.tags || [])
    setUploader(next.uploader?.username ?? null)
    // What was typed since it opened stays.
    setTitle((typed) => (typed === savedTitle ? mediaTitle(next) : typed))
    setDescription((typed) => (typed === savedDescription ? next.info?.description || '' : typed))
    if (!dateChanged) {
      const [date, time] = splitDate(next.created_at)
      setSelectedDate(date)
      setSelectedTime(time)
    }
    // Once for each item, with what was shown before it.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [item])

  const loadContext = () =>
    ImageService.getContext(id).then(
      (res) => setContext(res.data),
      () => {},
    )

  useStepKeys(!editMode, onStep)

  // Again whenever the window changes size, as the fitted image does with it.
  React.useEffect(() => {
    const img = imgRef.current
    if (!img) return undefined
    const measure = () => {
      if (img.clientWidth) setActualScale(img.naturalWidth / (img.clientWidth * (window.devicePixelRatio || 1)))
    }
    const observer = new ResizeObserver(measure)
    observer.observe(img)
    img.addEventListener('load', measure)
    return () => {
      observer.disconnect()
      img.removeEventListener('load', measure)
    }
  }, [])

  // Swipe navigation — only fires when fully zoomed out and no multitouch occurred
  const touchStartRef = React.useRef(null)
  const handleTouchStart = (e) => {
    touchStartRef.current = e.touches.length === 1 ? { x: e.touches[0].clientX, y: e.touches[0].clientY } : null
  }
  const handleTouchEnd = (e) => {
    const from = touchStartRef.current
    touchStartRef.current = null
    if (!from || editMode || zoomed) return
    const dx = e.changedTouches[0].clientX - from.x
    const dy = e.changedTouches[0].clientY - from.y
    if (Math.abs(dx) < 50 || Math.abs(dy) > Math.abs(dx)) return
    setShowSwipeHint(false)
    onStep(dx < 0 ? 1 : -1)
  }

  // Shows a saved change here and on the page straight away.
  const recordChange = (change) => {
    onUpdate?.(id, change)
    setDetails((d) => applyImageUpdate(d, change))
  }

  const createdAt = joinDate(selectedDate, selectedTime)
  // Compared at the minute the date field shows, so an untouched date is not
  // sent back and does not lose its seconds.
  const dateChanged = createdAt !== joinDate(...splitDate(savedCreatedAt))
  const dirty = title !== savedTitle || description !== savedDescription || dateChanged

  const handleSave = async () => {
    if (!dirty) {
      setEditMode(false)
      return
    }
    setSaving(true)
    const payload = {
      title: title.trim() || mediaTitle({ path: details.path }),
      description,
      ...(dateChanged && { created_at: createdAt }),
    }
    try {
      await ImageService.updateDetails(id, payload)
      recordChange(payload)
      // The evening it is from.
      if (dateChanged) loadContext()
      setTitle(payload.title)
      setEditMode(false)
      alertHandler({ open: true, type: 'success', message: 'Details updated.' })
    } catch (err) {
      alertHandler({ open: true, type: 'error', message: 'Failed to save changes.' })
    }
    setSaving(false)
  }

  const handleCancel = () => {
    setTitle(savedTitle)
    setDescription(savedDescription)
    const [d, t] = splitDate(savedCreatedAt)
    setSelectedDate(d)
    setSelectedTime(t)
    setEditMode(false)
  }

  const handlePrivacyToggle = async () => {
    try {
      await ImageService.updatePrivacy(id, !privateView)
      recordChange({ private: !privateView })
      alertHandler({
        open: true,
        type: privateView ? 'info' : 'warning',
        message: privateView ? 'Added to your public feed' : 'Removed from your public feed',
      })
      setPrivateView((v) => !v)
    } catch (err) {
      alertHandler({ open: true, type: 'error', message: 'Failed to update privacy.' })
    }
  }

  const handleGameLinked = async (game, warning) => {
    try {
      await ImageService.linkGame(id, game.id)
      setSelectedGame(game)
      recordChange({ game })
      loadContext()
      alertHandler({
        open: true,
        type: warning ? 'warning' : 'success',
        message: warning ? `Linked to ${game.name}. ${warning}` : `Linked to ${game.name}`,
      })
    } catch (err) {
      alertHandler({ open: true, type: 'error', message: 'Failed to link game' })
    }
  }

  const handleUnlinkGame = async () => {
    try {
      await ImageService.unlinkGame(id)
      setSelectedGame(null)
      recordChange({ game: null })
      loadContext()
      alertHandler({ open: true, type: 'info', message: 'Game link removed' })
    } catch (err) {
      alertHandler({ open: true, type: 'error', message: 'Failed to unlink game' })
    }
  }

  const handleAddTag = async (tag) => {
    if (!tag) return
    try {
      let tagToAdd = tag
      if (!tag.id) {
        const res = await TagService.findOrCreateTag(tag)
        tagToAdd = res.data
        setAllTags((prev) => (prev.some((t) => t.id === res.data.id) ? prev : [...prev, res.data]))
      }
      if (tags.some((t) => t.id === tagToAdd.id)) return
      await ImageService.addTag(id, tagToAdd.id)
      const next = [...tags, tagToAdd]
      setTags(next)
      recordChange({ tags: next })
    } catch (err) {
      alertHandler({ open: true, type: 'error', message: 'Failed to add tag.' })
    }
  }

  const handleRemoveTag = async (tagId) => {
    try {
      await ImageService.removeTag(id, tagId)
      const next = tags.filter((t) => t.id !== tagId)
      setTags(next)
      recordChange({ tags: next })
    } catch (err) {
      alertHandler({ open: true, type: 'error', message: 'Failed to remove tag.' })
    }
  }

  // Attribution goes through the admin bulk route rather than the image details
  // PUT, which does not accept an uploader — reassigning ownership is an
  // administrator's call, not part of editing a caption.
  const handleUploaderChange = async (username) => {
    const previous = uploader
    setUploader(username)
    try {
      await Api().post('/api/admin/image-files/bulk-set-uploader', { image_ids: [id], username })
      const mention = username ? uploaderCandidates.find((u) => u.username === username) || { username } : null
      recordChange({ uploader: mention })
      alertHandler({
        open: true,
        type: 'success',
        message: username ? `Attributed to ${username}` : 'Uploader cleared',
      })
    } catch (err) {
      setUploader(previous)
      alertHandler({ open: true, type: 'error', message: 'Failed to update uploader.' })
    }
  }

  const viewActions = (
    <>
      <button type="button" className="go" onClick={() => copyLink(`${getPublicImageUrl()}${id}`, alertHandler)}>
        <LinkIcon />
        Copy link
      </button>
      {canCopyPicture() && (
        <button
          type="button"
          className="alt"
          onClick={() =>
            copyPicture(src || getImageApiUrl(id)).then(
              () => alertHandler({ type: 'info', message: 'Image copied', open: true }),
              () => alertHandler({ type: 'error', message: "Couldn't copy the image.", open: true }),
            )
          }
        >
          <CopyIcon size={16} />
          Copy image
        </button>
      )}
      <span className="sp" />
      {authenticated && (
        <IconButton label={privateView ? 'Private. Make public' : 'Public. Make private'} onClick={handlePrivacyToggle}>
          {privateView ? <EyeOffIcon /> : <EyeIcon />}
        </IconButton>
      )}
      <IconButton
        label={downloadLabel(details.extension)}
        onClick={() => downloadFile(ImageService.getOriginalUrl(id), downloadName(savedTitle, details.extension))}
      >
        <DownloadIcon />
      </IconButton>
      {authenticated && (
        <IconButton label="Edit details" onClick={() => setEditMode(true)}>
          <PenIcon />
        </IconButton>
      )}
    </>
  )

  const editActions = (
    <>
      <button type="button" className="go" style={{ paddingLeft: 13 }} disabled={saving} onClick={handleSave}>
        {saving ? 'Saving…' : dirty ? 'Save' : 'Done'}
      </button>
      {dirty && (
        <button type="button" className="alt" disabled={saving} onClick={handleCancel}>
          Cancel
        </button>
      )}
    </>
  )

  // The context has the counts, once it has caught up with a change.
  const game = context.game?.id === selectedGame?.id ? context.game : selectedGame
  const viewBody = (
    <>
      <MediaHeading
        title={savedTitle}
        media={details}
        date={savedCreatedAt}
        views={details.view_count}
        description={savedDescription}
        waiting={brief}
      />
      <Recording recording={context.recording} onVisit={onVisit} />
      {context.session && isTall(details.info) && <SessionStrip session={context.session} id={id} onVisit={onVisit} />}
      <SizeRow info={details.info} extension={details.extension} />
      {context.pending ? (
        <Waiting height={77} borderRadius={10} />
      ) : (
        <Colors colors={context.colors} alertHandler={alertHandler} />
      )}
      {brief ? <Waiting height={68} borderRadius={10} /> : <GameCard game={game} />}
      <Chips tags={tags} />
    </>
  )

  const editBody = (
    <>
      <Box>
        <Typography sx={labelSx}>Title</Typography>
        <TextField
          fullWidth
          size="small"
          value={title}
          placeholder="Image title"
          onChange={(e) => setTitle(e.target.value)}
          onKeyDown={(e) => e.key === 'Enter' && handleSave()}
          autoFocus
          sx={inputSx}
        />
      </Box>
      <Box>
        <Typography sx={labelSx}>Description</Typography>
        <TextField
          fullWidth
          multiline
          rows={4}
          size="small"
          placeholder="Enter an image description..."
          value={description}
          onChange={(e) => setDescription(e.target.value)}
          inputProps={{ maxLength: 2048 }}
          sx={inputSx}
        />
      </Box>
      {canTagGames && (
        <GameField
          game={selectedGame}
          onLinked={handleGameLinked}
          onUnlink={handleUnlinkGame}
          onError={(err) =>
            alertHandler({ open: true, type: 'error', message: err.response?.data || 'Error linking game' })
          }
        />
      )}
      <TagsField tags={tags} allTags={allTags} game={selectedGame} onAdd={handleAddTag} onRemove={handleRemoveTag} />
      <Box>
        <Typography sx={labelSx}>Created Date</Typography>
        <DateField
          selectedDate={selectedDate}
          selectedTime={selectedTime}
          onDateChange={setSelectedDate}
          onTimeChange={setSelectedTime}
        />
      </Box>
      <Box>
        <Typography sx={labelSx}>Visibility</Typography>
        <Box
          component="button"
          type="button"
          onClick={handlePrivacyToggle}
          sx={{
            width: '100%',
            display: 'flex',
            alignItems: 'center',
            gap: 1.5,
            bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.051)',
            border: '1px solid rgb(var(--fs-tint, var(--fs-text)) / 0.149)',
            borderRadius: '8px',
            px: 1.5,
            py: 1,
            cursor: 'pointer',
            font: 'inherit',
            textAlign: 'left',
            '&:hover': { borderColor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.333)' },
          }}
        >
          {privateView ? (
            <VisibilityOffIcon sx={{ color: 'var(--fs-bad, #FF6B6B)', fontSize: 20 }} />
          ) : (
            <VisibilityIcon sx={{ color: 'var(--fs-good, #4caf50)', fontSize: 20 }} />
          )}
          <Typography sx={{ color: 'rgb(var(--fs-text))', fontSize: 14, flex: 1 }}>{privateView ? 'Private' : 'Public'}</Typography>
        </Box>
      </Box>
      {!uploaderForbidden && (
        <Box>
          <Typography sx={labelSx}>Uploader</Typography>
          <UploaderSelect users={uploaderCandidates} value={uploader} onChange={handleUploaderChange} />
        </Box>
      )}
    </>
  )

  const toggleZoom = () => {
    const view = transformRef.current
    if (zoomed) view?.resetTransform()
    else view?.centerView(actualScale)
  }

  const stage = (
    <Box
      onTouchStart={handleTouchStart}
      onTouchEnd={handleTouchEnd}
      sx={{ position: 'absolute', inset: 0, display: 'flex', alignItems: 'center', justifyContent: 'center' }}
    >
      <TransformWrapper
        ref={transformRef}
        minScale={1}
        maxScale={Math.max(5, actualScale)}
        centerOnInit
        limitToBounds
        doubleClick={{ mode: 'toggle' }}
        panning={{ disabled: !zoomed, velocityDisabled: true }}
        onTransform={(ref) => setZoomed(ref.state.scale > 1.001)}
      >
        <TransformComponent
          wrapperStyle={{ width: '100%', height: '100%', cursor: zoomed ? 'grab' : 'auto' }}
          contentStyle={{
            width: '100%',
            height: '100%',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
          }}
        >
          <img
            ref={imgRef}
            src={src || cardPictureUrl('image', id)}
            decoding="sync"
            alt={savedTitle}
            style={{
              ...(!src && { width: details.info?.width, height: details.info?.height }),
              maxWidth: '100%',
              maxHeight: '100%',
              objectFit: 'contain',
              display: 'block',
              userSelect: 'none',
            }}
          />
        </TransformComponent>
      </TransformWrapper>
      {(zoomed || actualScale > 1.05) && (
        <button type="button" className="go zoom" aria-pressed={zoomed} onClick={toggleZoom}>
          <ZoomIcon size={17} />
          {zoomed ? 'Fit' : 'Actual size'}
        </button>
      )}

      {/* Swipe hint — bouncing chevrons, mobile only */}
      {showSwipeHint && isMobile && (
        <>
          <Box
            sx={{
              position: 'absolute',
              left: 12,
              top: '50%',
              pointerEvents: 'none',
              zIndex: 10,
              animation: 'bounceLeft 1s ease-in-out infinite',
              '@keyframes bounceLeft': {
                '0%, 100%': { transform: 'translateY(-50%) translateX(0)' },
                '50%': { transform: 'translateY(-50%) translateX(-8px)' },
              },
            }}
          >
            <ChevronLeftIcon
              sx={{ color: 'rgb(var(--fs-text))', fontSize: 44, opacity: 0.75, filter: 'drop-shadow(0 0 4px rgba(0,0,0,0.8))' }}
            />
          </Box>
          <Box
            sx={{
              position: 'absolute',
              right: 12,
              top: '50%',
              pointerEvents: 'none',
              zIndex: 10,
              animation: 'bounceRight 1s ease-in-out infinite',
              '@keyframes bounceRight': {
                '0%, 100%': { transform: 'translateY(-50%) translateX(0)' },
                '50%': { transform: 'translateY(-50%) translateX(8px)' },
              },
            }}
          >
            <ChevronRightIcon
              sx={{ color: 'rgb(var(--fs-text))', fontSize: 44, opacity: 0.75, filter: 'drop-shadow(0 0 4px rgba(0,0,0,0.8))' }}
            />
          </Box>
        </>
      )}
    </Box>
  )

  return (
    <MediaFrame
      label={savedTitle}
      info={details.info}
      id={id}
      session={context.session}
      // What was typed would go with the image, as with the arrow keys.
      onVisit={editMode ? null : onVisit}
      stage={stage}
      panel={
        <MediaPanel
          tabs={[['details', 'Details']]}
          tab="details"
          onTab={() => {}}
          heading={editMode ? 'Edit details' : 'Details'}
          onClose={onClose}
          actions={editMode ? editActions : viewActions}
          waiting={brief}
        >
          <div className="scroll">{editMode ? editBody : viewBody}</div>
        </MediaPanel>
      }
    />
  )
}

export default ImageModal
