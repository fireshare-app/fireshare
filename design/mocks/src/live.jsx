import React from 'react'
import Box from '@mui/material/Box'
import ButtonBase from '@mui/material/ButtonBase'
import IconButton from '@mui/material/IconButton'
import CircularProgress from '@mui/material/CircularProgress'
import SettingsRoundedIcon from '@mui/icons-material/Settings'
import CheckIcon from '@mui/icons-material/Check'
import CloseIcon from '@mui/icons-material/Close'
import FlagOutlinedIcon from '@mui/icons-material/FlagOutlined'
import ContentCutIcon from '@mui/icons-material/ContentCut'
import EditOutlinedIcon from '@mui/icons-material/EditOutlined'
import DeleteOutlineIcon from '@mui/icons-material/DeleteOutline'
import PushPinOutlinedIcon from '@mui/icons-material/PushPinOutlined'
import PushPinIcon from '@mui/icons-material/PushPin'
import PollOutlinedIcon from '@mui/icons-material/PollOutlined'
import TimerOutlinedIcon from '@mui/icons-material/TimerOutlined'
import BlockIcon from '@mui/icons-material/Block'
import AddIcon from '@mui/icons-material/Add'
import ExpandLessIcon from '@mui/icons-material/ExpandLess'
import ErrorOutlineIcon from '@mui/icons-material/ErrorOutline'
import EmojiEmotionsOutlinedIcon from '@mui/icons-material/EmojiEmotionsOutlined'
import { ControlButton } from '@app/components/live/PlayerChrome'
import { Avatar, LIVE_COLORS as C, RoleBadge, clock, nameColors } from '@app/components/live/liveUi'
import { ChipToggle, Field, Note, SButton, SelectInput, SettingRow, SettingsCard, SettingsPage, SettingsSection, SwitchRow, TextInput } from '@app/components/settings/SettingsUI'
import { BOTH, Heading, LivePlayer, RoomPage, VOD_AT, VodPage, VodPlayer } from './clips'
import { Chat, LINES } from './pages'
import { SettingsScreen } from './library'
import { Pop, noop } from './watch'
import { scene } from './scene'

/** From the bottom of a phone: what a small video has no room for. */
export const Sheet = ({ title, children }) => (
  <Box sx={{ position: 'fixed', inset: 0, zIndex: 60, bgcolor: 'rgba(0,0,0,0.5)' }}>
    <Box role="dialog" aria-label={title} sx={{ position: 'absolute', left: 0, right: 0, bottom: 0, bgcolor: '#0A1929', borderTop: `1px solid ${C.border}`, borderRadius: '16px 16px 0 0', p: '8px 16px 20px', color: '#fff' }}>
      <Box sx={{ width: 36, height: 4, borderRadius: 2, bgcolor: 'rgba(255,255,255,0.22)', mx: 'auto', mb: '12px' }} />
      <Box sx={{ fontSize: 16, fontWeight: 700, mb: '8px' }}>{title}</Box>
      {children}
    </Box>
  </Box>
)

/** Phones open chat under the player, over the rest of the page. */
const PhoneChat = (p) => <Chat phone {...p} sx={{ position: 'fixed', left: 0, right: 0, bottom: 0, top: 267, zIndex: 20 }} />

// ── Quality ──

function QualityList({ limit, pick, onPick, sheet }) {
  const rows = [['Auto', pick === 'Auto' ? 'Now 1080p' : 'Fits your connection'], ['Source', '1080p60'], ['720p', '3 Mb/s'], ['480p', '1.2 Mb/s']]
  return (
    <>
      <Box role="radiogroup" aria-label="Quality">
        {rows.map(([name, hint]) => {
          const off = limit && name !== 'Source'
          return (
            <ButtonBase key={name} role="radio" aria-checked={pick === name} disabled={off} onClick={() => onPick(name)} sx={{ width: '100%', height: sheet ? 48 : 38, px: '10px', gap: '10px', borderRadius: '8px', justifyContent: 'flex-start', fontFamily: 'inherit', fontSize: sheet ? 15 : 13.5, fontWeight: 600, opacity: off ? 0.42 : 1, '&:hover': { bgcolor: 'rgba(194,224,255,0.12)' } }}>
              <CheckIcon sx={{ fontSize: 18, color: C.link, opacity: pick === name ? 1 : 0 }} />
              {name}
              <Box component="span" sx={{ ml: 'auto', pl: '20px', fontSize: 12.5, fontWeight: 500, color: C.muted }}>{hint}</Box>
            </ButtonBase>
          )
        })}
      </Box>
      {limit && <Box sx={{ m: '6px 4px 4px', p: '9px 11px', borderRadius: '8px', bgcolor: 'rgba(255,220,72,0.08)', border: '1px solid rgba(255,220,72,0.3)', fontSize: 12.5, lineHeight: 1.45, color: '#FFE58A' }}>The server is making as many sizes as it can right now. Try again in a few minutes.</Box>}
    </>
  )
}

function Quality({ phone, state }) {
  const [pick, setPick] = React.useState({ limit: 'Source', starting: '720p', chosen: '720p' }[state] || 'Auto')
  const open = ['menu', 'limit'].includes(state)
  const list = <QualityList limit={state === 'limit'} pick={pick} onPick={setPick} sheet={phone} />
  const gear = (
    <Box sx={{ position: 'relative' }}>
      <ControlButton label="Quality" sx={open ? { bgcolor: 'rgba(255,255,255,0.10)' } : undefined}><SettingsRoundedIcon sx={{ fontSize: '20px !important' }} /></ControlButton>
      {state !== 'starting' && pick !== 'Auto' && pick !== 'Source' && <Box sx={{ position: 'absolute', top: 0, right: -5, px: '3px', borderRadius: '4px', bgcolor: '#3399FF', color: '#fff', fontSize: 9, fontWeight: 800, lineHeight: '13px', pointerEvents: 'none' }}>{pick.replace('p', '')}</Box>}
      {open && !phone && (
        <Box sx={{ position: 'absolute', right: -40, bottom: 52, width: 264, p: '6px', borderRadius: '12px', bgcolor: '#132F4C', border: '1px solid #265D97', boxShadow: '0 18px 44px rgba(0,0,0,0.55)', color: '#fff' }}>
          <Box sx={{ px: '10px', pt: '5px', pb: '5px', fontSize: 11.5, fontWeight: 700, letterSpacing: '0.06em', color: C.faint }}>QUALITY</Box>
          {list}
        </Box>
      )}
    </Box>
  )
  const over = state === 'starting' && (
    <Box role="status" sx={{ position: 'absolute', top: phone ? 10 : 20, left: '50%', transform: 'translateX(-50%)', display: 'flex', alignItems: 'center', gap: '10px', height: 38, px: '14px', borderRadius: '999px', bgcolor: 'rgba(4,18,35,0.88)', border: `1px solid ${C.border}`, fontSize: 13.5, fontWeight: 600, whiteSpace: 'nowrap' }}>
      <CircularProgress size={16} thickness={5} sx={{ color: '#3399FF' }} />Starting 720p. Source plays until then.
    </Box>
  )
  return <RoomPage phone={phone} player={<LivePlayer phone={phone} tools={{ after: gear }} over={over} />} sheet={open && phone && <Sheet title="Quality">{list}</Sheet>} />
}

// ── Markers while live ──

const field = { height: 38, px: '12px', borderRadius: '8px', border: `1px solid ${C.border}`, bgcolor: '#0A1929', color: '#fff', font: 'inherit', fontSize: 14, width: '100%', outline: 0, '&:focus': { borderColor: '#3399FF' }, '&::placeholder': { color: C.faint, opacity: 1 } }

const MarkedCard = ({ sx }) => (
  <Box sx={{ p: '14px', borderRadius: '12px', bgcolor: '#132F4C', border: '1px solid #265D97', boxShadow: '0 18px 44px rgba(0,0,0,0.55)', color: '#fff', ...sx }}>
    <Box sx={{ display: 'flex', alignItems: 'center', gap: '8px', fontSize: 14, fontWeight: 700 }}><CheckIcon sx={{ fontSize: 18, color: '#4ADE80' }} />Marked at 1:24:18</Box>
    <Box component="input" aria-label="Name this marker" placeholder="Name it (optional)" defaultValue="Last ring clutch" sx={{ ...field, mt: '10px' }} />
    <Box sx={{ display: 'flex', gap: '8px', mt: '10px' }}>
      <SButton variant="primary" size="sm">Save name</SButton>
      <SButton variant="ghost" size="sm">Undo</SButton>
    </Box>
  </Box>
)

const SystemLine = ({ icon, children }) => (
  <Box sx={{ flexShrink: 0, display: 'flex', alignItems: 'center', justifyContent: 'center', gap: '7px', px: '16px', py: '7px', fontSize: 12.5, color: C.muted, '& svg': { fontSize: 16, color: C.link } }}>{icon}<span>{children}</span></Box>
)
const MARK_LINE = <SystemLine icon={<FlagOutlinedIcon />}><b style={{ color: '#fff' }}>Juno</b> marked 1:24:18, “Last ring clutch”</SystemLine>

const ComposerBar = ({ value, hint, error }) => (
  <Box sx={{ p: '14px 16px', borderTop: `1px solid ${C.rowBorder}`, color: '#fff' }}>
    {hint}
    <Box sx={{ display: 'flex', alignItems: 'center', pl: '12px', pr: '8px', height: 44, borderRadius: '10px', border: `1px solid ${error ? '#FF7A86' : '#3399FF'}`, bgcolor: '#0A1929' }}>
      <Box component="input" aria-label="Message" defaultValue={value} sx={{ flex: 1, minWidth: 0, border: 0, outline: 0, bgcolor: 'transparent', color: '#fff', font: 'inherit', fontSize: 14.5 }} />
      <EmojiEmotionsOutlinedIcon sx={{ fontSize: 20, color: C.muted }} />
    </Box>
    {error && <Box role="alert" sx={{ display: 'flex', gap: '6px', mt: '8px', fontSize: 12.5, lineHeight: 1.45, color: C.danger, '& svg': { fontSize: 16, mt: '1px' } }}><ErrorOutlineIcon />{error}</Box>}
  </Box>
)

const CommandHint = () => (
  <Box sx={{ mb: '8px', p: '10px 12px', borderRadius: '10px', bgcolor: '#132F4C', border: '1px solid #265D97', display: 'flex', gap: '10px', alignItems: 'center', fontSize: 13 }}>
    <FlagOutlinedIcon sx={{ fontSize: 19, color: C.link }} />
    <Box><b style={{ fontFamily: 'Consolas, Menlo, monospace' }}>/marker name</b><Box sx={{ color: C.muted, fontSize: 12.5, mt: '1px' }}>Marks this moment for the past stream</Box></Box>
  </Box>
)

function Markers({ phone, state }) {
  const open = state === 'marked'
  const flag = (
    <Box sx={{ position: 'relative' }}>
      <ControlButton label="Mark this moment (m)" sx={open || state === 'hover' ? { bgcolor: 'rgba(255,255,255,0.10)' } : undefined}><FlagOutlinedIcon sx={{ fontSize: '21px !important' }} /></ControlButton>
      {state === 'hover' && <Box sx={{ position: 'absolute', bottom: 46, left: '50%', transform: 'translateX(-50%)', px: '10px', height: 28, display: 'flex', alignItems: 'center', borderRadius: '6px', bgcolor: '#132F4C', border: '1px solid #265D97', color: '#fff', fontSize: 12.5, fontWeight: 600, whiteSpace: 'nowrap' }}>Mark this moment (m)</Box>}
      {open && !phone && <MarkedCard sx={{ position: 'absolute', right: -60, bottom: 52, width: 270 }} />}
    </Box>
  )
  const chat = { mod: true, lines: state === 'said' ? [...LINES.slice(3), MARK_LINE] : LINES, bottom: state === 'command' ? <ComposerBar value="/marker Last ring clutch" hint={<CommandHint />} /> : undefined }
  return (
    <RoomPage
      phone={phone}
      player={<LivePlayer phone={phone} tools={{ before: flag }} />}
      chat={chat}
      sheet={phone && (open ? <MarkedCard sx={{ position: 'fixed', left: 12, right: 12, bottom: 12, zIndex: 30 }} /> : ['command', 'said'].includes(state) ? <PhoneChat {...chat} /> : null)}
    />
  )
}

// ── Chapters on a past stream ──

const LEN = 11160
const MARKS = [[312, 'First drop, straight to the tower', 12], [2140, 'Patch notes reading', 30], [4021, 'Losing streak ends', 106], [6058, 'Last ring clutch', 213], [9270, 'Diamond promo game', 221]]

const Pins = ({ hover, phone }) => (
  <Box sx={{ position: 'absolute', left: 0, right: 0, bottom: '50%', height: 0 }}>
    {MARKS.map(([t, label]) => (
      <Box key={t} component="button" aria-label={`${label}, ${clock(t)}`} sx={{ position: 'absolute', left: `${(t / LEN) * 100}%`, bottom: -7, ml: '-7px', width: 14, height: 14, p: 0, border: 0, background: 'none', cursor: 'pointer', display: 'grid', placeItems: 'center' }}>
        <Box sx={{ width: (hover === t ? 12 : 9) - (phone ? 2 : 0), height: (hover === t ? 12 : 9) - (phone ? 2 : 0), transform: 'rotate(45deg)', borderRadius: '2px', bgcolor: '#FFDC48', border: '2px solid #041223' }} />
        {hover === t && (
          <Box sx={{ position: 'absolute', bottom: 26, left: '50%', transform: 'translateX(-50%)', width: phone ? 160 : 208, borderRadius: '10px', overflow: 'hidden', bgcolor: '#132F4C', border: '1px solid #265D97', color: '#fff', textAlign: 'left', boxShadow: '0 14px 34px rgba(0,0,0,0.55)' }}>
            {!phone && <Box component="img" src={scene('ember', 213)} alt="" sx={{ width: '100%', aspectRatio: '16 / 9', objectFit: 'cover', display: 'block' }} />}
            <Box sx={{ p: '9px 11px 10px', fontSize: 13, fontWeight: 700 }}>{label}<Box sx={{ color: C.muted, fontWeight: 500, fontSize: 12.5, mt: '1px' }}>{clock(t)}</Box></Box>
          </Box>
        )}
      </Box>
    ))}
  </Box>
)

function ChapterList({ phone, state }) {
  const owner = ['owner', 'edit', 'none'].includes(state)
  const act = { color: C.muted, '&:hover': { color: '#fff' } }
  const head = <Heading action={owner && <SButton size="sm" startIcon={<AddIcon sx={{ fontSize: 17 }} />}>Add at {clock(VOD_AT)}</SButton>}>Moments{state !== 'none' && <Box component="span" sx={{ color: C.faint, fontWeight: 600, ml: '8px' }}>{MARKS.length}</Box>}</Heading>
  if (state === 'none')
    return <Box sx={{ mb: 4 }}>{head}<Box sx={{ p: '22px', borderRadius: '12px', border: `1px dashed ${C.border}`, textAlign: 'center', fontSize: 13.5, color: C.muted, lineHeight: 1.55 }}>No moments were marked on this stream.<br />Add one here, or press the flag while you’re live. Only you see this note.</Box></Box>
  return (
    <Box sx={{ mb: 4 }}>
      {head}
      <Box sx={{ borderRadius: '12px', border: `1px solid ${C.rowBorder}`, bgcolor: '#0A1929', overflow: 'hidden' }}>
        {MARKS.map(([t, label, n], i) => {
          const now = i === 3
          const editing = state === 'edit' && i === 3
          return (
            <Box key={t} sx={{ position: 'relative', display: 'flex', alignItems: 'center', gap: phone ? '10px' : '14px', p: phone ? '9px 8px 9px 10px' : '9px 12px', borderTop: i ? `1px solid ${C.rowBorder}` : 0, bgcolor: now ? 'rgba(51,153,255,0.10)' : 'transparent', cursor: 'pointer', '&:hover': { bgcolor: now ? 'rgba(51,153,255,0.14)' : 'rgba(194,224,255,0.05)' } }}>
              <Box component="img" src={scene('ember', n)} alt="" sx={{ width: phone ? 72 : 88, aspectRatio: '16 / 9', objectFit: 'cover', borderRadius: '6px', flexShrink: 0 }} />
              {editing ? (
                <Box sx={{ flex: 1, minWidth: 0, display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
                  <Box component="input" aria-label="Name" defaultValue={label} sx={{ ...field, flex: '1 1 140px', width: 0, borderColor: '#3399FF' }} />
                  <SButton size="sm" variant="primary" sx={{ height: 38 }}>Save</SButton>
                </Box>
              ) : (
                <Box sx={{ flex: 1, minWidth: 0, display: phone ? 'block' : 'flex', alignItems: 'center', gap: '14px' }}>
                  <Box sx={{ width: phone ? 'auto' : 62, fontSize: 13, fontWeight: 600, color: C.link, fontVariantNumeric: 'tabular-nums' }}>{clock(t)}</Box>
                  <Box sx={{ fontSize: 14, fontWeight: 600, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{label}</Box>
                </Box>
              )}
              {now && !editing && !phone && <Box sx={{ fontSize: 12, fontWeight: 700, color: '#99CCF3' }}>Playing</Box>}
              {!editing && (phone ? <IconButton size="small" aria-label="Clip this" sx={act}><ContentCutIcon sx={{ fontSize: 19 }} /></IconButton> : <SButton size="sm" startIcon={<ContentCutIcon sx={{ fontSize: 15 }} />}>Clip this</SButton>)}
              {owner && !editing && <><IconButton size="small" aria-label={`Rename ${label}`} sx={act}><EditOutlinedIcon sx={{ fontSize: 19 }} /></IconButton>{!phone && <IconButton size="small" aria-label={`Remove ${label}`} sx={act}><DeleteOutlineIcon sx={{ fontSize: 20 }} /></IconButton>}</>}
              {editing && <IconButton size="small" aria-label="Remove" sx={{ color: C.danger }}><DeleteOutlineIcon sx={{ fontSize: 20 }} /></IconButton>}
            </Box>
          )
        })}
      </Box>
    </Box>
  )
}

const Chapters = ({ phone, state }) => <VodPage phone={phone} player={<VodPlayer phone={phone} marks={state !== 'none' && <Pins phone={phone} hover={state === 'hover' ? 6058 : null} />} />} lower={<ChapterList phone={phone} state={state} />} />

// ── Polls ──

const OPTIONS = [['Stay on Emberfall', 21], ['Drift league', 11], ['Viewer lobbies', 4]]

function Poll({ state, replay }) {
  const [vote, setVote] = React.useState(state === 'voted' || state === 'ended' ? 0 : null)
  const ended = state === 'ended' || replay
  const show = ended || vote !== null
  const counts = OPTIONS.map(([, n], i) => n + (vote === i && state === 'live' ? 1 : 0))
  const sum = counts.reduce((a, b) => a + b, 0)
  const top = Math.max(...counts)
  return (
    <Box sx={{ m: '12px 12px 4px', p: '14px', borderRadius: '12px', bgcolor: '#0A1929', border: `1px solid ${ended ? C.border : '#265D97'}`, color: '#fff', flexShrink: 0 }}>
      <Box sx={{ display: 'flex', alignItems: 'center', gap: '7px', fontSize: 12, fontWeight: 700, color: ended ? C.muted : '#99CCF3', '& svg': { fontSize: 17 } }}>
        <PollOutlinedIcon />{ended ? 'Poll ended' : 'Poll'}
        <Box sx={{ flex: 1 }} />
        {!ended && <Box sx={{ color: C.muted, fontWeight: 600, fontVariantNumeric: 'tabular-nums' }}>1:12 left</Box>}
        {state === 'host' && <SButton size="sm" sx={{ height: 26, px: '9px', ml: '4px', fontSize: 12 }}>End now</SButton>}
        {ended && !replay && <IconButton size="small" aria-label="Hide" sx={{ color: C.muted, p: '2px', my: '-3px' }}><CloseIcon sx={{ fontSize: 17 }} /></IconButton>}
      </Box>
      <Box sx={{ fontSize: 15, fontWeight: 700, mt: '7px', mb: '10px' }}>What next after this rank?</Box>
      <Box sx={{ display: 'flex', flexDirection: 'column', gap: '7px' }} role="radiogroup" aria-label="What next after this rank?">
        {OPTIONS.map(([label], i) => {
          const pct = Math.round((counts[i] / sum) * 100)
          const won = ended && counts[i] === top
          const results = show || state === 'host'
          return (
            <ButtonBase key={label} role="radio" aria-checked={vote === i} disabled={ended} onClick={() => setVote(i)} sx={{ position: 'relative', overflow: 'hidden', width: '100%', height: 38, px: '12px', gap: '8px', borderRadius: '8px', justifyContent: 'flex-start', fontFamily: 'inherit', fontSize: 13.5, fontWeight: 600, border: `1px solid ${vote === i ? '#3399FF' : C.border}`, bgcolor: 'rgba(255,255,255,0.03)', opacity: ended && !won ? 0.72 : 1, '&:hover': { borderColor: '#3399FF' } }}>
              {results && <Box sx={{ position: 'absolute', left: 0, top: 0, bottom: 0, width: `${pct}%`, bgcolor: won || vote === i ? 'rgba(51,153,255,0.32)' : 'rgba(194,224,255,0.11)' }} />}
              <Box component="span" sx={{ position: 'relative' }}>{label}</Box>
              {vote === i && <CheckIcon sx={{ position: 'relative', fontSize: 17, color: '#99CCF3' }} />}
              {results && <Box component="span" sx={{ position: 'relative', ml: 'auto', fontVariantNumeric: 'tabular-nums' }}>{pct}%</Box>}
            </ButtonBase>
          )
        })}
      </Box>
      <Box sx={{ mt: '9px', fontSize: 12.5, color: C.faint }}>{sum} votes{!ended && vote !== null && ' · You can change yours until it ends'}</Box>
    </Box>
  )
}

function PollForm({ full }) {
  const [opts, setOpts] = React.useState(full ? [...OPTIONS.map((o) => o[0]), 'Co-op night', 'Call it a night'] : ['Stay on Emberfall', 'Drift league', ''])
  const [time, setTime] = React.useState('2 min')
  return (
    <Box sx={{ position: 'absolute', inset: 0, top: 56, zIndex: 5, bgcolor: C.panel, display: 'flex', flexDirection: 'column', color: '#fff' }}>
      <Box sx={{ flex: 1, minHeight: 0, overflowY: 'auto', p: '16px', display: 'flex', flexDirection: 'column', gap: '16px' }}>
        <Box sx={{ display: 'flex', alignItems: 'center' }}><Box component="h2" sx={{ m: 0, fontSize: 16, fontWeight: 700, flex: 1 }}>New poll</Box><IconButton size="small" aria-label="Close" sx={{ color: C.muted }}><CloseIcon sx={{ fontSize: 20 }} /></IconButton></Box>
        <Field label="Question"><Box component="input" aria-label="Question" defaultValue="What next after this rank?" sx={field} /></Field>
        <Field label="Answers" hint={opts.length < 5 ? '2 to 5' : 'That’s the most a poll can have'}>
          <Box sx={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
            {opts.map((o, i) => (
              <Box key={i} sx={{ display: 'flex', gap: '4px', alignItems: 'center' }}>
                <Box component="input" aria-label={`Answer ${i + 1}`} placeholder={`Answer ${i + 1}`} value={o} onChange={(e) => setOpts(opts.map((x, k) => (k === i ? e.target.value : x)))} sx={field} />
                {opts.length > 2 && <IconButton size="small" aria-label={`Remove answer ${i + 1}`} onClick={() => setOpts(opts.filter((_, k) => k !== i))} sx={{ color: C.muted }}><CloseIcon sx={{ fontSize: 18 }} /></IconButton>}
              </Box>
            ))}
            {opts.length < 5 && <SButton size="sm" variant="ghost" startIcon={<AddIcon sx={{ fontSize: 17 }} />} onClick={() => setOpts([...opts, ''])} sx={{ alignSelf: 'flex-start' }}>Add answer</SButton>}
          </Box>
        </Field>
        <Field label="Runs for"><Box sx={{ display: 'flex', gap: '6px', flexWrap: 'wrap' }}>{['30 sec', '1 min', '2 min', '5 min', '10 min'].map((t) => <ChipToggle key={t} on={time === t} selected={time === t} checked={time === t} onClick={() => setTime(t)} onChange={() => setTime(t)}>{t}</ChipToggle>)}</Box></Field>
      </Box>
      <Box sx={{ p: '14px 16px', borderTop: `1px solid ${C.rowBorder}`, display: 'flex', gap: '8px' }}><SButton variant="primary" sx={{ flex: 1 }}>Start poll</SButton><SButton variant="ghost">Cancel</SButton></Box>
    </Box>
  )
}

const MOD_MENU = [[<PollOutlinedIcon />, 'New poll'], [<FlagOutlinedIcon />, 'Mark this moment'], '-', [<TimerOutlinedIcon />, 'Slow mode', { hint: 'Off' }], [<BlockIcon />, 'Muted and banned']]

function Polls({ phone, state }) {
  if (state === 'replay') {
    const lines = [...LINES.slice(5, 10), <Poll key="p" replay state="ended" />, ...LINES.slice(10, 13)]
    if (phone) return <Box><VodPage phone /><Chat replay phone lines={lines.slice(3)} sx={{ position: 'fixed', left: 0, right: 0, bottom: 0, top: 267, zIndex: 20 }} /></Box>
    return <VodPage chat={{ lines }} />
  }
  const mod = ['menu', 'compose', 'full', 'host'].includes(state)
  const chat = {
    mod,
    top: ['live', 'voted', 'host', 'ended'].includes(state) && <Poll key={state} state={state} />,
    over: state === 'menu' ? <Pop items={MOD_MENU} width={224} sx={{ top: 48, right: 40 }} /> : ['compose', 'full'].includes(state) ? <PollForm key={state} full={state === 'full'} /> : null,
  }
  return <RoomPage phone={phone} chat={chat} sheet={phone && <PhoneChat {...chat} />} />
}

// ── Pinned messages and blocked words ──

const Pinned = ({ small, mod }) => (
  <Box sx={{ m: '12px 12px 4px', p: '10px 8px 11px 12px', borderRadius: '12px', bgcolor: '#0F2B47', border: '1px solid #265D97', color: '#fff', display: 'flex', gap: '10px', flexShrink: 0 }}>
    <PushPinIcon sx={{ fontSize: 17, color: C.link, mt: '1px' }} />
    <Box sx={{ flex: 1, minWidth: 0, fontSize: 14, lineHeight: 1.45, ...(small && { whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }) }}>
      {!small && <Box sx={{ fontSize: 12, fontWeight: 600, color: C.muted, mb: '3px' }}>Pinned by Juno</Box>}
      <RoleBadge role="host" /><Box component="span" sx={{ fontWeight: 700, color: nameColors('Nova').color, mr: '6px' }}>Nova</Box>
      Viewer lobbies start at 9. Post your tag in chat and Juno will add you to the list.
    </Box>
    <Box sx={{ display: 'flex', alignItems: 'flex-start', mt: '-3px' }}>
      <IconButton size="small" aria-label={small ? 'Show the pinned message' : 'Shrink'} sx={{ color: C.muted, p: '3px' }}><ExpandLessIcon sx={{ fontSize: 19, transform: small ? 'rotate(180deg)' : 'none' }} /></IconButton>
      {mod && <IconButton size="small" aria-label="Unpin" sx={{ color: C.muted, p: '3px' }}><CloseIcon sx={{ fontSize: 18 }} /></IconButton>}
    </Box>
  </Box>
)

const MSG_MENU = [[<PushPinOutlinedIcon />, 'Pin message', { on: true }], [<DeleteOutlineIcon />, 'Delete message'], '-', 'TIME OUT', [<TimerOutlinedIcon />, '10 minutes'], [<TimerOutlinedIcon />, '1 hour'], '-', [<BlockIcon />, 'Ban kestrel', { danger: true }]]

function Pins2({ phone, state }) {
  const chat = {
    mod: state === 'menu' || state === 'mod',
    top: state === 'both' ? <><Pinned small /><Poll state="live" /></> : state === 'small' ? <Pinned small /> : ['pinned', 'mod'].includes(state) ? <Pinned mod={state === 'mod'} /> : null,
    ...(state === 'menu' && { menuAt: 6, menu: <Pop items={MSG_MENU} width={210} sx={{ top: 30, right: 12 }} /> }),
    ...(state === 'blocked' && { bottom: <ComposerBar value="this lobby is g4rbage" error="Not sent: it has a word this server blocks. Change it and try again." /> }),
  }
  return <RoomPage phone={phone} chat={chat} sheet={phone && <PhoneChat {...chat} />} />
}

// ── Settings ──

function QualitySettings({ phone, state }) {
  const [on, setOn] = React.useState(state !== 'off')
  const [sizes, setSizes] = React.useState(['720p', '480p'])
  return (
    <SettingsScreen phone={phone} active="live">
      <SettingsPage title="Live streaming" description="Let people on this server stream from OBS to their own room.">
        <SettingsSection title="Viewer quality" description="Smaller pictures for viewers on slow connections. Each is made only while someone is watching it.">
          <SettingsCard>
            <SwitchRow id="q-on" title="Offer lower qualities" description="Uses your server’s processor or graphics card while people watch them." checked={on} onChange={setOn} />
            <SettingRow nested title="Sizes" description="Only sizes smaller than the stream itself are offered." disabled={!on}>
              <Box sx={{ display: 'flex', gap: '6px' }}>{['720p', '480p'].map((s) => <ChipToggle key={s} on={sizes.includes(s)} selected={sizes.includes(s)} checked={sizes.includes(s)} disabled={!on} onClick={() => setSizes(sizes.includes(s) ? sizes.filter((x) => x !== s) : [...sizes, s])} onChange={noop}>{s}</ChipToggle>)}</Box>
            </SettingRow>
            <SettingRow nested title="At the same time" description="Across every room. At the limit, viewers stay on Source." disabled={!on} htmlFor="q-max">
              <SelectInput id="q-max" defaultValue="2" disabled={!on} sx={{ width: 150 }}><option value="1">1 size</option><option value="2">2 sizes</option><option value="4">4 sizes</option></SelectInput>
            </SettingRow>
          </SettingsCard>
          {on && state === 'cpu' && <Note tone="warn">This server has no graphics card set up for video, so each size keeps about 2 processor cores busy while it’s watched.</Note>}
        </SettingsSection>
      </SettingsPage>
    </SettingsScreen>
  )
}

const k = (Page) => (p) => <Page key={p.state} {...p} />
export const LIVE = [
  { id: 'live-quality', title: 'Live quality', sizes: BOTH, note: 'A settings button in the player, shown only when an administrator offers lower qualities. On a phone it opens from the bottom.', states: [['menu', 'Menu'], ['starting', 'Starting a size', 'A size is made only once someone asks for it, so the stream keeps playing meanwhile.'], ['chosen', '720p playing'], ['limit', 'Server at its limit']], render: k(Quality) },
  { id: 'live-marker', title: 'Mark a moment', sizes: BOTH, note: 'Only the streamer and moderators see the flag. The mark is made at once; naming it is optional.', states: [['default', 'Button'], ['hover', 'Hover'], ['marked', 'Marked'], ['command', 'From chat'], ['said', 'Shown in chat']], render: k(Markers) },
  { id: 'vod-moments', title: 'Moments on a past stream', sizes: BOTH, height: { desktop: 1240, phone: 1240 }, note: 'Yellow marks on the seek bar, and a list below. Click either to jump there.', states: [['default', 'Viewer'], ['hover', 'Hover on a mark'], ['owner', 'Streamer'], ['edit', 'Renaming'], ['none', 'None marked']], render: k(Chapters) },
  { id: 'live-poll', title: 'Polls', sizes: BOTH, note: 'Above the chat, so it doesn’t scroll away. Voting works here.', states: [['menu', 'Moderator’s menu'], ['compose', 'New poll'], ['full', 'Five answers'], ['live', 'Open'], ['voted', 'Voted'], ['host', 'Streamer’s view'], ['ended', 'Results'], ['replay', 'In the chat replay']], render: k(Polls) },
  { id: 'live-pin', title: 'Pinned message, blocked word', sizes: BOTH, note: 'One message at a time stays above the chat. Each viewer can shrink it.', states: [['menu', 'Pin it'], ['pinned', 'Pinned'], ['small', 'Shrunk'], ['mod', 'Moderator’s view'], ['both', 'With a poll', 'The pinned message shrinks to make room.'], ['blocked', 'Blocked word']], render: k(Pins2) },
  { id: 'live-quality-settings', title: 'Live quality setting', sizes: BOTH, note: 'In Settings, Live streaming. The page’s current settings stay above it and aren’t drawn here. Off by default.', states: [['on', 'On'], ['off', 'Off'], ['cpu', 'No graphics card']], render: k(QualitySettings) },
]
