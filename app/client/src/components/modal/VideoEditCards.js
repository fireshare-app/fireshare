import React from 'react'
import { Link } from 'react-router-dom'
import { Button, Dialog, DialogActions, DialogContent, DialogContentText, DialogTitle } from '@mui/material'
import './videoEditCards.css'
import { fmt, fmtAbout, fmtShort, jobProgress, jobSecondsLeft, layout } from '../editor/editModel'
import { andList, codecName, fmtBytes, trackSub } from '../editor/ui'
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
          <span className="tc" style={{ fontSize: 12, color: 'rgb(var(--fs-text) / max(0.6, var(--fs-least, 0)))' }}>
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
          <div style={{ fontSize: 13, color: 'rgb(var(--fs-soft))', marginTop: 2 }}>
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

/** The audio in words and, where it needs saying, how many tracks that is. A track the recording
 * never named says what it is instead: "Stereo, AAC 160 kb/s". */
const audioOf = (names, tracks) => {
  if (!names.length) return ['None']
  const count = names.length > 1 && `${names.length} tracks`
  if (names.every((name, i) => name === `Track ${i + 1}`))
    return [count || (tracks[0] && trackSub(tracks[0]).replace(' · ', ', ')) || '1 track']
  return [andList(names), count]
}

// A long name breaks after one of its separators, not in the middle of a word.
const FileName = ({ name }) =>
  name.match(/[^_\- ]*[_\- ]?/g).map((part, i) => (
    <React.Fragment key={i}>
      {i > 0 && <wbr />}
      {part}
    </React.Fragment>
  ))

/** The video's file: one line with the most of it, "1440p, 60 fps, 160 MB", that opens into
 * the rest. `file` is from its context, and `state` the editor's, for those who can edit it. */
export const FileFacts = ({ info = {}, extension, file, state }) => {
  const [open, setOpen] = React.useState(false)
  const id = React.useId()
  // It is the last thing in the panel, so opening it brings it into view.
  const cardRef = React.useRef(null)
  React.useEffect(() => {
    if (open) cardRef.current?.scrollIntoView({ block: 'nearest' })
  }, [open])
  const source = state?.source
  const width = source?.width || file?.width || info.width
  const height = source?.height || file?.height || info.height
  const fps = Math.round(source?.fps || file?.framerate || info.framerate || 0)
  const codec = source?.codec || file?.codec
  const size = fmtBytes(file?.size || source?.size)
  const line = [linesOf(width, height), fps > 0 && `${fps} fps`, size].filter(Boolean).join(', ')
  if (!line) return null

  const playsSdr = info.is_hdr && info.has_sdr
  const heights = state
    ? [...new Set([height, ...(state.heights || []).filter((h) => h < height)])].sort((a, b) => b - a)
    : []
  const playsCodec = state && (info.has_crop || playsSdr ? 'H.264' : codecName(source?.codec))
  const tracks = state?.audio_tracks || []
  const audio =
    file?.audio &&
    (info.has_crop && tracks.length > 1 ? [audioSummary(state.edit.audio, tracks)] : audioOf(file.audio, tracks))
  // [label, value, what to add to it in a quieter voice]
  const facts = [
    ['Resolution', width && height && `${width} × ${height}`, aspectName(width, height)],
    ['Frame rate', fps > 0 && `${fps} fps`],
    ['Video format', codecName(codec), source?.bit_depth > 8 && `${source.bit_depth}-bit`],
    [
      'Dynamic range',
      info.is_hdr && (info.hdr_format === 'hlg' ? 'HLG' : 'HDR'),
      playsSdr && `plays as SDR${info.tonemap ? `, ${TONEMAP_LABELS[info.tonemap] || info.tonemap}` : ''}`,
    ],
    ['Audio', ...(audio || [])],
    ['Viewers get', playsCodec !== codecName(codec) && playsCodec],
    [
      'Qualities',
      heights.length > 1 && (
        <span className="tags">
          {heights.map((h) => (
            <span key={h}>{h}p</span>
          ))}
        </span>
      ),
    ],
    ['File size', size],
    ['File type', !file?.name && extension && extension.replace(/^\./, '').toUpperCase()],
  ].filter(([, value]) => value)
  return (
    <section ref={cardRef} className="file" aria-label="File details">
      <button type="button" aria-expanded={open} aria-controls={id} onClick={() => setOpen((o) => !o)}>
        <b>File details</b>
        {!open && <span className="t">{line}</span>}
        <ChevronIcon size={16} />
      </button>
      {open && (
        <dl id={id}>
          {facts.map(([name, value, more]) => (
            <div key={name}>
              <dt>{name}</dt>
              <dd>
                {value}
                {more && <small>{more}</small>}
              </dd>
            </div>
          ))}
          {file?.name && (
            <div className="whole">
              <dt>File name</dt>
              <dd>
                <FileName name={file.name} />
              </dd>
            </div>
          )}
        </dl>
      )}
    </section>
  )
}

/** Asks before reverting a video to its original. */
export const RevertDialog = ({ open, duration, onCancel, onRevert }) => (
  <Dialog open={open} onClose={onCancel} PaperProps={{ sx: { ...dialogPaperSx, maxWidth: 440 } }}>
    <DialogTitle sx={dialogTitleSx}>Revert to the original?</DialogTitle>
    <DialogContent>
      <DialogContentText sx={{ color: 'rgb(var(--fs-text) / max(0.667, var(--fs-least, 0)))' }}>
        Viewers get the whole {fmtShort(duration)} video back, and its copies are made again. The original file was
        never changed, and the editor keeps your segments to render again.
      </DialogContentText>
    </DialogContent>
    <DialogActions sx={{ px: 3, pb: 2, gap: 1 }}>
      <Button onClick={onCancel} sx={{ color: 'rgb(var(--fs-text) / max(0.533, var(--fs-least, 0)))', textTransform: 'none' }}>
        Keep the edit
      </Button>
      <Button variant="contained" onClick={onRevert} sx={{ textTransform: 'none' }} autoFocus>
        Revert
      </Button>
    </DialogActions>
  </Dialog>
)
