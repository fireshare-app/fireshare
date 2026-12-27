import React from 'react'
import { Link } from 'react-router-dom'
import { Button, Dialog, DialogActions, DialogContent, DialogContentText, DialogTitle } from '@mui/material'
import './videoEditCards.css'
import { fmt, fmtAbout, fmtShort, jobProgress, jobSecondsLeft, layout } from '../editor/editModel'
import { codecName, fmtBytes } from '../editor/ui'
import { stepTitle } from '../editor/RenderPanels'
import { TONEMAP_LABELS } from './TonemapCompareModal'
import { dialogPaperSx, dialogTitleSx } from '../../common/modalStyles'

const ASPECTS = [
  [16 / 9, '16:9'],
  [21 / 9, '21:9'],
  [64 / 27, '21:9'],
  [32 / 9, '32:9'],
  [4 / 3, '4:3'],
  [1, '1:1'],
  [9 / 16, '9:16'],
  [16 / 10, '16:10'],
]

const aspectName = (w, h) => {
  if (!w || !h) return null
  const r = w / h
  const hit = ASPECTS.find(([v]) => Math.abs(v - r) / v < 0.02)
  return hit ? hit[1] : null
}

/** Two lengths in words, to hundredths only when whole seconds would make them look the same. */
const lengths = (a, b) => (fmtShort(a) === fmtShort(b) ? [fmt(a), fmt(b)] : [fmtShort(a), fmtShort(b)])

/** The audio of the saved edit as the info card says it: "3 of 4 tracks mixed". */
const audioSummary = (audio, tracks) => {
  if (!tracks.length) return 'None'
  const of = (n) => `${n} of ${tracks.length} tracks`
  if (!audio) return tracks.length > 1 ? `${tracks.find((t) => t.default)?.name || tracks[0].name} · ${of(1)}` : tracks[0].name
  let text
  if (audio.mode === 'one') text = `${tracks[audio.one]?.name || `Track ${audio.one + 1}`} only`
  else {
    const on = audio.tracks.filter((t) => t.on)
    text = on.length === 1 ? `${tracks[on[0].index]?.name || 'One track'} only` : on.length === tracks.length ? `All ${tracks.length} tracks mixed` : `${of(on.length)} mixed`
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
      <div className="prog" role="progressbar" aria-valuenow={queued ? 0 : percent} aria-valuemin={0} aria-valuemax={100} aria-label="Render progress">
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

/** What the video is: its edit (with Revert…), dynamic range, resolution, audio and the
 * files it plays from. `state` is the editor's, for those who can edit it; without it
 * the card says what the video's info alone can. */
export const VideoInfoCard = ({ info, extension, state, rendering, onRevert }) => {
  const source = state?.source
  const tracks = state?.audio_tracks || []
  const hasEdit = Boolean(info.has_crop)
  const editLength = state && hasEdit ? layout(state.edit).total : info.duration
  const segments = info.edit_summary?.segments || 1
  const joins = info.edit_summary?.transitions || 0
  const editTitle =
    segments > 1 || joins
      ? `Edited: ${segments} segment${segments === 1 ? '' : 's'}${joins ? `, ${joins} transition${joins === 1 ? '' : 's'}` : ''}`
      : 'Trimmed'
  const width = source?.width || info.width
  const height = source?.height || info.height
  const aspect = aspectName(width, height)
  const fps = source?.fps || info.framerate
  const playsSdr = info.is_hdr && info.has_sdr
  const heights = state
    ? [...new Set([height, ...(state.heights || []).filter((h) => h < height)])].sort((a, b) => b - a)
    : [height, ...[1080, 720, 480].filter((h) => h < height && info[`has_${h}p`])]
  const playsCodec = hasEdit || playsSdr ? 'H.264' : codecName(source?.codec)

  return (
    <div className="vmc">
      {hasEdit && (
        <>
          <div className="row" style={{ alignItems: 'flex-start' }}>
            <svg className="mic" viewBox="0 0 24 24" aria-hidden="true" style={{ marginTop: 1 }}>
              <path d="M9.64 7.64c.23-.5.36-1.05.36-1.64 0-2.21-1.79-4-4-4S2 3.79 2 6s1.79 4 4 4c.59 0 1.14-.13 1.64-.36L10 12l-2.36 2.36C7.14 14.13 6.59 14 6 14c-2.21 0-4 1.79-4 4s1.79 4 4 4 4-1.79 4-4c0-.59-.13-1.14-.36-1.64L12 14l7 7h3v-1L9.64 7.64zM6 8c-1.1 0-2-.89-2-2s.9-2 2-2 2 .89 2 2-.9 2-2 2zm0 12c-1.1 0-2-.89-2-2s.9-2 2-2 2 .89 2 2-.9 2-2 2zM19 3l-6 6 2 2 7-7V3z" />
            </svg>
            <div className="grow">
              <div style={{ fontSize: 14, fontWeight: 600 }}>{editTitle}</div>
              <div style={{ fontSize: 12.5, color: '#FFFFFF99', marginTop: 3 }}>
                {lengths(editLength, source?.duration ?? info.duration).join(' cut from the ')} original
              </div>
            </div>
            {state && onRevert && (
              <button className="obtn" type="button" onClick={onRevert} disabled={rendering}>
                Revert…
              </button>
            )}
          </div>
          <div className="hr" />
        </>
      )}
      {info.is_hdr && (
        <div className="row">
          <span className="hdr">{info.hdr_format === 'hlg' ? 'HLG' : 'HDR'}</span>
          <span style={{ fontSize: 13 }}>
            {playsSdr ? `Plays as SDR${info.tonemap ? ` · ${TONEMAP_LABELS[info.tonemap] || info.tonemap}` : ''}` : 'Plays as HDR'}
          </span>
        </div>
      )}
      <dl className="kv">
        {width && height && (
          <>
            <dt>Resolution</dt>
            <dd>
              {width}×{height}
              {aspect ? ` · ${aspect}` : ''}
            </dd>
          </>
        )}
        {fps ? (
          <>
            <dt>Frame rate</dt>
            <dd>{Math.round(fps)} fps</dd>
          </>
        ) : null}
        {state && (
          <>
            <dt>Audio</dt>
            <dd>{audioSummary(state.edit.audio, tracks)}</dd>
          </>
        )}
        {playsCodec && heights.length > 0 && (
          <>
            <dt>Plays as</dt>
            <dd>
              {playsCodec} · {heights.map((h) => `${h}p`).join(', ')}
            </dd>
          </>
        )}
        {/* What a download gives back: the file as it was uploaded. */}
        {extension && (
          <>
            <dt>File type</dt>
            <dd>{extension.replace(/^\./, '').toUpperCase()}</dd>
          </>
        )}
        {source?.codec && (
          <>
            <dt>Original</dt>
            <dd>
              {[codecName(source.codec) + (source.bit_depth > 8 ? ` ${source.bit_depth}-bit` : ''), source.size && fmtBytes(source.size)].filter(Boolean).join(' · ')}
            </dd>
          </>
        )}
      </dl>
    </div>
  )
}

/** Asks before reverting a video to its original. */
export const RevertDialog = ({ open, duration, onCancel, onRevert }) => (
  <Dialog open={open} onClose={onCancel} PaperProps={{ sx: { ...dialogPaperSx, maxWidth: 440 } }}>
    <DialogTitle sx={dialogTitleSx}>Revert to the original?</DialogTitle>
    <DialogContent>
      <DialogContentText sx={{ color: '#FFFFFFAA' }}>
        Viewers get the whole {fmtShort(duration)} video back, and its copies are made again. The original file was never changed, and the
        editor keeps your segments to render again.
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
