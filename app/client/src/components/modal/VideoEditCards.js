import React from 'react'
import { Link } from 'react-router-dom'
import { Button, Dialog, DialogActions, DialogContent, DialogContentText, DialogTitle } from '@mui/material'
import './videoEditCards.css'
import { fmt, fmtAbout, fmtShort, jobProgress, jobSecondsLeft, layout } from '../editor/editModel'
import { andList, codecName, fmtBytes } from '../editor/ui'
import { stepTitle } from '../editor/RenderPanels'
import { TONEMAP_LABELS } from './TonemapCompareModal'
import { dialogPaperSx, dialogTitleSx } from '../../common/modalStyles'
import { ChevronIcon } from './icons'
import { aspectName, linesOf } from './mediaFacts'

/** Two lengths in words, to hundredths only when whole seconds would make them look the same. */
const lengths = (a, b) => (fmtShort(a) === fmtShort(b) ? [fmt(a), fmt(b)] : [fmtShort(a), fmtShort(b)])

/** The audio of the saved edit in words: "3 of 4 tracks mixed". */
const audioSummary = (audio, tracks) => {
  if (!tracks.length) return 'None'
  const of = (n) => `${n} of ${tracks.length} tracks`
  if (!audio)
    return tracks.length > 1 ? `${tracks.find((t) => t.default)?.name || tracks[0].name} · ${of(1)}` : tracks[0].name
  let text
  if (audio.mode === 'one') text = `${tracks[audio.one]?.name || `Track ${audio.one + 1}`} only`
  else {
    const on = audio.tracks.filter((t) => t.on)
    text =
      on.length === 1
        ? `${tracks[on[0].index]?.name || 'One track'} only`
        : on.length === tracks.length
          ? `All ${tracks.length} tracks mixed`
          : `${of(on.length)} mixed`
  }
  return audio.keep_originals ? `${text}, originals kept` : text
}

/** A render of this video, while it is queued or running. */
export const RenderingCard = ({ job, videoId }) => {
  const { percent, running, count } = jobProgress(job)
  const queued = job.status === 'queued'
  const left = queued ? null : jobSecondsLeft(job, percent)
  const step = running ? `${stepTitle(running)} (step ${running.number} of ${count}). ` : ''
  // A job with no edit puts the whole video back.
  const what = job.edit ? 'your edit' : 'the whole video'
  return (
    <div className="vmc tight" role="status">
      <div className="row">
        <span className="spin" aria-hidden="true" />
        <span className="grow" style={{ fontSize: 14, fontWeight: 700 }}>
          {queued ? `Waiting to render ${what}` : `Rendering ${what} · ${percent}%`}
        </span>
        {left !== null && (
          <span className="tc" style={{ fontSize: 12, color: '#FFFFFF99' }}>
            ~{fmtAbout(left)}
          </span>
        )}
      </div>
      <div
        className="prog"
        role="progressbar"
        aria-valuenow={queued ? 0 : percent}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-label="Render progress"
      >
        <i style={{ width: `${queued ? 0 : percent}%` }} />
      </div>
      <span className="note">
        {queued
          ? `${job.queue_position > 1 ? `${job.queue_position - 1} render${job.queue_position === 2 ? '' : 's'} ahead of it. ` : ''}`
          : step}
        Everyone sees the previous version until it finishes.
      </span>
      <Link className="obtn" to={`/edit/${videoId}`} style={{ alignSelf: 'flex-start' }}>
        Open the editor
      </Link>
    </div>
  )
}

/** What was cut from the original, with Revert…, for those who can edit it. `state` is the
 * editor's. */
export const EditSummary = ({ info, state, rendering, onRevert }) => {
  const length = state ? layout(state.edit).total : info.duration
  const segments = info.edit_summary?.segments || 1
  const joins = info.edit_summary?.transitions || 0
  const title =
    segments > 1 || joins
      ? `Edited: ${segments} segment${segments === 1 ? '' : 's'}${joins ? `, ${joins} transition${joins === 1 ? '' : 's'}` : ''}`
      : 'Trimmed'
  return (
    <div className="vmc tight">
      <div className="row">
        <div className="grow">
          <div style={{ fontSize: 14, fontWeight: 600 }}>{title}</div>
          <div style={{ fontSize: 13, color: '#C3CEDA', marginTop: 2 }}>
            {lengths(length, state?.source?.duration ?? info.duration).join(' cut from the ')} original
          </div>
        </div>
        {state && (
          <button className="obtn" type="button" onClick={onRevert} disabled={rendering}>
            Revert…
          </button>
        )}
      </div>
    </div>
  )
}

/** Every audio track by name: "Game and Microphone, 2 tracks". */
const trackNames = (names) => {
  if (!names.length) return 'None'
  return names.length === 1 ? names[0] : `${andList(names)}, ${names.length} tracks`
}

/** One line on the video's file, "1440p, 60 fps, 412 MB", that opens into the rest. `file` is
 * from its context, and `state` the editor's, for those who can edit it. */
export const FileFacts = ({ info = {}, extension, file, state }) => {
  const [open, setOpen] = React.useState(false)
  const id = React.useId()
  // Its rows are the last thing in the panel, so opening it brings them into view.
  const listRef = React.useRef(null)
  React.useEffect(() => {
    if (open) listRef.current?.scrollIntoView({ block: 'nearest' })
  }, [open])
  const source = state?.source
  const width = source?.width || file?.width || info.width
  const height = source?.height || file?.height || info.height
  const fps = Math.round(source?.fps || file?.framerate || info.framerate || 0)
  const codec = source?.codec || file?.codec
  const size = file?.size || source?.size
  const line = [linesOf(width, height), fps > 0 && `${fps} fps`, size && fmtBytes(size)].filter(Boolean).join(', ')
  if (!line) return null

  const playsSdr = info.is_hdr && info.has_sdr
  const heights =
    state && [...new Set([height, ...(state.heights || []).filter((h) => h < height)])].sort((a, b) => b - a)
  const playsCodec = state && (info.has_crop || playsSdr ? 'H.264' : codecName(source?.codec))
  const aspect = aspectName(width, height)
  const audio =
    file?.audio &&
    (info.has_crop && state ? audioSummary(state.edit.audio, state.audio_tracks || []) : trackNames(file.audio))
  const facts = [
    ['Resolution', width && height && `${width} × ${height}${aspect ? `, ${aspect}` : ''}`],
    ['Frame rate', fps > 0 && `${fps} fps`],
    ['Video', codec && codecName(codec) + (source?.bit_depth > 8 ? `, ${source.bit_depth}-bit` : '')],
    [
      info.hdr_format === 'hlg' ? 'HLG' : 'HDR',
      info.is_hdr &&
        (playsSdr
          ? `Plays as SDR${info.tonemap ? `, ${TONEMAP_LABELS[info.tonemap] || info.tonemap}` : ''}`
          : 'Plays as HDR'),
    ],
    ['Audio', audio],
    ['Plays as', playsCodec && heights.length > 0 && `${playsCodec}, ${heights.map((h) => `${h}p`).join(', ')}`],
    ['File', file?.name || (extension && extension.replace(/^\./, '').toUpperCase())],
  ].filter(([, value]) => value)
  return (
    <div>
      <button
        type="button"
        className={open ? 'file open' : 'file'}
        aria-expanded={open}
        aria-controls={id}
        onClick={() => setOpen((o) => !o)}
      >
        {line}
        <span className="tw">
          <ChevronIcon size={16} />
        </span>
      </button>
      {open && (
        <dl ref={listRef} className="facts" id={id}>
          {facts.map(([name, value]) => (
            <React.Fragment key={name}>
              <dt>{name}</dt>
              <dd>{value}</dd>
            </React.Fragment>
          ))}
        </dl>
      )}
    </div>
  )
}

/** Asks before reverting a video to its original. */
export const RevertDialog = ({ open, duration, onCancel, onRevert }) => (
  <Dialog open={open} onClose={onCancel} PaperProps={{ sx: { ...dialogPaperSx, maxWidth: 440 } }}>
    <DialogTitle sx={dialogTitleSx}>Revert to the original?</DialogTitle>
    <DialogContent>
      <DialogContentText sx={{ color: '#FFFFFFAA' }}>
        Viewers get the whole {fmtShort(duration)} video back, and its copies are made again. The original file was
        never changed, and the editor keeps your segments to render again.
      </DialogContentText>
    </DialogContent>
    <DialogActions sx={{ px: 3, pb: 2, gap: 1 }}>
      <Button onClick={onCancel} sx={{ color: '#FFFFFF88', textTransform: 'none' }}>
        Keep the edit
      </Button>
      <Button variant="contained" onClick={onRevert} sx={{ textTransform: 'none' }} autoFocus>
        Revert
      </Button>
    </DialogActions>
  </Dialog>
)
