import React from 'react'
import Box from '@mui/material/Box'
import ButtonBase from '@mui/material/ButtonBase'
import IconButton from '@mui/material/IconButton'
import CircularProgress from '@mui/material/CircularProgress'
import ContentCopyIcon from '@mui/icons-material/ContentCopy'
import CheckIcon from '@mui/icons-material/Check'
import LinkIcon from '@mui/icons-material/Link'
import CodeIcon from '@mui/icons-material/Code'
import TimerOutlinedIcon from '@mui/icons-material/TimerOutlined'
import LockIcon from '@mui/icons-material/Lock'
import OpenInNewIcon from '@mui/icons-material/OpenInNew'
import ChevronRightIcon from '@mui/icons-material/ChevronRight'
import ChevronLeftIcon from '@mui/icons-material/ChevronLeft'
import HighQualityOutlinedIcon from '@mui/icons-material/HighQualityOutlined'
import GraphicEqIcon from '@mui/icons-material/GraphicEq'
import SpeedIcon from '@mui/icons-material/Speed'
import LinkOffIcon from '@mui/icons-material/LinkOff'
import EmptyState from '@app/components/ui/EmptyState'
import { LIVE_COLORS as C } from '@app/components/live/liveUi'
import { ChipToggle, Field, SButton, Segmented, TextInput } from '@app/components/settings/SettingsUI'
import { BOTH, DialogHead, Overlay } from './clips'
import { AccessPanel } from './comments'
import { Sheet } from './live'
import { Ed } from './editor'
import { Shell } from './pages'
import { Player, URL_, WatchPage } from './watch'
import { scene } from './scene'
import logo from '@app/assets/logo.png'

const mono = { fontFamily: 'Consolas, Menlo, Monaco, monospace', fontSize: 13, color: '#CDD2D7' }
const label = { fontSize: 13, fontWeight: 600, color: '#E7EBF0' }

function CopyBox({ value, copied: start = false, disabled }) {
  const [copied, setCopied] = React.useState(start)
  return (
    <Box sx={{ display: 'flex', gap: '8px', opacity: disabled ? 0.45 : 1 }}>
      <Box sx={{ flex: 1, minWidth: 0, height: 42, display: 'flex', alignItems: 'center', px: '14px', borderRadius: '9px', border: `1px solid ${C.border}`, bgcolor: '#0A1929' }}>
        <Box sx={{ ...mono, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>{value}</Box>
      </Box>
      <SButton variant="primary" disabled={disabled} onClick={() => setCopied(true)} startIcon={copied ? <CheckIcon sx={{ fontSize: 18 }} /> : <ContentCopyIcon sx={{ fontSize: 17 }} />} sx={{ height: 42, minWidth: 104 }}>{copied ? 'Copied' : 'Copy'}</SButton>
    </Box>
  )
}

const Tick = ({ on, onChange, children }) => (
  <ButtonBase role="checkbox" aria-checked={on} onClick={() => onChange(!on)} sx={{ gap: '10px', fontFamily: 'inherit', fontSize: 14, fontWeight: 500, color: '#fff', minHeight: 32, justifyContent: 'flex-start' }}>
    <Box sx={{ width: 18, height: 18, borderRadius: '5px', border: `2px solid ${on ? '#3399FF' : 'rgba(255,255,255,0.4)'}`, bgcolor: on ? '#3399FF' : 'transparent', display: 'grid', placeItems: 'center' }}>{on && <CheckIcon sx={{ fontSize: 15 }} />}</Box>
    {children}
  </ButtonBase>
)
const Time = ({ on, value = '0:15', ...p }) => <Box component="input" aria-label="Start time" defaultValue={value} disabled={!on} sx={{ width: 72, height: 32, px: '10px', borderRadius: '8px', border: `1px solid ${C.border}`, bgcolor: '#0A1929', color: '#fff', font: 'inherit', fontSize: 13.5, textAlign: 'center', fontVariantNumeric: 'tabular-nums', opacity: on ? 1 : 0.4, outline: 0, '&:focus': { borderColor: '#3399FF' } }} {...p} />

function Radio({ on, title, body, onClick }) {
  return (
    <ButtonBase role="radio" aria-checked={on} onClick={onClick} sx={{ display: 'flex', alignItems: 'flex-start', justifyContent: 'flex-start', gap: '12px', width: '100%', p: '12px 14px', borderRadius: '10px', border: `1px solid ${on ? '#3399FF' : C.border}`, bgcolor: on ? 'rgba(51,153,255,0.10)' : 'rgba(255,255,255,0.02)', color: '#fff', fontFamily: 'inherit', textAlign: 'left' }}>
      <Box sx={{ width: 18, height: 18, mt: '1px', flexShrink: 0, borderRadius: '50%', border: `2px solid ${on ? '#3399FF' : 'rgba(255,255,255,0.4)'}`, display: 'grid', placeItems: 'center' }}>{on && <Box sx={{ width: 8, height: 8, borderRadius: '50%', bgcolor: '#3399FF' }} />}</Box>
      <Box><Box sx={{ fontSize: 14, fontWeight: 600 }}>{title}</Box><Box sx={{ fontSize: 12.5, color: C.muted, mt: '2px', lineHeight: 1.45 }}>{body}</Box></Box>
    </ButtonBase>
  )
}

function LinkTab({ owner, restricted, setRestricted, copied, go }) {
  const [at, setAt] = React.useState(copied)
  return (
    <>
      <Box sx={{ display: 'flex', flexDirection: 'column', gap: '10px' }}>
        <CopyBox key={at ? 'a' : 'b'} value={at ? `${URL_}?t=15` : URL_} copied={copied} disabled={restricted} />
        {restricted ? (
          <Box sx={{ fontSize: 13, color: C.muted, lineHeight: 1.5 }}>This link now works only for you and administrators. <Box component="button" onClick={() => go('expiring')} sx={{ all: 'unset', cursor: 'pointer', color: C.link, fontWeight: 600 }}>Create a link to share</Box></Box>
        ) : (
          <Box sx={{ display: 'flex', alignItems: 'center', gap: '10px' }}><Tick on={at} onChange={setAt}>Start at</Tick><Time on={at} /></Box>
        )}
      </Box>
      {owner && (
        <Box sx={{ pt: '18px', borderTop: `1px solid ${C.rowBorder}`, display: 'flex', flexDirection: 'column', gap: '8px' }} role="radiogroup" aria-label="Who can open it">
          <Box sx={{ ...label, mb: '2px' }}>Who can open it</Box>
          <Radio on={!restricted} onClick={() => setRestricted(false)} title="Anyone with the link" body="The video’s own link always works." />
          <Radio on={restricted} onClick={() => setRestricted(true)} title="Only links I create" body="The video leaves the public feed, and each link you make can expire or be turned off." />
        </Box>
      )}
    </>
  )
}

function EmbedTab({ phone, restricted }) {
  const [start, setStart] = React.useState(false)
  const [auto, setAuto] = React.useState(false)
  const [loop, setLoop] = React.useState(false)
  if (restricted) return <Box sx={{ p: '28px 20px', borderRadius: '12px', border: `1px dashed ${C.border}`, textAlign: 'center' }}><LockIcon sx={{ color: C.muted }} /><Box sx={{ fontWeight: 700, fontSize: 15, mt: '8px' }}>This video can’t be embedded</Box><Box sx={{ fontSize: 13.5, color: C.muted, mt: '4px', lineHeight: 1.5 }}>It opens only through links you create. Choose “Anyone with the link” to embed it.</Box></Box>
  const q = [start && 't=15', auto && 'autoplay=1', loop && 'loop=1'].filter(Boolean).join('&')
  const code = `<iframe src="https://clips.example.com/embed/3e9a71${q ? `?${q}` : ''}" width="640" height="360" allow="autoplay; fullscreen" allowfullscreen></iframe>`
  return (
    <>
      <Box sx={{ aspectRatio: '16 / 9', width: phone ? '100%' : 380, mx: 'auto', borderRadius: '10px', overflow: 'hidden', border: `1px solid ${C.border}` }}><EmbedPlayer small /></Box>
      <Box sx={{ display: 'flex', columnGap: '22px', rowGap: '4px', flexWrap: 'wrap', alignItems: 'center' }}>
        <Box sx={{ display: 'flex', alignItems: 'center', gap: '10px' }}><Tick on={start} onChange={setStart}>Start at</Tick><Time on={start} /></Box>
        <Tick on={auto} onChange={setAuto}>Play automatically, muted</Tick>
        <Tick on={loop} onChange={setLoop}>Loop</Tick>
      </Box>
      <Box sx={{ borderRadius: '10px', border: `1px solid ${C.border}`, bgcolor: '#0A1929', p: '12px 14px' }}><Box sx={{ ...mono, fontSize: 12.5, lineHeight: 1.6, overflowWrap: 'anywhere' }}>{code}</Box></Box>
      <Box sx={{ display: 'flex', justifyContent: 'flex-end', mt: '-6px' }}><SButton variant="primary" startIcon={<ContentCopyIcon sx={{ fontSize: 17 }} />}>Copy code</SButton></Box>
    </>
  )
}

const MADE = [
  { name: 'For the Discord', url: 'clips.example.com/s/Kd82mQ', left: '6 days left', views: 31 },
  { name: 'Tournament entry', url: 'clips.example.com/s/p4XwTn', left: '22 hours left', views: 4 },
  { name: 'Mika’s editor', url: 'clips.example.com/s/9RbZeu', left: 'Expired yesterday', views: 2, over: true },
]

function ExpiringTab({ phone, state }) {
  const [life, setLife] = React.useState(state === 'date' ? 'Pick a date' : '7 days')
  const rows = state === 'empty' ? [] : state === 'made' ? [{ name: 'Coach review', url: 'clips.example.com/s/Vn6cYa', left: '7 days left', views: 0, fresh: true }, ...MADE] : MADE
  return (
    <>
      <Box sx={{ display: 'flex', flexDirection: 'column', gap: '14px' }}>
        <Field label="Works for"><Box sx={{ display: 'flex', gap: '6px', flexWrap: 'wrap' }}>{['1 hour', '1 day', '7 days', 'Pick a date'].map((t) => <ChipToggle key={t} selected={life === t} onClick={() => setLife(t)}>{t}</ChipToggle>)}</Box></Field>
        {life === 'Pick a date' && <Field label="Until"><TextInput type="datetime-local" defaultValue="2027-01-04T18:00" sx={{ width: phone ? '100%' : 240, colorScheme: 'dark' }} /></Field>}
        <Field label="Name" hint="Only you see it."><Box sx={{ display: 'flex', gap: '8px' }}><TextInput placeholder="Who or what it’s for" aria-label="Name" key={state} defaultValue={state === 'made' ? '' : 'Coach review'} /><SButton variant="primary" sx={{ height: 38 }}>Create link</SButton></Box></Field>
      </Box>
      {rows.length > 0 && (
        <Box>
          <Box sx={{ ...label, mb: '8px' }}>Your links</Box>
          <Box sx={{ borderRadius: '12px', border: `1px solid ${C.rowBorder}`, bgcolor: '#0A1929', overflow: 'hidden' }}>
            {rows.map((r, i) => {
              const ask = state === 'revoke' && i === 0
              return (
                <Box key={r.url} sx={{ p: '11px 10px 11px 14px', borderTop: i ? `1px solid ${C.rowBorder}` : 0, bgcolor: r.fresh ? 'rgba(51,153,255,0.10)' : 'transparent' }}>
                  <Box sx={{ display: 'flex', alignItems: 'center', gap: '10px', opacity: r.over ? 0.6 : 1 }}>
                    <Box sx={{ flex: 1, minWidth: 0 }}>
                      <Box sx={{ fontSize: 14, fontWeight: 600 }}>{r.name}</Box>
                      <Box sx={{ fontSize: 12.5, color: C.muted, mt: '2px', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>{r.left} · {r.views} {r.views === 1 ? 'view' : 'views'}{!phone && <Box component="span" sx={{ ...mono, fontSize: 12, ml: '12px', color: C.faint }}>{r.url}</Box>}</Box>
                    </Box>
                    {!r.over && <SButton size="sm" startIcon={r.fresh ? <CheckIcon sx={{ fontSize: 16 }} /> : <ContentCopyIcon sx={{ fontSize: 15 }} />}>{r.fresh ? 'Copied' : 'Copy'}</SButton>}
                    <SButton size="sm" variant="ghost">{r.over ? 'Remove' : 'Turn off'}</SButton>
                  </Box>
                  {ask && (
                    <Box sx={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap', mt: '10px', mr: '4px', p: '10px 10px 10px 14px', borderRadius: '10px', bgcolor: 'rgba(255,122,134,0.07)', border: '1px solid rgba(255,122,134,0.3)', fontSize: 13.5 }}>
                      <Box sx={{ flex: phone ? '1 1 100%' : '1 1 170px', lineHeight: 1.45 }}>Turn it off now? Anyone who has it loses access, and it can’t be turned back on.</Box>
                      <SButton size="sm" variant="ghost">Keep it</SButton><SButton size="sm" variant="danger">Turn off</SButton>
                    </Box>
                  )}
                </Box>
              )
            })}
          </Box>
        </Box>
      )}
      {rows.length === 0 && <Box sx={{ fontSize: 13, color: C.muted, lineHeight: 1.5, p: '14px 16px', borderRadius: '10px', border: `1px dashed ${C.border}` }}>While “Anyone with the link” is on, the video’s own link still opens it after these expire. Change that under Link.</Box>}
    </>
  )
}

function Share({ phone, state }) {
  const [tab, setTab] = React.useState({ embed: 'embed', noembed: 'embed', expiring: 'expiring', empty: 'expiring', date: 'expiring', made: 'expiring', revoke: 'expiring' }[state] || 'link')
  const [restricted, setRestricted] = React.useState(['restricted', 'noembed', 'made', 'expiring', 'revoke'].includes(state))
  const owner = state !== 'viewer'
  return (
    <>
      <WatchPage phone={phone} />
      <Overlay phone={phone} width={580} label="Share">
        <DialogHead title="Share" sub="One grenade, three down" phone={phone} />
        <Box sx={{ px: phone ? 2 : 3, pb: '4px', flexShrink: 0 }}>
          <Segmented fullWidth value={tab} onChange={setTab} options={[{ value: 'link', label: 'Link', icon: <LinkIcon sx={{ fontSize: 18 }} /> }, { value: 'embed', label: 'Embed', icon: <CodeIcon sx={{ fontSize: 18 }} /> }, ...(owner ? [{ value: 'expiring', label: phone ? 'Expiring' : 'Expiring links', icon: <TimerOutlinedIcon sx={{ fontSize: 17 }} /> }] : [])]} />
        </Box>
        <Box sx={{ p: phone ? '18px 16px 24px' : '18px 24px 24px', overflowY: 'auto', display: 'flex', flexDirection: 'column', gap: '20px' }}>
          {tab === 'link' && <LinkTab owner={owner} restricted={restricted} setRestricted={setRestricted} copied={state === 'copied'} go={setTab} />}
          {tab === 'embed' && <EmbedTab phone={phone} restricted={restricted} />}
          {tab === 'expiring' && <ExpiringTab phone={phone} state={state} />}
        </Box>
      </Overlay>
    </>
  )
}

const Closed = ({ phone, state }) => (
  <Shell phone={phone} page={null} topBar={false} signedOut>
    <Box sx={{ height: '100%', display: 'grid', placeItems: 'center', px: 2 }}>
      {state === 'expired'
        ? <EmptyState framed={false} icon={TimerOutlinedIcon} title="This link has expired" description="Links like this work for a limited time. Ask the person who shared it for a new one." primaryAction={{ label: 'Back to home', to: '/' }} sx={{ maxWidth: 560 }} />
        : <EmptyState framed={false} icon={LinkOffIcon} title="This video isn’t available" description="It opens only through a link from its owner. If it’s yours, sign in to watch it." primaryAction={{ label: 'Sign in', to: '/login' }} secondaryAction={{ label: 'Back to home', to: '/' }} sx={{ maxWidth: 560 }} />}
    </Box>
  </Shell>
)

// ── Embedded player ──

const Brand = () => (
  <Box sx={{ position: 'absolute', top: 0, left: 0, right: 0, p: '12px 14px 34px', display: 'flex', alignItems: 'center', gap: '10px', background: 'linear-gradient(rgba(4,18,35,0.96), rgba(4,18,35,0.75) 45%, transparent)', color: '#fff' }}>
    <Box component="img" src={logo} alt="" sx={{ height: 26 }} />
    <Box sx={{ minWidth: 0 }}><Box sx={{ fontSize: 14, fontWeight: 700, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>One grenade, three down</Box></Box>
    <Box sx={{ flex: 1 }} />
    <IconButton size="small" aria-label="Open on Fireshare" sx={{ color: '#fff' }}><OpenInNewIcon sx={{ fontSize: 18 }} /></IconButton>
  </Box>
)

function EmbedPlayer({ small, state, phone }) {
  if (state === 'locked' || state === 'gone')
    return (
      <Box sx={{ position: 'relative', height: '100%', bgcolor: '#041223', color: '#fff', overflow: 'hidden', display: 'grid', placeItems: 'center' }}>
        {state === 'locked' && <Box component="img" src={scene('ember', 7)} alt="" sx={{ position: 'absolute', inset: 0, width: '100%', height: '100%', objectFit: 'cover', filter: 'blur(18px) brightness(.45)', transform: 'scale(1.1)' }} />}
        <Box sx={{ position: 'relative', textAlign: 'center', px: 2 }}>
          {state === 'locked' ? <LockIcon sx={{ fontSize: phone ? 30 : 40 }} /> : <LinkOffIcon sx={{ fontSize: phone ? 30 : 40, color: C.muted }} />}
          <Box sx={{ fontWeight: 700, fontSize: phone ? 15 : 18, mt: '6px' }}>{state === 'locked' ? 'This video needs a password' : 'This video isn’t available'}</Box>
          {state === 'locked' && <SButton variant="primary" size={phone ? 'sm' : undefined} startIcon={<OpenInNewIcon sx={{ fontSize: 17 }} />} sx={{ mt: '12px' }}>Unlock it on clips.example.com</SButton>}
        </Box>
      </Box>
    )
  return <Player phone={phone || small} compact={small} at={state === 'playing' ? 15 : 0} playing={state === 'playing'} over={!small && state !== 'playing' && <Brand />} />
}

/** Someone else's page, so the player is judged where it will live. */
const Embed = ({ phone, state }) => (
  <Box sx={{ minHeight: '100%', bgcolor: '#F4F1EA', color: '#26221C', fontFamily: 'Georgia, "Times New Roman", serif', px: phone ? '18px' : 0, py: phone ? '22px' : '52px' }}>
    <Box sx={{ width: phone ? '100%' : 760, mx: 'auto' }}>
      <Box sx={{ fontSize: 13.5, color: '#7A7062', fontFamily: 'Inter, sans-serif' }}>Friday Squad · Match notes</Box>
      <Box component="h1" sx={{ fontSize: phone ? 27 : 38, lineHeight: 1.15, m: '10px 0 14px', fontWeight: 700 }}>The grenade that won us the night</Box>
      <Box component="p" sx={{ fontSize: phone ? 16 : 18, lineHeight: 1.6, m: '0 0 22px' }}>We had one life, no armor and a single grenade. Three of them were waiting past the bridge, and nobody was going to blink first.</Box>
      <Box sx={{ aspectRatio: '16 / 9', width: '100%', overflow: 'hidden', bgcolor: '#000', fontFamily: 'Inter, sans-serif' }}><EmbedPlayer state={state} phone={phone} /></Box>
      <Box component="p" sx={{ fontSize: phone ? 16 : 18, lineHeight: 1.6, mt: '22px' }}>Mika says it was planned. Mika also says that about the bridge.</Box>
    </Box>
  </Box>
)

// ── The player's audio menu ──

const Row = ({ icon, name, value, back, on, big, sub }) => (
  <ButtonBase role={value === undefined && !back ? 'menuitemradio' : 'menuitem'} aria-checked={on} sx={{ width: '100%', minHeight: big ? 48 : 36, px: '10px', gap: '10px', borderRadius: '8px', justifyContent: 'flex-start', fontFamily: 'inherit', fontSize: big ? 15 : 13.5, fontWeight: 500, color: '#fff', textAlign: 'left', '&:hover': { bgcolor: 'rgba(255,255,255,0.10)' }, '& svg': { fontSize: 19 } }}>
    {back ? <ChevronLeftIcon /> : icon}
    <Box sx={{ fontWeight: back ? 700 : 500 }}>{name}{sub && <Box component="span" sx={{ color: '#FFFFFF80', ml: '8px', fontSize: 12.5 }}>{sub}</Box>}</Box>
    {value !== undefined && <Box sx={{ ml: 'auto', display: 'flex', alignItems: 'center', gap: '2px', color: '#FFFFFFA6', fontSize: 13 }}>{value}<ChevronRightIcon sx={{ fontSize: '18px !important' }} /></Box>}
  </ButtonBase>
)

function AudioMenu({ state, big, onPick }) {
  const [pick, setPick] = React.useState('Game')
  if (state === 'menu') return <><Row big={big} icon={<HighQualityOutlinedIcon />} name="Quality" value="Original" /><Row big={big} icon={<GraphicEqIcon />} name="Audio" value="Game" /><Row big={big} icon={<SpeedIcon />} name="Speed" value="Normal" /></>
  return (
    <>
      {!big && <><Row back name="Audio" /><Box sx={{ height: '1px', bgcolor: 'rgba(255,255,255,0.12)', m: '4px 0' }} /></>}
      {[['Game', 'Default'], ['Mic'], ['Discord']].map(([n, sub]) => <Box key={n} onClick={() => { setPick(n); onPick?.(n) }}><Row big={big} on={pick === n} name={n} sub={sub} icon={<CheckIcon sx={{ color: C.link, opacity: pick === n ? 1 : 0 }} />} /></Box>)}
    </>
  )
}

function Audio({ phone, state }) {
  const open = state === 'menu' || state === 'tracks'
  const menu = open && !phone && <Box role="menu" sx={{ position: 'absolute', right: 20, bottom: 68, width: 250, p: '6px', borderRadius: '12px', bgcolor: 'rgba(10,25,41,0.92)', backdropFilter: 'blur(10px)', border: '1px solid rgba(255,255,255,0.12)', boxShadow: '0 18px 44px rgba(0,0,0,0.5)' }}><AudioMenu state={state} /></Box>
  const note = { preparing: <><CircularProgress size={16} thickness={5} sx={{ color: '#3399FF' }} />Getting the Discord track ready</>, failed: <>The Discord track couldn’t be played. Still on Game.</> }[state]
  const over = note && <Box role="status" sx={{ position: 'absolute', top: phone ? 12 : 22, left: '50%', transform: 'translateX(-50%)', display: 'flex', alignItems: 'center', gap: '10px', minHeight: 38, px: '14px', borderRadius: '999px', bgcolor: 'rgba(4,18,35,0.88)', border: `1px solid ${C.border}`, fontSize: phone ? 12.5 : 13.5, fontWeight: 600, whiteSpace: 'nowrap' }}>{note}</Box>
  return <WatchPage phone={phone} player={<Player phone={phone} playing menu={menu} over={over} />} over={phone && open && <Sheet title={state === 'menu' ? 'Settings' : 'Audio'}><AudioMenu state={state} big /></Sheet>} />
}

const k = (Page) => (p) => <Page key={p.state} {...p} />
export const SHARING = [
  { id: 'share', title: 'Share', sizes: BOTH, note: 'One dialog in place of the scattered copy buttons. The tabs and options work.', states: [['link', 'Link'], ['copied', 'Copied, at a time'], ['restricted', 'Only links I create'], ['viewer', 'Someone else’s video', 'Viewers get the link and the embed, not the owner’s choices.'], ['embed', 'Embed'], ['noembed', 'Can’t be embedded']], render: k(Share) },
  { id: 'share-expiring', title: 'Expiring links', sizes: BOTH, note: 'Each link has its own name, end and view count.', states: [['empty', 'First link', 'The note shows until the owner chooses “Only links I create”.'], ['date', 'Until a date'], ['made', 'Just created', 'A new link is copied at once.'], ['expiring', 'Your links'], ['revoke', 'Turning one off']], render: k(Share) },
  { id: 'share-closed', title: 'Closed links', sizes: BOTH, note: 'What a visitor sees. Neither page names the video or its owner.', states: [['expired', 'Expired or turned off'], ['private', 'The video’s own link', 'Shown when the owner allows only links they create.']], render: k(Closed) },
  { id: 'embed', title: 'Embedded player', sizes: BOTH, note: 'On an example blog. The title and logo fade once it plays.', states: [['ready', 'Ready'], ['playing', 'Playing'], ['locked', 'Password', 'Unlocking can’t work inside another site, so it opens yours.'], ['gone', 'Not available']], render: k(Embed) },
  { id: 'audio', title: 'Choose the audio', sizes: BOTH, note: 'In the player’s settings menu, only on videos whose owner allows it.', states: [['menu', 'Settings menu'], ['tracks', 'Audio'], ['preparing', 'Getting it ready', 'The first time a track is picked. After that it’s instant.'], ['failed', 'Failed']], render: k(Audio) },
  { id: 'audio-owner', title: 'Allow audio choice', sizes: ['desktop', 'narrow'], note: 'In the editor’s Access panel. Off until the owner turns it on, and each extra track is ticked by hand.', states: [['off', 'Off'], ['on', 'On']], render: ({ state }) => <Ed key={state} tool="access" panel={<AccessPanel tracks audio={state === 'on'} />} /> },
]
