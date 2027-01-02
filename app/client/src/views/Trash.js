import React from 'react'
import { Box, ButtonBase, IconButton, useMediaQuery, useTheme } from '@mui/material'
import CheckIcon from '@mui/icons-material/Check'
import RestoreIcon from '@mui/icons-material/Restore'
import DeleteOutlineIcon from '@mui/icons-material/DeleteOutline'
import DeleteForeverOutlinedIcon from '@mui/icons-material/DeleteForeverOutlined'
import EmptyState, { NoResults } from '../components/ui/EmptyState'
import LoadingSpinner from '../components/ui/LoadingSpinner'
import UserAvatar from '../components/user/UserAvatar'
import { SButton, Segmented, SETTINGS_COLORS as C } from '../components/settings/SettingsUI'
import { confirmForGood, countItems, plural, restoreMedia, showToast, sizeLabel, useRestoredTick } from '../common/trash'
import { useHover } from '../common/movingPicture'
import { getUrl, toHHMMSS, uploadErrorReason } from '../common/utils'
import { TrashService } from '../services'

const PAGE_SIZE = 60
const keyOf = (item) => `${item.type}:${item.id}`

const badgeSx = {
  position: 'absolute',
  bottom: 8,
  right: 8,
  bgcolor: '#000000BF',
  borderRadius: '4px',
  px: 0.75,
  py: 0.25,
  fontWeight: 600,
  fontSize: 14,
  fontFamily: 'monospace',
  color: '#fff',
}

function Poster({ item }) {
  const [broken, setBroken] = React.useState(false)
  if (broken) return null
  return (
    <Box
      component="img"
      src={`${getUrl()}${item.poster_url}`}
      alt=""
      loading="lazy"
      onError={() => setBroken(true)}
      sx={{ width: '100%', height: '100%', objectFit: 'cover', display: 'block', filter: 'saturate(.35) brightness(.62)' }}
    />
  )
}

const TrashCard = React.memo(function TrashCard({ item, who, selected, selecting, onSelect, onRestore, onPurge }) {
  const soon = item.days_left <= 3
  const [overPerson, hover] = useHover()
  return (
    <Box
      onClick={selecting ? () => onSelect(item) : undefined}
      sx={{ position: 'relative', bgcolor: 'var(--fs-shade, #00000066)', borderRadius: { xs: 0, sm: '12px' }, color: 'rgb(var(--fs-text))', cursor: selecting ? 'pointer' : 'default' }}
    >
      {selected && (
        <Box sx={{ position: 'absolute', inset: 0, border: '2px solid rgb(var(--fs-accent-strong))', borderRadius: { xs: 0, sm: '12px' }, zIndex: 3, pointerEvents: 'none' }} />
      )}
      <Box className="on-media" sx={{ position: 'relative', aspectRatio: '16 / 9', overflow: 'hidden', bgcolor: 'rgb(var(--fs-outline) / 0.2)', borderRadius: { xs: 0, sm: '12px 12px 0 0' } }}>
        <Poster item={item} />
        {item.type === 'video' && <Box sx={badgeSx}>{toHHMMSS(item.duration || 0)}</Box>}
        <ButtonBase
          role="checkbox"
          aria-checked={selected}
          aria-label={`Select ${item.title}`}
          onClick={(e) => {
            e.stopPropagation()
            onSelect(item)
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
        <Box
          sx={{
            position: 'absolute',
            bottom: 8,
            left: 8,
            px: '8px',
            height: 24,
            display: 'flex',
            alignItems: 'center',
            borderRadius: '5px',
            fontSize: 12.5,
            fontWeight: 700,
            bgcolor: soon ? '#5A1722' : 'rgba(0,0,0,0.75)',
            color: soon ? 'var(--fs-bad, #FFC2C8)' : '#fff',
          }}
        >
          {plural(item.days_left, 'day')} left
        </Box>
      </Box>
      <Box sx={{ p: '12px 6px 12px 14px' }}>
        <Box title={item.title} sx={{ fontWeight: 700, fontSize: 15.5, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>
          {item.title}
        </Box>
        <Box sx={{ display: 'flex', alignItems: 'center', gap: '6px', mt: '9px', pr: '8px' }}>
          <Box sx={{ flex: 1, minWidth: 0, display: 'flex', alignItems: 'center', gap: '8px', fontSize: 13, color: 'rgb(var(--fs-text) / max(0.502, var(--fs-least, 0)))', whiteSpace: 'nowrap' }}>
            {who && item.deleted_by && (
              <Box {...hover} sx={{ display: 'flex', alignItems: 'center', gap: '6px', color: 'rgb(var(--fs-text))', fontWeight: 500, minWidth: 0 }}>
                <UserAvatar user={item.deleted_by} size={18} radius="50%" play={overPerson} />
                <Box component="span" sx={{ overflow: 'hidden', textOverflow: 'ellipsis' }}>
                  {item.deleted_by.name}
                </Box>
              </Box>
            )}
            {sizeLabel(item.size)}
          </Box>
          <Box sx={{ display: 'flex', gap: '6px', visibility: selecting ? 'hidden' : 'visible' }}>
            <SButton size="sm" startIcon={<RestoreIcon sx={{ fontSize: 17 }} />} onClick={() => onRestore([item])}>
              Restore
            </SButton>
            <IconButton
              size="small"
              aria-label={`Delete ${item.title} for good`}
              onClick={() => onPurge([item])}
              sx={{ width: 32, height: 32, borderRadius: '8px', color: C.danger, '&:hover': { bgcolor: 'rgba(255,122,134,0.12)' } }}
            >
              <DeleteForeverOutlinedIcon sx={{ fontSize: 20 }} />
            </IconButton>
          </Box>
        </Box>
      </Box>
    </Box>
  )
})

export default function Trash({ isAdmin, currentUser, searchText }) {
  const [data, setData] = React.useState(null)
  const [error, setError] = React.useState(null)
  const [kind, setKind] = React.useState('all')
  const [who, setWho] = React.useState('all')
  const [selected, setSelected] = React.useState(() => new Set())
  const [busy, setBusy] = React.useState(false)
  const [visible, setVisible] = React.useState(PAGE_SIZE)
  const sentinelRef = React.useRef(null)
  const restoredTick = useRestoredTick()
  const phone = useMediaQuery(useTheme().breakpoints.down('sm'))

  const load = React.useCallback(async () => {
    try {
      setData((await TrashService.list()).data)
      setError(null)
    } catch (err) {
      setError(uploadErrorReason(err) || 'The trash could not be loaded.')
    }
  }, [])
  React.useEffect(() => {
    load()
  }, [load, restoredTick])

  const everyone = Boolean(isAdmin) && who === 'all'
  const mine = React.useMemo(() => {
    const items = data?.items || []
    return everyone ? items : items.filter((i) => i.deleted_by?.username === currentUser?.username)
  }, [data, everyone, currentUser?.username])
  const counts = React.useMemo(() => {
    const videos = mine.filter((i) => i.type === 'video').length
    return { all: mine.length, video: videos, image: mine.length - videos }
  }, [mine])
  const query = (searchText || '').trim().toLowerCase()
  const items = React.useMemo(
    () =>
      mine.filter(
        (i) =>
          (kind === 'all' || i.type === kind) &&
          (!query || [i.title, i.filename, i.game, i.deleted_by?.name, i.deleted_by?.username].some((t) => t?.toLowerCase().includes(query))),
      ),
    [mine, kind, query],
  )
  // What is out of sight is never acted on.
  const chosen = React.useMemo(() => items.filter((i) => selected.has(keyOf(i))), [items, selected])
  const clear = () => setSelected(new Set())

  React.useEffect(() => setVisible(PAGE_SIZE), [kind, who, query])
  const more = visible < items.length
  React.useEffect(() => {
    if (!more || !sentinelRef.current) return undefined
    const observer = new IntersectionObserver(([entry]) => entry.isIntersecting && setVisible((v) => v + PAGE_SIZE), { rootMargin: '600px' })
    observer.observe(sentinelRef.current)
    return () => observer.disconnect()
  }, [more, visible])

  const toggle = React.useCallback((item) => {
    setSelected((prev) => {
      const next = new Set(prev)
      if (!next.delete(keyOf(item))) next.add(keyOf(item))
      return next
    })
  }, [])

  const restore = React.useCallback(async (list) => {
    setBusy(true)
    await restoreMedia(list)
    setSelected(new Set())
    setBusy(false)
  }, [])

  const removed = React.useCallback(
    async (request) => {
      setBusy(true)
      try {
        const { data: result } = await request()
        const failed = result.errors.length
        showToast(
          failed > 0
            ? { severity: 'error', message: `${plural(failed, 'item')} couldn’t be deleted. ${result.errors[0].error}` }
            : { message: `Deleted ${countItems(result.deleted)} for good. That freed ${sizeLabel(result.freed_bytes)}.` },
        )
      } catch (err) {
        showToast({ severity: 'error', message: uploadErrorReason(err) || 'Nothing was deleted. Try again.' })
      }
      setSelected(new Set())
      await load()
      setBusy(false)
    },
    [load],
  )

  const total = (list) => list.reduce((sum, i) => sum + i.size, 0)
  const purge = React.useCallback(
    async (list) => {
      const one = list.length === 1
      const videos = list.some((i) => i.type === 'video')
      const sure = await confirmForGood({
        title: one ? `Delete “${list[0].title}” for good?` : `Delete ${countItems(list)} for good?`,
        body: `${one ? 'Its file' : 'Their files'}${videos ? ', comments' : ''} and links are removed now and can’t be brought back. This frees ${sizeLabel(total(list))}.`,
        action: 'Delete',
      })
      if (sure) await removed(() => TrashService.purge(list))
    },
    [removed],
  )
  const empty = async () => {
    const sure = await confirmForGood({
      title: 'Empty the trash?',
      body: `${countItems(mine)} ${mine.length === 1 ? 'is' : 'are'} removed now and can’t be brought back. This frees ${sizeLabel(total(mine))}.`,
      action: 'Empty trash',
    })
    if (sure) await removed(() => TrashService.empty(everyone ? 'all' : 'mine'))
  }

  if (error)
    return (
      <EmptyState framed={false} icon={DeleteOutlineIcon} title="Couldn’t open the trash" description={error} primaryAction={{ label: 'Try again', onClick: load }} />
    )
  if (!data) return <LoadingSpinner />

  const days = data.retention_days
  const nothing = mine.length === 0 && !(isAdmin && data.items.length > 0)
  const selecting = chosen.length > 0
  return (
    <Box>
      <Box sx={{ color: 'rgb(var(--fs-text))', px: { xs: 2, sm: 0 } }}>
        <Box sx={{ display: 'flex', alignItems: { xs: 'stretch', sm: 'center' }, flexDirection: { xs: 'column', sm: 'row' }, gap: { xs: '14px', sm: '20px' }, mb: '20px' }}>
          <Box sx={{ flex: 1 }}>
            <Box component="h1" sx={{ m: 0, fontSize: 24, fontWeight: 800, letterSpacing: '-0.02em' }}>
              Trash
            </Box>
            <Box sx={{ fontSize: 14, color: C.muted, mt: '4px', lineHeight: 1.5 }}>
              Videos and images are kept for {plural(days, 'day')}, then deleted for good.
            </Box>
          </Box>
          {mine.length > 0 && (
            <Box sx={{ display: 'flex', alignItems: 'center', gap: '16px', p: '10px 10px 10px 16px', borderRadius: '12px', border: `1px solid ${C.rowBorder}`, bgcolor: 'rgb(var(--fs-card))' }}>
              <Box sx={{ flex: 1 }}>
                <Box sx={{ fontSize: 14, fontWeight: 700 }}>{sizeLabel(total(mine))} used</Box>
                <Box sx={{ fontSize: 12.5, color: C.muted, mt: '1px' }}>{everyone ? 'Counts toward each person’s storage' : 'Counts toward your storage'}</Box>
              </Box>
              <SButton variant="danger" onClick={empty} disabled={busy}>
                Empty trash
              </SButton>
            </Box>
          )}
        </Box>
        {!nothing &&
          (selecting ? (
            <Box
              role="toolbar"
              aria-label="Selected"
              sx={{
                display: 'flex',
                alignItems: 'center',
                gap: '10px',
                flexWrap: 'wrap',
                minHeight: 50,
                mb: '20px',
                p: '8px 8px 8px 16px',
                borderRadius: '10px',
                bgcolor: 'rgb(var(--fs-accent-strong) / 0.14)',
                border: '1px solid rgb(var(--fs-accent-strong) / 0.45)',
              }}
            >
              <Box aria-live="polite" sx={{ fontSize: 14, fontWeight: 700, flex: phone ? '1 1 100%' : 'none' }}>
                {chosen.length} selected
              </Box>
              {!phone && (
                <SButton size="sm" variant="ghost" onClick={() => setSelected(new Set(items.map(keyOf)))}>
                  Select all
                </SButton>
              )}
              {!phone && <Box sx={{ flex: 1 }} />}
              <SButton size="sm" variant="ghost" onClick={clear}>
                Clear
              </SButton>
              <SButton size="sm" disabled={busy} startIcon={<RestoreIcon sx={{ fontSize: 17 }} />} onClick={() => restore(chosen)}>
                Restore
              </SButton>
              <SButton size="sm" variant="danger" disabled={busy} startIcon={<DeleteForeverOutlinedIcon sx={{ fontSize: 17 }} />} onClick={() => purge(chosen)}>
                {phone ? 'Delete' : 'Delete for good'}
              </SButton>
            </Box>
          ) : (
            <Box sx={{ display: 'flex', alignItems: 'center', gap: '12px', minHeight: 50, mb: '20px', flexWrap: 'wrap' }}>
              <Segmented
                label="Show"
                value={kind}
                onChange={setKind}
                options={[
                  { value: 'all', label: 'All', count: counts.all },
                  { value: 'video', label: 'Videos', count: counts.video },
                  { value: 'image', label: 'Images', count: counts.image },
                ]}
              />
              {isAdmin && (
                <Segmented
                  label="Deleted by"
                  value={who}
                  onChange={setWho}
                  options={[
                    { value: 'all', label: 'Everyone' },
                    { value: 'me', label: 'Mine' },
                  ]}
                />
              )}
              {!phone && (
                <>
                  <Box sx={{ flex: 1 }} />
                  <Box sx={{ fontSize: 13, color: C.muted }}>Newest first</Box>
                </>
              )}
            </Box>
          ))}
      </Box>
      {items.length > 0 ? (
        <>
          <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', sm: 'repeat(auto-fill, minmax(330px, 1fr))' }, gap: { xs: '12px', sm: '24px' } }}>
            {items.slice(0, visible).map((item) => (
              <TrashCard
                key={keyOf(item)}
                item={item}
                who={everyone}
                selecting={selecting}
                selected={selected.has(keyOf(item))}
                onSelect={toggle}
                onRestore={restore}
                onPurge={purge}
              />
            ))}
          </Box>
          {more && <div ref={sentinelRef} style={{ height: 1 }} />}
        </>
      ) : query && mine.length > 0 ? (
        <NoResults query={searchText} />
      ) : (
        <Box sx={{ py: { xs: 6, sm: 10 } }}>
          <EmptyState
            framed={false}
            icon={DeleteOutlineIcon}
            title={mine.length === 0 ? 'The trash is empty' : `No ${kind}s in the trash`}
            description={`What you delete waits here for ${plural(days, 'day')}, so you can bring it back.`}
            primaryAction={{ label: 'Go to your videos', to: '/videos' }}
          />
        </Box>
      )}
    </Box>
  )
}
