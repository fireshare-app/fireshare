import React from 'react'
import Box from '@mui/material/Box'
import ButtonBase from '@mui/material/ButtonBase'
import IconButton from '@mui/material/IconButton'
import MuiAlert from '@mui/material/Alert'
import CheckIcon from '@mui/icons-material/Check'
import CloseIcon from '@mui/icons-material/Close'
import RestoreIcon from '@mui/icons-material/Restore'
import DeleteOutlineIcon from '@mui/icons-material/DeleteOutline'
import DeleteForeverOutlinedIcon from '@mui/icons-material/DeleteForeverOutlined'
import EditOutlinedIcon from '@mui/icons-material/EditOutlined'
import IosShareIcon from '@mui/icons-material/IosShare'
import DriveFileMoveOutlinedIcon from '@mui/icons-material/DriveFileMoveOutlined'
import DownloadIcon from '@mui/icons-material/Download'
import CloudUploadOutlinedIcon from '@mui/icons-material/CloudUploadOutlined'
import EmptyState from '@app/components/ui/EmptyState'
import { Avatar, LIVE_COLORS as C } from '@app/components/live/liveUi'
import { Note, SButton, Segmented, SettingRow, SettingsCard, SettingsPage, SettingsSection, TextInput } from '@app/components/settings/SettingsUI'
import { BOTH, Overlay } from './clips'
import { LIBRARY, LibraryPage, SettingsScreen, VideoCard, VideoGrid } from './library'
import { Pop } from './watch'
import { scene } from './scene'

const GONE = [
  { ...LIBRARY[0], title: 'Tower drop, late', n: 136, left: 30, size: '412 MB' },
  { ...LIBRARY[1], title: 'Under the bus', n: 27, left: 28, size: '96 MB' },
  { ...LIBRARY[7], title: 'Elevator camp', n: 142, left: 27, size: '71 MB', by: 'nova' },
  { ...LIBRARY[2], title: 'Who left the gate open', n: 226, left: 19, size: '188 MB' },
  { title: 'Lap record, 1:58.2', game: 'drift', n: 33, views: 12, duration: 121, left: 11, size: '240 MB', by: 'nova' },
  { title: 'Menu music, 4 minutes', game: 'ember', n: 206, views: 3, duration: 252, left: 2, size: '510 MB', by: 'nova' },
]
const OTHERS = [
  { title: 'Bridge ambush, take 2', game: 'ember', n: 118, views: 9, duration: 64, left: 29, size: '133 MB', by: 'kestrel' },
  { title: 'Wrong turn', game: 'drift', n: 40, views: 5, duration: 18, left: 23, size: '38 MB', by: 'mika' },
]

/** The app's message at the bottom of the page, with room for an action. */
const Toast = ({ children, action, severity = 'success', phone }) => (
  <Box sx={{ position: 'fixed', left: phone ? 12 : '50%', right: phone ? 12 : 'auto', bottom: phone ? 12 : 24, transform: phone ? 'none' : 'translateX(-50%)', zIndex: 1400 }}>
    <MuiAlert elevation={6} variant="filled" severity={severity} action={<Box sx={{ display: 'flex', alignItems: 'center', gap: '2px' }}>{action && <ButtonBase sx={{ px: '10px', height: 30, borderRadius: '6px', fontFamily: 'inherit', fontSize: 14, fontWeight: 700, whiteSpace: 'nowrap', flexShrink: 0, color: 'inherit', bgcolor: 'rgba(255,255,255,0.16)', '&:hover': { bgcolor: 'rgba(255,255,255,0.28)' } }}>{action}</ButtonBase>}<IconButton size="small" color="inherit" aria-label="Close"><CloseIcon sx={{ fontSize: 18 }} /></IconButton></Box>}>{children}</MuiAlert>
  </Box>
)

function Confirm({ phone, title, body, action }) {
  return (
    <Box sx={{ position: 'fixed', inset: 0, zIndex: 1300, display: 'flex', alignItems: 'center', justifyContent: 'center', bgcolor: 'rgba(0,0,0,0.62)', p: 2 }}>
      <Box role="alertdialog" aria-label={title} sx={{ width: 420, maxWidth: '100%', bgcolor: '#041223', border: '1px solid #FFFFFF1A', borderRadius: '12px', boxShadow: '0 16px 48px #00000099', p: phone ? 3 : 4, color: '#fff' }}>
        <Box component="h2" sx={{ m: 0, fontSize: 20, fontWeight: 800, lineHeight: 1.35 }}>{title}</Box>
        <Box sx={{ fontSize: 14, color: '#FFFFFFB3', lineHeight: 1.6, mt: 1.5, mb: 3.5 }}>{body}</Box>
        <Box sx={{ display: 'flex', gap: 1.5 }}>
          <SButton sx={{ flex: 1 }}>Cancel</SButton>
          <SButton sx={{ flex: 1, bgcolor: '#EF5350', borderColor: '#EF5350', color: '#fff', '&:hover': { bgcolor: '#C62828', borderColor: '#C62828' } }} startIcon={<DeleteForeverOutlinedIcon sx={{ fontSize: 18 }} />}>{action}</SButton>
        </Box>
      </Box>
    </Box>
  )
}

function TrashCard({ v, who, selected, selecting, onSelect }) {
  const soon = v.left <= 3
  return (
    <VideoCard
      v={v}
      faded
      selected={selected}
      thumb={
        <>
          <ButtonBase role="checkbox" aria-checked={selected} aria-label={`Select ${v.title}`} onClick={onSelect} sx={{ position: 'absolute', top: 10, left: 10, width: 26, height: 26, borderRadius: '7px', border: `2px solid ${selected ? '#2684FF' : 'rgba(255,255,255,0.75)'}`, bgcolor: selected ? '#2684FF' : 'rgba(0,0,0,0.5)', color: '#fff' }}>{selected && <CheckIcon sx={{ fontSize: 19 }} />}</ButtonBase>
          <Box sx={{ position: 'absolute', bottom: 8, left: 8, px: '8px', height: 24, display: 'flex', alignItems: 'center', borderRadius: '5px', fontSize: 12.5, fontWeight: 700, bgcolor: soon ? '#5A1722' : 'rgba(0,0,0,0.75)', color: soon ? '#FFC2C8' : '#fff' }}>{v.left} {v.left === 1 ? 'day' : 'days'} left</Box>
        </>
      }
      foot={
        <Box sx={{ display: 'flex', alignItems: 'center', gap: '6px', mt: '9px', pr: '8px' }}>
          <Box sx={{ flex: 1, minWidth: 0, display: 'flex', alignItems: 'center', gap: '8px', fontSize: 13, color: '#FFFFFF80', whiteSpace: 'nowrap' }}>
            {who && <Box sx={{ display: 'flex', alignItems: 'center', gap: '6px', color: '#fff', fontWeight: 500 }}><Avatar name={v.by} size={18} />{v.by}</Box>}
            {v.size}
          </Box>
          <Box sx={{ display: 'flex', gap: '6px', visibility: selecting ? 'hidden' : 'visible' }}>
            <SButton size="sm" startIcon={<RestoreIcon sx={{ fontSize: 17 }} />}>Restore</SButton>
            <IconButton size="small" aria-label={`Delete ${v.title} for good`} sx={{ width: 32, height: 32, borderRadius: '8px', color: C.danger, '&:hover': { bgcolor: 'rgba(255,122,134,0.12)' } }}><DeleteForeverOutlinedIcon sx={{ fontSize: 20 }} /></IconButton>
          </Box>
        </Box>
      }
    />
  )
}

function Trash({ phone, state }) {
  const [sel, setSel] = React.useState(state === 'selected' || state === 'delete' ? [GONE[1].title, GONE[2].title] : [])
  const [who, setWho] = React.useState('all')
  const [kind, setKind] = React.useState('all')
  const admin = state === 'admin'
  const base = admin && who === 'all' ? [OTHERS[0], GONE[0], GONE[1], OTHERS[1], ...GONE.slice(2)] : state === 'restored' ? GONE.slice(1) : GONE
  const items = state === 'empty' || kind === 'images' ? [] : base
  const toggle = (t) => setSel(sel.includes(t) ? sel.filter((x) => x !== t) : [...sel, t])
  const over = {
    delete: <Confirm phone={phone} title="Delete 2 videos for good?" body="Their files, comments and links are removed now and can’t be brought back. This frees 167 MB." action="Delete" />,
    emptying: <Confirm phone={phone} title="Empty the trash?" body="6 videos are removed now and can’t be brought back. This frees 1.5 GB." action="Empty trash" />,
    restored: <Toast phone={phone} action="View">Restored “Tower drop, late”.</Toast>,
  }[state]
  return (
    <LibraryPage phone={phone} page="trash" trash search="Search the trash…" over={over}>
      <Box sx={{ color: '#fff', px: phone ? 2 : 0, pt: phone ? '20px' : 0 }}>
        <Box sx={{ display: 'flex', alignItems: phone ? 'stretch' : 'center', flexDirection: phone ? 'column' : 'row', gap: phone ? '14px' : '20px', mb: '20px' }}>
          <Box sx={{ flex: 1 }}>
            <Box component="h1" sx={{ m: 0, fontSize: 24, fontWeight: 800, letterSpacing: '-0.02em' }}>Trash</Box>
            <Box sx={{ fontSize: 14, color: C.muted, mt: '4px', lineHeight: 1.5 }}>Videos and images are kept for 30 days, then deleted for good.</Box>
          </Box>
          {state !== 'empty' && (
            <Box sx={{ display: 'flex', alignItems: 'center', gap: '16px', p: '10px 10px 10px 16px', borderRadius: '12px', border: `1px solid ${C.rowBorder}`, bgcolor: '#0A1929' }}>
              <Box sx={{ flex: 1 }}><Box sx={{ fontSize: 14, fontWeight: 700 }}>{admin ? '1.7 GB used' : state === 'restored' ? '1.1 GB used' : '1.5 GB used'}</Box><Box sx={{ fontSize: 12.5, color: C.muted, mt: '1px' }}>{admin ? 'Counts toward each person’s storage' : 'Counts toward your storage'}</Box></Box>
              <SButton variant="danger">Empty trash</SButton>
            </Box>
          )}
        </Box>
        {state !== 'empty' && (sel.length > 0 ? (
          <Box role="toolbar" aria-label="Selected" sx={{ display: 'flex', alignItems: 'center', gap: '10px', flexWrap: 'wrap', minHeight: 50, mb: '20px', p: '8px 8px 8px 16px', borderRadius: '10px', bgcolor: 'rgba(38,132,255,0.14)', border: '1px solid rgba(38,132,255,0.45)' }}>
            <Box sx={{ fontSize: 14, fontWeight: 700, flex: phone ? '1 1 100%' : 'none' }}>{sel.length} selected</Box>
            {!phone && <SButton size="sm" variant="ghost" onClick={() => setSel(items.map((i) => i.title))}>Select all</SButton>}
            {!phone && <Box sx={{ flex: 1 }} />}
            <SButton size="sm" variant="ghost" onClick={() => setSel([])}>Clear</SButton>
            <SButton size="sm" startIcon={<RestoreIcon sx={{ fontSize: 17 }} />}>Restore</SButton>
            <SButton size="sm" variant="danger" startIcon={<DeleteForeverOutlinedIcon sx={{ fontSize: 17 }} />}>{phone ? 'Delete' : 'Delete for good'}</SButton>
          </Box>
        ) : (
          <Box sx={{ display: 'flex', alignItems: 'center', gap: '12px', minHeight: 50, mb: '20px', flexWrap: 'wrap' }}>
            <Segmented value={kind} onChange={setKind} options={[{ value: 'all', label: 'All', count: base.length }, { value: 'videos', label: 'Videos', count: base.length }, { value: 'images', label: 'Images', count: 0 }]} />
            {admin && <Segmented value={who} onChange={setWho} options={[{ value: 'all', label: 'Everyone' }, { value: 'me', label: 'Mine' }]} />}
            {!phone && <><Box sx={{ flex: 1 }} /><Box sx={{ fontSize: 13, color: C.muted }}>Newest first</Box></>}
          </Box>
        ))}
      </Box>
      {items.length > 0 ? (
        <VideoGrid>{items.map((v) => <TrashCard key={v.title} v={v} who={admin} selecting={sel.length > 0} selected={sel.includes(v.title)} onSelect={() => toggle(v.title)} />)}</VideoGrid>
      ) : (
        <Box sx={{ py: phone ? 6 : 10 }}><EmptyState framed={false} icon={DeleteOutlineIcon} title={state === 'empty' ? 'The trash is empty' : 'No images in the trash'} description="What you delete waits here for 30 days, so you can bring it back." primaryAction={{ label: 'Go to your videos', to: '/' }} /></Box>
      )}
    </LibraryPage>
  )
}

// ── Deleting ──

const CARD_MENU = [[<EditOutlinedIcon />, 'Edit'], [<IosShareIcon />, 'Share'], [<DownloadIcon />, 'Download'], [<DriveFileMoveOutlinedIcon />, 'Move'], '-', [<DeleteOutlineIcon />, 'Move to trash', { danger: true, on: true }]]

function Deleting({ phone, state }) {
  const list = state === 'one' ? LIBRARY.filter((_, i) => i !== 3) : state === 'many' ? LIBRARY.slice(3) : LIBRARY
  const over = {
    one: <Toast phone={phone} action="Undo">“Squad wipe on the bridge” is in the trash.</Toast>,
    many: <Toast phone={phone} action="Undo">3 videos are in the trash.</Toast>,
    undone: <Toast phone={phone}>“Squad wipe on the bridge” is back.</Toast>,
    failed: <Toast phone={phone} severity="error" action="Try again">Couldn’t move it to the trash.</Toast>,
    now: <Confirm phone={phone} title="Delete this video for good?" body="This server doesn’t keep deleted videos, so it can’t be brought back. Its comments and links go too." action="Delete" />,
  }[state]
  const at = phone ? 0 : 3
  return (
    <LibraryPage phone={phone} over={over}>
      <VideoGrid>{list.map((v, i) => <VideoCard key={v.title} v={v} menu={state === 'menu' && i === at && <Pop items={CARD_MENU} width={190} sx={{ bottom: 26, right: 4 }} />} />)}</VideoGrid>
    </LibraryPage>
  )
}

// ── Uploading something that's in the trash ──

const Found = ({ v, children }) => (
  <Box sx={{ display: 'flex', alignItems: 'center', gap: '12px', p: '10px', borderRadius: '10px', border: `1px solid ${C.rowBorder}`, bgcolor: '#0A1929' }}>
    <Box component="img" src={scene(v.game, v.n)} alt="" sx={{ width: 104, aspectRatio: '16 / 9', objectFit: 'cover', borderRadius: '6px' }} />
    <Box sx={{ flex: 1, minWidth: 0 }}><Box sx={{ fontSize: 14, fontWeight: 700, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>{v.title}</Box><Box sx={{ fontSize: 12.5, color: C.muted, mt: '2px' }}>{v.left} days left in the trash</Box></Box>
    {children}
  </Box>
)

function Upload({ phone, state }) {
  const many = state === 'several'
  const items = many ? GONE.slice(0, 3) : GONE.slice(0, 1)
  const title = many ? '3 of these are in the trash' : 'This video is in the trash'
  return (
    <LibraryPage phone={phone} over={
      state === 'done' ? <Toast phone={phone} action="View">Restored “Tower drop, late”. Nothing was uploaded twice.</Toast> : (
        <Overlay phone={false} width={phone ? 343 : 480} label={title}>
          <Box sx={{ p: phone ? '20px 16px' : '24px', overflowY: 'auto' }}>
            <Box sx={{ width: 44, height: 44, borderRadius: '12px', display: 'grid', placeItems: 'center', bgcolor: 'rgba(51,153,255,0.12)', color: C.link, mb: '14px' }}><CloudUploadOutlinedIcon /></Box>
            <Box component="h2" sx={{ m: 0, fontSize: 19, fontWeight: 800, letterSpacing: '-0.01em' }}>{title}</Box>
            <Box sx={{ fontSize: 14, color: C.muted, lineHeight: 1.55, mt: '6px', mb: '16px' }}>{many ? 'Restoring brings each back with its link, comments and views. The other 4 files are uploading.' : 'It’s the same file. Restoring it brings back its link, comments and views, with nothing to upload.'}</Box>
            <Box sx={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>{items.map((v) => <Found key={v.title} v={v} />)}</Box>
            <Box sx={{ display: 'flex', justifyContent: 'flex-end', gap: '10px', mt: '20px' }}>
              <SButton variant="ghost">{many ? 'Leave them there' : 'Leave it there'}</SButton>
              <SButton variant="primary" startIcon={<RestoreIcon sx={{ fontSize: 18 }} />}>{many ? 'Restore all 3' : 'Restore'}</SButton>
            </Box>
          </Box>
        </Overlay>
      )
    }>
      <VideoGrid>{(state === 'done' ? [{ ...GONE[0], by: 'nova' }, ...LIBRARY] : LIBRARY).map((v) => <VideoCard key={v.title} v={v} />)}</VideoGrid>
    </LibraryPage>
  )
}

// ── Setting ──

function Retention({ phone, state }) {
  const [days, setDays] = React.useState({ zero: '0', shorter: '7' }[state] || '30')
  return (
    <SettingsScreen phone={phone} active="general">
      <SettingsPage title="General" description="Your server’s name, links and uploads.">
        <SettingsSection title="Trash" description="What people delete waits in the trash, where they can restore it. Administrators can restore anyone’s.">
          <SettingsCard>
            <SettingRow title="Keep deleted items for" description="They still use the disk, and count toward each person’s storage limit, until they’re gone." htmlFor="t-days">
              <Box sx={{ display: 'flex', alignItems: 'center', gap: '10px', fontSize: 14, color: C.muted }}><TextInput id="t-days" type="number" min="0" max="365" value={days} onChange={(e) => setDays(e.target.value)} sx={{ width: 84 }} />days</Box>
            </SettingRow>
            <SettingRow title="In the trash now" description="24 items from 5 people, 9.6 GB."><SButton>Open the trash</SButton></SettingRow>
          </SettingsCard>
          {days === '0' && <Note tone="warn">With 0 days there is no trash: deleting removes a file at once. The 24 items there now are deleted when you save.</Note>}
          {state === 'shorter' && days === '7' && <Note tone="warn">15 items have been in the trash for more than 7 days. They’re deleted when you save.</Note>}
        </SettingsSection>
      </SettingsPage>
    </SettingsScreen>
  )
}

const k = (Page) => (p) => <Page key={p.state} {...p} />
export const TRASH = [
  { id: 'trash', title: 'Trash', sizes: BOTH, height: { desktop: 1000, phone: 1500 }, note: 'A new page at the end of the sidebar. People see what they deleted; administrators see everyone’s. Selecting works.', states: [['default', 'Default'], ['selected', 'Selected'], ['admin', 'Administrator'], ['delete', 'Delete for good'], ['emptying', 'Empty trash'], ['restored', 'Restored'], ['empty', 'Empty']], render: k(Trash) },
  { id: 'trash-delete', title: 'Deleting', sizes: BOTH, note: 'No question first, because it can be undone.', states: [['menu', 'Menu'], ['one', 'One video'], ['many', 'Several'], ['undone', 'Undone'], ['failed', 'Failed'], ['now', 'Trash turned off', 'With retention at 0 days, today’s question stays.']], render: k(Deleting) },
  { id: 'trash-upload', title: 'Uploading it again', sizes: BOTH, note: 'When an upload matches something in the trash.', states: [['one', 'One file'], ['several', 'Several'], ['done', 'Restored']], render: k(Upload) },
  { id: 'trash-setting', title: 'Trash setting', sizes: BOTH, note: 'In Settings, General. The page’s current settings aren’t drawn here.', states: [['default', '30 days'], ['shorter', 'Shorter'], ['zero', '0 days']], render: k(Retention) },
]
