import React from 'react'
import { useNavigate } from 'react-router-dom'
import { Box, ButtonBase, Dialog, Divider, Menu, MenuItem, useMediaQuery, useTheme } from '@mui/material'
import BlockIcon from '@mui/icons-material/Block'
import BoltIcon from '@mui/icons-material/Bolt'
import CheckIcon from '@mui/icons-material/Check'
import ContentCopyIcon from '@mui/icons-material/ContentCopy'
import DeleteOutlineIcon from '@mui/icons-material/DeleteOutline'
import FlagOutlinedIcon from '@mui/icons-material/FlagOutlined'
import MoreVertIcon from '@mui/icons-material/MoreVert'
import OpenInNewIcon from '@mui/icons-material/OpenInNew'
import EmptyState, { NoResults } from '../components/ui/EmptyState'
import LoadingSpinner from '../components/ui/LoadingSpinner'
import { IconBtn, SButton, Segmented, SETTINGS_COLORS as C, menuItemSx, menuPaperSx, relativeTime } from '../components/settings/SettingsUI'
import { Thumb } from '../components/quick/quickUi'
import { AdminTabs } from './QuickShare'
import { dialogPaperSx } from '../common/modalStyles'
import { clock, deletedIn, quickShareEmbedOnly, quickShareUrl, views } from '../common/quickShare'
import { confirmForGood, plural, showToast, sizeLabel } from '../common/trash'
import { copyLink } from '../common/utils'
import { QuickShareService } from '../services'

const PAGE_SIZE = 60

function Stat({ label, value, detail, used, total }) {
  const percent = total ? Math.min(100, (used / total) * 100) : 0
  return (
    <Box sx={{ bgcolor: C.card, border: `1px solid ${C.cardBorder}`, borderRadius: '12px', p: '14px 16px', minWidth: 0 }}>
      <Box sx={{ fontSize: 12.5, color: C.muted }}>{label}</Box>
      <Box sx={{ mt: '3px', fontSize: 17, fontWeight: 700 }}>
        {value}{' '}
        <Box component="span" sx={{ fontSize: 13, fontWeight: 500, color: C.muted }}>
          {detail}
        </Box>
      </Box>
      {total > 0 && (
        <Box sx={{ mt: '10px', height: 5, borderRadius: 3, bgcolor: 'rgb(var(--fs-line) / 0.12)', overflow: 'hidden' }}>
          <Box sx={{ width: `${percent}%`, height: '100%', bgcolor: percent < 90 ? C.accent : percent < 100 ? 'var(--fs-warn, #FFA726)' : '#F44336' }} />
        </Box>
      )}
    </Box>
  )
}

const badgeSx = { px: '7px', height: 22, display: 'flex', alignItems: 'center', borderRadius: '6px', fontSize: 11.5, fontWeight: 700 }

const ShareCard = React.memo(function ShareCard({ share, selected, selecting, onSelect, onMenu, onOpen }) {
  const reported = share.reports.length > 0
  const unfinished = share.status !== 'ready'
  return (
    <Box
      onClick={selecting ? () => onSelect(share.code) : undefined}
      sx={{
        position: 'relative',
        bgcolor: C.card,
        border: `1px solid ${selected ? 'rgb(var(--fs-accent-strong))' : reported ? 'rgba(255,220,72,0.5)' : C.cardBorder}`,
        boxShadow: selected ? '0 0 0 1px rgb(var(--fs-accent-strong))' : 'none',
        borderRadius: '14px',
        overflow: 'hidden',
        color: 'rgb(var(--fs-text))',
        cursor: selecting ? 'pointer' : 'default',
      }}
    >
      <Box sx={{ position: 'relative' }}>
        <ButtonBase
          disabled={selecting}
          onClick={() => onOpen(share)}
          aria-label={`Open ${share.name}`}
          sx={{ display: 'block', width: '100%', '&.Mui-focusVisible': { outline: `2px solid ${C.link}`, outlineOffset: -2 } }}
        >
          <Thumb src={share.poster} kind={share.kind} sx={{ width: '100%' }} />
        </ButtonBase>
        <ButtonBase
          role="checkbox"
          aria-checked={selected}
          aria-label={`Select ${share.name}`}
          onClick={(e) => {
            e.stopPropagation()
            onSelect(share.code)
          }}
          sx={{
            position: 'absolute',
            top: 10,
            left: 10,
            width: 26,
            height: 26,
            borderRadius: '7px',
            border: `2px solid ${selected ? 'rgb(var(--fs-accent-strong))' : 'rgb(var(--fs-tint, var(--fs-text)) / 0.75)'}`,
            bgcolor: selected ? 'rgb(var(--fs-accent-strong))' : 'rgba(0,0,0,0.5)',
            color: '#fff',
            '&.Mui-focusVisible': { outline: `2px solid ${C.link}`, outlineOffset: 2 },
          }}
        >
          {selected && <CheckIcon sx={{ fontSize: 19 }} />}
        </ButtonBase>
        <Box sx={{ position: 'absolute', top: 12, right: 10, display: 'flex', gap: '6px', pointerEvents: 'none' }}>
          {reported && <Box sx={{ ...badgeSx, bgcolor: C.warn, color: 'rgb(var(--fs-panel))' }}>{plural(share.reports.length, 'report')}</Box>}
          {share.paused && <Box sx={{ ...badgeSx, bgcolor: 'rgb(var(--fs-text))', color: 'rgb(var(--fs-panel))' }}>{share.paused === 'day' ? 'Paused until tomorrow' : 'Paused this month'}</Box>}
        </Box>
        {(share.duration || unfinished) && (
          <Box sx={{ ...badgeSx, position: 'absolute', right: 10, bottom: 10, bgcolor: 'rgb(var(--fs-void) / 0.78)', pointerEvents: 'none' }}>
            {unfinished ? 'Uploading' : clock(share.duration)}
          </Box>
        )}
      </Box>
      <Box sx={{ display: 'flex', gap: '6px', p: '12px 8px 12px 14px' }}>
        <Box sx={{ flex: 1, minWidth: 0, '& > *': { whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' } }}>
          <Box title={share.name} sx={{ fontSize: 14, fontWeight: 600 }}>
            {share.name}
          </Box>
          <Box sx={{ mt: '4px', fontSize: 12.5, color: C.muted }}>{unfinished ? 'Not finished yet' : [views(share.views), deletedIn(share.expires_at) || 'Kept'].join(' · ')}</Box>
          <Box sx={{ mt: '3px', fontSize: 12.5, color: C.faint }}>
            {sizeLabel(share.size)} · {sizeLabel(share.sent_total)} sent · from {share.ip}
          </Box>
        </Box>
        <Box sx={{ visibility: selecting ? 'hidden' : 'visible' }}>
          <IconBtn aria-label={`More for ${share.name}`} aria-haspopup="menu" onClick={(e) => onMenu(e.currentTarget, share)}>
            <MoreVertIcon />
          </IconBtn>
        </Box>
      </Box>
    </Box>
  )
})

const paperSx = { ...dialogPaperSx, backgroundImage: 'none', maxWidth: '100%', m: 2, p: { xs: 3, sm: 4 }, color: 'rgb(var(--fs-text))' }

function BlockDialog({ share, count, onClose, onBlock }) {
  const [shown, setShown] = React.useState(share)
  if (share && share !== shown) setShown(share)
  return (
    <Dialog open={Boolean(share)} onClose={onClose} aria-labelledby="block-title" PaperProps={{ sx: { ...paperSx, width: 460 } }}>
      <Box component="h2" id="block-title" sx={{ m: 0, fontSize: 20, fontWeight: 800, lineHeight: 1.35 }}>
        Block {shown?.ip}?
      </Box>
      <Box sx={{ fontSize: 14, color: 'rgb(var(--fs-text) / max(0.702, var(--fs-least, 0)))', lineHeight: 1.6, mt: 1.5, mb: 3 }}>
        Nobody at this address can upload to Quick Share again. A household or office often shares one address. You can also delete{' '}
        {count === 1 ? 'the upload' : `all ${count} uploads`} from it.
      </Box>
      <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1.25 }}>
        <SButton variant="danger" onClick={() => onBlock(shown.ip, true)}>
          Block and delete {plural(count, 'upload')}
        </SButton>
        <SButton onClick={() => onBlock(shown.ip, false)}>Only block</SButton>
        <SButton variant="ghost" onClick={onClose}>
          Cancel
        </SButton>
      </Box>
    </Dialog>
  )
}

function BlockedDialog({ open, blocked, onClose, onUnblock }) {
  return (
    <Dialog open={open} onClose={onClose} aria-labelledby="blocked-title" PaperProps={{ sx: { ...paperSx, width: 480 } }}>
      <Box component="h2" id="blocked-title" sx={{ m: 0, mb: 2, fontSize: 20, fontWeight: 800, lineHeight: 1.35 }}>
        Blocked addresses
      </Box>
      {blocked.length === 0 ? (
        <EmptyState
          variant="inline"
          icon={BlockIcon}
          title="Nobody is blocked"
          description="Block an address from the menu on one of its uploads."
        />
      ) : (
        <Box sx={{ bgcolor: C.card, border: `1px solid ${C.cardBorder}`, borderRadius: '12px', overflow: 'auto', maxHeight: 360 }}>
          {blocked.map((b) => (
            <Box key={b.ip} sx={{ display: 'flex', alignItems: 'center', gap: 1.5, p: '10px 12px 10px 16px', borderTop: `1px solid ${C.rowBorder}`, '&:first-of-type': { borderTop: 0 } }}>
              <Box sx={{ flex: 1, minWidth: 0 }}>
                <Box sx={{ fontSize: 14, fontWeight: 600, overflowWrap: 'anywhere' }}>{b.ip}</Box>
                <Box sx={{ fontSize: 12.5, color: C.muted }}>Blocked {relativeTime(b.created_at)?.replace(/^[AJY]/, (l) => l.toLowerCase())}</Box>
              </Box>
              <SButton size="sm" onClick={() => onUnblock(b.ip)}>
                Unblock
              </SButton>
            </Box>
          ))}
        </Box>
      )}
      <Box sx={{ display: 'flex', justifyContent: 'flex-end', mt: 3 }}>
        <SButton onClick={onClose}>Close</SButton>
      </Box>
    </Dialog>
  )
}

function ReportsDialog({ share, onClose, onDismiss, onDelete }) {
  const [shown, setShown] = React.useState(share)
  if (share && share !== shown) setShown(share)
  if (!shown) return null
  return (
    <Dialog open={Boolean(share)} onClose={onClose} aria-labelledby="reports-title" PaperProps={{ sx: { ...paperSx, width: 480 } }}>
      <Box component="h2" id="reports-title" sx={{ m: 0, mb: 2, fontSize: 20, fontWeight: 800, lineHeight: 1.35, overflowWrap: 'anywhere' }}>
        Reports on “{shown.name}”
      </Box>
      <Box sx={{ bgcolor: C.card, border: `1px solid ${C.cardBorder}`, borderRadius: '12px', overflow: 'auto', maxHeight: 320 }}>
        {shown.reports.map((r, i) => (
          <Box key={i} sx={{ p: '10px 16px', borderTop: `1px solid ${C.rowBorder}`, '&:first-of-type': { borderTop: 0 } }}>
            <Box sx={{ fontSize: 14, fontWeight: 600, overflowWrap: 'anywhere' }}>{r.reason || 'No reason given'}</Box>
            <Box sx={{ fontSize: 12.5, color: C.muted }}>{relativeTime(r.created_at)}</Box>
          </Box>
        ))}
      </Box>
      <Box sx={{ display: 'flex', gap: 1.5, mt: 3 }}>
        <SButton sx={{ flex: 1 }} onClick={() => onDismiss(shown)}>
          Dismiss reports
        </SButton>
        <SButton variant="danger" sx={{ flex: 1 }} onClick={() => onDelete([shown])}>
          Delete upload
        </SButton>
      </Box>
    </Dialog>
  )
}

const FILTERS = {
  all: () => true,
  video: (s) => s.kind === 'video',
  image: (s) => s.kind === 'image',
  reported: (s) => s.reports.length > 0,
}

/** Everyone's quick shares, for administrators only. */
export default function QuickShareAdmin({ searchText }) {
  const navigate = useNavigate()
  const phone = useMediaQuery(useTheme().breakpoints.down('sm'))
  const [data, setData] = React.useState(null)
  const [failed, setFailed] = React.useState(false)
  const [filter, setFilter] = React.useState('all')
  const [selected, setSelected] = React.useState(() => new Set())
  const [visible, setVisible] = React.useState(PAGE_SIZE)
  const [menu, setMenu] = React.useState(null)
  const [blocking, setBlocking] = React.useState(null)
  const [reading, setReading] = React.useState(null)
  const [blockedOpen, setBlockedOpen] = React.useState(false)
  const [busy, setBusy] = React.useState(false)
  const sentinelRef = React.useRef(null)

  const load = React.useCallback(async () => {
    try {
      setData((await QuickShareService.list()).data)
      setFailed(false)
    } catch {
      setFailed(true)
    }
  }, [])
  React.useEffect(() => {
    load()
  }, [load])

  const shares = React.useMemo(() => data?.shares || [], [data])
  const query = (searchText || '').trim().toLowerCase()
  const items = React.useMemo(
    () => shares.filter((s) => FILTERS[filter](s) && (!query || [s.name, s.code, s.ip].some((t) => t?.toLowerCase().includes(query)))),
    [shares, filter, query],
  )
  // What is out of sight is never acted on.
  const chosen = React.useMemo(() => items.filter((s) => selected.has(s.code)), [items, selected])
  const selecting = chosen.length > 0
  const clear = () => setSelected(new Set())

  React.useEffect(() => setVisible(PAGE_SIZE), [filter, query])
  const more = visible < items.length
  React.useEffect(() => {
    if (!more || !sentinelRef.current) return undefined
    const observer = new IntersectionObserver(([entry]) => entry.isIntersecting && setVisible((v) => v + PAGE_SIZE), { rootMargin: '600px' })
    observer.observe(sentinelRef.current)
    return () => observer.disconnect()
  }, [more, visible])

  const toggle = React.useCallback((code) => {
    setSelected((prev) => {
      const next = new Set(prev)
      if (!next.delete(code)) next.add(code)
      return next
    })
  }, [])
  const open = React.useCallback((share) => window.open(`/quick/${share.code}`, '_blank', 'noopener'), [])
  const onMenu = React.useCallback((anchor, share) => setMenu({ anchor, share }), [])

  // Every change here: do it, say so, and read the list again.
  const act = async (request, done) => {
    setBusy(true)
    try {
      const { data: result } = await request()
      showToast({ message: done(result) })
      clear()
    } catch {
      showToast({ severity: 'error', message: 'That didn’t work. Try again.' })
    }
    await load()
    setBusy(false)
  }
  const remove = async (list) => {
    const one = list.length === 1
    const sure = await confirmForGood({
      title: one ? `Delete “${list[0].name}”?` : `Delete ${plural(list.length, 'upload')}?`,
      body: `${one ? 'Its link stops' : 'Their links stop'} working now. This can’t be undone, and frees ${sizeLabel(list.reduce((n, s) => n + s.size, 0))}.`,
      action: 'Delete',
    })
    if (!sure) return
    setReading(null)
    await act(
      () => QuickShareService.removeMany(list.map((s) => s.code)),
      (r) => `Deleted ${plural(r.deleted, 'upload')}.`,
    )
  }
  const block = async (ip, everything) => {
    setBlocking(null)
    await act(
      () => QuickShareService.block(ip, everything),
      (r) => (everything ? `Blocked ${ip} and deleted ${plural(r.deleted, 'upload')}.` : `Blocked ${ip}.`),
    )
  }
  const dismiss = async (share) => {
    setReading(null)
    await act(
      () => QuickShareService.dismissReports(share.code),
      () => 'Dismissed the reports.',
    )
  }
  const pick = (fn) => () => {
    const { share } = menu
    setMenu(null)
    fn(share)
  }

  if (failed && !data)
    return (
      <EmptyState framed={false} icon={BoltIcon} title="Couldn’t open the uploads" description="The server didn’t answer. Check your connection." primaryAction={{ label: 'Try again', onClick: load }} />
    )
  if (!data) return <LoadingSpinner />

  const count = (name) => shares.filter(FILTERS[name]).length
  const isBlocked = (share) => data.blocked.some((b) => b.ip === share.ip)
  return (
    <Box sx={{ color: 'rgb(var(--fs-text))', px: { xs: 2, sm: 0 } }}>
      <Box sx={{ display: 'flex', flexDirection: { xs: 'column', sm: 'row' }, alignItems: 'flex-start', gap: 2, mb: '20px' }}>
        <Box sx={{ flex: 1 }}>
          <Box component="h1" sx={{ m: 0, fontSize: 24, fontWeight: 800, letterSpacing: '-0.02em' }}>
            Quick Share
          </Box>
          <Box sx={{ mt: '4px', fontSize: 14, lineHeight: 1.5, color: C.muted }}>
            What people uploaded without an account. Only administrators see this page.
          </Box>
        </Box>
        {data.enabled ? (
          <AdminTabs value="all" count={shares.length} />
        ) : (
          <SButton onClick={() => navigate('/settings?tab=quick')}>Quick Share is off</SButton>
        )}
      </Box>
      {shares.length === 0 ? (
        <>
          <Box sx={{ py: { xs: 4, sm: 8 } }}>
            <EmptyState
              framed={false}
              icon={BoltIcon}
              title="No quick shares yet"
              description={
                data.enabled
                  ? 'When someone uploads a video or image, it shows up here until it’s deleted.'
                  : 'Quick Share is off, and none of its uploads are left.'
              }
              primaryAction={
                !data.enabled
                  ? { label: 'Open settings', to: '/settings?tab=quick' }
                  : quickShareEmbedOnly()
                    ? undefined
                    : { label: 'Copy the upload page’s link', onClick: () => copyLink(quickShareUrl(), showToastFrom) }
              }
              secondaryAction={data.enabled ? { label: 'Quick Share settings', to: '/settings?tab=quick' } : undefined}
            />
          </Box>
          {data.blocked.length > 0 && (
            <Box sx={{ textAlign: 'center' }}>
              <SButton variant="ghost" startIcon={<BlockIcon />} onClick={() => setBlockedOpen(true)}>
                Blocked addresses ({data.blocked.length})
              </SButton>
            </Box>
          )}
        </>
      ) : (
        <>
          <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', md: 'repeat(3, minmax(0, 1fr))' }, gap: '12px', mb: '20px' }}>
            <Stat
              label="Storage"
              value={sizeLabel(data.used_bytes)}
              detail={data.storage_bytes ? `of ${sizeLabel(data.storage_bytes)}` : 'used'}
              used={data.used_bytes}
              total={data.storage_bytes}
            />
            <Stat
              label="Sent this month"
              value={sizeLabel(data.sent_bytes)}
              detail={data.monthly_bytes ? `of ${sizeLabel(data.monthly_bytes)}` : ''}
              used={data.sent_bytes}
              total={data.monthly_bytes}
            />
            <Stat label="Uploads today" value={data.uploads_today.toLocaleString()} detail={data.uploads_today ? `from ${plural(data.uploaders_today, 'address').replace(/addresss$/, 'addresses')}` : ''} />
          </Box>
          {selecting ? (
            <Box
              role="toolbar"
              aria-label="Selected"
              sx={{ display: 'flex', alignItems: 'center', gap: '10px', flexWrap: 'wrap', minHeight: 50, mb: '20px', p: '8px 8px 8px 16px', borderRadius: '10px', bgcolor: 'rgb(var(--fs-accent-strong) / 0.14)', border: '1px solid rgb(var(--fs-accent-strong) / 0.45)' }}
            >
              <Box aria-live="polite" sx={{ fontSize: 14, fontWeight: 700, flex: phone ? '1 1 100%' : 'none' }}>
                {chosen.length} selected
              </Box>
              <SButton size="sm" variant="ghost" onClick={() => setSelected(new Set(items.map((s) => s.code)))}>
                Select all
              </SButton>
              <Box sx={{ flex: 1 }} />
              <SButton size="sm" variant="ghost" onClick={clear}>
                Clear
              </SButton>
              <SButton size="sm" variant="danger" disabled={busy} startIcon={<DeleteOutlineIcon />} onClick={() => remove(chosen)}>
                Delete
              </SButton>
            </Box>
          ) : (
            <Box sx={{ display: 'flex', alignItems: 'center', gap: '12px', minHeight: 50, mb: '20px', flexWrap: 'wrap' }}>
              <Box sx={{ maxWidth: '100%', overflowX: 'auto' }}>
                <Segmented
                  label="Show"
                  value={filter}
                  onChange={setFilter}
                  options={[
                    { value: 'all', label: 'All', count: count('all') },
                    { value: 'video', label: 'Videos', count: count('video') },
                    { value: 'image', label: 'Images', count: count('image') },
                    { value: 'reported', label: 'Reported', count: count('reported') },
                  ]}
                />
              </Box>
              <Box sx={{ flex: 1 }} />
              <SButton variant="ghost" startIcon={<BlockIcon />} onClick={() => setBlockedOpen(true)}>
                Blocked addresses{data.blocked.length > 0 && ` (${data.blocked.length})`}
              </SButton>
            </Box>
          )}
          {items.length > 0 ? (
            <>
              <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', sm: 'repeat(auto-fill, minmax(300px, 1fr))' }, gap: { xs: '12px', sm: '20px' } }}>
                {items.slice(0, visible).map((share) => (
                  <ShareCard key={share.code} share={share} selecting={selecting} selected={selected.has(share.code)} onSelect={toggle} onMenu={onMenu} onOpen={open} />
                ))}
              </Box>
              {more && <div ref={sentinelRef} style={{ height: 1 }} />}
            </>
          ) : query ? (
            <NoResults query={searchText} />
          ) : (
            <Box sx={{ py: { xs: 4, sm: 6 } }}>
              <EmptyState
                framed={false}
                icon={filter === 'reported' ? FlagOutlinedIcon : BoltIcon}
                title={{ video: 'No videos', image: 'No images', reported: 'Nothing is reported' }[filter]}
                description={filter === 'reported' ? 'Anyone who opens a link can report it. Reports show up here.' : 'None of the uploads here now are of this kind.'}
                secondaryAction={{ label: 'Show all uploads', onClick: () => setFilter('all') }}
              />
            </Box>
          )}
        </>
      )}

      <Menu
        anchorEl={menu?.anchor}
        open={Boolean(menu)}
        onClose={() => setMenu(null)}
        anchorOrigin={{ vertical: 'bottom', horizontal: 'right' }}
        transformOrigin={{ vertical: 'top', horizontal: 'right' }}
        PaperProps={{ sx: menuPaperSx }}
      >
        <MenuItem sx={menuItemSx()} onClick={pick(open)}>
          <OpenInNewIcon /> Open
        </MenuItem>
        <MenuItem sx={menuItemSx()} onClick={pick((s) => copyLink(quickShareUrl(s.code), showToastFrom))}>
          <ContentCopyIcon /> Copy link
        </MenuItem>
        {menu?.share.reports.length > 0 && (
          <MenuItem sx={menuItemSx()} onClick={pick(setReading)}>
            <FlagOutlinedIcon /> See {plural(menu.share.reports.length, 'report')}
          </MenuItem>
        )}
        <Divider />
        {menu && !isBlocked(menu.share) && (
          <MenuItem sx={menuItemSx(true)} onClick={pick(setBlocking)}>
            <BlockIcon /> Block this uploader
          </MenuItem>
        )}
        <MenuItem sx={menuItemSx(true)} onClick={pick((s) => remove([s]))}>
          <DeleteOutlineIcon /> Delete
        </MenuItem>
      </Menu>
      <BlockDialog share={blocking} count={shares.filter((s) => s.ip === blocking?.ip).length} onClose={() => setBlocking(null)} onBlock={block} />
      <ReportsDialog share={reading} onClose={() => setReading(null)} onDismiss={dismiss} onDelete={remove} />
      <BlockedDialog
        open={blockedOpen}
        blocked={data.blocked}
        onClose={() => setBlockedOpen(false)}
        onUnblock={(ip) =>
          act(
            () => QuickShareService.unblock(ip),
            () => `${ip} can upload again.`,
          )
        }
      />
    </Box>
  )
}

// copyLink speaks the page alert's language; this is the toast's.
function showToastFrom({ type, message }) {
  showToast({ severity: type === 'error' ? 'error' : 'success', message })
}
