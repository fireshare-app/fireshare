import React from 'react'
import { MAX_DB, MIN_DB, dbText } from './editModel'
import { Note, Segmented, Switch, SwitchRow, trackSub } from './ui'

const meterWidth = (db) => (Number.isFinite(db) ? Math.max(0, Math.min(100, ((db + 48) / 48) * 100)) : 0)

/** The preview's sound levels, read a few times a second while it plays. */
const useLevels = (engine) => {
  const [levels, setLevels] = React.useState(null)
  React.useEffect(() => {
    let raf = null
    let last = 0
    const read = (now) => {
      if (now - last > 66) {
        last = now
        setLevels(engine.levels())
      }
      raf = requestAnimationFrame(read)
    }
    raf = requestAnimationFrame(read)
    return () => cancelAnimationFrame(raf)
  }, [engine])
  return levels
}

const AudioPanel = ({ engine, tracks, view, solo, onSolo, onChange, montage }) => {
  const levels = useLevels(engine)
  const many = tracks.length > 1
  const mix = view.mode === 'mix' || !many
  const onNames = view.tracks.filter((t) => t.on).map((t) => tracks[t.index]?.name)
  const setTrack = (index, patch, key) =>
    onChange({ ...view, tracks: view.tracks.map((t) => (t.index === index ? { ...t, ...patch } : t)) }, key)

  if (!tracks.length) {
    return (
      <>
        <div className="e-ih">
          <h2>Audio</h2>
        </div>
        <div className="e-ib">
          <Note>This video has no audio tracks, so the edit is silent.</Note>
        </div>
      </>
    )
  }

  const peak = levels?.peak
  const measured = Number.isFinite(peak)
  const clips = !view.loudnorm && measured && peak > -0.5
  const mixNote = view.loudnorm
    ? 'Loudness is evened out after the mix, so the peak above is only a guide.'
    : !measured
      ? 'Play the edit to see whether the mix clips.'
      : clips
        ? 'This will clip. Turn a track down, or even out the loudness.'
        : 'Headroom left, nothing clips.'

  return (
    <>
      <div className="e-ih">
        <h2>Audio</h2>
        <span className="pillgray">
          {tracks.length} track{tracks.length === 1 ? '' : 's'} in the file
        </span>
      </div>
      <div className="e-ib">
        {montage && <Note>These are the tracks of “{montage}”. Clips of other videos play their own sound.</Note>}
        {many && (
          <div className="sec">
            <div className="lbl" style={{ margin: 0 }}>
              The edit plays
            </div>
            <Segmented
              label="Audio mode"
              value={view.mode}
              onChange={(mode) => onChange({ ...view, mode })}
              options={[
                ['mix', 'Mix tracks'],
                ['one', 'One track'],
              ]}
            />
            <span style={{ fontSize: 12.5, color: 'rgb(var(--fs-text) / max(0.6, var(--fs-least, 0)))', lineHeight: 1.5 }}>
              {view.mode === 'mix'
                ? `${onNames.length} of ${tracks.length} tracks mixed into one stereo track${onNames.length ? `: ${onNames.join(', ')}` : ''}.`
                : `Only track ${view.one + 1}, ${tracks[view.one]?.name}, plays. The rest are left out.`}
            </span>
          </div>
        )}

        {mix && (
          <>
            <div className="sec" style={{ gap: 8 }}>
              {view.tracks.map((t) => {
                const info = tracks[t.index]
                if (!info) return null
                const soloed = solo === t.index
                const level = levels?.tracks?.[t.index]
                return (
                  <div key={t.index} className={`trk${t.on ? '' : ' off'}${soloed ? ' solo' : ''}`}>
                    <div className="row2" style={{ gap: 10 }}>
                      {many && <Switch on={t.on} label={`Include ${info.name}`} onChange={(on) => setTrack(t.index, { on })} />}
                      <span className="tnum">{t.index + 1}</span>
                      <div className="grow">
                        <div style={{ fontSize: 13.5, fontWeight: 600, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{info.name}</div>
                        <div style={{ fontSize: 11.5, color: 'rgb(var(--fs-text) / max(0.502, var(--fs-least, 0)))', marginTop: 1 }}>{trackSub(info)}</div>
                      </div>
                      {many && (
                        <button
                          className={`solob${soloed ? ' on' : ''}`}
                          type="button"
                          aria-pressed={soloed}
                          aria-label={`Solo ${info.name}`}
                          title="Solo: hear only this track while you edit"
                          onClick={() => onSolo(soloed ? null : t.index)}
                        >
                          S
                        </button>
                      )}
                    </div>
                    <div className="row2" style={{ gap: 10 }}>
                      <input
                        className="range grow"
                        type="range"
                        min={MIN_DB}
                        max={MAX_DB}
                        step="0.5"
                        value={t.db}
                        disabled={!t.on}
                        onChange={(e) => setTrack(t.index, { db: Number(e.target.value) }, `db-${t.index}`)}
                        onDoubleClick={() => setTrack(t.index, { db: 0 })}
                        aria-label={`${info.name} level in decibels`}
                      />
                      <span className="tc" style={{ width: 72, flex: 'none', whiteSpace: 'nowrap', textAlign: 'right', fontSize: 13, fontWeight: 600 }}>
                        {dbText(t.db)}
                      </span>
                    </div>
                    <div className="meter" aria-hidden="true">
                      <i style={{ width: `${t.on ? meterWidth(level) : 0}%` }} />
                      <b />
                    </div>
                  </div>
                )
              })}
            </div>
            <div className="card2" style={{ gap: 10 }}>
              <div className="row2">
                <span className="grow" style={{ fontSize: 13.5, fontWeight: 600 }}>
                  Mix
                </span>
                <span className="tc" style={{ fontSize: 13, color: clips ? 'var(--fs-warn, #F5A37C)' : 'rgb(var(--fs-text) / 0.8)' }}>
                  {measured ? `peaks at ${peak >= 0 ? '+' : '−'}${Math.abs(peak).toFixed(1)} dBFS` : 'not measured yet'}
                </span>
              </div>
              <div className="meter" aria-hidden="true">
                <i style={{ width: `${meterWidth(levels?.mix)}%` }} />
                <b />
              </div>
              <span style={{ fontSize: 12, color: 'rgb(var(--fs-text) / max(0.6, var(--fs-least, 0)))', lineHeight: 1.5 }}>{mixNote}</span>
              <SwitchRow
                label="Even out the loudness"
                hint="loudnorm to −14 LUFS, so quiet and loud clips play at a similar volume"
                on={view.loudnorm}
                onChange={(loudnorm) => onChange({ ...view, loudnorm })}
              />
            </div>
          </>
        )}

        {!mix && (
          <div className="sec" style={{ gap: 8 }} role="radiogroup" aria-label="Track to play">
            {tracks.map((info) => {
              const picked = view.one === info.index
              return (
                <button
                  key={info.index}
                  className={`pick1${picked ? ' on' : ''}`}
                  type="button"
                  role="radio"
                  aria-checked={picked}
                  onClick={() => onChange({ ...view, one: info.index })}
                >
                  <span className={`radio${picked ? ' on' : ''}`} />
                  <span className="tnum">{info.index + 1}</span>
                  <span className="grow">
                    <span style={{ display: 'block', fontSize: 13.5, fontWeight: 600 }}>{info.name}</span>
                    <span style={{ display: 'block', fontSize: 11.5, color: 'rgb(var(--fs-text) / max(0.502, var(--fs-least, 0)))', marginTop: 1 }}>{trackSub(info)}</span>
                  </span>
                </button>
              )
            })}
          </div>
        )}

        {many && !montage && (
          <>
            <div className="hr2" />
            <SwitchRow
              label="Also keep the original tracks"
              hint="Adds them after the edit's audio, for downloads. Browsers play only the first track."
              on={view.keep_originals}
              onChange={(keep_originals) => onChange({ ...view, keep_originals })}
            />
          </>
        )}
        <Note>
          {many
            ? `Track names come from the file, and the levels apply to the whole edit. A segment muted in Cut stays silent. Without an edit, viewers hear only ${(tracks.find((t) => t.default) || tracks[0]).name}, the track the file plays first.`
            : 'The level applies to the whole edit. A segment muted in Cut stays silent.'}
        </Note>
      </div>
    </>
  )
}

export default AudioPanel
